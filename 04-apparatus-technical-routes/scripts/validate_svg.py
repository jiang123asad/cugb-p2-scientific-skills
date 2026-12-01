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


def normalized_text(element):
    return " ".join("".join(element.itertext()).split()).casefold()


def has_ancestor(element, ancestor, parents):
    current = element
    while current is not None:
        if current is ancestor:
            return True
        current = parents.get(current)
    return False


def check_group_sources(group_id, group, item, errors):
    expected_sources = {loc.get("source_id") for loc in item.get("source_locators", [])
                        if isinstance(loc, dict) and loc.get("source_id")}
    actual_sources = {value for value in re.split(r"[\s,]+", group.attrib.get("data-source-ids", "").strip()) if value}
    if not actual_sources:
        errors.append(group_id + ": data-source-ids is required")
    elif not expected_sources.issubset(actual_sources):
        errors.append(group_id + ": data-source-ids omit " + ", ".join(sorted(expected_sources - actual_sources)))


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
    parents = {child: parent for parent in root.iter() for child in parent}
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
            for collection, prefix, layer_id in (("entities", "entity-", "layer-entities"),
                                                 ("connections", "connection-", "layer-connections"),
                                                 ("flows", "flow-", "layer-connections"),
                                                 ("steps", "step-", "layer-steps")):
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
                    check_group_sources(group_id, group, item, errors)
                    layer = groups.get(layer_id)
                    if layer is not None and not has_ancestor(group, layer, parents):
                        errors.append(group_id + ": must be inside " + layer_id)
                    label = item.get("label")
                    if collection in {"entities", "steps", "flows"} and isinstance(label, str) and label.strip():
                        if label.strip().casefold() not in normalized_text(group):
                            errors.append(group_id + ": visible text does not contain its exact IR label")
                    if collection == "connections" and item.get("crosses_subsystem") is True:
                        if group.get("data-crosses-subsystem") != "true":
                            errors.append(group_id + ": cross-subsystem path needs data-crosses-subsystem=true")
                    if collection == "entities":
                        for port in item.get("ports", []):
                            if not isinstance(port, dict) or not isinstance(port.get("id"), str):
                                continue
                            port_group_id = "port-" + port["id"]
                            port_group = groups.get(port_group_id)
                            if port_group is None:
                                errors.append("IR port lacks SVG group: " + port_group_id)
                                continue
                            check_group_sources(port_group_id, port_group, port, errors)
                            if not has_ancestor(port_group, group, parents):
                                errors.append(port_group_id + ": must be nested inside entity-" + item["id"])
                            port_label = port.get("label")
                            if isinstance(port_label, str) and port_label.strip():
                                if port_label.strip().casefold() not in normalized_text(group):
                                    errors.append(port_group_id + ": owning entity does not show exact port label " + repr(port_label))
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
