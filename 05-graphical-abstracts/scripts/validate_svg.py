#!/usr/bin/env python3
"""Validate layered one-page graphical-abstract SVG and real PNG/PDF exports.

Example:
  python validate_svg.py graphical_abstract.svg --ir ir.json \
    --png graphical_abstract.png --pdf graphical_abstract.pdf \
    --expect-width 1200 --expect-height 675 --png-size 1200x675 \
    --export-checks export_checks.json

Exit 0: checks passed; 1: validation failed; 2: input/usage error.
This uses only the standard library. Container/hash checks do not replace visual
inspection, reading-order review, or scientific claim review.
"""
import argparse
import base64
import hashlib
import json
import math
import re
import struct
import sys
import xml.etree.ElementTree as ET
import zlib

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")
PNG_CHANNELS = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}
PNG_DEPTHS = {
    0: {1, 2, 4, 8, 16}, 2: {8, 16}, 3: {1, 2, 4, 8},
    4: {8, 16}, 6: {8, 16},
}


def local_name(tag):
    return tag.rsplit("}", 1)[-1]


def no_duplicate_keys(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("duplicate JSON key: %s" % key)
        out[key] = value
    return out


def reject_constant(value):
    raise ValueError("non-finite JSON number is not allowed: %s" % value)


def load_json(path):
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle, object_pairs_hook=no_duplicate_keys,
                         parse_constant=reject_constant)


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def check_png(path):
    """Return (width,height) after PNG structure, CRC and pixel-stream checks."""
    with open(path, "rb") as handle:
        content = handle.read()
    if not content.startswith(PNG_SIGNATURE):
        raise ValueError("PNG signature is missing")
    offset = len(PNG_SIGNATURE)
    chunks = []
    dimensions = None
    ihdr = None
    idat_parts = []
    ended = False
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
        if chunks and chunks[-1] == b"IEND":
            raise ValueError("PNG has chunks after IEND")
        chunks.append(kind)
        if kind == b"IHDR":
            if length != 13 or dimensions is not None or chunks != [b"IHDR"]:
                raise ValueError("invalid PNG IHDR")
            dimensions = struct.unpack(">II", payload[:8])
            if dimensions[0] < 1 or dimensions[1] < 1:
                raise ValueError("PNG dimensions must be positive")
            ihdr = payload
            bit_depth, color_type, compression, filtering, interlace = struct.unpack(">BBBBB", payload[8:13])
            if color_type not in PNG_CHANNELS or bit_depth not in PNG_DEPTHS[color_type]:
                raise ValueError("invalid PNG color-type/bit-depth combination")
            if compression != 0 or filtering != 0 or interlace not in {0, 1}:
                raise ValueError("unsupported or invalid PNG compression/filter/interlace method")
        elif kind == b"IDAT":
            if dimensions is None:
                raise ValueError("PNG IDAT precedes IHDR")
            idat_parts.append(payload)
        offset = end
        if kind == b"IEND":
            if length != 0:
                raise ValueError("invalid PNG IEND")
            ended = True
            break
    if not chunks or chunks[0] != b"IHDR" or dimensions is None:
        raise ValueError("PNG IHDR must be first")
    if not idat_parts or not ended:
        raise ValueError("PNG requires IDAT and a final IEND")
    if offset != len(content):
        raise ValueError("PNG has trailing bytes after IEND")
    if ihdr is None:
        raise ValueError("PNG IHDR is missing")
    try:
        decompressor = zlib.decompressobj()
        raw = decompressor.decompress(b"".join(idat_parts))
        raw += decompressor.flush()
    except zlib.error as exc:
        raise ValueError("PNG IDAT zlib stream is invalid: %s" % exc)
    if not decompressor.eof or decompressor.unused_data:
        raise ValueError("PNG IDAT is truncated or has extra compressed data")
    width, height = dimensions
    bit_depth, color_type, _, _, interlace = struct.unpack(">BBBBB", ihdr[8:13])
    if interlace == 0:
        row_bytes = (width * PNG_CHANNELS[color_type] * bit_depth + 7) // 8
        expected_size = height * (row_bytes + 1)
        if len(raw) != expected_size:
            raise ValueError("PNG decoded scanline length is %d, expected %d" % (len(raw), expected_size))
        for row in range(height):
            filter_type = raw[row * (row_bytes + 1)]
            if filter_type > 4:
                raise ValueError("PNG row %d has invalid filter type %d" % (row, filter_type))
    elif not raw:
        raise ValueError("PNG interlaced pixel stream is empty")
    return dimensions


