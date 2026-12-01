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

    def test_cli_and_unavailable_renderer_are_honest(self):
        ir_path = self.write_ir()
        completed = subprocess.run([sys.executable, str(TOOL_PATH), "validate-ir", "--ir", str(ir_path)], capture_output=True, text=True, check=False)
        self.assertEqual(0, completed.returncode, completed.stderr)
        missing = tool.discover_renderer("definitely-not-a-renderer")
        self.assertIsNone(missing["name"])
        self.assertTrue(missing["attempted"])

    def test_svg_internal_ids_unresolved_markers_and_xml_characters(self):
        collision = copy.deepcopy(self.ir)
        rename = {"E_A": "arrow", "E_B": "layer-entities"}
        for entity in collision["entities"]:
            entity["id"] = rename.get(entity["id"], entity["id"])
        for attr in collision["attributes"]:
            attr["entity_id"] = rename.get(attr["entity_id"], attr["entity_id"])
        for rel in collision["relations"]:
            for key in ("parent", "from", "to"):
                if key in rel:
                    rel[key] = rename.get(rel[key], rel[key])
            for key in ("children", "members"):
                if key in rel:
                    rel[key] = [rename.get(item, item) for item in rel[key]]
        collision_path = self.write_ir("internal_ids.json", collision)
        tool.render(collision_path, self.root / "internal_ids", "schematic", renderer="fallback")
        svg = (self.root / "internal_ids" / "schematic.svg").read_bytes()
        root = ET.fromstring(svg)
        ids = [node.get("id") for node in root.iter() if node.get("id")]
        self.assertEqual(len(ids), len(set(ids)))
        design = json.loads((self.root / "internal_ids" / "design_audit.json").read_text(encoding="utf-8"))
        self.assertEqual("pass", design["status"], design["issues"])

        broken = svg.replace(b'id="_arrow"', b'id="_missing-arrow"', 1)
        with self.assertRaises(tool.ToolError):
            tool.audit_svg(broken, 960, 540, ["arrow", "layer-entities"])

        invalid = copy.deepcopy(self.ir)
        next(item for item in invalid["relations"] if item["id"] == "R_CAUSE")["label"] = "bad\x01label"
        invalid_path = self.write_ir("invalid_xml.json", invalid)
        with self.assertRaises(tool.ToolError):
            tool.validate_ir(invalid, invalid_path.parent)

    def test_parallel_connectors_attach_to_diagonal_boundaries(self):
        diagonal = copy.deepcopy(self.ir)
        diagonal["relations"] = [item for item in diagonal["relations"] if item["type"] in {"upstream", "causal", "temporal"}]
        positions = {"E_A": (40, 90), "E_B": (360, 300), "E_C": (600, 90)}
        for entity in diagonal["entities"]:
            x, y = positions[entity["id"]]
            entity["layout"] = {"x": x, "y": y, "width": 100, "height": 60}
        diagonal_path = self.write_ir("diagonal.json", diagonal)
        model = tool.validate_ir(diagonal, diagonal_path.parent)
        boxes, _ = tool.compute_layout(diagonal, model)
        for rel in model["relations"].values():
            start, end, _ = tool.relation_geometry(rel, boxes, tool.directed_offset(rel, model))
            for point, eid in ((start, rel["from"]), (end, rel["to"])):
                box = boxes[eid]
                x, y = point
                on_vertical = abs(x - box["x"]) < 1e-6 or abs(x - box["x"] - box["width"]) < 1e-6
                on_horizontal = abs(y - box["y"]) < 1e-6 or abs(y - box["y"] - box["height"]) < 1e-6
                self.assertTrue(on_vertical or on_horizontal, (rel["id"], eid, point, box))

    def test_fallback_exports_keep_relation_labels_legend_and_background(self):
        exported = copy.deepcopy(self.ir)
        exported["canvas"]["background"] = "#102030"
        next(item for item in exported["relations"] if item["id"] == "R_CAUSE")["label"] = "activates"
        exported_path = self.write_ir("fallback_content.json", exported)
        model = tool.validate_ir(exported, exported_path.parent)
        boxes, attrs = tool.compute_layout(exported, model)
        _, non_ascii = tool.raster_render(exported, model, boxes, attrs)
        pdf, non_latin = tool.pdf_render(exported, model, boxes, attrs)
        self.assertFalse(non_ascii)
        self.assertFalse(non_latin)
        self.assertIn(b"(activates) Tj", pdf)
        self.assertIn(b"(Relation grammar) Tj", pdf)
        self.assertIn(b"0.0627451 0.12549 0.188235 rg", pdf)
        rectangles = [line for line in pdf.splitlines() if line.endswith(b" re B")]
        self.assertTrue(rectangles)
        self.assertTrue(all(line.startswith(b"[] 0 d") for line in rectangles), rectangles)
        headers, items = tool.legend_layout(exported, model)
        for entry in headers + items:
            self.assertTrue(all(char.upper() in tool.FONT for char in entry["text"]), entry["text"])

        next(item for item in exported["relations"] if item["id"] == "R_CAUSE")["label"] = "\u6fc0\u6d3b"
        _, non_ascii = tool.raster_render(exported, model, boxes, attrs)
        _, non_latin = tool.pdf_render(exported, model, boxes, attrs)
        self.assertTrue(non_ascii)
        self.assertTrue(non_latin)

    def test_unspecified_causal_legend_is_explicit(self):
        unspecified = copy.deepcopy(self.ir)
        next(item for item in unspecified["relations"] if item["id"] == "R_CAUSE")["polarity"] = "unspecified"
        unspecified["uncertainties"] = [{"id": "U_POLARITY", "kind": "ambiguity", "message": "Synthetic polarity is unresolved.", "element_ids": ["R_CAUSE"], "source_refs": []}]
        _, output = self.render("unspecified", unspecified)
        root = ET.parse(output / "schematic.svg").getroot()
        legend = next(node for node in root.iter() if node.get("data-relation-type") == "causal" and node.get("id", "").startswith("_legend-"))
        self.assertIn("unspecified", "".join(legend.itertext()))

    def test_entity_stroke_clipping_is_detected(self):
        clipped = copy.deepcopy(self.ir)
        clipped["relations"] = []
        for index, entity in enumerate(clipped["entities"]):
            entity["layout"] = {"x": 0 if index == 0 else 220 + index * 150, "y": 100, "width": 120, "height": 70}
        clipped_path = self.write_ir("clipped.json", clipped)
        tool.render(clipped_path, self.root / "clipped", "schematic", renderer="fallback")
        report = tool.design_audit(clipped_path, self.root / "clipped" / "schematic.svg")
        self.assertIn("entity_stroke_clipped", {item["code"] for item in report["issues"]})

    def test_local_edit_checks_expected_old_value_and_preserves_source(self):
        edited_ir = copy.deepcopy(self.ir)
        next(item for item in edited_ir["relations"] if item["id"] == "R_CAUSE")["label"] = "activates"
        _, before = self.render("local_before", edited_ir)
        before_svg = before / "schematic.svg"
        original = before_svg.read_bytes()
        output = self.root / "local_after.svg"
        output.write_bytes(b"sentinel")
        audit = self.root / "local_edit.json"
        with self.assertRaises(tool.ToolError):
            tool.local_edit(before_svg, output, "R_CAUSE", "wrong old value", "stimulates", "1", "2", "synthetic wording edit", "S1 synthetic evidence", audit)
        self.assertEqual(b"sentinel", output.read_bytes())
        self.assertEqual(original, before_svg.read_bytes())

        report = tool.local_edit(before_svg, output, "R_CAUSE", "activates", "stimulates", "1", "2", "synthetic wording edit", "S1 synthetic evidence", audit)
        self.assertEqual("pass", report["status"])
        self.assertTrue(report["all_other_bytes_preserved"])
        self.assertEqual(original, before_svg.read_bytes())
        root = ET.parse(output).getroot()
        group = next(node for node in root.iter() if node.get("id") == "R_CAUSE")
        self.assertEqual("2", group.get("data-version"))
        self.assertIn("stimulates", "".join(group.itertext()))

        cli_output = self.root / "local_cli.svg"
        cli_audit = self.root / "local_cli.json"
        completed = subprocess.run([sys.executable, str(TOOL_PATH), "local-edit", "--input", str(before_svg), "--output", str(cli_output), "--element-id", "R_CAUSE", "--expected-old", "activates", "--new-text", "stimulates", "--expected-version", "1", "--new-version", "2", "--rationale", "synthetic wording edit", "--evidence", "S1 synthetic evidence", "--audit", str(cli_audit)], capture_output=True, text=True, check=False)
        self.assertEqual(0, completed.returncode, completed.stderr)
        self.assertEqual(output.read_bytes(), cli_output.read_bytes())

    def test_failed_render_preserves_previous_bundle(self):
        ir_path, output = self.render("transaction")
        names = ("schematic.svg", "schematic.png", "schematic.pdf", "export_audit.json", "design_audit.json")
        before = {name: hashlib.sha256((output / name).read_bytes()).hexdigest() for name in names}
        changed = copy.deepcopy(self.ir)
        next(item for item in changed["relations"] if item["id"] == "R_CAUSE")["label"] = "changed but not publishable"
        changed_path = self.write_ir("transaction_changed.json", changed)
        with self.assertRaises(tool.ToolError):
            tool.render(changed_path, output, "schematic", renderer="definitely-not-a-renderer")
        after = {name: hashlib.sha256((output / name).read_bytes()).hexdigest() for name in names}
        self.assertEqual(before, after)
        failure = json.loads((output / "schematic.render_failure.json").read_text(encoding="utf-8"))
        self.assertEqual("failed", failure["status"])
        self.assertEqual(before, failure["preserved_existing"])

    def test_pdf_visual_region_locator_and_bounds(self):
        visual = copy.deepcopy(self.ir)
        pdf_path = self.root / "source.pdf"
        pdf_path.write_bytes(b"%PDF-1.4\nsynthetic visual source\n%%EOF\n")
        extraction = {"source_path": "source.pdf", "source_sha256": hashlib.sha256(pdf_path.read_bytes()).hexdigest(), "pages": [""], "page_sizes": [{"width": 200, "height": 100, "unit": "pt"}]}
        extraction_path = self.root / "source.pages.json"
        extraction_path.write_text(json.dumps(extraction), encoding="utf-8")
        visual["sources"].append({"id": "S2", "path": "source.pdf", "sha256": extraction["source_sha256"], "media_type": "application/pdf", "source_version": None})
        visual["entities"][0]["source_refs"] = [{"source_id": "S2", "locator": {"kind": "pdf_page_region", "page": 1, "bbox": [10, 20, 100, 80], "coordinate_origin": "top_left", "extraction_path": "source.pages.json", "extraction_sha256": hashlib.sha256(extraction_path.read_bytes()).hexdigest(), "extractor": "synthetic test extractor", "command": "synthetic test command"}}]
        visual_path = self.write_ir("visual_region.json", visual)
        tool.validate_ir(visual, visual_path.parent)
        visual["entities"][0]["source_refs"][0]["locator"]["bbox"] = [10, 20, 201, 80]
        with self.assertRaises(tool.ToolError):
            tool.validate_ir(visual, visual_path.parent)
    def test_result_contract_roundtrip_and_artifact_binding(self):
        _, output = self.render("contract")
        case_path = SKILL_DIR / "examples" / "synthetic" / "case.json"
        result_path = self.root / "result.json"
        tool.init_result(case_path, result_path)
        result = json.loads(result_path.read_text(encoding="utf-8"))
        result.update({"editable_source": str(output / "schematic.svg"), "png_export": str(output / "schematic.png"), "pdf_export": str(output / "schematic.pdf"), "status": "complete", "uncertainties": []})
        result["source_change_export_records"]["audit_path"] = str(output / "export_audit.json")
        result_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
        tool.audit_result(case_path, result_path, output)

        missing = copy.deepcopy(result)
        del missing["source_change_export_records"]["audit_path"]
        result_path.write_text(json.dumps(missing), encoding="utf-8")
        with self.assertRaises(tool.ToolError):
            tool.audit_result(case_path, result_path, output)
        result_path.write_text(json.dumps(result), encoding="utf-8")

        outside = self.root / "outside.png"
        outside.write_bytes((output / "schematic.png").read_bytes())
        audit_path = output / "export_audit.json"
        audit = json.loads(audit_path.read_text(encoding="utf-8"))
        original_path = audit["artifacts"]["png"]["path"]
        audit["artifacts"]["png"]["path"] = str(outside)
        audit_path.write_text(json.dumps(audit), encoding="utf-8")
        with self.assertRaises(tool.ToolError):
            tool.audit_result(case_path, result_path, output)
        audit["artifacts"]["png"]["path"] = original_path
        audit_path.write_text(json.dumps(audit), encoding="utf-8")


if __name__ == "__main__":
    unittest.main(verbosity=2)
