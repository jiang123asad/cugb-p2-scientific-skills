#!/usr/bin/env python3
"""Synthetic branch/feedback/multi-compartment validation for baseline rules."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
SVG_NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG_NS)


def ev(locator: str) -> list[dict]:
    return [{"source_id": "src-synthetic", "locator": locator}]


def branched_ir() -> dict:
    ir = json.loads((ROOT / "examples" / "synthetic_minimal.json").read_text(encoding="utf-8"))
    ir["entities"].append({
        "id": "protein-c", "label": "SYNTH_PROTEIN_C", "kind": "protein",
        "names": [{"value": "SYNTH_PROTEIN_C", "name_type": "preferred", "evidence": ev("Synthetic statement S4: protein C name.")}],
        "species": [{"name": "Synthetic species — not a real taxon", "taxon_id": None, "evidence": ev("Synthetic statement S4: fictional species.")}],
        "identifiers": [], "evidence": ev("Synthetic statement S4: protein C exists."),
    })
    ir["locations"].append({
        "id": "location-protein-c", "entity_id": "protein-c", "location_id": "cytosol",
        "relation": "within", "evidence": ev("Synthetic statement S4: protein C is cytosolic."),
    })
    ir["edges"].extend([
        {"id": "activation-b-c", "kind": "activation", "source": "protein-b", "target": "protein-c", "directed": True, "direction": "source_to_target", "evidence": ev("Synthetic statement S5: B activates C.")},
        {"id": "inhibition-r-c", "kind": "inhibition", "source": "receptor-a", "target": "protein-c", "directed": True, "direction": "source_to_target", "evidence": ev("Synthetic statement S6: receptor A inhibits C.")},
        {"id": "inhibition-c-r", "kind": "inhibition", "source": "protein-c", "target": "receptor-a", "directed": True, "direction": "source_to_target", "evidence": ev("Synthetic statement S7: C inhibits receptor A.")},
    ])
    ir["topology"]["branches"] = [{
        "id": "branch-receptor", "origin_entity_id": "receptor-a",
        "edge_ids": ["activation-a-b", "inhibition-r-c"], "evidence": ev("Synthetic statement S8: receptor A diverges."),
    }]
    ir["topology"]["feedback_loops"] = [{
        "id": "loop-a-b-c-r", "edge_ids": ["activation-a-b", "activation-b-c", "inhibition-c-r"],
        "sense": "undetermined", "evidence": ev("Synthetic statement S9: three edges form a closed loop."),
    }]
    ir["visual_mappings"].append({
        "id": "map-branch", "target_type": "edge",
        "target_ids": ["activation-b-c", "inhibition-r-c", "inhibition-c-r"],
        "channel": "marker", "legend_title": "Synthetic branch semantics",
        "legend_items": [
            {"id": "legend-branch-activation", "value": "activation", "label": "Synthetic branch activation", "visual": {"marker_end": "arrow", "data-marker-shape": "arrow", "stroke": "#047857"}},
            {"id": "legend-branch-inhibition", "value": "inhibition", "label": "Synthetic branch inhibition", "visual": {"marker_end": "bar", "data-marker-shape": "bar", "stroke": "#B91C1C"}},
        ],
        "data": [
            {"target_id": "activation-b-c", "value": "activation", "unit": None, "evidence": ev("Synthetic statement S5: activation.")},
            {"target_id": "inhibition-r-c", "value": "inhibition", "unit": None, "evidence": ev("Synthetic statement S6: inhibition.")},
            {"target_id": "inhibition-c-r", "value": "inhibition", "unit": None, "evidence": ev("Synthetic statement S7: inhibition.")},
        ],
        "scale": {"type": "categorical", "domain": ["activation", "inhibition"], "range": ["arrow", "bar"], "unit": None},
        "evidence": ev("Synthetic statement S10: marker grammar."),
    })
    return ir


def branched_svg() -> bytes:
    tree = ET.parse(ROOT / "examples" / "synthetic_minimal.svg")
    root = tree.getroot()
    by_id = {element.get("id"): element for element in root.iter() if element.get("id")}
    defs = root.find(f"{{{SVG_NS}}}defs")
    if defs is None:
        defs = ET.Element(f"{{{SVG_NS}}}defs")
        root.insert(0, defs)
    for marker_id, shape, color in (
        ("synthetic-arrow", "arrow", "#047857"),
        ("synthetic-bar", "bar", "#B91C1C"),
    ):
        marker = ET.SubElement(defs, f"{{{SVG_NS}}}marker", {
            "id": marker_id, "viewBox": "0 0 10 10", "refX": "9", "refY": "5",
            "markerWidth": "8", "markerHeight": "8", "orient": "auto", "data-marker-shape": shape,
        })
        if shape == "arrow":
            ET.SubElement(marker, f"{{{SVG_NS}}}path", {"d": "M 0 0 L 10 5 L 0 10 z", "fill": color})
        else:
            ET.SubElement(marker, f"{{{SVG_NS}}}path", {"d": "M 8 0 L 8 10", "stroke": color, "stroke-width": "2"})
    entities = by_id["layer-entities"]
    group = ET.SubElement(entities, f"{{{SVG_NS}}}g", {
        "id": "entity-protein-c", "data-kind": "protein", "data-label": "SYNTH_PROTEIN_C",
        "data-source-ids": "src-synthetic",
    })
    ET.SubElement(group, f"{{{SVG_NS}}}rect", {"x": "420", "y": "340", "width": "160", "height": "50", "rx": "8"})
    ET.SubElement(group, f"{{{SVG_NS}}}text", {"x": "500", "y": "370"}).text = "SYNTH_PROTEIN_C"
    for edge_id, kind, marker in (
        ("activation-b-c", "activation", "synthetic-arrow"),
        ("inhibition-r-c", "inhibition", "synthetic-bar"),
        ("inhibition-c-r", "inhibition", "synthetic-bar"),
    ):
        edge = ET.SubElement(by_id["layer-edges"], f"{{{SVG_NS}}}g", {
            "id": f"edge-{edge_id}", "data-kind": kind, "data-source-ids": "src-synthetic",
            "data-encoding-ids": "map-branch",
        })
        ET.SubElement(edge, f"{{{SVG_NS}}}path", {
            "d": "M 420 320 L 500 340", "fill": "none", "stroke": "#334155", "marker-end": f"url(#{marker})",
        })
    for item_id, mapping_id, label in (
        ("legend-branch-activation", "map-branch", "Synthetic branch activation"),
        ("legend-branch-inhibition", "map-branch", "Synthetic branch inhibition"),
    ):
        item = ET.SubElement(by_id["layer-legend"], f"{{{SVG_NS}}}g", {
            "id": f"legend-item-{item_id}", "data-mapping-id": mapping_id, "data-source-ids": "src-synthetic",
        })
        ET.SubElement(item, f"{{{SVG_NS}}}line", {"x1": "620", "x2": "660", "y1": "420", "y2": "420"})
        ET.SubElement(item, f"{{{SVG_NS}}}text", {"x": "670", "y": "424"}).text = label
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


class TopologyValidationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="synthetic-03-topology-")
        self.root = Path(self.temporary.name)
        self.ir_path = self.root / "ir.json"
        self.svg_path = self.root / "pathway.svg"
        self.ir_path.write_text(json.dumps(branched_ir(), ensure_ascii=False), encoding="utf-8")
        self.svg_path.write_bytes(branched_svg())

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def validate_ir(self) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "validate_ir.py"), str(self.ir_path), "--strict"],
            cwd=str(ROOT), text=True, encoding="utf-8", errors="replace",
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
        )

    def validate_svg(self) -> subprocess.CompletedProcess:
        return subprocess.run([
            sys.executable, str(ROOT / "scripts" / "validate_svg.py"), str(self.svg_path),
            "--ir", str(self.ir_path), "--expect-width", "800", "--expect-height", "500",
        ], cwd=str(ROOT), text=True, encoding="utf-8", errors="replace", stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)

    def save_ir(self, ir: dict) -> None:
        self.ir_path.write_text(json.dumps(ir, ensure_ascii=False), encoding="utf-8")

    def test_branch_feedback_and_multi_compartment_svg_pass(self) -> None:
        first = self.validate_ir()
        self.assertEqual(first.returncode, 0, first.stderr)
        second = self.validate_svg()
        self.assertEqual(second.returncode, 0, second.stderr)

    def test_broken_feedback_order_is_rejected(self) -> None:
        ir = branched_ir()
        ir["topology"]["feedback_loops"][0]["edge_ids"] = ["activation-a-b", "inhibition-c-r", "activation-b-c"]
        self.save_ir(ir)
        completed = self.validate_ir()
        self.assertNotEqual(completed.returncode, 0)
        self.assertIn("feedback", completed.stderr.lower())

    def test_branch_without_two_origin_edges_is_rejected(self) -> None:
        ir = branched_ir()
        for edge in ir["edges"]:
            if edge["id"] == "inhibition-r-c":
                edge["source"] = "protein-b"
        self.save_ir(ir)
        completed = self.validate_ir()
        self.assertNotEqual(completed.returncode, 0)
        self.assertIn("branch", completed.stderr.lower())

    def test_receptor_without_evidenced_location_is_rejected(self) -> None:
        ir = branched_ir()
        ir["locations"] = [location for location in ir["locations"] if location["entity_id"] != "receptor-a"]
        self.save_ir(ir)
        completed = self.validate_ir()
        self.assertNotEqual(completed.returncode, 0)
        self.assertIn("receptor", completed.stderr.lower())

    def test_svg_direction_mismatch_is_rejected(self) -> None:
        tree = ET.parse(self.svg_path)
        for element in tree.getroot().iter():
            if element.get("id") == "edge-activation-b-c":
                for path in element.iter(f"{{{SVG_NS}}}path"):
                    path.attrib.pop("marker-end", None)
                    path.set("marker-start", "url(#synthetic-arrow)")
        tree.write(self.svg_path, encoding="utf-8", xml_declaration=True)
        completed = self.validate_svg()
        self.assertNotEqual(completed.returncode, 0)
        self.assertIn("marker-end", completed.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
