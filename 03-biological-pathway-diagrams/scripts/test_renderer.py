#!/usr/bin/env python3
"""Synthetic end-to-end and failure tests; never uses official case material."""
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


def synthetic_assertion(locator: str) -> list[dict]:
    return [{"source_id": "src-synthetic", "locator": "Synthetic test statement: "+locator}]


def macromolecule(ident: str, label: str, template: dict) -> dict:
    entity = copy.deepcopy(template)
    entity["id"], entity["label"] = ident, label
    entity["names"][0]["value"] = label
    entity["evidence"] = synthetic_assertion(ident+" identity and synthetic species")
    entity["names"][0]["evidence"] = synthetic_assertion(ident+" preferred label")
    entity["species"][0]["evidence"] = synthetic_assertion(ident+" fictional species")
    return entity


def complex_ir() -> dict:
    ir = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    ir["case_id"] = "SYNTHETIC-COMPREHENSIVE-NOT-A-CASE"
    ir["canvas"] = {"width": "1100", "height": "800", "viewBox": "0 0 1100 800"}
    template = next(e for e in ir["entities"] if e["id"] == "protein-b")
    ir["entities"].extend([
        macromolecule("protein-c", "SYNTH_PROTEIN_C", template),
        macromolecule("protein-d", "SYNTH_PROTEIN_D", template),
        {"id": "ligand-out", "label": "SYNTH_LIGAND_OUT", "kind": "small_molecule", "evidence": synthetic_assertion("ligand outside state")},
        {"id": "ligand-in", "label": "SYNTH_LIGAND_IN", "kind": "small_molecule", "evidence": synthetic_assertion("ligand cytosolic state")},
    ])
    for entity_id, location_id in (("protein-c", "cytosol"), ("protein-d", "cytosol"), ("ligand-out", "outside"), ("ligand-in", "cytosol")):
        ir["locations"].append({"id": "location-"+entity_id, "entity_id": entity_id, "location_id": location_id, "relation": "within", "evidence": synthetic_assertion(entity_id+" location")})
    def edge(ident: str, kind: str, source: str, target: str, **extra: object) -> dict:
        result = {"id": ident, "kind": kind, "source": source, "target": target,
                  "directed": kind != "binding", "direction": "undirected" if kind == "binding" else "source_to_target",
                  "evidence": synthetic_assertion(ident+" mechanism and direction")}
        result.update(extra)
        return result
    ir["edges"].extend([
        edge("activation-a-c", "activation", "receptor-a", "protein-c"),
        edge("activation-b-d", "activation", "protein-b", "protein-d"),
        edge("inhibition-d-b", "inhibition", "protein-d", "protein-b"),
        edge("binding-b-c", "binding", "protein-b", "protein-c"),
        edge("modification-b-c", "modification", "protein-b", "protein-c", modification={"type": "synthetic-modification", "site": None, "evidence": synthetic_assertion("modification type; no site claimed")}),
        edge("transport-ligand", "transport", "ligand-out", "ligand-in", transport={"from_location": "outside", "to_location": "cytosol", "evidence": synthetic_assertion("transport endpoints")}),
    ])
    ir["topology"] = {"main_path": ["activation-a-b", "activation-b-d"],
                      "branches": [{"id": "branch-a", "origin_entity_id": "receptor-a", "edge_ids": ["activation-a-b", "activation-a-c"], "evidence": synthetic_assertion("two outgoing receptor branches")}],
                      "feedback_loops": [{"id": "feedback-bd", "edge_ids": ["activation-b-d", "inhibition-d-b"], "sense": "undetermined", "evidence": synthetic_assertion("closed feedback; sign unresolved")}]}
    kinds = ["activation", "inhibition", "binding", "modification", "transport"]
    labels = {"activation": "Synthetic activation", "inhibition": "Synthetic inhibition", "binding": "Synthetic binding", "modification": "Synthetic modification", "transport": "Synthetic transport"}
    markers = {"activation": "arrow", "inhibition": "bar"}
    ir["visual_mappings"] = [{"id": "map-mechanism", "target_type": "edge", "target_ids": [e["id"] for e in ir["edges"]], "channel": "marker", "legend_title": "Synthetic mechanism semantics",
        "legend_items": [{"id": "legend-"+kind, "value": kind, "label": labels[kind], "visual": {"stroke": "#1f2937", **({"marker_end": markers[kind], "data-marker-shape": markers[kind]} if kind in markers else {})}} for kind in kinds],
        "data": [{"target_id": e["id"], "value": e["kind"], "unit": None, "evidence": synthetic_assertion(e["id"]+" categorical mechanism")} for e in ir["edges"]],
        "scale": {"type": "categorical", "domain": kinds, "range": ["arrow", "bar", "line", "arrow+label", "arrow+route"], "unit": None},
        "evidence": synthetic_assertion("categorical non-color mechanism legend")}]
    # Reviewed synthetic layout overrides demonstrate deterministic resolution of
    # collisions without deleting branches or the closing feedback edge.
    ir["layout"] = {
        "entity_boxes": {
            "outside": [30, 28, 1040, 130], "membrane": [30, 158, 1040, 34], "cytosol": [30, 192, 1040, 380],
            "ligand-out": [80, 70, 120, 54], "receptor-a": [460, 124, 62, 102],
            "ligand-in": [80, 240, 120, 54], "protein-b": [350, 250, 140, 54],
            "protein-c": [650, 240, 140, 54], "protein-d": [650, 400, 140, 54],
        },
        "routes": {
            "activation-a-b": [[491, 226], [491, 232], [420, 232], [420, 250]],
            "activation-a-c": [[522, 175], [600, 175], [600, 267], [650, 267]],
            "activation-b-d": [[420, 304], [420, 360], [690, 360], [690, 400]],
            "inhibition-d-b": [[720, 454], [720, 540], [320, 540], [320, 277], [350, 277]],
            "binding-b-c": [[490, 270], [650, 270]],
            "modification-b-c": [[490, 290], [650, 290]],
            "transport-ligand": [[140, 124], [140, 240]],
        },
        "edge_labels": {
            "activation-a-b": {"x": 390, "y": 215}, "activation-a-c": {"x": 610, "y": 210},
            "activation-b-d": {"x": 560, "y": 350}, "inhibition-d-b": {"x": 570, "y": 520},
            "binding-b-c": {"x": 570, "y": 256}, "modification-b-c": {"x": 570, "y": 318},
            "transport-ligand": {"x": 270, "y": 205},
        },
    }
    return ir


