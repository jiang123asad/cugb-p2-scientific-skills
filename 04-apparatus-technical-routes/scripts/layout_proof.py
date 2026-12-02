#!/usr/bin/env python3
"""Layout-proof rasteriser (diagnostic only, Python 3 standard library).

This tool exists so that a run with **no** SVG renderer installed can still be
inspected: it rasterises the subset of SVG that ``engine.py`` emits and draws
every text run as a block whose width equals the measured advance width. What
you see is therefore the true *layout* (positions, overlaps, clipping, arrow
routing, legend packing) and an approximation of the *typography*.

It is never a substitute for a real export. Do not ship its output as
``pathway.png``; if it is the only raster available, name it
``pathway.layout-proof.png`` and state in the result that the typography was not
rendered by a real SVG engine.
"""

from __future__ import annotations

import argparse
import math
import re
import struct
import sys
import zlib
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

# --------------------------------------------------------------------------
# 5x7 bitmap font for ASCII 32..126 (diagnostic glyph shapes only)
# --------------------------------------------------------------------------

_GLYPHS: Dict[str, Tuple[str, ...]] = {}


def _define(char: str, rows: Sequence[str]) -> None:
    _GLYPHS[char] = tuple(rows)


_FONT_DATA = {
    " ": ("00000", "00000", "00000", "00000", "00000", "00000", "00000"),
    "!": ("00100", "00100", "00100", "00100", "00100", "00000", "00100"),
    '"': ("01010", "01010", "00000", "00000", "00000", "00000", "00000"),
    "#": ("01010", "11111", "01010", "01010", "11111", "01010", "00000"),
    "$": ("00100", "01111", "10100", "01110", "00101", "11110", "00100"),
    "%": ("11001", "11010", "00100", "01000", "10110", "00110", "00000"),
    "&": ("01100", "10010", "10100", "01000", "10101", "10010", "01101"),
    "'": ("00100", "00100", "00000", "00000", "00000", "00000", "00000"),
    "(": ("00010", "00100", "01000", "01000", "01000", "00100", "00010"),
    ")": ("01000", "00100", "00010", "00010", "00010", "00100", "01000"),
    "*": ("00000", "10101", "01110", "11111", "01110", "10101", "00000"),
    "+": ("00000", "00100", "00100", "11111", "00100", "00100", "00000"),
    ",": ("00000", "00000", "00000", "00000", "00110", "00100", "01000"),
    "-": ("00000", "00000", "00000", "11111", "00000", "00000", "00000"),
    ".": ("00000", "00000", "00000", "00000", "00000", "00110", "00110"),
    "/": ("00001", "00010", "00100", "01000", "10000", "00000", "00000"),
    "0": ("01110", "10001", "10011", "10101", "11001", "10001", "01110"),
    "1": ("00100", "01100", "00100", "00100", "00100", "00100", "01110"),
    "2": ("01110", "10001", "00001", "00010", "00100", "01000", "11111"),
    "3": ("11111", "00010", "00100", "00010", "00001", "10001", "01110"),
    "4": ("00010", "00110", "01010", "10010", "11111", "00010", "00010"),
    "5": ("11111", "10000", "11110", "00001", "00001", "10001", "01110"),
    "6": ("00110", "01000", "10000", "11110", "10001", "10001", "01110"),
    "7": ("11111", "00001", "00010", "00100", "01000", "01000", "01000"),
    "8": ("01110", "10001", "10001", "01110", "10001", "10001", "01110"),
    "9": ("01110", "10001", "10001", "01111", "00001", "00010", "01100"),
    ":": ("00000", "00110", "00110", "00000", "00110", "00110", "00000"),
    ";": ("00000", "00110", "00110", "00000", "00110", "00100", "01000"),
    "<": ("00010", "00100", "01000", "10000", "01000", "00100", "00010"),
    "=": ("00000", "00000", "11111", "00000", "11111", "00000", "00000"),
    ">": ("01000", "00100", "00010", "00001", "00010", "00100", "01000"),
    "?": ("01110", "10001", "00001", "00010", "00100", "00000", "00100"),
    "@": ("01110", "10001", "10111", "10101", "10111", "10000", "01110"),
    "A": ("01110", "10001", "10001", "11111", "10001", "10001", "10001"),
    "B": ("11110", "10001", "10001", "11110", "10001", "10001", "11110"),
    "C": ("01110", "10001", "10000", "10000", "10000", "10001", "01110"),
    "D": ("11110", "10001", "10001", "10001", "10001", "10001", "11110"),
    "E": ("11111", "10000", "10000", "11110", "10000", "10000", "11111"),
    "F": ("11111", "10000", "10000", "11110", "10000", "10000", "10000"),
    "G": ("01110", "10001", "10000", "10111", "10001", "10001", "01111"),
    "H": ("10001", "10001", "10001", "11111", "10001", "10001", "10001"),
    "I": ("01110", "00100", "00100", "00100", "00100", "00100", "01110"),
    "J": ("00111", "00010", "00010", "00010", "00010", "10010", "01100"),
    "K": ("10001", "10010", "10100", "11000", "10100", "10010", "10001"),
    "L": ("10000", "10000", "10000", "10000", "10000", "10000", "11111"),
    "M": ("10001", "11011", "10101", "10101", "10001", "10001", "10001"),
    "N": ("10001", "11001", "10101", "10011", "10001", "10001", "10001"),
    "O": ("01110", "10001", "10001", "10001", "10001", "10001", "01110"),
    "P": ("11110", "10001", "10001", "11110", "10000", "10000", "10000"),
    "Q": ("01110", "10001", "10001", "10001", "10101", "10010", "01101"),
    "R": ("11110", "10001", "10001", "11110", "10100", "10010", "10001"),
    "S": ("01111", "10000", "10000", "01110", "00001", "00001", "11110"),
    "T": ("11111", "00100", "00100", "00100", "00100", "00100", "00100"),
    "U": ("10001", "10001", "10001", "10001", "10001", "10001", "01110"),
    "V": ("10001", "10001", "10001", "10001", "10001", "01010", "00100"),
    "W": ("10001", "10001", "10001", "10101", "10101", "11011", "10001"),
    "X": ("10001", "10001", "01010", "00100", "01010", "10001", "10001"),
    "Y": ("10001", "10001", "01010", "00100", "00100", "00100", "00100"),
    "Z": ("11111", "00001", "00010", "00100", "01000", "10000", "11111"),
    "[": ("01110", "01000", "01000", "01000", "01000", "01000", "01110"),
    "\\": ("10000", "01000", "00100", "00010", "00001", "00000", "00000"),
    "]": ("01110", "00010", "00010", "00010", "00010", "00010", "01110"),
    "^": ("00100", "01010", "10001", "00000", "00000", "00000", "00000"),
    "_": ("00000", "00000", "00000", "00000", "00000", "00000", "11111"),
    "`": ("01000", "00100", "00000", "00000", "00000", "00000", "00000"),
    "a": ("00000", "00000", "01110", "00001", "01111", "10001", "01111"),
    "b": ("10000", "10000", "11110", "10001", "10001", "10001", "11110"),
    "c": ("00000", "00000", "01110", "10001", "10000", "10001", "01110"),
    "d": ("00001", "00001", "01111", "10001", "10001", "10001", "01111"),
    "e": ("00000", "00000", "01110", "10001", "11111", "10000", "01110"),
    "f": ("00110", "01001", "01000", "11100", "01000", "01000", "01000"),
    "g": ("00000", "01111", "10001", "10001", "01111", "00001", "01110"),
    "h": ("10000", "10000", "11110", "10001", "10001", "10001", "10001"),
    "i": ("00100", "00000", "01100", "00100", "00100", "00100", "01110"),
    "j": ("00010", "00000", "00110", "00010", "00010", "10010", "01100"),
    "k": ("10000", "10000", "10010", "10100", "11000", "10100", "10010"),
    "l": ("01100", "00100", "00100", "00100", "00100", "00100", "01110"),
    "m": ("00000", "00000", "11010", "10101", "10101", "10101", "10101"),
    "n": ("00000", "00000", "11110", "10001", "10001", "10001", "10001"),
    "o": ("00000", "00000", "01110", "10001", "10001", "10001", "01110"),
    "p": ("00000", "00000", "11110", "10001", "11110", "10000", "10000"),
    "q": ("00000", "00000", "01111", "10001", "01111", "00001", "00001"),
    "r": ("00000", "00000", "10110", "11001", "10000", "10000", "10000"),
    "s": ("00000", "00000", "01111", "10000", "01110", "00001", "11110"),
    "t": ("01000", "01000", "11100", "01000", "01000", "01001", "00110"),
    "u": ("00000", "00000", "10001", "10001", "10001", "10011", "01101"),
    "v": ("00000", "00000", "10001", "10001", "10001", "01010", "00100"),
    "w": ("00000", "00000", "10001", "10001", "10101", "10101", "01010"),
    "x": ("00000", "00000", "10001", "01010", "00100", "01010", "10001"),
    "y": ("00000", "00000", "10001", "10001", "01111", "00001", "01110"),
    "z": ("00000", "00000", "11111", "00010", "00100", "01000", "11111"),
    "{": ("00010", "00100", "00100", "01000", "00100", "00100", "00010"),
    "|": ("00100", "00100", "00100", "00100", "00100", "00100", "00100"),
    "}": ("01000", "00100", "00100", "00010", "00100", "00100", "01000"),
    "~": ("00000", "00000", "01000", "10101", "00010", "00000", "00000"),
}
for _ch, _rows in _FONT_DATA.items():
    _define(_ch, _rows)


