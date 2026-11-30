#!/usr/bin/env python3
"""Design QA for one-page graphical abstracts produced from the documented IR.

Checks include final-size legibility estimates, collisions/clipping, unique visual
reading order, dominant result geometry, claim/evidence links, schematic versus
quantitative separation, redundant cues, and legend/data consistency. They do not
replace scientific review or visual inspection of real final-size exports.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET

from validate_ir import load_json, validate

REQUIRED = {"layer-panels", "layer-arrows", "layer-labels", "layer-legend"}


def local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def floats(value: str | None) -> list[float]:
    try:
        return [float(v) for v in re.split(r"[\s,]+", (value or "").strip()) if v]
    except ValueError:
        return []


def text_box(text: ET.Element) -> tuple[float, float, float, float]:
    x, y = float(text.get("x", "0")), float(text.get("y", "0"))
    size = float(text.get("data-font-size", text.get("font-size", "15")))
    width = float(text.get("data-text-width", "0"))
    lines = max(1, int(text.get("data-line-count", "1")))
    anchor = text.get("text-anchor", "start")
    left = x-width/2 if anchor == "middle" else x-width if anchor == "end" else x
    return left, y-size, width, lines*size*1.25


def overlap(a, b) -> bool:
    return min(a[0]+a[2], b[0]+b[2])-max(a[0], b[0]) > 1 and min(a[1]+a[3], b[1]+b[3])-max(a[1], b[1]) > 1


def path_points(d: str) -> list[tuple[float, float]]:
    tokens = d.replace(",", " ").split()
    points, i = [], 0
    while i < len(tokens):
        if tokens[i] in {"M", "L"} and i+2 < len(tokens):
            try:
                points.append((float(tokens[i+1]), float(tokens[i+2])))
            except ValueError:
                pass
            i += 3
        else:
            i += 1
    return points


def effective_scale(root: ET.Element, width: float) -> float:
    match = re.match(r"^([0-9.]+)(mm|cm|in|pt|px)?$", root.get("width", str(width)).strip())
    if not match:
        return 1
    value, unit = float(match.group(1)), match.group(2) or "px"
    return value*{"px": 1, "in": 96, "mm": 96/25.4, "cm": 96/2.54, "pt": 96/72}[unit]/width


def on_boundary(point, box) -> bool:
    x, y, w, h = box
    return x-.2 <= point[0] <= x+w+.2 and y-.2 <= point[1] <= y+h+.2 and min(abs(point[0]-x), abs(point[0]-x-w), abs(point[1]-y), abs(point[1]-y-h)) < .2


def qa_document(ir: dict, svg_path: Path) -> dict:
    issues, checks = [], []

    def fail(code: str, message: str) -> None:
        issues.append({"severity": "error", "code": code, "message": message})

    errors, warnings = validate(ir)
    for error in errors+warnings:
        fail("ir", error)
    try:
        root = ET.parse(svg_path).getroot()
    except (OSError, ET.ParseError) as exc:
        return {"status": "fail", "issues": [{"severity": "error", "code": "svg", "message": str(exc)}], "checks": []}
    by_id = {e.get("id"): e for e in root.iter() if e.get("id")}
    view = floats(root.get("viewBox"))
    if len(view) != 4:
        view = [0, 0, 1, 1]
        fail("canvas", "invalid viewBox")
    if ir.get("canvas", {}).get("page_count") != 1 or root.get("data-page-count") != "1":
        fail("one-page", "IR and SVG must both declare exactly one page")
    for layer in sorted(REQUIRED):
        if layer not in by_id:
            fail("layer", "missing "+layer)
    scale = effective_scale(root, view[2])
    text_boxes = []
    for text in [e for e in root.iter() if local(e.tag) == "text" and "".join(e.itertext()).strip()]:
        try:
            box = text_box(text)
        except (ValueError, TypeError):
            fail("text", "invalid text geometry metadata")
            continue
        text_boxes.append((text, box))
        size = float(text.get("data-font-size", text.get("font-size", "15")))
        if size*scale < 9:
            fail("legibility", "final-size text below 9 CSS px: "+"".join(text.itertext())[:60])
        if box[0] < -1 or box[1] < -1 or box[0]+box[2] > view[2]+1 or box[1]+box[3] > view[3]+1:
            fail("clipping", "text clipped: "+"".join(text.itertext())[:60])
    for i, (first, a) in enumerate(text_boxes):
        for second, b in text_boxes[i+1:]:
            if overlap(a, b):
                fail("text-collision", "text collision: "+"".join(first.itertext())[:35]+" / "+"".join(second.itertext())[:35])
    checks.append({"check": "final-size-legibility-collision-clipping", "text_elements": len(text_boxes), "scale": scale})

    panels = {p["id"]: p for p in ir.get("panels", [])}
    panel_boxes = {}
    for panel_id, panel in panels.items():
        group = by_id.get("panel-"+panel_id)
        if group is None:
            fail("panel", "missing panel-"+panel_id)
            continue
        box = tuple(floats(group.get("data-bbox")))
        if len(box) != 4:
            fail("panel-geometry", "missing data-bbox on "+panel_id)
            continue
        panel_boxes[panel_id] = box
        x, y, w, h = box
        if x < -1 or y < -1 or x+w > view[2]+1 or y+h > view[3]+1:
            fail("clipping", "panel leaves one-page canvas: "+panel_id)
        if group.get("data-order") != str(panel["order"]):
            fail("reading-order", "panel order attribute mismatch: "+panel_id)
        order_text = by_id.get("order-"+panel_id)
        if order_text is None or "".join(order_text.itertext()).strip() != str(panel["order"]):
            fail("reading-order", "visible unique panel number mismatch: "+panel_id)
    result_areas = [box[2]*box[3] for pid, box in panel_boxes.items() if panels[pid]["role"] == "result"]
    other_areas = [box[2]*box[3] for pid, box in panel_boxes.items() if panels[pid]["role"] != "result"]
    if not result_areas or not other_areas or max(result_areas) <= max(other_areas)*1.15:
        fail("dominant-result", "largest result panel must exceed every non-result panel area by at least 15%")
    checks.append({"check": "dominant-result-panel", "result_areas": result_areas, "other_areas": other_areas})

    expected_pairs = list(zip(ir.get("reading_order", []), ir.get("reading_order", [])[1:]))
    actual_pairs = []
    for index, pair in enumerate(expected_pairs):
        group = by_id.get("reading-arrow-%02d" % index)
        if group is None:
            fail("reading-order", "missing reading-arrow-%02d" % index)
            continue
        actual = (group.get("data-from-panel"), group.get("data-to-panel"))
        actual_pairs.append(actual)
        if actual != pair:
            fail("reading-order", "reading arrow does not follow IR: "+str(actual))
        paths = [e for e in group.iter() if local(e.tag) == "path"]
        if not paths:
            fail("reading-order", "reading arrow lacks path")
            continue
        points = path_points(paths[0].get("d", ""))
        if len(points) >= 2 and pair[0] in panel_boxes and pair[1] in panel_boxes:
            if not on_boundary(points[0], panel_boxes[pair[0]]) or not on_boundary(points[-1], panel_boxes[pair[1]]):
                fail("connector-endpoint", "reading arrow endpoint not on panel boundary")
    checks.append({"check": "unique-reading-order-and-connectors", "pairs": actual_pairs})

    evidence = {e["id"]: e for e in ir.get("evidence", [])}
    claims = {c["id"]: c for c in ir.get("claims", [])}
    for claim_id, claim in claims.items():
        group = by_id.get("claim-"+claim_id)
        if group is None:
            fail("claim-evidence", "missing claim-"+claim_id)
            continue
        if set(group.get("data-evidence-ids", "").split()) != set(claim["evidence_ids"]):
            fail("claim-evidence", "claim evidence IDs differ: "+claim_id)
        text = " ".join(" ".join(t.itertext()) for t in group.iter() if local(t.tag) == "text")
        text = " ".join(text.split())
        if group.get("data-claim-text") != claim["text"] or any(eid not in text for eid in claim["evidence_ids"]):
            fail("claim-evidence", "visible claim/evidence link incomplete: "+claim_id)
    mappings_by_visual = {}
    for index, mapping in enumerate(ir.get("data_mappings", [])):
        mappings_by_visual.setdefault(mapping["element_id"], []).append((index, mapping))
    for visual in ir.get("visual_elements", []):
        group = by_id.get("visual-"+visual["id"])
        if group is None:
            fail("visual", "missing visual-"+visual["id"])
            continue
        if group.get("data-encoding") != visual["encoding"] or not group.get("data-non-color-cue"):
            fail("semantic-cue", "encoding/non-color cue missing: "+visual["id"])
        visual_box = tuple(floats(group.get("data-bbox")))
        panel_box = panel_boxes.get(visual["panel_id"])
        if len(visual_box) != 4:
            fail("clipping", "visual lacks data-bbox: "+visual["id"])
        elif panel_box:
            vx, vy, vw, vh = visual_box
            px, py, pw, ph = panel_box
            if vx < px-1 or vy < py-1 or vx+vw > px+pw+1 or vy+vh > py+ph+1:
                fail("clipping", "visual leaves its claim panel: "+visual["id"])
        mappings = mappings_by_visual.get(visual["id"], [])
        if visual["encoding"] == "schematic":
            text = " ".join("".join(t.itertext()) for t in group.iter() if local(t.tag) == "text")
            if mappings or "SCHEMATIC" not in text or "not to scale" not in text:
                fail("schematic-separation", "schematic has data mapping or lacks explicit not-to-scale label: "+visual["id"])
        else:
            if not mappings:
                fail("quantitative", "quantitative visual lacks mappings: "+visual["id"])
            legend = by_id.get("legend-item-"+visual.get("legend_id", ""))
            if legend is None:
                fail("legend-data", "quantitative legend missing: "+visual["id"])
            for index, mapping in mappings:
                mgroup = by_id.get("data-mapping-%03d" % index)
                if mgroup is None or mgroup not in list(group.iter()):
                    fail("legend-data", "mapping not attached to visual: "+visual["id"])
                    continue
                record = evidence[mapping["evidence_id"]]
                value = record.get("value")
                if "value" not in record:
                    fail("legend-data", "evidence lacks value: "+record["id"])
                if record.get("unit") is not None and record.get("unit") != mapping["unit"]:
                    fail("legend-data", "evidence and mapping units differ: "+record["id"])
                domain = mapping["domain"]
                if isinstance(value, (int, float)) and not isinstance(value, bool) and len(domain) == 2 and all(isinstance(v, (int, float)) for v in domain) and not domain[0] <= value <= domain[1]:
                    fail("legend-data", "numeric value outside domain: "+record["id"])
                visible = " ".join("".join(t.itertext()) for t in mgroup.iter() if local(t.tag) == "text")
                if str(value) not in visible or mapping["unit"] not in visible:
                    fail("legend-data", "visible quantitative value/unit missing: "+visual["id"])
                if legend is not None:
                    legend_text = " ".join("".join(t.itertext()) for t in legend.iter() if local(t.tag) == "text")
                    for expected in (mapping["legend_label"], mapping["scale"], mapping["unit"], str(mapping["domain"]), str(mapping["range"])):
                        if expected not in legend_text:
                            fail("legend-data", "legend omits scale/data semantics for "+visual["id"])
    checks.append({"check": "claim-evidence-schematic-quantitative-and-legend-data", "claims": len(claims), "visuals": len(ir.get("visual_elements", []))})
    return {"status": "fail" if issues else "pass", "issues": issues, "checks": checks,
            "limitations": ["Text widths are estimates, not font-engine shaping.", "Dominance and reading order are geometric heuristics.", "Actual final-size PNG/PDF still requires visual inspection and source claim review."]}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("svg", type=Path)
    parser.add_argument("--ir", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    try:
        report = qa_document(load_json(args.ir), args.svg)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print("INPUT ERROR: "+str(exc), file=sys.stderr)
        return 2
    payload = json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False)+"\n"
    if args.output:
        args.output.write_text(payload, encoding="utf-8")
    print(payload, end="")
    return 1 if report["status"] == "fail" else 0


if __name__ == "__main__":
    sys.exit(main())
