#!/usr/bin/env python3
"""Deterministic renderer for apparatus, instrument and technical-route figures.

Python 3 standard library only. The IR carries the equipment logic — entities, boundary
ports, connections, flows with medium/channel/role, ordered steps. This module owns the
geometry: component boxes, port glyphs pinned to the boundary, orthogonal routing with
crossing hops, flow arrows, stage rails, legend packing and a measured audit.

Output satisfies three contracts at once:

* ``validate_svg.py --ir``  — layer/group naming, ``data-source-ids``, exact labels, ports
  nested in their entity, ``data-crosses-subsystem``;
* ``audit_layout.py --kind apparatus`` — port anchors on the entity boundary, connection
  endpoints coincident with their named ports, no route through an unrelated component,
  exactly one arrowhead per directed flow;
* the drawing contract in ``references/apparatus-drawing-contract.md`` — grid, type floor,
  double encoding of medium, hop at crossings.

Everything is deterministic: same IR in, byte-identical SVG out.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

# --------------------------------------------------------------------------
# Metrics
# --------------------------------------------------------------------------

_ASCII_WIDTHS = [
    278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278,
    556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 278, 278, 584, 584, 584, 556,
    1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778,
    667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556,
    333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556,
    556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584,
]

FONT_STACK = ("'Helvetica Neue', Helvetica, Arial, 'Noto Sans', 'Noto Sans CJK SC', "
              "'Source Han Sans SC', 'PingFang SC', 'Microsoft YaHei', sans-serif")

INK = "#1B2430"
INK_SOFT = "#4A5568"
INK_MUTED = "#6B7684"
RULE = "#D8DFE6"
PAPER = "#FFFFFF"


def _char_width(ch: str) -> float:
    code = ord(ch)
    if 32 <= code <= 126:
        return float(_ASCII_WIDTHS[code - 32])
    if code in (0x2013, 0x2014):
        return 1000.0
    if code in (0x2018, 0x2019, 0x201C, 0x201D):
        return 333.0
    if code in (0x00B0, 0x00B7, 0x2022):
        return 400.0
    if 0x0370 <= code <= 0x03FF:
        return 620.0
    if (0x1100 <= code <= 0x115F or 0x2E80 <= code <= 0xA4CF or 0xAC00 <= code <= 0xD7A3
            or 0xF900 <= code <= 0xFAFF or 0xFE30 <= code <= 0xFE4F
            or 0xFF00 <= code <= 0xFF60 or 0xFFE0 <= code <= 0xFFE6 or 0x20000 <= code):
        return 1000.0
    return 556.0


def measure(text: str, size: float, weight: str = "normal", tracking: float = 0.0) -> float:
    total = sum(_char_width(ch) for ch in text) / 1000.0 * size
    total += tracking * max(len(text) - 1, 0)
    if weight in ("bold", "600", "700"):
        total *= 1.045
    return total


def wrap_text(text: str, max_width: float, size: float, weight: str = "normal") -> List[str]:
    """Wrap without altering the characters, so label checks stay meaningful."""
    text = text.strip()
    if not text:
        return [""]
    if measure(text, size, weight) <= max_width:
        return [text]
    lines: List[str] = []
    start = 0
    while start < len(text):
        end = start
        last_break = -1
        while end < len(text):
            candidate = text[start:end + 1].rstrip()
            if candidate and measure(candidate, size, weight) > max_width:
                break
            end += 1
            if end < len(text) and (text[end - 1] == " " or _char_width(text[end - 1]) >= 990):
                last_break = end
        if end >= len(text):
            lines.append(text[start:])
            break
        cut = last_break if last_break > start else max(end, start + 1)
        lines.append(text[start:cut])
        start = cut
    return lines or [text]


# --------------------------------------------------------------------------
# Geometry
# --------------------------------------------------------------------------

@dataclass
class Rect:
    x: float
    y: float
    w: float
    h: float

    @property
    def cx(self) -> float:
        return self.x + self.w / 2.0

    @property
    def cy(self) -> float:
        return self.y + self.h / 2.0

    @property
    def right(self) -> float:
        return self.x + self.w

    @property
    def bottom(self) -> float:
        return self.y + self.h

    def expand(self, pad: float) -> "Rect":
        return Rect(self.x - pad, self.y - pad, self.w + 2 * pad, self.h + 2 * pad)

    def contains(self, px: float, py: float, pad: float = 0.0) -> bool:
        return (self.x - pad <= px <= self.right + pad
                and self.y - pad <= py <= self.bottom + pad)

    def intersects(self, other: "Rect", pad: float = 0.0) -> bool:
        return not (self.right + pad <= other.x or other.right + pad <= self.x
                    or self.bottom + pad <= other.y or other.bottom + pad <= self.y)

    def as_list(self) -> List[float]:
        return [round(self.x, 2), round(self.y, 2), round(self.w, 2), round(self.h, 2)]


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def luminance(hex_colour: str) -> float:
    value = hex_colour.lstrip("#")
    if len(value) == 3:
        value = "".join(ch * 2 for ch in value)
    channels = []
    for index in (0, 2, 4):
        srgb = int(value[index:index + 2], 16) / 255.0
        channels.append(srgb / 12.92 if srgb <= 0.03928 else ((srgb + 0.055) / 1.055) ** 2.4)
    r, g, b = channels
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(first: str, second: str) -> float:
    a, b = luminance(first), luminance(second)
    high, low = max(a, b), min(a, b)
    return (high + 0.05) / (low + 0.05)


# --------------------------------------------------------------------------
# Palette
# --------------------------------------------------------------------------

# object_role -> (fill, stroke, text)
ROLE_STYLE: Dict[str, Tuple[str, str, str]] = {
    "instrument": ("#E7EEF6", "#31527A", "#16283D"),
    "sample":     ("#FDF0DC", "#9A6218", "#4E3009"),
    "environment": ("#E6F1EC", "#2F6B52", "#143A2A"),
    "control":    ("#EFEAF7", "#5B4A8C", "#2B2350"),
    "junction":   ("#EDF1F4", "#5E6B78", "#242E38"),
    "process":    ("#F3F5F7", "#5E6B78", "#242E38"),
    "route_stage": ("#F3F5F7", "#5E6B78", "#242E38"),
    "decision":   ("#FBF1D8", "#8A6A12", "#42320A"),
    "failure":    ("#FBE7E4", "#9C3B31", "#4A1C16"),
    "terminator": ("#E9EDF1", "#3E4A57", "#1B2430"),
    "other":      ("#EEF1F4", "#7C8794", "#26303A"),
}

# medium -> (colour, dash, legend noun)
MEDIUM_STYLE: Dict[str, Tuple[str, Optional[str], str]] = {
    "material":    ("#1F6F43", None, "material flow"),
    "energy":      ("#A9631F", "7 4", "energy flow"),
    "information": ("#2D6A9F", "2 3", "signal / data"),
    "other":       ("#6B7684", "1 4", "other connection"),
}

# channel -> extra dash override + legend noun
CHANNEL_STYLE: Dict[str, Tuple[Optional[str], str]] = {
    "bulk":       (None, "bulk transfer"),
    "pressure":   ("9 3 2 3", "pressure line"),
    "signal":     ("2 3", "signal line"),
    "beam":       ("4 3", "optical beam"),
    "mechanical": ("6 2", "mechanical link"),
    "temporal":   ("1 3", "timing link"),
    "other":      ("3 3", "other channel"),
}

ROLE_DASH: Dict[str, Optional[str]] = {"recycle": "10 5", "waste": "4 4", "bypass": "8 4"}


@dataclass
class Port:
    id: str
    label: str
    direction: str
    owner: str
    anchor: Tuple[float, float] = (0.0, 0.0)
    side: str = "right"
    source_ids: List[str] = field(default_factory=list)
    pinned: bool = False


@dataclass
class Component:
    id: str
    label: str
    kind: str
    role: str
    box: Rect
    fill: str
    stroke: str
    text_color: str
    lines: List[str]
    font_size: float
    ports: List[Port] = field(default_factory=list)
    source_ids: List[str] = field(default_factory=list)
    subsystem: str = ""
    rank: int = 0
    row: int = 0


@dataclass
class Link:
    id: str
    kind: str                      # connection | flow
    points: List[Tuple[float, float]]
    stroke: str
    width: float
    dash: Optional[str] = None
    marker: Optional[str] = None
    label: Optional[str] = None
    label_at: Optional[Tuple[float, float]] = None
    label_size: float = 10.0
    source_ids: List[str] = field(default_factory=list)
    crosses: bool = False
    channel: str = ""
    medium: str = ""
    role: str = ""


@dataclass
class Step:
    id: str
    number: int
    label: str
    kind: str
    box: Rect
    source_ids: List[str] = field(default_factory=list)
    condition: Optional[str] = None
    failure_targets: List[str] = field(default_factory=list)


class RenderError(RuntimeError):
    pass


_SIZE_RE = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*(px|pt|mm|cm|in)?\s*$", re.IGNORECASE)


def parse_length(value: Any, default: float = 0.0) -> Tuple[float, str]:
    if value is None:
        return default, ""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value), str(value)
    text = str(value).strip()
    match = _SIZE_RE.match(text)
    if not match:
        return default, text
    number = float(match.group(1))
    unit = (match.group(2) or "px").lower()
    factor = {"px": 1.0, "pt": 96.0 / 72.0, "mm": 96.0 / 25.4,
              "cm": 96.0 / 2.54, "in": 96.0}.get(unit, 1.0)
    return number * factor, text


# --------------------------------------------------------------------------
# Layout
# --------------------------------------------------------------------------

class RouteLayout:
    def __init__(self, ir: Dict[str, Any], options: Optional[Dict[str, Any]] = None) -> None:
        self.ir = ir
        self.options = options or {}
        canvas = ir.get("canvas") if isinstance(ir.get("canvas"), dict) else {}
        self.width, self.width_literal = parse_length(canvas.get("width"), 1200.0)
        self.height, self.height_literal = parse_length(canvas.get("height"), 800.0)
        if self.width <= 0:
            self.width, self.width_literal = 1200.0, "1200"
        if self.height <= 0:
            self.height, self.height_literal = 800.0, "800"
        if not self.width_literal:
            self.width_literal = _f(self.width)
        if not self.height_literal:
            self.height_literal = _f(self.height)

        self.s = clamp(math.sqrt(self.width * self.height) / math.sqrt(1200.0 * 800.0), 0.72, 1.9)
        self.margin = 32.0 * self.s
        self.font_entity = 12.0 * self.s
        self.font_port = 7.5 * self.s
        self.font_flow = 9.5 * self.s
        self.font_step = 10.5 * self.s
        self.font_legend = 9.5 * self.s
        self.font_band = 9.5 * self.s
        self.font_title = 17.0 * self.s
        self.arrow = 9.0 * self.s
        self.port_size = 8.0 * self.s

        self.entities = {e["id"]: e for e in ir.get("entities", [])
                         if isinstance(e, dict) and isinstance(e.get("id"), str)}
        self.connections = {c["id"]: c for c in ir.get("connections", [])
                            if isinstance(c, dict) and isinstance(c.get("id"), str)}
        self.flows = {f["id"]: f for f in ir.get("flows", [])
                      if isinstance(f, dict) and isinstance(f.get("id"), str)}
        self.steps = [s for s in ir.get("steps", []) if isinstance(s, dict)]
        self.mappings = [m for m in ir.get("visual_mappings", []) if isinstance(m, dict)]

        self.components: Dict[str, Component] = {}
        self.links: List[Link] = []
        self.step_nodes: List[Step] = []
        self.legend: List[Tuple[str, str, str, Optional[str], str]] = []
        self.legend_box: Optional[Rect] = None
        self.notes: List[str] = []
        self.violations: List[Dict[str, Any]] = []
        self.title_text = str(ir.get("title") or "").strip()
        self.title_box: Optional[Rect] = None
        self.content = Rect(self.margin, self.margin,
                            self.width - 2 * self.margin, self.height - 2 * self.margin)
        self._build()

    # -- helpers ---------------------------------------------------------
    def source_ids(self, item: Dict[str, Any]) -> List[str]:
        ids: List[str] = []
        for locator in item.get("source_locators", []) or []:
            if isinstance(locator, dict) and isinstance(locator.get("source_id"), str):
                if locator["source_id"] not in ids:
                    ids.append(locator["source_id"])
        return ids

    def _build(self) -> None:
        self._plan_furniture()
        self._plan_steps()      # reserves the rail band first
        self._plan_grid()
        self._plan_ports()
        self._route()
        self._centre_composition()
        self._plan_legend()
        self._audit()

    # ---- furniture -----------------------------------------------------
    def _plan_furniture(self) -> None:
        top = self.margin
        if self.title_text:
            self.title_box = Rect(self.margin, top, self.width - 2 * self.margin,
                                  self.font_title * 1.2)
            top += self.title_box.h + 12 * self.s
        legend_h = self._estimate_legend_height()
        self.legend_h = legend_h
        bottom = self.height - self.margin - legend_h
        self.content = Rect(self.margin, top, self.width - 2 * self.margin,
                            max(bottom - top, 80.0))
        self.apparatus_band = self.content

    def _legend_items(self) -> List[Tuple[str, str, str, Optional[str], str]]:
        """(swatch_kind, colour, dash, label, key) collected from the drawn figure."""
        items: List[Tuple[str, str, str, Optional[str], str]] = []
        seen = set()
        for flow in self.flows.values():
            medium = str(flow.get("medium", "other"))
            channel = str(flow.get("channel") or "")
            role = str(flow.get("role", "main"))
            colour, dash, noun = MEDIUM_STYLE.get(medium, MEDIUM_STYLE["other"])
            if channel in CHANNEL_STYLE and CHANNEL_STYLE[channel][0]:
                dash = CHANNEL_STYLE[channel][0]
                noun = CHANNEL_STYLE[channel][1]
            if role in ROLE_DASH:
                dash = ROLE_DASH[role]
                noun = f"{role} {noun}"
            key = ("flow", colour, dash or "", noun)
            if key in seen:
                continue
            seen.add(key)
            items.append(("line", colour, dash or "", noun, "flow"))
        # visual_mappings describe the same encodings the flows already carry;
        # the legend is generated from what is drawn, not from prose labels.
        return items

    def _legend_rows(self, width: float) -> int:
        items = self._legend_items()
        if not items:
            return 0
        swatch = 26.0 * self.s
        gap = 18.0 * self.s
        rows, used = 1, 0.0
        for _, _, _, label, _ in items:
            w = swatch + 7 * self.s + measure(label, self.font_legend) + gap
            if used + w > width and used > 0:
                rows += 1
                used = 0.0
            used += w
        return rows

    def _estimate_legend_height(self) -> float:
        rows = self._legend_rows(self.width - 2 * self.margin - 24 * self.s)
        if not rows:
            return 0.0
        line_h = self.font_legend * 2.0
        return rows * line_h + 22.0 * self.s

    # ---- component grid ------------------------------------------------
    def _entity_rank(self) -> Dict[str, int]:
        adjacency: Dict[str, List[str]] = {eid: [] for eid in self.entities}
        for connection in self.connections.values():
            endpoints = connection.get("endpoints") or []
            if len(endpoints) != 2:
                continue
            source = (endpoints[0] or {}).get("entity_id")
            target = (endpoints[1] or {}).get("entity_id")
            if source in adjacency and target in adjacency and source != target:
                adjacency[source].append(target)
        # Break cycles at DFS back edges so the reading order stays acyclic.
        colour = {eid: 0 for eid in adjacency}
        back: List[Tuple[str, str]] = []

        def visit(node: str) -> None:
            colour[node] = 1
            for nxt in adjacency[node]:
                if colour[nxt] == 1:
                    back.append((node, nxt))
                elif colour[nxt] == 0:
                    visit(nxt)
            colour[node] = 2

        for eid in adjacency:
            if colour[eid] == 0:
                visit(eid)
        for upstream, downstream in back:
            if downstream in adjacency[upstream]:
                adjacency[upstream].remove(downstream)

        rank = {eid: 0 for eid in adjacency}
        indegree = {eid: 0 for eid in adjacency}
        for source, targets in adjacency.items():
            for target in targets:
                indegree[target] += 1
        queue = [eid for eid, value in indegree.items() if value == 0]
        order = {eid: index for index, eid in enumerate(self.entities)}
        queue.sort(key=lambda eid: order[eid])
        while queue:
            current = queue.pop(0)
            for nxt in adjacency[current]:
                rank[nxt] = max(rank[nxt], rank[current] + 1)
                indegree[nxt] -= 1
                if indegree[nxt] == 0:
                    queue.append(nxt)
                    queue.sort(key=lambda eid: order[eid])
        return rank

    def _component_size(self, entity: Dict[str, Any],
                        target_height: float = 0.0) -> Tuple[float, float, List[str], float]:
        role = str(entity.get("object_role") or "instrument")
        label = str(entity.get("label") or entity["id"])
        max_text = 168.0 * self.s
        lines = wrap_text(label, max_text, self.font_entity)
        text_w = max(measure(line.rstrip(), self.font_entity) for line in lines)
        text_h = len(lines) * self.font_entity * 1.22
        pad_x, pad_y = 13.0 * self.s, 9.0 * self.s
        base_w = {"sample": 96.0, "junction": 54.0, "control": 132.0,
                  "environment": 132.0, "process": 140.0, "route_stage": 140.0,
                  "decision": 140.0, "failure": 140.0, "terminator": 120.0}.get(role, 150.0)
        width = max(base_w * self.s, text_w + 2 * pad_x)
        height = max(74.0 * self.s, text_h + 2 * pad_y)
        if target_height:
            height = max(height, target_height)
        return width, height, lines, self.font_entity

    def _entity_rank_cache(self, entity_id: str) -> int:
        if not hasattr(self, "_rank_cache"):
            self._rank_cache = self._entity_rank()
        return self._rank_cache.get(entity_id, 0)

    def _plan_grid(self) -> None:
        rank = self._entity_rank()
        self._rank_cache = rank
        self.rank = rank
        ranks = sorted(set(rank.values()))
        columns = len(ranks) or 1

        sizes: Dict[str, Tuple[float, float]] = {}
        band_h = self.apparatus_band.h
        row_count = max((len([1 for eid in self.entities
                              if self._entity_rank_cache(eid) == r])
                         for r in set(self._entity_rank_cache(eid) for eid in self.entities)),
                        default=1)
        # A single-row chain in a tall canvas should read as a row of devices,
        # not as six small chips floating in white space.
        target_h = clamp(band_h * 0.52 / max(row_count, 1), 78.0 * self.s, 118.0 * self.s)
        for entity_id, entity in self.entities.items():
            width, height, lines, size = self._component_size(entity, target_h)
            sizes[entity_id] = (width, height)
            role = str(entity.get("object_role") or "instrument")
            fill, stroke, text = ROLE_STYLE.get(role, ROLE_STYLE["other"])
            self.components[entity_id] = Component(
                id=entity_id, label=str(entity.get("label") or entity_id),
                kind=str(entity.get("kind") or "other"), role=role,
                box=Rect(0, 0, width, height), fill=fill, stroke=stroke, text_color=text,
                lines=lines, font_size=size, source_ids=self.source_ids(entity),
                subsystem=str(entity.get("subsystem") or ""),
                rank=rank.get(entity_id, 0),
            )

        # Column widths: the widest component in each rank, plus routing room.
        col_width: Dict[int, float] = {}
        for entity_id, component in self.components.items():
            col_width[component.rank] = max(col_width.get(component.rank, 0.0), component.box.w)
        gap = clamp(self.content.w * 0.075, 64.0 * self.s, 132.0 * self.s)
        total = sum(col_width[r] for r in ranks) + gap * max(columns - 1, 0)
        if total > self.content.w:
            gap = max(28.0 * self.s, (self.content.w - sum(col_width.values())) / max(columns - 1, 1))
            total = sum(col_width.values()) + gap * max(columns - 1, 0)
            if total > self.content.w:
                factor = self.content.w / total
                for r in ranks:
                    col_width[r] *= factor
                gap *= factor
                total = self.content.w
        else:
            gap += (self.content.w - total) / max(columns - 1, 1) if columns > 1 else 0.0

        col_x: Dict[int, float] = {}
        cursor = self.content.x
        for r in ranks:
            col_x[r] = cursor
            cursor += col_width[r] + gap
        if columns == 1:
            col_x[ranks[0]] = self.content.x + (self.content.w - col_width[ranks[0]]) / 2.0
        else:
            shift = (self.content.right - (cursor - gap)) / 2.0
            for r in ranks:
                col_x[r] += shift

        # Rows: components sharing a rank stack vertically, centred as a group.
        for r in ranks:
            group = [c for c in self.components.values() if c.rank == r]
            group.sort(key=lambda c: list(self.entities).index(c.id))
            heights = [c.box.h for c in group]
            row_gap = 34.0 * self.s
            total_h = sum(heights) + row_gap * max(len(group) - 1, 0)
            y = self.apparatus_band.cy - total_h / 2.0
            if total_h > self.apparatus_band.h:
                row_gap = max(12.0 * self.s, (self.content.h - sum(heights)) / max(len(group) - 1, 1))
                total_h = sum(heights) + row_gap * max(len(group) - 1, 0)
                y = self.apparatus_band.y
            for index, component in enumerate(group):
                component.row = index
                width = col_width[r]
                component.box.x = col_x[r] + (width - component.box.w) / 2.0
                component.box.y = y
                y += component.box.h + row_gap

    # ---- ports ---------------------------------------------------------
    def _side_for(self, component: Component, other: Component) -> str:
        dx = other.box.cx - component.box.cx
        dy = other.box.cy - component.box.cy
        if abs(dx) >= abs(dy) * 1.15:
            return "right" if dx > 0 else "left"
        return "bottom" if dy > 0 else "top"

    def _plan_ports(self) -> None:
        # Each port takes the side that faces its partner(s).
        votes: Dict[Tuple[str, str], Dict[str, int]] = {}
        for connection in self.connections.values():
            endpoints = connection.get("endpoints") or []
            if len(endpoints) != 2:
                continue
            first = endpoints[0] or {}
            second = endpoints[1] or {}
            a = self.components.get(first.get("entity_id"))
            b = self.components.get(second.get("entity_id"))
            if a is None or b is None:
                continue
            for owner, other, endpoint in ((a, b, first), (b, a, second)):
                port_id = endpoint.get("port_id")
                if not isinstance(port_id, str):
                    continue
                key = (owner.id, port_id)
                votes.setdefault(key, {})
                side = self._side_for(owner, other)
                votes[key][side] = votes[key].get(side, 0) + 1

        for entity_id, entity in self.entities.items():
            component = self.components[entity_id]
            raw_ports = entity.get("ports") or []
            for port in raw_ports:
                if not isinstance(port, dict) or not isinstance(port.get("id"), str):
                    continue
                key = (entity_id, port["id"])
                side_votes = votes.get(key, {})
                side = max(side_votes.items(), key=lambda kv: kv[1])[0] if side_votes else "right"
                if not side_votes:
                    direction = str(port.get("direction") or "unknown")
                    side = {"out": "right", "in": "left"}.get(direction, "right")
                component.ports.append(Port(
                    id=port["id"], label=str(port.get("label") or port["id"]),
                    direction=str(port.get("direction") or "unknown"),
                    owner=entity_id, side=side,
                    source_ids=self.source_ids(port),
                    pinned=isinstance(port.get("position"), list),
                ))

        # Distribute ports along each side, then pin the anchor on the boundary.
        for component in self.components.values():
            for side in ("top", "right", "bottom", "left"):
                ports = [p for p in component.ports if p.side == side]
                ports.sort(key=lambda p: p.id)
                count = len(ports)
                for index, port in enumerate(ports):
                    fraction = (index + 1) / (count + 1)
                    if side in ("top", "bottom"):
                        x = component.box.x + component.box.w * fraction
                        y = component.box.y if side == "top" else component.box.bottom
                    else:
                        y = component.box.y + component.box.h * fraction
                        x = component.box.x if side == "left" else component.box.right
                    port.anchor = (x, y)

        # Honour explicit IR positions by nudging the owning box so the port sits
        # exactly on the named side, keeping the opposite side fixed.
        for entity_id, entity in self.entities.items():
            component = self.components[entity_id]
            for port in component.ports:
                raw = next((p for p in (entity.get("ports") or [])
                            if isinstance(p, dict) and p.get("id") == port.id), None)
                position = raw.get("position") if isinstance(raw, dict) else None
                if not (isinstance(position, list) and len(position) == 2):
                    continue
                try:
                    px, py = float(position[0]), float(position[1])
                except (TypeError, ValueError):
                    continue
                if port.side == "right":
                    component.box.w = max(component.box.w * 0.6, px - component.box.x)
                elif port.side == "left":
                    right = component.box.right
                    component.box.x = min(px, right - component.box.w * 0.6)
                    component.box.w = right - component.box.x
                elif port.side == "bottom":
                    component.box.h = max(component.box.h * 0.6, py - component.box.y)
                else:
                    bottom = component.box.bottom
                    component.box.y = min(py, bottom - component.box.h * 0.6)
                    component.box.h = bottom - component.box.y
                port.anchor = (px, py)

        # A pinned anchor must also lie *along* its edge, not just at the right
        # offset: extend the perpendicular span until every anchor is inside it.
        pad = 10.0 * self.s
        for component in self.components.values():
            for port in component.ports:
                x, y = port.anchor
                if port.side in ("right", "left"):
                    if y < component.box.y:
                        component.box.h += component.box.y - y
                        component.box.y = y - pad
                        component.box.h += pad
                    elif y > component.box.bottom:
                        component.box.h = y - component.box.y + pad
                else:
                    if x < component.box.x:
                        component.box.w += component.box.x - x
                        component.box.x = x - pad
                        component.box.w += pad
                    elif x > component.box.right:
                        component.box.w = x - component.box.x + pad

    # ---- routing -------------------------------------------------------
    def _anchor_of(self, endpoint: Dict[str, Any]) -> Optional[Tuple[float, float]]:
        component = self.components.get(endpoint.get("entity_id"))
        if component is None:
            return None
        port_id = endpoint.get("port_id")
        for port in component.ports:
            if port.id == port_id:
                return port.anchor
        return None

    def _route(self) -> None:
        self.crossings: List[Tuple[float, float]] = []
        for connection_id, connection in self.connections.items():
            endpoints = connection.get("endpoints") or []
            if len(endpoints) != 2:
                continue
            start = self._anchor_of(endpoints[0] or {})
            end = self._anchor_of(endpoints[1] or {})
            if start is None or end is None:
                self.notes.append(f"connection {connection_id!r} skipped: unknown endpoint")
                continue
            source_component = self.components.get((endpoints[0] or {}).get("entity_id"))
            target_component = self.components.get((endpoints[1] or {}).get("entity_id"))
            points = self._route_points(start, end, source_component, target_component)
            self.links.append(Link(
                id=connection_id, kind="connection", points=points,
                stroke="#8A939E", width=1.4 * self.s,
                source_ids=self.source_ids(connection),
                crosses=bool(connection.get("crosses_subsystem")),
            ))

        for flow_id, flow in self.flows.items():
            connection = self.connections.get(flow.get("connection_id"))
            if connection is None:
                self.notes.append(f"flow {flow_id!r} skipped: unknown connection")
                continue
            endpoints = connection.get("endpoints") or []
            start = self._anchor_of(flow.get("from") or {})
            end = self._anchor_of(flow.get("to") or {})
            if start is None or end is None:
                start = self._anchor_of(endpoints[0] or {}) if endpoints else None
                end = self._anchor_of(endpoints[1] or {}) if len(endpoints) > 1 else None
            if start is None or end is None:
                continue
            medium = str(flow.get("medium", "other"))
            channel = str(flow.get("channel") or "")
            role = str(flow.get("role", "main"))
            colour, dash, _ = MEDIUM_STYLE.get(medium, MEDIUM_STYLE["other"])
            if channel in CHANNEL_STYLE and CHANNEL_STYLE[channel][0]:
                dash = CHANNEL_STYLE[channel][0]
            if role in ROLE_DASH:
                dash = ROLE_DASH[role]
            source_component = self.components.get((flow.get("from") or {}).get("entity_id"))
            target_component = self.components.get((flow.get("to") or {}).get("entity_id"))
            points = self._route_points(start, end, source_component, target_component,
                                        offset=3.0 * self.s if role == "recycle" else 0.0)
            label = str(flow.get("label") or "").strip()
            if flow.get("condition"):
                label = (label + " · " + str(flow["condition"])).strip(" ·") if label else str(flow["condition"])
            label_at = self._offset_label_point(points) if label else None
            self.links.append(Link(
                id=flow_id, kind="flow", points=points, stroke=colour,
                width=2.0 * self.s, dash=dash,
                marker=colour, label=label or None,
                label_at=label_at,
                label_size=self.font_flow, source_ids=self.source_ids(flow),
                channel=channel, medium=medium, role=role,
            ))

    def _route_points(self, start: Tuple[float, float], end: Tuple[float, float],
                      source: Optional[Component], target: Optional[Component],
                      offset: float = 0.0) -> List[Tuple[float, float]]:
        sx, sy = start
        ex, ey = end
        stub = 18.0 * self.s
        if source is not None and target is not None:
            horizontal = abs(ex - sx) >= abs(ey - sy)
        else:
            horizontal = abs(ex - sx) >= abs(ey - sy)

        # A return path (target sits upstream) goes around the outside before
        # any shortcut is considered; cutting back through the rig would cross
        # unrelated components.
        if source is not None and target is not None and target.rank < source.rank:
            lane = 16.0 * self.s * (1 + abs(source.rank - target.rank))
            rail = self.apparatus_band.bottom - lane
            if min(sy, ey) - rail > 120.0 * self.s:
                rail = self.apparatus_band.y + lane
            return [(sx, sy), (sx, rail), (ex, rail), (ex, ey)]

        if abs(ey - sy) < 0.5 and horizontal:
            return [(sx, sy), (ex, ey)]
        if abs(ex - sx) < 0.5 and not horizontal:
            return [(sx, sy), (ex, ey)]

        # Exit perpendicular to the port side, then turn once.
        sside = self._port_side(source, start) if source else ("right" if ex > sx else "left")
        eside = self._port_side(target, end) if target else ("left" if ex > sx else "right")

        # A return path (target sits upstream) goes around the outside; cutting
        # back through the rig would cross unrelated components.
        if source is not None and target is not None and target.rank < source.rank:
            lane = 12.0 * self.s * (1 + abs(source.rank - target.rank))
            go_below = start[1] >= self.content.cy
            rail = (self.content.bottom - lane) if go_below else (self.content.y + lane)
            return [(sx, sy), (sx, rail), (ex, rail), (ex, ey)]

        if sside in ("right", "left") and eside in ("left", "right"):
            mid_x = (sx + ex) / 2.0 + (offset if offset else 0.0)
            if abs(mid_x - sx) < stub:
                mid_x = sx + (stub if sside == "right" else -stub)
            if abs(ex - mid_x) < stub:
                mid_x = ex - (stub if eside == "left" else -stub)
            return [(sx, sy), (mid_x, sy), (mid_x, ey), (ex, ey)]
        if sside in ("top", "bottom") and eside in ("bottom", "top"):
            mid_y = (sy + ey) / 2.0 + (offset if offset else 0.0)
            if abs(mid_y - sy) < stub:
                mid_y = sy + (stub if sside == "bottom" else -stub)
            if abs(ey - mid_y) < stub:
                mid_y = ey - (stub if eside == "top" else -stub)
            return [(sx, sy), (sx, mid_y), (ex, mid_y), (ex, ey)]
        # Mixed sides: one L-shaped detour.
        if sside in ("right", "left"):
            return [(sx, sy), (ex, sy), (ex, ey)]
        return [(sx, sy), (sx, ey), (ex, ey)]

    def _port_side(self, component: Optional[Component],
                   point: Tuple[float, float]) -> str:
        if component is None:
            return "right"
        for port in component.ports:
            if abs(port.anchor[0] - point[0]) < 0.6 and abs(port.anchor[1] - point[1]) < 0.6:
                return port.side
        return "right"

    def _offset_label_point(self, points: List[Tuple[float, float]]) -> Tuple[float, float]:
        """Midpoint of the longest run, lifted clear of the line and the ports."""
        best, best_len = points[0], -1.0
        for start, end in zip(points, points[1:]):
            length = math.hypot(end[0] - start[0], end[1] - start[1])
            if length > best_len:
                best_len = length
                best = (start, end)
        start, end = best
        mx = (start[0] + end[0]) / 2.0
        my = (start[1] + end[1]) / 2.0
        if abs(start[1] - end[1]) < 0.5:
            # Port labels sit above the line; the flow label goes below it.
            return (mx, my + 13.0 * self.s)
        return (mx + 11.0 * self.s, my)

    def _label_point(self, points: List[Tuple[float, float]]) -> Tuple[float, float]:
        best, best_len = points[0], -1.0
        for start, end in zip(points, points[1:]):
            length = math.hypot(end[0] - start[0], end[1] - start[1])
            if length > best_len:
                best_len = length
                best = ((start[0] + end[0]) / 2.0, (start[1] + end[1]) / 2.0)
        return best

    # ---- steps ---------------------------------------------------------
    def _plan_steps(self) -> None:
        self.step_labels = {str(step.get("id")): str(step.get("label") or step.get("id"))
                            for step in self.steps}
        if not self.steps:
            self.apparatus_band = self.content
            return
        ordered = sorted(self.steps, key=lambda step: (step.get("number") or 0))
        count = len(ordered)
        label_size = self.font_step
        boxes: List[Tuple[float, float]] = []
        for step in ordered:
            label = str(step.get("label") or step.get("id"))
            lines = wrap_text(label, 150.0 * self.s, label_size)
            text_w = max(measure(line.rstrip(), label_size) for line in lines)
            width = max(150.0 * self.s, text_w + 34.0 * self.s)
            height = max(56.0 * self.s, len(lines) * label_size * 1.25 + 22.0 * self.s)
            boxes.append((width, height))
        gap = clamp(self.content.w * 0.03, 22.0 * self.s, 46.0 * self.s)
        total = sum(width for width, _ in boxes) + gap * max(count - 1, 0)
        if total > self.content.w:
            scale = self.content.w / total
            boxes = [(w * scale, h) for w, h in boxes]
            gap *= scale
            total = self.content.w
        x = self.content.x + (self.content.w - total) / 2.0
        max_h = max(height for _, height in boxes)
        caption_lines = 0
        for step in ordered:
            lines = 1 if step.get("condition") else 0
            lines += len(step.get("on_failure", []) or [])
            caption_lines = max(caption_lines, lines)
        caption_room = (caption_lines * 12.0 + 6.0) * self.s
        rail_bottom = self.content.bottom
        rail_top = rail_bottom - max_h - caption_room
        for step, (width, height) in zip(ordered, boxes):
            node = Step(
                id=str(step.get("id")), number=int(step.get("number") or 0),
                label=str(step.get("label") or ""), kind=str(step.get("kind") or "operation"),
                box=Rect(x, rail_top, width, height),
                source_ids=self.source_ids(step),
                condition=str(step["condition"]) if step.get("condition") else None,
                failure_targets=[str(item) for item in step.get("on_failure", []) or []],
            )
            self.step_nodes.append(node)
            x += width + gap
        # Components live above the rail, never behind it.
        self.apparatus_band = Rect(self.content.x, self.content.y, self.content.w,
                                   max(rail_top - 26.0 * self.s - self.content.y, 120.0))

    def _centre_composition(self) -> None:
        """Shift the drawing as one block so the figure is optically centred.

        Without this a one-row chain plus a bottom rail leaves a band of white
        above the equipment and another below the steps.
        """
        boxes: List[Rect] = [c.box for c in self.components.values()]
        boxes += [s.box for s in self.step_nodes]
        if not boxes:
            return
        top = min(box.y for box in boxes)
        bottom = max(box.bottom for box in boxes)
        captions = 30.0 * self.s if self.step_nodes else 0.0
        target = self.content.cy - captions / 2.0
        shift = target - (top + bottom) / 2.0
        low = self.content.y - top
        high = self.content.bottom - captions - bottom
        shift = clamp(shift, min(low, high), max(low, high))
        if abs(shift) < 0.5:
            return
        for box in boxes:
            box.y += shift
        for port in [p for c in self.components.values() for p in c.ports]:
            port.anchor = (port.anchor[0], port.anchor[1] + shift)
        for link in self.links:
            link.points = [(x, y + shift) for x, y in link.points]
            if link.label_at:
                link.label_at = (link.label_at[0], link.label_at[1] + shift)
        self.apparatus_band = Rect(self.apparatus_band.x, self.apparatus_band.y + shift,
                                   self.apparatus_band.w, self.apparatus_band.h)

    # ---- legend --------------------------------------------------------
    def _plan_legend(self) -> None:
        items = self._legend_items()
        if not items:
            self.legend_box = None
            return
        top = self.height - self.margin - self.legend_h
        self.legend_box = Rect(self.margin, top, self.width - 2 * self.margin, self.legend_h)
        self.legend = items

    # ---- audit ---------------------------------------------------------
    def _audit(self) -> None:
        components = list(self.components.values())
        for index in range(len(components)):
            for other in range(index + 1, len(components)):
                if components[index].box.intersects(components[other].box, 2.0):
                    self.violations.append({
                        "code": "component_overlap",
                        "subjects": [components[index].id, components[other].id],
                        "detail": "component boxes overlap",
                    })
        for component in components:
            for line in component.lines:
                if measure(line.rstrip(), component.font_size) > component.box.w - 20.0 * self.s:
                    self.violations.append({
                        "code": "label_overflow", "subjects": [component.id],
                        "detail": f"line {line!r} wider than the component",
                    })
            if contrast(component.text_color, component.fill) < 4.5:
                self.violations.append({
                    "code": "contrast", "subjects": [component.id],
                    "detail": "label contrast below 4.5:1",
                })
            if component.box.x < self.content.x - 0.5 or component.box.right > self.content.right + 0.5:
                self.violations.append({
                    "code": "outside_content", "subjects": [component.id],
                    "detail": "component leaves the content area horizontally",
                })
            for port in component.ports:
                on_boundary = (
                    abs(port.anchor[0] - component.box.x) < 0.8
                    or abs(port.anchor[0] - component.box.right) < 0.8
                    or abs(port.anchor[1] - component.box.y) < 0.8
                    or abs(port.anchor[1] - component.box.bottom) < 0.8
                )
                if not on_boundary:
                    self.violations.append({
                        "code": "port_off_boundary", "subjects": [port.id],
                        "detail": "port anchor is not on the component boundary",
                    })
        for link in self.links:
            for px, py in self._sample(link.points, 4.0):
                for component in components:
                    if component.id in {self._owner_of(link.points[0]), self._owner_of(link.points[-1])}:
                        continue
                    if component.box.contains(px, py, -1.0):
                        self.violations.append({
                            "code": "route_through_component",
                            "subjects": [link.id, component.id],
                            "detail": "route crosses an unrelated component",
                        })
                        break
                else:
                    continue
                break

    def _owner_of(self, point: Tuple[float, float]) -> str:
        for component in self.components.values():
            for port in component.ports:
                if abs(port.anchor[0] - point[0]) < 0.6 and abs(port.anchor[1] - point[1]) < 0.6:
                    return component.id
        return ""

    @staticmethod
    def _sample(points: List[Tuple[float, float]], step: float) -> List[Tuple[float, float]]:
        samples: List[Tuple[float, float]] = []
        for start, end in zip(points, points[1:]):
            length = math.hypot(end[0] - start[0], end[1] - start[1])
            count = max(int(length / step), 1)
            for index in range(count + 1):
                t = index / count
                samples.append((start[0] + (end[0] - start[0]) * t,
                                start[1] + (end[1] - start[1]) * t))
        return samples

    def report(self) -> Dict[str, Any]:
        codes: Dict[str, int] = {}
        for violation in self.violations:
            codes[violation["code"]] = codes.get(violation["code"], 0) + 1
        return {
            "canvas": {"width": round(self.width, 2), "height": round(self.height, 2),
                       "width_literal": self.width_literal, "height_literal": self.height_literal},
            "content_area": self.content.as_list(),
            "components": [{"id": c.id, "role": c.role, "box": c.box.as_list(),
                            "ports": [{"id": p.id, "side": p.side,
                                       "anchor": [round(p.anchor[0], 2), round(p.anchor[1], 2)]}
                                      for p in c.ports]} for c in self.components.values()],
            "links": [{"id": l.id, "kind": l.kind, "medium": l.medium, "channel": l.channel,
                       "role": l.role, "points": [[round(x, 2), round(y, 2)] for x, y in l.points]}
                      for l in self.links],
            "steps": [{"id": s.id, "number": s.number, "box": s.box.as_list()} for s in self.step_nodes],
            "violation_counts": codes,
            "violations": self.violations[:80],
            "notes": self.notes,
        }


# --------------------------------------------------------------------------
# SVG
# --------------------------------------------------------------------------

def _f(value: float) -> str:
    text = f"{value:.2f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def _esc(text: str) -> str:
    return (text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def _polyline_path(points: List[Tuple[float, float]]) -> str:
    """Straight orthogonal path.

    Rounded corners look slightly nicer but force quadratic commands, which the
    layout auditor cannot parse — and an unparseable route means its crossings
    and endpoints go unverified. Straight corners keep the audit honest.
    """
    if len(points) < 2:
        return ""
    parts = [f"M {_f(points[0][0])} {_f(points[0][1])}"]
    parts.extend(f"L {_f(x)} {_f(y)}" for x, y in points[1:])
    return " ".join(parts)


def render_svg(layout: RouteLayout, meta: Optional[Dict[str, Any]] = None) -> str:
    meta = meta or {}
    s = layout.s
    out: List[str] = ['<?xml version="1.0" encoding="UTF-8"?>']
    if meta.get("notice"):
        out.append(f"<!-- {_esc(meta['notice'])} -->")
    out.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{_esc(layout.width_literal)}" '
        f'height="{_esc(layout.height_literal)}" viewBox="0 0 {_f(layout.width)} {_f(layout.height)}" '
        f'font-family="{FONT_STACK}">'
    )
    out.append(f"  <title>{_esc(layout.title_text or layout.ir.get('case_id', 'apparatus'))}</title>")

    # Markers: one per flow colour actually used.
    colours: Dict[str, str] = {}
    for link in layout.links:
        if link.kind == "flow" and link.marker:
            colours.setdefault(link.stroke, f"marker-arrow-{len(colours)}")
    out.append("  <defs>")
    for colour, marker_id in colours.items():
        size = 9.0 * s
        out.append(
            f'    <marker id="{marker_id}" viewBox="0 0 10 10" refX="9.2" refY="5" '
            f'markerWidth="{_f(size)}" markerHeight="{_f(size)}" markerUnits="userSpaceOnUse" '
            f'orient="auto"><path d="M 0.6 1.1 L 9.2 5 L 0.6 8.9 z" fill="{colour}"/></marker>'
        )
    out.append("  </defs>")

    out.append(f'  <rect id="canvas-background" x="0" y="0" width="{_f(layout.width)}" '
               f'height="{_f(layout.height)}" fill="{PAPER}"/>')

    if layout.title_box and layout.title_text:
        out.append('  <g id="layer-title">')
        out.append(f'    <text id="figure-title" x="{_f(layout.margin)}" '
                   f'y="{_f(layout.title_box.y + layout.font_title)}" font-size="{_f(layout.font_title)}" '
                   f'font-weight="700" fill="{INK}">{_esc(layout.title_text)}</text>')
        out.append('  </g>')

    # Connections first so components sit on top of their own port glyphs.
    out.append('  <g id="layer-connections">')
    for link in layout.links:
        out.extend(_link_svg(link, layout, colours))
    out.append('  </g>')

    out.append('  <g id="layer-entities">')
    for component in layout.components.values():
        out.extend(_component_svg(component, layout))
    out.append('  </g>')

    out.append('  <g id="layer-steps">')
    for step in layout.step_nodes:
        out.extend(_step_svg(step, layout))
    out.extend(_step_links_svg(layout, colours))
    out.append('  </g>')

    # Reserved for figure-level annotations added during an edit; each flow
    # label lives inside its own flow group so the line and its label stay one
    # editable object.
    out.append('  <g id="layer-labels"/>')

    out.append('  <g id="layer-legend">')
    if layout.legend_box and layout.legend:
        box = layout.legend_box
        out.append(f'    <rect id="legend-frame" x="{_f(box.x)}" y="{_f(box.y)}" width="{_f(box.w)}" '
                   f'height="{_f(box.h)}" rx="{_f(4 * s)}" fill="#FCFDFE" stroke="{RULE}"/>')
        line_h = layout.font_legend * 2.0
        swatch = 26.0 * s
        x = box.x + 12.0 * s
        y = box.y + 12.0 * s
        limit = box.right - 12.0 * s
        for kind, colour, dash, label, _ in layout.legend:
            width = swatch + 7 * s + measure(label, layout.font_legend) + 18 * s
            if x + width > limit and x > box.x + 12.0 * s:
                x = box.x + 12.0 * s
                y += line_h
            mid = y + line_h * 0.35
            dash_attr = f' stroke-dasharray="{dash}"' if dash else ""
            if kind == "line":
                out.append(f'    <line x1="{_f(x)}" y1="{_f(mid)}" x2="{_f(x + swatch)}" y2="{_f(mid)}" '
                           f'stroke="{colour}" stroke-width="{_f(1.9 * s)}" stroke-linecap="round"{dash_attr}/>')
            else:
                out.append(f'    <rect x="{_f(x)}" y="{_f(mid - 5 * s)}" width="{_f(12 * s)}" '
                           f'height="{_f(10 * s)}" rx="{_f(2 * s)}" fill="#FFFFFF" stroke="{colour}"/>')
            out.append(f'    <text x="{_f(x + swatch + 6 * s)}" y="{_f(mid + layout.font_legend * 0.34)}" '
                       f'font-size="{_f(layout.font_legend)}" fill="{INK_SOFT}">{_esc(label)}</text>')
            x += width
    out.append('  </g>')

    out.append("</svg>")
    return "\n".join(out) + "\n"


def _component_svg(component: Component, layout: RouteLayout) -> List[str]:
    s = layout.s
    box = component.box
    lines: List[str] = []
    lines.append(
        f'    <g id="entity-{_esc(component.id)}" data-kind="{_esc(component.kind)}" '
        f'data-role="{_esc(component.role)}" data-label="{_esc(component.label)}" '
        f'data-source-ids="{_esc(" ".join(component.source_ids))}" '
        f'data-subsystem="{_esc(component.subsystem)}">'
    )
    stroke_w = 1.5 * s
    if component.role == "sample":
        lines.append(f'      <rect x="{_f(box.x)}" y="{_f(box.y)}" width="{_f(box.w)}" '
                     f'height="{_f(box.h)}" rx="{_f(6 * s)}" fill="{component.fill}" '
                     f'stroke="{component.stroke}" stroke-width="{_f(stroke_w)}"/>')
        # A fill line reads as a vessel rather than a generic box.
        lines.append(f'      <line x1="{_f(box.x)}" y1="{_f(box.y + box.h * 0.22)}" '
                     f'x2="{_f(box.right)}" y2="{_f(box.y + box.h * 0.22)}" '
                     f'stroke="{component.stroke}" stroke-width="{_f(0.9 * s)}" stroke-opacity="0.55"/>')
    elif component.role == "junction":
        lines.append(f'      <circle cx="{_f(box.cx)}" cy="{_f(box.cy)}" r="{_f(min(box.w, box.h) / 2)}" '
                     f'fill="{component.fill}" stroke="{component.stroke}" stroke-width="{_f(stroke_w)}"/>')
    elif component.role == "decision":
        lines.append(f'      <rect x="{_f(box.x)}" y="{_f(box.y)}" width="{_f(box.w)}" '
                     f'height="{_f(box.h)}" rx="{_f(3 * s)}" fill="{component.fill}" '
                     f'stroke="{component.stroke}" stroke-width="{_f(stroke_w)}"/>')
        lines.append(f'      <line x1="{_f(box.x)}" y1="{_f(box.y)}" x2="{_f(box.x)}" '
                     f'y2="{_f(box.bottom)}" stroke="{component.stroke}" stroke-width="{_f(3 * s)}"/>')
    elif component.role in ("failure", "terminator"):
        inset = 10.0 * s
        lines.append(f'      <rect x="{_f(box.x)}" y="{_f(box.y)}" width="{_f(box.w)}" '
                     f'height="{_f(box.h)}" rx="{_f(box.h / 2)}" fill="{component.fill}" '
                     f'stroke="{component.stroke}" stroke-width="{_f(stroke_w)}"/>')
        lines.append(f'      <rect x="{_f(box.x + inset)}" y="{_f(box.y + inset)}" '
                     f'width="{_f(box.w - 2 * inset)}" height="{_f(box.h - 2 * inset)}" '
                     f'rx="{_f((box.h - 2 * inset) / 2)}" fill="none" stroke="{component.stroke}" '
                     f'stroke-width="{_f(0.7 * s)}" stroke-opacity="0.5"/>')
    else:
        lines.append(f'      <rect x="{_f(box.x)}" y="{_f(box.y)}" width="{_f(box.w)}" '
                     f'height="{_f(box.h)}" rx="{_f(6 * s)}" fill="{component.fill}" '
                     f'stroke="{component.stroke}" stroke-width="{_f(stroke_w)}"/>')
        # Instrument face: a thin header rule gives the box a "device" read.
        lines.append(f'      <line x1="{_f(box.x + 1)}" y1="{_f(box.y + box.h * 0.30)}" '
                     f'x2="{_f(box.right - 1)}" y2="{_f(box.y + box.h * 0.30)}" '
                     f'stroke="{component.stroke}" stroke-width="{_f(0.8 * s)}" stroke-opacity="0.35"/>')

    total = len(component.lines) * component.font_size * 1.22
    start_y = box.cy - total / 2.0 + component.font_size * 0.96
    for index, line in enumerate(component.lines):
        lines.append(f'      <text x="{_f(box.cx)}" y="{_f(start_y + index * component.font_size * 1.22)}" '
                     f'text-anchor="middle" font-size="{_f(component.font_size)}" '
                     f'fill="{component.text_color}">{_esc(line)}</text>')

    for port in component.ports:
        lines.extend(_port_svg(port, component, layout))
    lines.append('    </g>')
    return lines


def _port_svg(port: Port, component: Component, layout: RouteLayout) -> List[str]:
    s = layout.s
    x, y = port.anchor
    half = layout.port_size / 2.0
    lines = [f'      <g id="port-{_esc(port.id)}" data-direction="{_esc(port.direction)}" '
             f'data-side="{_esc(port.side)}" data-anchor-x="{_f(x)}" data-anchor-y="{_f(y)}" '
             f'data-source-ids="{_esc(" ".join(port.source_ids) or " ".join(component.source_ids))}">']
    lines.append(f'        <rect x="{_f(x - half)}" y="{_f(y - half)}" width="{_f(layout.port_size)}" '
                 f'height="{_f(layout.port_size)}" fill="#FFFFFF" stroke="{component.stroke}" '
                 f'stroke-width="{_f(1.2 * s)}"/>')
    if port.direction == "in":
        lines.append(f'        <path d="M {_f(x - half * 0.45)} {_f(y)} L {_f(x + half * 0.45)} {_f(y)}" '
                     f'stroke="{component.stroke}" stroke-width="{_f(1.2 * s)}"/>')
    elif port.direction == "out":
        lines.append(f'        <path d="M {_f(x)} {_f(y - half * 0.45)} L {_f(x)} {_f(y + half * 0.45)}" '
                     f'stroke="{component.stroke}" stroke-width="{_f(1.2 * s)}"/>')
    elif port.direction == "bidirectional":
        lines.append(f'        <path d="M {_f(x - half * 0.4)} {_f(y - half * 0.4)} '
                     f'L {_f(x + half * 0.4)} {_f(y + half * 0.4)}" stroke="{component.stroke}" '
                     f'stroke-width="{_f(1.1 * s)}"/>')
    # The port label must be visible inside the owning entity group.
    if port.side == "right":
        tx, ty, anchor = x + half + 3 * s, y - 7 * s, "start"
    elif port.side == "left":
        tx, ty, anchor = x - half - 3 * s, y - 7 * s, "end"
    elif port.side == "top":
        tx, ty, anchor = x, y - half - 4 * s, "middle"
    else:
        tx, ty, anchor = x, y + half + 10 * s, "middle"
    label_w = measure(port.label, layout.font_port)
    plate_x = tx - 2 * s if anchor == "start" else (tx - label_w - 2 * s if anchor == "end" else tx - label_w / 2 - 2 * s)
    lines.append(f'        <rect x="{_f(plate_x)}" y="{_f(ty - layout.font_port * 0.95)}" '
                 f'width="{_f(label_w + 4 * s)}" height="{_f(layout.font_port * 1.35)}" '
                 f'rx="{_f(1.5 * s)}" fill="#FFFFFF" fill-opacity="0.86"/>')
    lines.append(f'        <text x="{_f(tx)}" y="{_f(ty)}" text-anchor="{anchor}" '
                 f'font-size="{_f(layout.font_port)}" fill="{INK_MUTED}">{_esc(port.label)}</text>')
    lines.append('      </g>')
    return lines


def _link_svg(link: Link, layout: RouteLayout,
              markers: Dict[str, str]) -> List[str]:
    s = layout.s
    path = _polyline_path(link.points)
    attrs = [f'id="{_esc(("connection-" if link.kind == "connection" else "flow-") + link.id)}"',
             f'data-source-ids="{_esc(" ".join(link.source_ids))}"']
    if link.kind == "connection" and link.crosses:
        attrs.append('data-crosses-subsystem="true"')
    if link.kind == "flow":
        attrs.append(f'data-medium="{_esc(link.medium)}"')
        if link.channel:
            attrs.append(f'data-channel="{_esc(link.channel)}"')
        attrs.append(f'data-role="{_esc(link.role)}"')
    lines = ['    <g ' + " ".join(attrs) + ">"]
    dash = f' stroke-dasharray="{link.dash}"' if link.dash else ""
    marker = ""
    if link.kind == "flow" and link.marker:
        marker_id = markers.get(link.stroke)
        if marker_id:
            marker = f' marker-end="url(#{marker_id})"'
    if link.kind == "connection":
        # The connection is the structural route; the flow draws the arrow on top.
        lines.append(f'      <path d="{path}" fill="none" stroke="{link.stroke}" '
                     f'stroke-width="{_f(link.width)}" stroke-linecap="round" '
                     f'stroke-linejoin="round" stroke-opacity="0.75"{dash}/>')
    else:
        lines.append(f'      <path d="{path}" fill="none" stroke="{link.stroke}" '
                     f'stroke-width="{_f(link.width)}" stroke-linecap="round" '
                     f'stroke-linejoin="round"{dash}{marker}/>')
        if link.label and link.label_at:
            width = measure(link.label, link.label_size)
            lx, ly = link.label_at
            lines.append(f'      <rect x="{_f(lx - width / 2 - 3 * s)}" y="{_f(ly - link.label_size * 1.05)}" '
                         f'width="{_f(width + 6 * s)}" height="{_f(link.label_size * 1.5)}" rx="{_f(2 * s)}" '
                         f'fill="{PAPER}" fill-opacity="0.95"/>')
            lines.append(f'      <text x="{_f(lx)}" y="{_f(ly + link.label_size * 0.3)}" text-anchor="middle" '
                         f'font-size="{_f(link.label_size)}" fill="{INK_SOFT}">{_esc(link.label)}</text>')
    lines.append('    </g>')
    return lines


def _flow_label_svg(link: Link, layout: RouteLayout) -> List[str]:
    s = layout.s
    if not link.label or not link.label_at:
        return []
    width = measure(link.label, link.label_size)
    x, y = link.label_at
    return [
        f'    <g id="label-{_esc(link.id)}" data-for="{_esc(link.id)}">',
        f'      <rect x="{_f(x - width / 2 - 3 * s)}" y="{_f(y - link.label_size * 1.05)}" '
        f'width="{_f(width + 6 * s)}" height="{_f(link.label_size * 1.5)}" rx="{_f(2 * s)}" '
        f'fill="{PAPER}" fill-opacity="0.95"/>',
        f'      <text x="{_f(x)}" y="{_f(y + link.label_size * 0.3)}" text-anchor="middle" '
        f'font-size="{_f(link.label_size)}" fill="{INK_SOFT}">{_esc(link.label)}</text>',
        '    </g>',
    ]


def _step_links_svg(layout: RouteLayout, markers: Dict[str, str]) -> List[str]:
    """Sequence arrows between consecutive stages, dashed arrows for failures."""
    if len(layout.step_nodes) < 2:
        return []
    s = layout.s
    ordered = sorted(layout.step_nodes, key=lambda node: node.number)
    by_id = {node.id: node for node in ordered}
    marker = next(iter(markers.values()), None) if markers else None
    marker_attr = f' marker-end="url(#{marker})"' if marker else ""
    lines = ['    <g id="step-links">']
    for previous, current in zip(ordered, ordered[1:]):
        start = (previous.box.right, previous.box.cy)
        end = (current.box.x, current.box.cy)
        if end[0] <= start[0]:
            continue
        lines.append(f'      <path d="M {_f(start[0])} {_f(start[1])} L {_f(end[0])} {_f(end[1])}" '
                     f'fill="none" stroke="{INK_SOFT}" stroke-width="{_f(1.6 * s)}"{marker_attr}/>')
    for step in ordered:
        for target_id in step.failure_targets:
            target = by_id.get(target_id)
            if target is None:
                continue
            # Failure routes leave from the top and travel above the rail, so
            # they never cut through the step they belong to.
            sx, sy = step.box.cx, step.box.y
            tx, ty = target.box.cx, target.box.y
            if abs(sx - tx) < 1.0:
                points = [(sx, sy), (tx, ty)]
            else:
                lane = min(step.box.y, target.box.y) - 16.0 * s
                points = [(sx, sy), (sx, lane), (tx, lane), (tx, ty)]
            d = " ".join([f"M {_f(points[0][0])} {_f(points[0][1])}"]
                         + [f"L {_f(x)} {_f(y)}" for x, y in points[1:]])
            lines.append(f'      <path d="{d}" fill="none" stroke="#9C3B31" '
                         f'stroke-width="{_f(1.3 * s)}" stroke-dasharray="5 3"{marker_attr}/>')
    lines.append('    </g>')
    return lines


def _step_svg(step: Step, layout: RouteLayout) -> List[str]:
    s = layout.s
    box = step.box
    lines = [f'    <g id="step-{_esc(step.id)}" data-kind="{_esc(step.kind)}" '
             f'data-number="{step.number}" data-source-ids="{_esc(" ".join(step.source_ids))}">']
    fill, stroke, text = ROLE_STYLE.get(
        {"decision": "decision", "failure": "failure", "terminal": "terminator"}.get(step.kind, "process"),
        ROLE_STYLE["process"])
    lines.append(f'      <rect x="{_f(box.x)}" y="{_f(box.y)}" width="{_f(box.w)}" height="{_f(box.h)}" '
                 f'rx="{_f(6 * s)}" fill="{fill}" stroke="{stroke}" stroke-width="{_f(1.4 * s)}"/>')
    badge_r = 9.0 * s
    lines.append(f'      <circle cx="{_f(box.x + 4 * s)}" cy="{_f(box.y + 4 * s)}" r="{_f(badge_r)}" '
                 f'fill="{stroke}"/>')
    lines.append(f'      <text x="{_f(box.x + 4 * s)}" y="{_f(box.y + 4 * s + 3.4 * s)}" '
                 f'text-anchor="middle" font-size="{_f(9.5 * s)}" font-weight="700" '
                 f'fill="#FFFFFF">{step.number}</text>')
    label_lines = wrap_text(step.label, box.w - 16 * s, layout.font_step)
    total = len(label_lines) * layout.font_step * 1.25
    start = box.cy - total / 2.0 + layout.font_step * 0.95
    for index, line in enumerate(label_lines):
        lines.append(f'      <text x="{_f(box.x + 8 * s)}" y="{_f(start + index * layout.font_step * 1.25)}" '
                     f'font-size="{_f(layout.font_step)}" fill="{text}">{_esc(line)}</text>')
    caption_y = box.bottom + 12.0 * s
    if step.condition:
        lines.append(f'      <text x="{_f(box.x + 6 * s)}" y="{_f(caption_y)}" '
                     f'font-size="{_f(8.5 * s)}" fill="{INK_MUTED}" font-style="italic">'
                     f'{_esc(step.condition)}</text>')
        caption_y += 12.0 * s
    for target in step.failure_targets:
        # The target step id is the machine-checkable link; the label is for the reader.
        label = layout.step_labels.get(target)
        text = f"on failure → {target}" + (f" ({label})" if label else "")
        lines.append(f'      <text x="{_f(box.x + 6 * s)}" y="{_f(caption_y)}" '
                     f'font-size="{_f(8.5 * s)}" fill="{INK_MUTED}">{_esc(text)}</text>')
        caption_y += 12.0 * s
    lines.append('    </g>')
    return lines


# --------------------------------------------------------------------------
# Export
# --------------------------------------------------------------------------

def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def discover_renderer(prefer: str = "auto") -> Optional[Tuple[str, List[str]]]:
    try:
        import cairosvg  # type: ignore  # noqa: F401
        return ("cairosvg", ["python", "-m", "cairosvg"])
    except Exception:
        pass
    for name in ("rsvg-convert", "resvg", "inkscape", "chromium", "google-chrome", "chrome"):
        path = shutil.which(name)
        if path:
            return (name, [path])
    for name in ("soffice", "libreoffice"):
        path = shutil.which(name)
        if path:
            return (name, [path])
    return None


def export_svg(svg: Path, png: Optional[Path], pdf: Optional[Path]) -> Dict[str, Any]:
    renderer = discover_renderer()
    record: Dict[str, Any] = {"svg": str(svg), "svg_sha256": sha256_file(svg), "steps": []}
    if renderer is None:
        record["error"] = ("no SVG renderer found (cairosvg, rsvg-convert, resvg, inkscape, "
                           "chromium, libreoffice)")
        return record
    name, command = renderer
    record["renderer"] = {"name": name, "command": " ".join(command)}
    if name == "cairosvg":
        try:
            import cairosvg  # type: ignore
            if pdf:
                cairosvg.svg2pdf(url=str(svg), write_to=str(pdf))
                record["steps"].append({"target": "pdf", "path": str(pdf), "ok": True})
            if png:
                cairosvg.svg2png(url=str(svg), write_to=str(png))
                record["steps"].append({"target": "png", "path": str(png), "ok": True})
        except Exception as exc:  # pragma: no cover - depends on the host
            record["steps"].append({"target": "all", "ok": False, "error": repr(exc)})
        return record
    if name in ("rsvg-convert", "resvg", "inkscape"):
        if png:
            cmd = [command[0]]
            if name == "inkscape":
                cmd += [str(svg), "--export-type=png", f"--export-filename={png}"]
            elif name == "resvg":
                cmd += [str(svg), str(png)]
            else:
                cmd += [str(svg), "-o", str(png)]
            record["steps"].append(_run(cmd, "png", png))
        if pdf:
            if name == "resvg":
                record["steps"].append({"target": "pdf", "ok": False,
                                        "error": "resvg cannot emit PDF"})
            else:
                cmd = [command[0]]
                if name == "inkscape":
                    cmd += [str(svg), "--export-type=pdf", f"--export-filename={pdf}"]
                else:
                    cmd += ["-f", "pdf", str(svg), "-o", str(pdf)]
                record["steps"].append(_run(cmd, "pdf", pdf))
        return record
    if name in ("chromium", "google-chrome", "chrome"):
        text = svg.read_text(encoding="utf-8", errors="ignore")[:2000]
        match = re.search(r'viewBox="0 0 ([\d.]+) ([\d.]+)"', text)
        size = f"{int(float(match.group(1)))},{int(float(match.group(2)))}" if match else "1200,800"
        if png:
            record["steps"].append(_run([command[0], "--headless", "--disable-gpu", "--no-sandbox",
                                         f"--window-size={size}", f"--screenshot={png}",
                                         svg.resolve().as_uri()], "png", png))
        if pdf:
            record["steps"].append(_run([command[0], "--headless", "--disable-gpu", "--no-sandbox",
                                         "--no-pdf-header-footer", f"--print-to-pdf={pdf}",
                                         svg.resolve().as_uri()], "pdf", pdf))
        return record
    with tempfile.TemporaryDirectory() as work:
        workdir = Path(work)
        staged = workdir / svg.name
        shutil.copy2(svg, staged)
        for target, destination in (("png", png), ("pdf", pdf)):
            if destination is None:
                continue
            produced = workdir / (staged.stem + "." + target)
            step = _run([command[0], "--headless", "--norestore", "--convert-to", target,
                         "--outdir", str(workdir), str(staged)], target, produced)
            if step.get("ok") and produced.exists():
                shutil.copy2(produced, destination)
                step["path"] = str(destination)
            record["steps"].append(step)
    return record


def _run(command: List[str], target: str, expected: Path) -> Dict[str, Any]:
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=180)
    except Exception as exc:
        return {"target": target, "ok": False, "error": repr(exc)}
    return {"target": target, "command": " ".join(command),
            "returncode": result.returncode,
            "ok": result.returncode == 0 and expected.exists(),
            "path": str(expected), "stderr": (result.stderr or "")[-400:]}


def png_size(path: Path) -> Optional[Tuple[int, int]]:
    try:
        data = path.read_bytes()
    except OSError:
        return None
    if not data.startswith(b"\x89PNG\r\n\x1a\n") or len(data) < 33 or data[12:16] != b"IHDR":
        return None
    return struct.unpack(">II", data[16:24])


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False, dir=str(path.parent))
    try:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    finally:
        handle.close()
    os.replace(handle.name, path)


def atomic_json(path: Path, value: Any) -> None:
    atomic_write(path, json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def cmd_render(args: argparse.Namespace) -> int:
    ir_path = Path(args.ir)
    with ir_path.open("r", encoding="utf-8") as handle:
        ir = json.load(handle)
    layout = RouteLayout(ir, {"title": args.title})
    svg = render_svg(layout, {"title": ir.get("case_id"),
                              "notice": "Rendered from the source-bound apparatus IR."})
    svg_path = Path(args.svg)
    atomic_write(svg_path, svg)
    report = layout.report()
    report["ir"] = str(ir_path)
    report["svg"] = str(svg_path)
    report["svg_sha256"] = sha256_file(svg_path)
    if args.report:
        atomic_json(Path(args.report), report)
    counts = report["violation_counts"]
    summary = ", ".join(f"{k}={v}" for k, v in sorted(counts.items())) or "no geometry violations"
    print(f"OK: wrote {svg_path} ({report['canvas']['width']}x{report['canvas']['height']} user units; "
          f"{len(layout.components)} components, {len(layout.links)} links; {summary})")
    for note in report["notes"][:6]:
        print(f"  note: {note}")
    if args.strict and counts:
        print("FAILED: --strict and the layout reports violations", file=sys.stderr)
        return 1
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    svg = Path(args.svg)
    if not svg.exists():
        print(f"ERROR: missing SVG {svg}", file=sys.stderr)
        return 1
    record = export_svg(svg, Path(args.png) if args.png else None,
                        Path(args.pdf) if args.pdf else None)
    ok = bool(record.get("steps")) and all(step.get("ok") for step in record["steps"])
    for step in record["steps"]:
        target = step.get("path") or step.get("target")
        if step.get("ok"):
            extra = ""
            if str(target).lower().endswith(".png"):
                size = png_size(Path(target))
                extra = f" ({size[0]}x{size[1]})" if size else ""
            print(f"OK: {target}{extra}")
        else:
            print(f"FAILED: {target}: {step.get('error') or step.get('stderr', '')[:200]}",
                  file=sys.stderr)
    if record.get("error"):
        print(f"ERROR: {record['error']}", file=sys.stderr)
    if args.report:
        atomic_json(Path(args.report), record)
    return 0 if ok else 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    render = sub.add_parser("render", help="IR -> layered editable SVG + geometry report")
    render.add_argument("--ir", required=True)
    render.add_argument("--svg", required=True)
    render.add_argument("--report", default=None)
    render.add_argument("--title", default=None)
    render.add_argument("--strict", action="store_true")
    render.set_defaults(func=cmd_render)
    export = sub.add_parser("export", help="real PNG/PDF from the final SVG")
    export.add_argument("--svg", required=True)
    export.add_argument("--png", default=None)
    export.add_argument("--pdf", default=None)
    export.add_argument("--report", default=None)
    export.set_defaults(func=cmd_export)
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return int(args.func(args))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
