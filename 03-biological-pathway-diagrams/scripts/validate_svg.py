#!/usr/bin/env python3
"""Validate layered biological pathway SVG/IR links and real PNG/PDF containers."""

from __future__ import annotations

import argparse
import importlib
import io
import json
import math
import re
import struct
import sys
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from validate_ir import evidence_source_ids, load_json, nonempty_string, validate_document

REQUIRED_LAYERS = {
    "layer-compartments", "layer-membranes", "layer-entities", "layer-edges",
    "layer-labels", "layer-legend",
}
GRAPHICAL_PRIMITIVES = {"rect", "circle", "ellipse", "path", "polygon", "polyline", "line"}
MARKER_RE = re.compile(r"^url\(\s*#([^\s\)]+)\s*\)$")
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def local_name(tag: Any) -> str:
    if not isinstance(tag, str):
        return ""
    return tag.rsplit("}", 1)[-1]


def text_content(element: ET.Element) -> str:
    return " ".join("".join(element.itertext()).split())


def descendants(element: ET.Element, names: Iterable[str]) -> List[ET.Element]:
    wanted = set(names)
    return [child for child in element.iter() if local_name(child.tag) in wanted]


def parse_svg(path: Path, errors: List[str]) -> Optional[ET.Element]:
    try:
        raw = path.read_bytes()
    except OSError as exc:
        errors.append(f"cannot read SVG {path}: {exc}")
        return None
    if not raw.strip():
        errors.append("SVG is empty")
        return None
    upper = raw.upper()
    if b"<!DOCTYPE" in upper or b"<!ENTITY" in upper:
        errors.append("SVG must not contain DOCTYPE or ENTITY declarations")
        return None
    try:
        root = ET.fromstring(raw)
    except (ET.ParseError, UnicodeError) as exc:
        errors.append(f"SVG XML parse failed: {exc}")
        return None
    if local_name(root.tag) != "svg":
        errors.append("root element must be SVG")
        return None
    return root


def collect_ids(root: ET.Element, errors: List[str]) -> Dict[str, ET.Element]:
    by_id: Dict[str, ET.Element] = {}
    for element in root.iter():
        ident = element.get("id")
        if ident is None:
            continue
        if ident in by_id:
            errors.append(f"duplicate SVG id {ident!r}")
        else:
            by_id[ident] = element
    return by_id


def check_source_ids(
    group: ET.Element,
    item: Dict[str, Any],
    path: str,
    errors: List[str],
) -> None:
    actual = set(group.get("data-source-ids", "").split())
    expected = evidence_source_ids(item)
    missing = expected - actual
    if missing:
        errors.append(f"{path} data-source-ids lacks {', '.join(sorted(missing))}")
    if not actual:
        errors.append(f"{path} data-source-ids must be nonempty")


def check_marker_reference(
    edge_group: ET.Element,
    attribute: str,
    edge_id: str,
    by_id: Dict[str, ET.Element],
    errors: List[str],
) -> Optional[ET.Element]:
    shapes = descendants(edge_group, {"line", "path", "polyline"})
    references: List[Tuple[ET.Element, str]] = []
    for shape in shapes:
        value = shape.get(attribute)
        if value:
            references.append((shape, value))
    if not references:
        errors.append(f"edge {edge_id!r} requires {attribute} on a line/path/polyline")
        return None
    marker_element: Optional[ET.Element] = None
    for _, value in references:
        match = MARKER_RE.match(value.strip())
        if not match:
            errors.append(f"edge {edge_id!r} has invalid {attribute} reference {value!r}; expected url(#id)")
            continue
        marker_id = match.group(1)
        marker = by_id.get(marker_id)
        if marker is None or local_name(marker.tag) != "marker":
            errors.append(f"edge {edge_id!r} references missing/non-marker {marker_id!r}")
            continue
        if marker_element is not None and marker is not marker_element:
            errors.append(f"edge {edge_id!r} uses inconsistent {attribute} markers")
        marker_element = marker
    return marker_element