def check_pdf(path):
    """Check a real single-page PDF container without assuming plain object streams."""
    with open(path, "rb") as handle:
        content = handle.read()
    if len(content) < 100 or not content.startswith(b"%PDF-"):
        raise ValueError("PDF header is missing or file is too small")
    if not re.search(br"%%EOF\s*$", content):
        raise ValueError("PDF EOF marker is missing at end of file")
    if b"startxref" not in content[-4096:]:
        raise ValueError("PDF startxref marker is missing near end of file")
    if b"/Root" not in content and b"/Pages" not in content:
        raise ValueError("PDF has no visible Root/Pages objects; render may be invalid")
    page_count = len(re.findall(br"/Type\s*/Page(?!s)\b", content))
    if page_count > 1:
        raise ValueError("PDF must contain exactly one page; found %d page objects" % page_count)


def parse_size(value):
    match = re.match(r"^([1-9][0-9]*)x([1-9][0-9]*)$", value)
    if not match:
        raise argparse.ArgumentTypeError("size must be WIDTHxHEIGHT with positive integers")
    return int(match.group(1)), int(match.group(2))


def finite_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def same_aspect(left_width, left_height, right_width, right_height):
    return math.isclose(left_width / left_height, right_width / right_height,
                        rel_tol=1e-9, abs_tol=1e-12)


