#!/usr/bin/env python3
"""Apply stable, package-scoped PPTX edits and create per-version scope diffs.

Standard library only; the sibling pptx_diff.py interface remains unchanged. The
baseline is frozen under WORK_ROOT and never overwritten. Each candidate starts as a
byte copy of its parent; only targeted slide/notes/relationship parts are replaced.
Exit 0: candidate passed mechanical scope/token checks; 1: rejected edit; 2: setup error.
A zero exit does not accept scientific fidelity or rendered visual quality.
"""
import argparse
import collections
import copy
import datetime
import hashlib
import importlib.util
import io
import json
import os
import posixpath
import re
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("academic_pptx_diff", str(HERE / "pptx_diff.py"))
if _spec is None or _spec.loader is None:
    raise ImportError("cannot load required sibling pptx_diff.py")
pptx_diff = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pptx_diff)

NS = pptx_diff.NS
for prefix in ("p", "a", "r"):
    ET.register_namespace(prefix, NS[prefix])
ET.register_namespace("", "http://schemas.openxmlformats.org/package/2006/content-types")
CONTENT_TYPES_NS = "http://schemas.openxmlformats.org/package/2006/content-types"
XML_NS_MAPS = {}
SHAPE_TAGS = ("sp", "pic", "graphicFrame", "cxnSp", "grpSp")
SCIENCE_NUMBER = re.compile(
    r"(?<![\w.])[-+]?(?:\d+\.\d+|\d+)(?:[eE][-+]?\d+)?"
    r"(?:\s*(?:%|ppm|ppb|ms|min|kg|mg|km|cm|mm|nm|μm|um|mol|mM|μM|uM|"
    r"GHz|MHz|kHz|Hz|keV|MeV|GeV|TeV|eV|kPa|MPa|GPa|Pa|mV|mA|units?|"
    r"unit|[smhVKAg]))?(?![\w.])"
)
SCIENCE_OBJECT = re.compile(
    r"\b(?:Fig(?:ure)?\.?|Table|Eq(?:uation)?\.?)\s*[-–]?\s*\d+[A-Za-z]?(?:[-–]\d+)?|"
    r"(?:图|表|式)\s*\d+[A-Za-z]?(?:[-–]\d+)?", re.IGNORECASE
)
SCIENCE_CITATION = re.compile(r"\[[0-9,;\-–\s]+\]|\b(?:doi:\s*)?10\.\d{4,9}/[^\s]+", re.IGNORECASE)


class SetupError(Exception):
    pass


class EditError(Exception):
    pass


def utc_now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z")


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_json(path):
    try:
        with Path(path).open("r", encoding="utf-8-sig") as handle:
            value = json.load(handle)
        if not isinstance(value, dict):
            raise SetupError("JSON root must be an object: %s" % path)
        return value
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise SetupError("cannot read JSON %s: %s" % (path, exc))


def atomic_json(path, value):
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=destination.name + ".", suffix=".tmp",
                                     dir=str(destination.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(value, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, str(destination))
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def normalized(text):
    return re.sub(r"\s+", " ", str(text or "")).strip().casefold()


def fingerprint(text):
    return sha256_bytes(normalized(text).encode("utf-8"))


def protected_tokens(text):
    tokens = []
    for pattern in (SCIENCE_NUMBER, SCIENCE_OBJECT, SCIENCE_CITATION):
        tokens.extend(re.sub(r"\s+", " ", match.group(0)).casefold() for match in pattern.finditer(text or ""))
    return collections.Counter(tokens)


def authorization(operation):
    evidence = operation.get("evidence")
    valid = (isinstance(evidence, dict) and isinstance(evidence.get("source_id"), str) and evidence["source_id"].strip()
             and isinstance(evidence.get("pdf_page"), int) and not isinstance(evidence.get("pdf_page"), bool)
             and evidence["pdf_page"] >= 1 and isinstance(evidence.get("verbatim"), str) and evidence["verbatim"].strip())
    if not valid:
        raise EditError("scientific token changes require evidence.source_id, one-based pdf_page, and verbatim source span")
    return {"source_id": evidence["source_id"], "pdf_page": evidence["pdf_page"],
            "verbatim": evidence["verbatim"], "source_sha256": evidence.get("source_sha256", ""),
            "review_required": "supplied evidence is recorded, not independently verified by this package editor"}


def check_protected(before, after, operation):
    old, new = protected_tokens(before), protected_tokens(after)
    if old == new:
        return {"status": "unchanged", "before": dict(sorted(old.items()))}
    if operation.get("authorized_scientific_change") is not True:
        missing = old - new
        added = new - old
        raise EditError("protected scientific tokens changed (removed=%s, added=%s); explicit authorized_scientific_change and evidence are required" %
                        (dict(missing), dict(added)))
    evidence = authorization(operation)
    return {"status": "explicitly_authorized_change", "removed": dict(sorted((old - new).items())),
            "added": dict(sorted((new - old).items())), "evidence": evidence}


def parse_xml(data, label):
    try:
        namespaces = {}
        for _, (prefix, uri) in ET.iterparse(io.BytesIO(data), events=("start-ns",)):
            namespaces[prefix] = uri
            try:
                ET.register_namespace(prefix, uri)
            except ValueError:
                pass
        parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True, insert_pis=True))
        root = ET.fromstring(data, parser=parser)
        XML_NS_MAPS[id(root)] = namespaces
        return root
    except (ET.ParseError, ValueError) as exc:
        raise EditError("invalid XML %s: %s" % (label, exc))


