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
import types
import unittest
from unittest import mock
import xml.etree.ElementTree as ET
import struct
import zlib

SKILL_DIR = Path(__file__).resolve().parents[1]
TOOL_PATH = SKILL_DIR / "scripts" / "chart_tool.py"
MAPPING_VALIDATOR = SKILL_DIR / "scripts" / "validate_mapping.py"
ARTIFACT_VALIDATOR = SKILL_DIR / "scripts" / "validate_artifacts.py"
SPEC = importlib.util.spec_from_file_location("chart_tool", TOOL_PATH)
tool = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(tool)
SCRIPTS_DIR = SKILL_DIR / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))
try:
    ARTIFACT_SPEC = importlib.util.spec_from_file_location("validate_artifacts", ARTIFACT_VALIDATOR)
    artifacts = importlib.util.module_from_spec(ARTIFACT_SPEC)
    assert ARTIFACT_SPEC.loader is not None
    ARTIFACT_SPEC.loader.exec_module(artifacts)
finally:
    sys.path.pop(0)


def png_chunk(kind, payload):
    return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF)


def synthetic_png(width=3, height=2):
    """Synthetic real RGB PNG bytes, generated locally without image packages."""
    scanlines = b"".join(b"\x00" + b"\x20\x40\x60" * width for _ in range(height))
    return b"\x89PNG\r\n\x1a\n" + png_chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) + png_chunk(b"IDAT", zlib.compress(scanlines)) + png_chunk(b"IEND", b"")


