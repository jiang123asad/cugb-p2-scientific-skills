#!/usr/bin/env python3
"""Render a deterministic one-page panel/claim/evidence graphical abstract IR.

All page content remains editable SVG text/vector geometry. Quantitative visuals
use only evidence-linked mappings; schematics are explicitly labeled not-to-scale.
Real PNG/PDF exports require a discovered CairoSVG, Inkscape, or rsvg-convert.
The runtime, not this builder, owns the early atomic result.json contract workflow.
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

from validate_ir import load_json, validate

SVG = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG)
INK = "#172033"
ROLE_COLORS = {"question": "#eff6ff", "method": "#f5f3ff", "result": "#ecfdf5", "conclusion": "#fff7ed", "context": "#f8fafc", "other": "#f8fafc"}


def q(name: str) -> str:
    return "{%s}%s" % (SVG, name)


def node(parent: ET.Element, name: str, **attrs: object) -> ET.Element:
    return ET.SubElement(parent, q(name), {k.rstrip("_").replace("_", "-"): str(v) for k, v in attrs.items() if v is not None})


def fmt(value: float) -> str:
    return str(int(round(value))) if abs(value-round(value)) < 1e-8 else ("%.3f" % value).rstrip("0").rstrip(".")


def sources(item: dict) -> str:
    return " ".join(sorted({r["source_id"] for r in item.get("source_locators", []) if isinstance(r, dict) and r.get("source_id")}))


def add_text(parent: ET.Element, x: float, y: float, text: str, *, size: float = 15,
             width: float | None = None, anchor: str = "start", css: str = "label", ident: str | None = None) -> ET.Element:
    lines = []
    for raw in str(text).splitlines() or [""]:
        columns = max(4, int(width/(size*.58))) if width else 100000
        lines.extend(textwrap.wrap(raw, columns, break_long_words=True, break_on_hyphens=False) or [""])
    attrs = {"x": fmt(x), "y": fmt(y), "font-size": fmt(size), "text-anchor": anchor, "class": css,
             "data-font-size": fmt(size), "data-text-width": fmt(max(map(len, lines), default=0)*size*.58), "data-line-count": str(len(lines))}
    if ident:
        attrs["id"] = ident
    text_node = node(parent, "text", **attrs)
    for index, line in enumerate(lines):
        span = node(text_node, "tspan", x=fmt(x), dy=fmt(0 if index == 0 else size*1.25))
        span.text = line
    return text_node


def panel_layout(ir: dict, legend_h: float) -> dict[str, tuple[float, float, float, float]]:
    w, h = float(ir["canvas"]["width"]), float(ir["canvas"]["height"])
    order = ir["reading_order"]
    panels = {p["id"]: p for p in ir["panels"]}
    margin, gap = 28.0, 20.0
    top, bottom = 28.0, h-legend_h-24
    conclusion = [p for p in order if panels[p]["role"] == "conclusion"]
    results = [p for p in order if panels[p]["role"] == "result"]
    first_result, first_conclusion = order.index(results[0]), order.index(conclusion[0])
    pre = order[:first_result]
    post = order[first_result+len(results):first_conclusion]
    conclusion_h = max(150.0, min(180.0, (bottom-top)*.23))
    middle_bottom = bottom-conclusion_h-gap
    left_w = (w-2*margin-gap)*.32
    right_x = margin+left_w+gap
    right_w = w-margin-right_x
    boxes = {}

    def stack(ids: list[str], x: float, y: float, width: float, height: float) -> None:
        if not ids:
            return
        each = (height-gap*(len(ids)-1))/len(ids)
        if each < 105:
            raise ValueError("too many panels for legible one-page layout")
        for index, panel_id in enumerate(ids):
            boxes[panel_id] = (x, y+index*(each+gap), width, each)

    stack(pre, margin, top, left_w, middle_bottom-top)
    if post:
        result_h = (middle_bottom-top)*.68-gap/2
        stack(results, right_x, top, right_w, result_h)
        stack(post, right_x, top+result_h+gap, right_w, middle_bottom-top-result_h-gap)
    else:
        stack(results, right_x, top, right_w, middle_bottom-top)
    stack(conclusion, margin, middle_bottom+gap, w-2*margin, conclusion_h)
    if set(boxes) != set(order):
        raise ValueError("auto-layout could not place every panel exactly once")
    return boxes


def numeric_fraction(value: object, domain: list) -> float:
    if len(domain) == 2 and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in domain):
        if not isinstance(value, (int, float)) or isinstance(value, bool) or domain[1] == domain[0]:
            raise ValueError("numeric mapping needs numeric evidence value and nonzero domain")
        if not domain[0] <= value <= domain[1]:
            raise ValueError("evidence value is outside mapping domain")
        return (float(value)-domain[0])/(domain[1]-domain[0])
    if value not in domain:
        raise ValueError("categorical evidence value is absent from mapping domain")
    return domain.index(value)/max(1, len(domain)-1)


def interpolate(value: object, domain: list, range_values: list) -> float:
    if len(range_values) != 2 or not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in range_values):
        raise ValueError("length/area/position/angle mappings require two numeric range endpoints")
    fraction = numeric_fraction(value, domain)
    return float(range_values[0])+(float(range_values[1])-float(range_values[0]))*fraction


def color_value(value: object, domain: list, range_values: list) -> str:
    if len(domain) == len(range_values) and value in domain:
        color = range_values[domain.index(value)]
    elif len(range_values) == 2 and all(isinstance(c, str) and re.match(r"^#[0-9a-fA-F]{6}$", c) for c in range_values):
        fraction = numeric_fraction(value, domain)
        a = [int(range_values[0][i:i+2], 16) for i in (1, 3, 5)]
        b = [int(range_values[1][i:i+2], 16) for i in (1, 3, 5)]
        color = "#"+"".join("%02x" % round(x+(y-x)*fraction) for x, y in zip(a, b))
    else:
        raise ValueError("color mapping needs categorical colors or two hex endpoints")
    if not isinstance(color, str) or not re.match(r"^#[0-9a-fA-F]{6}$", color):
        raise ValueError("color range must contain six-digit hex colors")
    return color


def connector(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> tuple[str, tuple[float, float], tuple[float, float]]:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    ac, bc = (ax+aw/2, ay+ah/2), (bx+bw/2, by+bh/2)
    if abs(ac[0]-bc[0]) < abs(ac[1]-bc[1]):
        if bc[1] >= ac[1]:
            start, end = (ac[0], ay+ah), (bc[0], by)
        else:
            start, end = (ac[0], ay), (bc[0], by+bh)
        middle = (start[1]+end[1])/2
        points = [start, (start[0], middle), (end[0], middle), end]
    else:
        if bc[0] >= ac[0]:
            start, end = (ax+aw, ac[1]), (bx, bc[1])
        else:
            start, end = (ax, ac[1]), (bx+bw, bc[1])
        middle = (start[0]+end[0])/2
        points = [start, (middle, start[1]), (middle, end[1]), end]
    return "M "+" L ".join(fmt(x)+" "+fmt(y) for x, y in points), start, end


def build_svg(ir: dict) -> bytes:
    errors, warnings = validate(ir)
    if errors or warnings:
        raise ValueError("strict IR validation failed: "+" | ".join(errors+warnings))
    w, h = float(ir["canvas"]["width"]), float(ir["canvas"]["height"])
    unit = ir["canvas"]["unit"]
    quantitative = [v for v in ir["visual_elements"] if v["encoding"] == "quantitative"]
    legend_ids = [v["legend_id"] for v in quantitative]
    if len(legend_ids) != len(set(legend_ids)):
        raise ValueError("quantitative legend_id values must be unique for stable SVG IDs")
    legend_h = max(64.0, 36+len(quantitative)*32)
    if legend_h > h*.3:
        raise ValueError("legend consumes too much of the one-page canvas")
    boxes = panel_layout(ir, legend_h)
    panels = {p["id"]: p for p in ir["panels"]}
    claims_by_panel = {p: [] for p in panels}
    for claim in ir["claims"]:
        claims_by_panel[claim["panel_id"]].append(claim)
    visuals_by_panel = {p: [] for p in panels}
    for visual in ir["visual_elements"]:
        visuals_by_panel[visual["panel_id"]].append(visual)
    evidence = {e["id"]: e for e in ir["evidence"]}
    mappings_by_visual = {}
    for index, mapping in enumerate(ir["data_mappings"]):
        mappings_by_visual.setdefault(mapping["element_id"], []).append((index, mapping))
    root = ET.Element(q("svg"), {"width": fmt(w) if unit == "px" else fmt(w)+unit, "height": fmt(h) if unit == "px" else fmt(h)+unit,
                                 "viewBox": "0 0 "+fmt(w)+" "+fmt(h), "role": "img", "aria-label": "One-page evidence-bound graphical abstract", "data-page-count": "1", "data-renderer": "original-deterministic-ir-renderer"})
    metadata = node(root, "metadata")
    metadata.text = ("SYNTHETIC INTERFACE EXAMPLE; NOT CASE EVIDENCE. " if "SYNTHETIC" in str(ir.get("example_status", "")).upper() else "")+"One-page reading order and claim/evidence IDs are preserved. Schematics are not quantitative."
    title = node(root, "title")
    title.text = "Graphical abstract: "+ir["case_id"]
    style = node(root, "style")
    style.text = "text{font-family:Arial,Helvetica,sans-serif;fill:#172033}.title{font-weight:700}.small{font-size:11px}.claim{font-size:14px}.arrow{fill:none;stroke:#475569;stroke-width:2.5}"
    defs = node(root, "defs")
    marker = node(defs, "marker", id="marker-reading-arrow", viewBox="0 0 10 10", refX="9", refY="5", markerWidth="8", markerHeight="8", orient="auto", data_marker_shape="arrow")
    node(marker, "path", d="M 0 0 L 10 5 L 0 10 z", fill="#475569")
    panel_layer = node(root, "g", id="layer-panels")
    arrow_layer = node(root, "g", id="layer-arrows")
    label_layer = node(root, "g", id="layer-labels")
    legend_layer = node(root, "g", id="layer-legend")
    for panel_id in ir["reading_order"]:
        panel = panels[panel_id]
        x, y, pw, ph = boxes[panel_id]
        group = node(panel_layer, "g", id="panel-"+panel_id, data_role=panel["role"], data_order=panel["order"], data_title=panel["title"], data_source_ids=sources(panel), data_bbox=" ".join(fmt(v) for v in boxes[panel_id]), data_claim_ids=" ".join(c["id"] for c in claims_by_panel[panel_id]))
        node(group, "rect", x=fmt(x), y=fmt(y), width=fmt(pw), height=fmt(ph), rx="14", fill=ROLE_COLORS[panel["role"]], stroke="#334155", stroke_width="2.5" if panel["role"] == "result" else "1.5")
        node(group, "circle", cx=fmt(x+27), cy=fmt(y+28), r="17", fill="#172033")
        number = add_text(group, x+27, y+34, str(panel["order"]), size=16, anchor="middle", css="title", ident="order-"+panel_id)
        number.set("style", "fill:#ffffff")
        add_text(group, x+54, y+34, panel["title"], size=18, width=pw-72, css="title", ident="title-"+panel_id)
        cursor = y+58
        for claim in claims_by_panel[panel_id]:
            claim_group = node(group, "g", id="claim-"+claim["id"], data_panel_id=panel_id, data_kind=claim["kind"], data_evidence_ids=" ".join(claim["evidence_ids"]), data_source_ids=sources(claim), data_claim_text=claim["text"])
            label = add_text(claim_group, x+18, cursor, claim["text"]+" ["+" ".join(claim["evidence_ids"])+"]", size=14, width=pw-36, css="claim", ident="claim-text-"+claim["id"])
            cursor += max(38, int(label.get("data-line-count", "1"))*17+10)
        visuals = visuals_by_panel[panel_id]
        if visuals:
            available = y+ph-14-cursor
            slot_h = (available-10*(len(visuals)-1))/len(visuals)
            minimum_slot = 88 if any(v["encoding"] == "quantitative" for v in visuals) else 40
            if slot_h < minimum_slot:
                raise ValueError("panel %s has insufficient legible space for claims/visuals" % panel_id)
            for visual_index, visual in enumerate(visuals):
                vx, vy, vw = x+18, cursor+visual_index*(slot_h+10), pw-36
                vh = slot_h
                vgroup = node(group, "g", id="visual-"+visual["id"], data_panel_id=panel_id, data_claim_ids=" ".join(visual["claim_ids"]), data_encoding=visual["encoding"], data_visual_channel=visual["visual_channel"], data_source_ids=sources(visual), data_bbox=" ".join(fmt(v) for v in (vx, vy, vw, vh)), data_non_color_cue="explicit value/unit labels + geometry" if visual["encoding"] == "quantitative" else "shape + explicit SCHEMATIC / not-to-scale label")
                if visual["encoding"] == "schematic":
                    channel = visual["visual_channel"]
                    if channel == "arrow":
                        cy = vy+min(28, vh*.38)
                        node(vgroup, "circle", cx=fmt(vx+28), cy=fmt(cy), r="10", fill="#ffffff", stroke=INK, stroke_width="2")
                        node(vgroup, "circle", cx=fmt(vx+vw-28), cy=fmt(cy), r="10", fill="#ffffff", stroke=INK, stroke_width="2")
                        node(vgroup, "path", d="M "+fmt(vx+42)+" "+fmt(cy)+" L "+fmt(vx+vw-42)+" "+fmt(cy), fill="none", stroke=INK, stroke_width="2.5", marker_end="url(#marker-reading-arrow)")
                    elif channel == "position":
                        for step in range(3):
                            bx = vx+step*max(55, (vw-45)/3)
                            node(vgroup, "rect", x=fmt(bx), y=fmt(vy+8), width="40", height="24", rx="5", fill="#ffffff", stroke=INK)
                            add_text(vgroup, bx+20, vy+25, str(step+1), size=12, anchor="middle")
                    else:
                        node(vgroup, "rect", x=fmt(vx+4), y=fmt(vy+8), width=fmt(min(180, vw-8)), height=fmt(min(30, vh-22)), rx="8", fill="#ffffff", stroke=INK, stroke_dasharray="6 4")
                    add_text(vgroup, vx+4, vy+vh-10, "SCHEMATIC — "+channel+"; not to scale", size=11, width=vw-8, css="small", ident="visual-label-"+visual["id"])
                    continue
                mappings = mappings_by_visual.get(visual["id"], [])
                row_h = (vh-22)/len(mappings)
                for row, (mapping_index, mapping) in enumerate(mappings):
                    record = evidence[mapping["evidence_id"]]
                    if "value" not in record:
                        raise ValueError("quantitative evidence %s lacks value" % record["id"])
                    if record.get("unit") is not None and record.get("unit") != mapping["unit"]:
                        raise ValueError("evidence/mapping unit mismatch for "+visual["id"])
                    value = record["value"]
                    my = vy+row*row_h
                    mgroup = node(vgroup, "g", id="data-mapping-%03d" % mapping_index, data_evidence_id=mapping["evidence_id"], data_value=json.dumps(value, sort_keys=True), data_unit=mapping["unit"], data_scale=mapping["scale"], data_domain=json.dumps(mapping["domain"]), data_range=json.dumps(mapping["range"]))
                    channel = mapping["channel"]
                    add_text(mgroup, vx+4, my+14, "%s: %s %s" % (mapping["legend_label"], value, mapping["unit"]), size=11, width=vw-8, css="small")
                    if channel == "length":
                        length = interpolate(value, mapping["domain"], mapping["range"])
                        if length < 0 or length > vw-24:
                            raise ValueError("mapped bar length is outside visual panel")
                        node(mgroup, "line", x1=fmt(vx+5), y1=fmt(my+36), x2=fmt(vx+5+max(interpolate(mapping["domain"][0], mapping["domain"], mapping["range"]), interpolate(mapping["domain"][-1], mapping["domain"], mapping["range"]))), y2=fmt(my+36), stroke="#94a3b8", stroke_width="2")
                        node(mgroup, "rect", x=fmt(vx+5), y=fmt(my+26), width=fmt(length), height="18", fill="#10b981", stroke="#065f46")
                    elif channel == "position":
                        position = interpolate(value, mapping["domain"], mapping["range"])
                        if position < 0 or position > vw-24:
                            raise ValueError("mapped position is outside visual panel")
                        node(mgroup, "line", x1=fmt(vx+5), y1=fmt(my+35), x2=fmt(vx+vw-5), y2=fmt(my+35), stroke="#64748b")
                        node(mgroup, "circle", cx=fmt(vx+5+position), cy=fmt(my+35), r="7", fill="#10b981", stroke="#065f46")
                    elif channel == "area":
                        area = interpolate(value, mapping["domain"], mapping["range"])
                        if area <= 0:
                            raise ValueError("area range must be positive")
                        node(mgroup, "circle", cx=fmt(vx+30), cy=fmt(my+36), r=fmt(math.sqrt(area/math.pi)), fill="#10b981", stroke="#065f46")
                    elif channel == "color":
                        color = color_value(value, mapping["domain"], mapping["range"])
                        node(mgroup, "rect", x=fmt(vx+5), y=fmt(my+24), width="52", height="22", fill=color, stroke=INK)
                    elif channel == "angle":
                        angle = interpolate(value, mapping["domain"], mapping["range"])
                        radians = math.radians(angle)
                        node(mgroup, "line", x1=fmt(vx+20), y1=fmt(my+40), x2=fmt(vx+20+35*math.cos(radians)), y2=fmt(my+40-35*math.sin(radians)), stroke="#065f46", stroke_width="4")
                    else:
                        raise ValueError("unsupported quantitative channel: "+channel)
    for index, (first, second) in enumerate(zip(ir["reading_order"], ir["reading_order"][1:])):
        d, start, end = connector(boxes[first], boxes[second])
        group = node(arrow_layer, "g", id="reading-arrow-%02d" % index, data_from_panel=first, data_to_panel=second, data_reading_order=str(index+1), data_source_point=fmt(start[0])+","+fmt(start[1]), data_target_point=fmt(end[0])+","+fmt(end[1]), data_non_color_cue="numbered panels + arrow")
        node(group, "path", d=d, class_="arrow", fill="none", stroke="#475569", stroke_width="2.5", marker_end="url(#marker-reading-arrow)")
    y = h-legend_h+20
    add_text(legend_layer, 28, y, "Evidence-linked quantitative legends (schematics are not to scale)", size=12, css="title")
    y += 27
    for visual in quantitative:
        mappings = mappings_by_visual[visual["id"]]
        group = node(legend_layer, "g", id="legend-item-"+visual["legend_id"], data_visual_id=visual["id"], data_source_ids=sources(visual), data_mapping_ids=" ".join("data-mapping-%03d" % i for i, _ in mappings))
        labels = []
        for _, mapping in mappings:
            labels.append("%s: %s %s → %s; unit=%s" % (mapping["legend_label"], mapping["scale"], mapping["domain"], mapping["range"], mapping["unit"]))
        add_text(group, 34, y, visual["legend_id"]+" — "+"; ".join(labels), size=11, width=w-68, css="small", ident="legend-label-"+visual["id"])
        y += 32
    return ET.tostring(root, encoding="utf-8", xml_declaration=True, short_empty_elements=True)+b"\n"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def discover_renderers(resources: Path | None = None) -> dict[str, dict]:
    found = {}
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
    for name in ("inkscape", "rsvg-convert"):
        path = shutil.which(name)
        if path:
            found[name] = {"kind": "executable", "path": path, "version": "not queried", "formats": ["png", "pdf"]}
    found["discovery"] = {"resources_path": str(resources) if resources else None, "resources_mentions_renderer": bool(re.search(r"cairosvg|inkscape|rsvg", hints, re.I)), "candidates": ["cairosvg", "inkscape", "rsvg-convert"]}
    return found


def external_version(executable: str) -> str:
    try:
        run = subprocess.run([executable, "--version"], capture_output=True, text=True, timeout=20, check=False)
        lines = (run.stdout or run.stderr).strip().splitlines()
        return lines[0] if lines else "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def export_one(renderer: str, info: dict, format_name: str, svg: Path, destination: Path, size: tuple[int, int] | None) -> dict:
    record = {"renderer": renderer, "format": format_name, "destination": str(destination), "status": "failed"}
    fd, temp_name = tempfile.mkstemp(prefix=destination.name+".", suffix="."+format_name, dir=str(destination.parent))
    os.close(fd)
    temp = Path(temp_name)
    command = "not invoked"
    returncode = None
    try:
        if renderer == "cairosvg":
            module = importlib.import_module("cairosvg")
            kwargs = {"url": str(svg), "write_to": str(temp)}
            if format_name == "png" and size:
                kwargs.update(output_width=size[0], output_height=size[1])
            getattr(module, "svg2"+format_name)(**kwargs)
            command = "cairosvg.svg2%s(%r)" % (format_name, kwargs)
            returncode = 0
        else:
            if renderer == "inkscape":
                command_list = [info["path"], str(svg), "--export-type="+format_name, "--export-filename="+str(temp)]
                if format_name == "png" and size:
                    command_list += ["--export-width="+str(size[0]), "--export-height="+str(size[1])]
            else:
                command_list = [info["path"], "-f", format_name, "-o", str(temp)]
                if format_name == "png" and size:
                    command_list += ["-w", str(size[0]), "-h", str(size[1])]
                command_list.append(str(svg))
            run = subprocess.run(command_list, capture_output=True, text=True, timeout=120, check=False)
            command, returncode = " ".join(command_list), run.returncode
            record.update(stdout=run.stdout[-4000:], stderr=run.stderr[-4000:])
        data = temp.read_bytes() if temp.exists() else b""
        valid = (format_name == "png" and data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) > 100) or (format_name == "pdf" and data.startswith(b"%PDF-") and b"%%EOF" in data[-2048:])
        if returncode != 0 or not valid:
            raise RuntimeError("renderer failure or invalid output container")
        temp.replace(destination)
        record.update(status="ok", command=command, returncode=returncode, version=info.get("version") if renderer == "cairosvg" else external_version(info["path"]), sha256=sha256(destination), bytes=destination.stat().st_size)
    except Exception as exc:
        temp.unlink(missing_ok=True)
        destination.unlink(missing_ok=True)
        record.update(error=str(exc), command=command, returncode=returncode)
    return record


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ir", type=Path)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--basename", default="graphical_abstract")
    parser.add_argument("--export", action="append", choices=["png", "pdf"], default=[])
    parser.add_argument("--renderer", choices=["auto", "cairosvg", "inkscape", "rsvg-convert"], default="auto")
    parser.add_argument("--resources", type=Path)
    parser.add_argument("--png-width", type=int)
    parser.add_argument("--png-height", type=int)
    args = parser.parse_args(argv)
    if bool(args.png_width) != bool(args.png_height) or (args.png_width is not None and min(args.png_width, args.png_height) < 1):
        parser.error("PNG width and height must be supplied together and be positive")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    svg_path = args.output_dir/(args.basename+".svg")
    checks_path = args.output_dir/"export_checks.json"
    checks = {"schema_version": "1.0", "result_json_managed_by": "runtime contract workflow, not this renderer", "exports": [], "limitations": ["Automated geometry QA cannot replace final-size visual export inspection."]}
    try:
        ir = load_json(args.ir)
        first, second = build_svg(ir), build_svg(copy.deepcopy(ir))
        if first != second:
            raise RuntimeError("nondeterministic rebuild")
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
            checks["exports"].append({"format": format_name, "status": "unavailable", "reason": "No discovered renderer; no placeholder created."})
            failed = True
            continue
        size = (args.png_width, args.png_height) if format_name == "png" and args.png_width else None
        record = export_one(selected, discovered[selected], format_name, svg_path, args.output_dir/(args.basename+"."+format_name), size)
        checks["exports"].append(record)
        failed |= record["status"] != "ok"
    checks["status"] = "partial" if failed else "ok"
    checks["artifacts"] = {svg_path.name: {"sha256": sha256(svg_path), "bytes": svg_path.stat().st_size}}
    checks_path.write_text(json.dumps(checks, indent=2, sort_keys=True, ensure_ascii=False)+"\n", encoding="utf-8")
    print(("PARTIAL: SVG built; export unavailable/failed" if failed else "OK: deterministic SVG and design QA")+" -> "+str(svg_path))
    return 2 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