def validate_svg_document(
    root: ET.Element,
    ir: Dict[str, Any],
    extra_groups: Sequence[str],
    expect_width: Optional[str],
    expect_height: Optional[str],
    errors: List[str],
) -> None:
    by_id = collect_ids(root, errors)
    view_box = root.get("viewBox")
    if not view_box:
        errors.append("SVG viewBox is required")
    else:
        parts = view_box.replace(",", " ").split()
        try:
            numbers = [float(part) for part in parts]
            if len(numbers) != 4 or not all(math.isfinite(number) for number in numbers) or numbers[2] <= 0 or numbers[3] <= 0:
                errors.append("SVG viewBox must contain four finite numbers with positive width and height")
        except ValueError:
            errors.append("SVG viewBox contains a nonnumeric value")
    if not nonempty_string(root.get("width")) or not nonempty_string(root.get("height")):
        errors.append("SVG root width and height are required")
    if expect_width is not None and root.get("width", "").strip() != expect_width.strip():
        errors.append(f"SVG width {root.get('width')!r} does not exactly match expected {expect_width!r}")
    if expect_height is not None and root.get("height", "").strip() != expect_height.strip():
        errors.append(f"SVG height {root.get('height')!r} does not exactly match expected {expect_height!r}")

    for layer in sorted(REQUIRED_LAYERS | set(extra_groups)):
        element = by_id.get(layer)
        if element is None or local_name(element.tag) != "g":
            errors.append(f"required SVG group {layer!r} is missing")

    for element in root.iter():
        name = local_name(element.tag)
        if name == "script":
            errors.append("SVG script elements are not allowed")
        for attr_name, value in element.attrib.items():
            if local_name(attr_name) == "href":
                stripped = value.strip()
                if not (stripped.startswith("#") or stripped.startswith("data:")):
                    errors.append(f"external SVG dependency {value!r} is not allowed")

    text_elements = descendants(root, {"text"})
    if not any(text_content(element) for element in text_elements):
        errors.append("SVG must contain editable nonempty text elements")

    entities = ir.get("entities", [])
    for entity in entities:
        entity_id = entity["id"]
        group = by_id.get(f"entity-{entity_id}")
        path = f"entity {entity_id!r}"
        if group is None or local_name(group.tag) != "g":
            errors.append(f"{path} group entity-{entity_id} is missing")
            continue
        if group.get("data-kind") != entity.get("kind"):
            errors.append(f"{path} data-kind does not match IR")
        if group.get("data-label") != entity.get("label"):
            errors.append(f"{path} data-label does not exactly match IR label")
        check_source_ids(group, entity, path, errors)
        labels = [text_content(text) for text in descendants(group, {"text"}) if text_content(text)]
        if not any(entity.get("label") in label for label in labels):
            errors.append(f"{path} requires an editable text label matching the IR")
        if not descendants(group, GRAPHICAL_PRIMITIVES):
            errors.append(f"{path} requires a vector graphical primitive, not text/image alone")

    edges = ir.get("edges", [])
    for edge in edges:
        edge_id = edge["id"]
        group = by_id.get(f"edge-{edge_id}")
        path = f"edge {edge_id!r}"
        if group is None or local_name(group.tag) != "g":
            errors.append(f"{path} group edge-{edge_id} is missing")
            continue
        if group.get("data-kind") != edge.get("kind"):
            errors.append(f"{path} data-kind does not match IR")
        check_source_ids(group, edge, path, errors)
        shapes = descendants(group, {"line", "path", "polyline"})
        if not shapes:
            errors.append(f"{path} requires a line, path, or polyline")
            continue
        if edge.get("directed"):
            attribute = "marker-end" if edge.get("direction") == "source_to_target" else "marker-start"
            opposite_attribute = "marker-start" if attribute == "marker-end" else "marker-end"
            marker = check_marker_reference(group, attribute, edge_id, by_id, errors)
            for shape in shapes:
                if shape.get(opposite_attribute):
                    errors.append(
                        f"{path} directed {edge.get('kind')} edge must not have {opposite_attribute}; "
                        "a marker on both terminals creates a forbidden bidirectional appearance"
                    )
            if marker is not None and edge.get("kind") in {"activation", "inhibition"}:
                expected_shape = "arrow" if edge.get("kind") == "activation" else "bar"
                if marker.get("data-marker-shape") != expected_shape:
                    errors.append(
                        f"{path} marker must declare data-marker-shape={expected_shape!r}"
                    )
        else:
            for shape in shapes:
                if shape.get("marker-end") or shape.get("marker-start"):
                    errors.append(f"{path} undirected edge must not have arrow/marker terminals")
        if edge.get("kind") == "modification":
            modification_type = edge.get("modification", {}).get("type")
            labels = [text_content(text) for text in descendants(group, {"text"})]
            if not any(modification_type in label for label in labels):
                errors.append(f"{path} requires editable text containing modification type {modification_type!r}")
        if edge.get("kind") == "transport":
            transport = edge.get("transport", {})
            if group.get("data-from-location") != transport.get("from_location"):
                errors.append(f"{path} data-from-location does not match IR transport")
            if group.get("data-to-location") != transport.get("to_location"):
                errors.append(f"{path} data-to-location does not match IR transport")

    for mapping in ir.get("visual_mappings", []):
        mapping_id = mapping["id"]
        for item in mapping.get("legend_items", []):
            item_id = item["id"]
            group = by_id.get(f"legend-item-{item_id}")
            path = f"legend item {item_id!r}"
            if group is None or local_name(group.tag) != "g":
                errors.append(f"{path} group legend-item-{item_id} is missing")
                continue
            if group.get("data-mapping-id") != mapping_id:
                errors.append(f"{path} data-mapping-id does not match IR")
            check_source_ids(group, mapping, path, errors)
            labels = [text_content(text) for text in descendants(group, {"text"})]
            if not any(item.get("label") in label for label in labels):
                errors.append(f"{path} requires editable text containing its IR label")
        for target_id in mapping.get("target_ids", []):
            prefix = "entity" if mapping.get("target_type") == "entity" else "edge"
            target_group = by_id.get(f"{prefix}-{target_id}")
            if target_group is None:
                continue
            encoding_ids = set(target_group.get("data-encoding-ids", "").split())
            if mapping_id not in encoding_ids:
                errors.append(
                    f"{mapping.get('target_type')} {target_id!r} data-encoding-ids lacks mapping {mapping_id!r}"
                )


