#!/usr/bin/env python3
"""Synthetic apparatus renderer tests, including split/merge/recycle and failures."""
from __future__ import annotations

import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

SCRIPT_DIR = Path(__file__).resolve().parent
SKILL = SCRIPT_DIR.parent
EXAMPLE = SKILL/"examples"/"synthetic_minimal.json"
sys.path.insert(0, str(SCRIPT_DIR))
import render_ir


def run(*args: object) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable]+[str(a) for a in args], cwd=SKILL, capture_output=True, text=True, timeout=120)


def loc(note: str) -> list[dict]:
    return [{"source_id": "SYNTH_SOURCE", "locator": "synthetic topology statement: "+note}]


def port(ident: str, direction: str, cardinality: str = "one") -> dict:
    return {"id": ident, "label": ident.replace("_", " ").lower(), "direction": direction, "cardinality": cardinality, "required": True, "source_locators": loc(ident)}


def entity(ident: str, kind: str, ports: list[dict]) -> dict:
    return {"id": ident, "label": "Synthetic "+kind, "kind": kind, "source_locators": loc(ident), "ports": ports}


def complex_ir() -> dict:
    entities = [
        entity("E_PUMP", "pump", [port("P_PUMP_OUT", "out"), port("P_PUMP_RECYCLE", "in")]),
        entity("E_SPLIT", "splitter", [port("P_SPLIT_IN", "in"), port("P_SPLIT_A", "out"), port("P_SPLIT_B", "out")]),
        entity("E_MERGE", "combiner", [port("P_MERGE_A", "in"), port("P_MERGE_B", "in"), port("P_MERGE_OUT", "out")]),
        entity("E_VESSEL", "vessel", [port("P_VESSEL_IN", "in"), port("P_VESSEL_OUT", "out")]),
    ]
    specs = [
        ("C_FEED", "F_FEED", "E_PUMP", "P_PUMP_OUT", "E_SPLIT", "P_SPLIT_IN", "main"),
        ("C_BRANCH_A", "F_BRANCH_A", "E_SPLIT", "P_SPLIT_A", "E_MERGE", "P_MERGE_A", "main"),
        ("C_BRANCH_B", "F_BRANCH_B", "E_SPLIT", "P_SPLIT_B", "E_MERGE", "P_MERGE_B", "main"),
        ("C_PRODUCT", "F_PRODUCT", "E_MERGE", "P_MERGE_OUT", "E_VESSEL", "P_VESSEL_IN", "main"),
        ("C_RECYCLE", "F_RECYCLE", "E_VESSEL", "P_VESSEL_OUT", "E_PUMP", "P_PUMP_RECYCLE", "recycle"),
    ]
    connections, flows = [], []
    for cid, fid, se, sp, te, tp, role in specs:
        endpoints = [{"entity_id": se, "port_id": sp}, {"entity_id": te, "port_id": tp}]
        connections.append({"id": cid, "kind": "synthetic pipe", "flow_required": True, "endpoints": endpoints, "source_locators": loc(cid)})
        flows.append({"id": fid, "connection_id": cid, "medium": "material", "role": role, "from": endpoints[0], "to": endpoints[1], "source_locators": loc(fid+" direction")})
    steps = [
        {"id": "ST_FEED", "number": 1, "label": "Feed", "numbering": "generated", "entity_ids": ["E_PUMP", "E_SPLIT"], "flow_ids": ["F_FEED"], "depends_on": [], "source_locators": loc("step 1")},
        {"id": "ST_SPLIT", "number": 2, "label": "Split", "numbering": "generated", "entity_ids": ["E_SPLIT"], "flow_ids": ["F_BRANCH_A", "F_BRANCH_B"], "depends_on": ["ST_FEED"], "source_locators": loc("step 2")},
        {"id": "ST_MERGE", "number": 3, "label": "Merge", "numbering": "generated", "entity_ids": ["E_MERGE"], "flow_ids": ["F_PRODUCT"], "depends_on": ["ST_SPLIT"], "source_locators": loc("step 3")},
        {"id": "ST_COLLECT", "number": 4, "label": "Collect", "numbering": "generated", "entity_ids": ["E_VESSEL"], "flow_ids": ["F_PRODUCT"], "depends_on": ["ST_MERGE"], "source_locators": loc("step 4")},
        {"id": "ST_RECYCLE", "number": 5, "label": "Recycle", "numbering": "generated", "entity_ids": ["E_VESSEL", "E_PUMP"], "flow_ids": ["F_RECYCLE"], "depends_on": ["ST_COLLECT"], "source_locators": loc("step 5")},
    ]
    mappings = [{"element_id": fid, "channel": "arrow_direction", "value": se+"."+sp+" to "+te+"."+tp, "scale": "categorical", "unit": "not_applicable", "legend_label": "Synthetic "+role+" flow", "source_locators": loc(fid+" mapping")} for cid, fid, se, sp, te, tp, role in specs]
    return {"example_status": "SYNTHETIC COMPREHENSIVE TEST - NOT AN OFFICIAL CASE OR RESULT", "schema_version": "1.0", "case_id": "SYNTH-APPARATUS-COMPLEX", "canvas": {"width": "1200", "height": "760", "viewBox": "0 0 1200 760"}, "sources": [{"source_id": "SYNTH_SOURCE", "path": "synthetic://apparatus-complex", "kind": "text"}], "entities": entities, "connections": connections, "flows": flows, "steps": steps, "visual_mappings": mappings, "uncertainties": []}


