#!/usr/bin/env python3
"""Validate exact source-cell/mark mappings for a source-value chart.

Usage:
  python validate_mapping.py mapping.json [--strict] [--verify-source-hashes]

Exit 0: valid; 1: validation errors (or warnings with --strict); 2: I/O/JSON error.
Only Python's standard library is required. These checks do not replace scientific
or visual review.
"""
import argparse
import hashlib
import json
import math
import re
import sys

ID_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.-]*$")
HEX_RE = re.compile(r"^[0-9a-f]{64}$")
CELL_STATES = {"present", "missing", "not_applicable"}
MARK_TYPES = {"bar", "point", "line", "area", "errorbar", "text", "heatmap_cell"}
CHANNELS = {"x", "y", "color", "error", "error_low", "error_high"}
SCALE_TYPES = {"linear", "log", "band", "categorical"}


def no_duplicate_keys(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("duplicate JSON key: %s" % key)
        out[key] = value
    return out


def reject_constant(value):
    raise ValueError("non-finite/nonstandard JSON number: %s" % value)


def check_json_numbers(value, path="$"):
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError("non-finite JSON number at %s" % path)
    if isinstance(value, dict):
        for key, child in value.items():
            check_json_numbers(child, path + "." + key)
    elif isinstance(value, list):
        for pos, child in enumerate(value):
            check_json_numbers(child, "%s[%d]" % (path, pos))


def load_json(path):
    with open(path, "r", encoding="utf-8") as handle:
        value = json.load(handle, object_pairs_hook=no_duplicate_keys,
                          parse_constant=reject_constant)
    check_json_numbers(value)
    return value


def is_num(value):
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def require_id(item, path, errors, field="id"):
    value = item.get(field) if isinstance(item, dict) else None
    if not isinstance(value, str) or not ID_RE.fullmatch(value):
        errors.append(path + ": " + field + " must match " + ID_RE.pattern)
        return None
    return value


def index_items(items, path, errors, id_field="id"):
    result = {}
    if not isinstance(items, list):
        errors.append(path + ": required array is missing or not an array")
        return result
    for pos, item in enumerate(items):
        where = "%s[%d]" % (path, pos)
        if not isinstance(item, dict):
            errors.append(where + ": must be an object")
            continue
        item_id = require_id(item, where, errors, id_field)
        if item_id is None:
            continue
        if item_id in result:
            errors.append(where + ": duplicate " + id_field + " " + item_id)
        else:
            result[item_id] = item
    return result


def check_locators(item, path, source_ids, errors):
    locators = item.get("source_locators")
    if not isinstance(locators, list) or not locators:
        errors.append(path + ": source_locators must be a nonempty array")
        return
    for pos, locator in enumerate(locators):
        where = "%s.source_locators[%d]" % (path, pos)
        if not isinstance(locator, dict):
            errors.append(where + ": must be an object")
            continue
        if locator.get("source_id") not in source_ids:
            errors.append(where + ": unknown source_id " + repr(locator.get("source_id")))
        if not isinstance(locator.get("locator"), str) or not locator["locator"].strip():
            errors.append(where + ": locator must be a nonempty string")


def finite_pair(value):
    return isinstance(value, list) and len(value) == 2 and all(is_num(v) for v in value)


def scale_value(scale, value):
    domain = scale["domain"]
    target = scale["range"]
    if scale["type"] == "log":
        fraction = ((math.log10(value) - math.log10(domain[0])) /
                    (math.log10(domain[1]) - math.log10(domain[0])))
    else:
        fraction = (value - domain[0]) / (domain[1] - domain[0])
    return target[0] + fraction * (target[1] - target[0])


def close(actual, expected, tolerance):
    return is_num(actual) and is_num(expected) and abs(actual - expected) <= tolerance


def check_expected(mapping, path, scale, errors, warnings, representation=None):
    value = mapping.get("value")
    channel = mapping.get("channel")
    tolerance = mapping.get("tolerance", 1e-6)
    if not is_num(tolerance) or tolerance < 0:
        errors.append(path + ": tolerance must be a finite nonnegative number")
        return
    if scale.get("type") in {"band", "categorical"}:
        domain = scale.get("domain", [])
        if isinstance(domain, list) and value not in domain:
            errors.append(path + ": categorical value is absent from scale domain")
        return
    if scale.get("type") not in {"linear", "log"}:
        return
    if not is_num(value):
        errors.append(path + ": numeric scale mapping requires a finite numeric value")
        return
    if not finite_pair(scale.get("domain")) or not finite_pair(scale.get("range")):
        return
    if scale["domain"][0] == scale["domain"][1]:
        return
    if scale["type"] == "log" and value <= 0:
        errors.append(path + ": log-scale value must be positive")
        return
    if channel == "error":
        return
    is_bound = channel in {"error_low", "error_high"} and representation == "bounds"
    if channel in {"x", "y"} or is_bound:
        low, high = sorted(scale["domain"])
        if value < low or value > high:
            warnings.append(path + ": value lies outside the declared scale domain")
        try:
            expected = scale_value(scale, value)
        except (ValueError, ZeroDivisionError):
            return
        if not close(mapping.get("expected_coordinate"), expected, tolerance):
            errors.append(path + ": expected_coordinate must be %.12g within tolerance %.3g" %
                          (expected, tolerance))


def error_length(mapping, y_mapping, scale):
    value = mapping["value"]
    y_value = y_mapping["value"]
    channel = mapping["channel"]
    if scale["type"] == "linear":
        if channel == "error":
            return abs(scale_value(scale, value) - scale_value(scale, 0))
        return abs(scale_value(scale, value) - scale_value(scale, 0))
    if channel == "error":
        low, high = y_value - value, y_value + value
    elif channel == "error_low":
        low, high = y_value - value, y_value
    else:
        low, high = y_value, y_value + value
    if low <= 0 or high <= 0 or y_value <= 0:
        raise ValueError("log-scale error endpoint is not positive")
    return abs(scale_value(scale, high) - scale_value(scale, low))


def validate(data, verify_source_hashes=False):
    errors = []
    warnings = []
    if not isinstance(data, dict):
        return ["root: must be an object"], warnings
    if not isinstance(data.get("case_id"), str) or not data["case_id"].strip():
        errors.append("root: case_id must be a nonempty string")
    if not isinstance(data.get("schema_version"), str):
        errors.append("root: schema_version must be a string")

    sources = index_items(data.get("sources"), "sources", errors, "source_id")
    for source_id, source in sources.items():
        path = "sources." + source_id
        source_path = source.get("path")
        if not isinstance(source_path, str) or not source_path.strip():
            errors.append(path + ": path must be nonempty")
        if not isinstance(source.get("kind"), str) or not source["kind"].strip():
            errors.append(path + ": kind must be nonempty")
        digest = source.get("sha256")
        synthetic = isinstance(source_path, str) and source_path.startswith("synthetic://")
        if not synthetic and (not isinstance(digest, str) or not HEX_RE.match(digest)):
            errors.append(path + ": sha256 must be 64 lowercase hexadecimal characters")
        if verify_source_hashes:
            if synthetic:
                errors.append(path + ": synthetic source cannot be used with --verify-source-hashes")
            elif isinstance(source_path, str) and isinstance(digest, str):
                try:
                    hasher = hashlib.sha256()
                    with open(source_path, "rb") as handle:
                        for block in iter(lambda: handle.read(1024 * 1024), b""):
                            hasher.update(block)
                    if hasher.hexdigest() != digest:
                        errors.append(path + ": actual source SHA-256 does not match record")
                except OSError as exc:
                    errors.append(path + ": cannot hash source: %s" % exc)

    tables = index_items(data.get("tables"), "tables", errors, "table_id")
    table_columns = {}
    table_rows = {}
    for table_id, table in tables.items():
        path = "tables." + table_id
        if table.get("source_id") not in sources:
            errors.append(path + ": unknown source_id " + repr(table.get("source_id")))
        if not isinstance(table.get("locator"), str) or not table["locator"].strip():
            errors.append(path + ": locator must be nonempty")
        columns = index_items(table.get("columns"), path + ".columns", errors, "name")
        rows = index_items(table.get("rows"), path + ".rows", errors, "row_id")
        table_columns[table_id] = columns
        table_rows[table_id] = rows
        seen_source_columns = {}
        for name, column in columns.items():
            source_column = column.get("source_column")
            if isinstance(source_column, str) and source_column.strip():
                key = source_column.strip().upper()
                if key in seen_source_columns:
                    errors.append(path + ": duplicate source_column " + key + " for fields " + seen_source_columns[key] + " and " + name)
                seen_source_columns[key] = name
        seen_source_rows = {}
        for row_id, row in rows.items():
            source_row = row.get("source_row")
            if isinstance(source_row, (str, int)) and not isinstance(source_row, bool):
                key = str(source_row)
                if key in seen_source_rows:
                    errors.append(path + ": duplicate source_row " + key + " for row IDs " + seen_source_rows[key] + " and " + row_id)
                seen_source_rows[key] = row_id
        if not columns:
            errors.append(path + ": at least one valid column is required")
        for name, column in columns.items():
            cpath = path + ".columns." + name
            if not isinstance(column.get("label"), str) or not column["label"].strip():
                errors.append(cpath + ": label must be nonempty")
            if not isinstance(column.get("unit"), str) or not column["unit"].strip():
                errors.append(cpath + ": unit must be nonempty (use unitless when appropriate)")
            if not isinstance(column.get("source_column"), str) or not column["source_column"].strip():
                errors.append(cpath + ": source_column must be nonempty")
        for row_id, row in rows.items():
            rpath = path + ".rows." + row_id
            if not isinstance(row.get("source_row"), (str, int)) or isinstance(row.get("source_row"), bool):
                errors.append(rpath + ": source_row must be a string or integer")
            cells = row.get("cells")
            if not isinstance(cells, dict):
                errors.append(rpath + ": cells must be an object")
                continue
            for name in columns:
                if name not in cells:
                    errors.append(rpath + ": missing declared cell " + name)
            for name, cell in cells.items():
                cpath = rpath + ".cells." + name
                if name not in columns:
                    errors.append(cpath + ": cell has no declared column")
                    continue
                if not isinstance(cell, dict):
                    errors.append(cpath + ": must be an object")
                    continue
                if cell.get("status") not in CELL_STATES:
                    errors.append(cpath + ": status must be present, missing, or not_applicable")
                if cell.get("unit") != columns[name].get("unit"):
                    errors.append(cpath + ": unit differs from column unit")
                if "raw" not in cell:
                    errors.append(cpath + ": raw literal is required")
                if cell.get("status") == "present":
                    value = cell.get("value")
                    if value is None or isinstance(value, bool) or not isinstance(value, (str, int, float)):
                        errors.append(cpath + ": present value must be a finite number or string")
                    elif is_num(value) is False and isinstance(value, (int, float)):
                        errors.append(cpath + ": numeric value must be finite")
                elif cell.get("value") is not None:
                    errors.append(cpath + ": missing/not_applicable value must be null")

    series = index_items(data.get("series"), "series", errors, "series_id")
    for series_id, item in series.items():
        path = "series." + series_id
        check_locators(item, path, set(sources), errors)
        table_id = item.get("table_id")
        if table_id not in tables:
            errors.append(path + ": unknown table_id " + repr(table_id))
            continue
        columns = table_columns.get(table_id, {})
        rows = table_rows.get(table_id, {})
        for field in ("x_field", "y_field"):
            if item.get(field) not in columns:
                errors.append(path + ": " + field + " is not a declared table column")
        row_ids = item.get("row_ids")
        if not isinstance(row_ids, list) or not row_ids:
            errors.append(path + ": row_ids must be a nonempty array")
            row_ids = []
        elif len(set(row_ids)) != len(row_ids):
            errors.append(path + ": row_ids contains duplicates")
        for row_id in row_ids:
            if row_id not in rows:
                errors.append(path + ": unknown row_id " + repr(row_id))
        if not isinstance(item.get("label"), str) or not item["label"].strip():
            errors.append(path + ": label must be nonempty")
        if not isinstance(item.get("style"), dict):
            errors.append(path + ": style must be an object")
        error = item.get("error")
        if error is not None:
            epath = path + ".error"
            if not isinstance(error, dict):
                errors.append(epath + ": must be an object")
            else:
                if not isinstance(error.get("kind"), str) or not error["kind"].strip():
                    errors.append(epath + ": kind must preserve the source error meaning or be unknown")
                representation = error.get("representation")
                if representation == "symmetric":
                    if error.get("field") not in columns:
                        errors.append(epath + ": field is not a declared table column")
                elif representation in {"bounds", "magnitudes"}:
                    for field in ("low_field", "high_field"):
                        if error.get(field) not in columns:
                            errors.append(epath + ": " + field + " is not a declared table column")
                else:
                    errors.append(epath + ": representation must be symmetric, bounds, or magnitudes")
                y_field = item.get("y_field")
                for field in ("field", "low_field", "high_field"):
                    name = error.get(field)
                    if name in columns and y_field in columns:
                        if columns[name].get("unit") != columns[y_field].get("unit"):
                            errors.append(epath + ": error and y columns must have the same unit")

    scales = index_items(data.get("scales"), "scales", errors, "scale_id")
    for scale_id, scale in scales.items():
        path = "scales." + scale_id
        check_locators(scale, path, set(sources), errors)
        scale_type = scale.get("type")
        if scale_type not in SCALE_TYPES:
            errors.append(path + ": invalid scale type")
        if not isinstance(scale.get("axis"), str) or not scale["axis"].strip():
            errors.append(path + ": axis/channel must be nonempty")
        unit = scale.get("unit")
        label = scale.get("label")
        if not isinstance(unit, str) or not unit.strip():
            errors.append(path + ": unit must be nonempty")
        if not isinstance(label, str) or not label.strip():
            errors.append(path + ": label must be nonempty")
        elif isinstance(unit, str) and unit != "unitless" and unit not in label:
            errors.append(path + ": non-unitless unit must appear literally in label")
        label_svg_id = scale.get("label_svg_id")
        if not isinstance(label_svg_id, str) or not ID_RE.fullmatch(label_svg_id):
            errors.append(path + ": label_svg_id must match " + ID_RE.pattern)
        domain = scale.get("domain")
        if scale_type in {"linear", "log"}:
            if not finite_pair(domain) or domain[0] == domain[1]:
                errors.append(path + ": numeric scale domain must contain two distinct finite numbers")
            if scale_type == "log" and finite_pair(domain) and min(domain) <= 0:
                errors.append(path + ": log domain must be positive")
        elif scale_type in {"band", "categorical"}:
            if (not isinstance(domain, list) or not domain or
                    not all(isinstance(v, str) and v for v in domain) or len(set(domain)) != len(domain)):
                errors.append(path + ": categorical domain must contain unique nonempty strings")
            if scale_type == "band":
                tick_ids = scale.get("tick_svg_ids")
                if not isinstance(tick_ids, dict):
                    errors.append(path + ": tick_svg_ids must map every category to an SVG text ID")
                elif isinstance(domain, list) and all(isinstance(v, str) for v in domain):
                    if set(tick_ids) != set(domain):
                        errors.append(path + ": tick_svg_ids keys must exactly equal the category domain")
                    for category, tick_id in tick_ids.items():
                        if not isinstance(tick_id, str) or not ID_RE.fullmatch(tick_id):
                            errors.append(path + ": tick SVG ID for " + repr(category) + " is invalid")
        if not finite_pair(scale.get("range")):
            errors.append(path + ": range must contain two finite numbers")

    marks = index_items(data.get("marks"), "marks", errors, "mark_id")
    svg_ids = set()
    for mark_id, mark in marks.items():
        path = "marks." + mark_id
        check_locators(mark, path, set(sources), errors)
        svg_id = mark.get("svg_id")
        if not isinstance(svg_id, str) or not ID_RE.fullmatch(svg_id):
            errors.append(path + ": svg_id must match " + ID_RE.pattern)
        elif svg_id in svg_ids:
            errors.append(path + ": duplicate svg_id " + svg_id)
        else:
            svg_ids.add(svg_id)
        if mark.get("mark_type") not in MARK_TYPES:
            errors.append(path + ": invalid mark_type")
        series_id = mark.get("series_id")
        if series_id not in series:
            errors.append(path + ": unknown series_id " + repr(series_id))
        elif mark.get("row_id") not in series[series_id].get("row_ids", []):
            errors.append(path + ": row_id is not in the series row_ids")

    mappings = index_items(data.get("mappings"), "mappings", errors, "mapping_id")
    cell_index = {}
    mark_index = {mark_id: [] for mark_id in marks}
    mappings_by_series_row = {}
    for mapping_id, mapping in mappings.items():
        path = "mappings." + mapping_id
        check_locators(mapping, path, set(sources), errors)
        table_id = mapping.get("table_id")
        row_id = mapping.get("row_id")
        field = mapping.get("field")
        series_id = mapping.get("series_id")
        mark_id = mapping.get("mark_id")
        scale_id = mapping.get("scale_id")
        if mapping.get("channel") not in CHANNELS:
            errors.append(path + ": invalid channel")
        if table_id not in tables or row_id not in table_rows.get(table_id, {}):
            errors.append(path + ": unknown table/row reference")
            continue
        row = table_rows[table_id][row_id]
        cell = row.get("cells", {}).get(field)
        if not isinstance(cell, dict):
            errors.append(path + ": unknown field/cell " + repr(field))
            continue
        if cell.get("status") != "present":
            errors.append(path + ": missing/not_applicable cell cannot be plotted")
        for key in ("raw", "value", "unit"):
            if mapping.get(key) != cell.get(key):
                errors.append(path + ": %s differs from exact source cell" % key)
        if series_id not in series:
            errors.append(path + ": unknown series_id " + repr(series_id))
        else:
            source_series = series[series_id]
            if source_series.get("table_id") != table_id or row_id not in source_series.get("row_ids", []):
                errors.append(path + ": series/table/row references disagree")
        if mark_id not in marks:
            errors.append(path + ": unknown mark_id " + repr(mark_id))
        else:
            if marks[mark_id].get("series_id") != series_id or marks[mark_id].get("row_id") != row_id:
                errors.append(path + ": mark/series/row references disagree")
            mark_index[mark_id].append(mapping_id)
        if scale_id not in scales:
            errors.append(path + ": unknown scale_id " + repr(scale_id))
        else:
            scale = scales[scale_id]
            if mapping.get("unit") != scale.get("unit"):
                errors.append(path + ": mapping and scale units differ")
            representation = series.get(series_id, {}).get("error", {}).get("representation")
            check_expected(mapping, path, scale, errors, warnings, representation)
            if mapping.get("channel") in {"error", "error_low", "error_high"}:
                y_mapping = next((m for m in data.get("mappings", []) if isinstance(m, dict) and m.get("series_id") == series_id and m.get("row_id") == row_id and m.get("channel") == "y"), None)
                if y_mapping is not None and y_mapping.get("scale_id") != scale_id:
                    errors.append(path + ": error and y mappings must use the same scale")
        key = table_id + "|" + row_id + "|" + str(field)
        cell_index.setdefault(key, []).append(mapping_id)
        mappings_by_series_row.setdefault((series_id, row_id), []).append(mapping)

    for mark_id, mark in marks.items():
        if not mark_index.get(mark_id):
            errors.append("marks." + mark_id + ": mark has no cell mappings")
        for mapping_id in mark_index.get(mark_id, []):
            mapping = mappings[mapping_id]
            if mapping.get("channel") in {"error", "error_low", "error_high"}:
                error = series.get(mark.get("series_id"), {}).get("error", {})
                if error.get("representation") != "magnitudes":
                    continue
                scale = scales.get(mapping.get("scale_id"))
                y_mapping = next((m for m in mappings_by_series_row.get((mark.get("series_id"), mark.get("row_id")), [])
                                  if m.get("channel") == "y"), None)
                if not scale or not y_mapping or scale.get("type") not in {"linear", "log"}:
                    continue
                if not finite_pair(scale.get("domain")) or scale["domain"][0] == scale["domain"][1]:
                    continue
                if not is_num(mapping.get("value")) or not is_num(y_mapping.get("value")):
                    continue
                try:
                    expected = error_length(mapping, y_mapping, scale)
                    tolerance = mapping.get("tolerance", 1e-6)
                    if is_num(tolerance) and not close(mapping.get("expected_length"), expected, tolerance):
                        errors.append("mappings." + mapping["mapping_id"] +
                                      ": expected_length must be %.12g within tolerance %.3g" % (expected, tolerance))
                except (ValueError, ZeroDivisionError) as exc:
                    errors.append("mappings." + mapping["mapping_id"] + ": " + str(exc))

    for series_id, item in series.items():
        required = {"x": item.get("x_field"), "y": item.get("y_field")}
        error = item.get("error")
        if isinstance(error, dict):
            if error.get("representation") == "symmetric":
                required["error"] = error.get("field")
            elif error.get("representation") in {"bounds", "magnitudes"}:
                required["error_low"] = error.get("low_field")
                required["error_high"] = error.get("high_field")
        for row_id in item.get("row_ids", []):
            available = mappings_by_series_row.get((series_id, row_id), [])
            for channel, field in required.items():
                matches = [m for m in available if m.get("channel") == channel and m.get("field") == field]
                if len(matches) != 1:
                    errors.append("series.%s row %s: requires exactly one %s mapping for field %s; found %d" %
                                  (series_id, row_id, channel, field, len(matches)))
            for m in available:
                representation = error.get("representation") if isinstance(error, dict) else None
                if (m.get("channel") in {"error", "error_low", "error_high"} and
                        representation in {"symmetric", "magnitudes"} and
                        is_num(m.get("value")) and m["value"] < 0):
                    errors.append("mappings.%s: error magnitude must be nonnegative" % m["mapping_id"])
                if m.get("channel") == "error":
                    error_scale = scales.get(m.get("scale_id"))
                    if error_scale and representation == "symmetric":
                        if error_scale.get("type") not in {"linear", "log"}:
                            continue
                        if not finite_pair(error_scale.get("domain")) or error_scale["domain"][0] == error_scale["domain"][1]:
                            continue
                        y_mapping = next((v for v in available if v.get("channel") == "y"), None)
                        if y_mapping and is_num(m.get("value")) and is_num(y_mapping.get("value")):
                            try:
                                expected = error_length(m, y_mapping, error_scale)
                                tolerance = m.get("tolerance", 1e-6)
                                if is_num(tolerance) and not close(m.get("expected_length"), expected, tolerance):
                                    errors.append("mappings.%s: expected_length must be %.12g within tolerance %.3g" %
                                                  (m["mapping_id"], expected, tolerance))
                            except (ValueError, ZeroDivisionError) as exc:
                                errors.append("mappings.%s: %s" % (m["mapping_id"], exc))
            if isinstance(error, dict) and error.get("representation") == "bounds":
                lower = next((m for m in available if m.get("channel") == "error_low"), None)
                upper = next((m for m in available if m.get("channel") == "error_high"), None)
                if (lower and upper and is_num(lower.get("value")) and is_num(upper.get("value"))
                        and lower["value"] > upper["value"]):
                    errors.append("series.%s row %s: lower error bound exceeds upper bound" % (series_id, row_id))

    expected_cell_index = {key: sorted(value) for key, value in cell_index.items()}
    expected_mark_index = {key: sorted(value) for key, value in mark_index.items() if value}
    if data.get("cell_to_marks") != expected_cell_index:
        errors.append("cell_to_marks: must exactly equal the regenerated sorted cell-to-mapping index")
    if data.get("mark_to_cells") != expected_mark_index:
        errors.append("mark_to_cells: must exactly equal the regenerated sorted mark-to-mapping index")

    for scale_id, scale in scales.items():
        if scale.get("type") != "band":
            continue
        domain = scale.get("domain")
        if not isinstance(domain, list):
            continue
        for series_id, item in series.items():
            row_ids = item.get("row_ids", [])
            category_maps = [m for (sid, _), values in mappings_by_series_row.items() if sid == series_id
                             for m in values if m.get("channel") == "x" and m.get("scale_id") == scale_id]
            if not category_maps:
                continue
            values = [m.get("value") for m in category_maps]
            if len(category_maps) != len(row_ids) or len(set(values)) != len(values) or set(values) != set(domain):
                errors.append("series.%s: categories for scale %s must cover the domain exactly once per series row" %
                              (series_id, scale_id))

    legends = index_items(data.get("legend_entries"), "legend_entries", errors, "legend_id")
    legend_series = []
    legend_svg_ids = set()
    for legend_id, legend in legends.items():
        path = "legend_entries." + legend_id
        check_locators(legend, path, set(sources), errors)
        series_id = legend.get("series_id")
        legend_series.append(series_id)
        if series_id not in series:
            errors.append(path + ": unknown series_id " + repr(series_id))
        else:
            if legend.get("label") != series[series_id].get("label"):
                errors.append(path + ": label differs from series label")
            if legend.get("style") != series[series_id].get("style"):
                errors.append(path + ": style differs from series style")
        svg_id = legend.get("svg_id")
        if not isinstance(svg_id, str) or not ID_RE.fullmatch(svg_id):
            errors.append(path + ": svg_id must match " + ID_RE.pattern)
        elif svg_id in legend_svg_ids:
            errors.append(path + ": duplicate legend svg_id " + svg_id)
        else:
            legend_svg_ids.add(svg_id)
    if len(legend_series) != len(set(legend_series)) or set(legend_series) != set(series):
        errors.append("legend_entries: exactly one entry per series is required")

    uncertainties = data.get("uncertainties")
    if not isinstance(uncertainties, list):
        errors.append("uncertainties: required array is missing or not an array")
    else:
        for pos, item in enumerate(uncertainties):
            path = "uncertainties[%d]" % pos
            if not isinstance(item, dict):
                errors.append(path + ": must be an object")
                continue
            require_id(item, path, errors)
            if item.get("status") not in {"open", "resolved"}:
                errors.append(path + ": status must be open or resolved")
            for field in ("issue", "impact"):
                if not isinstance(item.get(field), str) or not item[field].strip():
                    errors.append(path + ": " + field + " must be nonempty")
            if not isinstance(item.get("affected_ids"), list):
                errors.append(path + ": affected_ids must be an array")
    return errors, warnings


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mapping", help="Path to chart mapping JSON")
    parser.add_argument("--strict", action="store_true", help="Treat scale-domain warnings as failures")
    parser.add_argument("--verify-source-hashes", action="store_true",
                        help="Read every non-synthetic source and verify its recorded SHA-256")
    args = parser.parse_args(argv)
    try:
        data = load_json(args.mapping)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print("INPUT ERROR: %s" % exc, file=sys.stderr)
        return 2
    errors, warnings = validate(data, args.verify_source_hashes)
    for warning in warnings:
        print("WARNING: " + warning)
    for error in errors:
        print("ERROR: " + error, file=sys.stderr)
    if errors or (args.strict and warnings):
        print("FAIL: %d error(s), %d warning(s)" % (len(errors), len(warnings)), file=sys.stderr)
        return 1
    print("PASS: exact source-cell/mark mapping; 0 errors, %d warnings" % len(warnings))
    return 0


if __name__ == "__main__":
    sys.exit(main())