def validate_png(path: Path, expected_size: Optional[Tuple[int, int]], warnings: Optional[List[str]] = None) -> List[str]:
    errors: List[str] = []
    try:
        data = path.read_bytes()
    except OSError as exc:
        return [f"cannot read PNG {path}: {exc}"]
    if not data.startswith(PNG_SIGNATURE):
        return [f"PNG {path} lacks the PNG signature"]
    offset = len(PNG_SIGNATURE)
    chunks: List[bytes] = []
    dimensions: Optional[Tuple[int, int]] = None
    saw_iend = False
    while offset < len(data):
        if offset + 12 > len(data):
            errors.append("PNG has a truncated chunk header")
            break
        length = struct.unpack(">I", data[offset:offset + 4])[0]
        chunk_type = data[offset + 4:offset + 8]
        end = offset + 12 + length
        if end > len(data):
            errors.append(f"PNG chunk {chunk_type!r} is truncated")
            break
        chunk_data = data[offset + 8:offset + 8 + length]
        expected_crc = struct.unpack(">I", data[offset + 8 + length:end])[0]
        actual_crc = zlib.crc32(chunk_type)
        actual_crc = zlib.crc32(chunk_data, actual_crc) & 0xFFFFFFFF
        if actual_crc != expected_crc:
            errors.append(f"PNG chunk {chunk_type!r} has an invalid CRC")
        chunks.append(chunk_type)
        if chunk_type == b"IHDR":
            if chunks != [b"IHDR"] or length != 13:
                errors.append("PNG IHDR must be the first 13-byte chunk")
            else:
                width, height = struct.unpack(">II", chunk_data[:8])
                if width == 0 or height == 0:
                    errors.append("PNG dimensions must be positive")
                dimensions = (width, height)
        if chunk_type == b"IEND":
            if length != 0:
                errors.append("PNG IEND must be empty")
            saw_iend = True
            if end != len(data):
                errors.append("PNG has trailing bytes after IEND")
            offset = end
            break
        offset = end
    if dimensions is None:
        errors.append("PNG lacks a valid IHDR")
    if b"IDAT" not in chunks:
        errors.append("PNG lacks image data (IDAT)")
    if not saw_iend:
        errors.append("PNG lacks IEND")
    if expected_size is not None and dimensions is not None and dimensions != expected_size:
        errors.append(f"PNG dimensions {dimensions} do not match expected {expected_size}")
    if not errors and dimensions is not None:
        try:
            image_module = importlib.import_module("PIL.Image")
        except (ImportError, OSError) as exc:
            warning = f"Pillow unavailable ({exc}); PNG container/CRC checks passed, but verify/reopen/full-load decoding was not performed"
            if warnings is not None:
                warnings.append(warning)
            else:
                print(f"WARNING: {warning}", file=sys.stderr)
        else:
            try:
                with image_module.open(io.BytesIO(data)) as image:
                    image.verify()
                with image_module.open(io.BytesIO(data)) as image:
                    image.load()
                    if tuple(image.size) != dimensions:
                        errors.append(f"Pillow decoded dimensions {image.size} do not match IHDR {dimensions}")
            except Exception as exc:
                errors.append(f"PNG Pillow verify/reopen/load failed: {exc}")
    return errors


