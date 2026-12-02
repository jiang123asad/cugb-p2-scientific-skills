#!/usr/bin/env python3
"""Synthetic tests for the pathway engine, IR validator and SVG contract.

Everything here uses the bundled synthetic fixture or an in-memory variant of
it. These tests prove software behaviour (layout determinism, geometry audit,
cycle handling, export failure paths). They do not prove biological correctness
and they are not official case results.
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

import engine  # noqa: E402
import layout_proof  # noqa: E402
import validate_ir  # noqa: E402
import validate_svg  # noqa: E402

EXAMPLE = ROOT / "examples" / "synthetic_minimal.json"


def load_example():
    return json.loads(EXAMPLE.read_text(encoding="utf-8"))


def local(tag):
    return tag.rsplit("}", 1)[-1]


class TextMetricsTests(unittest.TestCase):
    def test_measure_is_monotonic_in_length(self):
        short = engine.measure("ABC", 12)
        long = engine.measure("ABCDEF", 12)
        self.assertLess(short, long)

    def test_wide_glyphs_are_wider_than_narrow_ones(self):
        self.assertGreater(engine.measure("WW", 12), engine.measure("ii", 12))
        self.assertGreater(engine.measure("细胞", 12), engine.measure("ab", 12))

    def test_wrap_preserves_every_character(self):
        text = "Extracellular signal-regulated kinase cascade"
        for width in (40, 70, 110, 200):
            lines = engine.wrap_text(text, width, 12)
            self.assertEqual("".join(lines).split(), text.split())
            self.assertGreaterEqual(len(lines), 1)

    def test_wrap_hard_splits_an_unbreakable_token(self):
        lines = engine.wrap_text("SUPERCALIFRAGILISTICEXPIALIDOCIOUS", 60, 12)
        self.assertGreater(len(lines), 1)
        self.assertEqual("".join(lines), "SUPERCALIFRAGILISTICEXPIALIDOCIOUS")

    def test_wrap_handles_cjk_without_spaces(self):
        lines = engine.wrap_text("细胞外信号调节激酶级联反应通路", 60, 12)
        self.assertGreater(len(lines), 1)
        self.assertEqual("".join(lines), "细胞外信号调节激酶级联反应通路")


class LayoutTests(unittest.TestCase):
    def setUp(self):
        self.ir = load_example()
        self.layout = engine.PathwayLayout(copy.deepcopy(self.ir), {})

    def test_band_order_follows_the_compartment_spine(self):
        self.assertEqual(
            [band.id for band in self.layout.bands],
            ["extracellular", "membrane", "cytosol", "nucleus"],
        )

    def test_every_entity_and_edge_is_placed(self):
        self.assertEqual(len(self.layout.nodes), 8)
        self.assertEqual(len(self.layout.edges), 9)

    def test_membrane_receptor_spans_its_band(self):
        node = self.layout.nodes["receptor-r"]
        band = self.layout.band_by_id["membrane"]
        self.assertEqual(node.kind, "receptor")
        self.assertLess(node.box.y, band.box.y)
        self.assertGreater(node.box.bottom, band.box.bottom)

    def test_bound_pair_shares_a_column(self):
        self.assertEqual(self.layout.nodes["ligand-s"].rank, self.layout.nodes["receptor-r"].rank)

    def test_cycle_does_not_collapse_the_chain(self):
        ranks = [self.layout.nodes[key].rank for key in ("receptor-r", "adaptor-a", "kinase-k", "tf-t", "gene-g")]
        self.assertEqual(ranks, sorted(ranks))
        self.assertEqual(len(set(ranks)), len(ranks))

    def test_parallel_branch_gets_its_own_row(self):
        kinase = self.layout.nodes["kinase-k"]
        repressor = self.layout.nodes["repressor-i"]
        self.assertEqual(kinase.rank, repressor.rank)
        self.assertNotAlmostEqual(kinase.box.cy, repressor.box.cy, places=1)

    def test_no_measured_geometry_violations(self):
        report = self.layout.report()
        self.assertEqual(report["violation_counts"], {}, report["violations"][:5])

    def test_layout_is_deterministic(self):
        again = engine.PathwayLayout(copy.deepcopy(self.ir), {})
        first = [n.box.as_list() for n in self.layout.nodes.values()]
        second = [n.box.as_list() for n in again.nodes.values()]
        self.assertEqual(first, second)

    def test_legend_is_generated_from_the_mappings(self):
        self.assertTrue(self.layout.legend_box is not None)
        titles = [group.title for group in self.layout.legend_groups]
        self.assertEqual(len(titles), len(set(titles)), "legend headings must not repeat")
        items = sum(len(group.items) for group in self.layout.legend_groups)
        self.assertEqual(items, 4)

    def test_missing_location_is_reported_not_guessed(self):
        ir = copy.deepcopy(self.ir)
        ir["locations"] = [loc for loc in ir["locations"] if loc["entity_id"] != "tf-t"]
        layout = engine.PathwayLayout(ir, {})
        self.assertTrue(any("no evidenced location" in note for note in layout.notes))

    def test_layout_band_override_is_honoured(self):
        ir = copy.deepcopy(self.ir)
        ir["layout"] = {"bands": ["nucleus", "cytosol", "membrane", "extracellular"]}
        layout = engine.PathwayLayout(ir, {})
        self.assertEqual(layout.bands[0].id, "nucleus")
        self.assertEqual(layout.bands[-1].id, "extracellular")


class CanvasTests(unittest.TestCase):
    def test_pixel_and_physical_units(self):
        self.assertEqual(engine.parse_length("1200")[0], 1200)
        self.assertAlmostEqual(engine.parse_length("180mm")[0], 180 * 96 / 25.4, places=3)
        self.assertAlmostEqual(engine.parse_length("6in")[0], 576, places=3)

    def test_literal_is_preserved_for_the_svg_root(self):
        value, literal = engine.parse_length("180mm")
        self.assertEqual(literal, "180mm")
        self.assertGreater(value, 0)

    def test_small_canvas_still_produces_a_layout(self):
        ir = load_example()
        ir["canvas"] = {"width": "640", "height": "480", "viewBox": "0 0 640 480"}
        layout = engine.PathwayLayout(ir, {})
        for node in layout.nodes.values():
            self.assertGreaterEqual(node.box.x, 0)
            self.assertLessEqual(node.box.right, 640.5)
            self.assertLessEqual(node.box.bottom, 480.5)


class SvgContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ir = load_example()
        cls.layout = engine.PathwayLayout(copy.deepcopy(cls.ir), {})
        cls.svg = engine.render_svg(cls.layout, {"title": "synthetic"})
        cls.root = ET.fromstring(cls.svg)

    def test_required_layers_exist(self):
        ids = {element.get("id") for element in self.root.iter()}
        for layer in ("layer-compartments", "layer-membranes", "layer-entities",
                      "layer-edges", "layer-labels", "layer-legend"):
            self.assertIn(layer, ids)

    def test_entity_groups_carry_kind_label_and_provenance(self):
        by_id = {element.get("id"): element for element in self.root.iter()}
        group = by_id["entity-kinase-k"]
        self.assertEqual(group.get("data-kind"), "protein")
        self.assertEqual(group.get("data-label"), "SYN_KINASE_K")
        self.assertTrue(group.get("data-source-ids"))

    def test_inhibition_uses_a_bar_marker(self):
        markers = {element.get("id"): element for element in self.root.iter()
                   if local(element.tag) == "marker"}
        by_id = {element.get("id"): element for element in self.root.iter()}
        group = by_id["edge-e-inh-repressor-kinase"]
        path = next(element for element in group if local(element.tag) == "path"
                    and element.get("marker-end"))
        marker_id = path.get("marker-end").split("#")[1].rstrip(")")
        self.assertEqual(markers[marker_id].get("data-marker-shape"), "bar")

    def test_undirected_binding_has_no_terminal(self):
        by_id = {element.get("id"): element for element in self.root.iter()}
        group = by_id["edge-e-bind"]
        for element in group:
            self.assertIsNone(element.get("marker-end"))
            self.assertIsNone(element.get("marker-start"))

    def test_svg_passes_the_document_validator(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "figure.svg"
            path.write_text(self.svg, encoding="utf-8")
            root = ET.parse(str(path)).getroot()
            errors = []
            validate_svg.validate_svg_document(root, self.ir, (), "1200", "820", errors)
            self.assertEqual(errors, [])

    def test_svg_has_no_external_dependencies(self):
        self.assertNotIn("<script", self.svg)
        self.assertNotIn("http://", self.svg.replace('xmlns="http://www.w3.org/2000/svg"', ""))


class ValidatorTests(unittest.TestCase):
    def test_example_passes_strict_ir_validation(self):
        self.assertEqual(validate_ir.validate_document(load_example(), strict=True), [])

    def test_family_without_names_is_rejected(self):
        ir = load_example()
        del ir["entities"][5]["names"]
        errors = validate_ir.validate_document(ir)
        self.assertTrue(any("names" in error for error in errors))

    def test_undirected_edge_with_arrow_direction_is_rejected(self):
        ir = load_example()
        ir["edges"][0]["direction"] = "source_to_target"
        errors = validate_ir.validate_document(ir)
        self.assertTrue(any("undirected" in error for error in errors))


class CommandTests(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run([sys.executable, str(SCRIPTS / "pathway.py"), *args],
                              capture_output=True, text=True, timeout=180)

    def test_render_then_check_round_trip(self):
        with tempfile.TemporaryDirectory() as work:
            svg = Path(work) / "p.svg"
            report = Path(work) / "p.json"
            render = self.run_cli("render", "--ir", str(EXAMPLE), "--svg", str(svg),
                                  "--report", str(report), "--strict")
            self.assertEqual(render.returncode, 0, render.stderr)
            self.assertTrue(svg.exists())
            check = self.run_cli("check", "--ir", str(EXAMPLE), "--svg", str(svg),
                                 "--expect-width", "1200", "--expect-height", "820",
                                 "--strict-ir", "--output", str(Path(work) / "v.json"))
            self.assertEqual(check.returncode, 0, check.stderr)

    def test_check_fails_on_a_missing_label(self):
        with tempfile.TemporaryDirectory() as work:
            svg = Path(work) / "p.svg"
            engine.build(str(EXAMPLE))
            svg.write_text(engine.build(str(EXAMPLE))[0].replace("SYN_KINASE_K", "SOMETHING_ELSE"),
                           encoding="utf-8")
            check = self.run_cli("check", "--ir", str(EXAMPLE), "--svg", str(svg))
            self.assertEqual(check.returncode, 1)
            self.assertIn("data-label", check.stderr)

    def test_export_reports_a_blocker_without_a_renderer(self):
        with tempfile.TemporaryDirectory() as work:
            svg = Path(work) / "p.svg"
            svg.write_text(engine.build(str(EXAMPLE))[0], encoding="utf-8")
            original = sys.modules["pathway"] if "pathway" in sys.modules else None
            import pathway  # noqa: F401  (imported here so discovery works)
            saved = pathway.discover_renderer
            pathway.discover_renderer = lambda prefer="auto": None
            try:
                code = pathway.main(["export", "--svg", str(svg), "--png", str(Path(work) / "p.png")])
            finally:
                pathway.discover_renderer = saved
            self.assertEqual(code, 2)

    def test_all_returns_nonzero_when_exports_are_unavailable(self):
        with tempfile.TemporaryDirectory() as work:
            import pathway

            saved = pathway.discover_renderer
            pathway.discover_renderer = lambda prefer="auto": None
            try:
                code = pathway.main(["all", "--ir", str(EXAMPLE), "--outdir", work])
            finally:
                pathway.discover_renderer = saved
            self.assertNotEqual(code, 0)
            self.assertTrue((Path(work) / "pathway.svg").exists())
            self.assertFalse((Path(work) / "pathway.png").exists())
            self.assertFalse((Path(work) / "pathway.pdf").exists())
            report = json.loads((Path(work) / "verification_report.json").read_text(encoding="utf-8"))
            self.assertEqual(report["status"], "failed")
            self.assertTrue(any("missing png" in error for error in report["errors"]))
            self.assertTrue(any("missing pdf" in error for error in report["errors"]))

    def test_check_uses_ir_canvas_without_hardcoded_dimensions(self):
        with tempfile.TemporaryDirectory() as work:
            ir = load_example()
            ir["canvas"] = {"width": "900", "height": "600", "viewBox": "0 0 900 600"}
            ir_path = Path(work) / "ir.json"
            ir_path.write_text(json.dumps(ir), encoding="utf-8")
            svg = Path(work) / "p.svg"
            render = self.run_cli("render", "--ir", str(ir_path), "--svg", str(svg), "--strict")
            self.assertEqual(render.returncode, 0, render.stderr)
            check = self.run_cli("check", "--ir", str(ir_path), "--svg", str(svg), "--strict-ir")
            self.assertEqual(check.returncode, 0, check.stderr)

    def test_check_fails_when_a_bundled_validator_is_missing(self):
        with tempfile.TemporaryDirectory() as work:
            import pathway

            svg = Path(work) / "p.svg"
            svg.write_text(engine.build(str(EXAMPLE))[0], encoding="utf-8")
            saved_ir, saved_svg = pathway.ir_validator, pathway.svg_validator
            pathway.ir_validator = None
            pathway.svg_validator = None
            try:
                code = pathway.main(["check", "--ir", str(EXAMPLE), "--svg", str(svg)])
            finally:
                pathway.ir_validator, pathway.svg_validator = saved_ir, saved_svg
            self.assertEqual(code, 1)

    def test_export_requires_at_least_one_target(self):
        with tempfile.TemporaryDirectory() as work:
            import pathway

            svg = Path(work) / "p.svg"
            svg.write_text(engine.build(str(EXAMPLE))[0], encoding="utf-8")
            self.assertEqual(pathway.main(["export", "--svg", str(svg)]), 1)

    def test_layout_proof_writes_a_png(self):
        with tempfile.TemporaryDirectory() as work:
            svg = Path(work) / "p.svg"
            svg.write_text(engine.build(str(EXAMPLE))[0], encoding="utf-8")
            png = Path(work) / "p.png"
            width, height = layout_proof.render(svg, png)
            self.assertEqual((width, height), (1200, 820))
            data = png.read_bytes()
            self.assertTrue(data.startswith(b"\x89PNG\r\n\x1a\n"))
            self.assertIn(b"IHDR", data[:32])


if __name__ == "__main__":
    unittest.main(verbosity=2)