class RendererTests(unittest.TestCase):
    def test_minimal_end_to_end_and_determinism(self):
        with tempfile.TemporaryDirectory() as first, tempfile.TemporaryDirectory() as second:
            for output in (first, second):
                result = run(SCRIPT_DIR/"render_ir.py", EXAMPLE, "--output-dir", output)
                self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
                svg = Path(output)/"pathway.svg"
                self.assertEqual(run(SCRIPT_DIR/"validate_svg.py", svg, "--ir", EXAMPLE, "--expect-width", "800", "--expect-height", "500").returncode, 0)
                qa = json.loads((Path(output)/"design_qa.json").read_text(encoding="utf-8"))
                self.assertEqual(qa["status"], "pass", qa)
            self.assertEqual((Path(first)/"pathway.svg").read_bytes(), (Path(second)/"pathway.svg").read_bytes())
            root = ET.parse(Path(first)/"pathway.svg").getroot()
            self.assertIn("entity-receptor-a", {e.get("id") for e in root.iter()})
            self.assertTrue(any(e.get("data-marker-shape") == "arrow" for e in root.iter()))

    def test_all_mechanisms_branches_feedback_and_transport(self):
        ir = complex_ir()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"ir.json"
            path.write_text(json.dumps(ir), encoding="utf-8")
            result = run(SCRIPT_DIR/"render_ir.py", path, "--output-dir", Path(tmp)/"out")
            self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
            svg = Path(tmp)/"out"/"pathway.svg"
            self.assertEqual(run(SCRIPT_DIR/"validate_svg.py", svg, "--ir", path).returncode, 0)
            root = ET.parse(svg).getroot()
            ids = {e.get("id"): e for e in root.iter() if e.get("id")}
            self.assertEqual(ids["entity-receptor-a"].get("data-species"), "Synthetic species — not a real taxon")
            self.assertEqual(ids["edge-inhibition-d-b"].get("data-feedback-ids"), "feedback-bd")
            self.assertEqual(ids["edge-transport-ligand"].get("data-from-location"), "outside")
            self.assertIn("bar", ids["edge-inhibition-d-b"].get("data-non-color-cue"))

    def test_malformed_topology_blocks_render(self):
        ir = json.loads(EXAMPLE.read_text(encoding="utf-8"))
        ir["locations"] = [loc for loc in ir["locations"] if loc["entity_id"] != "receptor-a"]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"bad.json"
            path.write_text(json.dumps(ir), encoding="utf-8")
            result = run(SCRIPT_DIR/"render_ir.py", path, "--output-dir", Path(tmp)/"out")
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse((Path(tmp)/"out"/"pathway.svg").exists())

    def test_design_failure_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp)/"out"
            self.assertEqual(run(SCRIPT_DIR/"render_ir.py", EXAMPLE, "--output-dir", output).returncode, 0)
            svg = output/"pathway.svg"
            root = ET.parse(svg).getroot()
            text = next(e for e in root.iter() if e.tag.endswith("text"))
            text.set("font-size", "3")
            text.set("data-font-size", "3")
            ET.ElementTree(root).write(svg, encoding="utf-8", xml_declaration=True)
            result = run(SCRIPT_DIR/"design_qa.py", svg, "--ir", EXAMPLE, "--output", output/"failed_qa.json")
            self.assertEqual(result.returncode, 1)
            self.assertTrue(any(i["code"] == "legibility" for i in json.loads((output/"failed_qa.json").read_text())["issues"]))

    def test_real_export_or_honest_unavailable(self):
        discovered = render_ir.discover_renderers()
        available = any(name in discovered for name in ("cairosvg", "inkscape", "rsvg-convert"))
        with tempfile.TemporaryDirectory() as tmp:
            result = run(SCRIPT_DIR/"render_ir.py", EXAMPLE, "--output-dir", tmp, "--export", "png", "--export", "pdf", "--png-width", "800", "--png-height", "500")
            png, pdf = Path(tmp)/"pathway.png", Path(tmp)/"pathway.pdf"
            checks = json.loads((Path(tmp)/"export_checks.json").read_text(encoding="utf-8"))
            if available:
                self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
                self.assertTrue(png.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))
                self.assertTrue(pdf.read_bytes().startswith(b"%PDF-"))
                self.assertEqual(run(SCRIPT_DIR/"validate_svg.py", Path(tmp)/"pathway.svg", "--ir", EXAMPLE, "--png", png, "--pdf", pdf, "--png-size", "800x500").returncode, 0)
            else:
                self.assertEqual(result.returncode, 2)
                self.assertFalse(png.exists())
                self.assertFalse(pdf.exists())
                self.assertTrue(all(e["status"] == "unavailable" for e in checks["exports"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