def synthetic_pdf(width=640, height=420, page_count=1):
    """Synthetic real PDF with a valid xref and one or two page objects."""
    page_ids = [3 + index for index in range(page_count)]
    content_id = 3 + page_count
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", ("<< /Type /Pages /Kids [%s] /Count %d >>" % (" ".join(f"{item} 0 R" for item in page_ids), page_count)).encode()]
    for page_id in page_ids:
        objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {width} {height}] /Contents {content_id} 0 R >>".encode())
    objects.append(b"<< /Length 0 >>\nstream\n\nendstream")
    output = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for index, obj in enumerate(objects, 1):
        offsets.append(len(output))
        output.extend(f"{index} 0 obj\n".encode() + obj + b"\nendobj\n")
    xref = len(output)
    output.extend(f"xref\n0 {len(objects)+1}\n".encode() + b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        output.extend(f"{offset:010d} 00000 n \n".encode())
    output.extend(f"trailer\n<< /Size {len(objects)+1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return bytes(output)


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

    def test_synthetic_real_previews_pass_both_validation_paths(self):
        """Synthetic real PNG/PDF: builder and standalone validator accept matching one-page output."""
        self.build("real_previews")
        output = self.root / "real_previews"
        png, pdf = output / "figure.png", output / "figure.pdf"
        png.write_bytes(synthetic_png(640, 420))
        pdf.write_bytes(synthetic_pdf(640, 420))
        report = tool.png_audit(png, 640, 420)
        self.assertIn(report["pillow"]["status"], {"pass", "unavailable"})
        self.validate_artifacts(output / "figure.svg", extra=("--png", png, "--pdf", pdf, "--png-size", "640x420"))

    def test_synthetic_forged_png_load_and_missing_pillow_warning(self):
        """Synthetic forged decoder failure is fatal; absent Pillow is an explicit limitation."""
        png = self.root / "synthetic.png"
        png.write_bytes(synthetic_png())
        events = []
        class FakeImage:
            size = (3, 2)
            fail_load = False
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def verify(self): events.append("verify")
            def load(self):
                events.append("load")
                if self.fail_load: raise OSError("synthetic forged pixel stream")
        class FakeImageModule:
            __version__ = "synthetic"
            @staticmethod
            def open(stream):
                events.append("open")
                return FakeImage()
        original_tool_import = tool.importlib.import_module
        with mock.patch.object(tool.importlib, "import_module", side_effect=lambda name: FakeImageModule if name == "PIL.Image" else original_tool_import(name)):
            report = tool.png_audit(png, 3, 2)
        self.assertEqual("pass", report["pillow"]["status"])
        self.assertEqual(["open", "verify", "open", "load"], events)
        FakeImage.fail_load = True
        with mock.patch.object(tool.importlib, "import_module", side_effect=lambda name: FakeImageModule if name == "PIL.Image" else original_tool_import(name)):
            with self.assertRaisesRegex(tool.ToolError, "forged pixel stream"):
                tool.png_audit(png, 3, 2)
        original_artifact_import = artifacts.importlib.import_module
        with mock.patch.object(artifacts.importlib, "import_module", side_effect=lambda name: FakeImageModule if name == "PIL.Image" else original_artifact_import(name)):
            with self.assertRaisesRegex(ValueError, "forged pixel stream"):
                artifacts.check_png(png, [])
        FakeImage.fail_load = False
        def missing(name):
            if name == "PIL.Image": raise ImportError("synthetic missing Pillow")
            return original_tool_import(name)
        with mock.patch.object(tool.importlib, "import_module", side_effect=missing):
            report = tool.png_audit(png, 3, 2)
        self.assertEqual("unavailable", report["pillow"]["status"])
        self.assertIn("not performed", report["warnings"][0])
        warnings = []
        with mock.patch.object(artifacts.importlib, "import_module", side_effect=missing):
            self.assertEqual((3, 2, None), artifacts.check_png(png, warnings))
        self.assertIn("not performed", warnings[0])

    def test_synthetic_pdf_page_count_mediabox_and_unavailable_warning(self):
        """Synthetic real/forge PDF: recognized multipage/wrong MediaBox fail; unknown does not."""
        one_page = self.root / "one.pdf"
        two_pages = self.root / "two.pdf"
        one_page.write_bytes(synthetic_pdf())
        two_pages.write_bytes(synthetic_pdf(page_count=2))
        def fake_pypdf(count, width=640, height=420):
            page = types.SimpleNamespace(mediabox=types.SimpleNamespace(width=width, height=height))
            return types.SimpleNamespace(PdfReader=lambda path: types.SimpleNamespace(pages=[page] * count))
        original_tool_import = tool.importlib.import_module
        with mock.patch.object(tool.importlib, "import_module", side_effect=lambda name: fake_pypdf(1) if name == "pypdf" else original_tool_import(name)):
            report = tool.pdf_audit(one_page, 640, 420)
        self.assertEqual(1, report["page_count"])
        self.assertEqual(640, report["page_width"])
        with mock.patch.object(tool.importlib, "import_module", side_effect=lambda name: fake_pypdf(2) if name == "pypdf" else original_tool_import(name)):
            with self.assertRaisesRegex(tool.ToolError, "exactly one page"):
                tool.pdf_audit(two_pages, 640, 420)
            with self.assertRaisesRegex(tool.ToolError, "exactly one page"):
                tool.pdf_audit(one_page, 640, 420)
        with mock.patch.object(tool.importlib, "import_module", side_effect=lambda name: fake_pypdf(1, 320, 210) if name == "pypdf" else original_tool_import(name)):
            with self.assertRaisesRegex(tool.ToolError, "does not match"):
                tool.pdf_audit(one_page, 640, 420)
        original_artifact_import = artifacts.importlib.import_module
        with mock.patch.object(artifacts.importlib, "import_module", side_effect=lambda name: fake_pypdf(2) if name == "pypdf" else original_artifact_import(name)):
            with self.assertRaisesRegex(ValueError, "exactly one page"):
                artifacts.check_pdf(two_pages, (640, 420), [])
        unreadable = types.SimpleNamespace(PdfReader=mock.Mock(side_effect=ValueError("synthetic unrecognized pages")))
        warnings = []
        with mock.patch.object(artifacts.importlib, "import_module", side_effect=lambda name: unreadable if name == "pypdf" else original_artifact_import(name)), mock.patch.object(artifacts.shutil, "which", return_value=None):
            report = artifacts.check_pdf(one_page, (640, 420), warnings)
        self.assertEqual("unavailable", report["status"])
        self.assertTrue(any("unknown metadata is not a page-count failure" in warning for warning in warnings))
        def missing(name):
            if name == "pypdf": raise ImportError("synthetic missing pypdf")
            return original_tool_import(name)
        with mock.patch.object(tool.importlib, "import_module", side_effect=missing), mock.patch.object(tool.shutil, "which", return_value=None):
            report = tool.pdf_audit(one_page, 640, 420)
        self.assertEqual("unavailable", report["status"])
        self.assertIsNone(report["page_count"])
        self.assertIn("visual review", report["warnings"][-1])
        warnings = []
        with mock.patch.object(artifacts.importlib, "import_module", side_effect=missing), mock.patch.object(artifacts.shutil, "which", return_value=None):
            report = artifacts.check_pdf(one_page, (640, 420), warnings)
        self.assertEqual("unavailable", report["status"])
        self.assertTrue(any("rendered-page review" in warning for warning in warnings))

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
