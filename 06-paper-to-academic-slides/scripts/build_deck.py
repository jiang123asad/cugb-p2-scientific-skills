#!/usr/bin/env python3
"""Build an editable, evidence-bound PPTX from a real template.

The module imports python-pptx lazily. Plan validation remains usable without it;
missing dependencies produce a clear error and are never installed silently.
Exit 0: built; 1: invalid plan/build; 2: invocation, input, or dependency error.
"""
import argparse
import copy
import hashlib
import importlib
import json
import os
import posixpath
import re
import shutil
import sys
import tempfile
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path


class BuildError(Exception):
    """The evidence plan, template, or requested visual cannot be built safely."""


class DependencyError(BuildError):
    """A required optional dependency is unavailable."""


def require_pptx():
    try:
        pptx = importlib.import_module("pptx")
        util = importlib.import_module("pptx.util")
        enum_text = importlib.import_module("pptx.enum.text")
        enum_shapes = importlib.import_module("pptx.enum.shapes")
        image = importlib.import_module("PIL.Image")
    except (ImportError, ModuleNotFoundError) as exc:
        raise DependencyError(
            "python-pptx and its Pillow dependency are required for PPTX building; "
            "the attempted import failed: %s. Install/provide them in the declared "
            "runtime, or use the standard-library audit and an honest partial result."
            % exc
        )
    return pptx, util, enum_text, enum_shapes, image


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def load_json(path):
    try:
        with Path(path).open("r", encoding="utf-8-sig") as handle:
            value = json.load(handle)
        if not isinstance(value, dict):
            raise BuildError("JSON root must be an object: %s" % path)
        return value
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise BuildError("cannot read JSON %s: %s" % (path, exc))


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
    return re.sub(r"\s+", " ", str(text or "")).strip()


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def enum_name(value):
    return str(getattr(value, "name", value)).upper().replace(" ", "_")


def layout_part(layout):
    return str(layout.part.partname).lstrip("/")


def placeholder_record(shape):
    if not shape.is_placeholder:
        return None
    fmt = shape.placeholder_format
    return {"type": enum_name(fmt.type), "idx": int(fmt.idx)}


def text_fingerprint(text):
    return sha256_bytes(normalized(text).casefold().encode("utf-8"))


