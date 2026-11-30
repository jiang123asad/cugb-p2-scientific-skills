#!/usr/bin/env python3
"""Synthetic-only tests for the symbol inliner and layout audit (pathway)."""

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[1]
INLINER = SKILL_ROOT / "scripts" / "inline_symbols.py"
AUDIT = SKILL_ROOT / "scripts" / "audit_layout.py"
LIBRARY = SKILL_ROOT / "assets" / "symbols.svg"
EXAMPLE_IR = SKILL_ROOT / "examples" / "synthetic_minimal.json"
EXAMPLE_SVG = SKILL_ROOT / "examples" / "synthetic_minimal.svg"


def run(command):
    return subprocess.run([sys.executable, *map(str, command)], capture_output=True, text=True)


def symbol_ids(path):
    root = ET.parse(path).getroot()
    return [element.get("id") for element in root.iter() if element.tag.endswith("symbol")]


class SymbolInlinerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="synthetic-symbols-")
        self.root = Path(self.temp.name)
        self.target = self.root / "in.svg"
        self.output = self.root / "out.svg"
        self.target.write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" width="400" height="300" viewBox="0 0 400 300">'
            '<use href="#sym-protein" x="20" y="20" width="80" height="80"/></svg>',
            encoding="utf-8",
        )

    def tearDown(self):
        self.temp.cleanup()

    def test_inlines_used_symbol_and_is_idempotent(self):
        completed = run([INLINER, "--svg", self.target, "--library", LIBRARY, "--output", self.output])
        self.assertEqual(0, completed.returncode, completed.stderr)
        self.assertEqual(["sym-protein"], symbol_ids(self.output))
        again = run([INLINER, "--svg", self.output, "--library", LIBRARY, "--output", self.output])
        self.assertEqual(0, again.returncode, again.stderr)
        self.assertEqual(["sym-protein"], symbol_ids(self.output))
        self.assertEqual([], list(self.root.glob("out.svg.*.tmp")))

    def test_missing_symbol_fails(self):
        self.target.write_text(
            '<svg xmlns="http://www.w3.org/2000/svg"><use href="#sym-missing"/></svg>',
            encoding="utf-8",
        )
        completed = run([INLINER, "--svg", self.target, "--library", LIBRARY, "--output", self.output])
        self.assertNotEqual(0, completed.returncode)

    def test_external_href_fails(self):
        self.target.write_text(
            '<svg xmlns="http://www.w3.org/2000/svg"><use href="https://example.com/x.svg#a"/></svg>',
            encoding="utf-8",
        )
        completed = run([INLINER, "--svg", self.target, "--library", LIBRARY, "--output", self.output])
        self.assertNotEqual(0, completed.returncode)

    def test_check_only_does_not_write(self):
        completed = run([INLINER, "--svg", self.target, "--library", LIBRARY, "--check-only"])
        self.assertEqual(0, completed.returncode, completed.stderr)
        self.assertFalse(self.output.exists())


class LayoutAuditTests(unittest.TestCase):
    def run_audit(self, svg=EXAMPLE_SVG, ir=EXAMPLE_IR, *extra):
        return run([AUDIT, "--svg", svg, "--ir", ir, *extra])

    def test_synthetic_example_passes(self):
        completed = self.run_audit()
        self.assertEqual(0, completed.returncode, completed.stderr)

    def test_wrong_membrane_location_fails(self):
        data = json.loads(EXAMPLE_IR.read_text(encoding="utf-8"))
        data["locations"][0]["location_id"] = "cytosol"
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "ir.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            completed = self.run_audit(EXAMPLE_SVG, path)
        self.assertNotEqual(0, completed.returncode)

    def test_reversed_edge_fails(self):
        svg = EXAMPLE_SVG.read_text(encoding="utf-8").replace(
            "M 215 185 L 545 285", "M 545 285 L 215 185"
        )
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "edge.svg"
            path.write_text(svg, encoding="utf-8")
            completed = self.run_audit(path, EXAMPLE_IR)
        self.assertNotEqual(0, completed.returncode)
    def test_reversed_undirected_edge_passes(self):
        svg = EXAMPLE_SVG.read_text(encoding="utf-8").replace(
            "M 215 185 L 545 285", "M 545 285 L 215 185"
        )
        data = json.loads(EXAMPLE_IR.read_text(encoding="utf-8"))
        data["edges"][0].update({"kind": "binding", "directed": False, "direction": "undirected"})
        with tempfile.TemporaryDirectory() as td:
            svg_path = Path(td) / "undirected.svg"
            ir_path = Path(td) / "undirected.json"
            svg_path.write_text(svg, encoding="utf-8")
            ir_path.write_text(json.dumps(data), encoding="utf-8")
            completed = self.run_audit(svg_path, ir_path)
        self.assertEqual(0, completed.returncode, completed.stderr)

    def test_fake_data_bbox_does_not_hide_visible_geometry_error(self):
        svg = EXAMPLE_SVG.read_text(encoding="utf-8")
        svg = svg.replace(
            '<g id="entity-protein-b" data-kind="protein"',
            '<g id="entity-protein-b" data-bbox="545 240 90 90" data-kind="protein"',
        ).replace('cx="590" cy="285" r="45"', 'cx="590" cy="500" r="45"')
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "fake-bbox.svg"
            path.write_text(svg, encoding="utf-8")
            completed = self.run_audit(path, EXAMPLE_IR)
        self.assertNotEqual(0, completed.returncode)
        self.assertIn("entity_outside_location", completed.stderr)

    def test_declared_bbox_uses_group_transform(self):
        spec = importlib.util.spec_from_file_location("synthetic_layout_audit", AUDIT)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        root = ET.fromstring(
            '<svg xmlns="http://www.w3.org/2000/svg">'
            '<g id="entity-transformed" transform="translate(100 50)" data-bbox="0 0 10 10">'
            '<rect x="0" y="0" width="10" height="10"/></g></svg>'
        )
        geometry = module.SvgGeometry(root)
        self.assertEqual((100.0, 50.0, 110.0, 60.0), geometry.bbox(geometry.groups["entity-transformed"]))

    def test_unsupported_curve_warns_and_skips_endpoint_assertion(self):
        svg = EXAMPLE_SVG.read_text(encoding="utf-8").replace(
            "M 215 185 L 545 285", "M 215 185 C 300 200 450 250 545 285"
        )
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "curve.svg"
            path.write_text(svg, encoding="utf-8")
            completed = self.run_audit(path, EXAMPLE_IR)
        self.assertEqual(0, completed.returncode, completed.stderr)
        self.assertIn("unsupported path command", completed.stderr)
        self.assertNotIn("ERROR: edge_", completed.stderr)


if __name__ == "__main__":
    unittest.main()
