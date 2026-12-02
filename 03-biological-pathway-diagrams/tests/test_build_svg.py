#!/usr/bin/env python3
"""Synthetic tests for the IR-to-editable-SVG compiler only."""

from __future__ import annotations

import copy
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "build_svg.py"
SVG_NS = "http://www.w3.org/2000/svg"
NS = {"s": SVG_NS}


def evidence(locator: str) -> list[dict]:
    return [{"source_id": "src-synthetic", "locator": locator}]


def base_ir() -> dict:
    return json.loads((ROOT / "examples" / "synthetic_minimal.json").read_text(encoding="utf-8"))


def branch_ir() -> dict:
    ir = base_ir()
    ir["entities"].append({
        "id": "protein-c", "label": "SYNTH_PROTEIN_C", "kind": "protein",
        "names": [{
            "value": "SYNTH_PROTEIN_C", "name_type": "preferred",
            "evidence": evidence("Synthetic statement S4: fictional protein C name."),
        }],
        "species": [{
            "name": "Synthetic species — not a real taxon", "taxon_id": None,
            "evidence": evidence("Synthetic statement S4: fictional species."),
        }],
        "identifiers": [],
        "evidence": evidence("Synthetic statement S4: fictional protein C exists."),
    })
    ir["locations"].append({
        "id": "location-protein-c", "entity_id": "protein-c", "location_id": "cytosol",
        "relation": "within", "evidence": evidence("Synthetic statement S4: protein C is cytosolic."),
    })
    ir["edges"].extend([
        {
            "id": "activation-b-c", "kind": "activation", "source": "protein-b", "target": "protein-c",
            "directed": True, "direction": "source_to_target",
            "evidence": evidence("Synthetic statement S5: B activates C."),
        },
        {
            "id": "inhibition-r-c", "kind": "inhibition", "source": "receptor-a", "target": "protein-c",
            "directed": True, "direction": "source_to_target",
            "evidence": evidence("Synthetic statement S6: receptor A inhibits C."),
        },
        {
            "id": "inhibition-c-r", "kind": "inhibition", "source": "protein-c", "target": "receptor-a",
            "directed": True, "direction": "source_to_target",
            "evidence": evidence("Synthetic statement S7: C inhibits receptor A."),
        },
    ])
    ir["topology"]["branches"] = [{
        "id": "branch-receptor", "origin_entity_id": "receptor-a",
        "edge_ids": ["activation-a-b", "inhibition-r-c"],
        "evidence": evidence("Synthetic statement S8: receptor A has two outgoing edges."),
    }]
    ir["topology"]["feedback_loops"] = [{
        "id": "loop-a-b-c-r", "edge_ids": ["activation-a-b", "activation-b-c", "inhibition-c-r"],
        "sense": "undetermined",
        "evidence": evidence("Synthetic statement S9: the three edges form a closed loop."),
    }]
    ir["visual_mappings"].append({
        "id": "map-branch", "target_type": "edge",
        "target_ids": ["activation-b-c", "inhibition-r-c", "inhibition-c-r"],
        "channel": "marker", "legend_title": "Synthetic branch semantics",
        "legend_items": [
            {"id": "legend-branch-activation", "value": "activation", "label": "Synthetic activation",
             "visual": {"marker_end": "arrow", "data-marker-shape": "arrow", "stroke": "#047857"}},
            {"id": "legend-branch-inhibition", "value": "inhibition", "label": "Synthetic inhibition",
             "visual": {"marker_end": "bar", "data-marker-shape": "bar", "stroke": "#b91c1c"}},
        ],
        "data": [
            {"target_id": "activation-b-c", "value": "activation", "unit": None,
             "evidence": evidence("Synthetic statement S5: activation.")},
            {"target_id": "inhibition-r-c", "value": "inhibition", "unit": None,
             "evidence": evidence("Synthetic statement S6: inhibition.")},
            {"target_id": "inhibition-c-r", "value": "inhibition", "unit": None,
             "evidence": evidence("Synthetic statement S7: inhibition.")},
        ],
        "scale": {"type": "categorical", "domain": ["activation", "inhibition"], "range": ["arrow", "bar"], "unit": None},
        "evidence": evidence("Synthetic statement S10: marker grammar."),
    })
    return ir


class BuildSvgTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="synthetic-build-svg-")
        self.root = Path(self.temporary.name)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def put_ir(self, ir: dict, name: str = "ir.json") -> Path:
        path = self.root / name
        path.write_text(json.dumps(ir, ensure_ascii=False), encoding="utf-8")
        return path

    def build(self, ir: dict, name: str = "figure", extra: list[str] | None = None) -> tuple[subprocess.CompletedProcess, Path, Path]:
        source = self.put_ir(ir, name + ".json")
        output = self.root / (name + ".svg")
        report = self.root / (name + ".layout.json")
        command = [sys.executable, str(SCRIPT), str(source), "--output", str(output), "--report", str(report)]
        if extra:
            command.extend(extra)
        completed = subprocess.run(
            command, cwd=str(ROOT), text=True, encoding="utf-8", errors="replace",
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
        )
        return completed, output, report

    def test_linear_generation_is_deterministic_and_self_validating(self) -> None:
        first, output, report = self.build(base_ir(), "linear")
        self.assertEqual(first.returncode, 0, first.stderr)
        data = output.read_bytes()
        report_data = json.loads(report.read_text(encoding="utf-8"))
        self.assertEqual(report_data["status"], "success")
        self.assertEqual(report_data["sha256"], hashlib.sha256(data).hexdigest())
        self.assertIn("strict IR and SVG/IR checks passed", report_data["self_validation"])
        root = ET.fromstring(data)
        ids = {element.get("id") for element in root.iter() if element.get("id")}
        for group in (
            "layer-compartments", "layer-membranes", "layer-edges",
            "layer-entities", "layer-labels", "layer-legend",
        ):
            self.assertIn(group, ids)
        self.assertTrue(any(element.get("data-role") == "background" for element in root.iter()))
        second, second_output, _ = self.build(base_ir(), "linear", ["--force"])
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(second_output.read_bytes(), data)
        self.assertEqual(ids, {element.get("id") for element in ET.fromstring(second_output.read_bytes()).iter() if element.get("id")})

    def test_branch_feedback_and_membrane_are_rendered(self) -> None:
        completed, output, _ = self.build(branch_ir(), "branch")
        self.assertEqual(completed.returncode, 0, completed.stderr)
        root = ET.fromstring(output.read_bytes())
        by_id = {element.get("id"): element for element in root.iter() if element.get("id")}
        self.assertIn("entity-protein-c", by_id)
        self.assertIn("edge-activation-b-c", by_id)
        self.assertIn("edge-inhibition-r-c", by_id)
        self.assertIn("edge-inhibition-c-r", by_id)
        self.assertIn("legend-item-legend-branch-inhibition", by_id)
        inhibition_marker = [
            marker for marker in root.iter(f"{{{SVG_NS}}}marker")
            if marker.get("data-marker-shape") == "bar"
        ]
        self.assertTrue(inhibition_marker)
        feedback_path = by_id["edge-inhibition-c-r"].find(".//s:path", NS)
        self.assertIsNotNone(feedback_path)
        self.assertIn("C ", feedback_path.get("d", ""))
        # A branch/loop is displayed, but the compiler must not invent a sign.
        self.assertNotIn("positive", " ".join(
            element.get("data-label", "") for element in root.iter()
        ).lower())

    def test_entity_and_edge_data_mappings_drive_visual_attributes(self) -> None:
        ir = base_ir()
        ir["visual_mappings"].extend([
            {
                "id": "map-receptor-fill", "target_type": "entity", "target_ids": ["receptor-a"],
                "channel": "fill", "legend_title": "Synthetic receptor state",
                "legend_items": [
                    {"id": "legend-receptor-high", "value": "high", "label": "Synthetic high state",
                     "visual": {"fill": "#fde68a", "stroke": "#b45309"}},
                ],
                "data": [{"target_id": "receptor-a", "value": "high", "unit": None,
                          "evidence": evidence("Synthetic statement S11: high state.")}],
                "scale": {"type": "categorical", "domain": ["high"], "range": ["#fde68a"], "unit": None},
                "evidence": evidence("Synthetic statement S12: fill encoding."),
            },
            {
                "id": "map-edge-width", "target_type": "edge", "target_ids": ["activation-a-b"],
                "channel": "stroke_width", "legend_title": "Synthetic edge strength",
                "legend_items": [
                    {"id": "legend-width-half", "value": 0.5, "label": "Synthetic width 0.5",
                     "visual": {"stroke-width": 2.5, "stroke": "#047857"}},
                ],
                "data": [{"target_id": "activation-a-b", "value": 0.5, "unit": "unitless",
                          "evidence": evidence("Synthetic statement S13: width datum.")}],
                "scale": {"type": "linear", "domain": [0, 1], "range": [1, 4], "unit": "unitless"},
                "evidence": evidence("Synthetic statement S14: width encoding."),
            },
        ])
        completed, output, _ = self.build(ir, "mapped")
        self.assertEqual(completed.returncode, 0, completed.stderr)
        root = ET.fromstring(output.read_bytes())
        by_id = {element.get("id"): element for element in root.iter() if element.get("id")}
        receptor = by_id["entity-receptor-a"]
        self.assertIn("map-receptor-fill", receptor.get("data-encoding-ids", "").split())
        self.assertTrue(any(
            child.get("fill") == "#fde68a" for child in receptor.iter()
            if child.tag == f"{{{SVG_NS}}}rect"
        ))
        edge_path = by_id["edge-activation-a-b"].find(".//s:path", NS)
        self.assertIsNotNone(edge_path)
        self.assertEqual(float(edge_path.get("stroke-width")), 2.5)
        self.assertIn("map-edge-width", by_id["edge-activation-a-b"].get("data-encoding-ids", "").split())

    def test_exact_canvas_literals_are_preserved(self) -> None:
        completed, output, _ = self.build(
            base_ir(), "physical", ["--width", "20cm", "--height", "12cm"]
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        root = ET.fromstring(output.read_bytes())
        self.assertEqual(root.get("width"), "20cm")
        self.assertEqual(root.get("height"), "12cm")
        background = next(element for element in root.iter() if element.get("data-role") == "background")
        self.assertEqual(float(background.get("width")), 800.0)
        self.assertEqual(float(background.get("height")), 500.0)

    def test_invalid_ir_fails_without_output(self) -> None:
        ir = base_ir()
        ir["sources"] = []
        completed, output, report = self.build(ir, "invalid")
        self.assertNotEqual(completed.returncode, 0)
        self.assertFalse(output.exists())
        self.assertFalse(report.exists())
        self.assertIn("strict IR validation failed", completed.stderr)

    def test_existing_output_requires_force(self) -> None:
        completed, output, _ = self.build(base_ir(), "occupied")
        self.assertEqual(completed.returncode, 0, completed.stderr)
        original = output.read_bytes()
        completed, output, _ = self.build(base_ir(), "occupied")
        self.assertEqual(completed.returncode, 2)
        self.assertIn("--force", completed.stderr)
        self.assertEqual(output.read_bytes(), original)


if __name__ == "__main__":
    unittest.main(verbosity=2)
