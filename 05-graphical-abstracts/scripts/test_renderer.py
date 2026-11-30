#!/usr/bin/env python3
"""Synthetic graphical-abstract end-to-end, design-failure, and export tests."""
from __future__ import annotations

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


class RendererTests(unittest.TestCase):
    def test_one_page_deterministic_end_to_end(self):
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            for output in (a, b):
                result = run(SCRIPT_DIR/"render_ir.py", EXAMPLE, "--output-dir", output)
                self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
                svg = Path(output)/"graphical_abstract.svg"
                self.assertEqual(run(SCRIPT_DIR/"validate_svg.py", svg, "--ir", EXAMPLE, "--expect-width", "1200", "--expect-height", "675").returncode, 0)
                self.assertEqual(json.loads((Path(output)/"design_qa.json").read_text())["status"], "pass")
            self.assertEqual((Path(a)/"graphical_abstract.svg").read_bytes(), (Path(b)/"graphical_abstract.svg").read_bytes())

    def test_reading_order_dominance_claims_and_encoding_separation(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = run(SCRIPT_DIR/"render_ir.py", EXAMPLE, "--output-dir", tmp)
            self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
            root = ET.parse(Path(tmp)/"graphical_abstract.svg").getroot()
            ids = {e.get("id"): e for e in root.iter() if e.get("id")}
            self.assertEqual(root.get("data-page-count"), "1")
            self.assertEqual(ids["claim-CL_RESULT"].get("data-evidence-ids"), "EV_RESULT")
            self.assertEqual(ids["visual-V_RESULT"].get("data-encoding"), "quantitative")
            self.assertEqual(ids["visual-V_QUESTION"].get("data-encoding"), "schematic")
            self.assertIn("SCHEMATIC", "".join(ids["visual-V_QUESTION"].itertext()))
            self.assertIn("2 synthetic-unit", " ".join(ids["data-mapping-000"].itertext()))
            report = json.loads((Path(tmp)/"design_qa.json").read_text())
            dominance = next(c for c in report["checks"] if c["check"] == "dominant-result-panel")
            self.assertGreater(max(dominance["result_areas"]), max(dominance["other_areas"]))

    def test_malformed_reading_order_blocks_render(self):
        ir = json.loads(EXAMPLE.read_text(encoding="utf-8"))
        ir["reading_order"][0], ir["reading_order"][1] = ir["reading_order"][1], ir["reading_order"][0]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"bad.json"
            path.write_text(json.dumps(ir), encoding="utf-8")
            result = run(SCRIPT_DIR/"render_ir.py", path, "--output-dir", Path(tmp)/"out")
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse((Path(tmp)/"out"/"graphical_abstract.svg").exists())

    def test_schematic_quantitative_confusion_blocks_render(self):
        ir = json.loads(EXAMPLE.read_text(encoding="utf-8"))
        mapping = dict(ir["data_mappings"][0])
        mapping["element_id"] = "V_QUESTION"
        mapping["evidence_id"] = "EV_QUESTION"
        ir["data_mappings"].append(mapping)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"bad_encoding.json"
            path.write_text(json.dumps(ir), encoding="utf-8")
            result = run(SCRIPT_DIR/"render_ir.py", path, "--output-dir", Path(tmp)/"out")
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse((Path(tmp)/"out"/"graphical_abstract.svg").exists())

    def test_design_legibility_and_unit_mismatch_fail(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp)/"out"
            self.assertEqual(run(SCRIPT_DIR/"render_ir.py", EXAMPLE, "--output-dir", output).returncode, 0)
            svg = output/"graphical_abstract.svg"
            root = ET.parse(svg).getroot()
            text = next(e for e in root.iter() if e.tag.endswith("text"))
            text.set("font-size", "2")
            text.set("data-font-size", "2")
            ET.ElementTree(root).write(svg, encoding="utf-8", xml_declaration=True)
            self.assertEqual(run(SCRIPT_DIR/"design_qa.py", svg, "--ir", EXAMPLE).returncode, 1)
            # Restore, then change only the IR unit: the IR validator permits it,
            # but design QA must reject the evidence/mapping inconsistency.
            self.assertEqual(run(SCRIPT_DIR/"render_ir.py", EXAMPLE, "--output-dir", output).returncode, 0)
            ir = json.loads(EXAMPLE.read_text(encoding="utf-8"))
            ir["data_mappings"][0]["unit"] = "different-synthetic-unit"
            changed = Path(tmp)/"unit_mismatch.json"
            changed.write_text(json.dumps(ir), encoding="utf-8")
            result = run(SCRIPT_DIR/"design_qa.py", output/"graphical_abstract.svg", "--ir", changed)
            self.assertEqual(result.returncode, 1)
            self.assertIn("legend-data", result.stdout)

    def test_real_export_or_honest_unavailable(self):
        discovered = render_ir.discover_renderers()
        available = any(name in discovered for name in ("cairosvg", "inkscape", "rsvg-convert"))
        with tempfile.TemporaryDirectory() as tmp:
            result = run(SCRIPT_DIR/"render_ir.py", EXAMPLE, "--output-dir", tmp, "--export", "png", "--export", "pdf", "--png-width", "1200", "--png-height", "675")
            png, pdf = Path(tmp)/"graphical_abstract.png", Path(tmp)/"graphical_abstract.pdf"
            checks = json.loads((Path(tmp)/"export_checks.json").read_text())
            if available:
                self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
                self.assertTrue(png.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))
                self.assertTrue(pdf.read_bytes().startswith(b"%PDF-"))
                self.assertEqual(run(SCRIPT_DIR/"validate_svg.py", Path(tmp)/"graphical_abstract.svg", "--ir", EXAMPLE, "--png", png, "--pdf", pdf, "--png-size", "1200x675").returncode, 0)
            else:
                self.assertEqual(result.returncode, 2)
                self.assertFalse(png.exists())
                self.assertFalse(pdf.exists())
                self.assertTrue(all(e["status"] == "unavailable" for e in checks["exports"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
