#!/usr/bin/env python3
"""SYNTHETIC graphical-abstract tests only; no official case, answer, or score."""
from __future__ import annotations

import copy
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
import xml.etree.ElementTree as ET

SKILL_DIR = Path(__file__).resolve().parents[1]


def load_module(name, filename):
    spec = importlib.util.spec_from_file_location(name, SKILL_DIR / "scripts" / filename)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


svg_validator = load_module("graphical_validate_svg", "validate_svg.py")
ir_validator = load_module("graphical_validate_ir", "validate_ir.py")


def synthetic_svg(ir):
    """Build an editable synthetic SVG with explicit mapping/legend metadata."""
    root = ET.Element("svg", {"width": "1200", "height": "675", "viewBox": "0 0 1200 675"})
    layers = {name: ET.SubElement(root, "g", {"id": name}) for name in ("layer-panels", "layer-arrows", "layer-labels", "layer-legend")}
    for panel in ir["panels"]:
        group = ET.SubElement(layers["layer-panels"], "g", {"id": "panel-" + panel["id"], "data-source-ids": "SYNTH_SOURCE"})
        ET.SubElement(group, "text", {"x": "10", "y": "20"}).text = panel["title"]
    mapping = ir["data_mappings"][0]
    mapping_id = mapping.get("id", mapping["element_id"] + ":" + mapping["evidence_id"])
    for visual in ir["visual_elements"]:
        attributes = {"id": "visual-" + visual["id"], "data-source-ids": "SYNTH_SOURCE", "data-encoding": visual["encoding"]}
        if visual["encoding"] == "quantitative":
            attributes.update({"data-mapping-ids": mapping_id, "data-channel": visual["visual_channel"]})
        group = ET.SubElement(layers["layer-labels"], "g", attributes)
        ET.SubElement(group, "text").text = "2 synthetic-unit" if visual["encoding"] == "quantitative" else "SYNTHETIC schematic"
    legend = ET.SubElement(layers["layer-legend"], "g", {"id": "legend-LG_SYNTHETIC"})
    ET.SubElement(legend, "text").text = "Synthetic signal (synthetic-unit)"
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


class GraphicalAbstractMappingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="synthetic-graphical-abstract-test-")
        self.root_dir = Path(self.temp.name)
        self.ir = json.loads((SKILL_DIR / "examples" / "synthetic_minimal.json").read_text(encoding="utf-8"))
        self.svg = synthetic_svg(self.ir)

    def tearDown(self):
        self.temp.cleanup()

    def mapping_errors(self, svg=None, ir=None):
        return svg_validator.validate_data_mappings(ET.fromstring(svg or self.svg), ir or self.ir)

    def test_synthetic_explicit_mapping_channel_legend_unit_pass(self):
        errors, warnings = ir_validator.validate(self.ir)
        self.assertEqual([], errors)
        self.assertEqual([], warnings)
        self.assertEqual([], self.mapping_errors())
        svg_path = self.root_dir / "synthetic.svg"
        ir_path = self.root_dir / "synthetic.json"
        svg_path.write_bytes(self.svg)
        ir_path.write_text(json.dumps(self.ir), encoding="utf-8")
        self.assertEqual(0, svg_validator.main([str(svg_path), "--ir", str(ir_path), "--expect-width", "1200", "--expect-height", "675"]))

    def test_synthetic_legacy_declared_field_alias_remains_compatible(self):
        legacy = copy.deepcopy(self.ir)
        del legacy["data_mappings"][0]["id"]
        legacy_svg = synthetic_svg(legacy)
        self.assertEqual([], self.mapping_errors(legacy_svg, legacy))
        self.assertEqual([], ir_validator.validate(legacy)[0])

    def test_synthetic_mapping_channel_legend_and_unit_forgeries_fail(self):
        cases = []
        root = ET.fromstring(self.svg)
        visual = next(node for node in root.iter() if node.get("id") == "visual-V_RESULT")
        visual.set("data-mapping-ids", "DM_UNKNOWN")
        cases.append(("unknown mapping", ET.tostring(root), "data-mapping-ids"))
        root = ET.fromstring(self.svg)
        visual = next(node for node in root.iter() if node.get("id") == "visual-V_RESULT")
        visual.set("data-channel", "position")
        cases.append(("wrong channel", ET.tostring(root), "data-channel"))
        root = ET.fromstring(self.svg)
        legend = next(node for node in root.iter() if node.get("id") == "legend-LG_SYNTHETIC")
        next(node for node in legend.iter() if node.tag == "text").text = "Wrong label (synthetic-unit)"
        cases.append(("wrong legend", ET.tostring(root), "must visibly contain label"))
        root = ET.fromstring(self.svg)
        for node in root.iter():
            if node.tag == "text" and node.text and "synthetic-unit" in node.text:
                node.text = node.text.replace("synthetic-unit", "").replace("()", "").strip()
        cases.append(("hidden unit", ET.tostring(root), "not visibly shown"))
        for name, forged, expected in cases:
            with self.subTest(synthetic_case=name):
                errors = self.mapping_errors(forged)
                self.assertTrue(any(expected in error for error in errors), errors)

    def test_synthetic_schematic_cannot_masquerade_as_quantitative(self):
        root = ET.fromstring(self.svg)
        visual = next(node for node in root.iter() if node.get("id") == "visual-V_METHOD")
        visual.set("data-mapping-ids", "DM_SYNTH_RESULT")
        visual.set("data-value", "2")
        visual.set("data-unit", "synthetic-unit")
        errors = self.mapping_errors(ET.tostring(root))
        self.assertTrue(any("schematic visual must not have data-mapping-ids" in error for error in errors), errors)
        self.assertTrue(any("must not masquerade" in error for error in errors), errors)
        root = ET.fromstring(self.svg)
        visual = next(node for node in root.iter() if node.get("id") == "visual-V_METHOD")
        visual.set("data-encoding", "quantitative")
        errors = self.mapping_errors(ET.tostring(root))
        self.assertTrue(any("data-encoding differs" in error for error in errors), errors)


if __name__ == "__main__":
    unittest.main(verbosity=2)
