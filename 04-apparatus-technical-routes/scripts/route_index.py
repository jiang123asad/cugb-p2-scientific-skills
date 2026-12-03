#!/usr/bin/env python3
"""Join the source ledger to exact rendered apparatus IDs for independent review."""
import argparse
import hashlib
import json
from pathlib import Path
import xml.etree.ElementTree as ET


def inspect(ir, svg):
    root = ET.fromstring(svg)
    if root.tag != "{http://www.w3.org/2000/svg}svg":
        raise ValueError("expected an SVG root")
    nodes = {}
    for obj in root.iter():
        key = obj.get("id")
        if key:
            if key in nodes:
                raise ValueError(f"duplicate SVG ID {key}")
            nodes[key] = obj
    rows, missing = [], []

    def add(kind, item, extras=None):
        svg_id = f"{kind}-{item['id']}"
        row = {"id": item["id"], "kind": kind, "svg": "#" + svg_id,
               "source_locators": item.get("source_locators", []), **(extras or {})}
        if "label" in item:
            row["label"] = item["label"]
        if svg_id not in nodes:
            missing.append(svg_id)
        else:
            row["rendered_source_ids"] = nodes[svg_id].get("data-source-ids", "").split()
            if kind == "flow":
                row["rendered_direction_marker"] = next((
                    e.get("marker-end") for e in nodes[svg_id].iter()
                    if e.get("marker-end")), None)
        rows.append(row)

    for entity in ir.get("entities", []):
        add("entity", entity)
        for port in entity.get("ports", []):
            add("port", port, {"owner": entity["id"], "direction": port["direction"]})
    for connection in ir.get("connections", []):
        add("connection", connection, {"endpoints": connection["endpoints"]})
    for flow in ir.get("flows", []):
        add("flow", flow, {k: flow.get(k) for k in ("connection_id", "from", "to", "medium", "role")})
    for step in ir.get("steps", []):
        add("step", step, {k: step.get(k) for k in ("number", "depends_on", "condition")})
    source_mismatches = [row["id"] for row in rows if row["kind"] in ("entity", "connection", "flow", "step")
                         and "rendered_source_ids" in row and
                         set(row["rendered_source_ids"]) != {ref["source_id"] for ref in row["source_locators"]}]
    return {"status": "pass" if rows and not missing and not source_mismatches else "fail",
            "missing_svg_ids": missing, "source_id_mismatches": source_mismatches,
            "svg_sha256": hashlib.sha256(svg).hexdigest(), "objects": rows,
            "limit": "Presence and ID linkage only. Inspect endpoint geometry and source meaning separately."}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--ir", required=True, type=Path)
    p.add_argument("--svg", required=True, type=Path)
    p.add_argument("--report", required=True, type=Path)
    a = p.parse_args()
    if a.report.resolve() in {a.ir.resolve(), a.svg.resolve()}:
        p.error("report must not replace the inputs")
    try:
        report = inspect(json.loads(a.ir.read_text(encoding="utf-8")), a.svg.read_bytes())
    except (ET.ParseError, KeyError, ValueError, OSError) as exc:
        report = {"status": "fail", "error": str(exc)}
    a.report.parent.mkdir(parents=True, exist_ok=True)
    a.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return int(report["status"] != "pass")


if __name__ == "__main__":
    raise SystemExit(main())
