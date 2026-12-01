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
import csv
from decimal import Decimal, InvalidOperation
import hashlib
import importlib
import io
import json
import math
from pathlib import Path
import posixpath
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape, quoteattr
import zlib

TOOL_VERSION = "1.2.0"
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


def check_json_numbers(value, path="$"):
    """Reject overflow numbers such as 1e999 as well as NaN/Infinity constants."""
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError(f"non-finite JSON number at {path}")
    if isinstance(value, dict):
        for key, child in value.items():
            check_json_numbers(child, f"{path}.{key}")
    elif isinstance(value, list):
        for index, child in enumerate(value):
            check_json_numbers(child, f"{path}[{index}]")


def load_json(path: Path):
    try:
        with path.open("r", encoding="utf-8") as handle:
            value = json.load(handle, object_pairs_hook=no_duplicates, parse_constant=reject_constant)
        check_json_numbers(value)
        return value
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


def source_column_index(reference):
    """Convert an actual spreadsheet/CSV column letter (A=1) to zero-based."""
    require(isinstance(reference, str) and re.fullmatch(r"[A-Za-z]+", reference), f"source_column must be an actual column letter, found {reference!r}")
    result = 0
    for char in reference.upper():
        result = result * 26 + ord(char) - ord("A") + 1
    return result - 1


def xml_local(node):
    return node.tag.rsplit("}", 1)[-1]


def read_csv_source(path):
    try:
        text = path.read_bytes().decode("utf-8-sig")
        records = list(csv.reader(io.StringIO(text, newline="")))
    except (OSError, UnicodeError, csv.Error) as exc:
        raise ToolError(f"cannot read CSV {path}: {exc}") from exc
    require(records, f"CSV {path} is empty")
    # CSV source_row is the one-based data-record number, excluding the header.
    return {"header": records[0], "rows": {index: row for index, row in enumerate(records[1:], 1)}, "row_convention": "one-based data record excluding header"}


def xlsx_shared_strings(archive):
    try:
        root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
    except KeyError:
        return []
    except ET.ParseError as exc:
        raise ToolError(f"invalid XLSX shared strings: {exc}") from exc
    return ["".join(node.itertext()) for node in root if xml_local(node) == "si"]


def xlsx_sheet_name(table, workbook):
    sheets = [node for node in workbook.iter() if xml_local(node) == "sheet"]
    require(sheets, "XLSX workbook has no sheets")
    requested = table.get("sheet")
    if not requested:
        match = re.search(r"\bsheet\s+'([^']+)'", table.get("locator", ""))
        requested = match.group(1) if match else None
    if requested:
        matches = [node for node in sheets if node.get("name") == requested]
        require(len(matches) == 1, f"XLSX sheet {requested!r} is absent or duplicated")
        return matches[0]
    require(len(sheets) == 1, "multi-sheet XLSX requires table.sheet or locator sheet 'Name'")
    return sheets[0]


def read_xlsx_source(path, table):
    try:
        with zipfile.ZipFile(path) as archive:
            workbook = ET.fromstring(archive.read("xl/workbook.xml"))
            relationships = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
            rel_targets = {node.get("Id"): node.get("Target") for node in relationships if xml_local(node) == "Relationship"}
            sheet = xlsx_sheet_name(table, workbook)
            # ElementTree expanded attribute names end in }id; avoid hard-coding a namespace.
            rel_id = next((value for key, value in sheet.attrib.items() if key.rsplit("}", 1)[-1] == "id"), None)
            target = rel_targets.get(rel_id)
            require(target, "XLSX sheet relationship is missing")
            member = target.lstrip("/") if target.startswith("/") else posixpath.normpath(posixpath.join("xl", target))
            worksheet = ET.fromstring(archive.read(member))
            shared = xlsx_shared_strings(archive)
    except (OSError, KeyError, zipfile.BadZipFile, ET.ParseError) as exc:
        raise ToolError(f"cannot read XLSX {path}: {exc}") from exc
    rows = {}
    for row_node in worksheet.iter():
        if xml_local(row_node) != "row":
            continue
        row_values = {}
        for cell in row_node:
            if xml_local(cell) != "c":
                continue
            reference = cell.get("r", "")
            match = re.fullmatch(r"([A-Za-z]+)([1-9][0-9]*)", reference)
            require(match, f"XLSX cell requires an A1 reference, found {reference!r}")
            column, row_number = match.groups()
            kind = cell.get("t", "n")
            value_node = next((node for node in cell if xml_local(node) == "v"), None)
            inline_node = next((node for node in cell if xml_local(node) == "is"), None)
            if kind == "inlineStr":
                raw = "" if inline_node is None else "".join(inline_node.itertext())
            elif value_node is None or value_node.text is None:
                raw = ""
            elif kind == "s":
                try:
                    raw = shared[int(value_node.text)]
                except (ValueError, IndexError) as exc:
                    raise ToolError(f"XLSX shared-string index invalid at {reference}") from exc
            else:
                raw = value_node.text
            row_values[source_column_index(column)] = raw
        row_number = int(row_node.get("r", "0") or 0)
        require(row_number > 0, "XLSX row requires a positive one-based r attribute")
        require(row_number not in rows, f"duplicate XLSX row element {row_number}")
        rows[row_number] = row_values
    header_row = table.get("header_row", 1)
    require(isinstance(header_row, int) and not isinstance(header_row, bool) and header_row > 0, "XLSX header_row must be a positive integer")
    header_map = rows.get(header_row, {})
    width = max(header_map, default=-1) + 1
    header = [header_map.get(index, "") for index in range(width)]
    return {"header": header, "rows": rows, "row_convention": "one-based physical worksheet row", "xlsx_sparse": True}


def read_source_table(path, table):
    suffix = path.suffix.lower()
    if suffix == ".csv":
        return read_csv_source(path)
    if suffix == ".xlsx":
        return read_xlsx_source(path, table)
    raise ToolError(f"source reread supports actual .csv/.xlsx files, not {path.name!r}")


def source_raw_at(table_data, table, row, column):
    column_index = source_column_index(column["source_column"])
    source_row = row["source_row"]
    try:
        row_number = int(source_row)
    except (TypeError, ValueError) as exc:
        raise ToolError(f"source_row must be a positive integer for CSV/XLSX reread: {source_row!r}") from exc
    require(row_number > 0 and str(source_row).strip() == str(row_number), f"source_row must be a canonical positive integer: {source_row!r}")
    values = table_data["rows"].get(row_number)
    if values is None:
        return ""
    if table_data.get("xlsx_sparse"):
        return values.get(column_index, "")
    return values[column_index] if column_index < len(values) else ""


def decimal_from_raw(raw):
    try:
        value = Decimal(raw.strip())
    except (InvalidOperation, AttributeError) as exc:
        raise ToolError(f"source literal {raw!r} is not numeric") from exc
    require(value.is_finite(), f"source literal {raw!r} is non-finite")
    return value


def nonfinite_numeric_raw(raw):
    try:
        value = Decimal(raw.strip())
    except (InvalidOperation, AttributeError):
        return False
    if not value.is_finite():
        return True
    try:
        return not math.isfinite(float(value))
    except (OverflowError, ValueError):
        return True


def raw_matches_typed_value(raw, value):
    if isinstance(value, str):
        return raw == value
    if not is_num(value):
        return False
    try:
        return decimal_from_raw(raw) == Decimal(str(value))
    except ToolError:
        return False


def reread_source_cell(source_path, table, row, column):
    table_data = read_source_table(source_path, table)
    header = table_data["header"]
    duplicates = sorted({name for name in header if name and header.count(name) > 1})
    require(not duplicates, f"duplicate source header(s): {', '.join(duplicates)}")
    raw = source_raw_at(table_data, table, row, column)
    require(raw.strip() != "", f"actual source cell is missing/blank at row {row['source_row']}, column {column['source_column']}")
    return raw


