#!/usr/bin/env python3
"""Synthetic regression tests; no official cases, answers, or scores are used."""
from __future__ import annotations

import copy
import binascii
import hashlib
import importlib.util
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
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

    def test_real_pillow_png_decode_is_recorded(self):
        """Exercise the installed Pillow decoder and its persisted audit record."""
        try:
            image_module = tool.importlib.import_module("PIL.Image")
        except (ImportError, OSError) as exc:
            self.skipTest(f"Pillow unavailable: {exc}")
        _, output = self.render("real_pillow")
        audit = json.loads((output / "export_audit.json").read_text(encoding="utf-8"))
        pillow = audit["artifacts"]["png"]["audit"]["pillow"]
        self.assertTrue(pillow["available"])
        self.assertEqual("pass", pillow["status"])
        self.assertEqual("pass", pillow["verify"])
        self.assertEqual("pass", pillow["reopen_full_load"])
        self.assertEqual("pass", pillow["dimensions"])
        self.assertEqual(getattr(image_module, "__version__", "unknown"), pillow["version"])
        self.assertNotIn("non_ascii_replaced", audit)
        self.assertNotIn("content_complete", audit)

    def test_corrupt_png_pillow_decode_only_records_warning(self):
        """A CRC-valid interlace/header mismatch survives stdlib checks but not Pillow load."""
        try:
            tool.importlib.import_module("PIL.Image")
        except (ImportError, OSError) as exc:
            self.skipTest(f"Pillow unavailable: {exc}")
        _, valid_output = self.render("valid_for_corruption")
        damaged = bytearray((valid_output / "schematic.png").read_bytes())
        damaged[28] = 1  # Claim Adam7 while retaining the original non-interlaced stream.
        damaged[29:33] = struct.pack(">I", binascii.crc32(damaged[12:29]) & 0xFFFFFFFF)
        with mock.patch.object(tool, "raster_render", return_value=(bytes(damaged), False)):
            _, output = self.render("corrupt_pillow")
        audit = json.loads((output / "export_audit.json").read_text(encoding="utf-8"))
        pillow = audit["artifacts"]["png"]["audit"]["pillow"]
        self.assertEqual("warning", pillow["status"])
        self.assertIn("verify/reopen/load failed", pillow["warning"])
        self.assertIn("independent full image decoding was not confirmed", pillow["limitation"])
        self.assertIn(pillow["warning"], audit["warnings"])
        self.assertEqual([], audit["errors"])
        self.assertEqual("pass_with_limits", audit["status"])
        self.assertNotIn("non_ascii_replaced", audit)
        self.assertNotIn("content_complete", audit)

    def test_cli_and_unavailable_renderer_are_honest(self):
        ir_path = self.write_ir()
        completed = subprocess.run([sys.executable, str(TOOL_PATH), "validate-ir", "--ir", str(ir_path)], capture_output=True, text=True, check=False)
        self.assertEqual(0, completed.returncode, completed.stderr)
        missing = tool.discover_renderer("definitely-not-a-renderer")
        self.assertIsNone(missing["name"])
        self.assertTrue(missing["attempted"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