class RendererTests(unittest.TestCase):
    def test_minimal_and_deterministic_rebuild(self):
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            for output in (a, b):
                result = run(SCRIPT_DIR/"render_ir.py", EXAMPLE, "--output-dir", output)
                self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
                svg = Path(output)/"figure.svg"
                self.assertEqual(run(SCRIPT_DIR/"validate_svg.py", svg, "--ir", EXAMPLE).returncode, 0)
                self.assertEqual(json.loads((Path(output)/"design_qa.json").read_text())["status"], "pass")
            self.assertEqual((Path(a)/"figure.svg").read_bytes(), (Path(b)/"figure.svg").read_bytes())

    def test_split_merge_numbered_steps_and_closed_recycle(self):
        ir = complex_ir()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"ir.json"
            path.write_text(json.dumps(ir), encoding="utf-8")
            result = run(SCRIPT_DIR/"render_ir.py", path, "--output-dir", Path(tmp)/"out")
            self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
            svg = Path(tmp)/"out"/"figure.svg"
            self.assertEqual(run(SCRIPT_DIR/"validate_svg.py", svg, "--ir", path).returncode, 0)
            root = ET.parse(svg).getroot()
            ids = {e.get("id"): e for e in root.iter() if e.get("id")}
            self.assertEqual(ids["flow-F_RECYCLE"].get("data-route-kind"), "closed-recycle")
            self.assertEqual(ids["port-P_SPLIT_A"].get("data-direction"), "out")
            for number in range(1, 6):
                self.assertTrue(any(e.get("data-number") == str(number) for e in root.iter()))

    def test_malformed_port_topology_blocks_render(self):
        ir = json.loads(EXAMPLE.read_text(encoding="utf-8"))
        ir["entities"][0]["ports"][0]["direction"] = "unknown"
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"bad.json"
            path.write_text(json.dumps(ir), encoding="utf-8")
            result = run(SCRIPT_DIR/"render_ir.py", path, "--output-dir", Path(tmp)/"out")
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse((Path(tmp)/"out"/"figure.svg").exists())

    def test_disconnected_recycle_fails_design_qa(self):
        ir = complex_ir()
        # Keep port directions valid but remove the forward path back to the vessel.
        ir["connections"] = [c for c in ir["connections"] if c["id"] != "C_PRODUCT"]
        ir["flows"] = [f for f in ir["flows"] if f["id"] != "F_PRODUCT"]
        ir["entities"][2]["ports"][-1]["required"] = False
        ir["entities"][3]["ports"][0]["required"] = False
        for step in ir["steps"]:
            step["flow_ids"] = [f for f in step["flow_ids"] if f != "F_PRODUCT"]
        ir["visual_mappings"] = [m for m in ir["visual_mappings"] if m["element_id"] != "F_PRODUCT"]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"bad_recycle.json"
            path.write_text(json.dumps(ir), encoding="utf-8")
            result = run(SCRIPT_DIR/"render_ir.py", path, "--output-dir", Path(tmp)/"out")
            self.assertEqual(result.returncode, 1, result.stdout+result.stderr)
            report = json.loads((Path(tmp)/"out"/"design_qa.json").read_text())
            self.assertTrue(any(i["code"] == "recycle-topology" for i in report["issues"]))

    def test_design_legibility_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp)/"out"
            self.assertEqual(run(SCRIPT_DIR/"render_ir.py", EXAMPLE, "--output-dir", output).returncode, 0)
            svg = output/"figure.svg"
            root = ET.parse(svg).getroot()
            text = next(e for e in root.iter() if e.tag.endswith("text"))
            text.set("font-size", "2")
            text.set("data-font-size", "2")
            ET.ElementTree(root).write(svg, encoding="utf-8", xml_declaration=True)
            result = run(SCRIPT_DIR/"design_qa.py", svg, "--ir", EXAMPLE)
            self.assertEqual(result.returncode, 1)
            self.assertIn("legibility", result.stdout)

    def test_real_export_or_honest_unavailable(self):
        discovered = render_ir.discover_renderers()
        available = any(name in discovered for name in ("cairosvg", "inkscape", "rsvg-convert"))
        with tempfile.TemporaryDirectory() as tmp:
            result = run(SCRIPT_DIR/"render_ir.py", EXAMPLE, "--output-dir", tmp, "--export", "png", "--export", "pdf", "--png-width", "1000", "--png-height", "650")
            png, pdf = Path(tmp)/"figure.png", Path(tmp)/"figure.pdf"
            checks = json.loads((Path(tmp)/"export_checks.json").read_text())
            if available:
                self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
                self.assertTrue(png.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))
                self.assertTrue(pdf.read_bytes().startswith(b"%PDF-"))
                self.assertEqual(run(SCRIPT_DIR/"validate_svg.py", Path(tmp)/"figure.svg", "--ir", EXAMPLE, "--png", png, "--pdf", pdf, "--png-size", "1000x650").returncode, 0)
            else:
                self.assertEqual(result.returncode, 2)
                self.assertFalse(png.exists())
                self.assertFalse(pdf.exists())
                self.assertTrue(all(e["status"] == "unavailable" for e in checks["exports"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
