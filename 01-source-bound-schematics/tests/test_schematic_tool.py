#!/usr/bin/env python3
"""Synthetic regression tests; no official cases, answers, or scores are used."""
from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

SKILL_DIR = Path(__file__).resolve().parents[1]
TOOL_PATH = SKILL_DIR / "scripts" / "schematic_tool.py"
SPEC = importlib.util.spec_from_file_location("schematic_tool", TOOL_PATH)
tool = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(tool)


class SchematicToolTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="synthetic-schematic-test-")
        self.root = Path(self.temp.name)
        fixture = SKILL_DIR / "examples" / "synthetic"
        self.source = self.root / "source.txt"
        self.source.write_bytes((fixture / "source.txt").read_bytes())
        self.ir = json.loads((fixture / "ir.json").read_text(encoding="utf-8"))

    def tearDown(self):
        self.temp.cleanup()

    def write_ir(self, name="ir.json", value=None):
        path = self.root / name
        path.write_text(json.dumps(value if value is not None else self.ir, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return path

    def render(self, name="before", ir=None):
        ir_path = self.write_ir(f"{name}.json", ir)
        output = self.root / name
        tool.render(ir_path, output, "schematic", renderer="fallback")
        return ir_path, output

    def test_success_real_fallback_exports_and_determinism(self):
        ir_path, output = self.render()
        for suffix in ("svg", "png", "pdf"):
            self.assertTrue((output / f"schematic.{suffix}").is_file())
        audit = json.loads((output / "export_audit.json").read_text(encoding="utf-8"))
        design = json.loads((output / "design_audit.json").read_text(encoding="utf-8"))
        self.assertEqual("pass_with_limits", audit["status"])
        self.assertEqual("pass", design["status"], design["issues"])
        self.assertTrue(design["deterministic_rerender"])
        first = (output / "schematic.svg").read_bytes()
        tool.render(ir_path, self.root / "second", "schematic", renderer="fallback")
        self.assertEqual(hashlib.sha256(first).hexdigest(), hashlib.sha256((self.root / "second" / "schematic.svg").read_bytes()).hexdigest())
        report = tool.verify_rerender(ir_path, output / "schematic.svg", self.root / "rerender.json")
        self.assertTrue(report["byte_identical"])

    def test_audit_result_contract_and_missing_field(self):
        _, output = self.render()
        case_path = SKILL_DIR / "examples" / "synthetic" / "case.json"
        result = {
            "case_id": "synthetic-minimal",
            "status": "complete",
            "editable_source": "schematic.svg",
            "png_export": "schematic.png",
            "pdf_export": "schematic.pdf",
            "source_change_export_records": {"audit_path": "export_audit.json"},
            "uncertainties": [],
            "failures": [],
        }
        result_path = self.root / "result.json"
        result_path.write_text(json.dumps(result), encoding="utf-8")
        tool.audit_result(case_path, result_path, output)
        del result["pdf_export"]
        result_path.write_text(json.dumps(result), encoding="utf-8")
        with self.assertRaises(tool.ToolError):
            tool.audit_result(case_path, result_path, output)

    def test_source_tampering_and_determinism_failure(self):
        ir_path, output = self.render()
        bad = copy.deepcopy(self.ir)
        bad["entities"][0]["source_refs"][0]["locator"]["quote"] = "not the source"
        bad_path = self.write_ir("bad.json", bad)
        with self.assertRaises(tool.ToolError):
            tool.validate_ir(bad, bad_path.parent)
        svg = output / "schematic.svg"
        svg.write_text(svg.read_text(encoding="utf-8").replace(">A</text>", ">changed</text>"), encoding="utf-8")
        with self.assertRaises(tool.ToolError):
            tool.verify_rerender(ir_path, svg)

    def test_overflow_collision_font_stroke_and_contrast_failures(self):
        overflow = copy.deepcopy(self.ir)
        overflow["entities"][1]["label"] = "A very long synthetic label that cannot fit"
        overflow["entities"][1]["layout"] = {"x": 48, "y": 126, "width": 40, "height": 30}
        overflow_path = self.write_ir("overflow.json", overflow)
        tool.render(overflow_path, self.root / "overflow", "schematic", renderer="fallback")
        report = tool.design_audit(overflow_path, self.root / "overflow" / "schematic.svg")
        self.assertIn("text_box_overflow", {item["code"] for item in report["issues"]})

        collision = copy.deepcopy(self.ir)
        collision["relations"] = []
        for index, entity in enumerate(collision["entities"]):
            entity["layout"] = {"x": 40 if index < 2 else 400, "y": 100, "width": 140, "height": 80}
        collision_path = self.write_ir("collision.json", collision)
        tool.render(collision_path, self.root / "collision", "schematic", renderer="fallback")
        report = tool.design_audit(collision_path, self.root / "collision" / "schematic.svg")
        self.assertIn("entity_collision", {item["code"] for item in report["issues"]})

        _, output = self.render("visual")
        svg_path = output / "schematic.svg"
        text = svg_path.read_text(encoding="utf-8")
        text = text.replace('font-size="14"', 'font-size="4"').replace('stroke-width="1.6"', 'stroke-width="0.1"').replace('fill="#102a43"', 'fill="#ffffff"')
        svg_path.write_text(text, encoding="utf-8")
        report = tool.design_audit(self.root / "visual.json", svg_path)
        codes = {item["code"] for item in report["issues"]}
        self.assertTrue({"minimum_font", "minimum_stroke", "text_contrast", "deterministic_rerender"}.issubset(codes), codes)

    def test_ambiguous_endpoint_and_connector_crossing_failures(self):
        crossing = copy.deepcopy(self.ir)
        extra = copy.deepcopy(crossing["entities"][2])
        extra["id"], extra["label"] = "E_D", "D"
        crossing["entities"].append(extra)
        positions = {"E_A": (40, 90), "E_B": (360, 300), "E_C": (40, 300), "E_D": (360, 90)}
        for entity in crossing["entities"]:
            x, y = positions[entity["id"]]
            entity["layout"] = {"x": x, "y": y, "width": 100, "height": 60}
        relation = next(item for item in crossing["relations"] if item["id"] == "R_CAUSE")
        crossing["relations"] = [relation]
        reverse = copy.deepcopy(relation)
        reverse.update({"id": "R_CROSS", "from": "E_C", "to": "E_D"})
        crossing["relations"].append(reverse)
        crossing_path = self.write_ir("crossing.json", crossing)
        tool.render(crossing_path, self.root / "crossing", "schematic", renderer="fallback")
        svg_path = self.root / "crossing" / "schematic.svg"
        report = tool.design_audit(crossing_path, svg_path)
        self.assertIn("connector_crossing", {item["code"] for item in report["issues"]})
        tree = ET.parse(svg_path)
        group = next(node for node in tree.getroot().iter() if node.get("id") == "R_CAUSE")
        line = next(node for node in group if node.tag.endswith("line"))
        line.set("x2", str(float(line.get("x2")) + 20))
        tree.write(svg_path, encoding="utf-8", xml_declaration=False)
        report = tool.design_audit(crossing_path, svg_path)
        self.assertIn("ambiguous_endpoint", {item["code"] for item in report["issues"]})

    def test_source_preserving_edit_and_unchanged_version_failure(self):
        before_ir, before = self.render("before")
        edited = copy.deepcopy(self.ir)
        relation = next(item for item in edited["relations"] if item["id"] == "R_CAUSE")
        relation["label"] = "activates"
        relation["version"] = "2"
        relation["change_record"].append({"version": "2", "change": "added sourced relation label", "evidence": "S1 bytes 133-147", "before": None, "after": "activates"})
        after_ir, after = self.render("after", edited)
        report = tool.audit_edit(before_ir, after_ir, before / "schematic.svg", after / "schematic.svg", self.root / "edit_audit.json")
        self.assertEqual("pass", report["status"])
        self.assertEqual([{"id": "R_CAUSE", "operation": "update", "before_version": "1", "after_version": "2"}], report["changes"])

        bad = copy.deepcopy(edited)
        bad_relation = next(item for item in bad["relations"] if item["id"] == "R_CAUSE")
        bad_relation["version"] = "1"
        bad_after_ir, bad_after = self.render("bad_after", bad)
        with self.assertRaises(tool.ToolError):
            tool.audit_edit(before_ir, bad_after_ir, before / "schematic.svg", bad_after / "schematic.svg", self.root / "bad_edit_audit.json")

    def write_complete_result(self, output, name="result.json", status="complete"):
        result = {
            "case_id": "synthetic-minimal",
            "status": status,
            "editable_source": "schematic.svg",
            "png_export": "schematic.png",
            "pdf_export": "schematic.pdf",
            "source_change_export_records": {"audit_path": "export_audit.json"},
            "uncertainties": [],
            "failures": [],
        }
        result_path = self.root / name
        result_path.write_text(json.dumps(result), encoding="utf-8")
        return result_path

    def test_relative_and_empty_artifact_paths_fail(self):
        _, output = self.render()
        result_path = self.write_complete_result(output)
        result = json.loads(result_path.read_text(encoding="utf-8"))
        result["editable_source"] = "not-present.svg"
        result_path.write_text(json.dumps(result), encoding="utf-8")
        with self.assertRaises(tool.ToolError):
            tool.audit_result(SKILL_DIR / "examples" / "synthetic" / "case.json", result_path, output)
        result["editable_source"] = "schematic.svg"
        result_path.write_text(json.dumps(result), encoding="utf-8")
        (output / "schematic.png").write_bytes(b"")
        with self.assertRaises(tool.ToolError):
            tool.audit_result(SKILL_DIR / "examples" / "synthetic" / "case.json", result_path, output)

    def test_relative_export_audit_paths_resolve_from_artifact_dir(self):
        _, output = self.render()
        audit_path = output / "export_audit.json"
        audit = json.loads(audit_path.read_text(encoding="utf-8"))
        for record in audit["artifacts"].values():
            record["path"] = Path(record["path"]).name
        audit["design_audit"]["path"] = "design_audit.json"
        audit_path.write_text(json.dumps(audit), encoding="utf-8")
        result_path = self.write_complete_result(output)
        tool.audit_result(SKILL_DIR / "examples" / "synthetic" / "case.json", result_path, output)

    def test_fallback_character_replacement_requires_partial(self):
        changed = copy.deepcopy(self.ir)
        changed["entities"][0]["label"] = "合成标签"
        ir_path, output = self.render("unicode", changed)
        case_path = SKILL_DIR / "examples" / "synthetic" / "case.json"
        complete = self.write_complete_result(output, "unicode-complete.json")
        with self.assertRaises(tool.ToolError):
            tool.audit_result(case_path, complete, output)
        partial = self.write_complete_result(output, "unicode-partial.json", "partial")
        tool.audit_result(case_path, partial, output)

    def test_explicit_incomplete_fallback_content_requires_partial(self):
        _, output = self.render()
        audit_path = output / "export_audit.json"
        audit = json.loads(audit_path.read_text(encoding="utf-8"))
        audit["artifacts"]["png"]["content_complete"] = False
        audit_path.write_text(json.dumps(audit), encoding="utf-8")
        result_path = self.write_complete_result(output)
        with self.assertRaises(tool.ToolError):
            tool.audit_result(SKILL_DIR / "examples" / "synthetic" / "case.json", result_path, output)

    def test_cli_and_unavailable_renderer_are_honest(self):
        ir_path = self.write_ir()
        completed = subprocess.run([sys.executable, str(TOOL_PATH), "validate-ir", "--ir", str(ir_path)], capture_output=True, text=True, check=False)
        self.assertEqual(0, completed.returncode, completed.stderr)
        missing = tool.discover_renderer("definitely-not-a-renderer")
        self.assertIsNone(missing["name"])
        self.assertTrue(missing["attempted"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
