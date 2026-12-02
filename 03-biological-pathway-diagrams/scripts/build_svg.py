#!/usr/bin/env python3
"""Compile a validated biological IR into an editable, layered SVG draft.

The compiler is deliberately evidence-neutral: it lays out only entities, edges,
locations and visual mappings already asserted by the IR. It does not infer
missing biology. The result is a starting point for human/agent review, never a
claim of scientific correctness.

Standard library only. Usage:
    python scripts/build_svg.py IR.json --output pathway.svg [--title TITLE]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import sys
import tempfile
import unicodedata
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

SCRIPTS = Path(__file__).resolve().parent
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from validate_ir import evidence_source_ids, load_json, validate_document  # noqa: E402
from validate_svg import parse_svg, validate_svg_document  # noqa: E402

SVG_NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG_NS)
FONT = "Arial, 'DejaVu Sans', sans-serif"
INK = "#0f172a"
MUTED = "#475569"
PANEL_FILL = "#f8fafc"
PANEL_STROKE = "#cbd5e1"
STAGE_MARGIN = 42
TOP = 104
BOTTOM = 48
LEGEND_WIDTH = 322
CONTAINER_KINDS = {"compartment", "cell_type", "cellular_structure"}
STRUCTURAL_KINDS = CONTAINER_KINDS | {"membrane"}

# The defaults are a visual grammar, not biological evidence. Every assertion
# still comes from the validated IR; mappings may override these defaults.
KIND_STYLE: Dict[str, Dict[str, Any]] = {
    "gene": {"shape": "rect", "fill": "#fef3c7", "stroke": "#b45309"},
    "transcript": {"shape": "rect", "fill": "#fffbeb", "stroke": "#b45309", "dash": "5 3"},
    "protein": {"shape": "roundrect", "fill": "#dbeafe", "stroke": "#1d4ed8"},
    "protein_family": {"shape": "roundrect", "fill": "#eff6ff", "stroke": "#1d4ed8", "double": True},
    "protein_complex": {"shape": "hexagon", "fill": "#ede9fe", "stroke": "#6d28d9"},
    "receptor": {"shape": "roundrect", "fill": "#fce7f3", "stroke": "#9d174d"},
    "small_molecule": {"shape": "ellipse", "fill": "#dcfce7", "stroke": "#15803d"},
    "metabolite": {"shape": "hexagon", "fill": "#ecfccb", "stroke": "#4d7c0f"},
    "ion": {"shape": "circle", "fill": "#e0f2fe", "stroke": "#0369a1"},
    "lipid": {"shape": "ellipse", "fill": "#fef9c3", "stroke": "#a16207"},
    "carbohydrate": {"shape": "hexagon", "fill": "#fef3c7", "stroke": "#a16207"},
    "cell_type": {"shape": "roundrect", "fill": "#f1f5f9", "stroke": "#475569"},
    "cellular_structure": {"shape": "roundrect", "fill": "#f5f3ff", "stroke": "#7e22ce", "dash": "6 4"},
    "other": {"shape": "roundrect", "fill": "#f1f5f9", "stroke": "#475569"},
}
EDGE_STYLE: Dict[str, Dict[str, Any]] = {
    "activation": {"stroke": "#047857", "width": 2.5, "marker": "arrow"},
    "inhibition": {"stroke": "#b91c1c", "width": 2.5, "marker": "bar"},
    "binding": {"stroke": "#475569", "width": 2.0, "marker": None},
    "modification": {"stroke": "#1d4ed8", "width": 2.2, "marker": "arrow", "dash": "7 4"},
    "transport": {"stroke": "#0e7490", "width": 3.0, "marker": "arrow"},
    "conversion": {"stroke": "#7e22ce", "width": 2.2, "marker": "arrow"},
    "recruitment": {"stroke": "#c2410c", "width": 2.2, "marker": "arrow", "dash": "3 3"},
    "complex_formation": {"stroke": "#4d7c0f", "width": 2.2, "marker": "diamond"},
}
EDGE_LABEL_KINDS = {"binding", "modification", "transport", "conversion", "recruitment", "complex_formation"}


class BuildError(Exception):
    pass


@dataclass(frozen=True)
class Box:
    x: float
    y: float
    w: float
    h: float

    @property
    def right(self) -> float:
        return self.x + self.w

    @property
    def bottom(self) -> float:
        return self.y + self.h

    @property
    def cx(self) -> float:
        return self.x + self.w / 2

    @property
    def cy(self) -> float:
        return self.y + self.h / 2


@dataclass
class Layout:
    boxes: Dict[str, Box]
    panels: Dict[str, Box]
    membranes: Dict[str, Box]
    unlocated: Optional[Box]
    panel_stage: Box


def text_units(value: str) -> float:
    return sum(12.0 if unicodedata.east_asian_width(char) in {"W", "F"} else 6.2 for char in value)


def clamp(value: float, lower: float, upper: float) -> float:
    return max(lower, min(upper, value))


def wrap_label(value: str, max_units: float, max_lines: int = 6) -> List[str]:
    """Wrap on whitespace while keeping a long unbroken token intact."""
    if not value:
        return [""]
    explicit = value.splitlines() or [value]
    lines: List[str] = []
    for paragraph in explicit:
        words = paragraph.split(" ")
        current = ""
        for word in words:
            candidate = word if not current else current + " " + word
            if current and text_units(candidate) > max_units:
                lines.append(current)
                current = word
            else:
                current = candidate
        lines.append(current)
    if len(lines) > max_lines:
        # Keep the exact scientific label in one editable text element. Extra
        # lines are allowed; they are preferable to truncating a label.
        pass
    return lines or [""]


def node_dimensions(label: str, max_width: float, shape: str) -> Tuple[float, float]:
    longest_word = max((text_units(word) for word in label.split()), default=0)
    required = min(max_width, max(116.0, longest_word + 26.0, min(text_units(label) + 24.0, 226.0)))
    width = clamp(required, 108.0, max_width)
    lines = wrap_label(label, max(36.0, width - 18.0))
    height = clamp(26.0 + len(lines) * 16.0, 46.0, 148.0)
    if shape in {"circle", "ellipse"}:
        size = clamp(max(width, height, 74.0), 74.0, 128.0)
        return size, size
    return width, height


def value_key(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def safe_id(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "-", value).strip("-") or "item"


def color_id(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9]", "", value)


class SvgCanvas:
    def __init__(self, width: str, height: str, view: Tuple[float, float, float, float], title: str, case_id: str):
        self.width_literal = width
        self.height_literal = height
        self.vx, self.vy, self.vw, self.vh = view
        self.title = title
        self.case_id = case_id
        self.root = ET.Element(
            "{http://www.w3.org/2000/svg}svg",
            {
                "width": width,
                "height": height,
                "viewBox": " ".join(f"{value:g}" for value in view),
                "role": "img",
                "aria-labelledby": "figure-title figure-desc",
            },
        )
        ET.SubElement(self.root, "{http://www.w3.org/2000/svg}title", {"id": "figure-title"}).text = title
        ET.SubElement(self.root, "{http://www.w3.org/2000/svg}desc", {"id": "figure-desc"}).text = (
            f"Evidence-bound biological mechanism figure for {case_id}. "
            "Generated from a validated IR; scientific and visual review remain required."
        )
        self.defs = ET.SubElement(self.root, "{http://www.w3.org/2000/svg}defs")
        ET.SubElement(self.root, "{http://www.w3.org/2000/svg}rect", {
            "x": f"{self.vx:g}", "y": f"{self.vy:g}", "width": f"{self.vw:g}", "height": f"{self.vh:g}",
            "fill": "#ffffff", "data-role": "background",
        })
        self.layers = {
            name: ET.SubElement(self.root, "{http://www.w3.org/2000/svg}g", {"id": f"layer-{name}"})
            for name in ("compartments", "membranes", "edges", "entities", "labels", "legend")
        }
        self.marker_specs: Dict[Tuple[str, str], str] = {}

    def marker(self, shape: str, color: str) -> str:
        shape = shape if shape in {"arrow", "bar", "diamond", "open"} else "arrow"
        key = (shape, color.upper())
        if key in self.marker_specs:
            return self.marker_specs[key]
        marker_id = f"marker-{shape}-{color_id(color)}"
        marker = ET.SubElement(
            self.defs,
            "{http://www.w3.org/2000/svg}marker",
            {
                "id": marker_id,
                "viewBox": "0 0 10 10",
                "refX": "9" if shape == "arrow" else "5",
                "refY": "5",
                "markerWidth": "8",
                "markerHeight": "8",
                "orient": "auto",
                "data-marker-shape": shape,
            },
        )
        if shape == "arrow":
            ET.SubElement(marker, "{http://www.w3.org/2000/svg}path", {
                "d": "M 0 0 L 10 5 L 0 10 z", "fill": color,
            })
        elif shape == "bar":
            ET.SubElement(marker, "{http://www.w3.org/2000/svg}path", {
                "d": "M 5 0 L 5 10", "fill": "none", "stroke": color, "stroke-width": "2.2",
            })
        elif shape == "diamond":
            ET.SubElement(marker, "{http://www.w3.org/2000/svg}path", {
                "d": "M 5 0 L 10 5 L 5 10 L 0 5 z", "fill": color,
            })
        else:
            ET.SubElement(marker, "{http://www.w3.org/2000/svg}path", {
                "d": "M 0 0 L 10 5 L 0 10", "fill": "none", "stroke": color, "stroke-width": "1.8",
            })
        self.marker_specs[key] = marker_id
        return marker_id

    def text(
        self,
        parent: ET.Element,
        x: float,
        y: float,
        lines: Sequence[str],
        *,
        size: float = 13,
        fill: str = INK,
        weight: Optional[str] = None,
        anchor: str = "start",
        line_height: Optional[float] = None,
        extra: Optional[Dict[str, str]] = None,
    ) -> ET.Element:
        attributes = {
            "x": f"{x:g}", "y": f"{y:g}", "font-family": FONT,
            "font-size": f"{size:g}", "fill": fill, "text-anchor": anchor,
        }
        if weight:
            attributes["font-weight"] = weight
        if extra:
            attributes.update(extra)
        text = ET.SubElement(parent, "{http://www.w3.org/2000/svg}text", attributes)
        line_height = line_height or size * 1.22
        for index, line in enumerate(lines):
            span = ET.SubElement(text, "{http://www.w3.org/2000/svg}tspan", {
                "x": f"{x:g}", "y": f"{y + index * line_height:g}",
            })
            # Preserve the exact label when the label is split on a space.
            span.text = line + (" " if index < len(lines) - 1 and line and not line.endswith(" ") else "")
        return text

    def write(self, path: Path) -> bytes:
        ET.indent(self.root, space="  ")
        data = ET.tostring(self.root, encoding="utf-8", xml_declaration=True)
        path.write_bytes(data)
        return data


def parse_canvas(ir: Dict[str, Any], width_override: Optional[str], height_override: Optional[str]) -> Tuple[str, str, Tuple[float, float, float, float]]:
    canvas = ir.get("canvas") if isinstance(ir.get("canvas"), dict) else {}
    view_box = canvas.get("viewBox")
    if view_box:
        try:
            values = [float(item) for item in re.split(r"[\s,]+", str(view_box).strip()) if item]
        except ValueError as exc:
            raise BuildError(f"canvas.viewBox is not numeric: {view_box!r}") from exc
        if len(values) != 4 or not all(math.isfinite(value) for value in values) or values[2] <= 0 or values[3] <= 0:
            raise BuildError("canvas.viewBox must contain four finite numbers with positive width and height")
        view = (values[0], values[1], values[2], values[3])
    else:
        view = (0.0, 0.0, 1600.0, 1000.0)
    width = width_override or canvas.get("width") or f"{view[2]:g}"
    height = height_override or canvas.get("height") or f"{view[3]:g}"
    if not isinstance(width, str) or not width.strip() or not isinstance(height, str) or not height.strip():
        raise BuildError("canvas width and height must be nonempty strings")
    return str(width).strip(), str(height).strip(), view


def edge_from_to(edge: Dict[str, Any]) -> Tuple[str, str]:
    source, target = str(edge.get("source", "")), str(edge.get("target", ""))
    if edge.get("direction") == "target_to_source":
        return target, source
    return source, target


def rank_nodes(entities: Sequence[Dict[str, Any]], edges: Sequence[Dict[str, Any]]) -> Dict[str, int]:
    ids = [entity["id"] for entity in entities if entity.get("kind") not in STRUCTURAL_KINDS]
    idset = set(ids)
    outgoing: Dict[str, List[str]] = {node: [] for node in ids}
    indegree: Dict[str, int] = {node: 0 for node in ids}
    for edge in edges:
        source, target = edge_from_to(edge)
        if source in idset and target in idset and source != target:
            outgoing[source].append(target)
            indegree[target] += 1
    queue = sorted([node for node in ids if indegree[node] == 0], key=ids.index)
    rank = {node: 0 for node in ids}
    visited = 0
    while queue:
        node = queue.pop(0)
        visited += 1
        for target in outgoing[node]:
            rank[target] = max(rank[target], rank[node] + 1)
            indegree[target] -= 1
            if indegree[target] == 0:
                queue.append(target)
                queue.sort(key=ids.index)
    if visited < len(ids):
        # A cycle is legitimate in a feedback network. Keep unresolved nodes
        # after the already-ranked nodes instead of inventing a biological order.
        ceiling = max(rank.values(), default=-1) + 1
        for index, node in enumerate(ids):
            if indegree[node] > 0:
                rank[node] = ceiling + index
    return rank


def mapping_lookup(ir: Dict[str, Any]) -> Tuple[Dict[str, List[Dict[str, Any]]], Dict[str, List[Dict[str, Any]]]]:
    by_edge: Dict[str, List[Dict[str, Any]]] = {}
    by_entity: Dict[str, List[Dict[str, Any]]] = {}
    for mapping in ir.get("visual_mappings", []):
        target_ids = mapping.get("target_ids", [])
        registry = by_edge if mapping.get("target_type") == "edge" else by_entity
        for target_id in target_ids:
            registry.setdefault(str(target_id), []).append(mapping)
    return by_edge, by_entity


def mapping_datum(mapping: Dict[str, Any], target_id: str) -> Optional[Dict[str, Any]]:
    for datum in mapping.get("data", []):
        if datum.get("target_id") == target_id:
            return datum
    return None


def matching_visual(mapping: Dict[str, Any], target_id: str) -> Optional[Dict[str, Any]]:
    datum = mapping_datum(mapping, target_id)
    if datum is None:
        return None
    for item in mapping.get("legend_items", []):
        if value_key(item.get("value")) == value_key(datum.get("value")):
            return item.get("visual") if isinstance(item.get("visual"), dict) else None
    return None


def numeric_mapping(mapping: Dict[str, Any], target_id: str) -> Optional[float]:
    scale = mapping.get("scale") if isinstance(mapping.get("scale"), dict) else {}
    datum = mapping_datum(mapping, target_id)
    if datum is None or scale.get("type") not in {"linear", "log"}:
        return None
    value = datum.get("value")
    domain = scale.get("domain")
    scale_range = scale.get("range")
    if not isinstance(value, (int, float)) or isinstance(value, bool) or not isinstance(domain, list) or len(domain) != 2 or not isinstance(scale_range, list) or len(scale_range) != 2:
        return None
    low, high = float(domain[0]), float(domain[1])
    left, right = float(scale_range[0]), float(scale_range[1])
    if high == low:
        return left
    if scale.get("type") == "log":
        if low <= 0 or float(value) <= 0:
            return None
        fraction = (math.log(float(value)) - math.log(low)) / (math.log(high) - math.log(low))
    else:
        fraction = (float(value) - low) / (high - low)
    return left + clamp(fraction, 0.0, 1.0) * (right - left)


def entity_visual(entity_id: str, entity: Dict[str, Any], mappings: Dict[str, List[Dict[str, Any]]]) -> Dict[str, Any]:
    style = dict(KIND_STYLE.get(str(entity.get("kind")), KIND_STYLE["other"]))
    for mapping in mappings.get(entity_id, []):
        channel = mapping.get("channel")
        visual = matching_visual(mapping, entity_id) or {}
        if channel == "fill":
            style["fill"] = visual.get("fill") or visual.get("stroke") or visual.get("color") or style["fill"]
        elif channel == "stroke":
            style["stroke"] = visual.get("stroke") or visual.get("color") or style["stroke"]
        elif channel == "shape" and visual.get("shape") in {"rect", "roundrect", "circle", "ellipse", "hexagon"}:
            style["shape"] = visual["shape"]
        elif channel == "dash":
            style["dash"] = visual.get("dash") or visual.get("stroke-dasharray")
        elif channel == "opacity":
            opacity = numeric_mapping(mapping, entity_id)
            if opacity is not None:
                style["opacity"] = clamp(opacity, 0.15, 1.0)
        elif channel == "node_size":
            size = numeric_mapping(mapping, entity_id)
            if size is not None:
                style["size"] = clamp(float(size), 0.7, 1.35)
    return style


def edge_visual(edge_id: str, kind: str, mappings: Dict[str, List[Dict[str, Any]]]) -> Dict[str, Any]:
    style = dict(EDGE_STYLE.get(kind, EDGE_STYLE["activation"]))
    for mapping in mappings.get(edge_id, []):
        channel = mapping.get("channel")
        visual = matching_visual(mapping, edge_id) or {}
        if channel == "stroke":
            style["stroke"] = visual.get("stroke") or visual.get("color") or style["stroke"]
        elif channel == "dash":
            style["dash"] = visual.get("dash") or visual.get("stroke-dasharray") or ""
        elif channel == "marker":
            shape = visual.get("data-marker-shape") or visual.get("marker_end") or visual.get("marker")
            if shape in {"arrow", "bar", "diamond", "open"}:
                style["marker"] = shape
            # A marker legend item's stroke is part of the same visual
            # encoding; keeping it here prevents a colored arrow beside a
            # differently colored legend sample.
            style["stroke"] = visual.get("stroke") or visual.get("color") or style["stroke"]
        elif channel == "stroke_width":
            width = numeric_mapping(mapping, edge_id)
            if width is not None:
                style["width"] = clamp(float(width), 1.0, 8.0)
        elif channel == "opacity":
            opacity = numeric_mapping(mapping, edge_id)
            if opacity is not None:
                style["opacity"] = clamp(opacity, 0.2, 1.0)
    if kind == "activation":
        style["marker"] = "arrow"
    if kind == "inhibition":
        style["marker"] = "bar"
    if kind == "binding" and not style.get("marker"):
        style["marker"] = None
    return style


def source_ids(item: Dict[str, Any]) -> str:
    return " ".join(sorted(evidence_source_ids(item)))


def panel_assignments(ir: Dict[str, Any]) -> Tuple[Dict[str, str], Dict[str, str]]:
    entities = {entity["id"]: entity for entity in ir.get("entities", [])}
    panel_for: Dict[str, str] = {}
    membrane_for: Dict[str, str] = {}
    for location in ir.get("locations", []):
        entity_id, target_id = location.get("entity_id"), location.get("location_id")
        if entity_id not in entities or target_id not in entities:
            continue
        target = entities[target_id]
        relation = location.get("relation")
        if target.get("kind") == "membrane" and relation in {"integral_membrane", "membrane_associated"}:
            membrane_for.setdefault(entity_id, target_id)
        elif target.get("kind") in CONTAINER_KINDS and relation in {
            "within", "extracellular_side", "cytosolic_side", "nuclear_side"
        }:
            panel_for.setdefault(entity_id, target_id)
    return panel_for, membrane_for


def make_layout(
    ir: Dict[str, Any],
    stage: Box,
    view_width: float,
) -> Tuple[Layout, Dict[str, Dict[str, Any]], Dict[str, Dict[str, Any]]]:
    entities = {entity["id"]: entity for entity in ir.get("entities", [])}
    panels_order = [entity["id"] for entity in ir.get("entities", []) if entity.get("kind") in CONTAINER_KINDS]
    membrane_order = [entity["id"] for entity in ir.get("entities", []) if entity.get("kind") == "membrane"]
    rank = rank_nodes(ir.get("entities", []), ir.get("edges", []))
    panel_for, membrane_for = panel_assignments(ir)
    normal = [
        entity["id"] for entity in ir.get("entities", [])
        if entity.get("kind") not in STRUCTURAL_KINDS
    ]
    boxes: Dict[str, Box] = {}
    panel_boxes: Dict[str, Box] = {}
    membrane_boxes: Dict[str, Box] = {}
    unlocated_box: Optional[Box] = None
    panel_stage = stage

    if panels_order:
        panel_count = len(panels_order)
        panel_width = stage.w / panel_count
        # Reserve a neutral region for entities whose IR has no supported
        # location. It is explicitly labeled as unasserted, never drawn as a
        # biological compartment.
        unassigned = [entity_id for entity_id in normal if entity_id not in panel_for and entity_id not in membrane_for]
        if unassigned:
            unlocated_height = clamp(stage.h * 0.20, 92.0, 150.0)
            panel_stage = Box(stage.x, stage.y, stage.w, stage.h - unlocated_height - 12)
            unlocated_box = Box(stage.x, panel_stage.bottom + 12, stage.w, unlocated_height)
        panel_top = panel_stage.y + 36
        panel_height = panel_stage.h - 44
        for index, panel_id in enumerate(panels_order):
            panel_boxes[panel_id] = Box(stage.x + index * panel_width + 4, panel_stage.y, panel_width - 8, panel_stage.h)
        for index, membrane_id in enumerate(membrane_order):
            boundary_index = min(index, max(0, panel_count - 1))
            boundary_x = stage.x + (boundary_index + 1) * panel_width
            if panel_count == 1:
                boundary_x = stage.x + stage.w - 7
            membrane_boxes[membrane_id] = Box(boundary_x - 9, panel_stage.y + 30, 18, panel_stage.h - 38)

        # Place normal nodes in their panel, or in the unlocated region.
        buckets: Dict[str, List[str]] = {panel_id: [] for panel_id in panels_order}
        loose: List[str] = []
        membrane_nodes: List[str] = []
        for entity_id in normal:
            if entity_id in membrane_for:
                membrane_nodes.append(entity_id)
            elif entity_id in panel_for:
                buckets.setdefault(panel_for[entity_id], []).append(entity_id)
            else:
                loose.append(entity_id)
        node_top = panel_top + (76.0 + 58.0 * len(membrane_nodes) if membrane_nodes else 0.0)
        node_height = max(54.0, panel_stage.bottom - 12.0 - node_top)
        for panel_id, group in buckets.items():
            group.sort(key=lambda item: (rank.get(item, 0), normal.index(item)))
            panel = panel_boxes[panel_id]
            count = len(group)
            if not count:
                continue
            max_width = min(226.0, panel.w - 34)
            columns = max(1, min(3, math.ceil(count / 5)))
            rows = math.ceil(count / columns)
            column_width = (panel.w - 28) / columns
            for index, entity_id in enumerate(group):
                entity = entities[entity_id]
                style = entity_visual(entity_id, entity, MAPPINGS)
                width, height = node_dimensions(str(entity.get("label", "")), min(column_width - 10, max_width), style["shape"])
                scale = style.get("size", 1.0)
                width *= scale
                height *= scale
                column = index % columns
                row = index // columns
                center_x = panel.x + 14 + column_width * (column + 0.5)
                center_y = node_top + (row + 0.5) * (node_height / max(rows, 1))
                boxes[entity_id] = Box(center_x - width / 2, center_y - height / 2, width, height)
        for entity_id in membrane_nodes:
            target_mem = membrane_for.get(entity_id)
            membrane = membrane_boxes.get(target_mem)
            if membrane is None:
                continue
            entity = entities[entity_id]
            width, height = 116.0, 54.0
            index = membrane_nodes.index(entity_id)
            center_y = panel_top + 22 + index * 60
            boxes[entity_id] = Box(membrane.cx - width / 2, center_y - height / 2, width, height)
        if loose and unlocated_box is not None:
            columns = max(1, min(4, math.ceil(len(loose) / 2)))
            rows = math.ceil(len(loose) / columns)
            for index, entity_id in enumerate(loose):
                entity = entities[entity_id]
                style = entity_visual(entity_id, entity, MAPPINGS)
                width, height = node_dimensions(str(entity.get("label", "")), 210.0, style["shape"])
                width *= style.get("size", 1.0)
                height *= style.get("size", 1.0)
                column, row = index % columns, index // columns
                center_x = unlocated_box.x + (column + 0.5) * unlocated_box.w / columns
                center_y = unlocated_box.y + 30 + (row + 0.5) * (unlocated_box.h - 34) / max(rows, 1)
                boxes[entity_id] = Box(center_x - width / 2, center_y - height / 2, width, height)
    else:
        # A conventional layered node-link layout. Flow goes left to right.
        flow_ids = normal or [entity_id for entity_id in entities if entity_id not in STRUCTURAL_KINDS]
        groups: Dict[int, List[str]] = {}
        for entity_id in flow_ids:
            groups.setdefault(rank.get(entity_id, 0), []).append(entity_id)
        max_rank = max(groups, default=0)
        count_columns = max_rank + 1
        column_width = stage.w / count_columns
        for column, group in sorted(groups.items()):
            group.sort(key=lambda item: flow_ids.index(item))
            max_width = min(240.0, column_width - 24)
            for row, entity_id in enumerate(group):
                entity = entities[entity_id]
                style = entity_visual(entity_id, entity, MAPPINGS)
                width, height = node_dimensions(str(entity.get("label", "")), max_width, style["shape"])
                width *= style.get("size", 1.0)
                height *= style.get("size", 1.0)
                center_x = stage.x + column_width * (column + 0.5)
                center_y = stage.y + (row + 0.5) * stage.h / max(len(group), 1)
                # Keep the node box away from the stage boundary; tall groups
                # may use the full height but never negative coordinates.
                center_y = clamp(center_y, stage.y + height / 2, stage.bottom - height / 2)
                boxes[entity_id] = Box(center_x - width / 2, center_y - height / 2, width, height)
        for index, membrane_id in enumerate(membrane_order):
            y = stage.y + stage.h * (index + 1) / (len(membrane_order) + 1)
            membrane_boxes[membrane_id] = Box(stage.x, y - 8, stage.w, 16)
        if not panels_order and membrane_order:
            for entity_id in normal:
                if entity_id in membrane_for and membrane_for[entity_id] in membrane_boxes:
                    membrane = membrane_boxes[membrane_for[entity_id]]
                    box = boxes.get(entity_id)
                    if box:
                        boxes[entity_id] = Box(box.x, membrane.cy - box.h / 2, box.w, box.h)
    return Layout(boxes, panel_boxes, membrane_boxes, unlocated_box, panel_stage), panel_for, membrane_for


def draw_panel(canvas: SvgCanvas, entity_id: str, entity: Dict[str, Any], box: Box, encoding: str) -> None:
    group = ET.SubElement(canvas.layers["compartments"], "{http://www.w3.org/2000/svg}g", {
        "id": f"entity-{entity_id}", "data-kind": str(entity.get("kind", "")),
        "data-label": str(entity.get("label", "")), "data-source-ids": source_ids(entity),
    })
    if encoding:
        group.set("data-encoding-ids", encoding)
    ET.SubElement(group, "{http://www.w3.org/2000/svg}rect", {
        "x": f"{box.x:g}", "y": f"{box.y:g}", "width": f"{box.w:g}", "height": f"{box.h:g}",
        "rx": "12", "fill": PANEL_FILL, "stroke": PANEL_STROKE, "stroke-width": "1.4",
    })
    lines = wrap_label(str(entity.get("label", "")), max(80.0, box.w - 30.0), max_lines=3)
    canvas.text(group, box.x + 14, box.y + 22, lines, size=14, weight="600")


def draw_membrane(canvas: SvgCanvas, entity_id: str, entity: Dict[str, Any], box: Box, encoding: str) -> None:
    group = ET.SubElement(canvas.layers["membranes"], "{http://www.w3.org/2000/svg}g", {
        "id": f"entity-{entity_id}", "data-kind": "membrane",
        "data-label": str(entity.get("label", "")), "data-source-ids": source_ids(entity),
    })
    if encoding:
        group.set("data-encoding-ids", encoding)
    ET.SubElement(group, "{http://www.w3.org/2000/svg}rect", {
        "x": f"{box.x:g}", "y": f"{box.y:g}", "width": f"{box.w:g}", "height": f"{box.h:g}",
        "fill": "#94a3b8", "stroke": "#475569", "stroke-width": "1.2",
    })
    canvas.text(
        group, box.cx, box.cy,
        wrap_label(str(entity.get("label", "")), max(28.0, box.h - 20.0), 1),
        size=9.5, fill="#ffffff", anchor="middle",
        extra={"transform": f"rotate(-90 {box.cx:g} {box.cy:g})"},
    )


def draw_node(canvas: SvgCanvas, entity_id: str, entity: Dict[str, Any], box: Box, encoding: str) -> None:
    style = entity_visual(entity_id, entity, MAPPINGS)
    group = ET.SubElement(canvas.layers["entities"], "{http://www.w3.org/2000/svg}g", {
        "id": f"entity-{entity_id}", "data-kind": str(entity.get("kind", "")),
        "data-label": str(entity.get("label", "")), "data-source-ids": source_ids(entity),
        "data-shape": str(style["shape"]),
    })
    if encoding:
        group.set("data-encoding-ids", encoding)
    common = {
        "fill": str(style["fill"]), "stroke": str(style["stroke"]), "stroke-width": "2.0",
    }
    dash = style.get("dash")
    if dash:
        common["stroke-dasharray"] = str(dash)
    if style.get("opacity") is not None:
        common["opacity"] = f"{float(style['opacity']):g}"
    shape = style["shape"]
    if shape == "circle":
        ET.SubElement(group, "{http://www.w3.org/2000/svg}circle", {
            **common, "cx": f"{box.cx:g}", "cy": f"{box.cy:g}", "r": f"{min(box.w, box.h) / 2:g}",
        })
    elif shape == "ellipse":
        ET.SubElement(group, "{http://www.w3.org/2000/svg}ellipse", {
            **common, "cx": f"{box.cx:g}", "cy": f"{box.cy:g}", "rx": f"{box.w / 2:g}", "ry": f"{box.h / 2:g}",
        })
    elif shape == "hexagon":
        points = " ".join(
            f"{x:g},{y:g}" for x, y in (
                (box.x + 16, box.y), (box.right - 16, box.y), (box.right, box.cy),
                (box.right - 16, box.bottom), (box.x + 16, box.bottom), (box.x, box.cy),
            )
        )
        ET.SubElement(group, "{http://www.w3.org/2000/svg}polygon", {**common, "points": points})
    else:
        ET.SubElement(group, "{http://www.w3.org/2000/svg}rect", {
            **common, "x": f"{box.x:g}", "y": f"{box.y:g}", "width": f"{box.w:g}", "height": f"{box.h:g}",
            "rx": "8" if shape == "roundrect" else "2",
        })
    if style.get("double"):
        ET.SubElement(group, "{http://www.w3.org/2000/svg}rect", {
            "x": f"{box.x + 3:g}", "y": f"{box.y + 3:g}", "width": f"{max(1, box.w - 6):g}",
            "height": f"{max(1, box.h - 6):g}", "rx": "7", "fill": "none",
            "stroke": str(style["stroke"]), "stroke-width": "1", "opacity": "0.65",
        })
    lines = wrap_label(str(entity.get("label", "")), max(26.0, box.w - 18.0))
    line_height = 15.0
    start_y = box.cy - (len(lines) - 1) * line_height / 2 + 4
    canvas.text(group, box.cx, start_y, lines, size=12.5, anchor="middle", line_height=line_height)


def port_points(source: Box, target: Box) -> Tuple[Tuple[float, float], Tuple[float, float], bool]:
    dx, dy = target.cx - source.cx, target.cy - source.cy
    if dx >= 0 and target.x >= source.right + 8:
        return (source.right, source.cy), (target.x, target.cy), False
    if dx < 0 and target.right <= source.x - 8:
        return (source.x, source.cy), (target.right, target.cy), False
    if dy >= 0:
        return (source.cx, source.bottom), (target.cx, target.y), False
    return (source.cx, source.y), (target.cx, target.bottom), False


def edge_path(source: Box, target: Box, feedback: bool, lane: float = 0.0) -> Tuple[str, Tuple[float, float]]:
    start, end, _ = port_points(source, target)
    sx, sy = start
    tx, ty = end
    if feedback or abs(tx - sx) < 34:
        if feedback:
            bend = 48.0 + lane * 12.0
            path = f"M {sx:g} {sy:g} C {sx + 20:g} {sy + bend:g}, {tx - 20:g} {ty + bend:g}, {tx:g} {ty:g}"
            return path, ((sx + tx) / 2, (sy + ty) / 2 + bend * 0.35)
        path = f"M {sx:g} {sy:g} L {sx:g} {(sy + ty) / 2:g} L {tx:g} {(sy + ty) / 2:g} L {tx:g} {ty:g}"
        return path, ((sx + tx) / 2, (sy + ty) / 2)
    mid = (sx + tx) / 2
    path = f"M {sx:g} {sy:g} L {mid:g} {sy:g} L {mid:g} {ty:g} L {tx:g} {ty:g}"
    return path, (mid, (sy + ty) / 2)


def draw_edge(
    canvas: SvgCanvas,
    edge: Dict[str, Any],
    source_box: Box,
    target_box: Box,
    encoding: str,
    feedback: bool,
    lane: float,
) -> None:
    edge_id, kind = str(edge["id"]), str(edge.get("kind", ""))
    style = edge_visual(edge_id, kind, EDGE_MAPPINGS)
    group = ET.SubElement(canvas.layers["edges"], "{http://www.w3.org/2000/svg}g", {
        "id": f"edge-{edge_id}", "data-kind": kind, "data-source-ids": source_ids(edge),
        "data-marker-shape": str(style.get("marker") or "none"),
    })
    if encoding:
        group.set("data-encoding-ids", encoding)
    if kind == "transport" and isinstance(edge.get("transport"), dict):
        group.set("data-from-location", str(edge["transport"].get("from_location", "")))
        group.set("data-to-location", str(edge["transport"].get("to_location", "")))
    path_data, label_pos = edge_path(source_box, target_box, feedback, lane)
    marker = style.get("marker")
    directed = bool(edge.get("directed"))
    attributes = {
        "d": path_data, "fill": "none", "stroke": str(style["stroke"]),
        "stroke-width": f"{float(style['width']):g}", "stroke-linecap": "round",
        "stroke-linejoin": "round",
    }
    if style.get("dash"):
        attributes["stroke-dasharray"] = str(style["dash"])
    if style.get("opacity") is not None:
        attributes["opacity"] = f"{float(style['opacity']):g}"
    if directed and marker:
        marker_id = canvas.marker(str(marker), str(style["stroke"]))
        marker_attr = "marker-start" if edge.get("direction") == "target_to_source" else "marker-end"
        attributes[marker_attr] = f"url(#{marker_id})"
        if kind in {"activation", "inhibition"}:
            attributes["data-marker-shape"] = "arrow" if kind == "activation" else "bar"
    ET.SubElement(group, "{http://www.w3.org/2000/svg}path", attributes)
    label = ""
    if kind == "modification" and isinstance(edge.get("modification"), dict):
        label = str(edge["modification"].get("type", ""))
        if edge["modification"].get("site"):
            label += " (" + str(edge["modification"]["site"]) + ")"
    elif kind == "transport" and isinstance(edge.get("transport"), dict):
        label = "transport"
    elif kind in EDGE_LABEL_KINDS:
        label = kind.replace("_", " ")
    if label:
        canvas.text(group, label_pos[0], label_pos[1] - 5, [label], size=10.5, fill=str(style["stroke"]),
                    anchor="middle")


def draw_legend(canvas: SvgCanvas, ir: Dict[str, Any], panel: Box) -> None:
    mappings = ir.get("visual_mappings", [])
    if not mappings:
        return
    group = canvas.layers["legend"]
    canvas.text(group, panel.x + 8, panel.y + 18, ["Legend / data encodings"], size=14, weight="700")
    y = panel.y + 44
    item_width = panel.w - 16
    for mapping in mappings:
        title = str(mapping.get("legend_title", ""))
        canvas.text(group, panel.x + 8, y, wrap_label(title, item_width, 2), size=11.5, weight="600", fill="#334155")
        y += 22
        for item in mapping.get("legend_items", []):
            visual = item.get("visual") if isinstance(item.get("visual"), dict) else {}
            item_group = ET.SubElement(group, "{http://www.w3.org/2000/svg}g", {
                "id": f"legend-item-{item.get('id')}", "data-mapping-id": str(mapping.get("id", "")),
                "data-source-ids": source_ids(mapping),
            })
            sample_y = y + 8
            channel = mapping.get("channel")
            color = str(visual.get("stroke") or visual.get("color") or "#334155")
            if channel in {"fill", "shape"}:
                fill = str(visual.get("fill") or color)
                ET.SubElement(item_group, "{http://www.w3.org/2000/svg}rect", {
                    "x": f"{panel.x + 8:g}", "y": f"{sample_y - 7:g}", "width": "28", "height": "14",
                    "fill": fill, "stroke": color, "stroke-width": "1.2", "rx": "3",
                })
            elif channel == "node_size":
                ET.SubElement(item_group, "{http://www.w3.org/2000/svg}circle", {
                    "cx": f"{panel.x + 22:g}", "cy": f"{sample_y:g}", "r": "6",
                    "fill": str(visual.get("fill") or "#dbeafe"), "stroke": color, "stroke-width": "1.2",
                })
            else:
                marker_shape = visual.get("data-marker-shape") or visual.get("marker_end") or visual.get("marker")
                attributes = {
                    "x1": f"{panel.x + 8:g}", "y1": f"{sample_y:g}", "x2": f"{panel.x + 36:g}",
                    "y2": f"{sample_y:g}", "stroke": color, "stroke-width": str(visual.get("stroke-width") or "2"),
                }
                if visual.get("dash") or visual.get("stroke-dasharray"):
                    attributes["stroke-dasharray"] = str(visual.get("dash") or visual.get("stroke-dasharray"))
                if marker_shape in {"arrow", "bar", "diamond", "open"}:
                    attributes["marker-end"] = f"url(#{canvas.marker(str(marker_shape), color)})"
                ET.SubElement(item_group, "{http://www.w3.org/2000/svg}line", attributes)
            label_lines = wrap_label(str(item.get("label", "")), max(40.0, item_width - 46.0), 3)
            canvas.text(item_group, panel.x + 46, y + 12, label_lines, size=10.8, fill=INK)
            y += max(26.0, 14.0 + len(label_lines) * 12.0)
        y += 10


def build(ir: Dict[str, Any], width: Optional[str], height: Optional[str], title: Optional[str]) -> SvgCanvas:
    errors = validate_document(ir, strict=True)
    if errors:
        raise BuildError("strict IR validation failed: " + "; ".join(errors[:8]))
    width_literal, height_literal, view = parse_canvas(ir, width, height)
    case_id = str(ir["case_id"])
    figure_title = title or str(ir.get("figure_title") or ir.get("title") or case_id)
    canvas = SvgCanvas(width_literal, height_literal, view, figure_title, case_id)
    canvas.root.insert(2, ET.Element("{http://www.w3.org/2000/svg}metadata"))
    canvas.root[2].text = json.dumps({"case_id": case_id, "generator": "build_svg.py", "schema_version": "1.0"}, ensure_ascii=False)
    mappings = ir.get("visual_mappings", [])
    legend_width = LEGEND_WIDTH if mappings else 0
    stage = Box(STAGE_MARGIN, TOP, max(320.0, view[2] - STAGE_MARGIN * 2 - legend_width), max(280.0, view[3] - TOP - BOTTOM))
    entities = {entity["id"]: entity for entity in ir.get("entities", [])}
    edge_mappings, entity_mappings = mapping_lookup(ir)
    global MAPPINGS, EDGE_MAPPINGS
    MAPPINGS, EDGE_MAPPINGS = entity_mappings, edge_mappings
    layout, panel_for, membrane_for = make_layout(ir, stage, view[2])
    # Render structural groups first, then edges behind nodes, then nodes.
    for entity_id, box in layout.panels.items():
        draw_panel(canvas, entity_id, entities[entity_id], box, " ".join(m.get("id", "") for m in entity_mappings.get(entity_id, []) if m.get("id")))
    for entity_id, box in layout.membranes.items():
        draw_membrane(canvas, entity_id, entities[entity_id], box, " ".join(m.get("id", "") for m in entity_mappings.get(entity_id, []) if m.get("id")))
    loop_edges = {edge_id for loop in ir.get("topology", {}).get("feedback_loops", []) for edge_id in loop.get("edge_ids", [])}
    for lane, edge in enumerate(ir.get("edges", [])):
        source, target = edge.get("source"), edge.get("target")
        source_box = layout.boxes.get(source) or layout.panels.get(source) or layout.membranes.get(source)
        target_box = layout.boxes.get(target) or layout.panels.get(target) or layout.membranes.get(target)
        if source_box is None or target_box is None:
            raise BuildError(f"cannot place edge {edge.get('id')!r}: source or target has no layout box")
        encoding = " ".join(m.get("id", "") for m in edge_mappings.get(str(edge.get("id")), []) if m.get("id"))
        draw_edge(canvas, edge, source_box, target_box, encoding, str(edge.get("id")) in loop_edges, lane)
    for entity_id, box in layout.boxes.items():
        draw_node(canvas, entity_id, entities[entity_id], box, " ".join(m.get("id", "") for m in entity_mappings.get(entity_id, []) if m.get("id")))
    if layout.unlocated:
        # This is an annotation region, not an evidenced compartment.
        ET.SubElement(canvas.layers["labels"], "{http://www.w3.org/2000/svg}rect", {
            "x": f"{layout.unlocated.x:g}", "y": f"{layout.unlocated.y:g}", "width": f"{layout.unlocated.w:g}",
            "height": f"{layout.unlocated.h:g}", "rx": "8", "fill": "#fff7ed", "stroke": "#fdba74", "stroke-dasharray": "6 4",
        })
        canvas.text(canvas.layers["labels"], layout.unlocated.x + 12, layout.unlocated.y + 18, ["Location not asserted in IR"], size=10.5, fill="#9a3412")
    canvas.text(canvas.layers["labels"], STAGE_MARGIN, view[3] - 20, [
        f"Evidence-bound IR · {len(entities)} "
        f"{'entity' if len(entities) == 1 else 'entities'} · {len(ir.get('edges', []))} "
        f"{'edge' if len(ir.get('edges', [])) == 1 else 'edges'} · "
        f"{len(ir.get('uncertainties', []))} uncertainty "
        f"{'record' if len(ir.get('uncertainties', [])) == 1 else 'records'}"
    ], size=10.5, fill=MUTED)
    if mappings:
        draw_legend(canvas, ir, Box(view[2] - legend_width + 12, stage.y, legend_width - 24, stage.h))
    return canvas


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ir", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--width", help="exact root width literal (default: IR canvas width)")
    parser.add_argument("--height", help="exact root height literal (default: IR canvas height)")
    parser.add_argument("--title", help="editable figure title (default: IR figure_title/title/case_id)")
    parser.add_argument("--report", type=Path, help="optional layout report JSON")
    parser.add_argument("--force", action="store_true", help="replace an existing output")
    args = parser.parse_args(argv)
    try:
        ir = load_json(args.ir)
        if not isinstance(ir, dict):
            raise BuildError("IR root must be an object")
        if args.output.exists() and not args.force:
            raise BuildError(f"output exists; pass --force to replace {args.output}")
        args.output.parent.mkdir(parents=True, exist_ok=True)
        canvas = build(ir, args.width, args.height, args.title)
        fd, temporary_name = tempfile.mkstemp(prefix=args.output.name + ".", suffix=".tmp", dir=str(args.output.parent))
        os.close(fd)
        temporary = Path(temporary_name)
        try:
            data = canvas.write(temporary)
            errors: List[str] = []
            root = parse_svg(temporary, errors)
            if root is not None:
                validate_svg_document(root, ir, [], canvas.width_literal, canvas.height_literal, errors)
            if errors:
                raise BuildError("generated SVG self-validation failed: " + "; ".join(errors[:8]))
            os.replace(temporary, args.output)
        finally:
            if temporary.exists():
                temporary.unlink()
        digest = hashlib.sha256(data).hexdigest()
        report = {
            "status": "success", "case_id": ir.get("case_id"), "output": str(args.output),
            "sha256": digest, "bytes": len(data), "width": canvas.width_literal, "height": canvas.height_literal,
            "canvas_viewBox": list(canvas_root_view(canvas)),
            "entities": len(ir.get("entities", [])), "edges": len(ir.get("edges", [])),
            "layers": ["layer-compartments", "layer-membranes", "layer-edges", "layer-entities", "layer-labels", "layer-legend"],
            "warnings": [
                "Auto-layout is a starting draft; inspect text fit, crossings, membrane placement and biological meaning.",
                "No scientific statement, source locator or export was created by this compiler.",
            ] + (["The IR has no visual mappings; the legend is empty."] if not ir.get("visual_mappings") else []),
            "self_validation": "strict IR and SVG/IR checks passed",
        }
        if args.report:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False))
        return 0
    except (BuildError, OSError, UnicodeError, json.JSONDecodeError) as exc:
        print(f"build_svg: ERROR: {exc}", file=sys.stderr)
        return 2


def canvas_root_view(canvas: SvgCanvas) -> Tuple[float, float, float, float]:
    return canvas.vx, canvas.vy, canvas.vw, canvas.vh


# Mutable module-level mapping indexes are initialized by build(). Keeping them
# local to the rendering helpers makes the compiler usable from tests without
# duplicating the visual style logic.
MAPPINGS: Dict[str, List[Dict[str, Any]]] = {}
EDGE_MAPPINGS: Dict[str, List[Dict[str, Any]]] = {}


if __name__ == "__main__":
    sys.exit(main())
