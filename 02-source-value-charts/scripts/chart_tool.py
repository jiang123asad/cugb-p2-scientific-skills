#!/usr/bin/env python3
"""Deterministic source-value chart builder, updater, design audit, and exporter.

The builder consumes frozen chart_data.json, mapping.json, and style.json. It does
not choose statistics, infer values, or install renderers. The same file is copied
as plot_chart.py so the delivered plotting script is self-contained.
"""
from __future__ import annotations

import argparse
import binascii
import copy
import hashlib
import importlib
import io
import json
import math
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape, quoteattr
import zlib

TOOL_VERSION = "1.0.0"
ID_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.-]*$")
COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
HEX_RE = re.compile(r"^[0-9a-f]{64}$")


class ToolError(Exception):
    pass


def require(condition, message):
    if not condition:
        raise ToolError(message)


def no_duplicates(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def reject_constant(value):
    raise ValueError(f"non-finite JSON number: {value}")


def load_json(path: Path):
    try:
        with path.open("r", encoding="utf-8") as handle:
            return json.load(handle, object_pairs_hook=no_duplicates, parse_constant=reject_constant)
    except (OSError, UnicodeError, ValueError) as exc:
        raise ToolError(f"cannot read JSON {path}: {exc}") from exc


def canonical_bytes(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path):
    try:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for block in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(block)
        return digest.hexdigest()
    except OSError as exc:
        raise ToolError(f"cannot hash {path}: {exc}") from exc


def atomic_bytes(path: Path, data: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd, temporary = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
        with __import__("os").fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            __import__("os").fsync(handle.fileno())
        __import__("os").replace(temporary, path)
    except OSError as exc:
        raise ToolError(f"cannot write {path}: {exc}") from exc


def atomic_json(path: Path, value):
    atomic_bytes(path, canonical_bytes(value))


def contract_fields(contract):
    require(isinstance(contract, dict), "case.json.output_contract must be an object")
    return contract["properties"] if contract.get("type") == "object" and isinstance(contract.get("properties"), dict) else contract


def schema_empty(value):
    if isinstance(value, dict):
        kind = value.get("type")
        if isinstance(kind, str) and kind in {"string", "array", "object", "number", "integer", "boolean", "null"}:
            if kind == "string": return ""
            if kind == "array": return []
            if kind == "object": return {key: schema_empty(item) for key, item in value.get("properties", {}).items()}
            return None
        return {key: schema_empty(item) for key, item in value.items()}
    if isinstance(value, list): return []
    if isinstance(value, str): return ""
    return None


def init_result(case_path: Path, output: Path, contract_snapshot: Path | None = None):
    case = load_json(case_path)
    require(isinstance(case, dict) and isinstance(case.get("case_id"), (str, int)) and not isinstance(case.get("case_id"), bool), "case.json requires scalar case_id")
    result = {key: schema_empty(value) for key, value in contract_fields(case.get("output_contract")).items()}
    result.update({"case_id": case["case_id"], "status": "partial", "uncertainties": [{"kind": "initialization", "message": "Result initialized before extraction/rendering; sources and artifacts are not yet validated."}], "failures": [], "provenance": {"tool_version": TOOL_VERSION, "state": "initialized_before_extraction", "case_path": str(case_path)}})
    atomic_json(output, result)
    if contract_snapshot:
        atomic_json(contract_snapshot, case["output_contract"])
    return result


def is_num(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def fmt(value):
    if not is_num(value):
        raise ToolError(f"non-finite geometry value: {value!r}")
    if abs(value) < 5e-13:
        value = 0.0
    return f"{value:.12g}"


def scale_value(scale, value):
    domain, target = scale["domain"], scale["range"]
    require(is_num(value), f"scale {scale['scale_id']} requires a numeric value")
    if scale["type"] == "log":
        require(value > 0 and min(domain) > 0, f"log scale {scale['scale_id']} requires positive domain/value")
        fraction = (math.log10(value) - math.log10(domain[0])) / (math.log10(domain[1]) - math.log10(domain[0]))
    elif scale["type"] == "linear":
        fraction = (value - domain[0]) / (domain[1] - domain[0])
    else:
        raise ToolError(f"scale {scale['scale_id']} is not numeric")
    return target[0] + fraction * (target[1] - target[0])


def band_center(scale, value):
    require(scale["type"] in {"band", "categorical"}, f"scale {scale['scale_id']} is not categorical")
    require(value in scale["domain"], f"category {value!r} absent from {scale['scale_id']} domain")
    low, high = scale["range"]
    step = (high - low) / len(scale["domain"])
    return low + (scale["domain"].index(value) + 0.5) * step


def coordinate(scale, value):
    return band_center(scale, value) if scale["type"] in {"band", "categorical"} else scale_value(scale, value)


def error_length(mapping, y_mapping, scale):
    value, y_value = mapping["value"], y_mapping["value"]
    channel = mapping["channel"]
    if scale["type"] == "linear":
        return abs(scale_value(scale, value) - scale_value(scale, 0))
    if channel == "error":
        low, high = y_value - value, y_value + value
    elif channel == "error_low":
        low, high = y_value - value, y_value
    else:
        low, high = y_value, y_value + value
    require(min(low, high, y_value) > 0, "log-scale error endpoint is not positive")
    return abs(scale_value(scale, high) - scale_value(scale, low))


def table_index(data):
    return {table["table_id"]: table for table in data["tables"]}


def cell_for(data, mapping):
    table = table_index(data)[mapping["table_id"]]
    row = next(row for row in table["rows"] if row["row_id"] == mapping["row_id"])
    return row["cells"][mapping["field"]]


def regenerate_geometry(mapping):
    """Recompute declared geometry and both indexes after an evidence-backed edit."""
    scales = {scale["scale_id"]: scale for scale in mapping["scales"]}
    by_series_row = {}
    for item in mapping["mappings"]:
        by_series_row.setdefault((item["series_id"], item["row_id"]), []).append(item)
    for item in mapping["mappings"]:
        scale = scales[item["scale_id"]]
        channel = item["channel"]
        if scale["type"] in {"band", "categorical"}:
            require(item["value"] in scale["domain"], f"mapping {item['mapping_id']} category outside domain")
            item.pop("expected_coordinate", None)
            item.pop("expected_length", None)
            continue
        if channel in {"x", "y"} or (channel in {"error_low", "error_high"} and "expected_length" not in item):
            item["expected_coordinate"] = scale_value(scale, item["value"])
            item.pop("expected_length", None)
        elif channel in {"error", "error_low", "error_high"}:
            y_mapping = next((candidate for candidate in by_series_row[(item["series_id"], item["row_id"])] if candidate["channel"] == "y"), None)
            require(y_mapping is not None, f"error mapping {item['mapping_id']} lacks y mapping")
            item["expected_length"] = error_length(item, y_mapping, scale)
            item.pop("expected_coordinate", None)
    cell_index, mark_index = {}, {mark["mark_id"]: [] for mark in mapping["marks"]}
    for item in mapping["mappings"]:
        cell_index.setdefault(f"{item['table_id']}|{item['row_id']}|{item['field']}", []).append(item["mapping_id"])
        mark_index[item["mark_id"]].append(item["mapping_id"])
    mapping["cell_to_marks"] = {key: sorted(value) for key, value in sorted(cell_index.items())}
    mapping["mark_to_cells"] = {key: sorted(value) for key, value in sorted(mark_index.items()) if value}
    return mapping


def validate_inputs(data, mapping, style):
    require(isinstance(data, dict) and isinstance(mapping, dict) and isinstance(style, dict), "data, mapping, and style must be objects")
    require(data.get("case_id") == mapping.get("case_id"), "chart_data/mapping case_id mismatch")
    require(data.get("tables") == mapping.get("tables"), "chart_data tables must exactly equal frozen mapping tables")
    require(data.get("sources") == mapping.get("sources"), "chart_data sources must exactly equal mapping sources")
    require(mapping.get("series") and mapping.get("marks") and mapping.get("mappings"), "mapping requires series, marks, and mappings")
    scales = {scale["scale_id"]: scale for scale in mapping.get("scales", [])}
    require(len(scales) == len(mapping.get("scales", [])), "duplicate scale IDs")
    for scale in scales.values():
        require(scale["type"] in {"linear", "log", "band", "categorical"}, f"invalid scale type {scale['type']}")
        require(isinstance(scale.get("range"), list) and len(scale["range"]) == 2 and all(is_num(v) for v in scale["range"]), f"invalid range for {scale['scale_id']}")
        if scale["type"] in {"linear", "log"}:
            require(len(scale.get("domain", [])) == 2 and all(is_num(v) for v in scale["domain"]) and scale["domain"][0] != scale["domain"][1], f"invalid numeric domain for {scale['scale_id']}")
        else:
            require(scale.get("domain") and len(set(scale["domain"])) == len(scale["domain"]), f"invalid categorical domain for {scale['scale_id']}")
    marks = {mark["mark_id"]: mark for mark in mapping["marks"]}
    require(len(marks) == len(mapping["marks"]), "duplicate mark IDs")
    svg_ids = [mark.get("svg_id") for mark in mapping["marks"]]
    require(all(isinstance(value, str) and ID_RE.fullmatch(value) for value in svg_ids) and len(set(svg_ids)) == len(svg_ids), "mark SVG IDs must be valid and unique")
    by_series_row = {}
    cell_index, mark_index = {}, {mark_id: [] for mark_id in marks}
    for item in mapping["mappings"]:
        cell = cell_for(data, item)
        require(cell.get("status") == "present", f"missing cell cannot be plotted: {item['mapping_id']}")
        for key in ("raw", "value", "unit"):
            require(item.get(key) == cell.get(key), f"mapping {item['mapping_id']} {key} differs from frozen cell")
        require(item["mark_id"] in marks and item["scale_id"] in scales, f"mapping {item['mapping_id']} has unknown mark/scale")
        scale = scales[item["scale_id"]]
        require(item["unit"] == scale["unit"], f"mapping/scale unit mismatch: {item['mapping_id']}")
        tolerance = item.get("tolerance", 1e-6)
        if scale["type"] in {"band", "categorical"}:
            require(item["value"] in scale["domain"], f"category outside domain: {item['mapping_id']}")
        elif item["channel"] in {"x", "y"} or (item["channel"] in {"error_low", "error_high"} and "expected_length" not in item):
            expected = scale_value(scale, item["value"])
            low, high = sorted(scale["domain"])
            require(low <= item["value"] <= high, f"value outside declared domain: {item['mapping_id']}")
            require(is_num(item.get("expected_coordinate")) and abs(item["expected_coordinate"] - expected) <= tolerance, f"expected_coordinate mismatch: {item['mapping_id']}; expected {expected}")
        elif item["channel"] in {"error", "error_low", "error_high"}:
            y_mapping = next((candidate for candidate in mapping["mappings"] if candidate["series_id"] == item["series_id"] and candidate["row_id"] == item["row_id"] and candidate["channel"] == "y"), None)
            require(y_mapping is not None, f"error lacks y mapping: {item['mapping_id']}")
            expected = error_length(item, y_mapping, scale)
            require(is_num(item.get("expected_length")) and abs(item["expected_length"] - expected) <= tolerance, f"expected_length mismatch: {item['mapping_id']}; expected {expected}")
        cell_index.setdefault(f"{item['table_id']}|{item['row_id']}|{item['field']}", []).append(item["mapping_id"])
        mark_index[item["mark_id"]].append(item["mapping_id"])
        by_series_row.setdefault((item["series_id"], item["row_id"]), []).append(item)
    require(mapping.get("cell_to_marks") == {key: sorted(value) for key, value in cell_index.items()}, "cell_to_marks is stale")
    require(mapping.get("mark_to_cells") == {key: sorted(value) for key, value in mark_index.items() if value}, "mark_to_cells is stale")
    for series in mapping["series"]:
        require(series.get("source_locators"), f"series {series['series_id']} lacks source locators")
        for row_id in series["row_ids"]:
            available = by_series_row.get((series["series_id"], row_id), [])
            for channel, field in (("x", series["x_field"]), ("y", series["y_field"])):
                require(sum(item["channel"] == channel and item["field"] == field for item in available) == 1, f"{series['series_id']} {row_id} requires one {channel} mapping")
            error = series.get("error")
            if error:
                required = (("error", error.get("field")),) if error["representation"] == "symmetric" else (("error_low", error.get("low_field")), ("error_high", error.get("high_field")))
                for channel, field in required:
                    require(sum(item["channel"] == channel and item["field"] == field for item in available) == 1, f"{series['series_id']} {row_id} requires {channel}")
    legends = mapping.get("legend_entries", [])
    require(len(legends) == len(mapping["series"]), "exactly one legend entry per series is required")
    for legend in legends:
        series = next(item for item in mapping["series"] if item["series_id"] == legend["series_id"])
        require(legend["label"] == series["label"] and legend["style"] == series["style"], f"legend mismatch for {series['series_id']}")
    width, height = style.get("width"), style.get("height")
    require(is_num(width) and is_num(height) and width >= 200 and height >= 160, "style width/height must be finite and at least 200x160")
    require(COLOR_RE.fullmatch(style.get("background", "")), "style background must be six-digit hex")
    return scales


DEFAULT_STYLE = {
    "schema_version": "1.0", "background": "#FFFFFF", "font_family": "Arial, Helvetica, DejaVu Sans, sans-serif",
    "font_size": 12, "axis_color": "#263238", "axis_stroke_width": 1.2,
    "grid": True, "grid_color": "#CFD8DC", "grid_stroke_width": 0.7,
    "tick_count": 5, "bar_width_fraction": 0.64, "bar_baseline": 0,
    "error_stroke_width": 1.2, "error_cap_width": 8, "point_radius": 5,
    "line_stroke_width": 1.8, "legend_visible": True, "title": None,
    "heatmap_low": "#F7FBFF", "heatmap_high": "#08306B"
}


def resolved_style(style):
    resolved = copy.deepcopy(DEFAULT_STYLE)
    resolved.update(style)
    for key in ("font_size", "axis_stroke_width", "grid_stroke_width", "error_stroke_width", "error_cap_width", "point_radius", "line_stroke_width"):
        require(is_num(resolved[key]) and resolved[key] > 0, f"style {key} must be positive")
    require(0 < resolved["bar_width_fraction"] <= 1, "bar_width_fraction must be in (0,1]")
    return resolved


def mappings_for(mapping, mark):
    return [item for item in mapping["mappings"] if item["mark_id"] == mark["mark_id"]]


def one_mapping(mapping, mark, channel):
    matches = [item for item in mappings_for(mapping, mark) if item["channel"] == channel]
    require(len(matches) == 1, f"mark {mark['mark_id']} requires one {channel} mapping")
    return matches[0]


def source_ids(mapping, mark):
    values = {item["source_id"] for item in mark.get("source_locators", [])}
    for item in mappings_for(mapping, mark):
        values.update(locator["source_id"] for locator in item.get("source_locators", []))
    return " ".join(sorted(values))


def symbol_svg(symbol, x, y, radius, color, stroke="#263238"):
    if symbol == "square":
        return f'<rect x="{fmt(x-radius)}" y="{fmt(y-radius)}" width="{fmt(2*radius)}" height="{fmt(2*radius)}" fill="{color}" stroke="{stroke}" stroke-width="0.7"/>'
    if symbol == "triangle":
        return f'<path d="M {fmt(x)} {fmt(y-radius)} L {fmt(x+radius)} {fmt(y+radius)} L {fmt(x-radius)} {fmt(y+radius)} Z" fill="{color}" stroke="{stroke}" stroke-width="0.7"/>'
    if symbol == "diamond":
        return f'<path d="M {fmt(x)} {fmt(y-radius)} L {fmt(x+radius)} {fmt(y)} L {fmt(x)} {fmt(y+radius)} L {fmt(x-radius)} {fmt(y)} Z" fill="{color}" stroke="{stroke}" stroke-width="0.7"/>'
    return f'<circle cx="{fmt(x)}" cy="{fmt(y)}" r="{fmt(radius)}" fill="{color}" stroke="{stroke}" stroke-width="0.7"/>'


def blend_colors(low, high, fraction):
    fraction = min(1.0, max(0.0, fraction))
    a = [int(low[index:index+2], 16) for index in (1, 3, 5)]
    b = [int(high[index:index+2], 16) for index in (1, 3, 5)]
    return "#" + "".join(f"{round(x+(y-x)*fraction):02X}" for x, y in zip(a, b))


def render_svg(data, mapping, input_style):
    style = resolved_style(input_style)
    scales = validate_inputs(data, mapping, style)
    width, height = style["width"], style["height"]
    x_ids = {item["scale_id"] for item in mapping["mappings"] if item["channel"] == "x"}
    y_ids = {item["scale_id"] for item in mapping["mappings"] if item["channel"] == "y"}
    require(len(x_ids) == 1 and len(y_ids) == 1, "builder supports one x and one y scale per chart; use separate panels for more")
    x_scale, y_scale = scales[next(iter(x_ids))], scales[next(iter(y_ids))]
    data_hash, mapping_hash, style_hash = (sha256_bytes(canonical_bytes(value)) for value in (data, mapping, style))
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{fmt(width)}" height="{fmt(height)}" viewBox="0 0 {fmt(width)} {fmt(height)}" data-schema-version="1.0" data-tool-version="{TOOL_VERSION}" data-case-id={quoteattr(str(data["case_id"]))} data-data-sha256="{data_hash}" data-mapping-sha256="{mapping_hash}" data-style-sha256="{style_hash}">',
           f'<title>{escape(str(data["case_id"]))} source-value chart</title>',
           '<desc>Editable chart generated only from frozen source cells and declared mappings.</desc>',
           '<defs>']
    for index, series in enumerate(mapping["series"]):
        if index == 0:
            continue
        color = series["style"].get("color", "#2166AC")
        paths = {1: "M 0 6 L 6 0", 2: "M 0 0 L 6 6", 3: "M 0 3 L 6 3 M 3 0 L 3 6"}
        path = paths.get((index - 1) % 3 + 1, "M 0 6 L 6 0")
        out.append(f'<pattern id="hatch-{series["series_id"]}" width="6" height="6" patternUnits="userSpaceOnUse"><rect width="6" height="6" fill="{color}"/><path d="{path}" stroke="#263238" stroke-width="0.8" opacity="0.55"/></pattern>')
    out.extend(['</defs>',
           f'<rect id="chart-background" x="0" y="0" width="{fmt(width)}" height="{fmt(height)}" fill="{style["background"]}"/>',
           '<g id="layer-axes" data-layer="axes">'])
    axis_color, font = style["axis_color"], style["font_family"]
    x0, x1 = x_scale["range"]
    y0, y1 = y_scale["range"]
    axis_y = y0
    axis_x = x0
    out.append(f'<line id="axis-line-x" x1="{fmt(x0)}" y1="{fmt(axis_y)}" x2="{fmt(x1)}" y2="{fmt(axis_y)}" stroke="{axis_color}" stroke-width="{fmt(style["axis_stroke_width"])}"/>')
    out.append(f'<line id="axis-line-y" x1="{fmt(axis_x)}" y1="{fmt(y0)}" x2="{fmt(axis_x)}" y2="{fmt(y1)}" stroke="{axis_color}" stroke-width="{fmt(style["axis_stroke_width"])}"/>')
    if style["grid"] and y_scale["type"] in {"linear", "log"}:
        for index in range(style["tick_count"]):
            fraction = index / max(1, style["tick_count"] - 1)
            position = y0 + fraction * (y1 - y0)
            out.append(f'<line id="grid-y-{index}" x1="{fmt(x0)}" y1="{fmt(position)}" x2="{fmt(x1)}" y2="{fmt(position)}" stroke="{style["grid_color"]}" stroke-width="{fmt(style["grid_stroke_width"])}"/>')
    out.extend(['</g>', '<g id="layer-labels" data-layer="labels">'])
    for scale, orientation in ((x_scale, "x"), (y_scale, "y")):
        domain = scale["domain"]
        if scale["type"] in {"band", "categorical"}:
            ticks = [(value, band_center(scale, value)) for value in domain]
        else:
            ticks = []
            for index in range(style["tick_count"]):
                fraction = index / max(1, style["tick_count"] - 1)
                value = domain[0] + fraction * (domain[1] - domain[0])
                if scale["type"] == "log":
                    value = 10 ** (math.log10(domain[0]) + fraction * (math.log10(domain[1]) - math.log10(domain[0])))
                ticks.append((value, scale_value(scale, value)))
        for index, (value, position) in enumerate(ticks):
            label = str(value) if isinstance(value, str) else fmt(value)
            if orientation == "x":
                tick_id = scale.get("tick_svg_ids", {}).get(value, f'tick-{scale["scale_id"]}-{index}')
                out.append(f'<line x1="{fmt(position)}" y1="{fmt(axis_y)}" x2="{fmt(position)}" y2="{fmt(axis_y+5)}" stroke="{axis_color}" stroke-width="{fmt(style["axis_stroke_width"])}"/>')
                out.append(f'<text id="{tick_id}" x="{fmt(position)}" y="{fmt(axis_y+20)}" text-anchor="middle" font-family={quoteattr(font)} font-size="{fmt(style["font_size"])}" fill="{axis_color}">{escape(label)}</text>')
            else:
                out.append(f'<line x1="{fmt(axis_x-5)}" y1="{fmt(position)}" x2="{fmt(axis_x)}" y2="{fmt(position)}" stroke="{axis_color}" stroke-width="{fmt(style["axis_stroke_width"])}"/>')
                out.append(f'<text id="tick-{scale["scale_id"]}-{index}" x="{fmt(axis_x-9)}" y="{fmt(position+4)}" text-anchor="end" font-family={quoteattr(font)} font-size="{fmt(style["font_size"])}" fill="{axis_color}">{escape(label)}</text>')
    x_label_x, x_label_y = (x0 + x1) / 2, height - 16
    y_label_x, y_label_y = 22, (y0 + y1) / 2
    out.append(f'<text id="{x_scale["label_svg_id"]}" x="{fmt(x_label_x)}" y="{fmt(x_label_y)}" text-anchor="middle" font-family={quoteattr(font)} font-size="{fmt(style["font_size"]+1)}" font-weight="bold" fill="{axis_color}">{escape(x_scale["label"])}</text>')
    out.append(f'<text id="{y_scale["label_svg_id"]}" x="{fmt(y_label_x)}" y="{fmt(y_label_y)}" text-anchor="middle" transform="rotate(-90 {fmt(y_label_x)} {fmt(y_label_y)})" font-family={quoteattr(font)} font-size="{fmt(style["font_size"]+1)}" font-weight="bold" fill="{axis_color}">{escape(y_scale["label"])}</text>')
    if style.get("title"):
        out.append(f'<text id="chart-title" x="{fmt(width/2)}" y="24" text-anchor="middle" font-family={quoteattr(font)} font-size="{fmt(style["font_size"]+3)}" font-weight="bold" fill="{axis_color}">{escape(style["title"])}</text>')
    out.extend(['</g>', '<g id="layer-data" data-layer="data">'])
    series_order = {series["series_id"]: index for index, series in enumerate(mapping["series"])}
    row_order = {(series["series_id"], row_id): index for series in mapping["series"] for index, row_id in enumerate(series["row_ids"])}
    marks = sorted(mapping["marks"], key=lambda mark: (series_order[mark["series_id"]], row_order.get((mark["series_id"], mark["row_id"]), 0), mark["mark_id"]))
    positions = {}
    for mark in marks:
        x_map, y_map = one_mapping(mapping, mark, "x"), one_mapping(mapping, mark, "y")
        positions[mark["mark_id"]] = (coordinate(scales[x_map["scale_id"]], x_map["value"]), coordinate(scales[y_map["scale_id"]], y_map["value"]))
    x_band_step = abs(x1 - x0) / len(x_scale["domain"]) if x_scale["type"] in {"band", "categorical"} else 20
    for mark in marks:
        series = next(item for item in mapping["series"] if item["series_id"] == mark["series_id"])
        x_map, y_map = one_mapping(mapping, mark, "x"), one_mapping(mapping, mark, "y")
        x, y = positions[mark["mark_id"]]
        color = series["style"].get("color", "#2166AC")
        symbol = series["style"].get("symbol", "circle")
        dash = series["style"].get("line_dash", "solid")
        mapping_ids = " ".join(sorted(item["mapping_id"] for item in mappings_for(mapping, mark)))
        out.append(f'<g id="{mark["svg_id"]}" data-mark-id="{mark["mark_id"]}" data-mapping-ids="{mapping_ids}" data-table-id="{series["table_id"]}" data-row-id="{mark["row_id"]}" data-series-id="{series["series_id"]}" data-source-ids={quoteattr(source_ids(mapping, mark))} data-value={quoteattr(str(y_map["value"]))} data-raw={quoteattr(str(y_map["raw"]))} data-unit={quoteattr(y_map["unit"])}>')
        kind = mark["mark_type"]
        error_x = x
        if kind == "bar":
            require(y_scale["type"] in {"linear", "log"}, "bar y scale must be numeric")
            baseline = style["bar_baseline"]
            require(y_scale["type"] == "linear" and min(y_scale["domain"]) <= baseline <= max(y_scale["domain"]), "bar baseline must be zero/declared and inside a linear y domain")
            related = [item for item in mapping["series"] if any(m["channel"] == "x" and m["scale_id"] == x_scale["scale_id"] and m["series_id"] == item["series_id"] for m in mapping["mappings"])]
            count = max(1, len(related))
            bar_width = x_band_step * style["bar_width_fraction"] / count
            offset = (series_order[series["series_id"]] - (count - 1) / 2) * bar_width
            error_x = x + offset
            base = scale_value(y_scale, baseline)
            bar_fill = color if series_order[series["series_id"]] == 0 else f'url(#hatch-{series["series_id"]})'
            out.append(f'<rect id="{mark["svg_id"]}-bar" x="{fmt(error_x-bar_width/2)}" y="{fmt(min(y,base))}" width="{fmt(bar_width)}" height="{fmt(abs(base-y))}" fill="{bar_fill}" stroke="#263238" stroke-width="0.7" data-scale-y="{y_scale["scale_id"]}"/>')
        elif kind in {"point", "line", "area"}:
            out.append(symbol_svg(symbol, x, y, style["point_radius"], color))
            if kind in {"line", "area"}:
                next_mark = next((candidate for candidate in marks if series_order[candidate["series_id"]] == series_order[mark["series_id"]] and row_order.get((candidate["series_id"], candidate["row_id"]), -1) == row_order.get((series["series_id"], mark["row_id"]), -1) + 1), None)
                if next_mark:
                    nx, ny = positions[next_mark["mark_id"]]
                    dash_attr = "" if dash == "solid" else f' stroke-dasharray="{dash}"'
                    out.append(f'<line id="{mark["svg_id"]}-segment" x1="{fmt(x)}" y1="{fmt(y)}" x2="{fmt(nx)}" y2="{fmt(ny)}" stroke="{color}" stroke-width="{fmt(style["line_stroke_width"])}" fill="none"{dash_attr}/>')
                    if kind == "area":
                        base = scale_value(y_scale, style["bar_baseline"])
                        out.append(f'<path id="{mark["svg_id"]}-area" d="M {fmt(x)} {fmt(base)} L {fmt(x)} {fmt(y)} L {fmt(nx)} {fmt(ny)} L {fmt(nx)} {fmt(base)} Z" fill="{color}" fill-opacity="0.2" stroke="none"/>')
        elif kind == "heatmap_cell":
            require(x_scale["type"] in {"band", "categorical"} and y_scale["type"] in {"band", "categorical"}, "heatmap requires band/categorical x and y scales")
            color_map = one_mapping(mapping, mark, "color")
            color_scale = scales[color_map["scale_id"]]
            low, high = color_scale["domain"]
            fill = blend_colors(style["heatmap_low"], style["heatmap_high"], (color_map["value"] - low) / (high - low))
            cell_width = abs(x1 - x0) / len(x_scale["domain"])
            cell_height = abs(y1 - y0) / len(y_scale["domain"])
            out.append(f'<rect id="{mark["svg_id"]}-cell" x="{fmt(x-cell_width/2)}" y="{fmt(y-cell_height/2)}" width="{fmt(cell_width)}" height="{fmt(cell_height)}" fill="{fill}" stroke="#263238" stroke-width="0.5" data-color-value="{fmt(color_map["value"])}"/>')
        elif kind == "text":
            out.append(f'<text id="{mark["svg_id"]}-text" x="{fmt(x)}" y="{fmt(y)}" text-anchor="middle" font-family={quoteattr(font)} font-size="{fmt(style["font_size"])}" fill="{color}">{escape(str(y_map["raw"]))}</text>')
        elif kind != "errorbar":
            raise ToolError(f"unsupported mark type {kind}")
        error = series.get("error")
        if error:
            representation = error["representation"]
            if representation == "symmetric":
                error_map = one_mapping(mapping, mark, "error")
                low_value, high_value = y_map["value"] - error_map["value"], y_map["value"] + error_map["value"]
            else:
                low_map, high_map = one_mapping(mapping, mark, "error_low"), one_mapping(mapping, mark, "error_high")
                if representation == "bounds":
                    low_value, high_value = low_map["value"], high_map["value"]
                else:
                    low_value, high_value = y_map["value"] - low_map["value"], y_map["value"] + high_map["value"]
            require(low_value <= high_value, f"error bounds reversed for {mark['mark_id']}")
            require(min(y_scale["domain"]) <= low_value <= high_value <= max(y_scale["domain"]), f"error endpoint outside declared domain for {mark['mark_id']}; revise the sourced scale explicitly")
            low, high = scale_value(y_scale, low_value), scale_value(y_scale, high_value)
            cap = style["error_cap_width"] / 2
            out.append(f'<g id="{mark["svg_id"]}-error" data-error-kind={quoteattr(error["kind"])} data-error-representation="{representation}" data-low-value="{fmt(low_value)}" data-high-value="{fmt(high_value)}">')
            out.append(f'<line x1="{fmt(error_x)}" y1="{fmt(low)}" x2="{fmt(error_x)}" y2="{fmt(high)}" stroke="#263238" stroke-width="{fmt(style["error_stroke_width"])}"/>')
            out.append(f'<line x1="{fmt(error_x-cap)}" y1="{fmt(low)}" x2="{fmt(error_x+cap)}" y2="{fmt(low)}" stroke="#263238" stroke-width="{fmt(style["error_stroke_width"])}"/>')
            out.append(f'<line x1="{fmt(error_x-cap)}" y1="{fmt(high)}" x2="{fmt(error_x+cap)}" y2="{fmt(high)}" stroke="#263238" stroke-width="{fmt(style["error_stroke_width"])}"/>')
            out.append('</g>')
        out.append('</g>')
    out.extend(['</g>', '<g id="layer-legend" data-layer="legend">'])
    if style["legend_visible"]:
        legend_x, legend_y = min(x0, x1), 48 if style.get("title") else 18
        for legend in mapping["legend_entries"]:
            series = next(item for item in mapping["series"] if item["series_id"] == legend["series_id"])
            label = legend["label"]
            item_width = 30 + sum(1.0 if ord(char) > 0x2E80 else 0.6 for char in label) * style["font_size"]
            if legend_x + item_width > width - 12:
                legend_x = min(x0, x1)
                legend_y += 22
            require(legend_y < min(y0, y1) - 8, "legend does not fit above plot; adjust style/ranges")
            out.append(f'<g id="{legend["svg_id"]}" data-series-id="{series["series_id"]}" data-legend-id="{legend["legend_id"]}">')
            kinds = {mark["mark_type"] for mark in marks if mark["series_id"] == series["series_id"]}
            if kinds == {"bar"}:
                legend_fill = series["style"].get("color", "#2166AC") if series_order[series["series_id"]] == 0 else f'url(#hatch-{series["series_id"]})'
                out.append(f'<rect x="{fmt(legend_x)}" y="{fmt(legend_y-11)}" width="12" height="10" fill="{legend_fill}" stroke="#263238" stroke-width="0.7"/>')
            else:
                out.append(symbol_svg(series["style"].get("symbol", "circle"), legend_x + 6, legend_y - 4, 4, series["style"].get("color", "#2166AC")))
            out.append(f'<text x="{fmt(legend_x+18)}" y="{fmt(legend_y)}" font-family={quoteattr(font)} font-size="{fmt(style["font_size"])}" fill="{axis_color}">{escape(label)}</text>')
            out.append('</g>')
            legend_x += item_width
    out.extend(['</g>', '</svg>'])
    return ("\n".join(out) + "\n").encode("utf-8")


def luminance(color):
    values = []
    for channel in [int(color[index:index+2], 16) for index in (1, 3, 5)]:
        value = channel / 255
        values.append(value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4)
    return 0.2126 * values[0] + 0.7152 * values[1] + 0.0722 * values[2]


def contrast(first, second):
    high, low = sorted((luminance(first), luminance(second)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def number(node, name, default=0.0):
    try:
        value = float(node.get(name, default))
        return value if math.isfinite(value) else default
    except (TypeError, ValueError):
        return default


def text_box(node):
    size = max(0.1, number(node, "font-size", 12))
    text = "".join(node.itertext())
    width = sum((1.0 if ord(char) > 0x2E80 else 0.34 if char.isspace() else 0.60) * size for char in text)
    x, y = number(node, "x"), number(node, "y")
    anchor = node.get("text-anchor", "start")
    if anchor == "middle":
        x -= width / 2
    elif anchor == "end":
        x -= width
    box = {"x": x, "y": y - size, "width": width, "height": size * 1.25}
    transform = node.get("transform", "")
    match = re.fullmatch(r"rotate\(-90\s+([-0-9.]+)\s+([-0-9.]+)\)", transform)
    if match:
        cx, cy = float(match.group(1)), float(match.group(2))
        box = {"x": cx - size, "y": cy - width / 2, "width": size * 1.25, "height": width}
    return box


def overlap(a, b):
    return max(0, min(a["x"] + a["width"], b["x"] + b["width"]) - max(a["x"], b["x"])) * max(0, min(a["y"] + a["height"], b["y"] + b["height"]) - max(a["y"], b["y"]))


def design_audit(data, mapping, style, svg_bytes, final_scale=1.0, min_font=7.0, min_stroke=0.5, strict=False):
    require(is_num(final_scale) and final_scale > 0, "final_scale must be positive")
    expected = render_svg(data, mapping, style)
    issues = []
    def add(severity, code, message):
        issues.append({"severity": severity, "code": code, "message": message})
    try:
        root = ET.fromstring(svg_bytes)
    except ET.ParseError as exc:
        raise ToolError(f"SVG is not XML: {exc}") from exc
    style = resolved_style(style)
    width, height = style["width"], style["height"]
    ids = {}
    for node in root.iter():
        if node.get("id"):
            if node.get("id") in ids:
                add("error", "duplicate_id", f"duplicate SVG ID {node['id']}")
            ids[node.get("id")] = node
        stroke = node.get("stroke")
        if stroke and stroke != "none":
            if number(node, "stroke-width", 1) * final_scale < min_stroke:
                add("error", "minimum_stroke", f"stroke below final-size minimum on {node.get('id', node.tag)}")
            if COLOR_RE.fullmatch(stroke) and not node.get("id", "").startswith("grid-") and contrast(stroke, style["background"]) < 3:
                add("warning", "stroke_contrast", f"low-contrast stroke {stroke}; verify non-color cues")
    texts = []
    for node in root.iter():
        if not node.tag.endswith("text") or not "".join(node.itertext()).strip():
            continue
        size = number(node, "font-size", 12)
        if size * final_scale < min_font:
            add("error", "minimum_font", f"text {''.join(node.itertext())!r} is below final-size minimum")
        box = text_box(node)
        texts.append((node, box))
        if box["x"] < -0.5 or box["y"] < -0.5 or box["x"] + box["width"] > width + 0.5 or box["y"] + box["height"] > height + 0.5:
            add("error", "text_overflow", f"text overflows canvas: {''.join(node.itertext())!r}")
        color = node.get("fill", "#000000")
        if COLOR_RE.fullmatch(color) and contrast(color, style["background"]) < 4.5:
            add("error", "text_contrast", f"text contrast below 4.5:1: {''.join(node.itertext())!r}")
    for index, (left, a) in enumerate(texts):
        for right, b in texts[index + 1:]:
            if overlap(a, b) > 1:
                add("error", "text_collision", f"labels collide: {''.join(left.itertext())!r} / {''.join(right.itertext())!r}")
    for mark in mapping["marks"]:
        group = ids.get(mark["svg_id"])
        if group is None:
            add("error", "missing_mark", f"missing mark group {mark['svg_id']}")
            continue
        expected_ids = {item["mapping_id"] for item in mapping["mappings"] if item["mark_id"] == mark["mark_id"]}
        actual_ids = set(group.get("data-mapping-ids", "").split())
        if actual_ids != expected_ids:
            add("error", "mapping_links", f"mark {mark['mark_id']} mapping IDs differ")
    for scale in mapping["scales"]:
        label = ids.get(scale["label_svg_id"])
        if label is None or "".join(label.itertext()).strip() != scale["label"]:
            add("error", "axis_label", f"axis/unit label mismatch for {scale['scale_id']}")
        if scale["type"] == "band":
            for category, tick_id in scale["tick_svg_ids"].items():
                tick = ids.get(tick_id)
                if tick is None or "".join(tick.itertext()).strip() != category:
                    add("error", "category_tick", f"category mismatch {category!r}")
    for legend in mapping["legend_entries"]:
        node = ids.get(legend["svg_id"])
        if node is None or "".join(node.itertext()).strip() != legend["label"] or node.get("data-series-id") != legend["series_id"]:
            add("error", "legend_mapping", f"legend mapping mismatch for {legend['series_id']}")
    deterministic = svg_bytes == expected
    if not deterministic:
        add("error", "deterministic_rerender", "SVG differs from a fresh render of frozen inputs")
    report = {"schema_version": "1.0", "tool_version": TOOL_VERSION, "status": "fail" if any(item["severity"] == "error" for item in issues) or (strict and issues) else "pass_with_warnings" if issues else "pass", "issue_counts": {"error": sum(item["severity"] == "error" for item in issues), "warning": sum(item["severity"] == "warning" for item in issues)}, "issues": issues, "final_scale": final_scale, "min_font_size": min_font, "min_stroke": min_stroke, "deterministic_rerender": deterministic, "svg_sha256": sha256_bytes(svg_bytes), "limits": "Text bounds are conservative estimates; actual renderer font substitution, exports, scientific correctness, and statistical validity still require inspection."}
    return report


def png_audit(path: Path, expected_width=None, expected_height=None):
    data = path.read_bytes()
    require(data.startswith(b"\x89PNG\r\n\x1a\n") and data[12:16] == b"IHDR", "PNG signature/IHDR missing")
    width, height = struct.unpack(">II", data[16:24])
    bit_depth, color_type = data[24], data[25]
    require(bit_depth == 8 and color_type in {2, 6}, "PNG must be 8-bit RGB/RGBA")
    channels = {2: 3, 6: 4}[color_type]
    offset, compressed, ended = 8, [], False
    while offset < len(data):
        require(offset + 12 <= len(data), "truncated PNG chunk")
        size = struct.unpack(">I", data[offset:offset+4])[0]
        kind = data[offset+4:offset+8]
        payload = data[offset+8:offset+8+size]
        require(offset + 12 + size <= len(data), "truncated PNG payload")
        crc = struct.unpack(">I", data[offset+8+size:offset+12+size])[0]
        require(binascii.crc32(kind + payload) & 0xFFFFFFFF == crc, "PNG CRC mismatch")
        if kind == b"IDAT":
            compressed.append(payload)
        if kind == b"IEND":
            require(size == 0 and offset + 12 == len(data), "invalid PNG IEND/trailing bytes")
            ended = True
        offset += size + 12
    require(ended and compressed, "PNG IDAT/IEND missing")
    raw = zlib.decompress(b"".join(compressed))
    stride = 1 + width * channels
    require(len(raw) == height * stride and all(raw[row*stride] in {0,1,2,3,4} for row in range(height)), "PNG scanlines invalid")
    if expected_width is not None:
        require((width, height) == (expected_width, expected_height), f"PNG dimensions {(width,height)} != {(expected_width,expected_height)}")
    report = {"width": width, "height": height, "bit_depth": bit_depth, "color_type": "RGB" if color_type == 2 else "RGBA", "crc_zlib": "pass", "warnings": []}
    try:
        image_module = importlib.import_module("PIL.Image")
    except (ImportError, OSError) as exc:
        warning = f"Pillow unavailable ({exc}); PNG CRC/zlib/scanlines passed, but independent verify/reopen/full-load decoding was not performed."
        report["pillow"] = {"available": False, "status": "unavailable", "limitation": warning}
        report["warnings"].append(warning)
    else:
        try:
            with image_module.open(io.BytesIO(data)) as image:
                image.verify()
            with image_module.open(io.BytesIO(data)) as image:
                image.load()
                require(tuple(image.size) == (width, height), f"Pillow decoded dimensions {image.size} != {(width,height)}")
            report["pillow"] = {"available": True, "status": "pass", "verify": "pass", "reopen_full_load": "pass", "dimensions": "pass", "version": getattr(image_module, "__version__", "unknown")}
        except Exception as exc:
            raise ToolError(f"Pillow PNG verify/reopen/load failed: {exc}") from exc
    return report


def _check_pdf_page_details(page_count, page_size, expected_size):
    """Fail only on recognized contradictions; unknown page metadata stays a warning."""
    if page_count is not None:
        require(page_count == 1, f"PDF must contain exactly one page; recognized page count is {page_count}")
    if page_size is not None:
        width, height = page_size
        require(math.isfinite(width) and math.isfinite(height) and width > 0 and height > 0, f"PDF page size is invalid: {page_size}")
        if expected_size is not None:
            expected_width, expected_height = expected_size
            scale_x, scale_y = width / expected_width, height / expected_height
            require(abs(scale_x - scale_y) <= 0.002, f"PDF MediaBox/page aspect ratio {page_size} != SVG {(expected_width,expected_height)}")
            # Numeric SVG dimensions are CSS px. Renderers commonly emit either
            # matching user units or 72/96=0.75 PDF points per SVG pixel.
            require(any(abs(scale_x - allowed) <= 0.002 for allowed in (1.0, 0.75)), f"PDF MediaBox/page size {page_size} does not match SVG {(expected_width,expected_height)} at 1.0 or 0.75 scale")


def _optional_pdf_audit(path: Path, expected_width=None, expected_height=None):
    expected = (expected_width, expected_height) if expected_width is not None and expected_height is not None else None
    warnings = []
    try:
        pypdf = importlib.import_module("pypdf")
    except (ImportError, OSError) as exc:
        warnings.append(f"pypdf unavailable ({exc})")
    else:
        try:
            reader = pypdf.PdfReader(str(path))
            page_count = len(reader.pages)
            page_size = None
            if page_count:
                box = reader.pages[0].mediabox
                page_size = (float(box.width), float(box.height))
            _check_pdf_page_details(page_count, page_size, expected)
            if page_count and page_size is None:
                warnings.append("pypdf did not expose a recognizable MediaBox/page size; manual rendered-page size review remains required")
            return {"backend": "pypdf", "status": "warning" if page_count and page_size is None else "pass", "page_count": page_count, "page_width": page_size[0] if page_size else None, "page_height": page_size[1] if page_size else None, "warnings": warnings}
        except ToolError:
            raise
        except Exception as exc:
            warnings.append(f"pypdf could not recognize page count/MediaBox ({exc}); trying pdfinfo without treating unknown metadata as a page-count failure")
    executable = shutil.which("pdfinfo")
    if executable:
        try:
            completed = subprocess.run([executable, str(path)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=20, check=False)
            if completed.returncode != 0:
                warnings.append(f"pdfinfo exited {completed.returncode}: {completed.stderr.strip() or completed.stdout.strip()}")
            else:
                output = completed.stdout
                page_match = re.search(r"^Pages:\s*(\d+)\s*$", output, re.M)
                size_match = re.search(r"^Page size:\s*([0-9.]+)\s+x\s+([0-9.]+)\s+pts", output, re.M)
                page_count = int(page_match.group(1)) if page_match else None
                page_size = (float(size_match.group(1)), float(size_match.group(2))) if size_match else None
                if page_count is None:
                    warnings.append("pdfinfo did not report a recognizable page count; this is not by itself a validation failure")
                if page_size is None:
                    warnings.append("pdfinfo did not report a recognizable page size; manual rendered-page size review remains required")
                _check_pdf_page_details(page_count, page_size, expected)
                return {"backend": "pdfinfo", "status": "pass" if page_count is not None and page_size is not None else "warning", "page_count": page_count, "page_width": page_size[0] if page_size else None, "page_height": page_size[1] if page_size else None, "warnings": warnings}
        except ToolError:
            raise
        except (OSError, subprocess.SubprocessError, ValueError) as exc:
            warnings.append(f"pdfinfo could not recognize page metadata: {exc}")
    else:
        warnings.append("pdfinfo executable unavailable")
    warnings.append("PDF single-page/MediaBox verification unavailable or inconclusive; retain rendered-page visual review.")
    return {"backend": None, "status": "unavailable", "page_count": None, "page_width": None, "page_height": None, "warnings": warnings}


def pdf_audit(path: Path, expected_width=None, expected_height=None):
    data = path.read_bytes()
    header = re.match(rb"%PDF-(\d\.\d)", data)
    require(header is not None and b"%%EOF" in data[-2048:], "PDF header/EOF missing")
    matches = list(re.finditer(rb"startxref\s+(\d+)\s+%%EOF\s*$", data))
    require(matches, "PDF startxref missing")
    offset = int(matches[-1].group(1))
    require(0 <= offset < len(data) and (data[offset:offset+4] == b"xref" or re.match(rb"\d+\s+\d+\s+obj", data[offset:])), "PDF xref offset invalid")
    report = {"header": "PDF-" + header.group(1).decode(), "xref_eof": "pass", "font_embedding": "unknown; inspect renderer output"}
    report.update(_optional_pdf_audit(path, expected_width, expected_height))
    report["page_check"] = {key: report[key] for key in ("backend", "status", "page_count", "page_width", "page_height", "warnings")}
    return report


def program_version(command):
    try:
        result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=20, check=False)
        return result.stdout.strip().splitlines()[0] if result.stdout.strip() else "version unavailable"
    except (OSError, subprocess.SubprocessError):
        return "version unavailable"


def discover_renderer(requested="auto"):
    names = ("cairosvg", "vl-convert", "rsvg-convert", "inkscape") if requested == "auto" else (requested,)
    attempted = []
    for name in names:
        if name == "cairosvg":
            try:
                module = importlib.import_module("cairosvg")
                return {"name": name, "version": getattr(module, "__version__", "unknown"), "module": module}
            except (ImportError, OSError) as exc:
                attempted.append(f"cairosvg: {exc}")
        else:
            executable = shutil.which(name)
            if executable:
                return {"name": name, "version": program_version([executable, "--version"]), "executable": executable}
            attempted.append(f"{name}: executable not found")
    return {"name": None, "attempted": attempted}


def run_renderer(backend, svg_path, png_path=None, pdf_path=None):
    name = backend["name"]
    commands = []
    if name == "cairosvg":
        module = backend["module"]
        root = ET.parse(svg_path).getroot()
        width, height = int(round(float(root.get("width")))), int(round(float(root.get("height"))))
        if png_path:
            module.svg2png(url=str(svg_path), write_to=str(png_path), output_width=width, output_height=height)
            commands.append(f"cairosvg.svg2png(url=SVG, output_width={width}, output_height={height})")
        if pdf_path:
            module.svg2pdf(url=str(svg_path), write_to=str(pdf_path))
            commands.append("cairosvg.svg2pdf(url=SVG)")
        return commands
    executable = backend["executable"]
    for fmt, output in (("png", png_path), ("pdf", pdf_path)):
        if not output:
            continue
        if name == "vl-convert":
            command = [executable, "svg2" + fmt, "--input", str(svg_path), "--output", str(output)]
        elif name == "rsvg-convert":
            command = [executable, "-f", fmt, "-o", str(output), str(svg_path)]
        elif name == "inkscape":
            command = [executable, str(svg_path), "--export-type=" + fmt, "--export-filename=" + str(output)]
        else:
            raise ToolError(f"unsupported renderer {name}")
        result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=120, check=False)
        commands.append(command)
        if result.returncode != 0:
            raise ToolError(f"renderer exited {result.returncode}: {command!r}: {result.stderr.strip() or result.stdout.strip()}")
    return commands


def export_svg(svg_path: Path, formats, renderer="auto", out_dir=None, audit_path=None):
    out_dir = out_dir or svg_path.parent
    formats = [item.strip() for item in formats.split(",") if item.strip()] if isinstance(formats, str) else list(formats)
    require(formats and set(formats) <= {"png", "pdf"}, "formats must contain png and/or pdf")
    backend = discover_renderer(renderer)
    record = {key: value for key, value in backend.items() if key != "module"}
    report = {"schema_version": "1.0", "tool_version": TOOL_VERSION, "svg": str(svg_path), "svg_sha256": sha256_file(svg_path), "requested_formats": formats, "renderer": record, "artifacts": {}, "errors": [], "warnings": []}
    if not backend.get("name"):
        report["status"] = "failed"
        report["errors"].append("No requested SVG renderer is available. Searched: " + "; ".join(backend["attempted"]) + ". SVG retained; no preview claimed.")
        if audit_path:
            atomic_json(audit_path, report)
        raise ToolError(report["errors"][0])
    png_path = out_dir / (svg_path.stem + ".png") if "png" in formats else None
    pdf_path = out_dir / (svg_path.stem + ".pdf") if "pdf" in formats else None
    try:
        commands = run_renderer(backend, svg_path, png_path, pdf_path)
        report["renderer"]["commands"] = commands
        root = ET.parse(svg_path).getroot()
        expected = (int(round(float(root.get("width")))), int(round(float(root.get("height")))))
        for fmt, path in (("png", png_path), ("pdf", pdf_path)):
            if path:
                check = png_audit(path, *expected) if fmt == "png" else pdf_audit(path, *expected)
                report["warnings"].extend(check.get("warnings", []))
                report["artifacts"][fmt] = {"path": str(path), "sha256": sha256_file(path), "bytes": path.stat().st_size, "audit": check}
        report["status"] = "pass_with_unconfirmed_visual_review"
    except Exception as exc:
        report["status"] = "partial" if report["artifacts"] else "failed"
        report["errors"].append(str(exc))
        if audit_path:
            atomic_json(audit_path, report)
        raise ToolError(f"export failed; SVG retained: {exc}") from exc
    if audit_path:
        atomic_json(audit_path, report)
    return report


def build(data_path, mapping_path, style_path, out_dir, stem="figure", export_formats=None, renderer="auto", final_scale=1.0, min_font=7.0, min_stroke=0.5, strict=False):
    require(ID_RE.fullmatch(stem), "invalid stem")
    data, mapping, style_input = load_json(data_path), load_json(mapping_path), load_json(style_path)
    style = resolved_style(style_input)
    svg = render_svg(data, mapping, style_input)
    require(svg == render_svg(data, mapping, style_input), "nondeterministic internal render")
    out_dir.mkdir(parents=True, exist_ok=True)
    svg_path = out_dir / (stem + ".svg")
    atomic_bytes(svg_path, svg)
    script_path = out_dir / "plot_chart.py"
    atomic_bytes(script_path, Path(__file__).read_bytes())
    design_path = out_dir / "design_audit.json"
    design = design_audit(data, mapping, style_input, svg, final_scale, min_font, min_stroke, strict)
    atomic_json(design_path, design)
    export_report = None
    export_error = None
    if export_formats:
        try:
            export_report = export_svg(svg_path, export_formats, renderer, out_dir, out_dir / "export_checks.json")
        except ToolError as exc:
            export_error = str(exc)
    audit = {"schema_version": "1.0", "tool_version": TOOL_VERSION, "case_id": data["case_id"], "inputs": {"data": {"path": str(data_path), "sha256": sha256_bytes(canonical_bytes(data))}, "mapping": {"path": str(mapping_path), "sha256": sha256_bytes(canonical_bytes(mapping))}, "style": {"path": str(style_path), "sha256": sha256_bytes(canonical_bytes(style_input))}}, "outputs": {"svg": {"path": str(svg_path), "sha256": sha256_bytes(svg)}, "plot_script": {"path": str(script_path), "sha256": sha256_file(script_path)}, "design_audit": str(design_path)}, "deterministic_svg": True, "design_status": design["status"], "export_status": export_report["status"] if export_report else ("failed" if export_error else "not_requested"), "export_error": export_error, "status": "failed" if export_error or design["status"] == "fail" else "pass_with_unconfirmed_visual_review", "scientific_and_visual_review": "still required"}
    atomic_json(out_dir / "build_audit.json", audit)
    if export_error:
        raise ToolError(export_error)
    if design["status"] == "fail":
        raise ToolError("design audit failed; see design_audit.json")
    return audit


def update_cell(data_path, mapping_path, table_id, row_id, field, raw, value, unit, source_path, source_sha256, out_data, out_mapping):
    data, mapping = load_json(data_path), load_json(mapping_path)
    require(isinstance(raw, str) and isinstance(unit, str), "raw/unit are required strings")
    require(isinstance(source_sha256, str) and HEX_RE.fullmatch(source_sha256), "source SHA-256 must be actual lowercase hex")
    source_path = Path(source_path)
    require(source_path.is_file() and sha256_file(source_path) == source_sha256, "source path/hash does not match actual updated source bytes")
    table = next(table for table in data["tables"] if table["table_id"] == table_id)
    row = next(row for row in table["rows"] if row["row_id"] == row_id)
    column = next(column for column in table["columns"] if column["name"] == field)
    require(column["unit"] == unit, "updated unit differs from declared column; perform a separately reviewed unit/schema change")
    cell = row["cells"][field]
    before = copy.deepcopy(cell)
    cell.update({"raw": raw, "value": value, "unit": unit, "status": "present"})
    for source in data["sources"]:
        if source["source_id"] == table["source_id"]:
            source["path"], source["sha256"] = str(source_path), source_sha256
    mapping["tables"] = copy.deepcopy(data["tables"])
    mapping["sources"] = copy.deepcopy(data["sources"])
    matches = [item for item in mapping["mappings"] if item["table_id"] == table_id and item["row_id"] == row_id and item["field"] == field]
    require(matches, "no mapping references the updated cell")
    for item in matches:
        item["raw"], item["value"], item["unit"] = raw, value, unit
    regenerate_geometry(mapping)
    atomic_json(out_data, data)
    atomic_json(out_mapping, mapping)
    record = {"status": "updated_from_hashed_source", "table_id": table_id, "row_id": row_id, "field": field, "before": before, "after": cell, "source_path": str(source_path), "source_sha256": source_sha256, "affected_mapping_ids": [item["mapping_id"] for item in matches], "note": "Caller must have reread the actual cell and reviewed locators; this command does not infer scientific data."}
    return record


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=TOOL_VERSION)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("init-result", help="write early partial result with the complete output contract")
    p.add_argument("--case", type=Path, required=True); p.add_argument("--output", type=Path, required=True); p.add_argument("--contract-snapshot", type=Path)
    p = sub.add_parser("build", help="build editable SVG and self-contained plot_chart.py")
    for name in ("data", "mapping", "style"):
        p.add_argument("--" + name, type=Path, required=True)
    p.add_argument("--out-dir", type=Path, required=True); p.add_argument("--stem", default="figure")
    p.add_argument("--export", dest="formats", help="comma-separated real exports: png,pdf")
    p.add_argument("--renderer", default="auto", choices=("auto", "cairosvg", "vl-convert", "rsvg-convert", "inkscape"))
    p.add_argument("--final-scale", type=float, default=1.0); p.add_argument("--min-font-size", type=float, default=7.0); p.add_argument("--min-stroke", type=float, default=0.5); p.add_argument("--strict", action="store_true")
    p = sub.add_parser("export", help="export an existing final SVG with a discovered real renderer")
    p.add_argument("--svg", type=Path, required=True); p.add_argument("--formats", required=True); p.add_argument("--out-dir", type=Path); p.add_argument("--renderer", default="auto", choices=("auto", "cairosvg", "vl-convert", "rsvg-convert", "inkscape")); p.add_argument("--audit", type=Path)
    p = sub.add_parser("verify-rerender", help="compare final SVG with frozen-input rerender")
    for name in ("data", "mapping", "style", "svg"):
        p.add_argument("--" + name, type=Path, required=True)
    p.add_argument("--output", type=Path)
    p = sub.add_parser("audit-design", help="check final chart geometry, text, contrast, mappings, and rerender")
    for name in ("data", "mapping", "style", "svg"):
        p.add_argument("--" + name, type=Path, required=True)
    p.add_argument("--output", type=Path, required=True); p.add_argument("--final-scale", type=float, default=1.0); p.add_argument("--min-font-size", type=float, default=7.0); p.add_argument("--min-stroke", type=float, default=0.5); p.add_argument("--strict", action="store_true")
    p = sub.add_parser("update-cell", help="apply a reread hashed-source cell and regenerate mapping geometry/indexes")
    p.add_argument("--data", type=Path, required=True); p.add_argument("--mapping", type=Path, required=True); p.add_argument("--table", required=True); p.add_argument("--row", required=True); p.add_argument("--field", required=True); p.add_argument("--raw", required=True); p.add_argument("--value", required=True, help="typed JSON value, e.g. 1.8 or \"A\""); p.add_argument("--unit", required=True); p.add_argument("--source", type=Path, required=True); p.add_argument("--source-sha256", required=True); p.add_argument("--out-data", type=Path, required=True); p.add_argument("--out-mapping", type=Path, required=True); p.add_argument("--record", type=Path, required=True)
    return parser


def legacy_main(argv):
    """Compatibility CLI for the delivered plot_chart.py used in earlier examples."""
    parser = argparse.ArgumentParser(description="Replot a frozen source-value chart")
    parser.add_argument("--data", type=Path, required=True); parser.add_argument("--mapping", type=Path, required=True); parser.add_argument("--style", type=Path, required=True); parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--png", type=Path); parser.add_argument("--pdf", type=Path); parser.add_argument("--renderer", default="auto")
    args = parser.parse_args(argv)
    data, mapping, style = load_json(args.data), load_json(args.mapping), load_json(args.style)
    atomic_bytes(args.output, render_svg(data, mapping, style))
    if args.png or args.pdf:
        formats = ",".join(name for name, value in (("png", args.png), ("pdf", args.pdf)) if value)
        report = export_svg(args.output, formats, args.renderer, args.output.parent, args.output.parent / "export_checks.json")
        if args.png and Path(report["artifacts"]["png"]["path"]) != args.png:
            shutil.copyfile(report["artifacts"]["png"]["path"], args.png)
        if args.pdf and Path(report["artifacts"]["pdf"]["path"]) != args.pdf:
            shutil.copyfile(report["artifacts"]["pdf"]["path"], args.pdf)
    print(f"plotted {args.output}")
    return 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    try:
        if argv and argv[0].startswith("--") and argv[0] != "--version":
            return legacy_main(argv)
        args = build_parser().parse_args(argv)
        if args.command == "init-result":
            result = init_result(args.case, args.output, args.contract_snapshot)
            print(f"initialized early partial result: {args.output}; status={result['status']}")
        elif args.command == "build":
            audit = build(args.data, args.mapping, args.style, args.out_dir, args.stem, args.formats, args.renderer, args.final_scale, args.min_font_size, args.min_stroke, args.strict)
            print(f"built {args.out_dir / (args.stem + '.svg')}; deterministic SVG; design {audit['design_status']}; exports {audit['export_status']}")
        elif args.command == "export":
            report = export_svg(args.svg, args.formats, args.renderer, args.out_dir, args.audit)
            print(f"exports {report['status']}: {', '.join(report['artifacts'])}")
        elif args.command == "verify-rerender":
            actual = args.svg.read_bytes(); expected = render_svg(load_json(args.data), load_json(args.mapping), load_json(args.style))
            report = {"status": "pass" if actual == expected else "fail", "byte_identical": actual == expected, "expected_svg_sha256": sha256_bytes(expected), "actual_svg_sha256": sha256_bytes(actual), "tool_version": TOOL_VERSION}
            if args.output:
                atomic_json(args.output, report)
            require(actual == expected, "deterministic rerender mismatch")
            print(f"rerender pass: {report['actual_svg_sha256']}")
        elif args.command == "audit-design":
            report = design_audit(load_json(args.data), load_json(args.mapping), load_json(args.style), args.svg.read_bytes(), args.final_scale, args.min_font_size, args.min_stroke, args.strict)
            atomic_json(args.output, report)
            print(f"design {report['status']}: {report['issue_counts']}")
            if report["status"] == "fail":
                return 1
        elif args.command == "update-cell":
            try:
                value = json.loads(args.value, parse_constant=reject_constant)
            except ValueError as exc:
                raise ToolError(f"--value must be typed JSON: {exc}") from exc
            record = update_cell(args.data, args.mapping, args.table, args.row, args.field, args.raw, value, args.unit, args.source, args.source_sha256, args.out_data, args.out_mapping)
            atomic_json(args.record, record)
            print(f"updated {len(record['affected_mapping_ids'])} mapping(s); regenerate the SVG and change log")
        return 0
    except ToolError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    except (OSError, ValueError, KeyError, StopIteration, ET.ParseError, zlib.error) as exc:
        print(f"RUNTIME/INPUT FAILURE: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 3
    except Exception as exc:
        print(f"RUNTIME FAILURE: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
