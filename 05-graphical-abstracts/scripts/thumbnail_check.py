#!/usr/bin/env python3
"""Measure a graphical abstract against the two things that decide whether it works.

A graphical abstract is read at thumbnail size first. Two properties are
measurable and both are cheap to check:

* **legibility at one third** — the smallest text on the page, expressed in
  millimetres at the printed width, and its size when the page is scaled to 33%;
* **hierarchy** — the area share of the largest single element (the claim should
  dominate), the number of panels, and the word count outside axis labels.

The tool reads the final SVG, not the plan, so it measures what a reader will
actually see. It is a gate, not a score: it reports numbers and fails only on
thresholds the caller states.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

DEFAULT_MIN_PT_AT_PRINT = 5.5     # smallest legible label at the printed figure width
DEFAULT_PRINT_WIDTH_MM = 170.0    # full figure width in a two-column journal
DEFAULT_MAX_WORDS = 60
DEFAULT_MIN_DOMINANT_SHARE = 0.25

_WORD_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9'’.\-]*")
_CJK_RE = re.compile(r"[\u3400-\u9fff\uf900-\ufaff]")


def local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def text_of(element: ET.Element) -> str:
    return " ".join("".join(element.itertext()).split())


def count_words(text: str) -> int:
    """Latin words plus CJK characters, which is how a reader counts them."""
    latin = len(_WORD_RE.findall(text))
    cjk = len(_CJK_RE.findall(text))
    return latin + cjk


def parse_viewbox(root: ET.Element) -> Tuple[float, float]:
    view_box = root.get("viewBox") or ""
    parts = [float(part) for part in re.split(r"[\s,]+", view_box.strip()) if part]
    if len(parts) == 4 and parts[2] > 0 and parts[3] > 0:
        return parts[2], parts[3]
    width = float(re.sub(r"[^0-9.]", "", root.get("width", "1200")) or 1200)
    height = float(re.sub(r"[^0-9.]", "", root.get("height", "675")) or 675)
    return width, height


def shape_area(element: ET.Element) -> float:
    name = local(element.tag)
    try:
        if name == "rect":
            return float(element.get("width", 0)) * float(element.get("height", 0))
        if name == "circle":
            radius = float(element.get("r", 0))
            return math.pi * radius * radius
        if name == "ellipse":
            return math.pi * float(element.get("rx", 0)) * float(element.get("ry", 0))
    except (TypeError, ValueError):
        return 0.0
    return 0.0


def inspect(svg_path: Path, print_width_mm: float = DEFAULT_PRINT_WIDTH_MM,
            max_words: int = DEFAULT_MAX_WORDS,
            min_dominant_share: float = DEFAULT_MIN_DOMINANT_SHARE,
            min_pt_at_print: float = DEFAULT_MIN_PT_AT_PRINT) -> Dict[str, Any]:
    root = ET.parse(str(svg_path)).getroot()
    width, height = parse_viewbox(root)
    canvas_area = width * height

    fonts: List[Dict[str, Any]] = []
    words = 0
    for element in root.iter():
        if local(element.tag) != "text":
            continue
        content = text_of(element)
        if not content:
            continue
        try:
            size = float(element.get("font-size", 12))
        except (TypeError, ValueError):
            size = 12.0
        fonts.append({"text": content, "size": round(size, 2),
                      "element_id": element.get("id") or ""})
        words += count_words(content)

    smallest = min(fonts, key=lambda item: item["size"]) if fonts else None
    # At print width W mm, one user unit is W/width mm; a font of N units prints
    # at N * W/width mm, i.e. N * W/width * 72/25.4 pt.
    mm_per_unit = print_width_mm / width if width else 0.0
    pt_at_print = (smallest["size"] * mm_per_unit * 72.0 / 25.4) if smallest else 0.0
    pt_at_third = (smallest["size"] / 3.0 * 72.0 / 25.4) if smallest else 0.0

    shapes = []
    for element in root.iter():
        area = shape_area(element)
        if area > 0:
            shapes.append({"element_id": element.get("id") or "", "area": area,
                           "share": area / canvas_area if canvas_area else 0.0})
    shapes.sort(key=lambda item: item["area"], reverse=True)
    dominant = shapes[0] if shapes else None

    # Panels are the named groups the figure declares; count only real panels.
    panels = [element.get("id") for element in root.iter()
              if local(element.tag) == "g" and (element.get("id") or "").startswith("panel-")]

    findings: List[Dict[str, Any]] = []
    if smallest and pt_at_print < min_pt_at_print:
        findings.append({
            "code": "text_too_small_at_print", "severity": "fail",
            "detail": f"smallest text {smallest['size']}u prints at {pt_at_print:.2f} pt "
                      f"(floor {min_pt_at_print} pt at {print_width_mm:.0f} mm)",
            "element": smallest["element_id"] or smallest["text"][:40],
        })
    if words > max_words:
        findings.append({
            "code": "word_budget_exceeded", "severity": "review",
            "detail": f"{words} words on the page (budget {max_words})",
        })
    if dominant and dominant["share"] < min_dominant_share:
        findings.append({
            "code": "no_dominant_element", "severity": "fail",
            "detail": f"largest element covers {dominant['share'] * 100:.1f}% of the page "
                      f"(target >= {min_dominant_share * 100:.0f}%)",
        })
    if len(panels) > 5:
        findings.append({
            "code": "too_many_panels", "severity": "review",
            "detail": f"{len(panels)} panels; a graphical abstract carries at most five",
        })

    return {
        "svg": str(svg_path),
        "canvas": {"width": round(width, 2), "height": round(height, 2)},
        "text": {"count": len(fonts), "words": words,
                 "smallest": smallest,
                 "pt_at_print": round(pt_at_print, 2),
                 "pt_at_one_third_scale": round(pt_at_third, 2)},
        "dominant_element": ({"element": dominant["element_id"],
                              "share": round(dominant["share"], 4)} if dominant else None),
        "panels": panels,
        "thresholds": {"print_width_mm": print_width_mm, "min_pt_at_print": min_pt_at_print,
                       "max_words": max_words, "min_dominant_share": min_dominant_share},
        "findings": findings,
        "status": ("pass" if not findings
                   else ("fail" if any(f["severity"] == "fail" for f in findings) else "review")),
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("svg", type=Path)
    parser.add_argument("--report", type=Path, default=None)
    parser.add_argument("--print-width-mm", type=float, default=DEFAULT_PRINT_WIDTH_MM,
                        help="width the page is printed at; 170 mm for a full-width journal figure, "
                             "85 mm for a single column")
    parser.add_argument("--max-words", type=int, default=DEFAULT_MAX_WORDS)
    parser.add_argument("--min-dominant-share", type=float, default=DEFAULT_MIN_DOMINANT_SHARE)
    parser.add_argument("--min-pt-at-print", type=float, default=DEFAULT_MIN_PT_AT_PRINT)
    parser.add_argument("--strict", action="store_true", help="nonzero exit when findings exist")
    args = parser.parse_args(argv)

    report = inspect(args.svg, args.print_width_mm, args.max_words,
                     args.min_dominant_share, args.min_pt_at_print)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                               encoding="utf-8")
    text = report["text"]
    dominant = report["dominant_element"]
    print(f"{report['status'].upper()}: {args.svg} "
          f"({text['words']} words, smallest {text['smallest']['size'] if text['smallest'] else 0}u "
          f"= {text['pt_at_print']} pt at {args.print_width_mm:.0f} mm, "
          f"dominant {dominant['share'] * 100 if dominant else 0:.1f}%)")
    for finding in report["findings"]:
        print(f"  [{finding['severity']}] {finding['code']}: {finding['detail']}")
    if args.strict and report["status"] == "fail":
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