def audit_source_mapping(mapping, verify_hashes=True):
    """Reread every frozen CSV/XLSX cell and report exact source discrepancies."""
    require(isinstance(mapping, dict), "mapping must be an object")
    sources = {source.get("source_id"): source for source in mapping.get("sources", []) if isinstance(source, dict)}
    issues, audits = [], []
    def add(code, message):
        issues.append({"severity": "error", "code": code, "message": message})
    for table in mapping.get("tables", []):
        issue_start = len(issues)
        table_id = table.get("table_id", "<unknown>")
        source = sources.get(table.get("source_id"))
        if source is None:
            add("unknown_source", f"{table_id}: source_id is unknown")
            continue
        path = Path(source.get("path", ""))
        if str(source.get("path", "")).startswith("synthetic://"):
            audits.append({"table_id": table_id, "status": "synthetic_not_case_evidence"})
            continue
        if verify_hashes and (not path.is_file() or sha256_file(path) != source.get("sha256")):
            add("source_hash", f"{table_id}: actual source hash/path differs from frozen record")
            continue
        try:
            actual = read_source_table(path, table)
        except ToolError as exc:
            add("source_read", f"{table_id}: {exc}")
            continue
        header = actual["header"]
        duplicates = sorted({name for name in header if name and header.count(name) > 1})
        for name in duplicates:
            add("duplicate_source_header", f"{table_id}: duplicate header {name!r}")
        source_rows = [row.get("source_row") for row in table.get("rows", [])]
        source_columns = [str(column.get("source_column", "")).upper() for column in table.get("columns", [])]
        for value in sorted({value for value in source_rows if source_rows.count(value) > 1}, key=str):
            add("duplicate_source_row", f"{table_id}: multiple frozen rows reference source row {value!r}")
        for value in sorted({value for value in source_columns if source_columns.count(value) > 1}):
            add("duplicate_source_column", f"{table_id}: multiple frozen columns reference {value}")
        counts = {"cells": 0, "missing": 0, "zero": 0, "nonfinite": 0}
        for row in table.get("rows", []):
            for column in table.get("columns", []):
                field = column.get("name")
                cell = row.get("cells", {}).get(field, {})
                where = f"{table_id}|{row.get('row_id')}|{field} (source row {row.get('source_row')}, column {column.get('source_column')})"
                counts["cells"] += 1
                try:
                    raw = source_raw_at(actual, table, row, column)
                except ToolError as exc:
                    add("source_locator", where + ": " + str(exc))
                    continue
                status = cell.get("status")
                if cell.get("raw") != raw:
                    add("raw_literal", f"{where}: frozen raw {cell.get('raw')!r} != actual {raw!r}")
                if nonfinite_numeric_raw(raw):
                    counts["nonfinite"] += 1
                    add("nonfinite_source", f"{where}: non-finite source literal {raw!r} must not be plotted")
                if status == "present":
                    if raw.strip() == "":
                        counts["missing"] += 1
                        add("unexpected_missing", f"{where}: present frozen cell is blank in actual source")
                    elif not raw_matches_typed_value(raw, cell.get("value")):
                        add("typed_value", f"{where}: frozen typed value does not equal actual literal")
                    elif is_num(cell.get("value")) and Decimal(str(cell["value"])) == 0:
                        counts["zero"] += 1
                else:
                    counts["missing"] += 1
                    if raw == "" and cell.get("value") is not None:
                        add("missing_value", f"{where}: blank/missing cell must have value null")
        audits.append({"table_id": table_id, "source_id": source.get("source_id"), "path": str(path), "sha256": sha256_file(path), "status": "pass" if len(issues) == issue_start else "fail", "header": header, "row_convention": actual["row_convention"], "counts": counts, "duplicate_headers": duplicates})
    return {"schema_version": "1.1", "status": "fail" if issues else "pass", "issues": issues, "tables": audits, "note": "Exact CSV/XLSX cell reread; units and scientific meaning still require the mapping ledger and human review."}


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
    """Instantiate an honest, type-valid early placeholder from a JSON Schema."""
    if not isinstance(value, dict):
        return [] if isinstance(value, list) else "" if isinstance(value, str) else None
    if "const" in value:
        return copy.deepcopy(value["const"])
    if "default" in value:
        return copy.deepcopy(value["default"])
    if isinstance(value.get("enum"), list) and value["enum"]:
        return copy.deepcopy(value["enum"][0])
    kind = value.get("type")
    if isinstance(kind, list):
        kind = next((item for item in kind if item != "null"), "null")
    if kind == "string": return ""
    if kind == "array": return []
    if kind == "object": return {key: schema_empty(item) for key, item in value.get("properties", {}).items()}
    if kind == "boolean": return False
    if kind in {"number", "integer"}: return 0
    if kind == "null": return None
    if isinstance(kind, str): return None
    # A plain output-contract field (rather than a schema) retains its shape.
    return {key: schema_empty(item) for key, item in value.items()}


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
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def fmt(value):
    if not is_num(value):
        raise ToolError(f"non-finite geometry value: {value!r}")
    if abs(value) < 5e-13:
        value = 0.0
    return f"{value:.12g}"