def xml_bytes(root):
    data = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    # ElementTree omits unused declarations, but mc:Ignorable and extension attributes
    # may refer to those prefixes. Restore original root declarations when absent.
    missing = []
    for prefix, uri in XML_NS_MAPS.get(id(root), {}).items():
        declaration = ("xmlns:%s=" % prefix).encode("utf-8") if prefix else b"xmlns="
        if declaration not in data:
            missing.append((prefix, uri))
    if missing:
        for prefix, uri in missing:
            root.set("xmlns:" + prefix if prefix else "xmlns", uri)
        data = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    return data


def shape_elements(root):
    answer = []
    for tag in SHAPE_TAGS:
        answer.extend(root.findall(".//p:" + tag, NS))
    return answer


def shape_properties(shape):
    local = shape.tag.rsplit("}", 1)[-1]
    nv_name = {"sp": "nvSpPr", "pic": "nvPicPr", "graphicFrame": "nvGraphicFramePr",
               "cxnSp": "nvCxnSpPr", "grpSp": "nvGrpSpPr"}[local]
    nv = shape.find("p:" + nv_name, NS)
    if nv is None:
        return None, None, None
    props = nv.find("p:cNvPr", NS)
    placeholder = nv.find("p:nvPr/p:ph", NS)
    return props, placeholder, nv


def shape_text(shape):
    paragraphs = []
    for paragraph in shape.findall(".//a:p", NS):
        value = "".join(node.text or "" for node in paragraph.findall(".//a:t", NS))
        if value:
            paragraphs.append(value)
    if not paragraphs:
        return "".join(node.text or "" for node in shape.findall(".//a:t", NS))
    return "\n".join(paragraphs)


def shape_descriptor(shape):
    props, placeholder, _ = shape_properties(shape)
    if props is None:
        return None
    try:
        shape_id = int(props.get("id"))
    except (TypeError, ValueError):
        shape_id = None
    ph = None
    if placeholder is not None:
        ph = {"type": placeholder.get("type", "body"), "idx": int(placeholder.get("idx", "0"))}
    return {"element": shape, "shape_id": shape_id, "shape_name": props.get("name", ""),
            "placeholder": ph, "text": shape_text(shape), "text_fingerprint": fingerprint(shape_text(shape))}


def select_slide(package, target):
    if not isinstance(target, dict):
        raise EditError("target must be an object")
    number = target.get("slide_number")
    if not isinstance(number, int) or isinstance(number, bool) or number < 1:
        raise EditError("target.slide_number must be a positive integer")
    slides = pptx_diff.slide_inventory(package)
    if number > len(slides):
        raise EditError("target slide %d does not exist" % number)
    slide = slides[number - 1]
    for key in ("part", "presentation_id", "relationship_id"):
        supplied = target.get("slide_" + key) if key == "part" else target.get(key)
        if supplied is not None and supplied != slide[key]:
            raise EditError("stable slide identity mismatch for %s: expected %r, actual %r" %
                            (key, supplied, slide[key]))
    return slide


def select_shape(root, target):
    supplied_components = [key for key in ("shape_id", "shape_name", "placeholder", "text_fingerprint")
                           if target.get(key) is not None]
    if len(supplied_components) < 2:
        raise EditError("shape target requires at least two stable identity components: id/name/placeholder/text_fingerprint")
    candidates = []
    for element in shape_elements(root):
        item = shape_descriptor(element)
        if item is None:
            continue
        if "shape_id" in target and item["shape_id"] != target["shape_id"]:
            continue
        if "shape_name" in target and item["shape_name"] != target["shape_name"]:
            continue
        if "placeholder" in target and item["placeholder"] != target["placeholder"]:
            continue
        if "text_fingerprint" in target and item["text_fingerprint"] != target["text_fingerprint"]:
            continue
        candidates.append(item)
    if len(candidates) != 1:
        raise EditError("shape target is absent or ambiguous; %d candidates match all supplied identity components" % len(candidates))
    return candidates[0]