def validate_plan(plan, verify_sources=True):
    errors = []
    if plan.get("schema_version") != "1.0":
        errors.append("schema_version must be '1.0'")
    if "mode" in plan and plan.get("mode") != "generate":
        errors.append("build_deck requires generation mode; use scoped_edit.py for edit mode")
    constraints = plan.get("constraints")
    slides = plan.get("slides")
    sources = plan.get("sources")
    if not isinstance(constraints, dict):
        errors.append("constraints must be an object")
        constraints = {}
    if not isinstance(slides, list) or not slides:
        errors.append("slides must be a nonempty list")
        slides = []
    if not isinstance(sources, list) or not sources:
        errors.append("sources must be a nonempty list")
        sources = []
    expected = constraints.get("slide_count")
    if not isinstance(expected, int) or isinstance(expected, bool) or expected != len(slides):
        errors.append("constraints.slide_count must exactly equal the plan slide count")
    duration = constraints.get("duration_minutes")
    times = [item.get("time_seconds") if isinstance(item, dict) else None for item in slides]
    if isinstance(duration, (int, float)) and not isinstance(duration, bool):
        if not all(isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0
                   for value in times):
            errors.append("every slide requires nonnegative numeric time_seconds")
        elif abs(sum(times) - duration * 60) > 0.01:
            errors.append("slide times sum to %.3fs, not fixed duration %.3fs" %
                          (sum(times), duration * 60))
    else:
        errors.append("constraints.duration_minutes must be numeric")
    source_ids = set()
    for source in sources:
        if not isinstance(source, dict):
            errors.append("source records must be objects")
            continue
        sid = source.get("source_id")
        if not nonempty(sid) or sid in source_ids:
            errors.append("missing or duplicate source_id %r" % sid)
            continue
        source_ids.add(sid)
        path = Path(str(source.get("path", "")))
        if verify_sources:
            if not path.is_file():
                errors.append("source %s does not exist: %s" % (sid, path))
                continue
            try:
                actual_hash = sha256_file(path)
                actual_bytes = path.stat().st_size
                if actual_hash != source.get("sha256"):
                    errors.append("source %s SHA-256 differs from evidence map" % sid)
                if actual_bytes != source.get("bytes"):
                    errors.append("source %s byte size differs from evidence map" % sid)
            except OSError as exc:
                errors.append("cannot verify source %s: %s" % (sid, exc))
    for position, slide in enumerate(slides, 1):
        if not isinstance(slide, dict):
            errors.append("slide %d is not an object" % position)
            continue
        if slide.get("slide_number") != position:
            errors.append("slide_number values must be contiguous and one-based at %d" % position)
        for field in ("slide_id", "role", "claim", "audience_takeaway"):
            if not nonempty(slide.get(field)):
                errors.append("slide %d lacks %s" % (position, field))
        if "action_title" in slide and not nonempty(slide.get("action_title")):
            errors.append("slide %d action_title must be nonempty when supplied" % position)
        evidence = slide.get("evidence")
        if not isinstance(evidence, list) or not evidence:
            errors.append("slide %d has no evidence" % position)
            evidence = []
        for entry in evidence:
            if not isinstance(entry, dict):
                errors.append("slide %d evidence entries must be objects" % position)
                continue
            if entry.get("source_id") not in source_ids:
                errors.append("slide %d cites unknown source %r" % (position, entry.get("source_id")))
            if entry.get("support") not in ("direct", "bounded_synthesis", "inference", "context"):
                errors.append("slide %d has invalid evidence support" % position)
            for field in ("section", "object", "verbatim", "evidence_kind", "strength", "limitations"):
                if not nonempty(entry.get(field)):
                    errors.append("slide %d evidence lacks %s" % (position, field))
            page = entry.get("pdf_page")
            if not isinstance(page, int) or isinstance(page, bool) or page < 1:
                errors.append("slide %d evidence requires one-based integer pdf_page" % position)
        notes = slide.get("notes")
        if not isinstance(notes, dict) or any(not nonempty(notes.get(key))
                                              for key in ("transition", "emphasis", "backup")):
            errors.append("slide %d requires transition/emphasis/backup notes" % position)
        bullets = slide.get("bullets", [])
        if not isinstance(bullets, list) or any(not nonempty(item) for item in bullets):
            errors.append("slide %d bullets must be a list of nonempty strings" % position)
        visual = slide.get("visual", {"kind": "none"})
        if not isinstance(visual, dict):
            errors.append("slide %d visual must be an object" % position)
        elif visual.get("kind") in ("source_figure", "source_crop", "source_formula_image"):
            if visual.get("source_id") not in source_ids:
                errors.append("slide %d visual has unknown source_id" % position)
            if visual.get("pdf_region") is not None:
                if visual.get("crop"):
                    errors.append("slide %d cannot combine pdf_region with image crop" % position)
            elif not nonempty(visual.get("asset_path")):
                errors.append("slide %d sourced visual lacks asset_path" % position)
            elif verify_sources and not Path(visual["asset_path"]).is_file():
                errors.append("slide %d visual asset is missing: %s" % (position, visual["asset_path"]))
    if errors:
        raise BuildError("evidence plan validation failed:\n - " + "\n - ".join(errors))


def inventory_template(prs):
    layouts = []
    for layout in prs.slide_layouts:
        placeholders = []
        for shape in layout.placeholders:
            placeholders.append(dict(placeholder_record(shape), name=shape.name))
        layouts.append({"name": layout.name, "part": layout_part(layout),
                        "placeholders": sorted(placeholders, key=lambda item: item["idx"])})
    return {"slide_width_emu": int(prs.slide_width), "slide_height_emu": int(prs.slide_height),
            "existing_slide_count": len(prs.slides), "layouts": layouts}