def format_tick(value):
    """Readable finite tick label; source raw literals remain unchanged on marks."""
    require(is_num(value), f"non-finite tick value: {value!r}")
    if abs(value) < 5e-13:
        value = 0.0
    return f"{value:.4g}"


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
    series_by_id = {series["series_id"]: series for series in mapping["series"]}
    for item in mapping["mappings"]:
        by_series_row.setdefault((item["series_id"], item["row_id"]), []).append(item)
    def set_expected(item, key, expected):
        # Preserve an already-valid literal so unrelated mappings do not drift
        # merely because of floating-point serialization during a local edit.
        tolerance = item.get("tolerance", 1e-6)
        current = item.get(key)
        if not (is_num(current) and abs(current - expected) <= tolerance):
            item[key] = expected
    for item in mapping["mappings"]:
        scale = scales[item["scale_id"]]
        channel = item["channel"]
        representation = series_by_id[item["series_id"]].get("error", {}).get("representation")
        is_bound = channel in {"error_low", "error_high"} and representation == "bounds"
        if scale["type"] in {"band", "categorical"}:
            require(item["value"] in scale["domain"], f"mapping {item['mapping_id']} category outside domain")
            item.pop("expected_coordinate", None)
            item.pop("expected_length", None)
            continue
        if channel in {"x", "y"} or is_bound:
            set_expected(item, "expected_coordinate", scale_value(scale, item["value"]))
            item.pop("expected_length", None)
        elif channel in {"error", "error_low", "error_high"}:
            y_mapping = next((candidate for candidate in by_series_row[(item["series_id"], item["row_id"])] if candidate["channel"] == "y"), None)
            require(y_mapping is not None, f"error mapping {item['mapping_id']} lacks y mapping")
            set_expected(item, "expected_length", error_length(item, y_mapping, scale))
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
    check_json_numbers(data, "chart_data")
    check_json_numbers(mapping, "mapping")
    check_json_numbers(style, "style")
    require(data.get("case_id") == mapping.get("case_id"), "chart_data/mapping case_id mismatch")
    require(data.get("tables") == mapping.get("tables"), "chart_data tables must exactly equal frozen mapping tables")
    require(data.get("sources") == mapping.get("sources"), "chart_data sources must exactly equal mapping sources")
    require(mapping.get("series") and mapping.get("marks") and mapping.get("mappings"), "mapping requires series, marks, and mappings")
    tables = table_index(data)
    require(len(tables) == len(data["tables"]), "duplicate table IDs")
    for table in data["tables"]:
        require(ID_RE.fullmatch(table["table_id"]), f"invalid table ID {table['table_id']!r}")
        columns = table.get("columns", [])
        rows = table.get("rows", [])
        require(len({column.get("name") for column in columns}) == len(columns), f"duplicate column names in {table['table_id']}")
        require(len({row.get("row_id") for row in rows}) == len(rows), f"duplicate row IDs in {table['table_id']}")
        require(len({str(column.get("source_column", "")).upper() for column in columns}) == len(columns), f"duplicate source columns in {table['table_id']}")
        require(len({str(row.get("source_row")) for row in rows}) == len(rows), f"duplicate source rows in {table['table_id']}")
    series_ids = [series.get("series_id") for series in mapping["series"]]
    mapping_ids = [item.get("mapping_id") for item in mapping["mappings"]]
    require(all(isinstance(value, str) and ID_RE.fullmatch(value) for value in series_ids) and len(set(series_ids)) == len(series_ids), "series IDs must be valid and unique")
    require(all(isinstance(value, str) and ID_RE.fullmatch(value) for value in mapping_ids) and len(set(mapping_ids)) == len(mapping_ids), "mapping IDs must be valid and unique")
    for series in mapping["series"]:
        series_style = series.get("style", {})
        require(COLOR_RE.fullmatch(series_style.get("color", "#2166AC")), f"series {series['series_id']} color must be six-digit hex")
        require(series_style.get("symbol", "circle") in {"circle", "square", "triangle", "diamond"}, f"series {series['series_id']} has unsupported symbol")
        dash = series_style.get("line_dash", "solid")
        require(isinstance(dash, str) and (dash == "solid" or (re.fullmatch(r"[0-9]+(?:\.[0-9]+)?(?: [0-9]+(?:\.[0-9]+)?)*", dash) and any(float(item) > 0 for item in dash.split()))), f"series {series['series_id']} has invalid line_dash")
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
    require(all(isinstance(mark.get("mark_id"), str) and ID_RE.fullmatch(mark["mark_id"]) for mark in mapping["marks"]), "mark IDs must be valid")
    require(all(mark.get("mark_type") in {"bar", "point", "line", "area", "errorbar", "text", "heatmap_cell"} for mark in mapping["marks"]), "unsupported mark type")
    svg_ids = [mark.get("svg_id") for mark in mapping["marks"]]
    require(all(isinstance(value, str) and ID_RE.fullmatch(value) for value in svg_ids) and len(set(svg_ids)) == len(svg_ids), "mark SVG IDs must be valid and unique")
    by_series_row = {}
    cell_index, mark_index = {}, {mark_id: [] for mark_id in marks}
    for item in mapping["mappings"]:
        require(item.get("channel") in {"x", "y", "color", "error", "error_low", "error_high"}, f"mapping {item['mapping_id']} has invalid channel")
        cell = cell_for(data, item)
        require(cell.get("status") == "present", f"missing cell cannot be plotted: {item['mapping_id']}")
        for key in ("raw", "value", "unit"):
            require(item.get(key) == cell.get(key), f"mapping {item['mapping_id']} {key} differs from frozen cell")
        require(item["mark_id"] in marks and item["scale_id"] in scales, f"mapping {item['mapping_id']} has unknown mark/scale")
        mark = marks[item["mark_id"]]
        require(mark.get("series_id") == item["series_id"] and mark.get("row_id") == item["row_id"], f"mapping {item['mapping_id']} mark/series/row references disagree")
        require(item["series_id"] in {series["series_id"] for series in mapping["series"]}, f"mapping {item['mapping_id']} has unknown series")
        scale = scales[item["scale_id"]]
        require(item["unit"] == scale["unit"], f"mapping/scale unit mismatch: {item['mapping_id']}")
        if item["channel"] in {"error", "error_low", "error_high"}:
            linked_y = next((candidate for candidate in mapping["mappings"] if candidate["series_id"] == item["series_id"] and candidate["row_id"] == item["row_id"] and candidate["channel"] == "y"), None)
            require(linked_y is not None and linked_y["scale_id"] == item["scale_id"], f"error and y scales differ: {item['mapping_id']}")
        tolerance = item.get("tolerance", 1e-6)
        require(is_num(tolerance) and tolerance >= 0, f"mapping {item['mapping_id']} tolerance must be finite and nonnegative")
        representation = next(series for series in mapping["series"] if series["series_id"] == item["series_id"]).get("error", {}).get("representation")
        is_bound = item["channel"] in {"error_low", "error_high"} and representation == "bounds"
        if scale["type"] in {"band", "categorical"}:
            require(item["value"] in scale["domain"], f"category outside domain: {item['mapping_id']}")
        elif item["channel"] in {"x", "y"} or is_bound:
            expected = scale_value(scale, item["value"])
            low, high = sorted(scale["domain"])
            require(low <= item["value"] <= high, f"value outside declared domain: {item['mapping_id']}")
            require(is_num(item.get("expected_coordinate")) and abs(item["expected_coordinate"] - expected) <= tolerance, f"expected_coordinate mismatch: {item['mapping_id']}; expected {expected}")
        elif item["channel"] in {"error", "error_low", "error_high"}:
            y_mapping = next((candidate for candidate in mapping["mappings"] if candidate["series_id"] == item["series_id"] and candidate["row_id"] == item["row_id"] and candidate["channel"] == "y"), None)
            require(y_mapping is not None, f"error lacks y mapping: {item['mapping_id']}")
            require(item["scale_id"] == y_mapping["scale_id"], f"error and y scales differ: {item['mapping_id']}")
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
    require(isinstance(resolved["tick_count"], int) and not isinstance(resolved["tick_count"], bool) and resolved["tick_count"] >= 2, "tick_count must be an integer of at least 2")
    require(0 < resolved["bar_width_fraction"] <= 1, "bar_width_fraction must be in (0,1]")
    require(is_num(resolved["bar_baseline"]), "bar_baseline must be finite")
    for key in ("background", "axis_color", "grid_color", "heatmap_low", "heatmap_high"):
        require(isinstance(resolved.get(key), str) and COLOR_RE.fullmatch(resolved[key]), f"style {key} must be six-digit hex")
    require(isinstance(resolved.get("font_family"), str) and resolved["font_family"].strip(), "font_family must be nonempty")
    require(isinstance(resolved.get("grid"), bool) and isinstance(resolved.get("legend_visible"), bool), "grid and legend_visible must be boolean")
    require(resolved.get("title") is None or isinstance(resolved.get("title"), str), "title must be a string or null")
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


def symbol_svg(symbol, x, y, radius, color, stroke="#263238", element_id=None, role=None):
    extra = ""
    if element_id:
        require(ID_RE.fullmatch(element_id), f"invalid symbol SVG ID {element_id!r}")
        extra += f' id="{element_id}"'
    if role:
        extra += f' data-legend-role={quoteattr(role)}'
    if symbol == "square":
        return f'<rect{extra} x="{fmt(x-radius)}" y="{fmt(y-radius)}" width="{fmt(2*radius)}" height="{fmt(2*radius)}" fill="{color}" stroke="{stroke}" stroke-width="0.7"/>'
    if symbol == "triangle":
        return f'<path{extra} d="M {fmt(x)} {fmt(y-radius)} L {fmt(x+radius)} {fmt(y+radius)} L {fmt(x-radius)} {fmt(y+radius)} Z" fill="{color}" stroke="{stroke}" stroke-width="0.7"/>'
    if symbol == "diamond":
        return f'<path{extra} d="M {fmt(x)} {fmt(y-radius)} L {fmt(x+radius)} {fmt(y)} L {fmt(x)} {fmt(y+radius)} L {fmt(x-radius)} {fmt(y)} Z" fill="{color}" stroke="{stroke}" stroke-width="0.7"/>'
    return f'<circle{extra} cx="{fmt(x)}" cy="{fmt(y)}" r="{fmt(radius)}" fill="{color}" stroke="{stroke}" stroke-width="0.7"/>'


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
            label = str(value) if isinstance(value, str) else format_tick(value)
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
        elif kind in {"point", "line", "area", "errorbar"}:
            out.append(symbol_svg(symbol, x, y, style["point_radius"], color, element_id=f'{mark["svg_id"]}-symbol', role="mark-symbol"))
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
            series_color = series["style"].get("color", "#2166AC")
            series_dash = series["style"].get("line_dash", "solid")
            if kinds == {"bar"}:
                legend_fill = series_color if series_order[series["series_id"]] == 0 else f'url(#hatch-{series["series_id"]})'
                out.append(f'<rect id="{legend["svg_id"]}-bar" data-legend-role="fill" x="{fmt(legend_x)}" y="{fmt(legend_y-11)}" width="12" height="10" fill="{legend_fill}" stroke="#263238" stroke-width="0.7"/>')
            else:
                if kinds.intersection({"line", "area"}):
                    dash_attr = "" if series_dash == "solid" else f' stroke-dasharray="{series_dash}"'
                    out.append(f'<line id="{legend["svg_id"]}-line" data-legend-role="line" x1="{fmt(legend_x)}" y1="{fmt(legend_y-4)}" x2="{fmt(legend_x+12)}" y2="{fmt(legend_y-4)}" stroke="{series_color}" stroke-width="{fmt(style["line_stroke_width"])}" fill="none"{dash_attr}/>')
                out.append(symbol_svg(series["style"].get("symbol", "circle"), legend_x + 6, legend_y - 4, 4, series_color, element_id=f'{legend["svg_id"]}-symbol', role="symbol"))
            out.append(f'<text x="{fmt(legend_x+18)}" y="{fmt(legend_y)}" font-family={quoteattr(font)} font-size="{fmt(style["font_size"])}" fill="{axis_color}">{escape(label)}</text>')
            out.append('</g>')
            legend_x += item_width
    out.extend(['</g>', '</svg>'])
    return ("\n".join(out) + "\n").encode("utf-8")


def inverse_scale(scale, position):
    """Recover a source-domain number from a serialized SVG coordinate."""
    require(is_num(position), "recovered coordinate must be finite")
    domain, target = scale["domain"], scale["range"]
    fraction = (position - target[0]) / (target[1] - target[0])
    if scale["type"] == "log":
        return 10 ** (math.log10(domain[0]) + fraction * (math.log10(domain[1]) - math.log10(domain[0])))
    require(scale["type"] == "linear", f"scale {scale['scale_id']} is not numeric")
    return domain[0] + fraction * (domain[1] - domain[0])


