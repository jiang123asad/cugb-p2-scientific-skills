#!/usr/bin/env python3
"""Validate a one-page graphical-abstract panel-claim-evidence IR.

Usage: python validate_ir.py IR.json [--strict]
Exit 0: valid; 1: validation errors (or warnings with --strict); 2: I/O/JSON error.
Only Python's standard library is required. Non-finite JSON numbers are rejected.
"""
import argparse
import json
import math
import re
import sys

ID_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.-]*$")
SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")
REQUIRED_ROLES = ("question", "method", "result", "conclusion")
PANEL_ROLES = set(REQUIRED_ROLES) | {"context", "other"}
CLAIM_KINDS = PANEL_ROLES
EVIDENCE_KINDS = {"text", "table", "figure", "numeric", "image"}
VISUAL_GRAMMARS = {
    "intervention_comparator", "mechanism", "spatial_scan",
    "parallel_patterns", "single_result", "other",
}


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
        return json.load(
            handle, object_pairs_hook=no_duplicate_keys,
            parse_constant=reject_constant,
        )


def require_id(item, path, errors, field="id"):
    value = item.get(field) if isinstance(item, dict) else None
    if not isinstance(value, str) or not ID_RE.match(value):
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
        source_id = locator.get("source_id")
        if source_id not in source_ids:
            errors.append(where + ": unknown source_id " + repr(source_id))
        if not isinstance(locator.get("locator"), str) or not locator["locator"].strip():
            errors.append(where + ": locator must be a nonempty string")


def finite_number(value):
    return (
        isinstance(value, (int, float)) and not isinstance(value, bool)
        and math.isfinite(value)
    )


def positive_number(value):
    return finite_number(value) and value > 0


def numeric_pair(value):
    return len(value) == 2 and all(finite_number(item) for item in value)


def in_closed_interval(value, bounds):
    lower, upper = sorted(bounds)
    tolerance = max(1.0, abs(lower), abs(upper), abs(value)) * 1e-12
    return lower - tolerance <= value <= upper + tolerance


def close_number(left, right):
    return math.isclose(left, right, rel_tol=1e-9, abs_tol=1e-9)


def check_string_list(value, path, known_ids, errors, allow_empty=False):
    if not isinstance(value, list) or (not value and not allow_empty):
        errors.append(path + ": must be a " + ("possibly empty " if allow_empty else "nonempty ") + "array")
        return []
    seen = set()
    valid = []
    for pos, item in enumerate(value):
        where = "%s[%d]" % (path, pos)
        if not isinstance(item, str):
            errors.append(where + ": must be a string ID")
            continue
        valid.append(item)
        if item in seen:
            errors.append(where + ": duplicate ID " + item)
        seen.add(item)
        if known_ids is not None and item not in known_ids:
            errors.append(where + ": unknown ID " + repr(item))
    return valid


def check_numeric_series(mapping, path, evidence, allowed_evidence, source_ids, errors):
    """Check optional source-value to encoded-value pairs without requiring them.

    Legacy mappings with only domain/range remain valid. When values are supplied,
    their source identity, unit, domain and linear geometry become deterministic.
    """
    values = mapping.get("values")
    if values is None:
        return
    if not isinstance(values, list) or not values:
        errors.append(path + ".values: must be a nonempty array when present")
        return
    seen = set()
    for pos, point in enumerate(values):
        where = "%s.values[%d]" % (path, pos)
        if not isinstance(point, dict):
            errors.append(where + ": must be an object")
            continue
        point_id = require_id(point, where, errors)
        if point_id is not None:
            if point_id in seen:
                errors.append(where + ": duplicate id " + point_id)
            seen.add(point_id)
        evidence_id = point.get("evidence_id", mapping.get("evidence_id"))
        if evidence_id not in evidence:
            errors.append(where + ": unknown evidence_id " + repr(evidence_id))
        elif evidence_id not in allowed_evidence:
            errors.append(where + ": evidence is not linked to a claim attached to this visual")
        check_locators(point, where, source_ids, errors)
        source_value = point.get("value")
        encoded_value = point.get("encoded_value")
        if not finite_number(source_value):
            errors.append(where + ".value: must be a finite number")
        if not finite_number(encoded_value):
            errors.append(where + ".encoded_value: must be a finite number")
        evidence_item = evidence.get(evidence_id, {})
        if evidence_id in evidence and "value" in evidence_item:
            evidence_value = evidence_item["value"]
            if finite_number(evidence_value) and finite_number(source_value) and not close_number(source_value, evidence_value):
                errors.append(where + ".value: differs from evidence.%s.value" % evidence_id)
        mapping_unit = mapping.get("unit")
        evidence_unit = evidence_item.get("unit")
        if isinstance(evidence_unit, str) and isinstance(mapping_unit, str) and mapping_unit != evidence_unit:
            errors.append(where + ": mapping unit %r differs from evidence.%s unit %r" %
                         (mapping_unit, evidence_id, evidence_unit))
        domain = mapping.get("domain")
        value_range = mapping.get("range")
        if (mapping.get("scale") == "linear" and not mapping.get("transform")
                and isinstance(domain, list) and isinstance(value_range, list)
                and numeric_pair(domain) and numeric_pair(value_range)
                and domain[0] != domain[1]
                and finite_number(source_value) and finite_number(encoded_value)):
            if not in_closed_interval(source_value, domain):
                errors.append(where + ".value: lies outside the declared linear domain")
            expected = value_range[0] + (source_value - domain[0]) * (
                value_range[1] - value_range[0]) / (domain[1] - domain[0])
            if not close_number(encoded_value, expected):
                errors.append(where + ".encoded_value: expected %.12g for the declared linear map, found %.12g" %
                             (expected, encoded_value))