def validate_pdf(path: Path) -> List[str]:
    try:
        data = path.read_bytes()
    except OSError as exc:
        return [f"cannot read PDF {path}: {exc}"]
    errors: List[str] = []
    if not data.startswith(b"%PDF-"):
        errors.append(f"PDF {path} lacks a PDF header")
    if b"%%EOF" not in data[-2048:]:
        errors.append(f"PDF {path} lacks a trailing %%EOF marker")
    if b"startxref" not in data:
        errors.append(f"PDF {path} lacks startxref")
    if not re.search(rb"/Type\s*/Page\b", data):
        errors.append(f"PDF {path} lacks a page object")
    return errors


def parse_size(value: str) -> Tuple[int, int]:
    match = re.match(r"^([1-9][0-9]*)x([1-9][0-9]*)$", value)
    if not match:
        raise argparse.ArgumentTypeError("size must be WIDTHxHEIGHT with positive integer pixels")
    return int(match.group(1)), int(match.group(2))


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("svg", type=Path, help="Layered editable SVG")
    parser.add_argument("--ir", type=Path, required=True, help="Source-bound biological IR JSON")
    parser.add_argument("--png", type=Path, help="Actual PNG export to validate")
    parser.add_argument("--pdf", type=Path, help="Actual PDF export to validate")
    parser.add_argument("--expect-width", help="Exact required SVG root width literal")
    parser.add_argument("--expect-height", help="Exact required SVG root height literal")
    parser.add_argument("--png-size", type=parse_size, help="Required PNG dimensions WIDTHxHEIGHT")
    parser.add_argument("--require-group", action="append", default=[], help="Additional required SVG group ID; repeatable")
    args = parser.parse_args(argv)
    if args.png_size is not None and args.png is None:
        parser.error("--png-size requires --png")

    errors: List[str] = []
    warnings: List[str] = []
    try:
        ir = load_json(args.ir)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        print(f"ERROR: cannot load IR {args.ir}: {exc}", file=sys.stderr)
        return 1
    ir_errors = validate_document(ir, strict=True)
    errors.extend(f"IR: {error}" for error in ir_errors)
    root = parse_svg(args.svg, errors)
    if root is not None and isinstance(ir, dict) and not ir_errors:
        validate_svg_document(
            root, ir, args.require_group, args.expect_width, args.expect_height, errors
        )
    if args.png is not None:
        errors.extend(validate_png(args.png, args.png_size, warnings))
    if args.pdf is not None:
        errors.extend(validate_pdf(args.pdf))
    for warning in warnings:
        print(f"WARNING: {warning}", file=sys.stderr)
    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        print(f"FAILED: {len(errors)} error(s)", file=sys.stderr)
        return 1
    print(f"OK: {args.svg} matches {args.ir}; optional supplied PNG/PDF containers passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