# --------------------------------------------------------------------------
# Canvas
# --------------------------------------------------------------------------

def _parse_colour(value: Optional[str], default: Tuple[int, int, int] = (0, 0, 0)) -> Optional[Tuple[int, int, int]]:
    if not value or value == "none":
        return None
    value = value.strip()
    if value.startswith("context-stroke"):
        return default
    if value.startswith("url("):
        return default
    if value.startswith("#"):
        raw = value[1:]
        if len(raw) == 3:
            raw = "".join(ch * 2 for ch in raw)
        if len(raw) < 6:
            return default
        return (int(raw[0:2], 16), int(raw[2:4], 16), int(raw[4:6], 16))
    named = {"white": (255, 255, 255), "black": (0, 0, 0), "none": None}
    return named.get(value, default)


class Canvas:
    def __init__(self, width: int, height: int) -> None:
        self.w = width
        self.h = height
        self.data = bytearray(b"\xff" * (width * height * 3))

    def _blend(self, index: int, colour: Tuple[int, int, int], alpha: float) -> None:
        if alpha >= 0.999:
            self.data[index] = colour[0]
            self.data[index + 1] = colour[1]
            self.data[index + 2] = colour[2]
            return
        self.data[index] = int(self.data[index] * (1 - alpha) + colour[0] * alpha)
        self.data[index + 1] = int(self.data[index + 1] * (1 - alpha) + colour[1] * alpha)
        self.data[index + 2] = int(self.data[index + 2] * (1 - alpha) + colour[2] * alpha)

    def span(self, y: int, x0: int, x1: int, colour: Tuple[int, int, int], alpha: float = 1.0) -> None:
        if y < 0 or y >= self.h:
            return
        x0 = max(0, int(x0))
        x1 = min(self.w - 1, int(x1))
        if x1 < x0:
            return
        base = (y * self.w + x0) * 3
        if alpha >= 0.999:
            self.data[base:base + (x1 - x0 + 1) * 3] = bytes(colour) * (x1 - x0 + 1)
        else:
            for x in range(x0, x1 + 1):
                self._blend((y * self.w + x) * 3, colour, alpha)

    def rect(self, x: float, y: float, w: float, h: float, colour, alpha: float = 1.0,
             radius: float = 0.0) -> None:
        if colour is None:
            return
        if radius <= 0.5:
            y0, y1 = int(round(y)), int(round(y + h))
            for row in range(y0, y1):
                self.span(row, round(x), round(x + w) - 1, colour, alpha)
            return
        r = min(radius, w / 2, h / 2)
        for row in range(int(y), int(y + h)):
            dy = 0.0
            if row < y + r:
                dy = (y + r) - row
            elif row > y + h - r:
                dy = row - (y + h - r)
            inset = r - math.sqrt(max(r * r - dy * dy, 0.0)) if dy else 0.0
            self.span(row, x + inset, x + w - inset - 1, colour, alpha)

    def ellipse(self, cx: float, cy: float, rx: float, ry: float, colour, alpha: float = 1.0) -> None:
        if colour is None or rx <= 0 or ry <= 0:
            return
        for row in range(int(cy - ry), int(cy + ry) + 1):
            dy = (row - cy) / ry
            if abs(dy) > 1:
                continue
            dx = rx * math.sqrt(max(1 - dy * dy, 0.0))
            self.span(row, cx - dx, cx + dx, colour, alpha)

    def polygon(self, points: Sequence[Tuple[float, float]], colour, alpha: float = 1.0) -> None:
        if colour is None or len(points) < 3:
            return
        ys = [p[1] for p in points]
        for row in range(int(math.floor(min(ys))), int(math.ceil(max(ys))) + 1):
            crossings: List[float] = []
            for index in range(len(points)):
                x1, y1 = points[index]
                x2, y2 = points[(index + 1) % len(points)]
                if y1 == y2:
                    continue
                if (y1 <= row < y2) or (y2 <= row < y1):
                    crossings.append(x1 + (row - y1) * (x2 - x1) / (y2 - y1))
            crossings.sort()
            for index in range(0, len(crossings) - 1, 2):
                self.span(row, crossings[index], crossings[index + 1], colour, alpha)

    def thick_line(self, x1: float, y1: float, x2: float, y2: float, width: float,
                   colour, alpha: float = 1.0, dash: Optional[Sequence[float]] = None) -> None:
        if colour is None:
            return
        length = math.hypot(x2 - x1, y2 - y1)
        if length < 0.01:
            return
        nx, ny = -(y2 - y1) / length * width / 2.0, (x2 - x1) / length * width / 2.0
        if dash:
            total = sum(dash)
            position = 0.0
            index = 0
            while position < length:
                segment = dash[index % len(dash)]
                if index % 2 == 0:
                    start = position / length
                    end = min((position + segment) / length, 1.0)
                    ax, ay = x1 + (x2 - x1) * start, y1 + (y2 - y1) * start
                    bx, by = x1 + (x2 - x1) * end, y1 + (y2 - y1) * end
                    self.polygon([(ax + nx, ay + ny), (bx + nx, by + ny),
                                  (bx - nx, by - ny), (ax - nx, ay - ny)], colour, alpha)
                position += segment
                index += 1
            return
        self.polygon([(x1 + nx, y1 + ny), (x2 + nx, y2 + ny),
                      (x2 - nx, y2 - ny), (x1 - nx, y1 - ny)], colour, alpha)

    def glyph_block(self, x: float, y: float, w: float, h: float, colour,
                    char: str, alpha: float = 1.0) -> None:
        """Draw one glyph: real bitmap for ASCII, metric block otherwise."""
        rows = _GLYPHS.get(char)
        if rows is None or char == " ":
            if char == " ":
                return
            # Non-ASCII: fill the measured advance with a light hatch so the
            # occupied area is visible without pretending to be type.
            self.rect(x + w * 0.12, y + h * 0.16, w * 0.76, h * 0.68, colour, alpha * 0.34)
            return
        cell_w = w / 5.0
        cell_h = h / 7.0
        for row_index, row in enumerate(rows):
            run_start = None
            for col in range(5):
                filled = row[col] == "1"
                if filled and run_start is None:
                    run_start = col
                if (not filled or col == 4) and run_start is not None:
                    end = col if not filled else col + 1
                    self.rect(x + run_start * cell_w, y + row_index * cell_h,
                              (end - run_start) * cell_w, cell_h, colour, alpha)
                    run_start = None

    def to_png(self, path: Path) -> None:
        raw = bytearray()
        stride = self.w * 3
        for row in range(self.h):
            raw.append(0)
            raw.extend(self.data[row * stride:(row + 1) * stride])

        def chunk(tag: bytes, payload: bytes) -> bytes:
            return (struct.pack(">I", len(payload)) + tag + payload
                    + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF))

        header = struct.pack(">IIBBBBB", self.w, self.h, 8, 2, 0, 0, 0)
        png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
               + chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b""))
        path.write_bytes(png)


