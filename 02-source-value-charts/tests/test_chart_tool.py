#!/usr/bin/env python3
"""Synthetic end-to-end tests for chart_tool; no official data or results."""
from __future__ import annotations

import copy
import binascii
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import struct
import sys
import tempfile
import unittest
from unittest import mock
import xml.etree.ElementTree as ET
import zipfile
import zlib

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


def synthetic_png(width, height):
    """Valid flat RGBA PNG bytes for renderer-failure tests only."""
    def chunk(kind, payload):
        return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", binascii.crc32(kind + payload) & 0xFFFFFFFF)
    raw = b"".join(b"\x00" + b"\xff\xff\xff\xff" * width for _ in range(height))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


def synthetic_pdf():
    """Minimal valid one-page PDF container for transactional export tests."""
    objects = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 640 420] /Contents 4 0 R >>\nendobj\n",
        b"4 0 obj\n<< /Length 0 >>\nstream\n\nendstream\nendobj\n",
    ]
    content = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for item in objects:
        offsets.append(len(content))
        content.extend(item)
    xref = len(content)
    content.extend(b"xref\n0 5\n0000000000 65535 f \n")
    for offset in offsets[1:]:
        content.extend(("%010d 00000 n \n" % offset).encode("ascii"))
    content.extend(("trailer\n<< /Size 5 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % xref).encode("ascii"))
    return bytes(content)


def synthetic_xlsx(path, response_a="1.75"):
    """Minimal XLSX with real worksheet cells for source-reread tests."""
    rows = [
        ('<c r="A1" t="inlineStr"><is><t>condition</t></is></c><c r="B1" t="inlineStr"><is><t>response</t></is></c><c r="C1" t="inlineStr"><is><t>response_sem</t></is></c>'),
        (f'<c r="A2" t="inlineStr"><is><t>A</t></is></c><c r="B2"><v>{response_a}</v></c><c r="C2"><v>0.20</v></c>'),
        ('<c r="A3" t="inlineStr"><is><t>B</t></is></c><c r="B3"><v>2.00</v></c><c r="C3"><v>0.30</v></c>'),
    ]
    sheet = '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>' + ''.join(f'<row r="{index}">{cells}</row>' for index, cells in enumerate(rows, 1)) + '</sheetData></worksheet>'
    members = {
        "[Content_Types].xml": '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>',
        "_rels/.rels": '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        "xl/workbook.xml": '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Results" sheetId="1" r:id="rId1"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels": '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>',
        "xl/worksheets/sheet1.xml": sheet,
    }
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, text in members.items():
            archive.writestr(name, text)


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
        self.assertEqual({"preview": "", "count": 0}, result["nested"])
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
    def test_numeric_recovery_and_reverse_lookup(self):
        self.build("recovery")
        svg = self.root / "recovery" / "figure.svg"
        report = tool.recover_svg(self.data, self.mapping, self.style, svg.read_bytes())
        self.assertEqual("pass", report["status"], report["issues"])
        self.assertEqual(4, report["expected_numeric_values"])
        self.assertEqual(4, report["recovered_numeric_values"])
        recovered = {item["mapping_id"]: item for item in report["values"]}
        self.assertAlmostEqual(1.5, recovered["MAP_Y_A"]["recovered_value"])
        self.assertEqual("B", recovered["MAP_Y_A"]["source_cell"]["source_column"])
        self.assertEqual("1", recovered["MAP_Y_A"]["source_cell"]["source_row"])
        for kind, query in (("mark", "M_A"), ("cell", "T_SYNTH|R_A|response"), ("row", "T_SYNTH|R_A")):
            result = tool.reverse_lookup(self.mapping, kind, query)
            self.assertEqual("pass", result["status"])
            self.assertIn("MAP_Y_A", {item["mapping_id"] for item in result["reverse_links"]})
            self.assertEqual("1", result["frozen_rows"][0]["source_row"])
        output = self.root / "lookup.json"
        completed = subprocess.run([sys.executable, str(TOOL_PATH), "reverse-lookup", "--mapping", str(self.mapping_path), "--row", "T_SYNTH|R_A", "--output", str(output)], capture_output=True, text=True, check=False)
        self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)
        self.assertEqual("R_A", json.loads(output.read_text(encoding="utf-8"))["frozen_rows"][0]["row_id"])

    def test_tampered_bar_geometry_and_metadata_fail_recovery(self):
        self.build("tampered")
        svg = self.root / "tampered" / "figure.svg"
        root = ET.parse(svg).getroot()
        ids = {node.get("id"): node for node in root.iter() if node.get("id")}
        ids["mark-M_A-bar"].set("height", "190")
        damaged = ET.tostring(root, encoding="utf-8")
        report = tool.recover_svg(self.data, self.mapping, self.style, damaged)
        self.assertEqual("fail", report["status"])
        self.assertIn("coordinate_recovery", {item["code"] for item in report["issues"]})
        ids["mark-M_A"].set("data-value", "999")
        report = tool.recover_svg(self.data, self.mapping, self.style, ET.tostring(root, encoding="utf-8"))
        self.assertIn("mark_metadata", {item["code"] for item in report["issues"]})
        svg.write_bytes(damaged)
        completed = subprocess.run([sys.executable, str(ARTIFACT_VALIDATOR), str(svg), "--mapping", str(self.mapping_path)], capture_output=True, text=True, check=False)
        self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)
        ids["mark-M_A"].set("data-value", "999")
        svg.write_bytes(ET.tostring(root, encoding="utf-8"))
        completed = subprocess.run([sys.executable, str(ARTIFACT_VALIDATOR), str(svg), "--mapping", str(self.mapping_path)], capture_output=True, text=True, check=False)
        self.assertNotEqual(0, completed.returncode)

    def test_line_legend_color_dash_and_independent_recovery(self):
        for mark in self.mapping["marks"]:
            mark["mark_type"] = "line"
        self.mapping["series"][0]["style"]["line_dash"] = "6 2"
        self.mapping["legend_entries"][0]["style"]["line_dash"] = "6 2"
        mapping_path = self.write_json("line_mapping.json", self.mapping)
        self.build("line", mapping=mapping_path)
        svg = self.root / "line" / "figure.svg"
        root = ET.parse(svg).getroot()
        ids = {node.get("id"): node for node in root.iter() if node.get("id")}
        self.assertEqual("6 2", ids["legend-SER_SYNTH-line"].get("stroke-dasharray"))
        self.assertEqual("#2166AC", ids["legend-SER_SYNTH-line"].get("stroke"))
        report = tool.recover_svg(self.data, self.mapping, self.style, svg.read_bytes())
        self.assertEqual("pass", report["status"], report["issues"])
        ids["legend-SER_SYNTH-line"].set("stroke-dasharray", "1 1")
        report = tool.recover_svg(self.data, self.mapping, self.style, ET.tostring(root, encoding="utf-8"))
        self.assertIn("legend_line_style", {item["code"] for item in report["issues"]})

    def test_log_and_supplied_ci_bounds_recovery(self):
        log_mapping = copy.deepcopy(self.mapping)
        for mark in log_mapping["marks"]:
            mark["mark_type"] = "point"
        scale = next(item for item in log_mapping["scales"] if item["scale_id"] == "Y_SYNTH")
        scale.update({"type": "log", "domain": [0.5, 4]})
        tool.regenerate_geometry(log_mapping)
        log_path = self.write_json("log_mapping.json", log_mapping)
        self.build("log", mapping=log_path)
        report = tool.recover_svg(self.data, log_mapping, self.style, (self.root / "log" / "figure.svg").read_bytes())
        self.assertEqual("pass", report["status"], report["issues"])
        values = {item["mapping_id"]: item for item in report["values"]}
        self.assertAlmostEqual(0.2, values["MAP_E_A"]["recovered_value"], places=6)

        bounds = copy.deepcopy(self.mapping)
        for container in (self.data, bounds):
            table = container["tables"][0]
            table["columns"].extend([
                {"name": "response_low", "label": "Synthetic lower 95% CI", "unit": "nM", "source_column": "D"},
                {"name": "response_high", "label": "Synthetic upper 95% CI", "unit": "nM", "source_column": "E"},
            ])
            for row, low, high in zip(table["rows"], (1.3, 1.7), (1.7, 2.3)):
                row["cells"]["response_low"] = {"raw": str(low), "value": low, "unit": "nM", "status": "present"}
                row["cells"]["response_high"] = {"raw": str(high), "value": high, "unit": "nM", "status": "present"}
        bounds["tables"] = copy.deepcopy(self.data["tables"])
        bounds["series"][0]["error"] = {"low_field": "response_low", "high_field": "response_high", "kind": "95% CI", "representation": "bounds"}
        retained = [item for item in bounds["mappings"] if item["channel"] != "error"]
        for suffix, low, high in (("A", 1.3, 1.7), ("B", 1.7, 2.3)):
            for channel, field, value in (("error_low", "response_low", low), ("error_high", "response_high", high)):
                retained.append({"mapping_id": "MAP_" + channel.upper() + "_" + suffix, "table_id": "T_SYNTH", "row_id": "R_" + suffix, "field": field, "raw": str(value), "value": value, "unit": "nM", "series_id": "SER_SYNTH", "mark_id": "M_" + suffix, "channel": channel, "scale_id": "Y_SYNTH", "source_locators": [{"source_id": "S1", "locator": "synthetic supplied CI bound"}]})
        bounds["mappings"] = retained
        tool.regenerate_geometry(bounds)
        bounds_path = self.write_json("bounds_mapping.json", bounds)
        data_path = self.write_json("bounds_data.json", self.data)
        self.validate_mapping(bounds_path)
        self.build("bounds", data=data_path, mapping=bounds_path)
        report = tool.recover_svg(self.data, bounds, self.style, (self.root / "bounds" / "figure.svg").read_bytes())
        self.assertEqual("pass", report["status"], report["issues"])
        self.assertEqual(6, report["recovered_numeric_values"])

    def test_revision_locality_and_unapproved_numeric_change(self):
        self.build("revision_before")
        self.source.write_text("condition,response,response_sem\nA,1.75,0.20\nB,2.00,0.30\n", encoding="utf-8")
        next_data, next_mapping = self.root / "revision_data.json", self.root / "revision_mapping.json"
        tool.update_cell(self.data_path, self.mapping_path, "T_SYNTH", "R_A", "response", "1.75", 1.75, "nM", self.source, digest(self.source), next_data, next_mapping)
        self.build("revision_after", next_data, next_mapping)
        before_svg, after_svg = (self.root / "revision_before" / "figure.svg").read_bytes(), (self.root / "revision_after" / "figure.svg").read_bytes()
        before_mapping = json.loads(self.mapping_path.read_text(encoding="utf-8"))
        after_mapping = json.loads(next_mapping.read_text(encoding="utf-8"))
        allowed = tool.check_revision(before_mapping, after_mapping, before_svg, after_svg, ["T_SYNTH|R_A|response"])
        self.assertEqual("pass", allowed["status"], allowed["issues"])
        self.assertEqual(1, allowed["unchanged_numeric_marks_checked"])
        rejected = tool.check_revision(before_mapping, after_mapping, before_svg, after_svg)
        self.assertEqual("fail", rejected["status"])
        self.assertTrue(any("unapproved source-cell" in item for item in rejected["issues"]))
        damaged_root = ET.fromstring(after_svg)
        damaged_ids = {node.get("id"): node for node in damaged_root.iter() if node.get("id")}
        damaged_ids["mark-M_B"].set("data-value", "99")
        rejected = tool.check_revision(before_mapping, after_mapping, before_svg, ET.tostring(damaged_root, encoding="utf-8"), ["T_SYNTH|R_A|response"])
        self.assertEqual("fail", rejected["status"])
        self.assertTrue(any("M_B" in item for item in rejected["issues"]))

    def test_duplicate_nonfinite_zero_and_missing_semantics(self):
        overflow = self.root / "overflow.json"
        overflow.write_text('{"value": 1e999}\n', encoding="utf-8")
        with self.assertRaises(tool.ToolError):
            tool.load_json(overflow)
        completed = subprocess.run([sys.executable, str(MAPPING_VALIDATOR), str(overflow)], capture_output=True, text=True, check=False)
        self.assertNotEqual(0, completed.returncode)
        duplicate_data, duplicate_mapping = copy.deepcopy(self.data), copy.deepcopy(self.mapping)
        for container in (duplicate_data, duplicate_mapping):
            container["tables"][0]["rows"].append(copy.deepcopy(container["tables"][0]["rows"][0]))
        with self.assertRaises(tool.ToolError):
            tool.render_svg(duplicate_data, duplicate_mapping, self.style)

        zero_data, zero_mapping = copy.deepcopy(self.data), copy.deepcopy(self.mapping)
        for container in (zero_data, zero_mapping):
            row = container["tables"][0]["rows"][0]
            row["cells"]["response"].update({"raw": "0.00", "value": 0})
            row["cells"]["response_sem"].update({"raw": "0.00", "value": 0})
        zero_mapping["tables"] = copy.deepcopy(zero_data["tables"])
        for item in zero_mapping["mappings"]:
            if item["mapping_id"] in {"MAP_Y_A", "MAP_E_A"}:
                item.update({"raw": "0.00", "value": 0})
        tool.regenerate_geometry(zero_mapping)
        zero_data_path, zero_mapping_path = self.write_json("zero_data.json", zero_data), self.write_json("zero_mapping.json", zero_mapping)
        self.validate_mapping(zero_mapping_path)
        self.build("zero", zero_data_path, zero_mapping_path)
        report = tool.recover_svg(zero_data, zero_mapping, self.style, (self.root / "zero" / "figure.svg").read_bytes())
        self.assertEqual("pass", report["status"], report["issues"])
        missing = copy.deepcopy(zero_mapping)
        cell = missing["tables"][0]["rows"][1]["cells"]["response"]
        cell.update({"raw": "", "value": None, "status": "missing"})
        item = next(item for item in missing["mappings"] if item["mapping_id"] == "MAP_Y_B")
        item.update({"raw": "", "value": None})
        missing_path = self.write_json("missing_mapping.json", missing)
        completed = subprocess.run([sys.executable, str(MAPPING_VALIDATOR), str(missing_path), "--strict"], capture_output=True, text=True, check=False)
        self.assertNotEqual(0, completed.returncode)
        self.assertIn("cannot be plotted", completed.stderr)

    def test_typed_early_contract_and_strict_ids(self):
        case = self.write_json("typed_case.json", {"case_id": "SYNTH-TYPED", "output_contract": {"type": "object", "properties": {"flag": {"type": "boolean"}, "count": {"type": "integer"}, "label": {"type": "string"}}}})
        output, snapshot = self.root / "typed_result.json", self.root / "contract.json"
        tool.init_result(case, output, snapshot)
        result = json.loads(output.read_text(encoding="utf-8"))
        self.assertIs(False, result["flag"])
        self.assertEqual(0, result["count"])
        self.assertEqual("SYNTH-TYPED", result["case_id"])
        self.assertEqual(json.loads(case.read_text(encoding="utf-8"))["output_contract"], json.loads(snapshot.read_text(encoding="utf-8")))
        bad = copy.deepcopy(self.mapping)
        bad["marks"][0]["mark_id"] = "M_A/bad"
        bad_path = self.write_json("bad_id.json", bad)
        completed = subprocess.run([sys.executable, str(MAPPING_VALIDATOR), str(bad_path)], capture_output=True, text=True, check=False)
        self.assertNotEqual(0, completed.returncode)
        bad_style = copy.deepcopy(self.mapping)
        bad_style["series"][0]["style"]["line_dash"] = "solid;invalid"
        with self.assertRaises(tool.ToolError):
            tool.render_svg(self.data, bad_style, self.style)

    def test_export_failure_rollback_and_stale_report_detection(self):
        backend = {"name": "synthetic-renderer", "version": "test-only"}
        def render_ok(_backend, _svg, png=None, pdf=None):
            if png: png.write_bytes(synthetic_png(640, 420))
            if pdf: pdf.write_bytes(synthetic_pdf())
            return ["synthetic renderer test double"]
        output = self.root / "transaction"
        with mock.patch.object(tool, "discover_renderer", return_value=backend), mock.patch.object(tool, "run_renderer", side_effect=render_ok):
            audit = tool.build(self.data_path, self.mapping_path, self.style_path, output, export_formats="png,pdf", strict=True)
        self.assertTrue(audit["export_status"].startswith("pass"))
        names = ["figure.svg", "figure.png", "figure.pdf", "plot_chart.py", "design_audit.json", "build_audit.json", "export_checks.json"]
        before = {name: digest(output / name) for name in names}
        self.validate_artifacts(output / "figure.svg", extra=("--png", output / "figure.png", "--pdf", output / "figure.pdf", "--export-checks", output / "export_checks.json"))
        self.source.write_text("condition,response,response_sem\nA,1.75,0.20\nB,2.00,0.30\n", encoding="utf-8")
        next_data, next_mapping = self.root / "transaction_data.json", self.root / "transaction_mapping.json"
        tool.update_cell(self.data_path, self.mapping_path, "T_SYNTH", "R_A", "response", "1.75", 1.75, "nM", self.source, digest(self.source), next_data, next_mapping)
        def render_fails(_backend, _svg, png=None, pdf=None):
            if png: png.write_bytes(synthetic_png(640, 420))
            if pdf: pdf.write_bytes(b"partial synthetic PDF")
            raise tool.ToolError("injected renderer failure after partial output")
        with mock.patch.object(tool, "discover_renderer", return_value=backend), mock.patch.object(tool, "run_renderer", side_effect=render_fails):
            with self.assertRaises(tool.ToolError):
                tool.build(next_data, next_mapping, self.style_path, output, export_formats="png,pdf", strict=True)
        self.assertEqual(before, {name: digest(output / name) for name in names})
        failure = json.loads((output / "build_failure.json").read_text(encoding="utf-8"))
        self.assertEqual("failed", failure["status"])
        self.assertTrue((output / "export_failure.json").exists())

        svg = output / "figure.svg"
        root = ET.parse(svg).getroot()
        root.set("data-case-id", "stale-preview-reproduction")
        svg.write_bytes(ET.tostring(root, encoding="utf-8"))
        command = [sys.executable, str(ARTIFACT_VALIDATOR), str(svg), "--mapping", str(self.mapping_path), "--plot-script", str(output / "plot_chart.py"), "--png", str(output / "figure.png"), "--pdf", str(output / "figure.pdf"), "--export-checks", str(output / "export_checks.json")]
        completed = subprocess.run(command, capture_output=True, text=True, check=False)
        self.assertNotEqual(0, completed.returncode)
        self.assertIn("stale", completed.stderr)
    def test_update_cell_rejects_csv_literal_and_value_spoofing(self):
        self.source.write_text("condition,response,response_sem\nA,1.75,0.20\nB,2.00,0.30\n", encoding="utf-8")
        for raw, value, suffix in (("9.99", 9.99, "wrong"), ("1.750", 1.75, "format")):
            with self.subTest(suffix=suffix), self.assertRaises(tool.ToolError):
                tool.update_cell(self.data_path, self.mapping_path, "T_SYNTH", "R_A", "response", raw, value, "nM", self.source, digest(self.source), self.root / (suffix + "_data.json"), self.root / (suffix + "_mapping.json"))
        next_data, next_mapping = self.root / "reread_data.json", self.root / "reread_mapping.json"
        tool.update_cell(self.data_path, self.mapping_path, "T_SYNTH", "R_A", "response", "1.75", 1.75, "nM", self.source, digest(self.source), next_data, next_mapping)
        self.validate_mapping(next_mapping)

    def test_update_cell_rejects_xlsx_value_spoofing(self):
        workbook = self.root / "source.xlsx"
        synthetic_xlsx(workbook)
        data, mapping = copy.deepcopy(self.data), copy.deepcopy(self.mapping)
        source_record = {"source_id": "S1", "path": str(workbook), "kind": "table", "sha256": digest(workbook)}
        data["sources"] = [source_record]
        mapping["sources"] = [copy.deepcopy(source_record)]
        for container in (data, mapping):
            container["tables"][0]["locator"] = "sheet 'Results'"
            for row, source_row in zip(container["tables"][0]["rows"], (2, 3)):
                row["source_row"] = source_row
        data_path, mapping_path = self.write_json("xlsx_data.json", data), self.write_json("xlsx_mapping.json", mapping)
        with self.assertRaises(tool.ToolError):
            tool.update_cell(data_path, mapping_path, "T_SYNTH", "R_A", "response", "8.75", 8.75, "nM", workbook, digest(workbook), self.root / "xlsx_bad_data.json", self.root / "xlsx_bad_mapping.json")
        next_data, next_mapping = self.root / "xlsx_next_data.json", self.root / "xlsx_next_mapping.json"
        tool.update_cell(data_path, mapping_path, "T_SYNTH", "R_A", "response", "1.75", 1.75, "nM", workbook, digest(workbook), next_data, next_mapping)
        self.validate_mapping(next_mapping)
        source_audit = tool.audit_source_mapping(json.loads(next_mapping.read_text(encoding="utf-8")))
        self.assertEqual("pass", source_audit["status"], source_audit["issues"])
        self.assertEqual("one-based physical worksheet row", source_audit["tables"][0]["row_convention"])

    def test_source_audit_csv_missing_zero_duplicates_and_nonfinite(self):
        baseline = tool.audit_source_mapping(self.mapping)
        self.assertEqual("pass", baseline["status"], baseline["issues"])
        self.assertEqual(6, baseline["tables"][0]["counts"]["cells"])
        output = self.root / "source_audit.json"
        completed = subprocess.run([sys.executable, str(TOOL_PATH), "audit-source", "--mapping", str(self.mapping_path), "--output", str(output)], capture_output=True, text=True, check=False)
        self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)
        self.assertEqual("pass", json.loads(output.read_text(encoding="utf-8"))["status"])

        self.source.write_text("condition,response,response_sem\nA,0.00,0.00\nB,,1e999\n", encoding="utf-8")
        audited = copy.deepcopy(self.mapping)
        audited["sources"][0]["sha256"] = digest(self.source)
        rows = audited["tables"][0]["rows"]
        rows[0]["cells"]["response"].update({"raw": "0.00", "value": 0})
        rows[0]["cells"]["response_sem"].update({"raw": "0.00", "value": 0})
        rows[1]["cells"]["response"].update({"raw": "", "value": None, "status": "missing"})
        rows[1]["cells"]["response_sem"].update({"raw": "1e999", "value": None, "status": "missing"})
        report = tool.audit_source_mapping(audited)
        self.assertEqual("fail", report["status"])
        self.assertIn("nonfinite_source", {item["code"] for item in report["issues"]})
        self.assertEqual(2, report["tables"][0]["counts"]["zero"])
        self.assertEqual(2, report["tables"][0]["counts"]["missing"])
        self.assertEqual(1, report["tables"][0]["counts"]["nonfinite"])

        self.source.write_text("condition,response,response\nA,1.50,0.20\nB,2.00,0.30\n", encoding="utf-8")
        audited["sources"][0]["sha256"] = digest(self.source)
        report = tool.audit_source_mapping(audited)
        self.assertIn("duplicate_source_header", {item["code"] for item in report["issues"]})
        duplicate = copy.deepcopy(self.mapping)
        copied_row = copy.deepcopy(duplicate["tables"][0]["rows"][1])
        copied_row["row_id"] = "R_B_COPY"
        duplicate["tables"][0]["rows"].append(copied_row)
        duplicate_path = self.write_json("duplicate_source_row.json", duplicate)
        completed = subprocess.run([sys.executable, str(MAPPING_VALIDATOR), str(duplicate_path), "--strict"], capture_output=True, text=True, check=False)
        self.assertNotEqual(0, completed.returncode)
        self.assertIn("duplicate source_row", completed.stderr)

    def test_revision_rejects_unapproved_mapping_and_numeric_geometry(self):
        self.build("guard_before")
        self.source.write_text("condition,response,response_sem\nA,1.75,0.20\nB,2.00,0.30\n", encoding="utf-8")
        next_data, next_mapping = self.root / "guard_data.json", self.root / "guard_mapping.json"
        tool.update_cell(self.data_path, self.mapping_path, "T_SYNTH", "R_A", "response", "1.75", 1.75, "nM", self.source, digest(self.source), next_data, next_mapping)
        self.build("guard_after", next_data, next_mapping)
        before_mapping = json.loads(self.mapping_path.read_text(encoding="utf-8"))
        after_mapping = json.loads(next_mapping.read_text(encoding="utf-8"))
        before_svg = (self.root / "guard_before" / "figure.svg").read_bytes()
        after_svg = (self.root / "guard_after" / "figure.svg").read_bytes()
        unauthorized = copy.deepcopy(after_mapping)
        next(item for item in unauthorized["mappings"] if item["mapping_id"] == "MAP_E_A").update({"raw": "0.90", "value": 0.9})
        rejected = tool.check_revision(before_mapping, unauthorized, before_svg, after_svg, ["T_SYNTH|R_A|response"])
        self.assertEqual("fail", rejected["status"])
        self.assertTrue(any("MAP_E_A" in item for item in rejected["issues"]))
        damaged_root = ET.fromstring(after_svg)
        damaged_ids = {node.get("id"): node for node in damaged_root.iter() if node.get("id")}
        damaged_ids["mark-M_B-bar"].set("height", "100")
        rejected = tool.check_revision(before_mapping, after_mapping, before_svg, ET.tostring(damaged_root, encoding="utf-8"), ["T_SYNTH|R_A|response"], ["layer-data", "mark-M_B", "mark-M_B-bar"])
        self.assertEqual("fail", rejected["status"])
        self.assertTrue(any("M_B" in item and "geometry" in item for item in rejected["issues"]))

    def test_export_report_requires_all_artifacts_and_matching_dimensions(self):
        backend = {"name": "synthetic-renderer", "version": "test-only"}
        def render_ok(_backend, _svg, png=None, pdf=None):
            if png: png.write_bytes(synthetic_png(640, 420))
            if pdf: pdf.write_bytes(synthetic_pdf())
            return ["synthetic renderer test double"]
        output = self.root / "dimensions"
        with mock.patch.object(tool, "discover_renderer", return_value=backend), mock.patch.object(tool, "run_renderer", side_effect=render_ok):
            tool.build(self.data_path, self.mapping_path, self.style_path, output, export_formats="png,pdf", strict=True)
        png, pdf, report_path = output / "figure.png", output / "figure.pdf", output / "export_checks.json"
        original_png, original_pdf = png.read_bytes(), pdf.read_bytes()
        original_report = report_path.read_text(encoding="utf-8")
        report = json.loads(original_report)
        png.write_bytes(synthetic_png(32, 32))
        report["artifacts"]["png"]["sha256"] = digest(png)
        report_path.write_text(json.dumps(report), encoding="utf-8")
        command = [sys.executable, str(ARTIFACT_VALIDATOR), str(output / "figure.svg"), "--mapping", str(self.mapping_path), "--png", str(png), "--pdf", str(pdf), "--export-checks", str(report_path)]
        completed = subprocess.run(command, capture_output=True, text=True, check=False)
        self.assertNotEqual(0, completed.returncode)
        self.assertIn("dimension", completed.stderr.lower())
        png.write_bytes(original_png)
        report_path.write_text(original_report, encoding="utf-8")
        completed = subprocess.run([sys.executable, str(ARTIFACT_VALIDATOR), str(output / "figure.svg"), "--mapping", str(self.mapping_path), "--png", str(png), "--export-checks", str(report_path)], capture_output=True, text=True, check=False)
        self.assertNotEqual(0, completed.returncode)
        self.assertIn("PDF", completed.stderr)
        pdf.write_bytes(original_pdf.replace(b"/MediaBox [0 0 640 420]", b"/MediaBox [0 0 320 420]"))
        report = json.loads(original_report)
        report["artifacts"]["pdf"]["sha256"] = digest(pdf)
        report_path.write_text(json.dumps(report), encoding="utf-8")
        completed = subprocess.run(command, capture_output=True, text=True, check=False)
        self.assertNotEqual(0, completed.returncode)
        self.assertIn("PDF", completed.stderr)

    def test_rebuild_without_export_removes_stale_previews_even_without_report(self):
        backend = {"name": "synthetic-renderer", "version": "test-only"}
        def render_ok(_backend, _svg, png=None, pdf=None):
            if png: png.write_bytes(synthetic_png(640, 420))
            if pdf: pdf.write_bytes(synthetic_pdf())
            return ["synthetic renderer test double"]
        output = self.root / "stale_rebuild"
        with mock.patch.object(tool, "discover_renderer", return_value=backend), mock.patch.object(tool, "run_renderer", side_effect=render_ok):
            tool.build(self.data_path, self.mapping_path, self.style_path, output, export_formats="png,pdf", strict=True)
        (output / "export_checks.json").unlink()
        self.source.write_text("condition,response,response_sem\nA,1.75,0.20\nB,2.00,0.30\n", encoding="utf-8")
        next_data, next_mapping = self.root / "stale_data.json", self.root / "stale_mapping.json"
        tool.update_cell(self.data_path, self.mapping_path, "T_SYNTH", "R_A", "response", "1.75", 1.75, "nM", self.source, digest(self.source), next_data, next_mapping)
        tool.build(next_data, next_mapping, self.style_path, output, strict=True)
        self.assertFalse((output / "figure.png").exists())
        self.assertFalse((output / "figure.pdf").exists())
        report = json.loads((output / "export_checks.json").read_text(encoding="utf-8"))
        self.assertEqual("not_requested", report["status"])
        self.assertEqual(2, len(report["stale_outputs_removed"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
