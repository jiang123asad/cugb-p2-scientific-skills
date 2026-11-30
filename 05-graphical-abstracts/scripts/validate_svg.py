#!/usr/bin/env python3
"""Validate layered one-page graphical-abstract SVG and PNG/PDF containers.

Example:
  python validate_svg.py graphical_abstract.svg --ir ir.json \
    --png graphical_abstract.png --pdf graphical_abstract.pdf \
    --expect-width 1200 --expect-height 675 --png-size 1200x675

Exit 0: checks passed; 1: validation failed; 2: input/usage error.
This uses only the standard library. Container checks do not replace rendering,
visual inspection, reading-order review, or scientific claim review.
"""
import argparse
import json
import re
import struct
import sys
import xml.etree.ElementTree as ET
import zlib

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def local_name(tag):
    return tag.rsplit("}", 1)[-1]


def no_duplicate_keys(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("duplicate JSON key: %s" % key)
        out[key] = value
    return out


def check_png(path):
    """Return (width,height) after chunk, CRC, and required-chunk checks."""
    with open(path, "rb") as handle:
        content = handle.read()
    if not content.startswith(PNG_SIGNATURE):
        raise ValueError("PNG signature is missing")
    offset = len(PNG_SIGNATURE)
    chunks = []
    dimensions = None
    while offset < len(content):
        if offset + 12 > len(content):
            raise ValueError("truncated PNG chunk")
        length = struct.unpack(">I", content[offset:offset + 4])[0]
        kind = content[offset + 4:offset + 8]
        end = offset + 12 + length
        if end > len(content):
            raise ValueError("truncated PNG " + repr(kind) + " chunk")
        payload = content[offset + 8:offset + 8 + length]
        expected_crc = struct.unpack(">I", content[offset + 8 + length:end])[0]
        actual_crc = zlib.crc32(kind + payload) & 0xffffffff
        if expected_crc != actual_crc:
            raise ValueError("PNG CRC mismatch in " + repr(kind))
        chunks.append(kind)
        if kind == b"IHDR":
            if length != 13 or dimensions is not None:
                raise ValueError("invalid PNG IHDR")
            dimensions = struct.unpack(">II", payload[:8])
            if dimensions[0] < 1 or dimensions[1] < 1:
                raise ValueError("PNG dimensions must be positive")
        offset = end
        if kind == b"IEND":
            if length != 0:
                raise ValueError("invalid PNG IEND")
            break
    if not chunks or chunks[0] != b"IHDR" or dimensions is None:
        raise ValueError("PNG IHDR must be first")
    if b"IDAT" not in chunks or b"IEND" not in chunks:
        raise ValueError("PNG requires IDAT and IEND")
    return dimensions


def check_pdf(path):
    with open(path, "rb") as handle:
        content = handle.read()
    if len(content) < 100 or not content.startswith(b"%PDF-"):
        raise ValueError("PDF header is missing or file is too small")
    if b"%%EOF" not in content[-2048:]:
        raise ValueError("PDF EOF marker is missing near end of file")
    if b"/Root" not in content and b"/Pages" not in content:
        raise ValueError("PDF has no visible Root/Pages objects; render may be invalid")


def parse_size(value):
    match = re.match(r"^([1-9][0-9]*)x([1-9][0-9]*)$", value)
    if not match:
        raise argparse.ArgumentTypeError("size must be WIDTHxHEIGHT with positive integers")
    return int(match.group(1)), int(match.group(2))


def mapping_identifier(mapping, position):
    """Return an explicit mapping ID or a backward-compatible declared-field alias."""
    explicit = mapping.get("id", mapping.get("mapping_id"))
    if isinstance(explicit, str) and explicit.strip():
        return explicit.strip()
    element_id, evidence_id = mapping.get("element_id"), mapping.get("evidence_id")
    if isinstance(element_id, str) and element_id and isinstance(evidence_id, str) and evidence_id:
        return "%s:%s" % (element_id, evidence_id)
    return None


def visible_text(element):
    return " ".join("".join(element.itertext()).split()) if element is not None else ""


def contains_unit(text, unit):
    if not isinstance(unit, str) or not unit:
        return False
    return re.search(r"(?<![\w])" + re.escape(unit) + r"(?![\w])", text, re.UNICODE) is not None


def validate_data_mappings(root, ir):
    """Cross-check SVG visual metadata against declared IR data mappings.

    This deliberately checks declared metadata and visible text, not automatic layout.
    Legacy mappings without an ID use the declared ``element_id:evidence_id`` alias.
    """
    errors = []
    by_id = {}
    for element in root.iter():
        element_id = element.get("id")
        if element_id:
            by_id[element_id] = element
    visuals = ir.get("visual_elements", [])
    mappings = ir.get("data_mappings", [])
    if not isinstance(visuals, list) or not isinstance(mappings, list):
        return ["visual_elements and data_mappings must be arrays for SVG cross-validation"]
    mapping_by_id = {}
    mappings_by_visual = {}
    for position, mapping in enumerate(mappings):
        if not isinstance(mapping, dict):
            continue
        mapping_id = mapping_identifier(mapping, position)
        where = "data_mappings[%d]" % position
        if mapping_id is None:
            errors.append(where + ": requires id/mapping_id or element_id plus evidence_id for SVG linkage")
            continue
        if mapping_id in mapping_by_id:
            errors.append(where + ": duplicate SVG data mapping identifier " + mapping_id)
            continue
        mapping_by_id[mapping_id] = mapping
        mappings_by_visual.setdefault(mapping.get("element_id"), []).append((mapping_id, mapping))
    for visual in visuals:
        if not isinstance(visual, dict) or not isinstance(visual.get("id"), str):
            continue
        visual_id = visual["id"]
        group = by_id.get("visual-" + visual_id)
        if group is None:
            continue  # The existing IR-element presence check reports this once.
        where = "visual-" + visual_id
        encoding = visual.get("encoding")
        declared_encoding = group.get("data-encoding")
        if declared_encoding is not None and declared_encoding != encoding:
            errors.append(where + ": data-encoding differs from IR encoding " + repr(encoding))
        associated = mappings_by_visual.get(visual_id, [])
        expected_ids = {mapping_id for mapping_id, _ in associated}
        actual_ids = {item for item in re.split(r"[\s,]+", group.get("data-mapping-ids", "").strip()) if item}
        if encoding == "quantitative":
            if not associated:
                errors.append(where + ": quantitative visual has no declared data_mappings")
            if actual_ids != expected_ids:
                errors.append(where + ": data-mapping-ids must exactly match declared mappings; expected %s, found %s" %
                             (", ".join(sorted(expected_ids)) or "<none>", ", ".join(sorted(actual_ids)) or "<none>"))
            channel = group.get("data-channel", group.get("data-visual-channel"))
            if not channel:
                errors.append(where + ": quantitative visual requires data-channel")
            elif channel != visual.get("visual_channel"):
                errors.append(where + ": data-channel %r differs from visual_channel %r" % (channel, visual.get("visual_channel")))
            for mapping_id, mapping in associated:
                if mapping.get("channel") != visual.get("visual_channel"):
                    errors.append(where + ": mapping " + mapping_id + " channel differs from the declared visual channel")
            legend_id = visual.get("legend_id")
            legend = None
            if isinstance(legend_id, str):
                for candidate in (legend_id, "legend-" + legend_id, "legend-item-" + legend_id):
                    if candidate in by_id:
                        legend = by_id[candidate]
                        break
            if legend is None:
                errors.append(where + ": quantitative visual lacks its declared legend " + repr(legend_id))
            legend_text = visible_text(legend)
            visual_and_legend_text = (visible_text(group) + " " + legend_text).strip()
            for mapping_id, mapping in associated:
                label = mapping.get("legend_label")
                if not isinstance(label, str) or not label.strip() or label.strip() not in legend_text:
                    errors.append(where + ": legend for mapping " + mapping_id + " must visibly contain label " + repr(label))
                unit = mapping.get("unit")
                if not contains_unit(visual_and_legend_text, unit):
                    errors.append(where + ": mapping " + mapping_id + " unit " + repr(unit) + " is not visibly shown in the visual or legend")
        elif encoding == "schematic":
            if associated:
                errors.append(where + ": schematic visual must not link quantitative data_mappings")
            if actual_ids:
                errors.append(where + ": schematic visual must not have data-mapping-ids")
            for attribute in ("data-value", "data-unit", "data-scale", "data-domain", "data-range"):
                if group.get(attribute) is not None:
                    errors.append(where + ": schematic visual must not masquerade as a measurement using " + attribute)
            if group.get("data-quantitative", "").lower() == "true":
                errors.append(where + ": schematic visual must not declare data-quantitative=true")
    return errors


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("svg", help="Final layered graphical-abstract SVG")
    parser.add_argument("--ir", help="Validated graphical abstract IR JSON")
    parser.add_argument("--png", help="Actually rendered PNG preview")
    parser.add_argument("--pdf", help="Actually rendered PDF preview")
    parser.add_argument("--expect-width", help="Required literal SVG width, e.g. 1200 or 180mm")
    parser.add_argument("--expect-height", help="Required literal SVG height, e.g. 675 or 100mm")
    parser.add_argument("--png-size", type=parse_size, help="Required PNG dimensions WIDTHxHEIGHT")
    parser.add_argument("--require-group", action="append", default=[], help="Additional required group ID; repeatable")
    args = parser.parse_args(argv)
    errors = []
    try:
        tree = ET.parse(args.svg)
    except (OSError, ET.ParseError) as exc:
        print("INPUT ERROR: cannot parse SVG: %s" % exc, file=sys.stderr)
        return 2
    root = tree.getroot()
    if local_name(root.tag) != "svg":
        errors.append("root element is not svg")
    ids = []
    groups = {}
    text_count = 0
    for element in root.iter():
        name = local_name(element.tag)
        element_id = element.attrib.get("id")
        if element_id:
            ids.append(element_id)
        if name == "g" and element_id:
            groups[element_id] = element
        if name == "text" and "".join(element.itertext()).strip():
            text_count += 1
        if name in {"script", "foreignObject"}:
            errors.append(name + " is not allowed in the portable editable deliverable")
        for attribute, value in element.attrib.items():
            if local_name(attribute) == "href" and value and not value.startswith(("#", "data:")):
                errors.append("external/nonembedded href is not self-contained: " + value)
    duplicates = sorted({item for item in ids if ids.count(item) > 1})
    if duplicates:
        errors.append("duplicate SVG IDs: " + ", ".join(duplicates))
    view_box = root.attrib.get("viewBox")
    try:
        values = [float(item) for item in re.split(r"[\s,]+", view_box.strip())] if view_box else []
        if len(values) != 4 or values[2] <= 0 or values[3] <= 0:
            raise ValueError()
    except ValueError:
        errors.append("viewBox must contain min-x min-y positive-width positive-height")
    if text_count == 0:
        errors.append("no nonempty editable SVG text element found")
    for attribute, expected in (("width", args.expect_width), ("height", args.expect_height)):
        if expected is not None and root.attrib.get(attribute, "").strip() != expected.strip():
            errors.append("SVG %s must be exactly %r, found %r" % (attribute, expected, root.attrib.get(attribute)))
    required_groups = {"layer-panels", "layer-arrows", "layer-labels", "layer-legend"}
    required_groups.update(args.require_group)
    for group_id in sorted(required_groups):
        if group_id not in groups:
            errors.append("required named group is missing: " + group_id)

    if args.ir:
        try:
            with open(args.ir, "r", encoding="utf-8") as handle:
                ir = json.load(handle, object_pairs_hook=no_duplicate_keys)
            if not isinstance(ir.get("canvas"), dict) or ir["canvas"].get("page_count") != 1:
                errors.append("IR canvas.page_count must be exactly 1")
            for collection, prefix in (("panels", "panel-"), ("visual_elements", "visual-")):
                items = ir.get(collection, [])
                if not isinstance(items, list):
                    errors.append("IR " + collection + " is not an array")
                    continue
                for item in items:
                    if not isinstance(item, dict) or not isinstance(item.get("id"), str):
                        errors.append("IR " + collection + " contains an item without string id")
                        continue
                    group_id = prefix + item["id"]
                    group = groups.get(group_id)
                    if group is None:
                        errors.append("IR element lacks SVG group: " + group_id)
                        continue
                    expected_sources = {loc.get("source_id") for loc in item.get("source_locators", [])
                                        if isinstance(loc, dict) and loc.get("source_id")}
                    actual_sources = {entry for entry in re.split(r"[\s,]+", group.attrib.get("data-source-ids", "").strip()) if entry}
                    if not actual_sources:
                        errors.append(group_id + ": data-source-ids is required")
                    elif not expected_sources.issubset(actual_sources):
                        errors.append(group_id + ": data-source-ids omit " + ", ".join(sorted(expected_sources - actual_sources)))
            errors.extend(validate_data_mappings(root, ir))
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            errors.append("cannot read IR: %s" % exc)

    if args.png or args.png_size:
        if not args.png:
            errors.append("--png-size requires --png")
        else:
            try:
                dimensions = check_png(args.png)
                if args.png_size and dimensions != args.png_size:
                    errors.append("PNG dimensions must be %dx%d, found %dx%d" %
                                  (args.png_size[0], args.png_size[1], dimensions[0], dimensions[1]))
            except (OSError, ValueError, struct.error) as exc:
                errors.append("invalid PNG %s: %s" % (args.png, exc))
    if args.pdf:
        try:
            check_pdf(args.pdf)
        except (OSError, ValueError) as exc:
            errors.append("invalid PDF %s: %s" % (args.pdf, exc))

    for error in errors:
        print("ERROR: " + error, file=sys.stderr)
    if errors:
        print("FAIL: %d export/source error(s)" % len(errors), file=sys.stderr)
        return 1
    print("PASS: layered one-page SVG structure and supplied preview containers; visual/scientific review still required")
    return 0


if __name__ == "__main__":
    sys.exit(main())