# --------------------------------------------------------------------------
# SVG reading
# --------------------------------------------------------------------------

_NUM = re.compile(r"-?\d+(?:\.\d+)?")
_PATH_TOKEN = re.compile(r"([MLQZlHVCSTmlqvz])|(-?\d+(?:\.\d+)?)")


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _num(value: Optional[str], default: float = 0.0) -> float:
    if value is None:
        return default
    match = _NUM.search(value)
    return float(match.group(0)) if match else default


def _measure(text: str, size: float) -> float:
    total = 0.0
    for ch in text:
        code = ord(ch)
        if 32 <= code <= 126:
            total += _ASCII_WIDTHS[code - 32] / 1000.0 * size
        elif code in (0x2013, 0x2014):
            total += size
        else:
            total += size
    return total


_ASCII_WIDTHS = [
    278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278,
    556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 278, 278, 584, 584, 584, 556,
    1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778,
    667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556,
    333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556,
    556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584,
]


def _path_points(data: str) -> List[List[Tuple[float, float]]]:
    """Flatten M/L/Q/Z into polylines (good enough for a layout proof)."""
    tokens = _PATH_TOKEN.findall(data)
    polylines: List[List[Tuple[float, float]]] = []
    current: List[Tuple[float, float]] = []
    cursor = (0.0, 0.0)
    command = None
    values: List[float] = []
    for letter, number in tokens:
        if letter:
            command = letter
            if command in "Mm" and current:
                polylines.append(current)
                current = []
            if command in "Zz" and current:
                current.append(current[0])
                polylines.append(current)
                current = []
            continue
        values.append(float(number))
        if command is None:
            continue
        if command in "MLml":
            if len(values) >= 2:
                x, y = values[-2], values[-1]
                if command.islower():
                    x, y = cursor[0] + x, cursor[1] + y
                cursor = (x, y)
                current.append(cursor)
                values = []
        elif command in "Qq":
            if len(values) >= 4:
                cx, cy, x, y = values[-4:]
                if command.islower():
                    cx, cy, x, y = cursor[0] + cx, cursor[1] + cy, cursor[0] + x, cursor[1] + y
                start = cursor
                for step in range(1, 9):
                    t = step / 8.0
                    px = (1 - t) ** 2 * start[0] + 2 * (1 - t) * t * cx + t * t * x
                    py = (1 - t) ** 2 * start[1] + 2 * (1 - t) * t * cy + t * t * y
                    current.append((px, py))
                cursor = (x, y)
                values = []
        elif command in "Hh":
            if values:
                x = values[-1] + (cursor[0] if command.islower() else 0)
                cursor = (x, cursor[1])
                current.append(cursor)
                values = []
        elif command in "Vv":
            if values:
                y = values[-1] + (cursor[1] if command.islower() else 0)
                cursor = (cursor[0], y)
                current.append(cursor)
                values = []
    if current:
        polylines.append(current)
    return polylines


