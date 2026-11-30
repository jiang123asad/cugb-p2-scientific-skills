#!/usr/bin/env python3
"""Validate layered apparatus SVG and real PNG/PDF preview containers.

Example:
  python validate_svg.py figure.svg --ir ir.json --png figure.png \
    --pdf figure.pdf --expect-width 1200 --expect-height 800 \
    --png-size 1200x800

Exit 0: checks passed; 1: validation failed; 2: input/usage error.
This uses only the standard library. Container checks do not replace rendering,
visual inspection, or scientific/topological review.
"""
import argparse
import json
import math
import re
import struct
import sys
import xml.etree.ElementTree as ET
import zlib

from audit_layout import SvgGeometry, distance_to_box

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


def marker_value(element, name):
    value = element.get(name)
    if value is not None:
        return value.strip()
    for declaration in element.get("style", "").split(";"):
        property_name, separator, raw_value = declaration.partition(":")
        if separator and property_name.strip() == name:
            return raw_value.strip()
    return ""


def marker_reference(value):
    match = re.fullmatch(r"url\(\s*#([^\s)]+)\s*\)", value or "")
    return match.group(1) if match else None


def check_flow_direction(flow, group, geometry, boxes, marker_ids, tolerance, errors):
    """Require an end arrow and compare its path direction with IR from/to.

    Unsupported or missing port geometry remains the layout auditor's warning;
    this function never substitutes an entity bbox for a declared port.
    """
    flow_id = flow["id"]
    if flow.get("directed", True) is False:
        return
    element, ends = geometry.connector_with_element(group, allow_unsupported=True)
    if element is None:
        errors.append("flow-" + flow_id + ": directed flow lacks a supported line/path connector")
        return
    for child in group.iter():
        if local_name(child.tag) not in {"line", "path"}:
            continue
        marker_start = marker_value(child, "marker-start")
        if marker_start and marker_start.lower() != "none":
            errors.append("flow-" + flow_id + ": unexpected marker-start; direction must be shown only at the to end")
    marker_end = marker_value(element, "marker-end")
    if not marker_end or marker_end.lower() == "none":
        errors.append("flow-" + flow_id + ": directed flow requires marker-end on its connector")
        return
    marker_id = marker_reference(marker_end)
    if marker_id is None or marker_id not in marker_ids:
        errors.append("flow-" + flow_id + ": marker-end must reference an existing local SVG marker using url(#id)")
    if ends is None:
        return
    from_ref = flow.get("from") or {}
    to_ref = flow.get("to") or {}
    from_id = from_ref.get("entity_id")
    to_id = to_ref.get("entity_id")
    from_box = boxes.get(from_id)
    to_box = boxes.get(to_id)
    if from_ref.get("port_id"):
        from_box = geometry.port_box(from_id, from_ref["port_id"])[0]
    if to_ref.get("port_id"):
        to_box = geometry.port_box(to_id, to_ref["port_id"])[0]
    if from_box is None or to_box is None:
        return
    start, end = ends
    direct = distance_to_box(start, from_box) <= tolerance and distance_to_box(end, to_box) <= tolerance
    reverse = distance_to_box(start, to_box) <= tolerance and distance_to_box(end, from_box) <= tolerance
    if reverse and not direct:
        errors.append("flow-" + flow_id + ": marker-end path runs opposite to IR from/to")
    elif not direct:
        errors.append("flow-" + flow_id + ": marker-end connector does not attach to IR from/to")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("svg", help="Final layered SVG")
    parser.add_argument("--ir", help="Validated apparatus IR JSON")
    parser.add_argument("--png", help="Actually rendered PNG preview")
    parser.add_argument("--pdf", help="Actually rendered PDF preview")
    parser.add_argument("--expect-width", help="Required literal SVG width, e.g. 1200 or 180mm")
    parser.add_argument("--expect-height", help="Required literal SVG height, e.g. 800 or 100mm")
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
    required_groups = {"layer-entities", "layer-connections", "layer-steps", "layer-labels"}
    required_groups.update(args.require_group)
    for group_id in sorted(required_groups):
        if group_id not in groups:
            errors.append("required named group is missing: " + group_id)

    if args.ir:
        try:
            with open(args.ir, "r", encoding="utf-8") as handle:
                ir = json.load(handle, object_pairs_hook=no_duplicate_keys)
            geometry = SvgGeometry(root)
            boxes = {}
            for entity in ir.get("entities", []):
                if isinstance(entity, dict) and isinstance(entity.get("id"), str):
                    group = geometry.groups.get("entity-" + entity["id"])
                    boxes[entity["id"]] = geometry.bbox(group) if group is not None else None
            marker_ids = {element.get("id") for element in root.iter()
                          if local_name(element.tag) == "marker" and element.get("id")}
            canvas_values = [float(item) for item in re.split(r"[\s,]+", root.get("viewBox", "").strip()) if item]
            tolerance = (max(4.0, 0.02 * math.hypot(canvas_values[2], canvas_values[3]))
                         if len(canvas_values) == 4 else 4.0)
            for collection, prefix in (("entities", "entity-"), ("connections", "connection-"),
                                       ("flows", "flow-"), ("steps", "step-")):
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
                    actual_sources = {item for item in re.split(r"[\s,]+", group.attrib.get("data-source-ids", "").strip()) if item}
                    if not actual_sources:
                        errors.append(group_id + ": data-source-ids is required")
                    elif not expected_sources.issubset(actual_sources):
                        errors.append(group_id + ": data-source-ids omit " + ", ".join(sorted(expected_sources - actual_sources)))
                    if collection == "flows":
                        check_flow_direction(item, group, geometry, boxes, marker_ids, tolerance, errors)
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
    print("PASS: layered SVG structure and supplied preview containers; visual/scientific review still required")
    return 0


if __name__ == "__main__":
    sys.exit(main())