def choose_layout(prs, slide):
    requested_part = slide.get("layout_part")
    requested_name = slide.get("layout_name")
    layouts = list(prs.slide_layouts)
    if requested_part:
        matches = [item for item in layouts if layout_part(item) == requested_part]
        if len(matches) != 1:
            raise BuildError("slide %s layout_part is not an actual unique template layout: %r" %
                             (slide.get("slide_number"), requested_part))
        return matches[0]
    if requested_name:
        matches = [item for item in layouts if item.name.casefold() == requested_name.casefold()]
        if len(matches) != 1:
            raise BuildError("slide %s layout_name is absent or ambiguous: %r" %
                             (slide.get("slide_number"), requested_name))
        return matches[0]
    role = str(slide.get("role", "other")).casefold()
    visual = slide.get("visual", {})
    kind = visual.get("kind", "none") if isinstance(visual, dict) else "none"

    def score(layout):
        name = layout.name.casefold()
        types = [enum_name(ph.placeholder_format.type) for ph in layout.placeholders]
        value = 0
        if any(item in ("TITLE", "CENTER_TITLE") for item in types):
            value += 5
        if role == "title":
            value += 7 * ("title" in name) + 4 * ("CENTER_TITLE" in types)
            value += 2 * ("SUBTITLE" in types)
        elif role == "closing":
            value += 4 * any(token in name for token in ("closing", "end", "thank"))
        else:
            value += 3 * any(item in ("BODY", "OBJECT") for item in types)
            value += 2 * any(token in name for token in ("content", "title and", "two", "comparison"))
        if kind in ("source_figure", "source_crop", "source_formula_image"):
            value += 4 * ("PICTURE" in types or "OBJECT" in types)
            value += 3 * ("picture" in name)
        if kind == "editable_table":
            value += 4 * ("TABLE" in types or "OBJECT" in types)
            value += 3 * ("table" in name)
        if role != "title":
            headings = [ph for ph in layout.placeholders
                        if enum_name(ph.placeholder_format.type) in ("TITLE", "CENTER_TITLE")]
            if headings and headings[0].top + headings[0].height > prs.slide_height * 0.38:
                value -= 16  # Content slides need space below the heading.
        return value

    return sorted(layouts, key=lambda item: (-score(item), layout_part(item)))[0]


def find_placeholder(slide, purpose, declared_idx=None):
    candidates = list(slide.placeholders)
    if declared_idx is not None:
        matches = [shape for shape in candidates if shape.placeholder_format.idx == declared_idx]
        if len(matches) != 1:
            raise BuildError("declared placeholder idx %r is absent or ambiguous on slide %s" %
                             (declared_idx, slide.slide_id))
        return matches[0]
    if purpose == "title":
        types = {"TITLE", "CENTER_TITLE"}
    elif purpose == "body":
        types = {"BODY", "OBJECT", "SUBTITLE"}
    elif purpose == "picture":
        types = {"PICTURE", "OBJECT"}
    elif purpose == "table":
        types = {"TABLE", "OBJECT"}
    else:
        types = {"BODY", "OBJECT"}
    matches = [shape for shape in candidates
               if enum_name(shape.placeholder_format.type) in types]
    if purpose in ("picture", "table"):
        specific = {"PICTURE"} if purpose == "picture" else {"TABLE"}
        preferred = [shape for shape in matches
                     if enum_name(shape.placeholder_format.type) in specific]
        if preferred:
            matches = preferred
    return sorted(matches, key=lambda shape: (int(shape.placeholder_format.idx), shape.shape_id))[0] \
        if matches else None


def declared_idx(slide, purpose):
    for item in slide.get("placeholders", []):
        if isinstance(item, dict) and item.get("purpose") == purpose and isinstance(item.get("idx"), int):
            return item["idx"]
    return None


def set_title(shape, text):
    if shape is None or not shape.has_text_frame:
        raise BuildError("selected template layout has no editable title placeholder")
    frame = shape.text_frame
    frame.clear()
    frame.word_wrap = True
    frame.paragraphs[0].text = text


def set_body(shape, bullets, fallback, util):
    text = list(bullets) if bullets else [fallback]
    if shape is None:
        raise BuildError("internal error: body shape was not created")
    frame = shape.text_frame
    frame.clear()
    frame.word_wrap = True
    for index, value in enumerate(text):
        paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
        paragraph.text = value
        paragraph.level = 0
        for run in paragraph.runs:
            run.font.size = util.Pt(20)


def shrink_bottom(shape, bottom):
    if shape is not None and shape.top + shape.height > bottom:
        new_height = max(1, bottom - shape.top)
        shape.height = new_height


def box_for(shape, fallback):
    if shape is not None:
        return [int(shape.left), int(shape.top), int(shape.width), int(shape.height)]
    return list(fallback)


def crop_source(asset, crop, work_dir, position, image_module):
    if crop in (None, "", []):
        return Path(asset), None
    if isinstance(crop, dict):
        coords = [crop.get(key) for key in ("left", "top", "right", "bottom")]
    else:
        coords = crop
    if (not isinstance(coords, list) or len(coords) != 4 or
            any(not isinstance(value, int) or isinstance(value, bool) for value in coords)):
        raise BuildError("slide %d crop must be integer pixel [left, top, right, bottom]" % position)
    left, top, right, bottom = coords
    try:
        with image_module.open(str(asset)) as source:
            width, height = source.size
            if not (0 <= left < right <= width and 0 <= top < bottom <= height):
                raise BuildError("slide %d crop %r is outside image bounds %dx%d" %
                                 (position, coords, width, height))
            work_dir.mkdir(parents=True, exist_ok=True)
            target = work_dir / ("slide-%03d-crop.png" % position)
            source.crop((left, top, right, bottom)).save(str(target), format="PNG")
        return target, {"pixel_rect": coords, "source_size": [width, height],
                        "derived_sha256": sha256_file(target)}
    except (OSError, ValueError) as exc:
        raise BuildError("cannot crop slide %d source image: %s" % (position, exc))