def validate(data):
    errors = []
    warnings = []
    if not isinstance(data, dict):
        return ["root: must be an object"], warnings
    if not isinstance(data.get("case_id"), str) or not data["case_id"].strip():
        errors.append("root: case_id must be a nonempty string")
    if not isinstance(data.get("schema_version"), str):
        errors.append("root: schema_version must be a string")

    canvas = data.get("canvas")
    if not isinstance(canvas, dict):
        errors.append("canvas: required object is missing")
    else:
        if not positive_number(canvas.get("width")):
            errors.append("canvas.width: must be a finite positive number")
        if not positive_number(canvas.get("height")):
            errors.append("canvas.height: must be a finite positive number")
        if not isinstance(canvas.get("unit"), str) or not canvas["unit"].strip():
            errors.append("canvas.unit: must be nonempty")
        if canvas.get("page_count") != 1 or isinstance(canvas.get("page_count"), bool):
            errors.append("canvas.page_count: graphical abstract must be exactly one page")

    sources = index_items(data.get("sources"), "sources", errors, id_field="source_id")
    source_ids = set(sources)
    for source_id, source in sources.items():
        if not isinstance(source.get("path"), str) or not source["path"].strip():
            errors.append("sources." + source_id + ": path must be nonempty")
        if not isinstance(source.get("kind"), str) or not source["kind"].strip():
            errors.append("sources." + source_id + ": kind must be nonempty")
        if "sha256" in source and (
                not isinstance(source["sha256"], str) or not SHA256_RE.match(source["sha256"])):
            errors.append("sources." + source_id + ": sha256 must contain 64 hexadecimal characters")

    panels = index_items(data.get("panels"), "panels", errors)
    panel_orders = {}
    for panel_id, panel in panels.items():
        path = "panels." + panel_id
        if panel.get("role") not in PANEL_ROLES:
            errors.append(path + ": invalid role " + repr(panel.get("role")))
        if not isinstance(panel.get("title"), str) or not panel["title"].strip():
            errors.append(path + ": title must be nonempty")
        order = panel.get("order")
        if not isinstance(order, int) or isinstance(order, bool) or order < 1:
            errors.append(path + ": order must be a positive integer")
        elif order in panel_orders:
            errors.append(path + ": duplicate order %d" % order)
        else:
            panel_orders[order] = panel_id
        check_locators(panel, path, source_ids, errors)

    for role in REQUIRED_ROLES:
        if not any(panel.get("role") == role for panel in panels.values()):
            errors.append("panels: at least one %s panel is required" % role)

    reading_order = data.get("reading_order")
    if not isinstance(reading_order, list):
        errors.append("reading_order: required array is missing")
        reading_order = []
    else:
        for pos, panel_id in enumerate(reading_order):
            if not isinstance(panel_id, str):
                errors.append("reading_order[%d]: must be a string panel ID" % pos)
    string_order = [item for item in reading_order if isinstance(item, str)]
    if len(reading_order) != len(panels) or set(string_order) != set(panels):
        errors.append("reading_order: must cover every panel exactly once")
    if len(set(string_order)) != len(string_order):
        errors.append("reading_order: duplicate panel ID")
    for panel_id in string_order:
        if panel_id not in panels:
            errors.append("reading_order: unknown panel " + repr(panel_id))
    positions = {panel_id: pos for pos, panel_id in enumerate(reading_order)
                 if isinstance(panel_id, str)}
    for panel_id, panel in panels.items():
        if panel_id in positions and panel.get("order") != positions[panel_id] + 1:
            errors.append("panels." + panel_id + ": order must equal its one-based reading_order position")
    if string_order and string_order[0] in panels and panels[string_order[0]].get("role") != "question":
        errors.append("reading_order: first panel must have question role")
    if string_order and string_order[-1] in panels and panels[string_order[-1]].get("role") != "conclusion":
        errors.append("reading_order: last panel must have conclusion role")
    for earlier, later in zip(REQUIRED_ROLES, REQUIRED_ROLES[1:]):
        earlier_positions = [positions[p] for p, panel in panels.items()
                             if p in positions and panel.get("role") == earlier]
        later_positions = [positions[p] for p, panel in panels.items()
                           if p in positions and panel.get("role") == later]
        if earlier_positions and later_positions and max(earlier_positions) >= min(later_positions):
            errors.append("reading_order: all %s panels must precede %s panels" % (earlier, later))

    evidence = index_items(data.get("evidence"), "evidence", errors)
    for evidence_id, item in evidence.items():
        path = "evidence." + evidence_id
        if item.get("kind") not in EVIDENCE_KINDS:
            errors.append(path + ": kind must be one of " + ", ".join(sorted(EVIDENCE_KINDS)))
        check_locators(item, path, source_ids, errors)
        if "unit" in item and not isinstance(item["unit"], str):
            errors.append(path + ": unit must be a string when present")
        if "value" in item and isinstance(item["value"], (int, float)) and not finite_number(item["value"]):
            errors.append(path + ".value: numeric values must be finite")
        if item.get("kind") == "numeric" and "value" in item and not item.get("unit"):
            errors.append(path + ": numeric evidence with a value requires an explicit unit (use unitless if applicable)")

    claims = index_items(data.get("claims"), "claims", errors)
    for claim_id, claim in claims.items():
        path = "claims." + claim_id
        panel_id = claim.get("panel_id")
        if panel_id not in panels:
            errors.append(path + ": unknown panel_id " + repr(panel_id))
        if claim.get("kind") not in CLAIM_KINDS:
            errors.append(path + ": invalid kind " + repr(claim.get("kind")))
        if panel_id in panels and panels[panel_id].get("role") in REQUIRED_ROLES:
            if claim.get("kind") != panels[panel_id].get("role"):
                errors.append(path + ": claim kind must match required-role panel")
        if not isinstance(claim.get("text"), str) or not claim["text"].strip():
            errors.append(path + ": text must be nonempty")
        evidence_ids = check_string_list(claim.get("evidence_ids"), path + ".evidence_ids", evidence, errors)
        check_locators(claim, path, source_ids, errors)
        for evidence_id in evidence_ids:
            if evidence_id in evidence and panel_id in panels:
                evidence_locators = evidence[evidence_id].get("source_locators", [])
                if not evidence_locators:
                    errors.append(path + ": cited evidence has no source locator")
    for role in REQUIRED_ROLES:
        if not any(claim.get("kind") == role for claim in claims.values()):
            errors.append("claims: at least one %s claim is required" % role)

    visuals = index_items(data.get("visual_elements"), "visual_elements", errors)
    mappings_by_visual = {visual_id: [] for visual_id in visuals}
    for visual_id, visual in visuals.items():
        path = "visual_elements." + visual_id
        panel_id = visual.get("panel_id")
        if panel_id not in panels:
            errors.append(path + ": unknown panel_id " + repr(panel_id))
        if visual.get("encoding") not in {"schematic", "quantitative"}:
            errors.append(path + ": encoding must be schematic or quantitative")
        if not isinstance(visual.get("visual_channel"), str) or not visual["visual_channel"].strip():
            errors.append(path + ": visual_channel must be nonempty")
        claim_ids = check_string_list(visual.get("claim_ids"), path + ".claim_ids", claims, errors)
        for claim_id in claim_ids:
            if claim_id in claims and claims[claim_id].get("panel_id") != panel_id:
                errors.append(path + ": claim " + claim_id + " belongs to another panel")
        if visual.get("encoding") == "quantitative":
            if not isinstance(visual.get("legend_id"), str) or not visual["legend_id"].strip():
                errors.append(path + ": quantitative visual requires legend_id")
        check_locators(visual, path, source_ids, errors)

    mappings = data.get("data_mappings")
    if not isinstance(mappings, list):
        errors.append("data_mappings: required array is missing or not an array")
        mappings = []
    mapping_ids = set()
    for pos, mapping in enumerate(mappings):
        path = "data_mappings[%d]" % pos
        if not isinstance(mapping, dict):
            errors.append(path + ": must be an object")
            continue
        if "id" in mapping:
            mapping_id = require_id(mapping, path, errors)
            if mapping_id in mapping_ids:
                errors.append(path + ": duplicate id " + str(mapping_id))
            mapping_ids.add(mapping_id)
        visual_id = mapping.get("element_id")
        evidence_id = mapping.get("evidence_id")
        if visual_id not in visuals:
            errors.append(path + ": unknown element_id " + repr(visual_id))
        else:
            mappings_by_visual[visual_id].append(mapping)
        if evidence_id not in evidence:
            errors.append(path + ": unknown evidence_id " + repr(evidence_id))
        allowed_evidence = set()
        if visual_id in visuals:
            for claim_id in visuals[visual_id].get("claim_ids", []):
                if isinstance(claim_id, str) and claim_id in claims:
                    claim_evidence = claims[claim_id].get("evidence_ids", [])
                    if isinstance(claim_evidence, list):
                        allowed_evidence.update(item for item in claim_evidence if isinstance(item, str))
            if evidence_id not in allowed_evidence:
                errors.append(path + ": evidence is not linked to a claim attached to this visual")
        for field in ("channel", "scale", "unit", "legend_label"):
            if not isinstance(mapping.get(field), str) or not mapping[field].strip():
                errors.append(path + ": " + field + " must be nonempty")
        for field in ("domain", "range"):
            value = mapping.get(field)
            if not isinstance(value, list) or not value:
                errors.append(path + ": " + field + " must be a nonempty numeric or categorical array")
            elif any(isinstance(item, float) and not math.isfinite(item) for item in value):
                errors.append(path + ": " + field + " contains a non-finite number")
        if mapping.get("scale") == "linear":
            domain = mapping.get("domain")
            value_range = mapping.get("range")
            if not isinstance(domain, list) or not numeric_pair(domain):
                errors.append(path + ".domain: linear scale requires two finite numbers")
            elif domain[0] == domain[1]:
                errors.append(path + ".domain: linear scale endpoints must differ")
            if not isinstance(value_range, list) or not numeric_pair(value_range):
                errors.append(path + ".range: linear scale requires two finite numbers")
            elif value_range[0] == value_range[1]:
                errors.append(path + ".range: linear scale endpoints must differ")
        if evidence_id in evidence:
            evidence_item = evidence[evidence_id]
            evidence_unit = evidence_item.get("unit")
            if isinstance(evidence_unit, str) and isinstance(mapping.get("unit"), str) and mapping["unit"] != evidence_unit:
                errors.append(path + ": mapping unit %r differs from evidence.%s unit %r" %
                              (mapping["unit"], evidence_id, evidence_unit))
            evidence_value = evidence_item.get("value")
            domain = mapping.get("domain")
            if (mapping.get("scale") == "linear" and not mapping.get("transform")
                    and finite_number(evidence_value) and isinstance(domain, list)
                    and numeric_pair(domain) and not in_closed_interval(evidence_value, domain)):
                errors.append(path + ": evidence.%s.value lies outside the declared linear domain" % evidence_id)
        check_locators(mapping, path, source_ids, errors)
        check_numeric_series(mapping, path, evidence, allowed_evidence, source_ids, errors)
        if visual_id in visuals and visuals[visual_id].get("visual_channel") != mapping.get("channel"):
            warnings.append(path + ": mapping channel differs from visual_elements.visual_channel")

    for visual_id, visual in visuals.items():
        encoding = visual.get("encoding")
        if encoding == "quantitative" and not mappings_by_visual[visual_id]:
            errors.append("visual_elements." + visual_id + ": quantitative visual requires a data mapping")
        if encoding == "schematic" and mappings_by_visual[visual_id]:
            errors.append("visual_elements." + visual_id + ": schematic visual must not have quantitative data mappings")

    # Optional narrative fields are checked when used, without making old IRs invalid.
    if "visual_grammar" in data and data["visual_grammar"] not in VISUAL_GRAMMARS:
        errors.append("visual_grammar: must be one of " + ", ".join(sorted(VISUAL_GRAMMARS)))
    takeaway = data.get("takeaway")
    if takeaway is not None:
        if not isinstance(takeaway, dict):
            errors.append("takeaway: must be an object")
        else:
            if not isinstance(takeaway.get("text"), str) or not takeaway["text"].strip():
                errors.append("takeaway.text: must be nonempty")
            takeaway_claims = check_string_list(takeaway.get("claim_ids"), "takeaway.claim_ids", claims, errors)
            if takeaway_claims and not any(claims[item].get("kind") in {"result", "conclusion"}
                                          for item in takeaway_claims if item in claims):
                errors.append("takeaway.claim_ids: must include a result or conclusion claim")
            check_locators(takeaway, "takeaway", source_ids, errors)
    if "alt_text" in data and (not isinstance(data["alt_text"], str) or not data["alt_text"].strip()):
        errors.append("alt_text: must be a nonempty plain-language description when present")
    thumbnails = data.get("thumbnail_options")
    if thumbnails is not None:
        if not isinstance(thumbnails, list) or len(thumbnails) != 3:
            errors.append("thumbnail_options: when present, provide exactly three alternatives before selection")
        else:
            selected = []
            for pos, item in enumerate(thumbnails):
                path = "thumbnail_options[%d]" % pos
                if not isinstance(item, dict):
                    errors.append(path + ": must be an object")
                    continue
                require_id(item, path, errors)
                if not isinstance(item.get("hierarchy"), str) or not item["hierarchy"].strip():
                    errors.append(path + ".hierarchy: describe the visual hierarchy")
                if not isinstance(item.get("reason"), str) or not item["reason"].strip():
                    errors.append(path + ".reason: record the selection/rejection reason")
                if item.get("selected") is True:
                    selected.append(item.get("id"))
            if len(selected) != 1:
                errors.append("thumbnail_options: exactly one option must be selected")

    uncertainties = data.get("uncertainties")
    if not isinstance(uncertainties, list):
        errors.append("uncertainties: required array is missing or not an array")
    else:
        seen = set()
        for pos, item in enumerate(uncertainties):
            path = "uncertainties[%d]" % pos
            if not isinstance(item, dict):
                errors.append(path + ": must be an object")
                continue
            item_id = require_id(item, path, errors)
            if item_id in seen:
                errors.append(path + ": duplicate id " + str(item_id))
            seen.add(item_id)
            if item.get("status") not in {"open", "resolved"}:
                errors.append(path + ": status must be open or resolved")
            for field in ("issue", "impact"):
                if not isinstance(item.get(field), str) or not item[field].strip():
                    errors.append(path + "." + field + ": must be nonempty")
            if "element_ids" in item:
                check_string_list(item["element_ids"], path + ".element_ids", set(visuals) | set(panels), errors, allow_empty=True)
            if item.get("status") == "resolved" and not isinstance(item.get("resolution"), str):
                errors.append(path + ": resolved uncertainty requires a resolution")
    return errors, warnings


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ir", help="Path to graphical abstract IR JSON")
    parser.add_argument("--strict", action="store_true", help="Treat warnings as failures")
    args = parser.parse_args(argv)
    try:
        data = load_json(args.ir)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print("INPUT ERROR: %s" % exc, file=sys.stderr)
        return 2
    try:
        errors, warnings = validate(data)
    except (TypeError, ValueError) as exc:
        print("INPUT ERROR: malformed IR value: %s" % exc, file=sys.stderr)
        return 2
    for warning in warnings:
        print("WARNING: " + warning)
    for error in errors:
        print("ERROR: " + error, file=sys.stderr)
    if errors or (args.strict and warnings):
        print("FAIL: %d error(s), %d warning(s)" % (len(errors), len(warnings)), file=sys.stderr)
        return 1
    print("PASS: graphical abstract IR; 0 errors, %d warnings" % len(warnings))
    return 0


if __name__ == "__main__":
    sys.exit(main())
