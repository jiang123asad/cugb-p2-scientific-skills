#!/usr/bin/env python3
"""Deterministically build a layered editable pathway SVG from the documented IR.

Only Python's standard library is required for SVG construction and design QA.
PNG/PDF exports are attempted only with a discovered CairoSVG, Inkscape, or
rsvg-convert renderer. Missing renderers are reported; placeholder bytes are never
written. This builder does not create or update the case-specific result.json.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import importlib
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import xml.etree.ElementTree as ET

from validate_ir import load_json, nonempty_string, validate_document

SVG = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG)
INK = "#1f2937"
MUTED = "#64748b"
FILLS = {
    "gene": "#dbeafe", "transcript": "#e0e7ff", "protein": "#bfdbfe",
    "protein_family": "#c7d2fe", "protein_complex": "#ddd6fe",
    "receptor": "#fecaca", "small_molecule": "#fef3c7",
    "metabolite": "#fde68a", "ion": "#cffafe", "lipid": "#fed7aa",
    "carbohydrate": "#d9f99d", "cell_type": "#e2e8f0",
    "cellular_structure": "#e2e8f0", "other": "#e5e7eb",
}
DIRECTED = {"activation", "inhibition", "modification", "transport", "conversion", "recruitment"}


def q(name: str) -> str:
    return "{%s}%s" % (SVG, name)


def node(parent: ET.Element, name: str, **attrs: object) -> ET.Element:
    clean = {key.rstrip("_").replace("_", "-"): str(value) for key, value in attrs.items() if value is not None}
    return ET.SubElement(parent, q(name), clean)


def fmt(value: float) -> str:
    if abs(value - round(value)) < 1e-8:
        return str(int(round(value)))
    return ("%.3f" % value).rstrip("0").rstrip(".")


def sources(item: dict) -> str:
    return " ".join(sorted({r["source_id"] for r in item.get("evidence", []) if isinstance(r, dict) and r.get("source_id")}))


def add_text(parent: ET.Element, x: float, y: float, text: str, *, size: float = 16,
             width: float | None = None, anchor: str = "start", css: str = "label",
             ident: str | None = None) -> ET.Element:
    # Width is an explicit deterministic estimate used again by design_qa.py.
    lines = []
    for raw_line in str(text).splitlines() or [""]:
        if width:
            columns = max(4, int(width / (size * 0.58)))
            lines.extend(textwrap.wrap(raw_line, columns, break_long_words=True, break_on_hyphens=False) or [""])
        else:
            lines.append(raw_line)
    attrs = {"x": fmt(x), "y": fmt(y), "font-size": fmt(size), "text-anchor": anchor,
             "class": css, "data-font-size": fmt(size),
             "data-text-width": fmt(max([len(line) for line in lines] or [0]) * size * 0.58),
             "data-line-count": str(len(lines))}
    if ident:
        attrs["id"] = ident
    element = node(parent, "text", **attrs)
    for index, line in enumerate(lines):
        span = node(element, "tspan", x=fmt(x), dy=fmt(0 if index == 0 else size * 1.25))
        span.text = line
    return element


def canvas(ir: dict) -> tuple[float, float, str, str, str]:
    supplied = ir.get("canvas") or {}
    view = supplied.get("viewBox", "0 0 1000 650")
    parts = view.replace(",", " ").split()
    if len(parts) != 4:
        raise ValueError("canvas.viewBox must contain four numbers")
    values = [float(v) for v in parts]
    if values[:2] != [0.0, 0.0] or values[2] <= 0 or values[3] <= 0:
        raise ValueError("renderer requires viewBox '0 0 WIDTH HEIGHT' with positive dimensions")
    w, h = values[2], values[3]
    return w, h, supplied.get("width", fmt(w)), supplied.get("height", fmt(h)), view


def mapping_index(ir: dict) -> tuple[dict[str, list[str]], dict[str, list[dict]]]:
    ids: dict[str, list[str]] = {}
    visuals: dict[str, list[dict]] = {}
    for mapping in ir.get("visual_mappings", []):
        by_value = {_json_key(item.get("value")): item for item in mapping.get("legend_items", [])}
        for datum in mapping.get("data", []):
            target = datum.get("target_id")
            ids.setdefault(target, []).append(mapping["id"])
            item = by_value.get(_json_key(datum.get("value")), {})
            visuals.setdefault(target, []).append({
                "channel": mapping.get("channel"), "visual": item.get("visual", {}),
                "scale": mapping.get("scale", {}), "value": datum.get("value"),
            })
    return ids, visuals


def _json_key(value: object) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


def visual_attributes(records: list[dict], base: dict[str, object]) -> dict[str, object]:
    result = dict(base)
    for record in records:
        for key, value in record.get("visual", {}).items():
            attr = {"stroke_width": "stroke-width", "dash": "stroke-dasharray",
                    "marker_end": None, "marker_start": None,
                    "data-marker-shape": None}.get(key, key)
            if attr and (not isinstance(value, (dict, list))):
                if attr == "stroke-dasharray" and isinstance(value, str) and not re.search(r"[\d, ]", value):
                    value = {"dashed": "8 5", "dotted": "2 4", "dashdot": "8 4 2 4"}.get(value, value)
                result[attr] = value
    return result


def shape(parent: ET.Element, kind: str, box: tuple[float, float, float, float], attrs: dict[str, object]) -> None:
    x, y, w, h = box
    if kind in {"protein", "protein_family", "lipid", "cell_type"}:
        node(parent, "ellipse", cx=fmt(x+w/2), cy=fmt(y+h/2), rx=fmt(w/2), ry=fmt(h/2), **attrs)
        if kind == "protein_family":
            node(parent, "ellipse", cx=fmt(x+w/2), cy=fmt(y+h/2), rx=fmt(max(1, w/2-5)), ry=fmt(max(1, h/2-5)), fill="none", stroke=attrs.get("stroke", INK), stroke_width="1.5")
    elif kind in {"ion", "other"}:
        node(parent, "circle", cx=fmt(x+w/2), cy=fmt(y+h/2), r=fmt(min(w, h)/2), **attrs)
    elif kind in {"small_molecule", "metabolite", "carbohydrate", "protein_complex"}:
        if kind == "small_molecule":
            points = [(x+w/2, y), (x+w, y+h/2), (x+w/2, y+h), (x, y+h/2)]
        else:
            points = [(x+w*.25, y), (x+w*.75, y), (x+w, y+h/2), (x+w*.75, y+h), (x+w*.25, y+h), (x, y+h/2)]
        node(parent, "polygon", points=" ".join(fmt(a)+","+fmt(b) for a, b in points), **attrs)
    else:
        node(parent, "rect", x=fmt(x), y=fmt(y), width=fmt(w), height=fmt(h), rx="10" if kind == "receptor" else "6", **attrs)


def semantic_ranks(ir: dict) -> dict[str, int]:
    """Longest-path ranks with only evidenced loop-closing edges removed for layout."""
    closing = {loop["edge_ids"][-1] for loop in ir.get("topology", {}).get("feedback_loops", [])}
    ids = [e["id"] for e in ir["entities"]]
    adjacency = {ident: [] for ident in ids}
    indegree = {ident: 0 for ident in ids}
    for edge in ir["edges"]:
        if not edge.get("directed") or edge["id"] in closing:
            continue
        source, target = edge["source"], edge["target"]
        if target not in adjacency[source]:
            adjacency[source].append(target)
            indegree[target] += 1
    ranks = {ident: 0 for ident in ids}
    ready = sorted((i for i in ids if indegree[i] == 0), key=ids.index)
    visited = []
    while ready:
        current = ready.pop(0)
        visited.append(current)
        for target in adjacency[current]:
            ranks[target] = max(ranks[target], ranks[current]+1)
            indegree[target] -= 1
            if indegree[target] == 0:
                ready.append(target)
                ready.sort(key=ids.index)
    if len(visited) != len(ids):
        # IR-valid cyclic graphs not declared as feedback cannot be ranked; retain
        # deterministic input order and let route/collision QA judge the result.
        return {ident: 0 for ident in ids}
    return ranks


def compute_layout(ir: dict, w: float, h: float, legend_h: float) -> tuple[dict[str, tuple[float, float, float, float]], dict[str, tuple[float, float, float, float]], dict[str, list[dict]]]:
    entities = ir["entities"]
    by_id = {e["id"]: e for e in entities}
    structural = [e for e in entities if e.get("kind") in {"compartment", "membrane"}]
    ordinary = [e for e in entities if e.get("kind") not in {"compartment", "membrane"}]
    locations = {}
    for loc in ir.get("locations", []):
        locations.setdefault(loc["entity_id"], []).append(loc)
    main_bottom = h - legend_h - 22
    free = [e for e in ordinary if not locations.get(e["id"])]
    free_w = min(270.0, w * .28) if free else 0.0
    struct_x, struct_w = 30.0, w - 60.0 - free_w - (20 if free else 0)
    required = {}
    members = {}
    ranks = semantic_ranks(ir)
    member_ranks = {}
    for item in structural:
        if item["kind"] == "membrane":
            required[item["id"]] = 34.0
            continue
        selected = []
        for e in ordinary:
            if any(l["location_id"] == item["id"] and l["relation"] in {"within", "extracellular_side", "cytosolic_side", "nuclear_side"} for l in locations.get(e["id"], [])):
                selected.append(e)
        members[item["id"]] = selected
        local_ranks = sorted({ranks[e["id"]] for e in selected})
        member_ranks[item["id"]] = local_ranks
        rows = max([sum(ranks[e["id"]] == rank for e in selected) for rank in local_ranks] or [1])
        required[item["id"]] = 48.0 + rows * 76.0
    total_required = sum(required.values())
    available = main_bottom - 28.0
    if not structural:
        raise ValueError("IR needs at least one compartment or membrane for deterministic biological layout")
    if total_required > available:
        raise ValueError("canvas is too small for legible compartment/membrane layout: need %.0f, have %.0f" % (total_required, available))
    extra = (available - total_required) / len(structural)
    boxes: dict[str, tuple[float, float, float, float]] = {}
    y = 28.0
    for item in structural:
        height = required[item["id"]] + extra
        boxes[item["id"]] = (struct_x, y, struct_w, height)
        y += height
    node_boxes: dict[str, tuple[float, float, float, float]] = {}
    for comp_id, selected in members.items():
        x, y, cw, ch = boxes[comp_id]
        local_ranks = member_ranks[comp_id] or [0]
        columns = len(local_ranks)
        max_rows = max([sum(ranks[e["id"]] == rank for e in selected) for rank in local_ranks] or [1])
        for rank_index, rank in enumerate(local_ranks):
            rank_members = [e for e in selected if ranks[e["id"]] == rank]
            cell_w = cw / columns
            nw = min(164.0, cell_w - 18)
            if nw < 88:
                raise ValueError("too many semantic ranks inside compartment "+comp_id)
            for row, entity in enumerate(rank_members):
                nh = 54.0
                nx = x + rank_index * cell_w + (cell_w - nw) / 2
                ny = y + 40 + row * 76 + max(0, (ch - 40 - max_rows*76) / 2)
                node_boxes[entity["id"]] = (nx, ny, nw, nh)
    for membrane in [e for e in structural if e["kind"] == "membrane"]:
        mx, my, mw, mh = boxes[membrane["id"]]
        attached = [e for e in ordinary if any(l["location_id"] == membrane["id"] and l["relation"] in {"integral_membrane", "membrane_associated"} for l in locations.get(e["id"], []))]
        for index, entity in enumerate(attached):
            integral = any(l["relation"] == "integral_membrane" for l in locations[entity["id"]] if l["location_id"] == membrane["id"])
            nw, nh = (62.0, max(88.0, mh + 54.0)) if integral else (110.0, 28.0)
            nx = mx + (index + 1) * mw / (len(attached) + 1) - nw / 2
            ny = my + mh / 2 - nh / 2 if integral else my + (mh - nh) / 2
            node_boxes[entity["id"]] = (nx, ny, nw, nh)
    if free:
        fx = struct_x + struct_w + 20
        boxes["__unlocated__"] = (fx, 28, free_w, available)
        for index, entity in enumerate(free):
            nw, nh = free_w - 24, 54.0
            ny = 72 + index * 76
            if ny + nh > main_bottom:
                raise ValueError("canvas is too small for unlocated entities")
            node_boxes[entity["id"]] = (fx + 12, ny, nw, nh)
    missing = [e["id"] for e in ordinary if e["id"] not in node_boxes]
    if missing:
        raise ValueError("entities have only side/ambiguous layout relations unsupported by auto-layout: " + ", ".join(missing))
    return boxes, node_boxes, locations


def marker_defs(root: ET.Element, edges: list[dict], records: dict[str, list[dict]]) -> None:
    defs = node(root, "defs")
    for edge in edges:
        if not edge.get("directed"):
            continue
        attrs = visual_attributes(records.get(edge["id"], []), {"stroke": INK})
        color = attrs.get("stroke", INK)
        marker = node(defs, "marker", id="marker-"+edge["id"], viewBox="0 0 10 10", refX="9" if edge["kind"] != "inhibition" else "5", refY="5", markerWidth="9", markerHeight="9", orient="auto", markerUnits="strokeWidth", data_marker_shape="bar" if edge["kind"] == "inhibition" else "arrow")
        if edge["kind"] == "inhibition":
            node(marker, "path", d="M 5 0 L 5 10", stroke=color, stroke_width="2", fill="none")
        else:
            node(marker, "path", d="M 0 0 L 10 5 L 0 10 z", fill=color)


def apply_layout_overrides(ir: dict, boxes: dict, nodes: dict) -> None:
    """Apply optional reviewed geometry without changing any scientific statement."""
    layout = ir.get("layout", {})
    for entity_id, record in layout.get("entity_boxes", {}).items():
        if isinstance(record, dict):
            values = [record.get("x"), record.get("y"), record.get("width"), record.get("height")]
        else:
            values = record
        if not isinstance(values, list) or len(values) != 4 or not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in values):
            raise ValueError("layout.entity_boxes."+entity_id+" must contain finite x,y,width,height")
        if values[2] <= 0 or values[3] <= 0:
            raise ValueError("layout entity box dimensions must be positive: "+entity_id)
        target = boxes if entity_id in boxes else nodes if entity_id in nodes else None
        if target is None or entity_id.startswith("__"):
            raise ValueError("layout references unknown/unpositioned entity "+entity_id)
        target[entity_id] = tuple(float(v) for v in values)


def custom_route(ir: dict, edge: dict) -> tuple[str, tuple[float, float], tuple[float, float]] | None:
    record = ir.get("layout", {}).get("routes", {}).get(edge["id"])
    if record is None:
        return None
    points = []
    for value in record:
        if isinstance(value, dict):
            point = (value.get("x"), value.get("y"))
        else:
            point = value
        if not isinstance(point, (list, tuple)) or len(point) != 2 or not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in point):
            raise ValueError("custom route for "+edge["id"]+" must contain finite x,y points")
        points.append((float(point[0]), float(point[1])))
    if len(points) < 2:
        raise ValueError("custom route needs at least two points: "+edge["id"])
    return "M "+" L ".join(fmt(x)+" "+fmt(y) for x, y in points), points[0], points[-1]


def route_edge(edge: dict, boxes: dict[str, tuple[float, float, float, float]], index: int, closing: bool, bus_y: float) -> tuple[str, tuple[float, float], tuple[float, float]]:
    sb, tb = boxes[edge["source"]], boxes[edge["target"]]
    if edge.get("direction") == "target_to_source":
        sb, tb = tb, sb
    sx, sy, sw, sh = sb
    tx, ty, tw, th = tb
    if closing:
        start, end = (sx+sw/2, sy+sh), (tx+tw/2, ty+th)
        lane = bus_y - (index % 6) * 15
        points = [start, (start[0], lane), (end[0], lane), end]
    elif ty >= sy+sh+4:
        start, end = (sx+sw/2, sy+sh), (tx+tw/2, ty)
        lane = start[1]+(end[1]-start[1])/2
        points = [start, (start[0], lane), (end[0], lane), end] if abs(start[0]-end[0]) > 2 else [start, end]
    elif tx >= sx+sw:
        start, end = (sx+sw, sy+sh/2), (tx, ty+th/2)
        lane = start[0] + (end[0]-start[0]) * (.45 + (index % 3)*.05)
        points = [start, (lane, start[1]), (lane, end[1]), end]
    else:
        start, end = (sx, sy+sh/2), (tx+tw, ty+th/2)
        lane = start[0] + (end[0]-start[0]) * (.45 + (index % 3)*.05)
        points = [start, (lane, start[1]), (lane, end[1]), end]
    d = "M " + " L ".join(fmt(x)+" "+fmt(y) for x, y in points)
    return d, start, end


def build_svg(ir: dict) -> bytes:
    errors = validate_document(ir, strict=True)
    if errors:
        raise ValueError("strict IR validation failed: " + " | ".join(errors))
    w, h, width_literal, height_literal, view = canvas(ir)
    mappings, visual_records = mapping_index(ir)
    legend_count = sum(1 + len(m.get("legend_items", [])) for m in ir.get("visual_mappings", []))
    legend_h = max(74.0, 30.0 + legend_count * 24.0)
    if legend_h > h * .45:
        raise ValueError("legend requires more than 45% of canvas; simplify mappings or enlarge canvas")
    boxes, nodes, locations = compute_layout(ir, w, h, legend_h)
    apply_layout_overrides(ir, boxes, nodes)
    root = ET.Element(q("svg"), {"width": width_literal, "height": height_literal, "viewBox": view,
                                 "role": "img", "aria-label": "Evidence-bound biological pathway diagram",
                                 "data-renderer": "original-deterministic-ir-renderer", "data-schema-version": ir["schema_version"]})
    meta = node(root, "metadata")
    meta.text = ("SYNTHETIC INTERFACE EXAMPLE; NOT SCIENTIFIC EVIDENCE. " if ir.get("synthetic") else "") + "Generated deterministically from IR; SBGN-inspired glyphs only, no claim of SBGN compliance."
    title = node(root, "title")
    title.text = "Biological pathway: " + ir["case_id"]
    style = node(root, "style")
    style.text = "text{font-family:Arial,Helvetica,sans-serif;fill:#172033}.label{font-size:16px}.small{font-size:12px}.compartment-label{font-weight:700}.edge{fill:none;stroke-linejoin:round;stroke-linecap:round}"
    marker_defs(root, ir["edges"], visual_records)
    compartments = node(root, "g", id="layer-compartments")
    membranes = node(root, "g", id="layer-membranes")
    entity_layer = node(root, "g", id="layer-entities")
    edge_layer = node(root, "g", id="layer-edges")
    label_layer = node(root, "g", id="layer-labels")
    legend_layer = node(root, "g", id="layer-legend")
    by_id = {e["id"]: e for e in ir["entities"]}
    for entity in ir["entities"]:
        kind = entity["kind"]
        if kind not in {"compartment", "membrane"}:
            continue
        parent = compartments if kind == "compartment" else membranes
        group = node(parent, "g", id="entity-"+entity["id"], data_kind=kind, data_label=entity["label"], data_source_ids=sources(entity), data_encoding_ids=" ".join(mappings.get(entity["id"], [])), data_bbox=" ".join(fmt(v) for v in boxes[entity["id"]]), data_non_color_cue="container/boundary shape + editable label")
        x, y, bw, bh = boxes[entity["id"]]
        if kind == "compartment":
            node(group, "rect", x=fmt(x), y=fmt(y), width=fmt(bw), height=fmt(bh), rx="12", fill="#f8fafc", stroke="#94a3b8", stroke_width="1.5")
            add_text(group, x+14, y+25, entity["label"], size=16, width=bw-28, css="compartment-label")
        else:
            node(group, "rect", x=fmt(x), y=fmt(y+bh/2-7), width=fmt(bw), height="14", fill="#94a3b8", stroke="#475569", stroke_width="1")
            node(group, "line", x1=fmt(x), y1=fmt(y+bh/2-11), x2=fmt(x+bw), y2=fmt(y+bh/2-11), stroke="#64748b", stroke_width="2")
            add_text(group, x+14, y+16, entity["label"], size=13, width=min(bw-28, 300), css="small")
    if "__unlocated__" in boxes:
        x, y, bw, bh = boxes["__unlocated__"]
        node(label_layer, "rect", x=fmt(x), y=fmt(y), width=fmt(bw), height=fmt(bh), rx="10", fill="#ffffff", stroke="#94a3b8", stroke_dasharray="5 4")
        add_text(label_layer, x+12, y+24, "Location not asserted", size=14, width=bw-24, css="compartment-label")
    for entity in ir["entities"]:
        if entity["id"] not in nodes:
            continue
        kind = entity["kind"]
        box = nodes[entity["id"]]
        attrs = visual_attributes(visual_records.get(entity["id"], []), {"fill": FILLS.get(kind, "#e2e8f0"), "stroke": INK, "stroke_width": "1.8"})
        group = node(entity_layer, "g", id="entity-"+entity["id"], data_kind=kind, data_label=entity["label"], data_source_ids=sources(entity), data_encoding_ids=" ".join(mappings.get(entity["id"], [])), data_bbox=" ".join(fmt(v) for v in box), data_glyph="SBGN-inspired" if kind in {"protein", "protein_complex", "small_molecule"} else "custom", data_non_color_cue="kind-specific glyph shape + editable identity label")
        shape(group, kind, box, attrs)
        species = entity.get("species", [])
        group.set("data-species", " | ".join(s["name"] for s in species))
        x, y, bw, bh = box
        # Species stay attached as source-bound data; long taxon names are not
        # squeezed into narrow receptor glyphs or used as an identity substitute.
        add_text(group, x+bw/2, y+bh/2, entity["label"], size=14 if bw < 90 else 16, width=bw-12, anchor="middle", ident="label-"+entity["id"])
    closing_edges = {loop["edge_ids"][-1] for loop in ir.get("topology", {}).get("feedback_loops", [])}
    for index, edge in enumerate(ir["edges"]):
        d, start, end = custom_route(ir, edge) or route_edge(edge, nodes | {k: v for k, v in boxes.items() if not k.startswith("__")}, index, edge["id"] in closing_edges, h-legend_h-34)
        attrs = visual_attributes(visual_records.get(edge["id"], []), {"stroke": INK, "stroke_width": "2.5"})
        group = node(edge_layer, "g", id="edge-"+edge["id"], data_kind=edge["kind"], data_source_ids=sources(edge), data_encoding_ids=" ".join(mappings.get(edge["id"], [])), data_source=edge["source"], data_target=edge["target"], data_direction=edge["direction"], data_source_point=fmt(start[0])+","+fmt(start[1]), data_target_point=fmt(end[0])+","+fmt(end[1]), data_non_color_cue=("bar terminal + label" if edge["kind"] == "inhibition" else "arrow terminal + label" if edge.get("directed") else "unmarked line + label"), data_feedback_ids=" ".join(loop["id"] for loop in ir["topology"]["feedback_loops"] if edge["id"] in loop["edge_ids"]), data_branch_ids=" ".join(branch["id"] for branch in ir["topology"]["branches"] if edge["id"] in branch["edge_ids"]))
        if edge["kind"] == "transport":
            group.set("data-from-location", edge["transport"]["from_location"])
            group.set("data-to-location", edge["transport"]["to_location"])
        marker = "url(#marker-"+edge["id"]+")" if edge.get("directed") else None
        node(group, "path", id="route-"+edge["id"], class_="edge", d=d, fill="none", stroke=attrs.get("stroke", INK), stroke_width=attrs.get("stroke-width", 2.5), stroke_dasharray=attrs.get("stroke-dasharray"), marker_end=marker if edge.get("direction") == "source_to_target" else None, marker_start=marker if edge.get("direction") == "target_to_source" else None)
        mx, my = (start[0]+end[0])/2, (start[1]+end[1])/2-10-(index % 4)*17
        if abs(start[1]-end[1]) < 2:
            my = start[1]-24-(index % 3)*18
        label_override = ir.get("layout", {}).get("edge_labels", {}).get(edge["id"])
        if label_override is not None:
            if not isinstance(label_override, dict) or not all(isinstance(label_override.get(k), (int, float)) and math.isfinite(label_override[k]) for k in ("x", "y")):
                raise ValueError("layout.edge_labels."+edge["id"]+" requires finite x,y")
            mx, my = label_override["x"], label_override["y"]
        label = edge["kind"].replace("_", " ")
        if edge["kind"] == "modification":
            label = edge["modification"]["type"] + (" @ "+edge["modification"]["site"] if edge["modification"].get("site") else "")
        elif edge["kind"] == "transport":
            label += ": " + edge["transport"]["from_location"] + " → " + edge["transport"]["to_location"]
        add_text(group, mx, my, label, size=12, anchor="middle", width=max(130, abs(end[0]-start[0])), css="small", ident="edge-label-"+edge["id"])
    for loop in ir["topology"]["feedback_loops"]:
        add_text(label_layer, w-28, h-legend_h-48, "Feedback "+loop["id"]+" ("+loop["sense"]+")", size=12, anchor="end", width=250, css="small", ident="topology-"+loop["id"])
    y = h - legend_h + 22
    for mapping in ir["visual_mappings"]:
        add_text(legend_layer, 32, y, mapping["legend_title"], size=14, width=w-64, css="compartment-label")
        y += 23
        for item in mapping["legend_items"]:
            group = node(legend_layer, "g", id="legend-item-"+item["id"], data_mapping_id=mapping["id"], data_source_ids=sources(mapping), data_value=_json_key(item["value"]))
            attrs = visual_attributes([{"visual": item.get("visual", {})}], {"stroke": INK, "stroke_width": "2.5"})
            marker_id = None
            if item["visual"].get("marker_end") or item["visual"].get("data-marker-shape"):
                # Reuse a semantically matching marker only; do not attach an arbitrary arrow to inhibition.
                candidates = [e for e in ir["edges"] if e["kind"] == item["value"] and e.get("directed")]
                if candidates:
                    marker_id = "url(#marker-"+candidates[0]["id"]+")"
            node(group, "line", x1="38", y1=fmt(y-5), x2="84", y2=fmt(y-5), stroke=attrs.get("stroke", INK), stroke_width=attrs.get("stroke-width", 2.5), stroke_dasharray=attrs.get("stroke-dasharray"), marker_end=marker_id)
            add_text(group, 98, y, item["label"], size=13, width=w-130)
            y += 23
    raw = ET.tostring(root, encoding="utf-8", xml_declaration=True, short_empty_elements=True)
    return raw + b"\n"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def discover_renderers(resources: Path | None = None) -> dict[str, dict]:
    found: dict[str, dict] = {}
    hints = ""
    if resources:
        try:
            hints = resources.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            found["resources_error"] = {"error": str(exc)}
    try:
        if importlib.util.find_spec("cairosvg"):
            module = importlib.import_module("cairosvg")
            if callable(getattr(module, "svg2png", None)) and callable(getattr(module, "svg2pdf", None)):
                found["cairosvg"] = {"kind": "python", "version": getattr(module, "__version__", "unknown"), "formats": ["png", "pdf"]}
    except Exception as exc:
        found["cairosvg_error"] = {"error": str(exc)}
    for name, executable in (("inkscape", "inkscape"), ("rsvg-convert", "rsvg-convert")):
        path = shutil.which(executable)
        if path:
            found[name] = {"kind": "executable", "path": path, "version": "not queried", "formats": ["png", "pdf"]}
    found["discovery"] = {"resources_path": str(resources) if resources else None, "resources_mentions_renderer": bool(re.search(r"cairosvg|inkscape|rsvg", hints, re.I)), "candidates": ["cairosvg", "inkscape", "rsvg-convert"]}
    return found


def _external_version(command: list[str]) -> str:
    try:
        run = subprocess.run(command+["--version"], capture_output=True, text=True, timeout=20, check=False)
        return (run.stdout or run.stderr).strip().splitlines()[0] if (run.stdout or run.stderr).strip() else "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def export_one(renderer: str, info: dict, fmt_name: str, svg: Path, destination: Path, size: tuple[int, int] | None) -> dict:
    record = {"renderer": renderer, "format": fmt_name, "destination": str(destination), "status": "failed"}
    fd, temp_name = tempfile.mkstemp(prefix=destination.name+".", suffix="."+fmt_name, dir=str(destination.parent))
    os.close(fd)
    temp = Path(temp_name)
    try:
        if renderer == "cairosvg":
            module = importlib.import_module("cairosvg")
            function = getattr(module, "svg2"+fmt_name)
            kwargs = {"url": str(svg), "write_to": str(temp)}
            if fmt_name == "png" and size:
                kwargs.update(output_width=size[0], output_height=size[1])
            function(**kwargs)
            command = "cairosvg.svg2%s(url=%r, write_to=%r%s)" % (fmt_name, str(svg), str(temp), ", output_width=%d, output_height=%d" % size if fmt_name == "png" and size else "")
            returncode = 0
        else:
            executable = info["path"]
            if renderer == "inkscape":
                command_list = [executable, str(svg), "--export-type="+fmt_name, "--export-filename="+str(temp)]
                if fmt_name == "png" and size:
                    command_list += ["--export-width="+str(size[0]), "--export-height="+str(size[1])]
            else:
                command_list = [executable, "-f", fmt_name, "-o", str(temp)]
                if fmt_name == "png" and size:
                    command_list += ["-w", str(size[0]), "-h", str(size[1])]
                command_list.append(str(svg))
            run = subprocess.run(command_list, capture_output=True, text=True, timeout=120, check=False)
            returncode = run.returncode
            command = " ".join(command_list)
            record.update(stdout=run.stdout[-4000:], stderr=run.stderr[-4000:])
        data = temp.read_bytes() if temp.exists() else b""
        valid = (fmt_name == "png" and data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) > 100) or (fmt_name == "pdf" and data.startswith(b"%PDF-") and b"%%EOF" in data[-2048:])
        if returncode != 0 or not valid:
            raise RuntimeError("renderer returned %s or produced an invalid/empty %s" % (returncode, fmt_name.upper()))
        temp.replace(destination)
        record.update(status="ok", returncode=returncode, command=command, version=info.get("version", "unknown") if renderer == "cairosvg" else _external_version([info["path"]]), sha256=sha256(destination), bytes=destination.stat().st_size)
    except Exception as exc:
        temp.unlink(missing_ok=True)
        destination.unlink(missing_ok=True)
        record.update(error=str(exc), command=locals().get("command", "not invoked"), returncode=locals().get("returncode", None))
    return record


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ir", type=Path)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--basename", default="pathway")
    parser.add_argument("--export", action="append", choices=["png", "pdf"], default=[])
    parser.add_argument("--renderer", choices=["auto", "cairosvg", "inkscape", "rsvg-convert"], default="auto")
    parser.add_argument("--resources", type=Path, help="Actual environment/resources.yaml, used only as a discovery hint")
    parser.add_argument("--png-width", type=int)
    parser.add_argument("--png-height", type=int)
    args = parser.parse_args(argv)
    if bool(args.png_width) != bool(args.png_height) or (args.png_width is not None and min(args.png_width, args.png_height) < 1):
        parser.error("--png-width and --png-height must be supplied together as positive integers")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    svg_path = args.output_dir / (args.basename+".svg")
    checks_path = args.output_dir / "export_checks.json"
    checks = {"schema_version": "1.0", "result_json_managed_by": "runtime contract workflow, not this renderer", "exports": [], "limitations": ["Automated QA uses deterministic text-width estimates and cannot replace visual inspection of actual exports."]}
    try:
        ir = load_json(args.ir)
        first = build_svg(ir)
        second = build_svg(copy.deepcopy(ir))
        if first != second:
            raise RuntimeError("nondeterministic rebuild detected")
        temp = svg_path.with_suffix(".svg.tmp")
        temp.write_bytes(first)
        temp.replace(svg_path)
        checks["deterministic_rebuild"] = {"status": "ok", "sha256": sha256(svg_path)}
        from design_qa import qa_document
        report = qa_document(ir, svg_path)
        (args.output_dir/"design_qa.json").write_text(json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False)+"\n", encoding="utf-8")
        if report["status"] != "pass":
            checks["exports_blocked_by"] = "design_qa"
            checks_path.write_text(json.dumps(checks, indent=2, sort_keys=True)+"\n", encoding="utf-8")
            print("Design QA failed; see design_qa.json", file=sys.stderr)
            return 1
    except (OSError, ValueError, RuntimeError, ET.ParseError) as exc:
        checks["error"] = str(exc)
        checks_path.write_text(json.dumps(checks, indent=2, sort_keys=True)+"\n", encoding="utf-8")
        print("ERROR: "+str(exc), file=sys.stderr)
        return 1
    discovered = discover_renderers(args.resources)
    checks["discovery"] = discovered
    failed = False
    for format_name in sorted(set(args.export)):
        candidates = [args.renderer] if args.renderer != "auto" else ["cairosvg", "inkscape", "rsvg-convert"]
        selected = next((name for name in candidates if name in discovered and format_name in discovered[name].get("formats", [])), None)
        if selected is None:
            checks["exports"].append({"format": format_name, "status": "unavailable", "reason": "No actually discovered renderer supports this format; no placeholder was created."})
            failed = True
            continue
        size = (args.png_width, args.png_height) if format_name == "png" and args.png_width else None
        record = export_one(selected, discovered[selected], format_name, svg_path, args.output_dir/(args.basename+"."+format_name), size)
        checks["exports"].append(record)
        failed |= record["status"] != "ok"
    checks["status"] = "partial" if failed else "ok"
    checks["artifacts"] = {svg_path.name: {"sha256": sha256(svg_path), "bytes": svg_path.stat().st_size}}
    checks_path.write_text(json.dumps(checks, indent=2, sort_keys=True, ensure_ascii=False)+"\n", encoding="utf-8")
    print(("PARTIAL: SVG built; export unavailable/failed" if failed else "OK: deterministic SVG and design QA") + " -> "+str(svg_path))
    return 2 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