def replace_range_in_paragraph(paragraph, old, new):
    nodes = paragraph.findall(".//a:t", NS)
    combined = "".join(node.text or "" for node in nodes)
    start = combined.find(old)
    if start < 0:
        return False
    end = start + len(old)
    offsets = []
    cursor = 0
    for node in nodes:
        text = node.text or ""
        offsets.append((cursor, cursor + len(text)))
        cursor += len(text)
    for node, (left, right) in zip(nodes, offsets):
        text = node.text or ""
        if right <= start or left >= end:
            continue
        prefix = text[:max(0, start - left)] if left <= start < right else ""
        suffix = text[max(0, end - left):] if left < end <= right else ""
        if left <= start and right >= end:
            node.text = prefix + new + suffix
        elif left <= start:
            node.text = prefix + new
        elif right >= end:
            node.text = suffix
        else:
            node.text = ""
    return True


def replace_text(root, target, operation):
    item = select_shape(root, target)
    shape = item["element"]
    if target.get("text_fingerprint") is None:
        raise EditError("replace_text requires target.text_fingerprint from the parent")
    old = operation.get("old")
    new = operation.get("new")
    if not isinstance(old, str) or not old or not isinstance(new, str):
        raise EditError("replace_text requires nonempty old and string new")
    if operation.get("whole_shape") is True:
        before = item["text"]
        if before != old:
            raise EditError("whole_shape old text differs from the fingerprinted parent shape")
        nodes = shape.findall(".//a:t", NS)
        if not nodes:
            raise EditError("target shape has no existing text run; refusing to reconstruct formatting")
        nodes[0].text = new
        for node in nodes[1:]:
            node.text = ""
        token_check = check_protected(before, new, operation)
    else:
        paragraphs = shape.findall(".//a:p", NS)
        matches = sum(( "".join(node.text or "" for node in p.findall(".//a:t", NS)).count(old)
                        for p in paragraphs), 0)
        if matches != 1:
            raise EditError("old text must occur exactly once inside the targeted shape; found %d" % matches)
        token_check = check_protected(old, new, operation)
        for paragraph in paragraphs:
            if replace_range_in_paragraph(paragraph, old, new):
                break
    return {"operation": "replace_text", "target": {key: target.get(key) for key in
            ("slide_number", "slide_part", "shape_id", "shape_name", "placeholder", "text_fingerprint") if key in target},
            "old": old, "new": new, "protected_tokens": token_check}


def notes_body(root):
    matches = []
    for shape in root.findall(".//p:sp", NS):
        props, placeholder, _ = shape_properties(shape)
        if placeholder is not None and placeholder.get("type", "body") == "body":
            matches.append(shape)
    if len(matches) != 1:
        raise EditError("notes slide must have exactly one body placeholder; found %d" % len(matches))
    return matches[0]


def set_notes_text(shape, text):
    tx_body = shape.find("p:txBody", NS)
    if tx_body is None:
        raise EditError("notes body has no txBody")
    paragraphs = tx_body.findall("a:p", NS)
    if not paragraphs:
        raise EditError("notes body has no paragraph to preserve as a formatting template")
    template = copy.deepcopy(paragraphs[0])
    for paragraph in paragraphs:
        tx_body.remove(paragraph)
    for line in text.split("\n"):
        paragraph = copy.deepcopy(template)
        runs = paragraph.findall("a:r", NS)
        fields = paragraph.findall("a:fld", NS)
        text_nodes = paragraph.findall(".//a:t", NS)
        if text_nodes:
            text_nodes[0].text = line
            for node in text_nodes[1:]:
                node.text = ""
            for extra in runs[1:]:
                paragraph.remove(extra)
            for field in fields[1:]:
                paragraph.remove(field)
        else:
            run = ET.SubElement(paragraph, "{%s}r" % NS["a"])
            node = ET.SubElement(run, "{%s}t" % NS["a"])
            node.text = line
        tx_body.append(paragraph)


def preserved_notes_suffix(text):
    lines = text.splitlines()
    labels = ("Evidence locators", "Limitations", "Unresolved", "Visual limitation")
    for index, line in enumerate(lines):
        if line.strip() in labels:
            return "\n".join(lines[index:])
    return ""