def _draw_text(canvas: Canvas, element: ET.Element) -> None:
    text = "".join(element.itertext())
    if not text.strip():
        return
    size = _num(element.get("font-size"), 12.0)
    x = _num(element.get("x"))
    y = _num(element.get("y"))
    anchor = element.get("text-anchor", "start")
    colour = _parse_colour(element.get("fill"), (20, 20, 20)) or (20, 20, 20)
    width = _measure(text, size)
    if anchor == "middle":
        x -= width / 2.0
    elif anchor == "end":
        x -= width
    baseline = y - size * 0.72
    for ch in text:
        advance = _measure(ch, size)
        canvas.glyph_block(x, baseline, advance, size * 0.95, colour, ch)
        x += advance


def _stroke_paths(canvas: Canvas, element: ET.Element, stroke, width: float,
                  dash: Optional[Sequence[float]], alpha: float) -> None:
    data = element.get("d")
    if not data:
        return
    for polyline in _path_points(data):
        for start, end in zip(polyline, polyline[1:]):
            canvas.thick_line(start[0], start[1], end[0], end[1], width, stroke, alpha, dash)


def render(svg_path: Path, out_path: Path, scale: float = 1.0) -> Tuple[int, int]:
    tree = ET.parse(str(svg_path))
    root = tree.getroot()
    view_box = root.get("viewBox")
    if view_box:
        parts = [float(part) for part in re.split(r"[ ,]+", view_box.strip()) if part]
        width, height = parts[2], parts[3]
    else:
        width = _num(root.get("width"), 1200)
        height = _num(root.get("height"), 800)
    canvas = Canvas(max(int(width * scale), 1), max(int(height * scale), 1))
    _draw_children(canvas, root, scale)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.to_png(out_path)
    return canvas.w, canvas.h