def add_image_contain(slide, asset, box, image_module):
    left, top, width, height = box
    if min(width, height) <= 0:
        raise BuildError("image placement has nonpositive dimensions")
    try:
        with image_module.open(str(asset)) as source:
            pixels = source.size
    except OSError as exc:
        raise BuildError("cannot read sourced image %s: %s" % (asset, exc))
    ratio = pixels[0] / float(pixels[1])
    box_ratio = width / float(height)
    if ratio >= box_ratio:
        placed_width = width
        placed_height = int(round(width / ratio))
        picture = slide.shapes.add_picture(str(asset), left, top + (height - placed_height) // 2,
                                           width=placed_width)
    else:
        placed_height = height
        placed_width = int(round(height * ratio))
        picture = slide.shapes.add_picture(str(asset), left + (width - placed_width) // 2, top,
                                           height=placed_height)
    return picture, {"source_pixels": list(pixels), "placement_emu": [int(picture.left), int(picture.top),
                     int(picture.width), int(picture.height)], "aspect_ratio_preserved": True}


def render_pdf_region(source, region, work_dir, position):
    """Render the exact source page rectangle, including all local axes and labels."""
    try:
        import pymupdf
    except ImportError as exc:
        raise DependencyError("PyMuPDF is required for a source PDF exhibit") from exc
    if not isinstance(region, dict):
        raise BuildError("pdf_region requires page and top-left PDF-point bbox")
    page_number, values = region.get("page"), region.get("bbox")
    if type(page_number) is not int or not isinstance(values, list) or len(values) != 4 or any(
            type(value) not in (float, int) for value in values):
        raise BuildError("pdf_region requires integer page and four numeric coordinates")
    with pymupdf.open(source["path"]) as doc:
        if not 1 <= page_number <= len(doc):
            raise BuildError("PDF exhibit page does not exist")
        page = doc[page_number - 1]
        box = pymupdf.Rect(values)
        if box.is_empty or box.is_infinite or not page.rect.contains(box):
            raise BuildError("PDF exhibit bbox must lie inside the cited page")
        path = Path(work_dir) / f"slide-{position:02d}-page-{page_number}.png"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(page.get_pixmap(clip=box, dpi=180, alpha=False).tobytes("png"))
    return path


def add_native_table(slide, table_spec, box, util):
    if not isinstance(table_spec, dict):
        raise BuildError("editable_table requires visual.table with headers and rows")
    headers = table_spec.get("headers")
    rows = table_spec.get("rows")
    if (not isinstance(headers, list) or not headers or any(not nonempty(cell) for cell in headers)
            or not isinstance(rows, list)):
        raise BuildError("editable_table headers must be nonempty strings and rows must be a list")
    width = len(headers)
    for row in rows:
        if not isinstance(row, list) or len(row) != width:
            raise BuildError("editable_table rows must have the same number of cells as headers")
    left, top, box_width, box_height = box
    preferred = util.Inches(0.47) * (len(rows) + 1)
    box_height = min(box_height, preferred)
    graphic = slide.shapes.add_table(len(rows) + 1, width, left, top, box_width, box_height)
    table = graphic.table
    for row_index, values in enumerate([headers] + rows):
        for column, value in enumerate(values):
            cell = table.cell(row_index, column)
            cell.text = str(value)
            for paragraph in cell.text_frame.paragraphs:
                for run in paragraph.runs:
                    run.font.size = util.Pt(14)
    return graphic


