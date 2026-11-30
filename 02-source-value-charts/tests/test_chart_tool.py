#!/usr/bin/env python3
"""Synthetic end-to-end tests for chart_tool; no official data or results."""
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
TOOL_PATH = SKILL_DIR / "scripts" / "chart_tool.py"
MAPPING_VALIDATOR = SKILL_DIR / "scripts" / "validate_mapping.py"
ARTIFACT_VALIDATOR = SKILL_DIR / "scripts" / "validate_artifacts.py"
SPEC = importlib.util.spec_from_file_location("chart_tool", TOOL_PATH)
tool = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(tool)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class ChartToolTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="synthetic-chart-test-")
        self.root = Path(self.temp.name)
        self.source = self.root / "source.csv"
        self.source.write_text("condition,response,response_sem\nA,1.50,0.20\nB,2.00,0.30\n", encoding="utf-8")
        self.mapping = json.loads((SKILL_DIR / "examples" / "synthetic_minimal.json").read_text(encoding="utf-8"))
        self.data = json.loads((SKILL_DIR / "examples" / "synthetic_chart_data.json").read_text(encoding="utf-8"))
        source_record = {"source_id": "S1", "path": str(self.source), "kind": "table", "sha256": digest(self.source)}
        self.data["sources"] = [source_record]
        self.mapping["sources"] = [copy.deepcopy(source_record)]
        for table in self.data["tables"]:
            table["source_id"] = "S1"
        for table in self.mapping["tables"]:
            table["source_id"] = "S1"
        self.replace_source_ids(self.mapping)
        self.style = json.loads((SKILL_DIR / "examples" / "synthetic_style.json").read_text(encoding="utf-8"))
        self.data_path = self.write_json("chart_data.json", self.data)
        self.mapping_path = self.write_json("mapping.json", self.mapping)
        self.style_path = self.write_json("style.json", self.style)

    def replace_source_ids(self, value):
        if isinstance(value, dict):
            if value.get("source_id") == "SYNTH_SOURCE":
                value["source_id"] = "S1"
            for child in value.values():
                self.replace_source_ids(child)
        elif isinstance(value, list):
            for child in value:
                self.replace_source_ids(child)

    def tearDown(self):
        self.temp.cleanup()

    def write_json(self, name, value):
        path = self.root / name
        path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return path

    def build(self, name="before", data=None, mapping=None):
        return tool.build(data or self.data_path, mapping or self.mapping_path, self.style_path, self.root / name, strict=True)

    def validate_mapping(self, path=None):
        completed = subprocess.run([sys.executable, str(MAPPING_VALIDATOR), str(path or self.mapping_path), "--strict", "--verify-source-hashes"], capture_output=True, text=True, check=False)
        self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)

    def validate_artifacts(self, svg, mapping=None, script=None, extra=()):
        command = [sys.executable, str(ARTIFACT_VALIDATOR), str(svg), "--mapping", str(mapping or self.mapping_path), "--plot-script", str(script or svg.parent / "plot_chart.py"), "--expect-width", "640", "--expect-height", "420", *map(str, extra)]
        completed = subprocess.run(command, capture_output=True, text=True, check=False)
        self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)

    def test_early_result_preserves_contract_shape(self):
        case = self.write_json("case.json", {"case_id": "SYNTH-SOURCE-VALUE-001", "output_contract": {"figure": "path", "nested": {"type": "object", "properties": {"preview": "path", "count": {"type": "integer"}}}}})
        output = self.root / "result.json"
        tool.init_result(case, output)
        result = json.loads(output.read_text(encoding="utf-8"))
        self.assertEqual("partial", result["status"])
        self.assertEqual({"preview": "", "count": None}, result["nested"])
        self.assertEqual("SYNTH-SOURCE-VALUE-001", result["case_id"])

    def test_success_scales_errorbars_layers_and_determinism(self):
        audit = self.build()
        self.assertEqual("pass", audit["design_status"])
        output = self.root / "before"
        svg_path = output / "figure.svg"
        self.validate_mapping()
        self.validate_artifacts(svg_path)
        root = ET.parse(svg_path).getroot()
        ids = {node.get("id"): node for node in root.iter() if node.get("id")}
        self.assertTrue({"layer-data", "layer-axes", "layer-labels", "layer-legend"}.issubset(ids))
        self.assertEqual("SEM", ids["mark-M_A-error"].get("data-error-kind"))
        self.assertEqual("1.3", ids["mark-M_A-error"].get("data-low-value"))
        self.assertEqual("1.7", ids["mark-M_A-error"].get("data-high-value"))
        self.assertEqual("192", ids["mark-M_A-bar"].get("height"))
        self.assertEqual("256", ids["mark-M_B-bar"].get("height"))
        self.assertEqual("MAP_E_A MAP_X_A MAP_Y_A", ids["mark-M_A"].get("data-mapping-ids"))
        first = svg_path.read_bytes()
        self.build("second")
        self.assertEqual(first, (self.root / "second" / "figure.svg").read_bytes())
        rerun = output / "rerender.svg"
        completed = subprocess.run([sys.executable, str(output / "plot_chart.py"), "--data", str(self.data_path), "--mapping", str(self.mapping_path), "--style", str(self.style_path), "--output", str(rerun)], capture_output=True, text=True, check=False)
        self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)
        self.assertEqual(first, rerun.read_bytes())

    def test_hashed_source_update_and_source_preserving_edit(self):
        self.build("before")
        before_svg = self.root / "before" / "figure.svg"
        self.source.write_text("condition,response,response_sem\nA,1.75,0.20\nB,2.00,0.30\n", encoding="utf-8")
        updated_data = self.root / "updated_data.json"
        updated_mapping = self.root / "updated_mapping.json"
        record = tool.update_cell(self.data_path, self.mapping_path, "T_SYNTH", "R_A", "response", "1.75", 1.75, "nM", self.source, digest(self.source), updated_data, updated_mapping)
        self.assertEqual(["MAP_Y_A"], record["affected_mapping_ids"])
        mapping = json.loads(updated_mapping.read_text(encoding="utf-8"))
        self.assertEqual(136, next(item for item in mapping["mappings"] if item["mapping_id"] == "MAP_Y_A")["expected_coordinate"])
        self.validate_mapping(updated_mapping)
        self.build("after", updated_data, updated_mapping)
        after_svg = self.root / "after" / "figure.svg"
        self.assertNotEqual(before_svg.read_bytes(), after_svg.read_bytes())
        changes = []
        for element_id in ("mark-M_A", "mark-M_A-bar", "mark-M_A-error", "layer-data"):
            changes.append({"element_id": element_id, "operation": "update", "before": {"see": "before SVG"}, "after": {"see": "after SVG"}, "source_locators": [{"source_id": "S1", "locator": "synthetic CSV row A, response column"}], "confirmation": "not_required"})
        log = self.write_json("change_log.json", {"source_sha256": digest(before_svg), "output_sha256": digest(after_svg), "canvas_changed": False, "changes": changes})
        self.validate_artifacts(after_svg, updated_mapping, extra=("--original-svg", before_svg, "--change-log", log))

    def test_bad_cell_geometry_and_source_hash_fail(self):
        bad = copy.deepcopy(self.mapping)
        next(item for item in bad["mappings"] if item["mapping_id"] == "MAP_Y_A")["value"] = 0
        path = self.write_json("bad_mapping.json", bad)
        completed = subprocess.run([sys.executable, str(MAPPING_VALIDATOR), str(path), "--strict"], capture_output=True, text=True, check=False)
        self.assertNotEqual(0, completed.returncode)
        with self.assertRaises(tool.ToolError):
            tool.render_svg(self.data, bad, self.style)
        with self.assertRaises(tool.ToolError):
            tool.update_cell(self.data_path, self.mapping_path, "T_SYNTH", "R_A", "response", "1.75", 1.75, "nM", self.source, "0" * 64, self.root / "no.json", self.root / "no-map.json")

    def test_design_failure_and_unavailable_renderer_are_honest(self):
        long_data, long_mapping = copy.deepcopy(self.data), copy.deepcopy(self.mapping)
        label = "A" * 100
        for container in (long_data, long_mapping):
            table = container["tables"][0]
            cell = table["rows"][0]["cells"]["condition"]
            cell["raw"], cell["value"] = label, label
        for item in long_mapping["mappings"]:
            if item["mapping_id"] == "MAP_X_A":
                item["raw"], item["value"] = label, label
        scale = next(item for item in long_mapping["scales"] if item["scale_id"] == "X_SYNTH")
        scale["domain"][0] = label
        scale["tick_svg_ids"] = {label: "category-A", "B": "category-B"}
        long_data_path = self.write_json("long_data.json", long_data)
        long_mapping_path = self.write_json("long_mapping.json", long_mapping)
        with self.assertRaises(tool.ToolError):
            self.build("long", long_data_path, long_mapping_path)
        design = json.loads((self.root / "long" / "design_audit.json").read_text(encoding="utf-8"))
        self.assertIn("text_overflow", {item["code"] for item in design["issues"]})

        self.build("exports")
        svg = self.root / "exports" / "figure.svg"
        audit_path = self.root / "exports" / "unavailable_export.json"
        with self.assertRaises(tool.ToolError) as caught:
            tool.export_svg(svg, "png,pdf", renderer="definitely-not-installed", audit_path=audit_path)
        self.assertIn("SVG retained", str(caught.exception))
        report = json.loads(audit_path.read_text(encoding="utf-8"))
        self.assertEqual("failed", report["status"])
        self.assertFalse((self.root / "exports" / "figure.png").exists())
        self.assertFalse((self.root / "exports" / "figure.pdf").exists())
        with self.assertRaises(tool.ToolError):
            tool.build(self.data_path, self.mapping_path, self.style_path, self.root / "build_export_failure", export_formats="png,pdf", renderer="definitely-not-installed")
        build_report = json.loads((self.root / "build_export_failure" / "build_audit.json").read_text(encoding="utf-8"))
        self.assertEqual("failed", build_report["export_status"])
        self.assertEqual("failed", build_report["status"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
