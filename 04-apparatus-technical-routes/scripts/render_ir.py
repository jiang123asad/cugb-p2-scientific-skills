#!/usr/bin/env python3
"""Build a deterministic layered apparatus/route SVG from its source-bound IR.

The builder uses only the Python standard library. Real PNG/PDF export is optional
and uses only an actually discovered CairoSVG, Inkscape, or rsvg-convert. The
case-specific early/atomic result.json workflow remains the runtime's responsibility.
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
INK = "#1f2937"
MEDIUM = {
    "material": ("#2563eb", "solid", "solid line + material label"),
    "energy": ("#c2410c", "8 5", "dashed line + energy label"),
    "information": ("#7e22ce", "2 4", "dotted line + information label"),
    "other": ("#475569", "8 4 2 4", "dash-dot line + other label"),
}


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


def get_canvas(ir: dict) -> tuple[float, float, str, str, str]:
    supplied = ir.get("canvas") or {}
    view = supplied.get("viewBox", "0 0 1000 650")
    try:
        values = [float(v) for v in view.replace(",", " ").split()]
    except (ValueError, AttributeError) as exc:
        raise ValueError("canvas.viewBox must be four numeric values") from exc
    if len(values) != 4 or values[:2] != [0, 0] or values[2] <= 0 or values[3] <= 0:
        raise ValueError("renderer requires viewBox '0 0 WIDTH HEIGHT'")
    return values[2], values[3], str(supplied.get("width", fmt(values[2]))), str(supplied.get("height", fmt(values[3]))), view


def mapping_styles(ir: dict) -> tuple[dict[str, list[str]], dict[str, dict]]:
    ids, styles = {}, {}
    for index, mapping in enumerate(ir.get("visual_mappings", [])):
        mapping_id = "mapping-%03d" % index
        ids.setdefault(mapping["element_id"], []).append(mapping_id)
        style = styles.setdefault(mapping["element_id"], {})
        if mapping.get("channel") in {"color", "stroke"} and isinstance(mapping.get("value"), str) and re.match(r"^#[0-9A-Fa-f]{6}$", mapping["value"]):
            style["stroke"] = mapping["value"]
        if mapping.get("channel") in {"line_style", "dash"}:
            style["stroke-dasharray"] = {"solid": None, "dashed": "8 5", "dotted": "2 4", "dashdot": "8 4 2 4"}.get(str(mapping.get("value")), str(mapping.get("value")))
    return ids, styles


def entity_ranks(ir: dict) -> dict[str, int]:
    entities = [e["id"] for e in ir["entities"]]
    flows_by_id = {f["id"]: f for f in ir["flows"]}
    adjacency = {e: [] for e in entities}
    indegree = {e: 0 for e in entities}
    for flow in ir["flows"]:
        if flow.get("role") == "recycle":
            continue
        a, b = flow["from"]["entity_id"], flow["to"]["entity_id"]
        if b not in adjacency[a]:
            adjacency[a].append(b)
            indegree[b] += 1
    order = [e["id"] for e in ir["entities"]]
    ready = sorted([e for e in entities if indegree[e] == 0], key=order.index)
    ranks = {e: 0 for e in entities}
    visited = []
    while ready:
        current = ready.pop(0)
        visited.append(current)
        for target in adjacency[current]:
            ranks[target] = max(ranks[target], ranks[current]+1)
            indegree[target] -= 1
            if indegree[target] == 0:
                ready.append(target)
                ready.sort(key=order.index)
    if len(visited) != len(entities):
        raise ValueError("non-recycle entity graph is cyclic; mark only evidenced recycle flows")
    return ranks


def port_positions(entity: dict, box: tuple[float, float, float, float]) -> dict[str, tuple[float, float, str]]:
    x, y, w, h = box
    groups = {"in": [], "out": [], "bidirectional": [], "unknown": []}
    for port in entity.get("ports", []):
        groups[port.get("direction", "unknown")].append(port)
    result = {}
    for direction, ports in groups.items():
        for index, port in enumerate(ports):
            fraction = (index+1)/(len(ports)+1)
            if direction == "in":
                result[port["id"]] = (x, y+h*fraction, "left")
            elif direction in {"out", "bidirectional"}:
                result[port["id"]] = (x+w, y+h*fraction, "right")
            else:
                result[port["id"]] = (x+w*fraction, y, "top")
    return result


def route(start: tuple[float, float], end: tuple[float, float], offset: float = 0, recycle: bool = False, bus_y: float = 0) -> tuple[str, list[tuple[float, float]]]:
    sx, sy = start
    tx, ty = end
    if recycle or tx <= sx:
        lane = bus_y-offset
        points = [start, (sx+22, sy), (sx+22, lane), (tx-22, lane), (tx-22, ty), end]
    elif abs(sx-tx) < 1:
        points = [start, end]
    else:
        lane = sx+(tx-sx)*.5+offset
        points = [start, (lane, sy), (lane, ty), end]
    return "M "+" L ".join(fmt(x)+" "+fmt(y) for x, y in points), points


def build_svg(ir: dict) -> bytes:
    errors, warnings = validate(ir)
    if errors or warnings:
        raise ValueError("strict IR validation failed: "+" | ".join(errors+warnings))
    w, h, width_literal, height_literal, view = get_canvas(ir)
    encoding_ids, styles = mapping_styles(ir)
    legend_h = max(62, 32+len(ir.get("visual_mappings", []))*27)
    if legend_h > h*.4:
        raise ValueError("legend uses more than 40% of canvas")
    main_bottom = h-legend_h-24
    ranks = entity_ranks(ir)
    max_rank = max(ranks.values(), default=0)
    by_rank = {}
    for entity in ir["entities"]:
        by_rank.setdefault(ranks[entity["id"]], []).append(entity)
    node_w = min(158.0, (w-100)/(max_rank+1)-24)
    node_h = 78.0
    if node_w < 105:
        raise ValueError("too many sequential entities for legible final-size layout")
    boxes = {}
    for rank, entities in by_rank.items():
        x = 160+(w-320-node_w)*(rank/max_rank) if max_rank else (w-node_w)/2
        rows = len(entities)
        if rows*104 > main_bottom-150:
            raise ValueError("too many parallel entities for legible layout")
        for index, entity in enumerate(entities):
            y = 140+index*104+max(0, (main_bottom-150-rows*104)/2)
            boxes[entity["id"]] = (x, y, node_w, node_h)
    ports = {}
    for entity in ir["entities"]:
        ports.update({(entity["id"], pid): (xy[0], xy[1]) for pid, xy in port_positions(entity, boxes[entity["id"]]).items()})
    root = ET.Element(q("svg"), {"width": width_literal, "height": height_literal, "viewBox": view, "role": "img", "aria-label": "Evidence-bound apparatus and technical route", "data-renderer": "original-deterministic-ir-renderer"})
    metadata = node(root, "metadata")
    metadata.text = ("SYNTHETIC INTERFACE EXAMPLE; NOT CASE EVIDENCE. " if "SYNTHETIC" in str(ir.get("example_status", "")).upper() else "")+"Geometry is schematic; connector lengths are not quantitative."
    title = node(root, "title")
    title.text = "Apparatus route: "+ir["case_id"]
    style = node(root, "style")
    style.text = "text{font-family:Arial,Helvetica,sans-serif;fill:#172033}.label{font-size:15px}.small{font-size:11px}.route{fill:none;stroke-linecap:round;stroke-linejoin:round}"
    defs = node(root, "defs")
    for flow in ir["flows"]:
        color = styles.get(flow["id"], {}).get("stroke", MEDIUM[flow["medium"]][0])
        marker = node(defs, "marker", id="marker-flow-"+flow["id"], viewBox="0 0 10 10", refX="9", refY="5", markerWidth="8", markerHeight="8", orient="auto", markerUnits="strokeWidth", data_marker_shape="arrow")
        node(marker, "path", d="M 0 0 L 10 5 L 0 10 z", fill=color)
    entity_layer = node(root, "g", id="layer-entities")
    connection_layer = node(root, "g", id="layer-connections")
    step_layer = node(root, "g", id="layer-steps")
    label_layer = node(root, "g", id="layer-labels")
    legend_layer = node(root, "g", id="layer-legend")
    for entity in ir["entities"]:
        x, y, ew, eh = boxes[entity["id"]]
        group = node(entity_layer, "g", id="entity-"+entity["id"], data_kind=entity["kind"], data_label=entity["label"], data_source_ids=sources(entity), data_bbox=" ".join(fmt(v) for v in boxes[entity["id"]]), data_encoding_ids=" ".join(encoding_ids.get(entity["id"], [])), data_non_color_cue="equipment outline + editable label")
        node(group, "rect", x=fmt(x), y=fmt(y), width=fmt(ew), height=fmt(eh), rx="10", fill="#eff6ff", stroke=INK, stroke_width="2")
        # Small original equipment glyph, explicitly schematic and not an icon library.
        node(group, "path", d="M "+fmt(x+12)+" "+fmt(y+eh-14)+" L "+fmt(x+28)+" "+fmt(y+eh-28)+" L "+fmt(x+44)+" "+fmt(y+eh-14), fill="none", stroke="#64748b", stroke_width="2")
        add_text(group, x+ew/2, y+29, entity["label"], size=15, anchor="middle", ident="label-"+entity["id"])
        add_text(group, x+ew/2, y+51, entity["kind"]+" (schematic)", size=11, width=ew-18, anchor="middle", css="small")
        for port in entity["ports"]:
            px, py, side = port_positions(entity, boxes[entity["id"]])[port["id"]]
            port_group = node(group, "g", id="port-"+port["id"], data_direction=port["direction"], data_cardinality=port.get("cardinality", "one"), data_source_ids=sources(port), data_encoding_ids=" ".join(encoding_ids.get(port["id"], [])), data_point=fmt(px)+","+fmt(py))
            node(port_group, "circle", cx=fmt(px), cy=fmt(py), r="5", fill="#ffffff", stroke=INK, stroke_width="2")
            if side == "right":
                label_x, label_y, anchor = px+7, py-9, "start"
            elif side == "left":
                label_x, label_y, anchor = px-7, py+40, "end"
            else:
                label_x, label_y, anchor = px, py-9, "middle"
            add_text(port_group, label_x, label_y, port.get("label", port["id"]), size=10, anchor=anchor, css="small")
    flow_by_connection = {}
    for index, flow in enumerate(ir["flows"]):
        flow_by_connection.setdefault(flow["connection_id"], []).append((index, flow))
    flow_routes = {}
    for index, flow in enumerate(ir["flows"]):
        start = ports[(flow["from"]["entity_id"], flow["from"]["port_id"])]
        end = ports[(flow["to"]["entity_id"], flow["to"]["port_id"])]
        d, points = route(start, end, (index % 4)*9, flow["role"] == "recycle", main_bottom-18)
        flow_routes[flow["id"]] = (d, points, start, end)
    for connection in ir["connections"]:
        endpoints = connection["endpoints"]
        a = ports[(endpoints[0]["entity_id"], endpoints[0]["port_id"])]
        b = ports[(endpoints[1]["entity_id"], endpoints[1]["port_id"])]
        related = flow_by_connection.get(connection["id"], [])
        d = flow_routes[related[0][1]["id"]][0] if related else route(a, b)[0]
        group = node(connection_layer, "g", id="connection-"+connection["id"], data_kind=connection.get("kind", "connection"), data_source_ids=sources(connection), data_encoding_ids=" ".join(encoding_ids.get(connection["id"], [])), data_endpoints=" ".join(e["entity_id"]+"."+e["port_id"] for e in endpoints))
        node(group, "path", id="route-"+connection["id"], class_="route", d=d, fill="none", stroke="#94a3b8", stroke_width="7", opacity="0.45")
    for index, flow in enumerate(ir["flows"]):
        d, points, start, end = flow_routes[flow["id"]]
        color = styles.get(flow["id"], {}).get("stroke", MEDIUM[flow["medium"]][0])
        dash = styles.get(flow["id"], {}).get("stroke-dasharray", MEDIUM[flow["medium"]][1])
        group = node(connection_layer, "g", id="flow-"+flow["id"], data_connection_id=flow["connection_id"], data_medium=flow["medium"], data_role=flow["role"], data_source_ids=sources(flow), data_encoding_ids=" ".join(encoding_ids.get(flow["id"], [])), data_from=flow["from"]["entity_id"]+"."+flow["from"]["port_id"], data_to=flow["to"]["entity_id"]+"."+flow["to"]["port_id"], data_source_point=fmt(start[0])+","+fmt(start[1]), data_target_point=fmt(end[0])+","+fmt(end[1]), data_non_color_cue=MEDIUM[flow["medium"]][2]+" + arrow + "+flow["role"]+" label", data_route_kind="closed-recycle" if flow["role"] == "recycle" else "forward")
        node(group, "path", id="route-"+flow["id"], class_="route", d=d, fill="none", stroke=color, stroke_width="2.8", stroke_dasharray=dash, marker_end="url(#marker-flow-"+flow["id"]+")")
        middle = points[len(points)//2]
        entity_bottom = max(boxes[flow["from"]["entity_id"]][1]+boxes[flow["from"]["entity_id"]][3], boxes[flow["to"]["entity_id"]][1]+boxes[flow["to"]["entity_id"]][3])
        label_y = middle[1]-9 if flow["role"] == "recycle" else entity_bottom+70+(index % 3)*16
        add_text(group, middle[0], label_y, flow["medium"]+" / "+flow["role"], size=11, anchor="middle", width=145, css="small", ident="flow-label-"+flow["id"])
    steps = sorted(ir["steps"], key=lambda s: s["number"])
    for index, step in enumerate(steps):
        x = 120+(w-240)*(index/(len(steps)-1)) if len(steps) > 1 else w/2
        group = node(step_layer, "g", id="step-"+step["id"], data_number=step["number"], data_numbering=step["numbering"], data_source_ids=sources(step), data_encoding_ids=" ".join(encoding_ids.get(step["id"], [])), data_entity_ids=" ".join(step.get("entity_ids", [])), data_flow_ids=" ".join(step.get("flow_ids", [])))
        node(group, "circle", cx=fmt(x), cy="42", r="18", fill="#172033")
        add_text(group, x, 48, str(step["number"]), size=16, anchor="middle", css="step-number").set("style", "fill:#ffffff")
        add_text(group, x, 82, step["label"]+(" [generated number]" if step["numbering"] == "generated" else ""), size=11, width=min(190, (w-50)/max(1, len(steps))-8), anchor="middle", css="small", ident="step-label-"+step["id"])
    y = h-legend_h+20
    add_text(legend_layer, 28, y, "Legend — schematic routes; line length is not measured", size=13, css="label")
    y += 24
    for index, mapping in enumerate(ir.get("visual_mappings", [])):
        mapping_id = "mapping-%03d" % index
        group = node(legend_layer, "g", id="legend-item-"+mapping_id, data_mapping_id=mapping_id, data_element_id=mapping["element_id"], data_source_ids=sources(mapping), data_channel=mapping["channel"], data_scale=mapping["scale"], data_unit=mapping["unit"])
        element = next((f for f in ir["flows"] if f["id"] == mapping["element_id"]), None)
        color = styles.get(mapping["element_id"], {}).get("stroke", MEDIUM[element["medium"]][0] if element else INK)
        dash = styles.get(mapping["element_id"], {}).get("stroke-dasharray", MEDIUM[element["medium"]][1] if element else None)
        node(group, "line", x1="34", y1=fmt(y-4), x2="80", y2=fmt(y-4), stroke=color, stroke_width="2.5", stroke_dasharray=dash, marker_end="url(#marker-flow-"+element["id"]+")" if element else None)
        label = "%s: %s=%s; %s; %s" % (mapping["legend_label"], mapping["channel"], mapping["value"], mapping["scale"], mapping["unit"])
        add_text(group, 94, y, label, size=11, width=w-125, css="small")
        y += 27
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
    parser.add_argument("--basename", default="figure")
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
