#!/usr/bin/env python3
"""Validate a one-page graphical-abstract panel-claim-evidence IR.

Usage: python validate_ir.py IR.json [--strict]
Exit 0: valid; 1: validation errors (or warnings with --strict); 2: I/O/JSON error.
Only Python's standard library is required.
"""
import argparse
import json
import re
import sys

ID_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.-]*$")
REQUIRED_ROLES = ("question", "method", "result", "conclusion")
PANEL_ROLES = set(REQUIRED_ROLES) | {"context", "other"}
CLAIM_KINDS = PANEL_ROLES
EVIDENCE_KINDS = {"text", "table", "figure", "numeric", "image"}


def no_duplicate_keys(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("duplicate JSON key: %s" % key)
        out[key] = value
    return out


def load_json(path):
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle, object_pairs_hook=no_duplicate_keys)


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


def positive_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0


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
            errors.append("canvas.width: must be a positive number")
        if not positive_number(canvas.get("height")):
            errors.append("canvas.height: must be a positive number")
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
    if len(reading_order) != len(panels) or set(reading_order) != set(panels):
        errors.append("reading_order: must cover every panel exactly once")
    if len(set(reading_order)) != len(reading_order):
        errors.append("reading_order: duplicate panel ID")
    for panel_id in reading_order:
        if panel_id not in panels:
            errors.append("reading_order: unknown panel " + repr(panel_id))
    positions = {panel_id: pos for pos, panel_id in enumerate(reading_order)}
    for panel_id, panel in panels.items():
        if panel_id in positions and panel.get("order") != positions[panel_id] + 1:
            errors.append("panels." + panel_id + ": order must equal its one-based reading_order position")
    if reading_order and reading_order[0] in panels and panels[reading_order[0]].get("role") != "question":
        errors.append("reading_order: first panel must have question role")
    if reading_order and reading_order[-1] in panels and panels[reading_order[-1]].get("role") != "conclusion":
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
        evidence_ids = claim.get("evidence_ids")
        if not isinstance(evidence_ids, list) or not evidence_ids:
            errors.append(path + ": evidence_ids must be a nonempty array")
            evidence_ids = []
        for evidence_id in evidence_ids:
            if evidence_id not in evidence:
                errors.append(path + ": unknown evidence_id " + repr(evidence_id))
        check_locators(claim, path, source_ids, errors)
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
        claim_ids = visual.get("claim_ids")
        if not isinstance(claim_ids, list) or not claim_ids:
            errors.append(path + ": claim_ids must be a nonempty array")
            claim_ids = []
        for claim_id in claim_ids:
            if claim_id not in claims:
                errors.append(path + ": unknown claim_id " + repr(claim_id))
            elif claims[claim_id].get("panel_id") != panel_id:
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
        explicit_id = mapping.get("id", mapping.get("mapping_id"))
        if "id" in mapping and "mapping_id" in mapping and mapping["id"] != mapping["mapping_id"]:
            errors.append(path + ": id and mapping_id must agree when both are present")
        if explicit_id is not None:
            if not isinstance(explicit_id, str) or not ID_RE.fullmatch(explicit_id):
                errors.append(path + ": id/mapping_id must match " + ID_RE.pattern)
            elif explicit_id in mapping_ids:
                errors.append(path + ": duplicate mapping id " + explicit_id)
            else:
                mapping_ids.add(explicit_id)
        visual_id = mapping.get("element_id")
        evidence_id = mapping.get("evidence_id")
        if visual_id not in visuals:
            errors.append(path + ": unknown element_id " + repr(visual_id))
        else:
            mappings_by_visual[visual_id].append(mapping)
        if evidence_id not in evidence:
            errors.append(path + ": unknown evidence_id " + repr(evidence_id))
        if visual_id in visuals and evidence_id in evidence:
            allowed_evidence = set()
            for claim_id in visuals[visual_id].get("claim_ids", []):
                if claim_id in claims:
                    allowed_evidence.update(claims[claim_id].get("evidence_ids", []))
            if evidence_id not in allowed_evidence:
                errors.append(path + ": evidence is not linked to a claim attached to this visual")
        for field in ("channel", "scale", "unit", "legend_label"):
            if not isinstance(mapping.get(field), str) or not mapping[field].strip():
                errors.append(path + ": " + field + " must be nonempty")
        for field in ("domain", "range"):
            if not isinstance(mapping.get(field), list) or not mapping[field]:
                errors.append(path + ": " + field + " must be a nonempty numeric or categorical array")
        check_locators(mapping, path, source_ids, errors)
        if visual_id in visuals and visuals[visual_id].get("visual_channel") != mapping.get("channel"):
            warnings.append(path + ": mapping channel differs from visual_elements.visual_channel")

    for visual_id, visual in visuals.items():
        encoding = visual.get("encoding")
        if encoding == "quantitative" and not mappings_by_visual[visual_id]:
            errors.append("visual_elements." + visual_id + ": quantitative visual requires a data mapping")
        if encoding == "schematic" and mappings_by_visual[visual_id]:
            errors.append("visual_elements." + visual_id + ": schematic visual must not have quantitative data mappings")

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
    errors, warnings = validate(data)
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
