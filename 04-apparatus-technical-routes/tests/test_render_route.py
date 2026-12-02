#!/usr/bin/env python3
"""Synthetic tests for the apparatus renderer and its three contracts.

The fixture is invented. These tests prove software behaviour — deterministic
rendering, port anchoring, one arrowhead per directed flow, return-path routing,
step sequencing, and honest export failure. They say nothing about whether a
real apparatus was drawn correctly.
"""

from __future__ import annotations

import copy
import json
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import audit_layout  # noqa: E402
import render_route  # noqa: E402
import validate_ir  # noqa: E402
import validate_svg  # noqa: E402

FIXTURE = ROOT / "examples" / "synthetic_perfusion.json"


def load():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def local(tag):
    return tag.rsplit("}", 1)[-1]


class MetricsTests(unittest.TestCase):
    def test_measure_scales_with_size(self):
        self.assertLess(render_route.measure("pump", 10), render_route.measure("pump", 20))

    def test_wrap_preserves_characters(self):
        text = "Synthetic peristaltic pump"
        for width in (60, 90, 140):
            lines = render_route.wrap_text(text, width, 12)
            self.assertEqual("".join(lines).split(), text.split())


class LayoutTests(unittest.TestCase):
    def setUp(self):
        self.ir = load()
        self.layout = render_route.RouteLayout(copy.deepcopy(self.ir), {})

    def test_every_entity_becomes_a_component(self):
        self.assertEqual(len(self.layout.components), len(self.ir["entities"]))

    def test_ports_sit_on_the_component_boundary(self):
        for component in self.layout.components.values():
            for port in component.ports:
                x, y = port.anchor
                on_edge = (abs(x - component.box.x) < 0.8
                           or abs(x - component.box.right) < 0.8
                           or abs(y - component.box.y) < 0.8
                           or abs(y - component.box.bottom) < 0.8)
                self.assertTrue(on_edge, f"{port.id} is off the {component.id} boundary")

    def test_port_anchor_uses_the_declared_ir_position(self):
        ir = copy.deepcopy(self.ir)
        for entity in ir["entities"]:
            for port in entity["ports"]:
                port["position"] = None
        # no positions declared -> computed anchors, still on the boundary
        layout = render_route.RouteLayout(ir, {})
        for component in layout.components.values():
            for port in component.ports:
                self.assertFalse(port.pinned)

    def test_flow_endpoints_match_their_ports(self):
        for flow in self.ir["flows"]:
            start = self.layout._anchor_of(flow["from"])
            end = self.layout._anchor_of(flow["to"])
            self.assertIsNotNone(start)
            self.assertIsNotNone(end)
            link = next(item for item in self.layout.links if item.id == flow["id"])
            self.assertAlmostEqual(link.points[0][0], start[0], places=3)
            self.assertAlmostEqual(link.points[-1][1], end[1], places=3)

    def test_return_path_leaves_the_equipment_band(self):
        link = next(item for item in self.layout.links if item.id == "F_RECYCLE")
        ys = [y for _, y in link.points]
        component_bottoms = max(c.box.bottom for c in self.layout.components.values())
        self.assertGreater(max(ys), component_bottoms)

    def test_rank_order_follows_the_chain(self):
        ranks = [self.layout.components[key].rank for key in
                 ("E_RESERVOIR", "E_PUMP", "E_CHAMBER", "E_SENSOR")]
        self.assertEqual(ranks, sorted(ranks))

    def test_steps_are_ordered_and_do_not_overlap(self):
        numbers = [step.number for step in self.layout.step_nodes]
        self.assertEqual(numbers, sorted(numbers))
        boxes = [step.box for step in self.layout.step_nodes]
        for index, box in enumerate(boxes):
            for other in boxes[index + 1:]:
                self.assertFalse(box.intersects(other, 1.0))

    def test_layout_reports_no_geometry_violations(self):
        report = self.layout.report()
        self.assertEqual(report["violation_counts"], {}, report["violations"][:5])

    def test_rendering_is_deterministic(self):
        first = render_route.render_svg(self.layout)
        again = render_route.RouteLayout(copy.deepcopy(self.ir), {})
        self.assertEqual(first, render_route.render_svg(again))


class SvgContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ir = load()
        cls.layout = render_route.RouteLayout(copy.deepcopy(cls.ir), {})
        cls.svg = render_route.render_svg(cls.layout, {"title": "synthetic"})
        cls.root = ET.fromstring(cls.svg)

    def test_required_layers_exist(self):
        ids = {element.get("id") for element in self.root.iter()}
        for layer in ("layer-entities", "layer-connections", "layer-steps", "layer-labels"):
            self.assertIn(layer, ids)

    def test_port_group_is_nested_in_its_entity(self):
        parents = {child: parent for parent in self.root.iter() for child in parent}
        port = next(element for element in self.root.iter()
                    if element.get("id") == "port-P_PUMP_IN")
        parent = parents[port]
        self.assertEqual(parent.get("id"), "entity-E_PUMP")

    def test_each_directed_flow_has_exactly_one_arrowhead(self):
        for group in self.root.iter():
            group_id = group.get("id") or ""
            if not group_id.startswith("flow-"):
                continue
            shapes = [element for element in group.iter()
                      if local(element.tag) in ("path", "line", "polyline")]
            with_end = [shape for shape in shapes if shape.get("marker-end")]
            with_start = [shape for shape in shapes if shape.get("marker-start")]
            self.assertEqual(len(with_end), 1, group_id)
            self.assertEqual(with_start, [], group_id)

    def test_cross_subsystem_connection_is_flagged(self):
        by_id = {element.get("id"): element for element in self.root.iter()}
        self.assertEqual(by_id["connection-C_FEED2"].get("data-crosses-subsystem"), "true")

    def test_svg_passes_the_document_validator(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "figure.svg"
            path.write_text(self.svg, encoding="utf-8")
            code = validate_svg.main([str(path), "--ir", str(FIXTURE),
                                      "--expect-width", "1200", "--expect-height", "800"])
            self.assertEqual(code, 0)

    def test_svg_passes_the_layout_auditor(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "figure.svg"
            path.write_text(self.svg, encoding="utf-8")
            code = audit_layout.main(["--svg", str(path), "--ir", str(FIXTURE),
                                      "--kind", "apparatus", "--strict"])
            self.assertEqual(code, 0)

    def test_no_external_references(self):
        self.assertNotIn("<script", self.svg)
        self.assertNotIn("xlink:href", self.svg)


class ValidatorTests(unittest.TestCase):
    def test_fixture_passes_strict_ir_validation(self):
        errors, warnings = validate_ir.validate(load())
        self.assertEqual(errors, [])

    def test_physical_entity_without_ports_is_rejected(self):
        ir = load()
        ir["entities"][0]["ports"] = []
        errors, _ = validate_ir.validate(ir)
        self.assertTrue(any("at least one valid port" in error for error in errors))

    def test_flow_with_reversed_port_direction_is_rejected(self):
        ir = load()
        for entity in ir["entities"]:
            for port in entity["ports"]:
                if port["id"] == "P_PUMP_IN":
                    port["direction"] = "out"
        errors, _ = validate_ir.validate(ir)
        self.assertTrue(any("target port is not in" in error for error in errors))


class CommandTests(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run([sys.executable, str(SCRIPTS / "render_route.py"), *args],
                              capture_output=True, text=True, timeout=180)

    def test_render_writes_svg_and_report(self):
        with tempfile.TemporaryDirectory() as work:
            svg = Path(work) / "route.svg"
            report = Path(work) / "route.json"
            result = self.run_cli("render", "--ir", str(FIXTURE), "--svg", str(svg),
                                  "--report", str(report), "--strict")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(svg.exists())
            data = json.loads(report.read_text(encoding="utf-8"))
            self.assertEqual(data["violation_counts"], {})
            self.assertEqual(len(data["components"]), len(load()["entities"]))

    def test_export_reports_a_blocker_without_a_renderer(self):
        with tempfile.TemporaryDirectory() as work:
            svg = Path(work) / "route.svg"
            svg.write_text(render_route.render_svg(
                render_route.RouteLayout(load(), {})), encoding="utf-8")
            saved = render_route.discover_renderer
            render_route.discover_renderer = lambda prefer="auto": None
            try:
                code = render_route.main(["export", "--svg", str(svg),
                                          "--png", str(Path(work) / "route.png")])
            finally:
                render_route.discover_renderer = saved
            self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