def _draw_children(canvas: Canvas, parent: ET.Element, scale: float) -> None:
    for element in parent:
        name = _local(element.tag)
        if name in ("defs", "title", "desc", "metadata", "marker"):
            continue
        if name == "g":
            _draw_children(canvas, element, scale)
            continue
        fill = _parse_colour(element.get("fill"), (0, 0, 0))
        stroke = _parse_colour(element.get("stroke"), (0, 0, 0))
        stroke_width = _num(element.get("stroke-width"), 1.0) * scale
        opacity = _num(element.get("fill-opacity"), 1.0)
        dash = None
        if element.get("stroke-dasharray"):
            dash = [float(part) * scale for part in _NUM.findall(element.get("stroke-dasharray"))]
        if name == "rect":
            canvas.rect(_num(element.get("x")) * scale, _num(element.get("y")) * scale,
                        _num(element.get("width")) * scale, _num(element.get("height")) * scale,
                        fill, opacity, _num(element.get("rx")) * scale)
            if stroke and stroke_width > 0:
                x = _num(element.get("x")) * scale
                y = _num(element.get("y")) * scale
                w = _num(element.get("width")) * scale
                h = _num(element.get("height")) * scale
                for (ax, ay, bx, by) in ((x, y, x + w, y), (x + w, y, x + w, y + h),
                                         (x + w, y + h, x, y + h), (x, y + h, x, y)):
                    canvas.thick_line(ax, ay, bx, by, stroke_width, stroke)
        elif name == "circle":
            canvas.ellipse(_num(element.get("cx")) * scale, _num(element.get("cy")) * scale,
                           _num(element.get("r")) * scale, _num(element.get("r")) * scale, fill, opacity)
            if stroke and stroke_width > 0:
                cx = _num(element.get("cx")) * scale
                cy = _num(element.get("cy")) * scale
                r = _num(element.get("r")) * scale
                steps = max(int(r * 2), 12)
                points = [(cx + r * math.cos(2 * math.pi * i / steps),
                           cy + r * math.sin(2 * math.pi * i / steps)) for i in range(steps + 1)]
                for start, end in zip(points, points[1:]):
                    canvas.thick_line(start[0], start[1], end[0], end[1], stroke_width, stroke)
        elif name == "ellipse":
            canvas.ellipse(_num(element.get("cx")) * scale, _num(element.get("cy")) * scale,
                           _num(element.get("rx")) * scale, _num(element.get("ry")) * scale, fill, opacity)
            if stroke and stroke_width > 0:
                cx = _num(element.get("cx")) * scale
                cy = _num(element.get("cy")) * scale
                rx = _num(element.get("rx")) * scale
                ry = _num(element.get("ry")) * scale
                steps = max(int(max(rx, ry) * 2), 16)
                points = [(cx + rx * math.cos(2 * math.pi * i / steps),
                           cy + ry * math.sin(2 * math.pi * i / steps)) for i in range(steps + 1)]
                for start, end in zip(points, points[1:]):
                    canvas.thick_line(start[0], start[1], end[0], end[1], stroke_width, stroke)
        elif name == "line":
            canvas.thick_line(_num(element.get("x1")) * scale, _num(element.get("y1")) * scale,
                              _num(element.get("x2")) * scale, _num(element.get("y2")) * scale,
                              max(stroke_width, 0.8), stroke or (0, 0, 0), 1.0, dash)
        elif name == "path":
            if fill and fill != (255, 255, 255):
                for polyline in _path_points(element.get("d", "")):
                    if len(polyline) >= 3:
                        canvas.polygon([(p[0] * scale, p[1] * scale) for p in polyline], fill, opacity)
            _stroke_paths(canvas, element, stroke, stroke_width, dash, 1.0)
        elif name == "text":
            scaled = ET.Element("text", {**element.attrib})
            for key in ("x", "y", "font-size"):
                if element.get(key) is not None:
                    scaled.set(key, str(_num(element.get(key)) * scale))
            scaled.text = "".join(element.itertext())
            _draw_text(canvas, scaled)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("svg", type=Path)
    parser.add_argument("png", type=Path)
    parser.add_argument("--scale", type=float, default=1.0)
    args = parser.parse_args(argv)
    width, height = render(args.svg, args.png, args.scale)
    print(f"OK: layout proof {args.png} ({width}x{height}); text is drawn as metric blocks")
    return 0


if __name__ == "__main__":
    sys.exit(main())