def add_callout(slide, spec, slide_width, slide_height, util, enum_shapes):
    if not isinstance(spec, dict) or not nonempty(spec.get("text")):
        raise BuildError("each callout requires nonempty text")
    try:
        values = [float(spec[key]) for key in ("x", "y", "w", "h")]
    except (KeyError, TypeError, ValueError):
        raise BuildError("callout x/y/w/h must be numeric fractions of the slide")
    x, y, width, height = values
    if x < 0 or y < 0 or width <= 0 or height <= 0 or x + width > 1 or y + height > 1:
        raise BuildError("callout fractions must stay within slide bounds")
    shape = slide.shapes.add_shape(enum_shapes.MSO_SHAPE.ROUNDED_RECTANGLE,
                                   int(x * slide_width), int(y * slide_height),
                                   int(width * slide_width), int(height * slide_height))
    shape.text_frame.clear()
    shape.text_frame.word_wrap = True
    shape.text_frame.paragraphs[0].text = spec["text"]
    for paragraph in shape.text_frame.paragraphs:
        for run in paragraph.runs:
            run.font.size = util.Pt(16)
    return shape


def notes_text(slide):
    notes = slide["notes"]
    lines = ["Transition", notes["transition"], "", "Emphasis", notes["emphasis"], "",
             "Backup", notes["backup"]]
    locators = []
    limitations = []
    for entry in slide.get("evidence", []):
        locators.append("%s, PDF p. %s, %s, %s" %
                        (entry["source_id"], entry["pdf_page"], entry.get("section", ""), entry.get("object", "")))
        if nonempty(entry.get("limitations")):
            limitations.append(entry["limitations"])
    lines.extend(["", "Evidence locators", "\n".join(locators)])
    if limitations:
        lines.extend(["", "Limitations", "\n".join(limitations)])
    if nonempty(slide.get("uncertainty")):
        lines.extend(["", "Unresolved", slide["uncertainty"]])
    visual = slide.get("visual", {})
    if isinstance(visual, dict) and nonempty(visual.get("limitation")):
        lines.extend(["", "Visual limitation", visual["limitation"]])
    return "\n".join(lines)


def citation_text(slide):
    citations = []
    for entry in slide.get("evidence", []):
        value = "%s p.%s %s" % (entry["source_id"], entry["pdf_page"], entry.get("object", ""))
        if value not in citations:
            citations.append(value)
    return "Sources: " + "; ".join(citations)


def shape_inventory(slide):
    records = []
    for shape in slide.shapes:
        text = shape.text if getattr(shape, "has_text_frame", False) else ""
        records.append({"shape_id": int(shape.shape_id), "shape_name": shape.name,
                        "shape_type": enum_name(shape.shape_type),
                        "placeholder": placeholder_record(shape),
                        "text_fingerprint": text_fingerprint(text),
                        "bounds_emu": [int(shape.left), int(shape.top), int(shape.width), int(shape.height)]})
    return records


def remove_template_slides(prs):
    # Remove only slide relationships/slide IDs. Masters, layouts, theme and footer
    # definitions remain those of the supplied template.
    slide_ids = prs.slides._sldIdLst
    count = 0
    for slide_id in list(slide_ids):
        relationship_id = slide_id.rId
        slide_ids.remove(slide_id)
        prs.part.drop_rel(relationship_id)
        count += 1
    return count


