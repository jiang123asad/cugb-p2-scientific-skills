#!/usr/bin/env python3
"""Automated design QA for renderer-produced biological pathway SVG.

Checks are deliberately conservative and geometric. Text widths are estimates,
not a font-engine measurement; a passing report never replaces visual inspection
of real final-size PNG/PDF exports or source-level scientific review.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET

from validate_ir import load_json, validate_document

REQUIRED = {"layer-compartments", "layer-membranes", "layer-entities", "layer-edges", "layer-labels", "layer-legend"}


def local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def floats(value: str | None) -> list[float]:
    try:
        return [float(v) for v in re.split(r"[\s,]+", (value or "").strip()) if v]
    except ValueError:
        return []


def text_box(element: ET.Element) -> tuple[float, float, float, float]:
    x, y = float(element.get("x", "0")), float(element.get("y", "0"))
    size = float(element.get("data-font-size", element.get("font-size", "16")))
    width = float(element.get("data-text-width", "0"))
    lines = max(1, int(element.get("data-line-count", "1")))
    anchor = element.get("text-anchor", "start")
    left = x-width/2 if anchor == "middle" else x-width if anchor == "end" else x
    return left, y-size, width, lines*size*1.25


def overlap(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> bool:
    return min(a[0]+a[2], b[0]+b[2])-max(a[0], b[0]) > 1 and min(a[1]+a[3], b[1]+b[3])-max(a[1], b[1]) > 1


def path_points(path: str) -> list[tuple[float, float]]:
    tokens = path.replace(",", " ").split()
    points = []
    index = 0
    while index < len(tokens):
        if tokens[index] in {"M", "L"}:
            if index+2 >= len(tokens):
                break
            try:
                points.append((float(tokens[index+1]), float(tokens[index+2])))
            except ValueError:
                pass
            index += 3
        else:
            index += 1
    return points


def segments(points: list[tuple[float, float]]):
    return list(zip(points, points[1:]))


def intersection(a: tuple[tuple[float, float], tuple[float, float]], b: tuple[tuple[float, float], tuple[float, float]]) -> tuple[float, float] | None:
    (x1, y1), (x2, y2) = a
    (x3, y3), (x4, y4) = b
    denominator = (x1-x2)*(y3-y4)-(y1-y2)*(x3-x4)
    if abs(denominator) < 1e-8:
        # Collinear overlaps are ambiguous unless they share only an endpoint.
        if abs((x2-x1)*(y3-y1)-(y2-y1)*(x3-x1)) < 1e-6:
            common = [p for p in a if any(abs(p[0]-q[0]) < .1 and abs(p[1]-q[1]) < .1 for q in b)]
            if len(common) == 1:
                return common[0]
        return None
    px = ((x1*y2-y1*x2)*(x3-x4)-(x1-x2)*(x3*y4-y3*x4))/denominator
    py = ((x1*y2-y1*x2)*(y3-y4)-(y1-y2)*(x3*y4-y3*x4))/denominator
    if min(x1, x2)-.1 <= px <= max(x1, x2)+.1 and min(y1, y2)-.1 <= py <= max(y1, y2)+.1 and min(x3, x4)-.1 <= px <= max(x3, x4)+.1 and min(y3, y4)-.1 <= py <= max(y3, y4)+.1:
        return px, py
    return None


def near_endpoint(point: tuple[float, float], points: list[tuple[float, float]]) -> bool:
    return any(math.hypot(point[0]-p[0], point[1]-p[1]) < 7 for p in points[:1]+points[-1:])


def segment_hits_box(segment: tuple[tuple[float, float], tuple[float, float]], box: tuple[float, float, float, float]) -> bool:
    (x1, y1), (x2, y2) = segment
    x, y, w, h = box
    if max(x1, x2) < x or min(x1, x2) > x+w or max(y1, y2) < y or min(y1, y2) > y+h:
        return False
    if x < x1 < x+w and y < y1 < y+h and x < x2 < x+w and y < y2 < y+h:
        return True
    edges = [((x, y), (x+w, y)), ((x+w, y), (x+w, y+h)), ((x+w, y+h), (x, y+h)), ((x, y+h), (x, y))]
    return any(intersection(segment, edge) is not None for edge in edges)


def on_boundary(point: tuple[float, float], box: tuple[float, float, float, float]) -> bool:
    x, y, w, h = box
    return x-.2 <= point[0] <= x+w+.2 and y-.2 <= point[1] <= y+h+.2 and min(abs(point[0]-x), abs(point[0]-x-w), abs(point[1]-y), abs(point[1]-y-h)) < .25


def effective_scale(root: ET.Element, view: list[float]) -> float:
    width = root.get("width", str(view[2]))
    match = re.match(r"^([0-9.]+)(mm|cm|in|pt|px)?$", width.strip())
    if not match:
        return 1.0
    value = float(match.group(1))
    unit = match.group(2) or "px"
    pixels = value*{"px": 1, "in": 96, "mm": 96/25.4, "cm": 96/2.54, "pt": 96/72}[unit]
    return pixels/view[2]


def qa_document(ir: dict, svg_path: Path) -> dict:
    issues: list[dict] = []
    checks: list[dict] = []

    def fail(code: str, message: str) -> None:
        issues.append({"severity": "error", "code": code, "message": message})

    ir_errors = validate_document(ir, strict=True)
    for error in ir_errors:
        fail("ir", error)
    try:
        root = ET.parse(svg_path).getroot()
    except (OSError, ET.ParseError) as exc:
        return {"status": "fail", "issues": [{"severity": "error", "code": "svg", "message": str(exc)}], "checks": [], "limitations": ["Could not parse SVG."]}
    by_id = {e.get("id"): e for e in root.iter() if e.get("id")}
    view = floats(root.get("viewBox"))
    if len(view) != 4:
        fail("canvas", "invalid viewBox")
        view = [0, 0, 1, 1]
    for layer in sorted(REQUIRED):
        if layer not in by_id:
            fail("layer", "missing "+layer)
    texts = [e for e in root.iter() if local(e.tag) == "text" and "".join(e.itertext()).strip()]
    text_boxes = []
    scale = effective_scale(root, view)
    for text in texts:
        try:
            box = text_box(text)
        except (ValueError, TypeError):
            fail("text", "text has invalid layout metadata: "+str(text.get("id")))
            continue
        text_boxes.append((text, box))
        size = float(text.get("data-font-size", text.get("font-size", "16")))
        if size*scale < 9:
            fail("legibility", "final-size text below 9 CSS px: "+"".join(text.itertext())[:60])
        if box[0] < view[0]-1 or box[1] < view[1]-1 or box[0]+box[2] > view[0]+view[2]+1 or box[1]+box[3] > view[1]+view[3]+1:
            fail("clipping", "text clipped by canvas: "+"".join(text.itertext())[:60])
    for index, (first, a) in enumerate(text_boxes):
        for second, b in text_boxes[index+1:]:
            if overlap(a, b):
                fail("text-collision", "text collision: "+"".join(first.itertext())[:35]+" / "+"".join(second.itertext())[:35])
    checks.append({"check": "final-size-legibility-and-collisions", "text_elements": len(text_boxes), "final_scale": scale})

    entity_boxes = {}
    for entity in ir.get("entities", []):
        group = by_id.get("entity-"+entity["id"])
        if group is None:
            fail("entity", "missing entity-"+entity["id"])
            continue
        box = tuple(floats(group.get("data-bbox")))
        if len(box) != 4:
            fail("geometry", "missing data-bbox on entity-"+entity["id"])
            continue
        entity_boxes[entity["id"]] = box
        x, y, w, h = box
        if x < 0 or y < 0 or x+w > view[2]+1 or y+h > view[3]+1:
            fail("clipping", "entity outside canvas: "+entity["id"])
        labels = [t for t, _ in text_boxes if t in list(group.iter()) and entity["label"] in "".join(t.itertext())]
        if not labels:
            fail("editable-text", "entity label missing: "+entity["id"])
        for mapped in ir.get("visual_mappings", []):
            if entity["id"] in mapped.get("target_ids", []) and mapped["id"] not in group.get("data-encoding-ids", "").split():
                fail("legend-data", "entity mapping absent: "+entity["id"]+"/"+mapped["id"])
    for location in ir.get("locations", []):
        entity_box = entity_boxes.get(location["entity_id"])
        target_box = entity_boxes.get(location["location_id"])
        if not entity_box or not target_box:
            continue
        ex, ey, ew, eh = entity_box
        tx, ty, tw, th = target_box
        if location["relation"] in {"within", "extracellular_side", "cytosolic_side", "nuclear_side"}:
            if not (tx <= ex+ew/2 <= tx+tw and ty <= ey+eh/2 <= ty+th):
                fail("compartment", location["entity_id"]+" is not inside declared "+location["location_id"])
        if location["relation"] == "integral_membrane":
            membrane_y = ty+th/2
            if not (ey < membrane_y < ey+eh and min(ex+ew, tx+tw) > max(ex, tx)):
                fail("integral-receptor", location["entity_id"]+" does not geometrically span declared membrane")
    checks.append({"check": "compartments-membranes-and-source-bound-entities", "entities": len(entity_boxes)})

    routes = {}
    ordinary = {entity_id: box for entity_id, box in entity_boxes.items() if next((x for x in ir["entities"] if x["id"] == entity_id), {}).get("kind") not in {"compartment", "membrane"}}
    for edge in ir.get("edges", []):
        group = by_id.get("edge-"+edge["id"])
        if group is None:
            fail("edge", "missing edge-"+edge["id"])
            continue
        paths = [e for e in group.iter() if local(e.tag) in {"path", "polyline", "line"}]
        if not paths:
            fail("edge", "no connector on "+edge["id"])
            continue
        points = path_points(paths[0].get("d", ""))
        routes[edge["id"]] = points
        if len(points) < 2:
            fail("route", "cannot parse connector route on "+edge["id"])
            continue
        if any(x < view[0]-1 or y < view[1]-1 or x > view[0]+view[2]+1 or y > view[1]+view[3]+1 for x, y in points):
            fail("clipping", "connector route leaves canvas: "+edge["id"])
        for key, expected in (("data-source-point", points[0]), ("data-target-point", points[-1])):
            actual = floats(group.get(key))
            if len(actual) != 2 or math.hypot(actual[0]-expected[0], actual[1]-expected[1]) > .2:
                fail("endpoint", key+" does not match route on "+edge["id"])
        semantic_source = edge["target"] if edge.get("direction") == "target_to_source" else edge["source"]
        semantic_target = edge["source"] if edge.get("direction") == "target_to_source" else edge["target"]
        if semantic_source in entity_boxes and not on_boundary(points[0], entity_boxes[semantic_source]):
            fail("endpoint", "route does not start on semantic source boundary: "+edge["id"])
        if semantic_target in entity_boxes and not on_boundary(points[-1], entity_boxes[semantic_target]):
            fail("endpoint", "route does not end on semantic target boundary: "+edge["id"])
        if not group.get("data-non-color-cue"):
            fail("non-color", "missing redundant non-color cue on "+edge["id"])
        if edge["id"] in {loop["edge_ids"][-1] for loop in ir["topology"]["feedback_loops"]} and not group.get("data-feedback-ids"):
            fail("feedback", "closing feedback route lacks loop identity on "+edge["id"])
        for other_id, box in ordinary.items():
            if other_id not in {edge["source"], edge["target"]} and any(segment_hits_box(segment, box) for segment in segments(points)):
                fail("route-node-collision", edge["id"]+" crosses unrelated entity "+other_id)
        if edge["kind"] == "transport":
            membranes = [(e, entity_boxes.get(e["id"])) for e in ir["entities"] if e["kind"] == "membrane"]
            crossed = False
            for membrane, box in membranes:
                if not box:
                    continue
                y = box[1]+box[3]/2
                for (x1, y1), (x2, y2) in segments(points):
                    if min(y1, y2) <= y <= max(y1, y2) and abs(y2-y1) > 1e-8:
                        x = x1+(x2-x1)*(y-y1)/(y2-y1)
                        if box[0] <= x <= box[0]+box[2]:
                            crossed = True
            if not crossed:
                fail("transport", edge["id"]+" does not cross a declared membrane geometry")
    route_items = list(routes.items())
    for index, (first_id, first) in enumerate(route_items):
        for second_id, second in route_items[index+1:]:
            for a in segments(first):
                for b in segments(second):
                    point = intersection(a, b)
                    if point and not near_endpoint(point, first) and not near_endpoint(point, second):
                        fail("crossing-ambiguity", "unresolved connector crossing: "+first_id+" / "+second_id)
    checks.append({"check": "connector-endpoints-crossings-feedback-and-transport", "edges": len(routes)})

    for mapping in ir.get("visual_mappings", []):
        for item in mapping.get("legend_items", []):
            group = by_id.get("legend-item-"+item["id"])
            if group is None or item["label"] not in " ".join("".join(t.itertext()) for t in group.iter() if local(t.tag) == "text"):
                fail("legend-data", "legend label mismatch: "+item["id"])
        if mapping.get("channel") in {"stroke", "fill"}:
            for target in mapping.get("target_ids", []):
                group = by_id.get(("entity-" if mapping["target_type"] == "entity" else "edge-")+target)
                if group is not None and not group.get("data-non-color-cue"):
                    fail("non-color", "color-only encoding on "+target)
    checks.append({"check": "semantic-color-and-legend-data-consistency", "mappings": len(ir.get("visual_mappings", []))})
    return {"status": "fail" if issues else "pass", "issues": issues, "checks": checks,
            "limitations": ["Text geometry is a deterministic estimate, not font-engine shaping.", "No automated check proves biological correctness or full SBGN compliance.", "Actual final-size PNG/PDF still requires visual inspection."]}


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
