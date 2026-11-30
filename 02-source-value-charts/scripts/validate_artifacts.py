#!/usr/bin/env python3
"""Validate editable chart SVG, mapping links, script syntax, and real previews.

Example:
  python validate_artifacts.py figure.svg --mapping mapping.json \
    --plot-script plot_chart.py --png figure.png --pdf figure.pdf \
    --expect-width 1200 --expect-height 800 --png-size 1200x800

Source-preserving edit mode:
  python validate_artifacts.py edited.svg --mapping mapping.json \
    --original-svg original.svg --change-log change_log.json --allow-images

Exit 0: checks passed; 1: validation failed; 2: input/usage error.
Only Python's standard library is required. Container checks do not replace
rendered-page visual inspection or scientific review.
"""
import argparse
import ast
import hashlib
import importlib
import io
import json
import math
import re
import shutil
import struct
import subprocess
import sys
import xml.etree.ElementTree as ET
import zlib

from validate_mapping import load_json, validate as validate_mapping

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def local_name(tag):
    return tag.rsplit("}", 1)[-1]


def sha256(path):
    hasher = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            hasher.update(block)
    return hasher.hexdigest()


def check_png(path, warnings=None):
    """Return (width, height, dpi_xy_or_none) after structural/CRC and optional full decoding."""
    with open(path, "rb") as handle:
        content = handle.read()
    if not content.startswith(PNG_SIGNATURE):
        raise ValueError("PNG signature is missing")
    offset = len(PNG_SIGNATURE)
    chunks = []
    dimensions = None
    dpi = None
    saw_end = False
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
        actual_crc = zlib.crc32(kind + payload) & 0xFFFFFFFF
        if expected_crc != actual_crc:
            raise ValueError("PNG CRC mismatch in " + repr(kind))
        chunks.append(kind)
        if kind == b"IHDR":
            if length != 13 or dimensions is not None:
                raise ValueError("invalid PNG IHDR")
            dimensions = struct.unpack(">II", payload[:8])
            if dimensions[0] < 1 or dimensions[1] < 1:
                raise ValueError("PNG dimensions must be positive")
        elif kind == b"pHYs":
            if length != 9:
                raise ValueError("invalid PNG pHYs")
            x_ppm, y_ppm, unit = struct.unpack(">IIB", payload)
            if unit == 1 and x_ppm > 0 and y_ppm > 0:
                dpi = (x_ppm * 0.0254, y_ppm * 0.0254)
        offset = end
        if kind == b"IEND":
            if length != 0:
                raise ValueError("invalid PNG IEND")
            saw_end = True
            break
    if not chunks or chunks[0] != b"IHDR" or dimensions is None:
        raise ValueError("PNG IHDR must be first")
    if b"IDAT" not in chunks or not saw_end:
        raise ValueError("PNG requires IDAT and IEND")
    try:
        image_module = importlib.import_module("PIL.Image")
    except (ImportError, OSError) as exc:
        warning = "Pillow unavailable (%s); PNG container checks passed, but verify/reopen/full-load decoding was not performed" % exc
        if warnings is not None:
            warnings.append(warning)
        else:
            print("WARNING: " + warning, file=sys.stderr)
    else:
        try:
            with image_module.open(io.BytesIO(content)) as image:
                image.verify()
            with image_module.open(io.BytesIO(content)) as image:
                image.load()
                if tuple(image.size) != dimensions:
                    raise ValueError("Pillow decoded dimensions %r differ from IHDR %r" % (image.size, dimensions))
        except Exception as exc:
            raise ValueError("PNG Pillow verify/reopen/load failed: %s" % exc) from exc
    return dimensions[0], dimensions[1], dpi


def _pdf_warning(warnings, message):
    if warnings is not None:
        warnings.append(message)
    else:
        print("WARNING: " + message, file=sys.stderr)


class PDFPageContradiction(ValueError):
    """A recognized PDF page count/size contradicts the one-page SVG contract."""


def _check_pdf_page_details(page_count, page_size, expected_size):
    if page_count is not None and page_count != 1:
        raise PDFPageContradiction("PDF must contain exactly one page; recognized page count is %d" % page_count)
    if page_size is None:
        return
    width, height = page_size
    if not all(math.isfinite(value) and value > 0 for value in page_size):
        raise PDFPageContradiction("PDF page dimensions must be positive and finite")
    if expected_size is not None:
        scale_x, scale_y = width / expected_size[0], height / expected_size[1]
        if abs(scale_x - scale_y) > 0.002 or not any(abs(scale_x - allowed) <= 0.002 for allowed in (1.0, 0.75)):
            raise PDFPageContradiction("PDF MediaBox/page size %r does not match SVG size %r at 1.0 or 0.75 scale" % (page_size, expected_size))