def normalize_potx_copy(path):
    """Make only the copied POTX main content type openable as a presentation."""
    old_type = b"application/vnd.openxmlformats-officedocument.presentationml.template.main+xml"
    new_type = b"application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"
    with zipfile.ZipFile(str(path), "r") as source:
        infos = [info for info in source.infolist() if not info.is_dir()]
        payloads = {info.filename: source.read(info.filename) for info in infos}
    content = payloads.get("[Content_Types].xml", b"")
    if content.count(old_type) != 1:
        raise BuildError("POTX main document content type is absent or ambiguous")
    payloads["[Content_Types].xml"] = content.replace(old_type, new_type)
    fd, temporary = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    os.close(fd)
    try:
        with zipfile.ZipFile(temporary, "w") as target:
            for info in infos:
                target.writestr(info, payloads[info.filename])
        os.replace(temporary, str(path))
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def restore_template_parts(output, template):
    """Restore exact template-owned master/layout/theme XML and relationships.

    python-pptx can normalize XML on save. Restoring these unmodified template parts
    keeps lineage byte-auditable; newly added slides still relate to those layouts.
    """
    prefixes = ("ppt/slideMasters/", "ppt/slideLayouts/", "ppt/theme/")
    with zipfile.ZipFile(str(template), "r") as source, zipfile.ZipFile(str(output), "r") as built:
        source_infos = {info.filename: info for info in source.infolist() if not info.is_dir()}
        built_infos = {info.filename: info for info in built.infolist() if not info.is_dir()}
        protected = {name for name in source_infos if name.startswith(prefixes)}
        extras = sorted(name for name in built_infos if name.startswith(prefixes) and name not in protected)
        # python-pptx may create a notes master and its private supporting theme when
        # a minimal template has no notes master. That is not a replacement slide
        # theme; slide masters/layouts must still come exclusively from the template.
        unsafe = [name for name in extras if not name.startswith("ppt/theme/")]
        if unsafe or (extras and not any(name.startswith("ppt/notesMasters/") for name in built_infos)):
            raise BuildError("builder introduced non-template master/layout parts or an orphaned theme: %s" % extras)
        fd, temporary = tempfile.mkstemp(prefix=output.name + ".", suffix=".tmp", dir=str(output.parent))
        os.close(fd)
        try:
            with zipfile.ZipFile(temporary, "w") as target:
                written = set()
                for name, info in built_infos.items():
                    if name in protected:
                        data = source.read(name)
                        output_info = source_infos[name]
                    else:
                        data = built.read(name)
                        output_info = info
                    if name == "[Content_Types].xml" and template.suffix.casefold() == ".potx":
                        old_type = b"application/vnd.openxmlformats-officedocument.presentationml.template.main+xml"
                        new_type = b"application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"
                        if data.count(old_type) == 1:
                            data = data.replace(old_type, new_type)
                        elif new_type not in data:
                            raise BuildError("POTX/PPTX main document content type is absent or ambiguous")
                    target.writestr(output_info, data)
                    written.add(name)
                for name in sorted(protected - written):
                    target.writestr(source_infos[name], source.read(name))
            # Windows cannot atomically replace an archive that is still open.
            built.close()
            source.close()
            os.replace(temporary, str(output))
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
    return {"restored": sorted(protected), "added_supporting_parts": extras}


def normalize_pptx_package(output):
    """Normalize ZIP and core-property metadata for byte-identical fresh builds."""
    with zipfile.ZipFile(str(output), "r") as source:
        payloads = {info.filename: source.read(info.filename) for info in source.infolist() if not info.is_dir()}
    core_name = "docProps/core.xml"
    if core_name in payloads:
        core = ET.fromstring(payloads[core_name])
        ns = {
            "cp": "http://schemas.openxmlformats.org/package/2006/metadata/core-properties",
            "dcterms": "http://purl.org/dc/terms/",
        }
        for prefix, uri in ns.items():
            ET.register_namespace(prefix, uri)
        for tag in ("created", "modified"):
            element = core.find("dcterms:" + tag, ns)
            if element is not None:
                element.text = "2000-01-01T00:00:00Z"
        revision = core.find("cp:revision", ns)
        if revision is not None:
            revision.text = "1"
        payloads[core_name] = ET.tostring(core, encoding="utf-8", xml_declaration=True)
    fd, temporary = tempfile.mkstemp(prefix=output.name + ".", suffix=".tmp", dir=str(output.parent))
    os.close(fd)
    try:
        with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as target:
            for name in sorted(payloads):
                info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                info.create_system = 0
                info.external_attr = 0
                target.writestr(info, payloads[name])
        os.replace(temporary, str(output))
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return {"zip_timestamp": "1980-01-01T00:00:00Z", "core_timestamp": "2000-01-01T00:00:00Z", "entries": len(payloads)}