def edit_notes(root, target, operation, notes_part):
    if not notes_part:
        raise EditError("target slide has no existing notes part; refusing a whole-package library round-trip to create one")
    body = notes_body(root)
    before = shape_text(body)
    expected = target.get("notes_fingerprint")
    if not expected:
        raise EditError("edit_notes requires target.notes_fingerprint from the parent notes body")
    if fingerprint(before) != expected:
        raise EditError("notes fingerprint mismatch; refusing to edit a moved or changed notes target")
    fields = operation.get("notes")
    if fields is not None:
        if not isinstance(fields, dict) or any(not isinstance(fields.get(key), str) or not fields[key].strip()
                                               for key in ("transition", "emphasis", "backup")):
            raise EditError("notes requires nonempty transition/emphasis/backup")
        updated = "Transition\n%s\n\nEmphasis\n%s\n\nBackup\n%s" % \
                  (fields["transition"], fields["emphasis"], fields["backup"])
        suffix = preserved_notes_suffix(before)
        if suffix:
            updated += "\n\n" + suffix
    else:
        updated = operation.get("text")
        if not isinstance(updated, str) or not updated.strip():
            raise EditError("edit_notes requires notes fields or nonempty complete text")
    token_check = check_protected(before, updated, operation)
    set_notes_text(body, updated)
    return {"operation": "edit_notes", "slide_number": target["slide_number"], "notes_part": notes_part,
            "before_sha256": fingerprint(before), "after_sha256": fingerprint(updated),
            "protected_tokens": token_check}


def find_xfrm(shape):
    local = shape.tag.rsplit("}", 1)[-1]
    if local == "graphicFrame":
        transform = shape.find("p:xfrm", NS)
        return transform, "p"
    transform = shape.find("p:spPr/a:xfrm", NS)
    return transform, "a"


def move_shape(root, target, operation, package):
    item = select_shape(root, target)
    shape = item["element"]
    if shape.tag.rsplit("}", 1)[-1] == "grpSp":
        raise EditError("group transforms are not supported by this local helper")
    transform, prefix = find_xfrm(shape)
    if transform is None:
        raise EditError("target shape has no transform")
    offset = transform.find(prefix + ":off", NS)
    extent = transform.find(prefix + ":ext", NS)
    if offset is None or extent is None:
        raise EditError("target transform lacks offset/extent")
    old = [int(offset.get("x")), int(offset.get("y")), int(extent.get("cx")), int(extent.get("cy"))]
    for pair in (("left", "dx"), ("top", "dy"), ("width", "dx"), ("height", "dy")):
        if pair[0] in operation and pair[1] in operation and pair[0] in ("left", "top"):
            raise EditError("absolute %s and relative %s are mutually exclusive" % pair)
    values = {}
    for key in ("left", "top", "width", "height", "dx", "dy"):
        if key in operation:
            if not isinstance(operation[key], int) or isinstance(operation[key], bool):
                raise EditError("move/resize %s must be integer EMU" % key)
            values[key] = operation[key]
    new = [values.get("left", old[0] + values.get("dx", 0)),
           values.get("top", old[1] + values.get("dy", 0)),
           values.get("width", old[2]), values.get("height", old[3])]
    presentation = parse_xml(package["members"]["ppt/presentation.xml"], "ppt/presentation.xml")
    size = presentation.find("p:sldSz", NS)
    if size is None:
        raise EditError("presentation lacks slide size")
    slide_width, slide_height = int(size.get("cx")), int(size.get("cy"))
    if new[0] < 0 or new[1] < 0 or new[2] <= 0 or new[3] <= 0 or new[0] + new[2] > slide_width or new[1] + new[3] > slide_height:
        raise EditError("shape bounds %r exceed slide bounds %dx%d" % (new, slide_width, slide_height))
    offset.set("x", str(new[0])); offset.set("y", str(new[1]))
    extent.set("cx", str(new[2])); extent.set("cy", str(new[3]))
    return {"operation": "move_shape", "target": {key: target.get(key) for key in
            ("slide_number", "slide_part", "shape_id", "shape_name", "placeholder", "text_fingerprint") if key in target},
            "before_bounds_emu": old, "after_bounds_emu": new, "protected_tokens": {"status": "unchanged"}}


def image_size(data, extension):
    if extension == "png" and data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR":
        import struct
        return struct.unpack(">II", data[16:24])
    if extension in ("jpg", "jpeg") and data[:2] == b"\xff\xd8":
        import struct
        index = 2
        while index + 9 < len(data):
            if data[index] != 0xFF:
                index += 1
                continue
            marker = data[index + 1]
            index += 2
            if marker in (0xD8, 0xD9):
                continue
            if index + 2 > len(data):
                break
            length = int.from_bytes(data[index:index + 2], "big")
            if marker in tuple(range(0xC0, 0xC4)) + tuple(range(0xC5, 0xC8)) + tuple(range(0xC9, 0xCC)) + tuple(range(0xCD, 0xD0)):
                return int.from_bytes(data[index + 5:index + 7], "big"), int.from_bytes(data[index + 3:index + 5], "big")
            index += length
    raise EditError("only PNG/JPEG sourced replacement images are supported without optional imaging dependencies")


