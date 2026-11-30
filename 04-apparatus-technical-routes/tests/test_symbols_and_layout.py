#!/usr/bin/env python3
"""Synthetic-only tests for the symbol inliner and layout audit (apparatus)."""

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
            '<use href="#sym-pump" x="20" y="20" width="80" height="80"/></svg>',
            encoding="utf-8",
        )

    def tearDown(self):
        self.temp.cleanup()

    def test_inlines_used_symbol_and_is_idempotent(self):
        completed = run([INLINER, "--svg", self.target, "--library", LIBRARY, "--output", self.output])
        self.assertEqual(0, completed.returncode, completed.stderr)
        self.assertEqual(["sym-pump"], symbol_ids(self.output))
        again = run([INLINER, "--svg", self.output, "--library", LIBRARY, "--output", self.output])
        self.assertEqual(0, again.returncode, again.stderr)
        self.assertEqual(["sym-pump"], symbol_ids(self.output))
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

    def test_reversed_flow_fails(self):
        data = json.loads(EXAMPLE_IR.read_text(encoding="utf-8"))
        flow = data["flows"][0]
        flow["from"], flow["to"] = flow["to"], flow["from"]
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "ir.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            completed = self.run_audit(EXAMPLE_SVG, path)
        self.assertNotEqual(0, completed.returncode)

    def test_connection_endpoint_far_fails(self):
        svg = EXAMPLE_SVG.read_text(encoding="utf-8").replace(
            'x1="330" y1="340" x2="650" y2="340"', 'x1="330" y1="340" x2="980" y2="340"', 1
        )
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "connection.svg"
            path.write_text(svg, encoding="utf-8")
            completed = self.run_audit(path, EXAMPLE_IR)
        self.assertNotEqual(0, completed.returncode)
    def test_unit_symbol_ports_and_strokes_fit_view_box(self):
        root = ET.parse(LIBRARY).getroot()
        symbol = next(element for element in root.iter() if element.get("id") == "sym-unit")
        view_box = [float(value) for value in symbol.get("viewBox").split()]
        for line in (element for element in symbol if element.tag.endswith("line")):
            half_stroke = float(line.get("stroke-width", "1")) / 2
            self.assertGreaterEqual(min(float(line.get("x1")), float(line.get("x2"))) - half_stroke, view_box[0])
            self.assertLessEqual(max(float(line.get("x1")), float(line.get("x2"))) + half_stroke, view_box[0] + view_box[2])
            self.assertGreaterEqual(min(float(line.get("y1")), float(line.get("y2"))) - half_stroke, view_box[1])
            self.assertLessEqual(max(float(line.get("y1")), float(line.get("y2"))) + half_stroke, view_box[1] + view_box[3])


if __name__ == "__main__":
    unittest.main()