def build_deck(plan_path, template_path, output_path, resolved_plan_path, report_path,
               overwrite=False):
    plan = load_json(plan_path)
    validate_plan(plan)
    template = Path(template_path).resolve()
    output = Path(output_path).resolve()
    if template == output:
        raise BuildError("output PPTX must differ from the immutable template")
    if not template.is_file():
        raise BuildError("actual template does not exist: %s" % template)
    if output.exists() and not overwrite:
        raise BuildError("output exists; use --overwrite only for a deliberate rebuild: %s" % output)
    pptx, util, enum_text, enum_shapes, image_module = require_pptx()
    template_hash = sha256_file(template)
    declared_template_hash = plan.get("constraints", {}).get("template_sha256")
    if declared_template_hash and declared_template_hash != template_hash:
        raise BuildError("template SHA-256 differs from constraints.template_sha256")
    output.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(str(template), str(output))
    if template.suffix.casefold() == ".potx":
        normalize_potx_copy(output)
    work_dir = output.parent / (output.stem + "-assets")
    try:
        prs = pptx.Presentation(str(output))
        inventory = inventory_template(prs)
        if not prs.slide_layouts:
            raise BuildError("template exposes no real slide layouts")
        removed = remove_template_slides(prs)
        resolved = copy.deepcopy(plan)
        slide_reports = []
        for position, slide_plan in enumerate(resolved["slides"], 1):
            layout = choose_layout(prs, slide_plan)
            slide = prs.slides.add_slide(layout)
            title = find_placeholder(slide, "title", declared_idx(slide_plan, "title"))
            action_title = slide_plan.get("action_title") or slide_plan["claim"]
            set_title(title, action_title)
            if slide_plan.get("role") != "title" and len(action_title) > 44:
                # Avoid three lines in a two-line inherited heading box.
                for run in title.text_frame.paragraphs[0].runs:
                    run.font.size = util.Pt(29)
            body = find_placeholder(slide, "body", declared_idx(slide_plan, "body"))
            # SUBTITLE is preferred for a title slide; otherwise avoid filling it as body.
            if body is not None and slide_plan.get("role") != "title" and \
                    enum_name(body.placeholder_format.type) == "SUBTITLE":
                body = None
            citation_top = int(prs.slide_height - util.Inches(0.72))
            fallback = [int(util.Inches(0.65)), int(util.Inches(1.45)),
                        int(prs.slide_width - util.Inches(1.3)),
                        int(citation_top - util.Inches(1.55))]
            if body is None and (slide_plan.get("bullets") or slide_plan.get("visual", {}).get("kind", "none")
                                 in ("none", "editable_text")):
                left, top, width, height = fallback
                body = slide.shapes.add_textbox(left, top, width, height)
            visual = slide_plan.get("visual", {"kind": "none"})
            kind = visual.get("kind", "none")
            has_visual = kind not in ("none", "editable_text")
            if body is not None:
                # Template layouts may place the content placeholder above the
                # title (e.g. vertical picture layouts). Allocate a clear body lane.
                title_bottom = int(title.top + title.height + util.Inches(0.12))
                if int(body.top) < title_bottom:
                    body.top = max(fallback[1], title_bottom)
                    body.height = max(1, citation_top - int(body.top) - int(util.Inches(0.08)))
            if has_visual:
                content_purpose = "picture" if kind in ("source_figure", "source_crop", "source_formula_image") else "table"
                content = find_placeholder(slide, content_purpose, declared_idx(slide_plan, content_purpose))
                if content is not None and body is not None and content.shape_id == body.shape_id:
                    content = None
                visual_box = box_for(content, fallback)
                if body is not None and slide_plan.get("bullets"):
                    # Keep the title and the two content columns independent.
                    top = max(fallback[1], int(title.top + title.height + util.Inches(0.12)))
                    height = citation_top - top - int(util.Inches(0.08))
                    if height < util.Inches(1):
                        raise BuildError("selected layout leaves no usable content area under the title")
                    body.left, body.top, body.width, body.height = (
                        fallback[0], top, int(prs.slide_width * 0.39), height)
                    visual_box = [int(prs.slide_width * 0.50), top, int(prs.slide_width * 0.44), height]
                shrink_bottom(body, citation_top - int(util.Inches(0.05)))
                visual_box[3] = min(visual_box[3], citation_top - visual_box[1] - int(util.Inches(0.05)))
            else:
                visual_box = None
                shrink_bottom(body, citation_top - int(util.Inches(0.05)))
            if body is not None:
                set_body(body, slide_plan.get("bullets", []), slide_plan["audience_takeaway"], util)
            visual_report = {"kind": kind, "native": False}
            if kind in ("source_figure", "source_crop", "source_formula_image"):
                if visual.get("pdf_region") is not None:
                    source = next(s for s in resolved["sources"] if s["source_id"] == visual["source_id"])
                    visual["asset_path"] = str(render_pdf_region(source, visual["pdf_region"], work_dir, position))
                asset, crop_report = crop_source(visual["asset_path"], visual.get("crop"), work_dir,
                                                 position, image_module)
                if visual.get("asset_sha256") and sha256_file(visual["asset_path"]) != visual["asset_sha256"]:
                    raise BuildError("slide %d visual asset SHA-256 differs from plan" % position)
                picture, placement = add_image_contain(slide, asset, visual_box, image_module)
                visual_report.update({"shape_id": int(picture.shape_id), "placement": placement,
                                      "crop": crop_report, "distortion": "none; contain fit with one free dimension"})
            elif kind == "editable_table":
                table = add_native_table(slide, visual.get("table", slide_plan.get("table")), visual_box, util)
                visual_report.update({"shape_id": int(table.shape_id), "native": True, "editable": True})
            elif kind in ("none", "editable_text"):
                visual_report.update({"native": kind == "editable_text", "editable": True})
            else:
                raise BuildError("slide %d unsupported visual kind %r; no substitute was invented" % (position, kind))
            callouts = slide_plan.get("callouts", visual.get("callouts", []))
            if not isinstance(callouts, list):
                raise BuildError("slide %d callouts must be a list" % position)
            callout_ids = [int(add_callout(slide, item, prs.slide_width, prs.slide_height,
                                           util, enum_shapes).shape_id) for item in callouts]
            citation = slide.shapes.add_textbox(int(util.Inches(0.5)), citation_top,
                                                int(prs.slide_width - util.Inches(1.0)),
                                                int(util.Inches(0.3)))
            citation.text_frame.clear()
            citation.text_frame.paragraphs[0].text = citation_text(slide_plan)
            for run in citation.text_frame.paragraphs[0].runs:
                run.font.size = util.Pt(10)
            actual_notes = notes_text(slide_plan)
            slide.notes_slide.notes_text_frame.text = actual_notes
            slide_plan["layout_part"] = layout_part(layout)
            slide_plan["placeholders"] = [
                {"idx": int(shape.placeholder_format.idx),
                 "type": enum_name(shape.placeholder_format.type),
                 "purpose": ("title" if shape.shape_id == title.shape_id else
                             "body" if body is not None and shape.shape_id == body.shape_id else "content")}
                for shape in slide.placeholders
            ]
            slide_plan["status"] = "built"
            slide_reports.append({"slide_number": position, "layout_name": layout.name,
                                  "layout_part": layout_part(layout), "visual": visual_report,
                                  "callout_shape_ids": callout_ids, "notes_sha256": sha256_bytes(actual_notes.encode("utf-8")),
                                  "shapes": shape_inventory(slide)})
        prs.save(str(output))
        protected = restore_template_parts(output, template)
        normalized = normalize_pptx_package(output)
        if sha256_file(template) != template_hash:
            raise BuildError("immutable template changed during build")
        with zipfile.ZipFile(str(output), "r") as archive:
            if archive.testzip():
                raise BuildError("built PPTX has a corrupt ZIP member")
        atomic_json(resolved_plan_path, resolved)
        report = {
            "schema_version": "1.0",
            "status": "built",
            "scope": "editable PPTX generation only; rendering and scientific/visual review are separate",
            "dependencies": {"python-pptx": getattr(pptx, "__version__", "unknown"),
                             "Pillow": getattr(image_module, "__version__", "unknown")},
            "template": {"path": str(template), "sha256": template_hash},
            "output": {"path": str(output), "sha256": sha256_file(output), "bytes": output.stat().st_size,
                       "potx_converted_to_presentation": template.suffix.casefold() == ".potx"},
            "resolved_plan": str(Path(resolved_plan_path).resolve()),
            "template_inventory": inventory,
            "removed_template_slide_count": removed,
            "restored_template_parts": protected["restored"],
            "added_notes_supporting_parts": protected["added_supporting_parts"],
            "deterministic_package": normalized,
            "slides": slide_reports,
            "limitations": ["Layout selection is deterministic but still requires rendered visual review.",
                            "Template sections or macros in unusual packages require separate compatibility review."]
        }
        atomic_json(report_path, report)
        return report
    except Exception:
        # Keep a real partial package for diagnosis, but never write a successful report.
        if output.exists() and not zipfile.is_zipfile(str(output)):
            output.unlink()
        raise


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", required=True, help="input evidence_map.json")
    parser.add_argument("--template", required=True, help="actual supplied PPTX template")
    parser.add_argument("--output", required=True, help="editable PPTX destination; never the template")
    parser.add_argument("--resolved-plan", required=True, help="write actual layout/placeholder bindings")
    parser.add_argument("--build-report", required=True)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args(argv)
    try:
        report = build_deck(args.plan, args.template, args.output, args.resolved_plan,
                            args.build_report, args.overwrite)
        print(json.dumps({"status": report["status"], "output": report["output"],
                          "resolved_plan": report["resolved_plan"]}, ensure_ascii=True, indent=2))
        return 0
    except DependencyError as exc:
        print("build_deck: DEPENDENCY ERROR: %s" % exc, file=sys.stderr)
        return 2
    except (BuildError, OSError, ValueError, zipfile.BadZipFile) as exc:
        print("build_deck: ERROR: %s" % str(exc).encode("ascii", "backslashreplace").decode("ascii"), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
