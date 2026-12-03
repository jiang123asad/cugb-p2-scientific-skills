#!/usr/bin/env python3
"""Deterministic layout and SVG engine for source-bound pathway diagrams.

Python 3 standard library only. The engine turns a validated pathway IR into a
layered, editable SVG plus a geometry report. It deliberately separates the two
kinds of work that a pathway figure needs:

* the IR (and the ``layout`` block inside it) carries the *biology*: which
  entity sits in which compartment, which edge means activation, where the
  main path runs and which loops close back;
* this engine carries the *geometry*: text measurement, compartment bands,
  column ranks, orthogonal routing, terminal markers, legend packing and a
  measured audit of the result.

Keeping geometry deterministic is what makes the output reproducible; keeping
biology in the IR is what keeps the figure reviewable line by line.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

# --------------------------------------------------------------------------
# Typography and palette
# --------------------------------------------------------------------------

# Helvetica/Arial advance widths per 1000 units for ASCII 32..126. Arial and
# Helvetica are metrically compatible, so one table serves both and stays
# within a couple of percent of the real renderer, which is enough to reserve
# boxes, wrap labels and detect overflow without any font file at runtime.
_ASCII_WIDTHS = [
    278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278,
    556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 278, 278, 584, 584, 584, 556,
    1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778,
    667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556,
    333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556,
    556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584,
]

FONT_STACK = (
    "'Helvetica Neue', Helvetica, Arial, 'Noto Sans', 'Noto Sans CJK SC', "
    "'Source Han Sans SC', 'PingFang SC', 'Microsoft YaHei', sans-serif"
)

INK = "#1B2430"          # primary text
INK_SOFT = "#4A5568"     # secondary text
INK_MUTED = "#6B7684"    # compartment captions
RULE = "#D8DFE6"         # hairlines
PAPER = "#FFFFFF"

# Kind -> (fill, stroke, label colour, glyph shape)
KIND_STYLE: Dict[str, Tuple[str, str, str, str]] = {
    "gene":            ("#DCE8F6", "#35618F", "#16324F", "rect"),
    "transcript":      ("#E2EFE4", "#3F7A4E", "#1D3D27", "rect"),
    "protein":         ("#FBE8D6", "#A9631F", "#5A3410", "ellipse"),
    "protein_family":  ("#FAE3D0", "#A9631F", "#5A3410", "capsule"),
    "protein_complex": ("#F0E2F1", "#7C4A86", "#43264A", "complex"),
    "receptor":        ("#E4E2F4", "#4F4A8C", "#2B2857", "receptor"),
    "small_molecule":  ("#FFF1C9", "#A98600", "#4D3C00", "circle"),
    "metabolite":      ("#FFF1C9", "#A98600", "#4D3C00", "circle"),
    "ion":             ("#DFF1EE", "#1F7A6B", "#0C3B34", "circle"),
    "lipid":           ("#FBE4E1", "#A34A3F", "#4F211C", "circle"),
    "carbohydrate":    ("#EFEAD8", "#7A6A32", "#3B3316", "circle"),
    "cell_type":       ("#FBFBF8", "#CFC9BC", "#3A362E", "band"),
    "cellular_structure": ("#F6F8FA", "#C9D2DB", "#3A362E", "band"),
    "compartment":     ("#F6F8FA", "#C9D2DB", "#3A362E", "band"),
    "membrane":        ("#E9EEF4", "#9AA9B8", "#3A362E", "band"),
    "other":           ("#EEF1F4", "#7C8794", "#26303A", "rect"),
}

# Edge kind -> (stroke, terminal marker, dash, verb for the optional label)
EDGE_STYLE: Dict[str, Tuple[str, str, Optional[str], str]] = {
    "activation":       ("#1F6F43", "arrow", None, "activates"),
    "inhibition":       ("#A32B2B", "bar", None, "inhibits"),
    "binding":          ("#4A5568", "none", None, "binds"),
    "modification":     ("#6B46C1", "diamond", None, "modifies"),
    "transport":        ("#0F6E8C", "arrow", None, "transports"),
    "conversion":       ("#8A6D3B", "arrow", None, "converts to"),
    "recruitment":      ("#2D6A9F", "arrow", None, "recruits"),
    "complex_formation": ("#7C4A86", "arrow", None, "forms complex with"),
}

UNDIRECTED_KINDS = {"binding", "complex_formation"}

# Compartment depth used to order horizontal bands when the IR does not say.
_DEPTH_RULES: Sequence[Tuple[float, Tuple[str, ...]]] = (
    (0.0, ("extracellular", "outside", "apoplast", "lumen", "medium", "periplasm",
           "cell wall", "extracellular space", "interstitial")),
    (2.0, ("plasma membrane", "cell membrane", "membrane", "plasmalemma", "sarcolemma")),
    (3.0, ("cytosol", "cytoplasm", "cytosolic", "hyaloplasm")),
    (4.0, ("mitochond", "chloroplast", "endoplasmic", "er ", "golgi", "lysosom",
           "peroxisom", "vacuol", "vesicle", "endosom", "autophagosom", "plastid")),
    (6.0, ("nucle", "nucleoplasm", "chromatin")),
    (7.5, ("secreted", "extracellular fluid", "blood", "serum")),
)


def _char_width(ch: str) -> float:
    code = ord(ch)
    if 32 <= code <= 126:
        return float(_ASCII_WIDTHS[code - 32])
    if code in (0x2013, 0x2014):          # en/em dash
        return 1000.0
    if code in (0x2018, 0x2019, 0x201C, 0x201D):
        return 333.0
    if code in (0x00B0, 0x00B7, 0x2022):
        return 400.0
    if 0x0370 <= code <= 0x03FF:          # Greek
        return 620.0
    if 0x0400 <= code <= 0x04FF:          # Cyrillic
        return 600.0
    if (0x1100 <= code <= 0x115F or 0x2E80 <= code <= 0xA4CF
            or 0xAC00 <= code <= 0xD7A3 or 0xF900 <= code <= 0xFAFF
            or 0xFE30 <= code <= 0xFE4F or 0xFF00 <= code <= 0xFF60
            or 0xFFE0 <= code <= 0xFFE6 or 0x20000 <= code):
        return 1000.0
    return 556.0


def measure(text: str, size: float, weight: str = "normal", tracking: float = 0.0) -> float:
    """Advance width of ``text`` in user units for the declared font stack."""
    total = sum(_char_width(ch) for ch in text) / 1000.0 * size
    total += tracking * max(len(text) - 1, 0)
    if weight in ("bold", "600", "700"):
        total *= 1.045
    return total


def wrap_text(text: str, max_width: float, size: float, weight: str = "normal",
              tracking: float = 0.0) -> List[str]:
    """Greedy wrap that never changes the characters of ``text``.

    Breaks are placed after a space or after a wide (CJK) character; no padding
    is inserted, so concatenating the lines reproduces the input exactly. That
    matters because the SVG validator re-reads the label and compares it with
    the IR: a "helpful" extra space would silently break the traceability check.
    """
    text = text.strip()
    if not text:
        return [""]
    if measure(text, size, weight, tracking) <= max_width:
        return [text]
    lines: List[str] = []
    start_index = 0
    length = len(text)
    while start_index < length:
        end_index = start_index
        last_break = -1
        while end_index < length:
            candidate = text[start_index:end_index + 1].rstrip()
            if candidate and measure(candidate, size, weight, tracking) > max_width:
                break
            end_index += 1
            if end_index < length and (text[end_index - 1] == " " or _is_wide(text[end_index - 1])):
                last_break = end_index
        if end_index >= length:
            lines.append(text[start_index:])
            break
        cut = last_break if last_break > start_index else max(end_index, start_index + 1)
        lines.append(text[start_index:cut])
        start_index = cut
    return lines or [text]


def _is_wide(ch: str) -> bool:
    return _char_width(ch) >= 990.0


# --------------------------------------------------------------------------
# Geometry primitives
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

    def intersects(self, other: "Rect", pad: float = 0.0) -> bool:
        return not (self.right + pad <= other.x or other.right + pad <= self.x
                    or self.bottom + pad <= other.y or other.bottom + pad <= self.y)

    def contains(self, px: float, py: float, pad: float = 0.0) -> bool:
        return (self.x - pad <= px <= self.right + pad
                and self.y - pad <= py <= self.bottom + pad)

    def as_list(self) -> List[float]:
        return [round(self.x, 2), round(self.y, 2), round(self.w, 2), round(self.h, 2)]


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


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
# Layout model
# --------------------------------------------------------------------------

@dataclass
class Node:
    id: str
    label: str
    kind: str
    box: Rect
    shape: str
    fill: str
    stroke: str
    text_color: str
    font_size: float
    lines: List[str] = field(default_factory=list)
    label_mode: str = "inside"      # inside | right | above | none
    italic: bool = False
    band: str = ""
    rank: int = 0
    source_ids: List[str] = field(default_factory=list)
    encoding_ids: List[str] = field(default_factory=list)
    extra: Dict[str, Any] = field(default_factory=dict)

    @property
    def line_height(self) -> float:
        return self.font_size * 1.22


@dataclass
class Edge:
    id: str
    kind: str
    source: str
    target: str
    points: List[Tuple[float, float]]
    stroke: str
    width: float
    marker_end: Optional[str] = None
    marker_start: Optional[str] = None
    dash: Optional[str] = None
    label: Optional[str] = None
    label_at: Optional[Tuple[float, float]] = None
    label_size: float = 10.0
    source_ids: List[str] = field(default_factory=list)
    encoding_ids: List[str] = field(default_factory=list)
    extra: Dict[str, Any] = field(default_factory=dict)


@dataclass
class Band:
    id: str
    label: str
    kind: str
    box: Rect
    fill: str
    stroke: str
    label_color: str
    is_membrane: bool = False
    content: Optional[Rect] = None
    label_w: float = 0.0

    def inner(self) -> Rect:
        return self.content or self.box


@dataclass
class LegendItem:
    id: str
    label: str
    mapping_id: str
    swatch: str          # line | node
    stroke: str
    fill: str
    marker: Optional[str]
    shape: str
    box: Rect = field(default_factory=lambda: Rect(0, 0, 0, 0))
    source_ids: List[str] = field(default_factory=list)


@dataclass
class LegendGroup:
    title: str
    items: List[LegendItem] = field(default_factory=list)
    title_y: float = 0.0


class LayoutError(RuntimeError):
    pass


# --------------------------------------------------------------------------
# Canvas parsing
# --------------------------------------------------------------------------

_SIZE_RE = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*(px|pt|mm|cm|in)?\s*$", re.IGNORECASE)


def parse_length(value: Any, default: float = 0.0) -> Tuple[float, str]:
    """Return (user units, original literal). ``None``/empty -> default."""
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
    if unit == "px":
        return number, text
    if unit == "pt":
        return number * 96.0 / 72.0, text
    if unit == "mm":
        return number * 96.0 / 25.4, text
    if unit == "cm":
        return number * 96.0 / 2.54, text
    if unit == "in":
        return number * 96.0, text
    return number, text


# --------------------------------------------------------------------------
# Builder
# --------------------------------------------------------------------------

class PathwayLayout:
    """Compute and hold the geometry of one pathway figure."""

    def __init__(self, ir: Dict[str, Any], options: Optional[Dict[str, Any]] = None) -> None:
        self.ir = ir
        self.options = options or {}
        layout = ir.get("layout") if isinstance(ir.get("layout"), dict) else {}
        self.layout_opts: Dict[str, Any] = dict(layout)
        self.layout_opts.update({k: v for k, v in self.options.items() if v is not None})

        canvas = ir.get("canvas") if isinstance(ir.get("canvas"), dict) else {}
        self.width, self.width_literal = parse_length(canvas.get("width"), 1200.0)
        self.height, self.height_literal = parse_length(canvas.get("height"), 800.0)
        if self.width <= 0:
            self.width, self.width_literal = 1200.0, "1200"
        if self.height <= 0:
            self.height, self.height_literal = 800.0, "800"

        # One typographic scale for the whole figure keeps every relative size
        # stable when the requested canvas changes.
        self.s = clamp(math.sqrt(self.width * self.height) / math.sqrt(1200.0 * 800.0), 0.72, 1.9)
        self.margin = 26.0 * self.s
        label_scale = self.opt("label_scale", 1.0)
        if type(label_scale) not in (int, float) or not 1.0 <= label_scale <= 1.6:
            raise LayoutError("layout.label_scale must be between 1 and 1.6")
        self.font_entity = 12.5 * self.s * label_scale
        self.font_edge = 9.5 * self.s * label_scale
        self.font_legend = 9.5 * self.s * label_scale
        self.font_legend_title = 9.5 * self.s * label_scale
        self.font_band = 9.0 * self.s * label_scale
        self.font_title = 17.0 * self.s
        self.font_subtitle = 10.5 * self.s
        self.arrow_len = 9.0 * self.s

        self.entities: Dict[str, Dict[str, Any]] = {
            e["id"]: e for e in ir.get("entities", []) if isinstance(e, dict) and e.get("id")
        }
        self.edges_raw: List[Dict[str, Any]] = [
            e for e in ir.get("edges", []) if isinstance(e, dict) and e.get("id")
        ]
        self.edges: Dict[str, Dict[str, Any]] = {e["id"]: e for e in self.edges_raw}
        self.locations: List[Dict[str, Any]] = [
            l for l in ir.get("locations", []) if isinstance(l, dict)
        ]
        self.topology: Dict[str, Any] = ir.get("topology") if isinstance(ir.get("topology"), dict) else {}

        self.nodes: Dict[str, Node] = {}
        self.bands: List[Band] = []
        self.band_by_id: Dict[str, Band] = {}
        self.edges: Dict[str, Edge] = {}
        self.legend_groups: List[LegendGroup] = []
        self.legend_box: Optional[Rect] = None
        self.title_box: Optional[Rect] = None
        self.content: Rect = Rect(self.margin, self.margin, self.width - 2 * self.margin,
                                  self.height - 2 * self.margin)
        self.notes: List[str] = []
        self.violations: List[Dict[str, Any]] = []

        self._build()

    # -- helpers ---------------------------------------------------------
    def opt(self, key: str, default: Any) -> Any:
        value = self.layout_opts.get(key, default)
        return default if value is None else value

    def entity_kind(self, entity_id: str) -> str:
        return str(self.entities.get(entity_id, {}).get("kind", "other"))

    def entity_label(self, entity_id: str) -> str:
        entity = self.entities.get(entity_id, {})
        label = entity.get("label")
        if isinstance(label, str) and label.strip():
            return label.strip()
        return entity_id

    def source_ids(self, item: Dict[str, Any]) -> List[str]:
        ids: List[str] = []
        for ref in item.get("evidence", []) or []:
            if isinstance(ref, dict) and isinstance(ref.get("source_id"), str):
                if ref["source_id"] not in ids:
                    ids.append(ref["source_id"])
        return ids

    # -- build -----------------------------------------------------------
    def _build(self) -> None:
        self._plan_furniture()
        self._plan_ranks()
        self._plan_bands()
        self._place_nodes()
        self._route_edges()
        self._plan_legend()
        self._resolve_overlaps()
        self._audit()

    # ---- furniture: title block and legend reservation -----------------
    def _plan_furniture(self) -> None:
        top = self.margin
        title = self.opt("title", self.ir.get("title"))
        subtitle = self.opt("subtitle", self.ir.get("subtitle"))
        if isinstance(title, str) and title.strip():
            self.title_text = title.strip()
            self.subtitle_text = subtitle.strip() if isinstance(subtitle, str) and subtitle.strip() else ""
            height = self.font_title * 1.15
            if self.subtitle_text:
                height += self.font_subtitle * 1.35
            self.title_box = Rect(self.margin, top, self.width - 2 * self.margin, height)
            top += height + 12.0 * self.s
        else:
            self.title_text = ""
            self.subtitle_text = ""

        self._legend_anchor_top = top

        # Legend height is estimated before layout so bands never run under it.
        legend_mode = str(self.opt("legend", "bottom")).lower()
        self.legend_mode = legend_mode
        legend_height = 0.0
        if legend_mode != "none":
            self._collect_legend_items()
            if self.legend_groups:
                legend_height = self._estimate_legend_height()

        self.legend_reserved = legend_height
        bottom = self.height - self.margin - legend_height
        self.content = Rect(self.margin, top, self.width - 2 * self.margin, max(bottom - top, 40.0))

    def _collect_legend_items(self) -> None:
        groups: List[LegendGroup] = []
        for mapping in self.ir.get("visual_mappings", []) or []:
            if not isinstance(mapping, dict):
                continue
            mapping_id = str(mapping.get("id", ""))
            target_type = str(mapping.get("target_type", "edge"))
            channel = str(mapping.get("channel", "marker"))
            items: List[LegendItem] = []
            for item in mapping.get("legend_items", []) or []:
                if not isinstance(item, dict):
                    continue
                visual = item.get("visual") if isinstance(item.get("visual"), dict) else {}
                kind = str(item.get("value", ""))
                if target_type == "edge":
                    style = EDGE_STYLE.get(kind, ("#4A5568", "arrow", None, ""))
                    stroke = str(visual.get("stroke") or style[0])
                    marker = visual.get("marker_end")
                    if marker is None:
                        marker = style[1]
                    marker = str(marker)
                    items.append(LegendItem(
                        id=str(item.get("id", "")),
                        label=str(item.get("label", "")),
                        mapping_id=mapping_id,
                        swatch="line",
                        stroke=stroke,
                        fill="none",
                        marker=None if marker in ("none", "") else marker,
                        shape="line",
                        source_ids=self.source_ids(mapping),
                    ))
                else:
                    entity_id = str(item.get("value", ""))
                    kind_name = self.entity_kind(entity_id) if entity_id in self.entities else "other"
                    fill, stroke, _, shape = KIND_STYLE.get(kind_name, KIND_STYLE["other"])
                    items.append(LegendItem(
                        id=str(item.get("id", "")),
                        label=str(item.get("label", "")),
                        mapping_id=mapping_id,
                        swatch="node",
                        stroke=str(visual.get("stroke") or stroke),
                        fill=str(visual.get("fill") or fill),
                        marker=None,
                        shape=shape,
                        source_ids=self.source_ids(mapping),
                    ))
            if items:
                title = str(mapping.get("legend_title") or channel)
                existing = next((g for g in groups if g.title == title), None)
                if existing is not None:
                    existing.items.extend(items)
                else:
                    groups.append(LegendGroup(title=title, items=items))
        self.legend_groups = groups

    def _legend_pack(self, x0: float, y0: float, width: float) -> Tuple[float, List[Tuple[Any, Any, float, float]]]:
        """Single source of truth for legend geometry.

        Returns the required height and one placement record per item so the
        reservation made before layout and the drawing pass cannot disagree.
        """
        line_h = max(self.font_legend * 2.0, 19.0 * self.s)
        swatch_w = 28.0 * self.s
        gap = 20.0 * self.s
        limit = x0 + width
        y = y0
        placements: List[Tuple[Any, Any, float, float]] = []
        for group in self.legend_groups:
            y += self.font_legend_title * 1.45
            group.title_y = y
            y += 5.0 * self.s
            row_y = y
            x = x0
            for item in group.items:
                item_w = swatch_w + 7.0 * self.s + measure(item.label, self.font_legend) + gap
                if x + item_w > limit and x > x0 + 0.5:
                    x = x0
                    row_y += line_h
                placements.append((group, item, x, row_y))
                x += item_w
            y = row_y + line_h
        return y - y0, placements

    def _legend_width(self) -> float:
        return self.width - 2 * self.margin - 24.0 * self.s

    def _estimate_legend_height(self) -> float:
        height, _ = self._legend_pack(self.margin + 12.0 * self.s, 0.0, self._legend_width())
        return height + 14.0 * self.s

    def _plan_legend(self) -> None:
        if self.legend_mode == "none" or not self.legend_groups:
            self.legend_box = None
            return
        # Several mechanism mappings usually share one legend heading; merge
        # them so the heading is not repeated once per interaction kind.
        merged: List[LegendGroup] = []
        by_title: Dict[str, LegendGroup] = {}
        for group in self.legend_groups:
            if group.title in by_title:
                by_title[group.title].items.extend(group.items)
            else:
                by_title[group.title] = group
                merged.append(group)
        self.legend_groups = merged

        top = self.height - self.margin - self.legend_reserved
        self.legend_box = Rect(self.margin, top, self.width - 2 * self.margin, self.legend_reserved)
        x0 = self.legend_box.x + 12.0 * self.s
        _, placements = self._legend_pack(x0, self.legend_box.y + 8.0 * self.s, self._legend_width())
        line_h = max(self.font_legend * 2.0, 19.0 * self.s)
        for _, item, x, row_y in placements:
            item.box = Rect(x, row_y, 0, line_h)
        for group in self.legend_groups:
            group.title_y = min(
                (p[3] for p in placements if p[0] is group), default=group.title_y
            ) - self.font_legend * 0.55

    # ---- bands ---------------------------------------------------------
    def _depth_score(self, entity: Dict[str, Any]) -> float:
        text = (str(entity.get("label", "")) + " " + str(entity.get("id", ""))).lower()
        for score, needles in _DEPTH_RULES:
            for needle in needles:
                if needle in text:
                    return score
        return 3.5

    def _plan_bands(self) -> None:
        """Decide the vertical order and heights of compartment bands."""
        location_ids: List[str] = []
        for entity_id, entity in self.entities.items():
            if str(entity.get("kind")) in {"compartment", "membrane", "cell_type", "cellular_structure"}:
                location_ids.append(entity_id)
        for location in self.locations:
            target = location.get("location_id")
            if isinstance(target, str) and target in self.entities and target not in location_ids:
                location_ids.append(target)

        declared = self.opt("bands", None)
        if isinstance(declared, list) and declared:
            ordered = [str(item) for item in declared if str(item) in self.entities]
            for entity_id in location_ids:
                if entity_id not in ordered:
                    ordered.append(entity_id)
        else:
            ordered = sorted(
                location_ids,
                key=lambda eid: (
                    self._depth_score(self.entities[eid]),
                    location_ids.index(eid),
                ),
            )

        # Entities that live in each band, used for height weights.
        members: Dict[str, List[str]] = {band_id: [] for band_id in ordered}
        for location in self.locations:
            target = location.get("location_id")
            entity_id = location.get("entity_id")
            if target in members and entity_id in self.entities:
                if str(self.entities[entity_id].get("kind")) not in {
                    "compartment", "membrane", "cell_type", "cellular_structure"
                }:
                    members[target].append(entity_id)

        membrane_ids = [b for b in ordered if self.entity_kind(b) == "membrane"]
        solid_ids = [b for b in ordered if b not in membrane_ids]

        if not ordered:
            # No compartment declared: one implicit canvas band.
            band = Band(
                id="band-canvas", label="", kind="compartment",
                box=Rect(self.content.x, self.content.y, self.content.w, self.content.h),
                fill=PAPER, stroke="none", label_color=INK_MUTED,
            )
            band.content = band.box.expand(-10.0 * self.s)
            self.bands = [band]
            self.band_by_id[band.id] = band
            self._assign_bands({}, ordered)
            return

        membrane_h = 34.0 * self.s
        available = self.content.h - membrane_h * len(membrane_ids)
        # Height follows the number of *rows* a band needs, not its member
        # count: four proteins in one chain still occupy a single row.
        rows: Dict[str, int] = {}
        for band_id in solid_ids:
            per_rank: Dict[int, int] = {}
            for entity_id in members.get(band_id, []):
                value = self.rank.get(entity_id, 0)
                per_rank[value] = per_rank.get(value, 0) + 1
            rows[band_id] = max(per_rank.values()) if per_rank else 1

        label_h = self.font_band * 1.9
        row_need = 54.0 * self.s
        needed = {bid: label_h + rows[bid] * row_need + 10.0 * self.s for bid in solid_ids}
        surplus = available - sum(needed.values())
        if surplus > 0:
            total_rows = sum(rows.values()) or 1
            heights = {bid: needed[bid] + surplus * (rows[bid] / total_rows) for bid in solid_ids}
        else:
            # Not enough room: compress towards the minimum and record it.
            floor = label_h + 34.0 * self.s
            scale = max(available / max(sum(needed.values()), 1.0), 0.0)
            heights = {bid: max(floor, needed[bid] * scale) for bid in solid_ids}
            if sum(heights.values()) > available:
                factor = available / sum(heights.values())
                heights = {bid: heights[bid] * factor for bid in solid_ids}
                self.notes.append("compartment bands are tighter than the recommended row spacing")

        y = self.content.y
        placed: List[Band] = []
        for band_id in ordered:
            kind = self.entity_kind(band_id)
            if kind == "membrane":
                box = Rect(self.content.x, y, self.content.w, membrane_h)
                fill, stroke, label_color, _ = KIND_STYLE["membrane"]
                band = Band(band_id, self.entity_label(band_id), kind, box,
                            fill, stroke, label_color, is_membrane=True)
                band.label_w = measure(band.label, self.font_band, "600", 0.7 * self.s) + 20 * self.s
                band.content = Rect(box.x + 10 * self.s, box.y, box.w - 20 * self.s, box.h)
                placed.append(band)
                y += membrane_h
            else:
                height = heights.get(band_id, label_h + row_need)
                box = Rect(self.content.x, y, self.content.w, height)
                fill, stroke, label_color, _ = KIND_STYLE.get(kind, KIND_STYLE["compartment"])
                band = Band(band_id, self.entity_label(band_id), kind, box,
                            fill, stroke, label_color)
                band.content = Rect(
                    box.x + 12.0 * self.s, box.y + label_h,
                    box.w - 24.0 * self.s, box.h - label_h - 8.0 * self.s,
                )
                placed.append(band)
                y += height

        # If the stack overflows, compress proportionally rather than clipping.
        overflow = y - self.content.bottom
        if overflow > 0.5:
            scale = self.content.h / max(y - self.content.y, 1.0)
            cy = self.content.y
            for band in placed:
                old = band.box
                band.box = Rect(old.x, cy, old.w, old.h * scale)
                cy += band.box.h
                if band.is_membrane:
                    band.content = Rect(band.box.x + 10 * self.s, band.box.y,
                                        band.box.w - 20 * self.s, band.box.h)
                else:
                    band.content = Rect(band.box.x + 12 * self.s, band.box.y + label_h,
                                        band.box.w - 24 * self.s,
                                        max(band.box.h - label_h - 8 * self.s, 12 * self.s))
            self.notes.append(
                f"bands compressed by {1 - scale:.2f} to fit the requested canvas height"
            )

        self.bands = placed
        self.band_by_id = {band.id: band for band in placed}

        assignment: Dict[str, str] = {}
        for location in self.locations:
            target = location.get("location_id")
            entity_id = location.get("entity_id")
            if target in self.band_by_id and entity_id in self.entities:
                if str(self.entities[entity_id].get("kind")) in {
                    "compartment", "membrane", "cell_type", "cellular_structure"
                }:
                    continue
                # Prefer a membrane band for membrane-bound entities.
                relation = str(location.get("relation", "within"))
                current = assignment.get(entity_id)
                if current is None:
                    assignment[entity_id] = target
                elif relation in {"integral_membrane", "membrane_associated"} and \
                        self.band_by_id[target].is_membrane and not self.band_by_id[current].is_membrane:
                    assignment[entity_id] = target
        self._assign_bands(assignment, ordered)

    def _assign_bands(self, assignment: Dict[str, str], ordered: List[str]) -> None:
        """Attach every non-location entity to a band, with an honest default."""
        default_band = None
        for band_id in ordered:
            if not self.band_by_id[band_id].is_membrane:
                default_band = band_id
                break
        if default_band is None and self.bands:
            default_band = self.bands[-1].id
        self.node_band: Dict[str, str] = {}
        for entity_id, entity in self.entities.items():
            if str(entity.get("kind")) in {"compartment", "membrane", "cell_type", "cellular_structure"}:
                continue
            band_id = assignment.get(entity_id)
            if band_id is None:
                band_id = default_band or ""
                self.notes.append(
                    f"entity {entity_id!r} has no evidenced location; placed in {band_id or 'the canvas'}"
                )
            self.node_band[entity_id] = band_id

    # ---- ranks ---------------------------------------------------------
    def _plan_ranks(self) -> None:
        """Longest-path column rank.

        Cycles are broken at the back edge instead of being rejected: a real
        mechanism often closes a loop (kinase -> adaptor -> kinase), and the
        figure must still open into a readable left-to-right chain. Edges that
        the IR declares as feedback are excluded outright so the return path
        can be routed around the outside.
        """
        feedback_edges = set()
        for loop in self.topology.get("feedback_loops", []) or []:
            if isinstance(loop, dict):
                for edge_id in loop.get("edge_ids", []) or []:
                    feedback_edges.add(str(edge_id))
        self.feedback_edges = feedback_edges

        incoming: Dict[str, List[str]] = {eid: [] for eid in self.entities
                                          if str(self.entities[eid].get("kind")) not in
                                          {"compartment", "membrane", "cell_type", "cellular_structure"}}
        adjacency: Dict[str, List[str]] = {eid: [] for eid in incoming}
        for edge in self.edges_raw:
            if edge.get("id") in feedback_edges or not edge.get("directed"):
                continue
            source, target = edge.get("source"), edge.get("target")
            if source in incoming and target in incoming and source != target:
                adjacency[source].append(target)
                incoming[target].append(source)

        # 1. Break every cycle at its DFS back edges, so the remaining graph is
        #    a DAG and ranks stay deterministic for any input.
        colour: Dict[str, int] = {eid: 0 for eid in incoming}   # 0 white, 1 grey, 2 black
        back_edges: List[Tuple[str, str]] = []

        def visit(node: str) -> None:
            colour[node] = 1
            for nxt in adjacency[node]:
                if colour[nxt] == 1:
                    back_edges.append((node, nxt))
                elif colour[nxt] == 0:
                    visit(nxt)
            colour[node] = 2

        for entity_id in incoming:
            if colour[entity_id] == 0:
                visit(entity_id)
        for upstream, downstream in back_edges:
            if downstream in adjacency[upstream]:
                adjacency[upstream].remove(downstream)
                incoming[downstream].remove(upstream)

        # 2. Longest path over the DAG.
        rank: Dict[str, int] = {eid: 0 for eid in incoming}
        self.rank = rank
        indegree = {eid: len(incoming[eid]) for eid in incoming}
        queue = sorted([eid for eid, value in indegree.items() if value == 0],
                       key=self._entity_order_key)
        while queue:
            current = queue.pop(0)
            for nxt in adjacency[current]:
                rank[nxt] = max(rank[nxt], rank[current] + 1)
                indegree[nxt] -= 1
                if indegree[nxt] == 0:
                    queue.append(nxt)
                    queue.sort(key=self._entity_order_key)
        self.rank = rank

        # 3. A bound pair belongs in one column: an undirected edge carries no
        #    direction, so aligning the two endpoints is the honest reading.
        for edge in self.edges_raw:
            if edge.get("directed"):
                continue
            source, target = edge.get("source"), edge.get("target")
            if source in rank and target in rank and not incoming.get(target):
                rank[target] = rank[source]

        # 4. The declared main path is authoritative for reading order.
        edges_by_id = {str(e.get("id")): e for e in self.edges_raw}
        for edge_id in self.topology.get("main_path", []) or []:
            edge = edges_by_id.get(str(edge_id))
            if not edge or not edge.get("directed"):
                continue
            source, target = edge.get("source"), edge.get("target")
            if source in rank and target in rank and rank[target] <= rank[source]:
                rank[target] = rank[source] + 1

        # 5. A node reached only by a return path should sit next to the node it
        #    regulates, not at the far left of the canvas.
        for entity_id in list(rank):
            if incoming.get(entity_id):
                continue
            if rank[entity_id] != 0:
                continue
            targets = [t for s, t in ((e.get("source"), e.get("target"))
                                      for e in self.edges_raw
                                      if e.get("id") in feedback_edges)
                       if s == entity_id and t in rank]
            if targets:
                rank[entity_id] = max(rank[t] for t in targets)

        self.rank = rank
        self.max_rank = max(rank.values()) if rank else 0

    def _entity_order_key(self, entity_id: str) -> Tuple[int, int]:
        order = list(self.entities).index(entity_id) if entity_id in self.entities else 999
        return (self.rank.get(entity_id, 0), order)

    # ---- nodes ---------------------------------------------------------
    def _place_nodes(self) -> None:
        # 1. size every node from its measured label
        for entity_id, band_id in self.node_band.items():
            self.nodes[entity_id] = self._make_node(entity_id, band_id)

        # 2. column widths from the widest node per rank
        columns: Dict[int, float] = {}
        for node in self.nodes.values():
            if node.band and self.band_by_id.get(node.band) and self.band_by_id[node.band].is_membrane:
                width = max(node.box.w, self.font_entity * 6.0)
            else:
                width = node.box.w
            columns[node.rank] = max(columns.get(node.rank, 0.0), width)

        ranks = sorted(columns)
        if not ranks:
            return
        gap = clamp(self.content.w * 0.045, 26.0 * self.s, 70.0 * self.s)
        total = sum(columns[r] for r in ranks) + gap * max(len(ranks) - 1, 0)
        if total > self.content.w:
            # Shrink gaps first, then columns, so nothing leaves the canvas.
            gap = max(10.0 * self.s, (self.content.w - sum(columns.values())) / max(len(ranks) - 1, 1))
            total = sum(columns[r] for r in ranks) + gap * max(len(ranks) - 1, 0)
            if total > self.content.w:
                factor = self.content.w / total
                for r in ranks:
                    columns[r] *= factor
                gap *= factor
                total = self.content.w
        else:
            gap += (self.content.w - total) / max(len(ranks) - 1, 1) if len(ranks) > 1 else 0.0

        col_x: Dict[int, float] = {}
        cursor = self.content.x
        for r in ranks:
            col_x[r] = cursor
            cursor += columns[r] + gap
        if len(ranks) == 1:
            col_x[ranks[0]] = self.content.x + (self.content.w - columns[ranks[0]]) / 2.0
        else:
            shift = (self.content.right - (cursor - gap)) / 2.0
            for r in ranks:
                col_x[r] += shift

        # 3. rows inside each band: parallel branches stack vertically
        for band in self.bands:
            group: Dict[int, List[Node]] = {}
            for node in self.nodes.values():
                if node.band == band.id:
                    group.setdefault(node.rank, []).append(node)
            if not group:
                continue
            area = band.inner()
            rows = max(len(items) for items in group.values())
            row_h = area.h / rows
            left_limit = area.x + (band.label_w if band.is_membrane else 0.0)
            for rank_value, items in group.items():
                items.sort(key=lambda n: (self._entity_order_key(n.id), n.id))
                for index, node in enumerate(items):
                    x = col_x.get(rank_value, area.x)
                    width = columns.get(rank_value, node.box.w)
                    node.box.x = x + (width - node.box.w) / 2.0
                    if rows == 1:
                        node.box.y = area.cy - node.box.h / 2.0
                    else:
                        node.box.y = area.y + row_h * (index + 0.5) - node.box.h / 2.0
                    node.box.x = max(node.box.x, left_limit)
                    node.box.x = clamp(node.box.x, area.x, max(area.right - node.box.w, area.x))
                    if node.shape == "receptor":
                        # A transmembrane receptor legitimately sticks out of
                        # both faces of the membrane band.
                        node.box.y = clamp(node.box.y, self.content.y,
                                           max(self.content.bottom - node.box.h, self.content.y))
                    else:
                        node.box.y = clamp(node.box.y, area.y,
                                           max(area.bottom - node.box.h, area.y))

    def _make_node(self, entity_id: str, band_id: str) -> Node:
        entity = self.entities[entity_id]
        kind = str(entity.get("kind", "other"))
        label = self.entity_label(entity_id)
        fill, stroke, text_color, shape = KIND_STYLE.get(kind, KIND_STYLE["other"])
        italic = kind in {"gene", "transcript"}
        band = self.band_by_id.get(band_id)

        size = self.font_entity
        if shape == "band":
            # Location entities are drawn by _plan_bands, not as nodes.
            shape = "rect"

        if shape in {"circle"}:
            max_text = 96.0 * self.s
        elif shape == "receptor":
            max_text = 120.0 * self.s
        else:
            max_text = clamp(self.content.w / max(self.max_rank + 1, 3) * 0.92,
                             92.0 * self.s, 210.0 * self.s)

        lines = wrap_text(label, max_text, size, tracking=0.0)
        text_w = max(measure(line.rstrip(), size) for line in lines)
        line_h = size * 1.22
        text_h = line_h * len(lines)

        pad_x, pad_y = 11.0 * self.s, 7.0 * self.s
        if shape == "ellipse":
            # An ellipse narrows away from its centre line, so the box needs a
            # wider allowance than a rectangle for the same text.
            width = text_w * 1.34 + 2 * pad_x
            height = text_h * 1.55 + 2 * pad_y
            width = max(width, 58.0 * self.s)
            height = max(height, 36.0 * self.s)
        elif shape == "capsule":
            width = text_w + 2 * pad_x + 10.0 * self.s
            height = text_h + 2 * pad_y
            height = max(height, 30.0 * self.s)
        elif shape == "complex":
            width = text_w + 2 * pad_x + 12.0 * self.s
            height = text_h + 2 * pad_y + 6.0 * self.s
        elif shape == "circle":
            radius = max(13.0 * self.s, text_h * 0.5 + 8.0 * self.s)
            width = height = radius * 2.0
        elif shape == "receptor":
            width = 30.0 * self.s
            height = (band.box.h + 30.0 * self.s) if band else 60.0 * self.s
        else:
            width = text_w + 2 * pad_x
            height = text_h + 2 * pad_y
            height = max(height, 30.0 * self.s)

        # Receptors, circles and long labels read better with an outside label.
        label_mode = "inside"
        if shape in {"receptor", "circle"}:
            label_mode = "right"
        elif measure(label, size) > width - 2 * pad_x + 0.5 and shape == "ellipse":
            label_mode = "inside"

        node = Node(
            id=entity_id, label=label, kind=kind,
            box=Rect(0, 0, width, height), shape=shape,
            fill=fill, stroke=stroke, text_color=text_color,
            font_size=size, lines=lines, label_mode=label_mode, italic=italic,
            band=band_id, rank=self.rank.get(entity_id, 0),
            source_ids=self.source_ids(entity),
        )
        for mapping in self.ir.get("visual_mappings", []) or []:
            if isinstance(mapping, dict) and mapping.get("target_type") == "entity" \
                    and entity_id in (mapping.get("target_ids") or []):
                node.encoding_ids.append(str(mapping.get("id", "")))
                visual = self._visual_for(mapping, entity_id)
                if "fill" in visual:
                    node.fill = str(visual["fill"])
                if "stroke" in visual:
                    node.stroke = str(visual["stroke"])
        return node

    def _visual_for(self, mapping: Dict[str, Any], target_id: str) -> Dict[str, Any]:
        for item in mapping.get("legend_items", []) or []:
            if isinstance(item, dict) and str(item.get("value")) == target_id:
                visual = item.get("visual")
                return visual if isinstance(visual, dict) else {}
        for datum in mapping.get("data", []) or []:
            if isinstance(datum, dict) and str(datum.get("target_id")) == target_id:
                value = datum.get("value")
                for item in mapping.get("legend_items", []) or []:
                    if isinstance(item, dict) and item.get("value") == value:
                        visual = item.get("visual")
                        return visual if isinstance(visual, dict) else {}
        return {}

    # ---- edges ---------------------------------------------------------
    def _anchor(self, node: Node, target: Node, vertical: bool) -> Tuple[float, float, str]:
        if vertical:
            if target.box.cy >= node.box.cy:
                return node.box.cx, node.box.bottom, "bottom"
            return node.box.cx, node.box.y, "top"
        if target.box.cx >= node.box.cx:
            return node.box.right, node.box.cy, "right"
        return node.box.x, node.box.cy, "left"

    def _route_edges(self) -> None:
        lanes: Dict[Tuple[str, str], int] = {}
        for edge in self.edges_raw:
            edge_id = str(edge.get("id"))
            source_id, target_id = edge.get("source"), edge.get("target")
            if source_id not in self.nodes or target_id not in self.nodes:
                self.notes.append(f"edge {edge_id!r} skipped: endpoint is not a drawn entity")
                continue
            source_node, target_node = self.nodes[source_id], self.nodes[target_id]
            kind = str(edge.get("kind", "other"))
            stroke, marker, dash, verb = EDGE_STYLE.get(kind, ("#4A5568", "arrow", None, kind))
            directed = bool(edge.get("directed")) and kind not in UNDIRECTED_KINDS

            vertical = self._needs_vertical(source_node, target_node)
            sx, sy, side = self._anchor(source_node, target_node, vertical)
            tx, ty, tside = self._anchor(target_node, source_node, vertical)

            # A return path only needs to leave the flow when it actually runs
            # backwards across compartments. Two nodes in one band are better
            # served by a direct short connector.
            is_feedback = (edge_id in self.feedback_edges
                           and target_node.rank <= source_node.rank
                           and target_node.band != source_node.band)
            points = self._path_points(sx, sy, tx, ty, side, tside, is_feedback, lanes,
                                       source_id, target_id)
            if not is_feedback:
                points = self._avoid_nodes(points, source_id, target_id)

            label = None
            if kind == "modification":
                modification = edge.get("modification") if isinstance(edge.get("modification"), dict) else {}
                label = str(modification.get("type") or "modification")
                site = modification.get("site")
                if isinstance(site, str) and site.strip():
                    label += f" ({site.strip()})"
            elif edge.get("label"):
                label = str(edge["label"])
            elif self.opt("edge_labels", "auto") == "all":
                label = verb

            label_at = self._label_point(points) if label else None
            line_width = 1.9 * self.s
            if kind == "activation":
                line_width = 2.0 * self.s

            rendered = Edge(
                id=edge_id, kind=kind, source=source_id, target=target_id,
                points=points, stroke=stroke, width=line_width,
                marker_end=marker if directed else None,
                marker_start=None, dash=dash,
                label=label, label_at=label_at, label_size=self.font_edge,
                source_ids=self.source_ids(edge),
            )
            for mapping in self.ir.get("visual_mappings", []) or []:
                if isinstance(mapping, dict) and mapping.get("target_type") == "edge" \
                        and edge_id in (mapping.get("target_ids") or []):
                    rendered.encoding_ids.append(str(mapping.get("id", "")))
                    visual = self._visual_for(mapping, edge_id)
                    if "stroke" in visual:
                        rendered.stroke = str(visual["stroke"])
                    if "dash" in visual:
                        rendered.dash = str(visual["dash"])
                    if "marker_end" in visual and directed:
                        candidate = str(visual["marker_end"])
                        if candidate and candidate != "none":
                            rendered.marker_end = candidate
            if kind == "transport":
                transport = edge.get("transport") if isinstance(edge.get("transport"), dict) else {}
                rendered.extra["from_location"] = transport.get("from_location")
                rendered.extra["to_location"] = transport.get("to_location")
            self.edges[edge_id] = rendered

    def _needs_vertical(self, source: Node, target: Node) -> bool:
        if source.band != target.band:
            return True
        return abs(target.box.cy - source.box.cy) > max(source.box.h, target.box.h) * 0.6

    def _path_points(
        self, sx: float, sy: float, tx: float, ty: float,
        side: str, tside: str, feedback: bool,
        lanes: Dict[Tuple[str, str], int], source_id: str, target_id: str,
    ) -> List[Tuple[float, float]]:
        stub = 10.0 * self.s
        key = (source_id, target_id)
        lane = lanes.get(key, 0)
        lanes[key] = lane + 1
        lane_offset = lane * 5.0 * self.s

        if feedback:
            # Route around the outside so the loop reads as a return path.
            right_side = (sx + tx) / 2.0 >= self.content.cx
            out_x = self.content.right + 14.0 * self.s + lane_offset if right_side \
                else self.content.x - 14.0 * self.s - lane_offset
            start = (sx, sy)
            if side == "right":
                return [start, (out_x, sy), (out_x, ty), (tx, ty)]
            if side == "bottom":
                return [start, (sx, sy + stub), (out_x, sy + stub), (out_x, ty), (tx, ty)]
            return [start, (out_x, sy), (out_x, ty), (tx, ty)]

        if side in ("bottom", "top") and tside in ("top", "bottom"):
            direction = 1.0 if side == "bottom" else -1.0
            if abs(ty - sy) < stub * 2.2:
                return [(sx, sy), (tx, ty)]
            mid = (sy + ty) / 2.0 + (lane_offset if lane else 0.0) * direction
            return [(sx, sy), (sx, mid), (tx, mid), (tx, ty)]

        if side in ("right", "left") and tside in ("left", "right"):
            if abs(tx - sx) < stub * 2.2:
                return [(sx, sy), (tx, ty)]
            mid = (sx + tx) / 2.0
            return [(sx, sy), (mid, sy), (mid, ty), (tx, ty)]

        if side == "right":
            return [(sx, sy), (sx + stub, sy), (sx + stub, ty), (tx, ty)]
        if side == "left":
            return [(sx, sy), (sx - stub, sy), (sx - stub, ty), (tx, ty)]
        if side == "bottom":
            return [(sx, sy), (sx, sy + stub), (tx, sy + stub), (tx, ty)]
        return [(sx, sy), (sx, sy - stub), (tx, sy - stub), (tx, ty)]

    def _avoid_nodes(self, points: List[Tuple[float, float]], source_id: str,
                     target_id: str) -> List[Tuple[float, float]]:
        """Detour a straight run that would cross an unrelated entity box.

        Same-row connections are the usual offender: the direct line passes
        through whatever sits between the two nodes. Offsetting the crossing
        segment above or below the row keeps the reading order intact and
        removes the ambiguity of a line that appears to touch a third entity.
        """
        obstacles = [n.box.expand(3.0 * self.s) for nid, n in self.nodes.items()
                     if nid not in (source_id, target_id)]
        if not obstacles or len(points) < 2:
            return points

        def blocked(candidate: List[Tuple[float, float]]) -> bool:
            for start, end in zip(candidate, candidate[1:]):
                for px, py in self._sample([start, end], 4.0):
                    for box in obstacles:
                        if box.contains(px, py):
                            return True
            return False

        if not blocked(points):
            return points

        # Try progressively larger vertical offsets, then horizontal ones.
        for step in (10.0, 16.0, 24.0, 34.0, 46.0):
            offset = step * self.s
            for direction in (-1.0, 1.0):
                if len(points) == 2:
                    (ax, ay), (bx, by) = points
                    mid_y = (ay + by) / 2.0 + direction * offset
                    candidate = [(ax, ay), (ax, mid_y), (bx, mid_y), (bx, by)]
                else:
                    candidate = list(points)
                    # Shift the long crossing segment only.
                    lengths = [math.hypot(b[0] - a[0], b[1] - a[1])
                               for a, b in zip(points, points[1:])]
                    index = lengths.index(max(lengths))
                    a, b = candidate[index], candidate[index + 1]
                    if abs(a[1] - b[1]) < 0.5:            # horizontal run
                        candidate[index] = (a[0], a[1] + direction * offset)
                        candidate[index + 1] = (b[0], b[1] + direction * offset)
                    else:                                  # vertical run
                        candidate[index] = (a[0] + direction * offset, a[1])
                        candidate[index + 1] = (b[0] + direction * offset, b[1])
                if not blocked(candidate):
                    return candidate
        return points

    def _label_point(self, points: List[Tuple[float, float]]) -> Tuple[float, float]:
        """Place an edge label where it is furthest from every entity box."""
        samples = self._sample(points, 5.0)
        if not samples:
            return (0.0, 0.0)
        boxes = [n.box for n in self.nodes.values()]
        best = samples[len(samples) // 2]
        best_score = -1.0
        for px, py in samples:
            score = min((max(abs(px - box.cx) - box.w / 2.0, 0.0)
                         + max(abs(py - box.cy) - box.h / 2.0, 0.0)) for box in boxes) if boxes else 99.0
            if score > best_score:
                best_score = score
                best = (px, py)
        return best

    # ---- overlap relaxation --------------------------------------------
    def _resolve_overlaps(self) -> None:
        """Nudge nodes apart inside their band; report what could not be fixed."""
        for band in self.bands:
            nodes = sorted(
                [n for n in self.nodes.values() if n.band == band.id],
                key=lambda n: (n.rank, n.box.x, n.id),
            )
            for _ in range(6):
                moved = False
                for i in range(len(nodes)):
                    for j in range(i + 1, len(nodes)):
                        a, b = nodes[i], nodes[j]
                        if not a.box.intersects(b.box, 4.0 * self.s):
                            continue
                        overlap_x = min(a.box.right, b.box.right) - max(a.box.x, b.box.x)
                        overlap_y = min(a.box.bottom, b.box.bottom) - max(a.box.y, b.box.y)
                        if overlap_x < overlap_y:
                            shift = (overlap_x + 3.0 * self.s) / 2.0
                            if a.box.cx <= b.box.cx:
                                a.box.x -= shift
                                b.box.x += shift
                            else:
                                a.box.x += shift
                                b.box.x -= shift
                        else:
                            shift = (overlap_y + 3.0 * self.s) / 2.0
                            if a.box.cy <= b.box.cy:
                                a.box.y -= shift
                                b.box.y += shift
                            else:
                                a.box.y += shift
                                b.box.y -= shift
                        moved = True
                if not moved:
                    break
            for node in nodes:
                node.box.x = clamp(node.box.x, self.content.x + 2.0 * self.s,
                                   self.content.right - node.box.w - 2.0 * self.s)
                if node.shape == "receptor":
                    node.box.y = clamp(node.box.y, self.content.y,
                                       max(self.content.bottom - node.box.h, self.content.y))
                    continue
                node.box.y = clamp(node.box.y, band.box.y + 4.0 * self.s,
                                   max(band.box.bottom - node.box.h - 4.0 * self.s,
                                       band.box.y + 4.0 * self.s))

    # ---- audit ---------------------------------------------------------
    def _audit(self) -> None:
        nodes = list(self.nodes.values())
        for i in range(len(nodes)):
            for j in range(i + 1, len(nodes)):
                a, b = nodes[i], nodes[j]
                if a.box.intersects(b.box, 1.0):
                    self.violations.append({
                        "code": "node_overlap", "subjects": [a.id, b.id],
                        "detail": "entity boxes overlap after relaxation",
                    })
        for node in nodes:
            pad_x = 6.0 * self.s
            for line in node.lines:
                if measure(line.rstrip(), node.font_size) > node.box.w - 2 * pad_x and node.label_mode == "inside":
                    self.violations.append({
                        "code": "label_overflow", "subjects": [node.id],
                        "detail": f"line {line!r} is wider than its box",
                    })
            if contrast(node.text_color, node.fill) < 4.5:
                self.violations.append({
                    "code": "contrast", "subjects": [node.id],
                    "detail": f"label contrast {contrast(node.text_color, node.fill):.2f} < 4.5",
                })
        for edge in self.edges.values():
            samples = self._sample(edge.points, 3.0)
            for px, py in samples:
                for node in nodes:
                    if node.id in (edge.source, edge.target):
                        continue
                    if node.box.contains(px, py, -1.0):
                        self.violations.append({
                            "code": "edge_through_node", "subjects": [edge.id, node.id],
                            "detail": "routed line crosses an unrelated entity box",
                        })
                        break
                else:
                    continue
                break
        for edge in self.edges.values():
            if edge.label_at and edge.label:
                width = measure(edge.label, edge.label_size)
                box = Rect(edge.label_at[0] - width / 2.0, edge.label_at[1] - edge.label_size,
                           width, edge.label_size * 1.3)
                for node in nodes:
                    if box.intersects(node.box, 0.0):
                        self.violations.append({
                            "code": "edge_label_overlap", "subjects": [edge.id, node.id],
                            "detail": "edge label overlaps an entity box",
                        })
        for band in self.bands:
            if band.box.y < self.content.y - 1.0 or band.box.bottom > self.content.bottom + 1.0:
                self.violations.append({
                    "code": "band_outside_content", "subjects": [band.id],
                    "detail": "compartment band exceeds the reserved content area",
                })

    @staticmethod
    def _sample(points: List[Tuple[float, float]], step: float) -> List[Tuple[float, float]]:
        samples: List[Tuple[float, float]] = []
        for start, end in zip(points, points[1:]):
            length = math.hypot(end[0] - start[0], end[1] - start[1])
            count = max(int(length / step), 1)
            for index in range(count + 1):
                t = index / count
                samples.append((lerp(start[0], end[0], t), lerp(start[1], end[1], t)))
        return samples

    # ---- reporting -----------------------------------------------------
    def report(self) -> Dict[str, Any]:
        codes: Dict[str, int] = {}
        for violation in self.violations:
            codes[violation["code"]] = codes.get(violation["code"], 0) + 1
        return {
            "canvas": {"width": round(self.width, 2), "height": round(self.height, 2),
                       "width_literal": self.width_literal, "height_literal": self.height_literal},
            "scale": round(self.s, 3),
            "content_area": self.content.as_list(),
            "bands": [{"id": b.id, "label": b.label, "kind": b.kind, "box": b.box.as_list(),
                       "membrane": b.is_membrane} for b in self.bands],
            "nodes": [{"id": n.id, "kind": n.kind, "rank": n.rank, "band": n.band,
                       "box": n.box.as_list(), "shape": n.shape, "font_size": round(n.font_size, 2),
                       "label_lines": n.lines} for n in self.nodes.values()],
            "edges": [{"id": e.id, "kind": e.kind, "points": [[round(x, 2), round(y, 2)] for x, y in e.points],
                       "marker_end": e.marker_end, "label": e.label} for e in self.edges.values()],
            "legend_box": self.legend_box.as_list() if self.legend_box else None,
            "violation_counts": codes,
            "violations": self.violations[:80],
            "notes": self.notes,
        }


# --------------------------------------------------------------------------
# SVG emission
# --------------------------------------------------------------------------

def _f(value: float) -> str:
    text = f"{value:.2f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def _esc(text: str) -> str:
    return (text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def _rounded_path(points: List[Tuple[float, float]], radius: float = 9.0) -> str:
    """Orthogonal polyline with rounded corners, as an SVG path."""
    if len(points) < 2:
        return ""
    if len(points) == 2:
        return f"M {_f(points[0][0])} {_f(points[0][1])} L {_f(points[1][0])} {_f(points[1][1])}"
    parts = [f"M {_f(points[0][0])} {_f(points[0][1])}"]
    for index in range(1, len(points) - 1):
        prev = points[index - 1]
        current = points[index]
        nxt = points[index + 1]
        in_len = math.hypot(current[0] - prev[0], current[1] - prev[1])
        out_len = math.hypot(nxt[0] - current[0], nxt[1] - current[1])
        r = min(radius, in_len / 2.0, out_len / 2.0)
        if r < 0.6:
            parts.append(f"L {_f(current[0])} {_f(current[1])}")
            continue
        in_dir = ((current[0] - prev[0]) / max(in_len, 1e-6),
                  (current[1] - prev[1]) / max(in_len, 1e-6))
        out_dir = ((nxt[0] - current[0]) / max(out_len, 1e-6),
                   (nxt[1] - current[1]) / max(out_len, 1e-6))
        start = (current[0] - in_dir[0] * r, current[1] - in_dir[1] * r)
        end = (current[0] + out_dir[0] * r, current[1] + out_dir[1] * r)
        parts.append(f"L {_f(start[0])} {_f(start[1])}")
        parts.append(f"Q {_f(current[0])} {_f(current[1])} {_f(end[0])} {_f(end[1])}")
    last = points[-1]
    parts.append(f"L {_f(last[0])} {_f(last[1])}")
    return " ".join(parts)


def _marker_defs(s: float, table: Dict[Tuple[str, str], str]) -> str:
    """One marker per (terminal shape, stroke colour).

    ``context-stroke`` would be shorter but is SVG 2 only; hard-coding the
    colour keeps the arrowheads correct in every renderer that matters here
    (cairosvg, librsvg, Inkscape, Chromium).
    """
    size = 10.0 * s
    parts = ["  <defs>"]
    for (shape, colour), marker_id in table.items():
        if shape == "arrow":
            body = f'<path d="M 0.6 1.1 L 9.2 5 L 0.6 8.9 z" fill="{colour}"/>'
            ref_x = "9.2"
        elif shape == "arrow_open":
            body = (f'<path d="M 0.8 1.2 L 9.2 5 L 0.8 8.8" fill="none" stroke="{colour}" '
                    f'stroke-width="1.6"/>')
            ref_x = "9.2"
        elif shape == "bar":
            body = (f'<path d="M 9.2 0.4 L 9.2 9.6" fill="none" stroke="{colour}" '
                    f'stroke-width="2.4"/>')
            ref_x = "9.2"
        elif shape == "diamond":
            body = (f'<path d="M 4.8 1 L 9 5 L 4.8 9 L 0.6 5 z" fill="#FFFFFF" '
                    f'stroke="{colour}" stroke-width="1.4"/>')
            ref_x = "9"
        else:  # circle
            body = (f'<circle cx="5.6" cy="5" r="3.4" fill="#FFFFFF" stroke="{colour}" '
                    f'stroke-width="1.4"/>')
            ref_x = "9"
        parts.append(
            f'    <marker id="{marker_id}" viewBox="0 0 10 10" refX="{ref_x}" refY="5" '
            f'markerWidth="{_f(size)}" markerHeight="{_f(size)}" markerUnits="userSpaceOnUse" '
            f'orient="auto" data-marker-shape="{shape}">{body}</marker>'
        )
    parts.append("  </defs>")
    return "\n".join(parts)


_MARKER_ALIASES = {
    "arrow": "arrow",
    "arrow_open": "arrow_open",
    "bar": "bar",
    "inhibition": "bar",
    "diamond": "diamond",
    "circle": "circle",
}


def _marker_shape(name: Optional[str]) -> Optional[str]:
    if not name:
        return None
    token = str(name).strip()
    if token in ("none", ""):
        return None
    if token.startswith("marker-"):
        token = token[len("marker-"):]
    return _MARKER_ALIASES.get(token, token)


def _build_marker_table(layout: "PathwayLayout") -> Dict[Tuple[str, str], str]:
    table: Dict[Tuple[str, str], str] = {}
    for edge in layout.edges.values():
        for name in (edge.marker_end, edge.marker_start):
            shape = _marker_shape(name)
            if shape:
                table.setdefault((shape, edge.stroke), f"marker-{shape}-{len(table)}")
    for group in layout.legend_groups:
        for item in group.items:
            shape = _marker_shape(item.marker)
            if shape:
                table.setdefault((shape, item.stroke), f"marker-{shape}-{len(table)}")
    return table


def render_svg(layout: PathwayLayout, meta: Optional[Dict[str, Any]] = None) -> str:
    """Serialise a computed layout as layered, editable SVG."""
    meta = meta or {}
    s = layout.s
    out: List[str] = []
    out.append('<?xml version="1.0" encoding="UTF-8"?>')
    notice = meta.get("notice")
    if notice:
        out.append(f"<!-- {_esc(notice)} -->")
    out.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{_esc(layout.width_literal)}" '
        f'height="{_esc(layout.height_literal)}" viewBox="0 0 {_f(layout.width)} {_f(layout.height)}" '
        f'font-family="{FONT_STACK}">'
    )
    out.append(f"  <title>{_esc(meta.get('title') or layout.title_text or layout.ir.get('case_id', 'pathway'))}</title>")
    if meta.get("description"):
        out.append(f"  <desc>{_esc(meta['description'])}</desc>")
    marker_table = _build_marker_table(layout)
    out.append(_marker_defs(s, marker_table))

    # Background
    out.append(f'  <rect id="canvas-background" x="0" y="0" width="{_f(layout.width)}" '
               f'height="{_f(layout.height)}" fill="{PAPER}"/>')

    # Title block
    out.append('  <g id="layer-title">')
    if layout.title_box and layout.title_text:
        out.append(f'    <text id="figure-title" x="{_f(layout.margin)}" y="{_f(layout.title_box.y + layout.font_title)}" '
                   f'font-size="{_f(layout.font_title)}" font-weight="700" fill="{INK}">{_esc(layout.title_text)}</text>')
        if layout.subtitle_text:
            out.append(f'    <text id="figure-subtitle" x="{_f(layout.margin)}" '
                       f'y="{_f(layout.title_box.y + layout.font_title + layout.font_subtitle * 1.35)}" '
                       f'font-size="{_f(layout.font_subtitle)}" fill="{INK_SOFT}">{_esc(layout.subtitle_text)}</text>')
    out.append('  </g>')

    # Compartment bands
    out.append('  <g id="layer-compartments">')
    for band in layout.bands:
        if band.is_membrane:
            continue
        entity = layout.entities.get(band.id, {})
        source_ids = " ".join(layout.source_ids(entity))
        out.append(f'    <g id="entity-{_esc(band.id)}" data-kind="{_esc(band.kind)}" '
                   f'data-label="{_esc(band.label)}" data-source-ids="{_esc(source_ids)}" data-role="compartment">')
        out.append(f'      <rect x="{_f(band.box.x)}" y="{_f(band.box.y)}" width="{_f(band.box.w)}" '
                   f'height="{_f(band.box.h)}" rx="{_f(6 * s)}" fill="{band.fill}" stroke="{band.stroke}" '
                   f'stroke-width="{_f(1.1 * s)}"/>')
        if band.label:
            out.append(f'      <text x="{_f(band.box.x + 11 * s)}" y="{_f(band.box.y + 15.5 * s)}" '
                       f'font-size="{_f(layout.font_band)}" fill="{band.label_color}" '
                       f'letter-spacing="{_f(0.7 * s)}" font-weight="600">{_esc(band.label)}</text>')
        out.append('    </g>')
    out.append('  </g>')

    # Membranes: bilayer drawn as two rails with a tinted gap
    out.append('  <g id="layer-membranes">')
    for band in layout.bands:
        if not band.is_membrane:
            continue
        entity = layout.entities.get(band.id, {})
        source_ids = " ".join(layout.source_ids(entity))
        top = band.box.y + band.box.h * 0.30
        bottom = band.box.y + band.box.h * 0.70
        out.append(f'    <g id="entity-{_esc(band.id)}" data-kind="membrane" '
                   f'data-label="{_esc(band.label)}" data-source-ids="{_esc(source_ids)}" data-role="membrane">')
        out.append(f'      <rect x="{_f(band.box.x)}" y="{_f(top)}" width="{_f(band.box.w)}" '
                   f'height="{_f(bottom - top)}" fill="{band.fill}" stroke="none"/>')
        for y_line in (top, bottom):
            out.append(f'      <line x1="{_f(band.box.x)}" y1="{_f(y_line)}" x2="{_f(band.box.right)}" '
                       f'y2="{_f(y_line)}" stroke="{band.stroke}" stroke-width="{_f(1.6 * s)}"/>')
        if band.label:
            label_width = measure(band.label, layout.font_band, "600", 0.7 * s) + 14 * s
            out.append(f'      <rect x="{_f(band.box.x + 6 * s)}" y="{_f(band.box.cy - 8 * s)}" '
                       f'width="{_f(label_width)}" height="{_f(16 * s)}" rx="{_f(3 * s)}" fill="{PAPER}" '
                       f'stroke="{band.stroke}" stroke-width="{_f(0.8 * s)}"/>')
            out.append(f'      <text x="{_f(band.box.x + 12 * s)}" y="{_f(band.box.cy + 3.4 * s)}" '
                       f'font-size="{_f(layout.font_band)}" fill="{band.label_color}" '
                       f'letter-spacing="{_f(0.7 * s)}" font-weight="600">{_esc(band.label)}</text>')
        out.append('    </g>')
    out.append('  </g>')

    # Entities
    out.append('  <g id="layer-entities">')
    for node in layout.nodes.values():
        out.extend(_node_svg(node, layout))
    out.append('  </g>')

    # Edges
    out.append('  <g id="layer-edges">')
    for edge in layout.edges.values():
        out.extend(_edge_svg(edge, layout, marker_table))
    out.append('  </g>')

    # Free labels (edge labels)
    # Reserved layer for figure-level callouts added during an edit. Edge
    # labels live inside their own edge group so the label and the line stay
    # one editable object.
    out.append('  <g id="layer-labels"/>')

    # Legend
    out.append('  <g id="layer-legend">')
    if layout.legend_box and layout.legend_groups:
        box = layout.legend_box
        out.append(f'    <rect id="legend-frame" x="{_f(box.x)}" y="{_f(box.y)}" width="{_f(box.w)}" '
                   f'height="{_f(box.h)}" rx="{_f(4 * s)}" fill="#FCFDFE" stroke="{RULE}" '
                   f'stroke-width="{_f(1 * s)}"/>')
        for group in layout.legend_groups:
            if not group.items:
                continue
            out.append(f'    <text x="{_f(box.x + 10 * s)}" y="{_f(group.title_y)}" '
                       f'font-size="{_f(layout.font_legend_title)}" font-weight="600" fill="{INK_SOFT}">'
                       f'{_esc(group.title)}</text>')
            for item in group.items:
                out.extend(_legend_item_svg(item, layout, marker_table))
    out.append('  </g>')

    out.append('</svg>')
    return "\n".join(out) + "\n"


def _node_svg(node: Node, layout: PathwayLayout) -> List[str]:
    s = layout.s
    lines: List[str] = []
    box = node.box
    encoding = " ".join(node.encoding_ids)
    lines.append(
        f'    <g id="entity-{_esc(node.id)}" data-kind="{_esc(node.kind)}" '
        f'data-label="{_esc(node.label)}" data-source-ids="{_esc(" ".join(node.source_ids))}" '
        f'data-encoding-ids="{_esc(encoding)}" data-rank="{node.rank}">'
    )
    stroke_w = 1.5 * s
    if node.shape == "ellipse":
        lines.append(f'      <ellipse cx="{_f(box.cx)}" cy="{_f(box.cy)}" rx="{_f(box.w / 2)}" '
                     f'ry="{_f(box.h / 2)}" fill="{node.fill}" stroke="{node.stroke}" '
                     f'stroke-width="{_f(stroke_w)}"/>')
    elif node.shape == "capsule":
        lines.append(f'      <rect x="{_f(box.x)}" y="{_f(box.y)}" width="{_f(box.w)}" height="{_f(box.h)}" '
                     f'rx="{_f(box.h / 2)}" fill="{node.fill}" stroke="{node.stroke}" '
                     f'stroke-width="{_f(stroke_w)}"/>')
    elif node.shape == "complex":
        lines.append(f'      <rect x="{_f(box.x)}" y="{_f(box.y)}" width="{_f(box.w)}" height="{_f(box.h)}" '
                     f'rx="{_f(7 * s)}" fill="{node.fill}" stroke="{node.stroke}" '
                     f'stroke-width="{_f(stroke_w)}"/>')
        inset = 3.4 * s
        lines.append(f'      <rect x="{_f(box.x + inset)}" y="{_f(box.y + inset)}" '
                     f'width="{_f(box.w - 2 * inset)}" height="{_f(box.h - 2 * inset)}" '
                     f'rx="{_f(4 * s)}" fill="none" stroke="{node.stroke}" '
                     f'stroke-width="{_f(0.8 * s)}" stroke-opacity="0.55"/>')
    elif node.shape == "circle":
        lines.append(f'      <circle cx="{_f(box.cx)}" cy="{_f(box.cy)}" r="{_f(box.w / 2)}" '
                     f'fill="{node.fill}" stroke="{node.stroke}" stroke-width="{_f(stroke_w)}"/>')
    elif node.shape == "receptor":
        # Two lobes with a waist: reads as a membrane-spanning receptor.
        waist = box.y + box.h * 0.42
        lobe = 7.0 * s
        lines.append(f'      <rect x="{_f(box.x)}" y="{_f(box.y)}" width="{_f(box.w)}" '
                     f'height="{_f(box.h * 0.30)}" rx="{_f(lobe)}" fill="{node.fill}" '
                     f'stroke="{node.stroke}" stroke-width="{_f(stroke_w)}"/>')
        lines.append(f'      <rect x="{_f(box.x)}" y="{_f(box.y + box.h * 0.62)}" width="{_f(box.w)}" '
                     f'height="{_f(box.h * 0.30)}" rx="{_f(lobe)}" fill="{node.fill}" '
                     f'stroke="{node.stroke}" stroke-width="{_f(stroke_w)}"/>')
        lines.append(f'      <rect x="{_f(box.x + box.w * 0.22)}" y="{_f(waist - box.h * 0.08)}" '
                     f'width="{_f(box.w * 0.56)}" height="{_f(box.h * 0.36)}" rx="{_f(2 * s)}" '
                     f'fill="{node.fill}" stroke="{node.stroke}" stroke-width="{_f(0.9 * s)}"/>')
    else:
        lines.append(f'      <rect x="{_f(box.x)}" y="{_f(box.y)}" width="{_f(box.w)}" height="{_f(box.h)}" '
                     f'rx="{_f(5 * s)}" fill="{node.fill}" stroke="{node.stroke}" '
                     f'stroke-width="{_f(stroke_w)}"/>')

    style = f' font-style="italic"' if node.italic else ""
    if node.label_mode == "inside":
        total = len(node.lines) * node.line_height
        start = box.cy - total / 2.0 + node.font_size * 0.94
        for index, line in enumerate(node.lines):
            y = start + index * node.line_height
            lines.append(f'      <text x="{_f(box.cx)}" y="{_f(y)}" text-anchor="middle" '
                         f'font-size="{_f(node.font_size)}" fill="{node.text_color}"{style}>'
                         f'{_esc(line)}</text>')
    else:
        # Outside label: right of the glyph, vertically centred.
        anchor_x = box.right + 7.0 * s
        anchor = "start"
        if node.shape == "receptor":
            anchor_y = box.y + 4.0 * s + node.font_size * 0.9
        else:
            anchor_y = box.cy + node.font_size * 0.34
        if anchor_x + measure(node.label, node.font_size) > layout.content.right + 40 * s:
            anchor_x = box.cx
            anchor_y = box.y - 5.0 * s
            anchor = "middle"
        # A soft plate keeps an outside label legible where it crosses a
        # membrane rail or a compartment boundary.
        label_w = measure(node.label, node.font_size)
        plate_x = anchor_x - 3.0 * s if anchor == "start" else (
            anchor_x - label_w / 2.0 - 3.0 * s if anchor == "middle" else anchor_x - label_w - 3.0 * s)
        lines.append(f'      <rect x="{_f(plate_x)}" y="{_f(anchor_y - node.font_size * 1.02)}" '
                     f'width="{_f(label_w + 6.0 * s)}" height="{_f(node.font_size * 1.42)}" '
                     f'rx="{_f(2.5 * s)}" fill="#FFFFFF" fill-opacity="0.88" stroke="none"/>')
        lines.append(f'      <text x="{_f(anchor_x)}" y="{_f(anchor_y)}" text-anchor="{anchor}" '
                     f'font-size="{_f(node.font_size)}" fill="{node.text_color}"{style}>'
                     f'{_esc(node.label)}</text>')
    lines.append('    </g>')
    return lines


def _edge_svg(edge: Edge, layout: PathwayLayout,
              markers: Dict[Tuple[str, str], str]) -> List[str]:
    s = layout.s
    lines: List[str] = []
    path = _rounded_path(edge.points, 9.0 * s)
    attrs = [
        f'id="edge-{_esc(edge.id)}"',
        'data-kind="' + _esc(edge.kind) + '"',
        'data-source-ids="' + _esc(" ".join(edge.source_ids)) + '"',
        'data-encoding-ids="' + _esc(" ".join(edge.encoding_ids)) + '"',
    ]
    if edge.kind == "transport":
        attrs.append(f'data-from-location="{_esc(str(edge.extra.get("from_location") or ""))}"')
        attrs.append(f'data-to-location="{_esc(str(edge.extra.get("to_location") or ""))}"')
    lines.append('    <g ' + " ".join(attrs) + '>')
    dash = f' stroke-dasharray="{edge.dash}"' if edge.dash else ""
    marker_end = markers.get((_marker_shape(edge.marker_end) or "", edge.stroke))
    marker_start = markers.get((_marker_shape(edge.marker_start) or "", edge.stroke))
    marker_attrs = ""
    if marker_end:
        marker_attrs += f' marker-end="url(#{marker_end})"'
    if marker_start:
        marker_attrs += f' marker-start="url(#{marker_start})"'
    # A pale underlay keeps the line legible where it crosses a band boundary.
    lines.append(f'      <path d="{path}" fill="none" stroke="#FFFFFF" stroke-width="{_f(edge.width + 3.2 * s)}" '
                 f'stroke-opacity="0.85" stroke-linecap="round" stroke-linejoin="round"/>')
    lines.append(f'      <path d="{path}" fill="none" stroke="{edge.stroke}" stroke-width="{_f(edge.width)}" '
                 f'stroke-linecap="round" stroke-linejoin="round"{dash}{marker_attrs}/>')
    if edge.label and edge.label_at:
        width = measure(edge.label, edge.label_size)
        lx, ly = edge.label_at
        lines.append(f'      <rect x="{_f(lx - width / 2 - 3 * s)}" y="{_f(ly - edge.label_size * 0.92)}" '
                     f'width="{_f(width + 6 * s)}" height="{_f(edge.label_size * 1.45)}" rx="{_f(2 * s)}" '
                     f'fill="{PAPER}" fill-opacity="0.95" stroke="none"/>')
        lines.append(f'      <text x="{_f(lx)}" y="{_f(ly + edge.label_size * 0.34)}" text-anchor="middle" '
                     f'font-size="{_f(edge.label_size)}" fill="{INK_SOFT}" font-style="italic">'
                     f'{_esc(edge.label)}</text>')
    lines.append('    </g>')
    return lines


def _legend_item_svg(item: LegendItem, layout: PathwayLayout,
                     markers: Dict[Tuple[str, str], str]) -> List[str]:
    s = layout.s
    box = item.box
    lines = [
        f'    <g id="legend-item-{_esc(item.id)}" data-mapping-id="{_esc(item.mapping_id)}" '
        f'data-source-ids="{_esc(" ".join(item.source_ids))}">'
    ]
    mid_y = box.cy
    if item.swatch == "line":
        marker = markers.get((_marker_shape(item.marker) or "", item.stroke))
        marker_attr = f' marker-end="url(#{marker})"' if marker else ""
        lines.append(f'      <line x1="{_f(box.x)}" y1="{_f(mid_y)}" x2="{_f(box.x + 26 * s)}" '
                     f'y2="{_f(mid_y)}" stroke="{item.stroke}" stroke-width="{_f(1.9 * s)}" '
                     f'stroke-linecap="round"{marker_attr}/>')
        text_x = box.x + 32 * s
    else:
        if item.shape == "circle":
            lines.append(f'      <circle cx="{_f(box.x + 11 * s)}" cy="{_f(mid_y)}" r="{_f(9 * s)}" '
                         f'fill="{item.fill}" stroke="{item.stroke}" stroke-width="{_f(1.2 * s)}"/>')
        else:
            lines.append(f'      <rect x="{_f(box.x + 1 * s)}" y="{_f(mid_y - 8 * s)}" '
                         f'width="{_f(20 * s)}" height="{_f(16 * s)}" rx="{_f(4 * s)}" '
                         f'fill="{item.fill}" stroke="{item.stroke}" stroke-width="{_f(1.2 * s)}"/>')
        text_x = box.x + 26 * s
    lines.append(f'      <text x="{_f(text_x)}" y="{_f(mid_y + layout.font_legend * 0.34)}" '
                 f'font-size="{_f(layout.font_legend)}" fill="{INK_SOFT}">{_esc(item.label)}</text>')
    lines.append('    </g>')
    return lines


# --------------------------------------------------------------------------
# Entry points
# --------------------------------------------------------------------------

def load_ir(path: str) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def build(ir_path: str, options: Optional[Dict[str, Any]] = None) -> Tuple[str, Dict[str, Any]]:
    ir = load_ir(ir_path)
    layout = PathwayLayout(ir, options)
    meta = {
        "title": ir.get("case_id"),
        "notice": "Generated by the source-bound pathway engine; every element traces to the IR.",
        "description": ir.get("example_notice") or "",
    }
    svg = render_svg(layout, meta)
    return svg, layout.report()