def check_export_checks(path, svg_path, png_path, pdf_path, png_dimensions, errors):
    try:
        checks = load_json(path)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        errors.append("cannot read export checks: %s" % exc)
        return
    if not isinstance(checks, dict):
        errors.append("export checks root must be an object")
        return
    if checks.get("status") not in {"rendered", "complete", "passed"}:
        errors.append("export checks must have successful rendered/complete/passed status")
    expected_svg_hash = checks.get("svg_sha256")
    if not isinstance(expected_svg_hash, str) or not SHA256_RE.match(expected_svg_hash):
        errors.append("export checks require a valid svg_sha256")
    else:
        try:
            actual_svg_hash = sha256_file(svg_path)
            if expected_svg_hash.lower() != actual_svg_hash:
                errors.append("export checks svg_sha256 does not match the final SVG; re-export stale previews")
        except OSError as exc:
            errors.append("cannot hash SVG: %s" % exc)
    renderer = checks.get("renderer")
    if not isinstance(renderer, dict):
        errors.append("export checks require actual renderer metadata")
    else:
        for field in ("name", "version", "command"):
            value = renderer.get(field)
            if not isinstance(value, (str, list)) or not value:
                errors.append("export checks renderer.%s must be recorded" % field)
    exports = checks.get("exports")
    if not isinstance(exports, dict):
        errors.append("export checks require an exports object")
        return
    for kind, path in (("png", png_path), ("pdf", pdf_path)):
        if not path:
            continue
        record = exports.get(kind)
        if not isinstance(record, dict):
            errors.append("export checks lack %s export record" % kind)
            continue
        if record.get("status") not in {"rendered", "complete", "passed"}:
            errors.append("export checks %s status is not successful" % kind)
        expected_hash = record.get("sha256")
        if not isinstance(expected_hash, str) or not SHA256_RE.match(expected_hash):
            errors.append("export checks %s.sha256 must be valid" % kind)
        else:
            try:
                if expected_hash.lower() != sha256_file(path):
                    errors.append("export checks %s.sha256 does not match the delivered file" % kind)
            except OSError as exc:
                errors.append("cannot hash %s: %s" % (kind, exc))
        if kind == "png" and png_dimensions:
            if record.get("width") != png_dimensions[0] or record.get("height") != png_dimensions[1]:
                errors.append("export checks PNG dimensions differ from the actual PNG")
        if kind == "pdf" and "page_count" in record and record["page_count"] != 1:
            errors.append("export checks PDF page_count must be 1")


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
    parser.add_argument("--export-checks", help="Hash-binding export_checks.json for the final source and previews")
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

    def visit(element, inherited_sources, in_defs=False):
        nonlocal text_count
        name = local_name(element.tag)
        element_id = element.attrib.get("id")
        if element_id:
            ids.append(element_id)
        if name == "g" and element_id:
            groups[element_id] = element
        source_text = element.attrib.get("data-source-ids", "")
        own_sources = {entry for entry in re.split(r"[\s,]+", source_text.strip()) if entry}
        available_sources = inherited_sources | own_sources
        now_in_defs = in_defs or name == "defs"
        if name == "text" and not now_in_defs and "".join(element.itertext()).strip():
            text_count += 1
        if name in {"script", "foreignObject"}:
            errors.append(name + " is not allowed in the portable editable deliverable")
        for attribute, value in element.attrib.items():
            attribute_name = local_name(attribute)
            if attribute_name == "href" and value and not value.startswith(("#", "data:")):
                errors.append("external/nonembedded href is not self-contained: " + value)
            if attribute_name == "style":
                for target in re.findall(r"url\(\s*['\"]?([^)'\"]+)", value):
                    if not target.startswith("#"):
                        errors.append("external/nonembedded style URL is not self-contained: " + target)
        if name == "image":
            if not available_sources:
                errors.append("image requires data-source-ids on itself or an ancestor group")
            href = next((value for key, value in element.attrib.items() if local_name(key) == "href"), "")
            if not href:
                errors.append("image has no href")
            elif href.startswith("data:") and ";base64," in href:
                try:
                    base64.b64decode(href.split(",", 1)[1], validate=True)
                except (ValueError, IndexError) as exc:
                    errors.append("image base64 payload is invalid: %s" % exc)
            if element.attrib.get("preserveAspectRatio", "").strip().lower() == "none":
                errors.append("image preserveAspectRatio=none can distort source geometry; use a documented crop instead")
            for dimension in ("width", "height"):
                value = element.attrib.get(dimension)
                if value is not None:
                    try:
                        if not math.isfinite(float(value)) or float(value) <= 0:
                            errors.append("image %s must be finite and positive" % dimension)
                    except ValueError:
                        errors.append("image %s must be numeric in the SVG viewBox" % dimension)
            natural = []
            for field in ("data-natural-width", "data-natural-height"):
                value = element.attrib.get(field)
                if value is None:
                    natural.append(None)
                    continue
                try:
                    parsed = float(value)
                    if not math.isfinite(parsed) or parsed <= 0:
                        raise ValueError()
                    natural.append(parsed)
                except ValueError:
                    errors.append("image %s must be finite and positive" % field)
                    natural.append(None)
            crop_text = element.attrib.get("data-crop")
            if crop_text is not None:
                try:
                    crop = [float(item) for item in re.split(r"[\s,]+", crop_text.strip()) if item]
                    if len(crop) != 4 or not all(math.isfinite(item) for item in crop):
                        raise ValueError()
                except ValueError:
                    errors.append("image data-crop must be x y width height with finite numbers")
                    crop = None
                if crop is not None:
                    if any(item is None for item in natural):
                        errors.append("image data-crop requires valid natural width and height metadata")
                    else:
                        crop_x, crop_y, crop_width, crop_height = crop
                        if (crop_x < 0 or crop_y < 0 or crop_width <= 0 or crop_height <= 0
                                or crop_x + crop_width > natural[0] or crop_y + crop_height > natural[1]):
                            errors.append("image data-crop rectangle is outside natural image bounds")
        for child in list(element):
            visit(child, available_sources, now_in_defs)

    visit(root, set())
    duplicates = sorted({item for item in ids if ids.count(item) > 1})
    if duplicates:
        errors.append("duplicate SVG IDs: " + ", ".join(duplicates))
    view_box = root.attrib.get("viewBox")
    view_values = []
    try:
        view_values = [float(item) for item in re.split(r"[\s,]+", view_box.strip())] if view_box else []
        if (len(view_values) != 4 or not all(math.isfinite(item) for item in view_values)
                or view_values[2] <= 0 or view_values[3] <= 0):
            raise ValueError()
    except ValueError:
        errors.append("viewBox must contain min-x min-y positive finite-width finite-height")
        view_values = []
    if text_count == 0:
        errors.append("no nonempty visible editable SVG text element found")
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
            ir = load_json(args.ir)
            if not isinstance(ir.get("canvas"), dict) or ir["canvas"].get("page_count") != 1:
                errors.append("IR canvas.page_count must be exactly 1")
            canvas = ir.get("canvas", {})
            if (len(view_values) == 4 and finite_number(canvas.get("width"))
                    and finite_number(canvas.get("height")) and canvas["width"] > 0 and canvas["height"] > 0):
                if not same_aspect(view_values[2], view_values[3], canvas["width"], canvas["height"]):
                    errors.append("SVG viewBox aspect ratio differs from IR canvas; align crop/viewport instead of stretching")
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
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            errors.append("cannot read IR: %s" % exc)

    png_dimensions = None
    if args.png or args.png_size:
        if not args.png:
            errors.append("--png-size requires --png")
        else:
            try:
                png_dimensions = check_png(args.png)
                if args.png_size and png_dimensions != args.png_size:
                    errors.append("PNG dimensions must be %dx%d, found %dx%d" %
                                  (args.png_size[0], args.png_size[1], png_dimensions[0], png_dimensions[1]))
                if args.png_size and len(view_values) == 4 and not same_aspect(
                        args.png_size[0], args.png_size[1], view_values[2], view_values[3]):
                    errors.append("requested PNG aspect ratio differs from SVG viewBox")
            except (OSError, ValueError, struct.error) as exc:
                errors.append("invalid PNG %s: %s" % (args.png, exc))
    if args.pdf:
        try:
            check_pdf(args.pdf)
        except (OSError, ValueError) as exc:
            errors.append("invalid PDF %s: %s" % (args.pdf, exc))
    if args.export_checks:
        check_export_checks(args.export_checks, args.svg, args.png, args.pdf, png_dimensions, errors)

    for error in errors:
        print("ERROR: " + error, file=sys.stderr)
    if errors:
        print("FAIL: %d export/source error(s)" % len(errors), file=sys.stderr)
        return 1
    print("PASS: layered one-page SVG structure, aspect/data containers and supplied hash bindings; visual/scientific review still required")
    return 0


if __name__ == "__main__":
    sys.exit(main())
