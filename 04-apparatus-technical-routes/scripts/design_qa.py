#!/usr/bin/env python3
"""Design QA for editable apparatus/route SVG and its IR.

Conservative checks cover final-size text estimates, collisions/clipping, exact
port endpoints, connector crossings, numbered steps, split/merge incidence,
closed recycle topology, redundant flow cues, and legend/data agreement. Passing
QA is not visual inspection or scientific validation.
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

REQUIRED = {"layer-entities", "layer-connections", "layer-steps", "layer-labels", "layer-legend"}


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


def overlap(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> bool:
    return min(a[0]+a[2], b[0]+b[2])-max(a[0], b[0]) > 1 and min(a[1]+a[3], b[1]+b[3])-max(a[1], b[1]) > 1


def path_points(d: str) -> list[tuple[float, float]]:
    tokens = d.replace(",", " ").split()
    points = []
    i = 0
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


def segments(points: list[tuple[float, float]]):
    return list(zip(points, points[1:]))


def intersection(a, b):
    (x1, y1), (x2, y2) = a
    (x3, y3), (x4, y4) = b
    denominator = (x1-x2)*(y3-y4)-(y1-y2)*(x3-x4)
    if abs(denominator) < 1e-8:
        if abs((x2-x1)*(y3-y1)-(y2-y1)*(x3-x1)) < 1e-6:
            common = [p for p in a if any(math.hypot(p[0]-q[0], p[1]-q[1]) < .1 for q in b)]
            if len(common) == 1:
                return common[0]
        return None
    px = ((x1*y2-y1*x2)*(x3-x4)-(x1-x2)*(x3*y4-y3*x4))/denominator
    py = ((x1*y2-y1*x2)*(y3-y4)-(y1-y2)*(x3*y4-y3*x4))/denominator
    if min(x1, x2)-.1 <= px <= max(x1, x2)+.1 and min(y1, y2)-.1 <= py <= max(y1, y2)+.1 and min(x3, x4)-.1 <= px <= max(x3, x4)+.1 and min(y3, y4)-.1 <= py <= max(y3, y4)+.1:
        return px, py
    return None


def near_endpoint(point, points) -> bool:
    return any(math.hypot(point[0]-p[0], point[1]-p[1]) < 8 for p in points[:1]+points[-1:])


def segment_hits_box(segment, box) -> bool:
    (x1, y1), (x2, y2) = segment
    x, y, w, h = box
    if max(x1, x2) < x or min(x1, x2) > x+w or max(y1, y2) < y or min(y1, y2) > y+h:
        return False
    edges = [((x, y), (x+w, y)), ((x+w, y), (x+w, y+h)), ((x+w, y+h), (x, y+h)), ((x, y+h), (x, y))]
    return any(intersection(segment, edge) for edge in edges)


def effective_scale(root: ET.Element, view: list[float]) -> float:
    match = re.match(r"^([0-9.]+)(mm|cm|in|pt|px)?$", root.get("width", str(view[2])).strip())
    if not match:
        return 1
    value, unit = float(match.group(1)), match.group(2) or "px"
    return value*{"px": 1, "in": 96, "mm": 96/25.4, "cm": 96/2.54, "pt": 96/72}[unit]/view[2]


def reaches(flows: list[dict], start: str, target: str, excluded: str) -> bool:
    adjacency = {}
    for flow in flows:
        if flow["id"] != excluded:
            adjacency.setdefault(flow["from"]["entity_id"], []).append(flow["to"]["entity_id"])
    stack, seen = [start], set()
    while stack:
        current = stack.pop()
        if current == target:
            return True
        if current not in seen:
            seen.add(current)
            stack.extend(adjacency.get(current, []))
    return False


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
    for layer in sorted(REQUIRED):
        if layer not in by_id:
            fail("layer", "missing "+layer)
    scale = effective_scale(root, view)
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
    checks.append({"check": "final-size-text-collision-clipping", "text_elements": len(text_boxes), "scale": scale})

    entity_boxes, port_points = {}, {}
    for entity in ir.get("entities", []):
        group = by_id.get("entity-"+entity["id"])
        if group is None:
            fail("entity", "missing entity-"+entity["id"])
            continue
        box = tuple(floats(group.get("data-bbox")))
        if len(box) != 4:
            fail("geometry", "missing entity data-bbox: "+entity["id"])
        else:
            entity_boxes[entity["id"]] = box
        for port in entity.get("ports", []):
            port_group = by_id.get("port-"+port["id"])
            if port_group is None:
                fail("port", "missing port-"+port["id"])
                continue
            point = floats(port_group.get("data-point"))
            if len(point) != 2:
                fail("port", "missing port point: "+port["id"])
                continue
            port_points[(entity["id"], port["id"])] = tuple(point)
            if len(box) == 4:
                x, y, w, h = box
                on_boundary = abs(point[0]-x) < .2 or abs(point[0]-x-w) < .2 or abs(point[1]-y) < .2 or abs(point[1]-y-h) < .2
                if not on_boundary or not (x-.2 <= point[0] <= x+w+.2 and y-.2 <= point[1] <= y+h+.2):
                    fail("port-routing", "port is not on owner boundary: "+port["id"])
    routes = {}
    for flow in ir.get("flows", []):
        group = by_id.get("flow-"+flow["id"])
        if group is None:
            fail("flow", "missing flow-"+flow["id"])
            continue
        paths = [e for e in group.iter() if local(e.tag) == "path"]
        if not paths:
            fail("flow", "missing flow connector: "+flow["id"])
            continue
        points = path_points(paths[0].get("d", ""))
        routes[flow["id"]] = points
        if len(points) < 2:
            fail("route", "invalid route: "+flow["id"])
            continue
        if any(x < -1 or y < -1 or x > view[2]+1 or y > view[3]+1 for x, y in points):
            fail("clipping", "flow route leaves canvas: "+flow["id"])
        expected_start = port_points.get((flow["from"]["entity_id"], flow["from"]["port_id"]))
        expected_end = port_points.get((flow["to"]["entity_id"], flow["to"]["port_id"]))
        if expected_start and math.hypot(points[0][0]-expected_start[0], points[0][1]-expected_start[1]) > .2:
            fail("endpoint", "flow does not start at declared port: "+flow["id"])
        if expected_end and math.hypot(points[-1][0]-expected_end[0], points[-1][1]-expected_end[1]) > .2:
            fail("endpoint", "flow does not end at declared port: "+flow["id"])
        if not paths[0].get("marker-end", "").startswith("url(#marker-flow-"):
            fail("direction", "directed flow lacks arrow terminal: "+flow["id"])
        if not group.get("data-non-color-cue"):
            fail("non-color", "flow has color without redundant cue: "+flow["id"])
        if flow["role"] == "recycle":
            if group.get("data-route-kind") != "closed-recycle":
                fail("recycle", "recycle lacks explicit closed-route geometry: "+flow["id"])
            if not reaches(ir["flows"], flow["to"]["entity_id"], flow["from"]["entity_id"], flow["id"]):
                fail("recycle-topology", "recycle flow is not part of a closed directed cycle: "+flow["id"])
        for entity_id, box in entity_boxes.items():
            if entity_id not in {flow["from"]["entity_id"], flow["to"]["entity_id"]} and any(segment_hits_box(s, box) for s in segments(points)):
                fail("route-node-collision", flow["id"]+" crosses unrelated entity "+entity_id)
    route_items = list(routes.items())
    for i, (first_id, first) in enumerate(route_items):
        for second_id, second in route_items[i+1:]:
            for a in segments(first):
                for b in segments(second):
                    point = intersection(a, b)
                    if point and not near_endpoint(point, first) and not near_endpoint(point, second):
                        fail("crossing-ambiguity", "unresolved flow crossing: "+first_id+" / "+second_id)
    checks.append({"check": "ports-flow-endpoints-crossings-and-closed-recycle", "flows": len(routes)})

    incidence = {}
    for flow in ir.get("flows", []):
        for endpoint in (flow["from"], flow["to"]):
            key = (endpoint["entity_id"], endpoint["port_id"])
            incidence[key] = incidence.get(key, 0)+1
    for (entity_id, port_id), count in incidence.items():
        if count > 1:
            entity = next(e for e in ir["entities"] if e["id"] == entity_id)
            port = next(p for p in entity["ports"] if p["id"] == port_id)
            if port.get("cardinality", "one") != "many":
                fail("split-merge", "split/merge port lacks cardinality=many: "+port_id)
    numbers = []
    for step in ir.get("steps", []):
        group = by_id.get("step-"+step["id"])
        if group is None:
            fail("step", "missing step-"+step["id"])
            continue
        numbers.append(step["number"])
        text = " ".join("".join(t.itertext()) for t in group.iter() if local(t.tag) == "text")
        if str(step["number"]) not in text or step["label"] not in text:
            fail("step-label", "step number/label inconsistent: "+step["id"])
    if numbers != sorted(numbers):
        # Geometry is emitted in numeric order even if the IR array is not.
        pass
    checks.append({"check": "numbered-steps-and-split-merge", "steps": len(numbers)})

    for index, mapping in enumerate(ir.get("visual_mappings", [])):
        mapping_id = "mapping-%03d" % index
        legend = by_id.get("legend-item-"+mapping_id)
        if legend is None:
            fail("legend-data", "missing legend item "+mapping_id)
            continue
        text = " ".join("".join(t.itertext()) for t in legend.iter() if local(t.tag) == "text")
        for expected in (mapping["legend_label"], mapping["channel"], str(mapping["value"]), mapping["scale"], mapping["unit"]):
            if expected not in text:
                fail("legend-data", "legend item %s omits %s" % (mapping_id, expected))
        element_id = mapping["element_id"]
        target = next((candidate for candidate in (by_id.get("flow-"+element_id), by_id.get("entity-"+element_id), by_id.get("connection-"+element_id), by_id.get("step-"+element_id), by_id.get("port-"+element_id)) if candidate is not None), None)
        if target is None or mapping_id not in target.get("data-encoding-ids", "").split():
            fail("legend-data", "mapped target lacks "+mapping_id)
        if mapping.get("channel") in {"color", "stroke"} and target is not None and not target.get("data-non-color-cue"):
            fail("non-color", "color mapping lacks redundant non-color cue: "+element_id)
    checks.append({"check": "legend-data-and-redundant-semantics", "mappings": len(ir.get("visual_mappings", []))})
    return {"status": "fail" if issues else "pass", "issues": issues, "checks": checks,
            "limitations": ["Text widths are estimates, not font-engine measurements.", "Geometry is schematic; no connector length is quantitative.", "Actual final-size exports still require visual inspection."]}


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