def next_rid(rels_root):
    used = {item.get("Id") for item in rels_root.findall("pr:Relationship", NS)}
    number = 1
    while "rId%d" % number in used:
        number += 1
    return "rId%d" % number


def picture_crop(shape, crop, source_width, source_height):
    """Return a crop record and apply only the replacement image's declared crop.

    An omitted crop means the full replacement image. Inheriting srcRect from the old
    asset would silently crop unrelated evidence. Explicit crops use source pixels,
    matching build_deck.py, and OOXML stores thousandths of a percent.
    """
    blip_fill = shape.find("p:blipFill", NS)
    blip = blip_fill.find("a:blip", NS) if blip_fill is not None else None
    if blip_fill is None or blip is None:
        raise EditError("target picture has no blipFill/blip")
    old = blip_fill.find("a:srcRect", NS)
    old_values = dict(old.attrib) if old is not None else None
    if old is not None:
        blip_fill.remove(old)
    if crop in (None, "", []):
        return {"mode": "full_replacement", "pixel_rect": [],
                "source_size": [source_width, source_height],
                "visible_pixels": [source_width, source_height],
                "removed_previous_srcRect": old_values}
    coords = ([crop.get(key) for key in ("left", "top", "right", "bottom")]
              if isinstance(crop, dict) else crop)
    if (not isinstance(coords, list) or len(coords) != 4 or
            any(not isinstance(value, int) or isinstance(value, bool) for value in coords)):
        raise EditError("replacement crop must be integer pixel [left, top, right, bottom]")
    left, top, right, bottom = coords
    if not (0 <= left < right <= source_width and 0 <= top < bottom <= source_height):
        raise EditError("replacement crop %r is outside image bounds %dx%d" %
                        (coords, source_width, source_height))
    values = {
        "l": int(round(left * 100000 / float(source_width))),
        "t": int(round(top * 100000 / float(source_height))),
        "r": int(round((source_width - right) * 100000 / float(source_width))),
        "b": int(round((source_height - bottom) * 100000 / float(source_height))),
    }
    src_rect = ET.Element("{%s}srcRect" % NS["a"], {key: str(value) for key, value in values.items()})
    blip_fill.insert(list(blip_fill).index(blip) + 1, src_rect)
    return {"mode": "explicit_source_pixels", "pixel_rect": coords,
            "source_size": [source_width, source_height],
            "visible_pixels": [right - left, bottom - top],
            "srcRect": {key: str(value) for key, value in values.items()},
            "removed_previous_srcRect": old_values}


def unique_media_part(data, extension, existing_members, additions):
    base = "ppt/media/scoped_%s" % sha256_bytes(data)[:20]
    candidate = base + "." + extension
    suffix = 1
    while candidate in existing_members or candidate in additions:
        existing = additions.get(candidate, existing_members.get(candidate))
        if existing == data:
            return candidate, False
        suffix += 1
        candidate = "%s_%d.%s" % (base, suffix, extension)
    return candidate, True