def geometry_tolerance(item, expected):
    return item.get("tolerance", 1e-6) + 6e-12 * max(1.0, abs(expected)) + 1e-12


def svg_ids_and_duplicates(root):
    ids, duplicates = {}, []
    for node in root.iter():
        element_id = node.get("id")
        if element_id:
            if element_id in ids:
                duplicates.append(element_id)
            else:
                ids[element_id] = node
    return ids, duplicates


def symbol_center(node):
    """Read actual primitive geometry, not data-value metadata."""
    tag = node.tag.rsplit("}", 1)[-1]
    if tag == "circle":
        return number(node, "cx"), number(node, "cy")
    if tag == "rect":
        return number(node, "x") + number(node, "width") / 2, number(node, "y") + number(node, "height") / 2
    if tag == "path":
        values = [float(item) for item in re.findall(r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?", node.get("d", ""))]
        require(len(values) >= 6 and len(values) % 2 == 0, f"cannot recover path center from {node.get('id')}")
        xs, ys = values[0::2], values[1::2]
        return (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    if tag == "text":
        return number(node, "x"), number(node, "y")
    raise ToolError(f"cannot recover coordinates from SVG element {tag}")


def source_cell_detail(mapping, item):
    table = table_index(mapping)[item["table_id"]]
    row = next(row for row in table["rows"] if row["row_id"] == item["row_id"])
    column = next(column for column in table["columns"] if column["name"] == item["field"])
    return {"table_id": item["table_id"], "row_id": item["row_id"], "source_row": row["source_row"], "field": item["field"], "source_column": column["source_column"], "raw": item["raw"], "value": item["value"], "unit": item["unit"], "source_locators": item.get("source_locators", [])}


def recover_svg(data, mapping, input_style, svg_bytes):
    """Independently recover every numeric encoding from actual SVG geometry.

    The report links each recovered value back to the frozen table row/column.
    It deliberately reads primitive geometry rather than trusting data-value.
    """
    style = resolved_style(input_style)
    scales = validate_inputs(data, mapping, input_style)
    root = ET.fromstring(svg_bytes)
    ids, duplicates = svg_ids_and_duplicates(root)
    issues, records, mark_reports = [], [], []
    def add(code, message, mapping_id=None, mark_id=None):
        issue = {"severity": "error", "code": code, "message": message}
        if mapping_id: issue["mapping_id"] = mapping_id
        if mark_id: issue["mark_id"] = mark_id
        issues.append(issue)
    for element_id in duplicates:
        add("duplicate_id", f"duplicate SVG ID {element_id}")
    by_mark = {item["mapping_id"]: item for item in mapping["mappings"]}
    series_by_id = {series["series_id"]: series for series in mapping["series"]}
    series_order = {series_id: index for index, series_id in enumerate(series_by_id)}
    expected_numeric = sum(1 for item in mapping["mappings"] if is_num(item.get("value")) and item["channel"] in {"x", "y", "color", "error", "error_low", "error_high"})

    def coordinate_record(item, actual, expected=None):
        scale = scales[item["scale_id"]]
        expected = coordinate(scale, item["value"]) if expected is None else expected
        tolerance = geometry_tolerance(item, expected)
        okay = is_num(actual) and abs(actual - expected) <= tolerance
        recovered = inverse_scale(scale, actual) if scale["type"] in {"linear", "log"} and is_num(actual) else item["value"]
        record = {"mapping_id": item["mapping_id"], "mark_id": item["mark_id"], "channel": item["channel"], "source_cell": source_cell_detail(mapping, item), "scale_id": item["scale_id"], "expected_coordinate": expected, "recovered_coordinate": actual, "source_value": item["value"], "recovered_value": recovered, "tolerance": tolerance, "status": "pass" if okay else "fail"}
        records.append(record)
        if not okay:
            add("coordinate_recovery", f"{item['mapping_id']} recovered coordinate {actual!r}, expected {expected!r} ± {tolerance:.3g}", item["mapping_id"], item["mark_id"])
        return record

    for mark in mapping["marks"]:
        mark_id, svg_id = mark["mark_id"], mark["svg_id"]
        group = ids.get(svg_id)
        mark_report = {"mark_id": mark_id, "svg_id": svg_id, "mapping_ids": [], "status": "pass"}
        mark_reports.append(mark_report)
        if group is None:
            add("missing_mark", f"missing mark group {svg_id}", mark_id=mark_id)
            mark_report["status"] = "fail"
            continue
        linked = [item for item in mapping["mappings"] if item["mark_id"] == mark_id]
        mark_report["mapping_ids"] = sorted(item["mapping_id"] for item in linked)
        x_map, y_map = one_mapping(mapping, mark, "x"), one_mapping(mapping, mark, "y")
        x_scale, y_scale = scales[x_map["scale_id"]], scales[y_map["scale_id"]]
        expected_x, expected_y = coordinate(x_scale, x_map["value"]), coordinate(y_scale, y_map["value"])
        expected_attrs = {"data-mark-id": mark_id, "data-mapping-ids": " ".join(mark_report["mapping_ids"]), "data-table-id": series_by_id[mark["series_id"]]["table_id"], "data-row-id": mark["row_id"], "data-series-id": mark["series_id"], "data-source-ids": source_ids(mapping, mark), "data-value": str(y_map["value"]), "data-raw": str(y_map["raw"]), "data-unit": y_map["unit"]}
        for name, expected in expected_attrs.items():
            if group.get(name) != expected:
                add("mark_metadata", f"{svg_id} {name}={group.get(name)!r}, expected {expected!r}", mark_id=mark_id)
        kind = mark["mark_type"]
        bar_offset = 0.0
        if kind == "bar":
            primitive = ids.get(svg_id + "-bar")
            if primitive is None:
                add("missing_primitive", f"missing bar primitive for {mark_id}", mark_id=mark_id)
                continue
            related = [series for series in mapping["series"] if any(m["channel"] == "x" and m["scale_id"] == x_scale["scale_id"] and m["series_id"] == series["series_id"] for m in mapping["mappings"])]
            count = max(1, len(related))
            step = abs(x_scale["range"][1] - x_scale["range"][0]) / len(x_scale["domain"]) if x_scale["type"] in {"band", "categorical"} else 20
            width = step * style["bar_width_fraction"] / count
            bar_offset = (series_order[mark["series_id"]] - (count - 1) / 2) * width
            expected_x += bar_offset
            actual_x = number(primitive, "x") + number(primitive, "width") / 2
            base = scale_value(y_scale, style["bar_baseline"])
            actual_top = number(primitive, "y")
            actual_height = number(primitive, "height")
            expected_height = abs(base - expected_y)
            if actual_height < 0 or abs(actual_height - expected_height) > geometry_tolerance(y_map, expected_height) or abs(actual_top - min(expected_y, base)) > geometry_tolerance(y_map, min(expected_y, base)):
                add("coordinate_recovery", f"{mark_id} bar baseline/height differs from the mapped value", y_map["mapping_id"], mark_id)
            actual_y = actual_top if expected_y <= base else actual_top + actual_height
            if abs(actual_height) <= geometry_tolerance(y_map, base):
                actual_y = base
            if primitive.get("data-scale-y") != y_scale["scale_id"]:
                add("bar_scale", f"{svg_id}-bar has wrong data-scale-y", y_map["mapping_id"], mark_id)
        elif kind == "heatmap_cell":
            primitive = ids.get(svg_id + "-cell")
            if primitive is None:
                add("missing_primitive", f"missing heatmap primitive for {mark_id}", mark_id=mark_id)
                continue
            actual_x, actual_y = symbol_center(primitive)
        elif kind == "text":
            primitive = ids.get(svg_id + "-text")
            if primitive is None:
                add("missing_primitive", f"missing text primitive for {mark_id}", mark_id=mark_id)
                continue
            actual_x, actual_y = symbol_center(primitive)
            if "".join(primitive.itertext()) != str(y_map["raw"]):
                add("text_value", f"{svg_id}-text does not preserve the raw source value", y_map["mapping_id"], mark_id)
        else:
            primitive = ids.get(svg_id + "-symbol")
            if primitive is None:
                add("missing_primitive", f"missing independently recoverable symbol for {mark_id}", mark_id=mark_id)
                continue
            actual_x, actual_y = symbol_center(primitive)
        coordinate_record(x_map, actual_x, expected_x)
        coordinate_record(y_map, actual_y, expected_y)

        series = series_by_id[mark["series_id"]]
        expected_color = series["style"].get("color", "#2166AC")
        if kind == "bar":
            expected_fill = expected_color if series_order[series["series_id"]] == 0 else f'url(#hatch-{series["series_id"]})'
            if primitive.get("fill") != expected_fill:
                add("series_fill", f"{mark_id} fill differs from series/legend mapping", mark_id=mark_id)
        elif kind in {"point", "line", "area", "errorbar"} and primitive.get("fill") != expected_color:
            add("series_color", f"{mark_id} symbol color differs from series/legend mapping", mark_id=mark_id)
        if kind in {"line", "area"}:
            segment = ids.get(svg_id + "-segment")
            if segment is not None:
                expected_dash = series["style"].get("line_dash", "solid")
                actual_dash = segment.get("stroke-dasharray", "solid")
                if segment.get("stroke") != expected_color or actual_dash != expected_dash:
                    add("line_style", f"{mark_id} segment color/dash differs from series mapping", mark_id=mark_id)
        if kind == "heatmap_cell":
            color_map = one_mapping(mapping, mark, "color")
            color_scale = scales[color_map["scale_id"]]
            low, high = color_scale["domain"]
            expected_fill = blend_colors(style["heatmap_low"], style["heatmap_high"], (color_map["value"] - low) / (high - low))
            if primitive.get("fill") != expected_fill:
                add("color_scale", f"{mark_id} heatmap fill differs from its color mapping", color_map["mapping_id"], mark_id)
            actual_color = number(primitive, "data-color-value", float("nan"))
            tolerance = color_map.get("tolerance", 1e-6)
            okay = is_num(actual_color) and abs(actual_color - color_map["value"]) <= tolerance
            records.append({"mapping_id": color_map["mapping_id"], "mark_id": mark_id, "channel": "color", "source_cell": source_cell_detail(mapping, color_map), "scale_id": color_map["scale_id"], "source_value": color_map["value"], "recovered_value": actual_color, "tolerance": tolerance, "status": "pass" if okay else "fail"})
            if not okay:
                add("color_recovery", f"{color_map['mapping_id']} color value cannot be recovered", color_map["mapping_id"], mark_id)

        error = series.get("error")
        if error:
            error_group = ids.get(svg_id + "-error")
            if error_group is None:
                add("missing_error", f"missing error group for {mark_id}", mark_id=mark_id)
                continue
            if error_group.get("data-error-kind") != error["kind"] or error_group.get("data-error-representation") != error["representation"]:
                add("error_semantics", f"{mark_id} error kind/representation differs from source declaration", mark_id=mark_id)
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
            expected_low, expected_high = scale_value(y_scale, low_value), scale_value(y_scale, high_value)
            if error_group.get("data-low-value") != fmt(low_value) or error_group.get("data-high-value") != fmt(high_value):
                add("error_metadata", f"{mark_id} serialized error endpoints differ", mark_id=mark_id)
            lines = [node for node in list(error_group) if node.tag.rsplit("}", 1)[-1] == "line"]
            vertical = [node for node in lines if abs(number(node, "x1") - number(node, "x2")) <= 1e-9]
            caps = [node for node in lines if abs(number(node, "y1") - number(node, "y2")) <= 1e-9 and abs(number(node, "x1") - number(node, "x2")) > 1e-9]
            if len(vertical) != 1 or len(caps) != 2:
                add("error_geometry", f"{mark_id} requires one vertical error line and two caps", mark_id=mark_id)
                continue
            stem = vertical[0]
            if abs(number(stem, "x1") - expected_x) > geometry_tolerance(y_map, expected_x) or any(abs((number(cap, "x1") + number(cap, "x2")) / 2 - expected_x) > geometry_tolerance(y_map, expected_x) for cap in caps):
                add("error_alignment", f"{mark_id} error stem/caps are not aligned with the mark", mark_id=mark_id)
            actual_endpoints = sorted((number(stem, "y1"), number(stem, "y2")))
            expected_endpoints = sorted((expected_low, expected_high))
            for actual, expected in zip(actual_endpoints, expected_endpoints):
                if abs(actual - expected) > geometry_tolerance(y_map, expected):
                    add("error_endpoint", f"{mark_id} error endpoint {actual!r}, expected {expected!r}", mark_id=mark_id)
            recovered_low = inverse_scale(y_scale, min(actual_endpoints, key=lambda value: abs(value - expected_low)))
            recovered_high = inverse_scale(y_scale, min(actual_endpoints, key=lambda value: abs(value - expected_high)))
            recovered_y = inverse_scale(y_scale, actual_y)
            if representation == "bounds":
                error_items = [(low_map, recovered_low, expected_low), (high_map, recovered_high, expected_high)]
            elif representation == "magnitudes":
                error_items = [(low_map, recovered_y - recovered_low, expected_low), (high_map, recovered_high - recovered_y, expected_high)]
            else:
                error_items = [(error_map, ((recovered_y - recovered_low) + (recovered_high - recovered_y)) / 2, None)]
            for item, recovered_value, endpoint in error_items:
                tolerance = geometry_tolerance(item, endpoint if endpoint is not None else item["expected_length"])
                okay = is_num(recovered_value) and all(abs(actual - expected) <= geometry_tolerance(item, expected) for actual, expected in zip(actual_endpoints, expected_endpoints))
                records.append({"mapping_id": item["mapping_id"], "mark_id": mark_id, "channel": item["channel"], "source_cell": source_cell_detail(mapping, item), "scale_id": item["scale_id"], "source_value": item["value"], "recovered_value": recovered_value, "expected_length": item.get("expected_length"), "tolerance": tolerance, "status": "pass" if okay else "fail"})

    for legend in mapping["legend_entries"]:
        series = series_by_id[legend["series_id"]]
        group = ids.get(legend["svg_id"])
        if group is None:
            add("missing_legend", f"missing legend {legend['legend_id']}")
            continue
        kinds = {mark["mark_type"] for mark in mapping["marks"] if mark["series_id"] == series["series_id"]}
        color = series["style"].get("color", "#2166AC")
        if kinds == {"bar"}:
            swatch = ids.get(legend["svg_id"] + "-bar")
            expected_fill = color if series_order[series["series_id"]] == 0 else f'url(#hatch-{series["series_id"]})'
            if swatch is None or swatch.get("fill") != expected_fill:
                add("legend_fill", f"legend fill mismatch for {series['series_id']}")
        else:
            swatch = ids.get(legend["svg_id"] + "-symbol")
            if swatch is None or swatch.get("fill") != color:
                add("legend_color", f"legend color mismatch for {series['series_id']}")
            if kinds.intersection({"line", "area"}):
                line = ids.get(legend["svg_id"] + "-line")
                dash = series["style"].get("line_dash", "solid")
                if line is None or line.get("stroke") != color or line.get("stroke-dasharray", "solid") != dash:
                    add("legend_line_style", f"legend line color/dash mismatch for {series['series_id']}")

    for record in records:
        if record["status"] == "fail":
            by_id = by_mark.get(record["mapping_id"])
            if by_id:
                mark_reports[[item["mark_id"] for item in mark_reports].index(record["mark_id"])]["status"] = "fail"
    if issues:
        for report in mark_reports:
            if any(issue.get("mark_id") == report["mark_id"] for issue in issues):
                report["status"] = "fail"
    recovered_numeric = sum(1 for record in records if record["status"] == "pass" and is_num(record.get("source_value")) and record["channel"] in {"x", "y", "color", "error", "error_low", "error_high"})
    return {"schema_version": "1.1", "tool_version": TOOL_VERSION, "status": "pass" if not issues and recovered_numeric == expected_numeric else "fail", "svg_sha256": sha256_bytes(svg_bytes), "expected_numeric_values": expected_numeric, "recovered_numeric_values": recovered_numeric, "marks": mark_reports, "values": records, "issues": issues, "limits": "Recovery verifies serialized vector geometry and source links; it does not establish scientific truth, font fidelity, or rendered-pixel fidelity."}


def reverse_lookup(mapping, query_kind, query):
    """Resolve a mark, exact cell, or frozen data row back to actual locators."""
    require(isinstance(mapping, dict), "mapping must be an object")
    mappings = {item["mapping_id"]: item for item in mapping.get("mappings", [])}
    marks = {item["mark_id"]: item for item in mapping.get("marks", [])}
    tables = table_index(mapping)
    require(len(tables) == len(mapping.get("tables", [])), "duplicate table IDs")
    selected = []
    if query_kind == "mark":
        require(query in marks, f"unknown mark {query}")
        ids = mapping.get("mark_to_cells", {}).get(query, [])
        require(ids and set(ids) <= set(mappings), f"mark {query} has no valid reverse index")
        selected = [mappings[item] for item in ids]
    elif query_kind == "cell":
        parts = query.split("|", 2)
        require(len(parts) == 3 and all(parts), "cell query must be TABLE_ID|ROW_ID|FIELD")
        ids = mapping.get("cell_to_marks", {}).get(query, [])
        require(ids and set(ids) <= set(mappings), f"cell {query} has no plotted mapping; inspect the frozen row for missing/excluded states")
        selected = [mappings[item] for item in ids]
    else:
        parts = query.split("|", 1)
        require(len(parts) == 2 and all(parts), "row query must be TABLE_ID|ROW_ID")
        table_id, row_id = parts
        require(table_id in tables and any(row["row_id"] == row_id for row in tables[table_id]["rows"]), f"unknown data row {query}")
        selected = [item for item in mapping["mappings"] if item["table_id"] == table_id and item["row_id"] == row_id]
    cells = []
    for item in selected:
        detail = source_cell_detail(mapping, item)
        cells.append({"mapping_id": item["mapping_id"], "mark_id": item["mark_id"], "series_id": item["series_id"], "channel": item["channel"], "scale_id": item["scale_id"], **detail})
    row_ids = sorted({(item["table_id"], item["row_id"]) for item in selected})
    frozen_rows = []
    for table_id, row_id in row_ids:
        row = next(row for row in tables[table_id]["rows"] if row["row_id"] == row_id)
        frozen_rows.append({"table_id": table_id, "row_id": row_id, "source_row": row["source_row"], "cells": copy.deepcopy(row["cells"])})
    return {"schema_version": "1.1", "tool_version": TOOL_VERSION, "status": "pass", "query": {"kind": query_kind, "value": query}, "case_id": mapping.get("case_id"), "sources": copy.deepcopy(mapping.get("sources", [])), "frozen_rows": frozen_rows, "reverse_links": sorted(cells, key=lambda item: item["mapping_id"]), "note": "Locators identify the original source cells; re-read the actual source and verify its SHA-256 before scientific use or revision."}


def xml_semantic(node):
    return (node.tag, tuple(sorted(node.attrib.items())), (node.text or "").strip(), (node.tail or "").strip(), tuple(xml_semantic(child) for child in list(node)))


def flatten_cells(mapping):
    cells = {}
    for table in mapping.get("tables", []):
        for row in table.get("rows", []):
            for field, cell in row.get("cells", {}).items():
                cells[f"{table['table_id']}|{row['row_id']}|{field}"] = cell
    return cells


def check_revision(before_mapping, after_mapping, before_svg_bytes, after_svg_bytes, allowed_cells=(), allowed_elements=()):
    """Check that a localized revision leaves every unrelated number/mark intact."""
    allowed_cells, allowed_elements = set(allowed_cells), set(allowed_elements)
    before_cells, after_cells = flatten_cells(before_mapping), flatten_cells(after_mapping)
    changed_cells = sorted(key for key in set(before_cells) | set(after_cells) if before_cells.get(key) != after_cells.get(key))
    issues = []
    for key in changed_cells:
        if key not in allowed_cells:
            issues.append(f"unapproved source-cell change: {key}")
    before_maps = {item["mapping_id"]: item for item in before_mapping.get("mappings", [])}
    after_maps = {item["mapping_id"]: item for item in after_mapping.get("mappings", [])}
    if len(before_maps) != len(before_mapping.get("mappings", [])) or len(after_maps) != len(after_mapping.get("mappings", [])):
        issues.append("duplicate mapping IDs in revision input")
    affected_marks = {item["mark_id"] for item in list(before_maps.values()) + list(after_maps.values()) if f"{item['table_id']}|{item['row_id']}|{item['field']}" in allowed_cells}
    changed_mappings = sorted(key for key in set(before_maps) | set(after_maps) if before_maps.get(key) != after_maps.get(key))
    for mapping_id in changed_mappings:
        before_item, after_item = before_maps.get(mapping_id), after_maps.get(mapping_id)
        item = after_item or before_item
        own_cell = f"{item['table_id']}|{item['row_id']}|{item['field']}"
        if own_cell in allowed_cells:
            continue
        if item["mark_id"] not in affected_marks:
            issues.append(f"mapping changed without an allowed affected mark: {mapping_id}")
            continue
        # A dependent error length may move with an allowed y value, but the
        # other cell's raw/value/unit/identity may not be smuggled into the edit.
        geometry_fields = {"expected_coordinate", "expected_length"}
        before_content = {key: value for key, value in (before_item or {}).items() if key not in geometry_fields}
        after_content = {key: value for key, value in (after_item or {}).items() if key not in geometry_fields}
        if before_content != after_content:
            issues.append(f"unapproved mapping content change on affected mark: {mapping_id}")
    before_root, after_root = ET.fromstring(before_svg_bytes), ET.fromstring(after_svg_bytes)
    before_ids, before_duplicates = svg_ids_and_duplicates(before_root)
    after_ids, after_duplicates = svg_ids_and_duplicates(after_root)
    if before_duplicates or after_duplicates:
        issues.append("duplicate SVG IDs in revision input")
    before_marks = {mark["mark_id"]: mark for mark in before_mapping.get("marks", [])}
    after_marks = {mark["mark_id"]: mark for mark in after_mapping.get("marks", [])}
    automatically_allowed = set(allowed_elements)
    for mark_id in affected_marks:
        mark = after_marks.get(mark_id) or before_marks.get(mark_id)
        if mark:
            automatically_allowed.add(mark["svg_id"])
            prefix = mark["svg_id"] + "-"
            automatically_allowed.update(element_id for element_id in set(before_ids) | set(after_ids) if element_id.startswith(prefix))
    if affected_marks:
        automatically_allowed.add("layer-data")
    all_ids = set(before_ids) | set(after_ids)
    changed_elements = []
    for element_id in sorted(all_ids):
        if element_id not in before_ids or element_id not in after_ids or xml_semantic(before_ids[element_id]) != xml_semantic(after_ids[element_id]):
            changed_elements.append(element_id)
            if element_id not in automatically_allowed:
                issues.append(f"unapproved SVG element change: {element_id}")
    # A containing layer may change only through an explicitly affected mark/element.
    if "layer-data" in changed_elements and not affected_marks and "layer-data" not in allowed_elements:
        issues.append("layer-data changed without an allowed numeric edit")
    numeric_marks_checked = 0
    for mark_id in set(before_marks) & set(after_marks):
        if mark_id in affected_marks:
            continue
        before_group = before_ids.get(before_marks[mark_id]["svg_id"])
        after_group = after_ids.get(after_marks[mark_id]["svg_id"])
        if before_group is None or after_group is None:
            issues.append(f"unrelated mark is missing after revision: {mark_id}")
            continue
        numeric_marks_checked += 1
        numeric_attributes = {"x", "y", "x1", "x2", "y1", "y2", "cx", "cy", "r", "width", "height", "d", "points", "transform"}
        def numeric_signature(group):
            signature = []
            for node in group.iter():
                values = tuple(sorted((key, value) for key, value in node.attrib.items() if key in numeric_attributes or key.startswith("data-")))
                text = (node.text or "") if node.tag.rsplit("}", 1)[-1] == "text" else ""
                signature.append((node.get("id"), node.tag, values, text))
            return signature
        if numeric_signature(before_group) != numeric_signature(after_group):
            issues.append(f"unrelated numeric geometry/data changed for {mark_id}; presentation permission does not authorize numeric edits")
        for name in ("data-value", "data-raw", "data-unit", "data-mapping-ids"):
            if before_group.get(name) != after_group.get(name):
                issues.append(f"unrelated numeric metadata changed for {mark_id}: {name}")
    return {"schema_version": "1.1", "tool_version": TOOL_VERSION, "status": "pass" if not issues else "fail", "allowed_cells": sorted(allowed_cells), "changed_cells": changed_cells, "changed_mapping_ids": changed_mappings, "affected_mark_ids": sorted(affected_marks), "changed_svg_ids": changed_elements, "unchanged_numeric_marks_checked": numeric_marks_checked, "before_svg_sha256": sha256_bytes(before_svg_bytes), "after_svg_sha256": sha256_bytes(after_svg_bytes), "issues": issues, "note": "This is a localization invariant, not approval of the scientific or visual change. Validate the revised mapping and exports separately."}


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
    recovery = None
    try:
        recovery = recover_svg(data, mapping, style, svg_bytes)
        for issue in recovery["issues"]:
            add("error", "recovery_" + issue["code"], issue["message"])
        if recovery["recovered_numeric_values"] != recovery["expected_numeric_values"]:
            add("error", "recovery_incomplete", f"recovered {recovery['recovered_numeric_values']} of {recovery['expected_numeric_values']} numeric mappings")
    except (ToolError, ValueError, KeyError, StopIteration) as exc:
        add("error", "recovery_failure", f"numeric mark recovery could not complete: {exc}")
    report = {"schema_version": "1.1", "tool_version": TOOL_VERSION, "status": "fail" if any(item["severity"] == "error" for item in issues) or (strict and issues) else "pass_with_warnings" if issues else "pass", "issue_counts": {"error": sum(item["severity"] == "error" for item in issues), "warning": sum(item["severity"] == "warning" for item in issues)}, "issues": issues, "final_scale": final_scale, "min_font_size": min_font, "min_stroke": min_stroke, "deterministic_rerender": deterministic, "numeric_mark_recovery": {"status": recovery["status"] if recovery else "fail", "expected": recovery["expected_numeric_values"] if recovery else None, "recovered": recovery["recovered_numeric_values"] if recovery else 0}, "svg_sha256": sha256_bytes(svg_bytes), "limits": "Text bounds are conservative estimates; actual renderer font substitution, exports, scientific correctness, and statistical validity still require inspection."}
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
    return {"width": width, "height": height, "bit_depth": bit_depth, "color_type": "RGB" if color_type == 2 else "RGBA", "crc_zlib": "pass"}


def pdf_media_box(data):
    """Read an uncompressed PDF MediaBox; otherwise disclose unknown dimensions."""
    number_pattern = rb"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?"
    matches = list(re.finditer(rb"/MediaBox\s*\[\s*(" + number_pattern + rb")\s+(" + number_pattern + rb")\s+(" + number_pattern + rb")\s+(" + number_pattern + rb")\s*\]", data))
    if not matches:
        return None
    values = [float(item) for item in matches[-1].groups()]
    width, height = values[2] - values[0], values[3] - values[1]
    require(all(math.isfinite(value) for value in values) and width > 0 and height > 0, "PDF MediaBox dimensions must be positive and finite")
    return {"x0": values[0], "y0": values[1], "width_pt": width, "height_pt": height}


def pdf_audit(path: Path):
    data = path.read_bytes()
    header = re.match(rb"%PDF-(\d\.\d)", data)
    require(header is not None and b"%%EOF" in data[-2048:], "PDF header/EOF missing")
    matches = list(re.finditer(rb"startxref\s+(\d+)\s+%%EOF\s*$", data))
    require(matches, "PDF startxref missing")
    offset = int(matches[-1].group(1))
    require(0 <= offset < len(data) and (data[offset:offset+4] == b"xref" or re.match(rb"\d+\s+\d+\s+obj", data[offset:])), "PDF xref offset invalid")
    media_box = pdf_media_box(data)
    return {"header": "PDF-" + header.group(1).decode(), "xref_eof": "pass", "media_box": media_box, "page_dimensions": "points" if media_box else "unknown; inspect rendered PDF", "font_embedding": "unknown; inspect renderer output"}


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


def snapshot_files(paths):
    return {path: path.read_bytes() if path.exists() else None for path in paths}


def restore_files(snapshot):
    """Restore a known set of output files after a failed multi-file commit."""
    for path, content in snapshot.items():
        if content is None:
            if path.exists():
                path.unlink()
        else:
            atomic_bytes(path, content)


def export_svg(svg_path: Path, formats, renderer="auto", out_dir=None, audit_path=None):
    out_dir = out_dir or svg_path.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    formats = [item.strip() for item in formats.split(",") if item.strip()] if isinstance(formats, str) else list(formats)
    require(formats and set(formats) <= {"png", "pdf"} and len(set(formats)) == len(formats), "formats must contain unique png and/or pdf")
    png_path = out_dir / (svg_path.stem + ".png") if "png" in formats else None
    pdf_path = out_dir / (svg_path.stem + ".pdf") if "pdf" in formats else None
    targets = [path for path in (png_path, pdf_path) if path]
    previous = snapshot_files(targets)
    backend = discover_renderer(renderer)
    record = {key: value for key, value in backend.items() if key != "module"}
    report = {"schema_version": "1.1", "tool_version": TOOL_VERSION, "svg": str(svg_path), "svg_sha256": sha256_file(svg_path), "requested_formats": formats, "renderer": record, "artifacts": {}, "errors": []}
    if not backend.get("name"):
        report["status"] = "failed"
        report["errors"].append("No requested SVG renderer is available. Searched: " + "; ".join(backend["attempted"]) + ". SVG retained; any prior exports were retained; no new preview claimed.")
        report["preserved_previous_artifacts"] = [{"path": str(path), "sha256": sha256_bytes(content)} for path, content in previous.items() if content is not None]
        if audit_path:
            atomic_json(audit_path, report)
        raise ToolError(report["errors"][0])
    try:
        with tempfile.TemporaryDirectory(prefix=svg_path.stem + ".export.", dir=out_dir) as temporary:
            temporary = Path(temporary)
            temp_png = temporary / png_path.name if png_path else None
            temp_pdf = temporary / pdf_path.name if pdf_path else None
            commands = run_renderer(backend, svg_path, temp_png, temp_pdf)
            report["renderer"]["commands"] = commands
            root = ET.parse(svg_path).getroot()
            require(sha256_file(svg_path) == report["svg_sha256"], "SVG changed during export; refusing mixed-version previews")
            expected = (int(round(float(root.get("width")))), int(round(float(root.get("height")))))
            staged = []
            for fmt, temp_path, final_path in (("png", temp_png, png_path), ("pdf", temp_pdf, pdf_path)):
                if temp_path:
                    check = png_audit(temp_path, *expected) if fmt == "png" else pdf_audit(temp_path)
                    content = temp_path.read_bytes()
                    staged.append((final_path, content))
                    report["artifacts"][fmt] = {"path": str(final_path), "sha256": sha256_bytes(content), "bytes": len(content), "audit": check}
            try:
                for path, content in staged:
                    atomic_bytes(path, content)
            except OSError:
                restore_files(previous)
                raise
        report["status"] = "pass_with_unconfirmed_visual_review"
    except Exception as exc:
        # Renderer/audit failures never expose a mixture of new and stale previews.
        restore_files(previous)
        report["artifacts"] = {}
        report["status"] = "failed"
        report["errors"].append(str(exc))
        report["preserved_previous_artifacts"] = [{"path": str(path), "sha256": sha256_bytes(content)} for path, content in previous.items() if content is not None]
        if audit_path:
            atomic_json(audit_path, report)
        raise ToolError(f"export failed; SVG and prior exports retained transactionally: {exc}") from exc
    if audit_path:
        atomic_json(audit_path, report)
    return report


def build(data_path, mapping_path, style_path, out_dir, stem="figure", export_formats=None, renderer="auto", final_scale=1.0, min_font=7.0, min_stroke=0.5, strict=False):
    require(ID_RE.fullmatch(stem), "invalid stem")
    data, mapping, style_input = load_json(data_path), load_json(mapping_path), load_json(style_path)
    svg = render_svg(data, mapping, style_input)
    require(svg == render_svg(data, mapping, style_input), "nondeterministic internal render")
    design = design_audit(data, mapping, style_input, svg, final_scale, min_font, min_stroke, strict)
    script_bytes = Path(__file__).read_bytes()
    out_dir.mkdir(parents=True, exist_ok=True)
    svg_path = out_dir / (stem + ".svg")
    script_path = out_dir / "plot_chart.py"
    design_path = out_dir / "design_audit.json"
    export_path = out_dir / "export_checks.json"
    build_path = out_dir / "build_audit.json"
    png_path, pdf_path = out_dir / (stem + ".png"), out_dir / (stem + ".pdf")
    targets = [svg_path, script_path, design_path, export_path, build_path, png_path, pdf_path]
    previous = snapshot_files(targets)
    had_previous_build = previous[svg_path] is not None and previous[build_path] is not None
    export_report, export_error, audit = None, None, None
    try:
        atomic_bytes(svg_path, svg)
        atomic_bytes(script_path, script_bytes)
        atomic_json(design_path, design)
        if export_formats and design["status"] != "fail":
            try:
                export_report = export_svg(svg_path, export_formats, renderer, out_dir, export_path)
            except ToolError as exc:
                export_error = str(exc)
        elif not export_formats and previous[svg_path] != svg:
            # A changed final SVG invalidates every prior preview, even if the
            # old report is missing/stale. Removal is rolled back on failure.
            removed = []
            for path in (png_path, pdf_path):
                if previous[path] is not None:
                    removed.append({"path": str(path), "sha256": sha256_bytes(previous[path])})
                    if path.exists():
                        path.unlink()
            atomic_json(export_path, {"schema_version": "1.1", "tool_version": TOOL_VERSION, "status": "not_requested", "svg": str(svg_path), "svg_sha256": sha256_bytes(svg), "stale_outputs_removed": removed, "artifacts": {}, "errors": []})
        audit = {"schema_version": "1.1", "tool_version": TOOL_VERSION, "case_id": data["case_id"], "inputs": {"data": {"path": str(data_path), "sha256": sha256_bytes(canonical_bytes(data))}, "mapping": {"path": str(mapping_path), "sha256": sha256_bytes(canonical_bytes(mapping))}, "style": {"path": str(style_path), "sha256": sha256_bytes(canonical_bytes(style_input))}}, "outputs": {"svg": {"path": str(svg_path), "sha256": sha256_bytes(svg)}, "plot_script": {"path": str(script_path), "sha256": sha256_bytes(script_bytes)}, "design_audit": str(design_path)}, "deterministic_svg": True, "design_status": design["status"], "numeric_mark_recovery": design["numeric_mark_recovery"], "export_status": export_report["status"] if export_report else ("failed" if export_error else "not_requested"), "export_error": export_error, "status": "failed" if export_error or design["status"] == "fail" else "pass_with_unconfirmed_visual_review", "scientific_and_visual_review": "still required"}
        atomic_json(build_path, audit)
        if export_error:
            raise ToolError(export_error)
        if design["status"] == "fail":
            raise ToolError("design audit failed; see design_audit.json")
        return audit
    except Exception as exc:
        failed_export = None
        if export_path.exists():
            try:
                failed_export = load_json(export_path)
            except ToolError:
                pass
        restore_files(previous)
        if audit is None:
            audit = {"schema_version": "1.1", "tool_version": TOOL_VERSION, "case_id": data.get("case_id"), "status": "failed", "design_status": design["status"], "numeric_mark_recovery": design["numeric_mark_recovery"], "export_status": "failed" if export_error else "not_requested", "export_error": export_error or str(exc), "scientific_and_visual_review": "still required"}
        if had_previous_build:
            atomic_json(out_dir / "build_failure.json", audit)
            atomic_json(out_dir / "design_failure.json", design)
            if failed_export is not None:
                atomic_json(out_dir / "export_failure.json", failed_export)
        else:
            atomic_json(design_path, design)
            atomic_json(build_path, audit)
            if failed_export is not None:
                atomic_json(export_path, failed_export)
        if isinstance(exc, ToolError):
            raise
        raise ToolError(f"build failed; previous complete outputs restored: {exc}") from exc


def update_cell(data_path, mapping_path, table_id, row_id, field, raw, value, unit, source_path, source_sha256, out_data, out_mapping):
    data, mapping = load_json(data_path), load_json(mapping_path)
    require(isinstance(raw, str) and isinstance(unit, str), "raw/unit are required strings")
    require(isinstance(value, (str, int, float)) and not isinstance(value, bool), "updated value must be a finite number or string")
    check_json_numbers(value, "updated value")
    require(out_data != out_mapping, "out-data and out-mapping must be different paths")
    require(isinstance(source_sha256, str) and HEX_RE.fullmatch(source_sha256), "source SHA-256 must be actual lowercase hex")
    source_path = Path(source_path)
    require(source_path.is_file() and sha256_file(source_path) == source_sha256, "source path/hash does not match actual updated source bytes")
    table = next(table for table in data["tables"] if table["table_id"] == table_id)
    row = next(row for row in table["rows"] if row["row_id"] == row_id)
    column = next(column for column in table["columns"] if column["name"] == field)
    require(column["unit"] == unit, "updated unit differs from declared column; perform a separately reviewed unit/schema change")
    actual_raw = reread_source_cell(source_path, table, row, column)
    require(actual_raw == raw, f"updated raw literal {raw!r} differs from actual source literal {actual_raw!r}")
    require(raw_matches_typed_value(actual_raw, value), "updated typed value differs from the actual source literal or is non-finite")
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
    previous = snapshot_files([out_data, out_mapping])
    try:
        atomic_json(out_data, data)
        atomic_json(out_mapping, mapping)
    except Exception:
        restore_files(previous)
        raise
    record = {"status": "updated_from_hashed_source", "table_id": table_id, "row_id": row_id, "field": field, "before": before, "after": cell, "source_path": str(source_path), "source_sha256": source_sha256, "affected_mapping_ids": [item["mapping_id"] for item in matches], "unchanged_cell_count": sum(len(row["cells"]) for item in data["tables"] for row in item["rows"]) - 1, "note": "Caller must have reread the actual cell and reviewed locators; this command does not infer scientific data."}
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
    p = sub.add_parser("recover-marks", help="independently recover each numeric mark from SVG geometry and reverse source cells")
    for name in ("data", "mapping", "style", "svg"):
        p.add_argument("--" + name, type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p = sub.add_parser("reverse-lookup", help="trace a mark, cell, or frozen data row to exact source locators")
    p.add_argument("--mapping", type=Path, required=True)
    query = p.add_mutually_exclusive_group(required=True)
    query.add_argument("--mark"); query.add_argument("--cell"); query.add_argument("--row")
    p.add_argument("--output", type=Path, required=True)
    p = sub.add_parser("audit-source", help="reread frozen cells from actual CSV/XLSX and report row/column/raw/value discrepancies")
    p.add_argument("--mapping", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p = sub.add_parser("check-revision", help="verify that only explicitly allowed cells/elements changed")
    p.add_argument("--before-mapping", type=Path, required=True); p.add_argument("--after-mapping", type=Path, required=True)
    p.add_argument("--before-svg", type=Path, required=True); p.add_argument("--after-svg", type=Path, required=True)
    p.add_argument("--allow-cell", action="append", default=[], help="allowed TABLE_ID|ROW_ID|FIELD; repeatable")
    p.add_argument("--allow-element", action="append", default=[], help="allowed SVG ID; repeatable")
    p.add_argument("--output", type=Path, required=True)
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
    svg = render_svg(data, mapping, style)
    default_png, default_pdf = args.output.parent / (args.output.stem + ".png"), args.output.parent / (args.output.stem + ".pdf")
    paths = [args.output, default_png, default_pdf, args.output.parent / "export_checks.json"]
    paths.extend(path for path in (args.png, args.pdf) if path)
    previous = snapshot_files(paths)
    try:
        atomic_bytes(args.output, svg)
        if args.png or args.pdf:
            formats = ",".join(name for name, value in (("png", args.png), ("pdf", args.pdf)) if value)
            report = export_svg(args.output, formats, args.renderer, args.output.parent, args.output.parent / "export_checks.json")
            if args.png:
                atomic_bytes(args.png, Path(report["artifacts"]["png"]["path"]).read_bytes())
            if args.pdf:
                atomic_bytes(args.pdf, Path(report["artifacts"]["pdf"]["path"]).read_bytes())
    except Exception:
        restore_files(previous)
        raise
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
        elif args.command == "recover-marks":
            report = recover_svg(load_json(args.data), load_json(args.mapping), load_json(args.style), args.svg.read_bytes())
            atomic_json(args.output, report)
            print(f"numeric recovery {report['status']}: {report['recovered_numeric_values']}/{report['expected_numeric_values']}")
            if report["status"] == "fail":
                return 1
        elif args.command == "reverse-lookup":
            kind = "mark" if args.mark is not None else "cell" if args.cell is not None else "row"
            query = args.mark if kind == "mark" else args.cell if kind == "cell" else args.row
            report = reverse_lookup(load_json(args.mapping), kind, query)
            atomic_json(args.output, report)
            print(f"reverse lookup: {len(report['reverse_links'])} mapping link(s), {len(report['frozen_rows'])} frozen row(s)")
        elif args.command == "audit-source":
            report = audit_source_mapping(load_json(args.mapping), True)
            atomic_json(args.output, report)
            print(f"source audit {report['status']}: {len(report['issues'])} issue(s)")
            if report["status"] == "fail":
                return 1
        elif args.command == "check-revision":
            report = check_revision(load_json(args.before_mapping), load_json(args.after_mapping), args.before_svg.read_bytes(), args.after_svg.read_bytes(), args.allow_cell, args.allow_element)
            atomic_json(args.output, report)
            print(f"revision {report['status']}: {len(report['changed_cells'])} cell(s), {report['unchanged_numeric_marks_checked']} unrelated numeric mark(s) checked")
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
