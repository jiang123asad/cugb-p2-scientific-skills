#!/usr/bin/env python3
"""Standard-library tests for expected-value-checked local SVG editing only."""

from __future__ import annotations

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
SCRIPTS = ROOT / "scripts"

# Independent synthetic fixture: no bundled example, export helper, external
# renderer, real biological claim, or external project content is required.
SVG = """<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="40" height="20" viewBox="0 0 40 20">
  <g id="entity-demo" data-kind="protein" data-label="Old label">
    <rect id="shape" x="1" y="1" width="10" height="10" fill="#ff0000" stroke="#111111" stroke-width="2"/>
    <text id="label" x="1" y="18">Old label</text>
    <text id="unrelated" x="20" y="18">Keep this text</text>
  </g>
</svg>
"""


def operation(ident, field, expected, value, reason="Synthetic test edit"):
    return {
        "id": ident,
        "field": field,
        "expected": expected,
        "value": value,
        "reason": reason,
    }


class EditSvgTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="synthetic-edit-tests-")
        self.directory = Path(self.temporary.name)
        self.source = self.directory / "source.svg"
        self.source.write_text(SVG, encoding="utf-8")
        self.original_hash = hashlib.sha256(self.source.read_bytes()).hexdigest()

    def tearDown(self):
        self.temporary.cleanup()

    def run_plan(self, operations, source=None):
        plan = self.directory / "plan.json"
        plan.write_text(json.dumps({"operations": operations}), encoding="utf-8")
        output = self.directory / "output"
        completed = subprocess.run(
            [
                sys.executable,
                str(SCRIPTS / "edit_svg.py"),
                str(plan),
                "--source",
                str(source or self.source),
                "--output",
                str(output),
            ],
            cwd=str(ROOT),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        return completed, output

    def test_label_edit_and_unrelated_id_text_preservation(self):
        completed, output = self.run_plan([operation("label", "text", "Old label", "New label")])
        self.assertEqual(completed.returncode, 0, completed.stderr)
        root = ET.parse(str(output / "edited.svg")).getroot()
        by_id = {element.get("id"): element for element in root.iter()}
        self.assertEqual(by_id["label"].text, "New label")
        self.assertEqual(by_id["unrelated"].text, "Keep this text")
        report = json.loads((output / "edit_report.json").read_text(encoding="utf-8"))
        self.assertEqual(report["status"], "success")
        self.assertEqual(report["operations"][0]["before"], "Old label")
        self.assertEqual(report["operations"][0]["after"], "New label")
        self.assertEqual(report["touched_ids"], ["label"])
        self.assertEqual(report["original_sha256"], self.original_hash)
        self.assertEqual(
            report["edited_sha256"], hashlib.sha256((output / "edited.svg").read_bytes()).hexdigest()
        )
        self.assertFalse(report["serialization"]["byte_preserving"])
        self.assertEqual(hashlib.sha256(self.source.read_bytes()).hexdigest(), self.original_hash)

    def test_style_and_data_attribute_edits(self):
        completed, output = self.run_plan(
            [
                operation("shape", "fill", "#ff0000", "#00ff00"),
                operation("shape", "stroke-width", "2", "4"),
                operation("shape", "data-kind", None, "synthetic-style"),
            ]
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        root = ET.parse(str(output / "edited.svg")).getroot()
        shape = next(element for element in root.iter() if element.get("id") == "shape")
        self.assertEqual(shape.get("fill"), "#00ff00")
        self.assertEqual(shape.get("stroke-width"), "4")
        self.assertEqual(shape.get("data-kind"), "synthetic-style")
        report = json.loads((output / "edit_report.json").read_text(encoding="utf-8"))
        self.assertEqual([item["before"] for item in report["operations"]], ["#ff0000", "2", None])

    def test_stale_expected_fails_without_successful_svg(self):
        first, output = self.run_plan([operation("label", "text", "Old label", "First edit")])
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertTrue((output / "edited.svg").exists())
        completed, output = self.run_plan([operation("label", "text", "Stale", "New label")])
        self.assertNotEqual(completed.returncode, 0)
        self.assertFalse((output / "edited.svg").exists())
        report = json.loads((output / "edit_report.json").read_text(encoding="utf-8"))
        self.assertEqual(report["status"], "failed")
        self.assertIn("stale expected", report["errors"][0])

    def test_unknown_id_fails(self):
        completed, output = self.run_plan([operation("does-not-exist", "text", "x", "y")])
        self.assertNotEqual(completed.returncode, 0)
        self.assertFalse((output / "edited.svg").exists())
        self.assertIn("unknown SVG id", completed.stderr)

    def test_duplicate_source_id_fails(self):
        duplicate = self.directory / "duplicate.svg"
        duplicate.write_text(
            '<svg xmlns="http://www.w3.org/2000/svg"><g id="same"/><text id="same">x</text></svg>',
            encoding="utf-8",
        )
        completed, output = self.run_plan([operation("same", "text", "x", "y")], source=duplicate)
        self.assertNotEqual(completed.returncode, 0)
        self.assertFalse((output / "edited.svg").exists())
        self.assertIn("duplicate SVG id", completed.stderr)

    def test_dangerous_attributes_fail(self):
        for field in ("onload", "onclick", "href", "xlink:href"):
            with self.subTest(field=field):
                completed, output = self.run_plan([operation("shape", field, None, "javascript:alert(1)")])
                self.assertNotEqual(completed.returncode, 0)
                self.assertFalse((output / "edited.svg").exists())
                self.assertIn("not allowed", completed.stderr)


if __name__ == "__main__":
    unittest.main()