def replace_sourced_image(root, rels_root, content_types, target, operation, additions, existing_members=None):
    item = select_shape(root, target)
    shape = item["element"]
    if shape.tag != "{%s}pic" % NS["p"]:
        raise EditError("replace_sourced_image target must be a picture shape")
    evidence = authorization(operation)  # sourced replacement always needs evidence
    asset = Path(str(operation.get("asset_path", "")))
    if not asset.is_file():
        raise EditError("sourced replacement asset does not exist: %s" % asset)
    data = asset.read_bytes()
    extension = asset.suffix.lower().lstrip(".")
    if extension == "jpeg":
        extension = "jpg"
    if operation.get("asset_sha256") and sha256_bytes(data) != operation["asset_sha256"]:
        raise EditError("replacement image SHA-256 differs from operation")
    width, height = image_size(data, extension)
    if width < 1 or height < 1:
        raise EditError("replacement image has invalid dimensions")
    blip = shape.find("p:blipFill/a:blip", NS)
    if blip is None:
        raise EditError("target picture has no embedded blip")
    old_rid = blip.get("{%s}embed" % NS["r"])
    existing_members = existing_members or {}
    media_name, is_new = unique_media_part(data, extension, existing_members, additions)
    if is_new:
        additions[media_name] = data
    rid = next_rid(rels_root)
    relationship = ET.SubElement(rels_root, "{%s}Relationship" % NS["pr"])
    relationship.set("Id", rid)
    relationship.set("Type", "http://schemas.openxmlformats.org/officeDocument/2006/relationships/image")
    relationship.set("Target", "../media/" + posixpath.basename(media_name))
    blip.set("{%s}embed" % NS["r"], rid)
    transform, _ = find_xfrm(shape)
    extent = transform.find("a:ext", NS) if transform is not None else None
    offset = transform.find("a:off", NS) if transform is not None else None
    if extent is None or offset is None:
        raise EditError("picture lacks offset/extent; cannot preserve aspect ratio within its old box")
    old_x, old_y = int(offset.get("x")), int(offset.get("y"))
    old_cx, old_cy = int(extent.get("cx")), int(extent.get("cy"))
    if old_cx <= 0 or old_cy <= 0:
        raise EditError("picture has nonpositive original extent")
    crop_report = picture_crop(shape, operation.get("crop"), width, height)
    visible_width, visible_height = crop_report["visible_pixels"]
    ratio = visible_width / float(visible_height)
    if ratio >= old_cx / float(old_cy):
        new_cx = old_cx
        new_cy = max(1, int(round(old_cx / ratio)))
    else:
        new_cy = old_cy
        new_cx = max(1, int(round(old_cy * ratio)))
    new_x = old_x + (old_cx - new_cx) // 2
    new_y = old_y + (old_cy - new_cy) // 2
    offset.set("x", str(new_x)); offset.set("y", str(new_y))
    extent.set("cx", str(new_cx)); extent.set("cy", str(new_cy))
    defaults = content_types.findall("{%s}Default" % CONTENT_TYPES_NS)
    known = {item.get("Extension", "").casefold() for item in defaults}
    if extension.casefold() not in known:
        node = ET.SubElement(content_types, "{%s}Default" % CONTENT_TYPES_NS)
        node.set("Extension", extension)
        node.set("ContentType", "image/png" if extension == "png" else "image/jpeg")
        additions["[Content_Types].xml"] = xml_bytes(content_types)
    return {"operation": "replace_sourced_image", "target": {key: target.get(key) for key in
            ("slide_number", "slide_part", "shape_id", "shape_name", "placeholder", "text_fingerprint") if key in target},
            "old_relationship_id": old_rid, "new_relationship_id": rid, "new_media": media_name,
            "new_media_added": is_new, "asset_sha256": sha256_bytes(data), "source_pixels": [width, height],
            "crop": crop_report,
            "offset_emu": [new_x, new_y], "extent_emu": [new_cx, new_cy],
            "aspect_ratio": "preserved by contain-fit and centering within the original picture box",
            "evidence": evidence}


def write_candidate(parent, candidate, replacements, additions):
    temporary = candidate.with_name(candidate.name + ".tmp")
    try:
        with zipfile.ZipFile(str(parent), "r") as source, zipfile.ZipFile(str(temporary), "w") as target:
            target.comment = source.comment
            names = set()
            for info in source.infolist():
                if info.is_dir():
                    continue
                name = info.filename
                data = replacements.get(name, source.read(name))
                target.writestr(info, data)
                names.add(name)
            for name in sorted(set(additions) - names):
                info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o600 << 16
                target.writestr(info, additions[name])
        os.replace(str(temporary), str(candidate))
    finally:
        if temporary.exists():
            temporary.unlink()


def expected_slides_from_spec(spec):
    answer = set()
    for operation in spec.get("operations", []):
        target = operation.get("target", {}) if isinstance(operation, dict) else {}
        number = target.get("slide_number")
        if isinstance(number, int) and not isinstance(number, bool):
            answer.add(number)
    return answer


def make_diff(parent, candidate, destination, expected_slides, allowed_parts):
    before = pptx_diff.load_package(parent)
    after = pptx_diff.load_package(candidate)
    report = pptx_diff.build_report(before, after)
    allowed = set(allowed_parts)
    violations = pptx_diff.enforce_scope(report, expected_slides, allowed)
    report["declared_scope"] = {"slides": sorted(expected_slides), "allowed_parts": sorted(allowed), "enforced": True}
    report["scope_violations"] = violations
    report["status"] = "scope_violation" if violations else "reported"
    atomic_json(destination, report)
    return report


def freeze_baseline(source, work_root):
    source = Path(source).resolve()
    if not source.is_file():
        raise SetupError("starting deck does not exist: %s" % source)
    baseline_dir = work_root / "baseline"
    baseline_dir.mkdir(parents=True, exist_ok=True)
    baseline = baseline_dir / "starting_deck.pptx"
    source_hash = sha256_file(source)
    if baseline.exists():
        if sha256_file(baseline) != source_hash:
            raise SetupError("immutable frozen baseline differs from supplied starting deck; refusing to overwrite")
    else:
        if source != baseline.resolve():
            shutil.copy2(str(source), str(baseline))
        atomic_json(baseline_dir / "baseline.json", {
            "schema_version": "1.0", "original_path": str(source), "frozen_path": str(baseline.resolve()),
            "sha256": source_hash, "bytes": baseline.stat().st_size, "frozen_at_utc": utc_now(),
            "rule": "never overwrite; later runs must supply the same baseline hash"
        })
    return baseline, source_hash