def check_pdf(path, expected_size=None, warnings=None):
    with open(path, "rb") as handle:
        content = handle.read()
    if len(content) < 100 or not content.startswith(b"%PDF-"):
        raise ValueError("PDF header is missing or file is too small")
    if b"%%EOF" not in content[-2048:]:
        raise ValueError("PDF EOF marker is missing near end of file")
    if b"/Root" not in content and b"/Pages" not in content:
        raise ValueError("PDF has no visible Root/Pages objects")
    report = {"backend": None, "page_count": None, "page_width": None, "page_height": None, "status": "unavailable"}
    try:
        pypdf = importlib.import_module("pypdf")
    except (ImportError, OSError) as exc:
        _pdf_warning(warnings, "pypdf unavailable (%s); trying pdfinfo if already present" % exc)
    else:
        try:
            reader = pypdf.PdfReader(str(path))
            page_count = len(reader.pages)
            page_size = None
            if page_count:
                box = reader.pages[0].mediabox
                page_size = (float(box.width), float(box.height))
            _check_pdf_page_details(page_count, page_size, expected_size)
            report.update({"backend": "pypdf", "page_count": page_count, "status": "pass"})
            if page_size:
                report["page_width"], report["page_height"] = page_size
            else:
                report["status"] = "warning"
                _pdf_warning(warnings, "pypdf did not expose a recognizable MediaBox/page size; manual rendered-page size review remains required")
            return report
        except PDFPageContradiction:
            raise
        except Exception as exc:
            _pdf_warning(warnings, "pypdf could not recognize page count/MediaBox (%s); unknown metadata is not a page-count failure" % exc)
    executable = shutil.which("pdfinfo")
    if executable:
        try:
            completed = subprocess.run([executable, str(path)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=20, check=False)
            if completed.returncode == 0:
                page_match = re.search(r"^Pages:\s*(\d+)\s*$", completed.stdout, re.M)
                size_match = re.search(r"^Page size:\s*([0-9.]+)\s+x\s+([0-9.]+)\s+pts", completed.stdout, re.M)
                page_count = int(page_match.group(1)) if page_match else None
                page_size = (float(size_match.group(1)), float(size_match.group(2))) if size_match else None
                _check_pdf_page_details(page_count, page_size, expected_size)
                report.update({"backend": "pdfinfo", "page_count": page_count, "status": "pass" if page_count is not None else "warning"})
                if page_size:
                    report["page_width"], report["page_height"] = page_size
                if page_count is None:
                    _pdf_warning(warnings, "pdfinfo did not report a recognizable page count; this is not by itself a validation failure")
                if page_size is None:
                    report["status"] = "warning"
                    _pdf_warning(warnings, "pdfinfo did not report a recognizable page size; manual rendered-page size review remains required")
                return report
            _pdf_warning(warnings, "pdfinfo exited %d: %s" % (completed.returncode, completed.stderr.strip() or completed.stdout.strip()))
        except PDFPageContradiction:
            raise
        except (OSError, subprocess.SubprocessError, ValueError) as exc:
            _pdf_warning(warnings, "pdfinfo could not recognize page metadata: %s" % exc)
    else:
        _pdf_warning(warnings, "pdfinfo executable unavailable")
    _pdf_warning(warnings, "PDF single-page/MediaBox verification is unavailable or inconclusive; rendered-page review remains required")
    return report


def parse_size(value):
    match = re.match(r"^([1-9][0-9]*)x([1-9][0-9]*)$", value)
    if not match:
        raise argparse.ArgumentTypeError("size must be WIDTHxHEIGHT with positive integers")
    return int(match.group(1)), int(match.group(2))


def positive_float(value):
    try:
        number = float(value)
    except ValueError:
        raise argparse.ArgumentTypeError("must be a positive number")
    if not math.isfinite(number) or number <= 0:
        raise argparse.ArgumentTypeError("must be a positive finite number")
    return number


def parse_svg(path):
    tree = ET.parse(path)
    root = tree.getroot()
    ids = {}
    duplicates = set()
    groups = {}
    for element in root.iter():
        element_id = element.attrib.get("id")
        if element_id:
            if element_id in ids:
                duplicates.add(element_id)
            ids[element_id] = element
            if local_name(element.tag) == "g":
                groups[element_id] = element
    return root, ids, groups, duplicates


def canonical(element):
    """Namespace-normalized semantic XML tuple for unchanged-element comparison."""
    return (
        element.tag,
        tuple(sorted(element.attrib.items())),
        (element.text or "").strip(),
        (element.tail or "").strip(),
        tuple(canonical(child) for child in list(element))
    )


def source_set(item):
    return {locator.get("source_id") for locator in item.get("source_locators", [])
            if isinstance(locator, dict) and locator.get("source_id")}


def validate_edit(original_path, change_path, final_path, final_root, final_ids, errors):
    if not original_path or not change_path:
        errors.append("--original-svg and --change-log must be supplied together")
        return
    try:
        original_root, original_ids, _, original_duplicates = parse_svg(original_path)
        if original_duplicates:
            errors.append("original SVG has duplicate IDs: " + ", ".join(sorted(original_duplicates)))
        log = load_json(change_path)
        if not isinstance(log, dict):
            errors.append("change log root must be an object")
            return
        if log.get("source_sha256") != sha256(original_path):
            errors.append("change log source_sha256 does not match original SVG")
        if log.get("output_sha256") != sha256(final_path):
            errors.append("change log output_sha256 does not match final SVG")
        canvas_changed = log.get("canvas_changed")
        if not isinstance(canvas_changed, bool):
            errors.append("change log canvas_changed must be boolean")
        elif not canvas_changed:
            for attribute in ("width", "height", "viewBox"):
                if original_root.attrib.get(attribute) != final_root.attrib.get(attribute):
                    errors.append("canvas %s changed while canvas_changed is false" % attribute)
        changes = log.get("changes")
        if not isinstance(changes, list):
            errors.append("change log changes must be an array")
            return
        changed = set()
        for pos, change in enumerate(changes):
            path = "changes[%d]" % pos
            if not isinstance(change, dict):
                errors.append(path + " must be an object")
                continue
            element_id = change.get("element_id")
            operation = change.get("operation")
            if not isinstance(element_id, str) or not element_id:
                errors.append(path + " requires a nonempty element_id")
                continue
            if element_id in changed:
                errors.append(path + " duplicates change for " + element_id)
            changed.add(element_id)
            if operation not in {"add", "update", "remove"}:
                errors.append(path + " operation must be add, update, or remove")
            if "before" not in change or "after" not in change:
                errors.append(path + " requires before and after records")
            if not isinstance(change.get("source_locators"), list) or not change["source_locators"]:
                errors.append(path + " requires nonempty source_locators")
            if change.get("confirmation") not in {"not_required", "required"}:
                errors.append(path + " confirmation must be not_required or required")
            if operation == "add":
                if element_id in original_ids or element_id not in final_ids:
                    errors.append(path + " added ID must be absent from original and present in final")
            elif operation == "remove":
                if element_id not in original_ids or element_id in final_ids:
                    errors.append(path + " removed ID must be present in original and absent from final")
            elif operation == "update":
                if element_id not in original_ids or element_id not in final_ids:
                    errors.append(path + " updated ID must exist in original and final")
        for element_id in sorted(set(original_ids) - set(final_ids)):
            if element_id not in changed:
                errors.append("original ID removed without change record: " + element_id)
        for element_id in sorted(set(final_ids) - set(original_ids)):
            if element_id not in changed:
                errors.append("final ID added without change record: " + element_id)
        for element_id, element in original_ids.items():
            if element_id in changed or element_id not in final_ids:
                continue
            if canonical(element) != canonical(final_ids[element_id]):
                errors.append("unchanged original element differs without an update record: " + element_id)
    except (OSError, ET.ParseError, ValueError, json.JSONDecodeError) as exc:
        errors.append("cannot validate source-preserving edit: %s" % exc)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("svg", help="Final editable chart SVG")
    parser.add_argument("--mapping", required=True, help="Validated chart mapping JSON")
    parser.add_argument("--plot-script", help="Reproducible Python plotting script")
    parser.add_argument("--png", help="Actually rendered PNG preview")
    parser.add_argument("--pdf", help="Actually rendered PDF preview")
    parser.add_argument("--expect-width", help="Required literal SVG width, e.g. 1200 or 180mm")
    parser.add_argument("--expect-height", help="Required literal SVG height, e.g. 800 or 100mm")
    parser.add_argument("--png-size", type=parse_size, help="Required PNG dimensions WIDTHxHEIGHT")
    parser.add_argument("--expect-dpi", type=positive_float,
                        help="Required PNG pHYs resolution; x/y must be within 0.5 DPI")
    parser.add_argument("--original-svg", help="Original SVG for source-preserving edit checks")
    parser.add_argument("--change-log", help="JSON edit log paired with --original-svg")
    parser.add_argument("--allow-images", action="store_true",
                        help="Allow embedded images only for disclosed source-preserving edits")
    args = parser.parse_args(argv)
    errors = []
    warnings = []
    try:
        root, ids, groups, duplicates = parse_svg(args.svg)
    except (OSError, ET.ParseError) as exc:
        print("INPUT ERROR: cannot parse SVG: %s" % exc, file=sys.stderr)
        return 2
    if local_name(root.tag) != "svg":
        errors.append("root element is not svg")
    if duplicates:
        errors.append("duplicate SVG IDs: " + ", ".join(sorted(duplicates)))
    text_count = 0
    for element in root.iter():
        name = local_name(element.tag)
        if name == "text" and "".join(element.itertext()).strip():
            text_count += 1
        if name in {"script", "foreignObject"}:
            errors.append(name + " is not allowed in the portable editable deliverable")
        if name == "image" and not args.allow_images:
            errors.append("raster image elements are not allowed in a new editable chart")
        for attribute, value in element.attrib.items():
            if local_name(attribute) == "href" and value and not value.startswith(("#", "data:")):
                errors.append("external/nonembedded href is not self-contained: " + value)
    if text_count == 0:
        errors.append("no nonempty editable SVG text element found")
    view_box = root.attrib.get("viewBox")
    try:
        values = [float(item) for item in re.split(r"[\s,]+", view_box.strip())] if view_box else []
        if len(values) != 4 or not all(math.isfinite(v) for v in values) or values[2] <= 0 or values[3] <= 0:
            raise ValueError()
    except ValueError:
        errors.append("viewBox must contain finite min-x min-y positive-width positive-height")
    for attribute, expected in (("width", args.expect_width), ("height", args.expect_height)):
        if expected is not None and root.attrib.get(attribute, "").strip() != expected.strip():
            errors.append("SVG %s must be exactly %r, found %r" %
                          (attribute, expected, root.attrib.get(attribute)))
    for group_id in ("layer-data", "layer-axes", "layer-labels", "layer-legend"):
        if group_id not in groups:
            errors.append("required named group is missing: " + group_id)

    try:
        mapping = load_json(args.mapping)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print("INPUT ERROR: cannot read mapping: %s" % exc, file=sys.stderr)
        return 2
    mapping_errors, mapping_warnings = validate_mapping(mapping)
    for warning in mapping_warnings:
        errors.append("mapping warning must be resolved before artifact validation: " + warning)
    if mapping_errors:
        errors.extend("mapping: " + error for error in mapping_errors)
    else:
        for mark in mapping.get("marks", []):
            mark_id = mark["mark_id"]
            svg_id = mark["svg_id"]
            group = groups.get(svg_id)
            if group is None:
                errors.append("mark %s lacks SVG group %s" % (mark_id, svg_id))
                continue
            expected_mappings = {m["mapping_id"] for m in mapping["mappings"] if m["mark_id"] == mark_id}
            actual_mappings = {item for item in re.split(r"[\s,]+", group.attrib.get("data-mapping-ids", "").strip()) if item}
            if actual_mappings != expected_mappings:
                errors.append(svg_id + ": data-mapping-ids does not exactly match mapping records")
            series = next(item for item in mapping["series"] if item["series_id"] == mark["series_id"])
            for attribute, expected in (("data-table-id", series["table_id"]),
                                        ("data-row-id", mark["row_id"]),
                                        ("data-series-id", mark["series_id"])):
                if group.attrib.get(attribute) != expected:
                    errors.append("%s: %s must be %r" % (svg_id, attribute, expected))
            expected_sources = source_set(mark)
            for item in mapping["mappings"]:
                if item["mark_id"] == mark_id:
                    expected_sources.update(source_set(item))
            actual_sources = {item for item in re.split(r"[\s,]+", group.attrib.get("data-source-ids", "").strip()) if item}
            if not expected_sources.issubset(actual_sources):
                errors.append(svg_id + ": data-source-ids omit " +
                              ", ".join(sorted(expected_sources - actual_sources)))
        for scale in mapping.get("scales", []):
            label_element = ids.get(scale["label_svg_id"])
            if label_element is None or local_name(label_element.tag) != "text":
                errors.append("scale %s lacks editable text label %s" % (scale["scale_id"], scale["label_svg_id"]))
            elif "".join(label_element.itertext()).strip() != scale["label"]:
                errors.append(scale["label_svg_id"] + ": visible scale label differs from mapping")
            if scale["type"] == "band":
                for category, tick_id in scale["tick_svg_ids"].items():
                    tick = ids.get(tick_id)
                    if tick is None or local_name(tick.tag) != "text":
                        errors.append("scale %s category %s lacks SVG text %s" %
                                      (scale["scale_id"], category, tick_id))
                    elif "".join(tick.itertext()).strip() != category:
                        errors.append(tick_id + ": visible category differs from scale domain")
        for legend in mapping.get("legend_entries", []):
            element = ids.get(legend["svg_id"])
            if element is None:
                errors.append("legend entry lacks SVG element " + legend["svg_id"])
            else:
                if element.attrib.get("data-series-id") != legend["series_id"]:
                    errors.append(legend["svg_id"] + ": data-series-id does not match legend mapping")
                if "".join(element.itertext()).strip() != legend["label"]:
                    errors.append(legend["svg_id"] + ": visible legend text differs from series label")

    if args.allow_images and not (args.original_svg and args.change_log):
        errors.append("--allow-images requires source-preserving edit mode with --original-svg and --change-log")
    if args.plot_script:
        try:
            with open(args.plot_script, "r", encoding="utf-8") as handle:
                ast.parse(handle.read(), filename=args.plot_script)
        except (OSError, SyntaxError) as exc:
            errors.append("plotting script is unreadable or has invalid Python syntax: %s" % exc)
    if args.png or args.png_size or args.expect_dpi:
        if not args.png:
            errors.append("--png-size/--expect-dpi require --png")
        else:
            try:
                width, height, dpi = check_png(args.png, warnings)
                if args.png_size and (width, height) != args.png_size:
                    errors.append("PNG dimensions must be %dx%d, found %dx%d" %
                                  (args.png_size[0], args.png_size[1], width, height))
                if args.expect_dpi:
                    if dpi is None:
                        errors.append("PNG has no valid physical-resolution pHYs chunk")
                    elif any(abs(actual - args.expect_dpi) > 0.5 for actual in dpi):
                        errors.append("PNG DPI must be %.3f, found %.3fx%.3f" %
                                      (args.expect_dpi, dpi[0], dpi[1]))
            except (OSError, ValueError, struct.error) as exc:
                errors.append("invalid PNG %s: %s" % (args.png, exc))
    if args.pdf:
        try:
            width_literal, height_literal = root.attrib.get("width", ""), root.attrib.get("height", "")
            if re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", width_literal) and re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", height_literal):
                expected_pdf_size = (float(width_literal), float(height_literal))
            else:
                expected_pdf_size = None
                warnings.append("SVG physical/non-numeric dimensions require manual PDF MediaBox unit review; only single-page checking is automatic")
            check_pdf(args.pdf, expected_pdf_size, warnings)
        except (OSError, ValueError) as exc:
            errors.append("invalid PDF %s: %s" % (args.pdf, exc))
    if args.original_svg or args.change_log:
        validate_edit(args.original_svg, args.change_log, args.svg, root, ids, errors)

    for warning in warnings:
        print("WARNING: " + warning, file=sys.stderr)
    for error in errors:
        print("ERROR: " + error, file=sys.stderr)
    if errors:
        print("FAIL: %d chart artifact error(s)" % len(errors), file=sys.stderr)
        return 1
    print("PASS: editable chart structure, mapping links, script syntax, and supplied preview containers")
    print("NOTE: visual, scientific, statistical, font-embedding, and renderer-fidelity review remain required")
    return 0


if __name__ == "__main__":
    sys.exit(main())