def update_index(index_path, case_id, baseline, baseline_hash, version_record):
    if index_path.exists():
        index = load_json(index_path)
        if index.get("case_id") != case_id:
            raise SetupError("existing version index case_id differs from operation spec")
        if index.get("baseline", {}).get("sha256") != baseline_hash:
            raise SetupError("existing version index baseline hash differs; refusing to rewrite history")
        if any(item.get("version_id") == version_record["version_id"] for item in index.get("versions", [])):
            raise SetupError("version_id already exists; versions are immutable")
    else:
        index = {"schema_version": "1.0", "case_id": case_id,
                 "baseline": {"path": str(baseline.resolve()), "sha256": baseline_hash},
                 "versions": [], "final_version": ""}
    index["versions"].append(version_record)
    atomic_json(index_path, index)


def append_change(path, record):
    if path.exists():
        value = load_json(path)
        changes = value.get("changes")
        if not isinstance(changes, list):
            raise SetupError("change_record.json must contain a changes list")
    else:
        value = {"schema_version": "1.0", "changes": []}
    value["changes"].append(record)
    atomic_json(path, value)


def apply_version(spec_path, baseline_source, work_root, output_root, parent=None):
    spec = load_json(spec_path)
    case_id = spec.get("case_id")
    if not isinstance(case_id, str) or not case_id.strip():
        raise SetupError("operation spec requires exact nonempty case_id")
    if not isinstance(spec.get("instruction"), str) or not spec["instruction"].strip() or \
            not isinstance(spec.get("reason"), str) or not spec["reason"].strip():
        raise SetupError("operation spec requires instruction and reason")
    operations = spec.get("operations")
    if not isinstance(operations, list) or not operations:
        raise SetupError("operation spec requires a nonempty operations list")
    version_id = spec.get("version_id")
    if not isinstance(version_id, str) or not re.match(r"^v[0-9][0-9][0-9]$", version_id):
        raise SetupError("version_id must match vNNN")
    work_root, output_root = Path(work_root).resolve(), Path(output_root).resolve()
    version_work = work_root / "versions" / version_id
    diff_path = output_root / "versions" / version_id / "diff.json"
    version_path = output_root / "versions" / version_id / "version.json"
    if version_work.exists() or diff_path.exists() or version_path.exists():
        raise SetupError("version workspace/output already exists; refusing to overwrite version history")
    baseline, baseline_hash = freeze_baseline(baseline_source, work_root)
    parent_path = Path(parent).resolve() if parent else baseline.resolve()
    if not parent_path.is_file():
        raise SetupError("parent candidate does not exist: %s" % parent_path)
    parent_hash = sha256_file(parent_path)
    allowed_parent_hashes = {baseline_hash}
    index_path = output_root / "versions" / "index.json"
    if index_path.exists():
        index = load_json(index_path)
        if index.get("case_id") != case_id:
            raise SetupError("existing version index case_id differs from operation spec")
        if index.get("baseline", {}).get("sha256") != baseline_hash:
            raise SetupError("existing version index baseline hash differs; refusing to rewrite history")
        existing_versions = index.get("versions", [])
        if not isinstance(existing_versions, list):
            raise SetupError("existing version index versions must be a list")
        for item in existing_versions:
            if isinstance(item, dict) and re.fullmatch(r"[0-9a-f]{64}", str(item.get("candidate_sha256", ""))):
                allowed_parent_hashes.add(item["candidate_sha256"])
    if parent_hash not in allowed_parent_hashes:
        raise SetupError("parent SHA-256 is neither the frozen baseline nor a candidate recorded in the current case version index")
    version_work.mkdir(parents=True)
    candidate = version_work / "candidate.pptx"
    shutil.copy2(str(parent_path), str(candidate))
    shutil.copy2(str(Path(spec_path).resolve()), str(version_work / "operations.json"))
    expected = expected_slides_from_spec(spec)
    if not expected:
        raise SetupError("no positive target slide numbers found")
    raw_allowed_parts = spec.get("allowed_parts", [])
    if not isinstance(raw_allowed_parts, list) or any(not isinstance(item, str) for item in raw_allowed_parts):
        raise SetupError("allowed_parts must be a list of exact package part names")
    allowed_parts = set(raw_allowed_parts)
    applied, additions = [], {}
    rejection = None
    try:
        package = pptx_diff.load_package(parent_path)
        replacements = {}
        for index, operation in enumerate(operations, 1):
            if not isinstance(operation, dict):
                raise EditError("operation %d is not an object" % index)
            target = operation.get("target")
            slide = select_slide(package, target)
            kind = operation.get("operation")
            if kind == "edit_notes":
                part = slide["notes_part"]
                if not part:
                    raise EditError("target slide has no notes part")
                root = parse_xml(replacements.get(part, package["members"][part]), part)
                applied.append(edit_notes(root, target, operation, part))
                replacements[part] = xml_bytes(root)
            elif kind in ("replace_text", "move_shape", "replace_sourced_image"):
                part = slide["part"]
                root = parse_xml(replacements.get(part, package["members"][part]), part)
                if kind == "replace_text":
                    applied.append(replace_text(root, target, operation))
                elif kind == "move_shape":
                    applied.append(move_shape(root, target, operation, package))
                else:
                    rel_part = pptx_diff.rels_part(part)
                    rels = parse_xml(replacements.get(rel_part, package["members"][rel_part]), rel_part)
                    content = parse_xml(replacements.get("[Content_Types].xml", package["members"]["[Content_Types].xml"]),
                                        "[Content_Types].xml")
                    applied.append(replace_sourced_image(root, rels, content, target, operation, additions,
                                                         package["members"]))
                    replacements[rel_part] = xml_bytes(rels)
                replacements[part] = xml_bytes(root)
            else:
                raise EditError("unsupported scoped operation %r; structural edits are not implicit" % kind)
            applied[-1]["operation_index"] = index
        for name in additions:
            if name == "[Content_Types].xml":
                replacements[name] = additions[name]
        write_candidate(parent_path, candidate, replacements, additions)
        allowed_parts.update(name for name in additions if name.startswith("ppt/media/"))
        if "[Content_Types].xml" in replacements:
            allowed_parts.add("[Content_Types].xml")
    except (EditError, KeyError, OSError) as exc:
        rejection = str(exc)
        # candidate remains an unchanged byte copy of parent; preserve the failure honestly.
        if candidate.exists():
            candidate.unlink()
        shutil.copy2(str(parent_path), str(candidate))
    diff = make_diff(parent_path, candidate, diff_path, expected, allowed_parts)
    violations = diff["scope_violations"]
    if violations:
        rejection = (rejection + "; " if rejection else "") + "; ".join(violations)
    status = "rejected" if rejection else "candidate"
    candidate_hash = sha256_file(candidate)
    verification = {
        "scope_diff": "passed" if not violations else "failed",
        "scope_violations": violations,
        "protected_tokens": [item.get("protected_tokens") for item in applied if item.get("protected_tokens")],
        "scientific_review": "required; package/token checks do not verify source fidelity",
        "visual_review": "required; no candidate is accepted or finalized by this helper",
        "baseline_unchanged": sha256_file(baseline) == baseline_hash
    }
    record = {
        "version_id": version_id, "parent": str(parent_path), "parent_sha256": parent_hash,
        "candidate_path": str(candidate.resolve()), "candidate_sha256": candidate_hash,
        "instruction": spec["instruction"], "reason": spec["reason"],
        "targets": applied if applied else [operation.get("target") for operation in operations if isinstance(operation, dict)],
        "operations": applied, "diff_path": "versions/%s/diff.json" % version_id,
        "status": status, "verification": verification, "timestamp_utc": utc_now(),
        "author": spec.get("author", "scoped_edit.py"), "error": rejection
    }
    atomic_json(version_path, record)
    update_index(output_root / "versions" / "index.json", case_id, baseline, baseline_hash, record)
    append_change(output_root / "change_record.json", {
        "timestamp_utc": record["timestamp_utc"], "version_id": version_id,
        "parent_sha256": parent_hash, "candidate_sha256": candidate_hash,
        "reason": spec["reason"], "status": status, "error": rejection,
        "diff_path": record["diff_path"], "verification": verification
    })
    return record


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", required=True, help="actual immutable starting deck")
    parser.add_argument("--parent", help="previous candidate; defaults to frozen baseline")
    parser.add_argument("--operations", required=True, help="versioned scoped operations JSON")
    parser.add_argument("--work-root", required=True, help="e.g. /app/work/editor")
    parser.add_argument("--output-root", required=True, help="e.g. /app/output")
    args = parser.parse_args(argv)
    try:
        record = apply_version(args.operations, args.baseline, args.work_root, args.output_root, args.parent)
        print(json.dumps({"status": record["status"], "version_id": record["version_id"],
                          "candidate_path": record["candidate_path"], "candidate_sha256": record["candidate_sha256"],
                          "diff_path": record["diff_path"], "error": record["error"]}, ensure_ascii=True, indent=2))
        return 1 if record["status"] == "rejected" else 0
    except (SetupError, pptx_diff.DiffInputError, OSError) as exc:
        print("scoped_edit: SETUP ERROR: %s" % str(exc).encode("ascii", "backslashreplace").decode("ascii"), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
