#!/usr/bin/env python3
"""Synthetic regression tests for package identity, editability, and rollback."""
from __future__ import annotations

import hashlib
import json
import shutil
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock
from xml.etree import ElementTree as ET

import pymupdf
from PIL import Image
from pptx import Presentation
from pptx.chart.data import ChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.enum.shapes import MSO_CONNECTOR
from pptx.presentation import Presentation as PresentationClass
from pptx.util import Inches

from test_production import ADAPT, INSPECT, RENDER, fixture, run, write_json

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import apply_template
import render_deck

P_NS = "http://schemas.openxmlformats.org/presentationml/2006/main"
A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NS = {"p": P_NS, "a": A_NS, "r": R_NS}
for prefix, namespace in NS.items():
    ET.register_namespace(prefix, namespace)


def rewrite_part(pptx_path: Path, part: str, mutate) -> None:
    temporary = pptx_path.with_suffix(".rewrite.pptx")
    with zipfile.ZipFile(pptx_path) as source, zipfile.ZipFile(temporary, "w", zipfile.ZIP_DEFLATED) as target:
        for info in source.infolist():
            data = source.read(info.filename)
            if info.filename == part:
                root = ET.fromstring(data)
                mutate(root)
                data = ET.tostring(root, encoding="utf-8", xml_declaration=True)
            target.writestr(info, data)
    temporary.replace(pptx_path)


def one_slide_plan(root: Path, *, title: str = "Synthetic adapted title") -> Path:
    plan = root / "one_slide_plan.json"
    write_json(plan, {
        "case_id": "synthetic-regression",
        "constraints": {
            "audience": "synthetic reviewers",
            "goal": "exercise editable package adaptation",
            "slide_count": 1,
            "total_seconds": 60,
        },
        "slides": [{
            "slide": 1,
            "source_slide": 1,
            "layout": "Synthetic Evidence",
            "kind": "evidence",
            "title": title,
            "claim": "The synthetic source contains only the stated test objects.",
            "evidence_strength": "direct",
            "planned_seconds": 60,
            "source_locators": [{"source_id": "synthetic-source", "locator": "slide 1"}],
            "speaker_notes": "Describe only the invented test objects.",
            "uncertainty": "Synthetic package test; no scientific inference.",
        }],
    })
    return plan


def shape_ids(pptx_path: Path, slide_number: int = 1) -> list[int]:
    with zipfile.ZipFile(pptx_path) as package:
        root = ET.fromstring(package.read(f"ppt/slides/slide{slide_number}.xml"))
    return [int(node.get("id", "-1")) for node in root.findall(".//p:cNvPr", NS)]


class AdapterRegressionTests(unittest.TestCase):
    def test_copied_shape_id_collision_is_reassigned(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            template = root / "template.pptx"
            template_prs = Presentation()
            template_prs.slide_layouts[1].name = "Synthetic Evidence"
            template_prs.save(template)
            source_path = root / "source.pptx"
            source = Presentation()
            slide = source.slides.add_slide(source.slide_layouts[6])
            textbox = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(4), Inches(1))
            textbox.text = "Synthetic non-placeholder text"
            self.assertEqual(textbox.shape_id, 2, "fixture must collide with the destination title placeholder")
            slide.notes_slide.notes_text_frame.text = "Synthetic notes"
            source.save(source_path)
            output = root / "out"
            result = run([sys.executable, ADAPT, "--plan", one_slide_plan(root), "--template", template, "--starting-deck", source_path, "--output-dir", output])
            self.assertEqual(result.returncode, 0, result.stderr)
            ids = shape_ids(output / "presentation.pptx")
            self.assertEqual(len(ids), len(set(ids)), f"duplicate cNvPr IDs: {ids}")
            final = Presentation(str(output / "presentation.pptx"))
            self.assertIn("Synthetic non-placeholder text", "\n".join(shape.text for shape in final.slides[0].shapes if shape.has_text_frame))

    def test_shape_id_reallocation_remaps_connector_endpoints(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            template = root / "template.pptx"
            template_prs = Presentation()
            template_prs.slide_layouts[1].name = "Synthetic Evidence"
            template_prs.save(template)
            source_path = root / "source.pptx"
            source = Presentation()
            slide = source.slides.add_slide(source.slide_layouts[6])
            first = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(2), Inches(1))
            first.text = "Synthetic connector source"
            second = slide.shapes.add_textbox(Inches(5), Inches(3), Inches(2), Inches(1))
            second.text = "Synthetic connector target"
            connector = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(3), Inches(2), Inches(5), Inches(3))
            connector.begin_connect(first, 0)
            connector.end_connect(second, 0)
            slide.notes_slide.notes_text_frame.text = "Synthetic connector notes"
            source.save(source_path)
            output = root / "out"
            result = run([sys.executable, ADAPT, "--plan", one_slide_plan(root), "--template", template, "--starting-deck", source_path, "--output-dir", output])
            self.assertEqual(result.returncode, 0, result.stderr)
            final = Presentation(str(output / "presentation.pptx"))
            first_final = next(shape for shape in final.slides[0].shapes if shape.has_text_frame and shape.text == "Synthetic connector source")
            second_final = next(shape for shape in final.slides[0].shapes if shape.has_text_frame and shape.text == "Synthetic connector target")
            connector_final = next(shape for shape in final.slides[0].shapes if shape.element.tag == f"{{{P_NS}}}cxnSp")
            start = connector_final.element.find("p:nvCxnSpPr/p:cNvCxnSpPr/a:stCxn", NS)
            end = connector_final.element.find("p:nvCxnSpPr/p:cNvCxnSpPr/a:endCxn", NS)
            self.assertEqual(int(start.get("id")), first_final.shape_id)
            self.assertEqual(int(end.get("id")), second_final.shape_id)
            ids = shape_ids(output / "presentation.pptx")
            self.assertEqual(len(ids), len(set(ids)))

    def test_inspector_rejects_duplicate_shape_ids(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            template, starting, plan, _ = fixture(root)
            output = root / "out"
            result = run([sys.executable, ADAPT, "--plan", plan, "--template", template, "--starting-deck", starting, "--output-dir", output])
            self.assertEqual(result.returncode, 0, result.stderr)
            final = output / "presentation.pptx"

            def duplicate(root_xml: ET.Element) -> None:
                nodes = root_xml.findall(".//p:cNvPr", NS)
                nodes[1].set("id", nodes[0].get("id", "1"))

            rewrite_part(final, "ppt/slides/slide1.xml", duplicate)
            inspected = run([sys.executable, INSPECT, "inspect-pptx", "--pptx", final, "--report", root / "duplicate.json"])
            self.assertNotEqual(inspected.returncode, 0)
            self.assertIn("duplicate", inspected.stderr.lower())

    def test_inspector_rejects_placeholder_type_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            template, starting, plan, _ = fixture(root)
            output = root / "out"
            result = run([sys.executable, ADAPT, "--plan", plan, "--template", template, "--starting-deck", starting, "--output-dir", output])
            self.assertEqual(result.returncode, 0, result.stderr)
            final = output / "presentation.pptx"

            def mismatch(root_xml: ET.Element) -> None:
                title = next(node for node in root_xml.findall(".//p:ph", NS) if node.get("type") in {"title", "ctrTitle"})
                title.set("type", "body")

            rewrite_part(final, "ppt/slides/slide2.xml", mismatch)
            inspected = run([sys.executable, INSPECT, "inspect-pptx", "--pptx", final, "--report", root / "mismatch.json"])
            self.assertEqual(inspected.returncode, 1, inspected.stderr)
            self.assertIn("type", inspected.stderr.lower())

    def test_inspector_rejects_dangling_hyperlink_relationship(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            template, starting, plan, _ = fixture(root)
            output = root / "out"
            result = run([sys.executable, ADAPT, "--plan", plan, "--template", template, "--starting-deck", starting, "--output-dir", output])
            self.assertEqual(result.returncode, 0, result.stderr)
            final = output / "presentation.pptx"

            def dangling(root_xml: ET.Element) -> None:
                link = root_xml.find(".//a:hlinkClick", NS)
                self.assertIsNotNone(link)
                link.set(f"{{{R_NS}}}id", "rIdDoesNotExist")

            rewrite_part(final, "ppt/slides/slide2.xml", dangling)
            inspected = run([sys.executable, INSPECT, "inspect-pptx", "--pptx", final, "--report", root / "dangling.json"])
            self.assertNotEqual(inspected.returncode, 0)
            self.assertIn("rIdDoesNotExist", inspected.stderr)

    def test_additional_placeholder_retains_inherited_geometry(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            template = root / "template.pptx"
            template_prs = Presentation()
            template_prs.slide_layouts[1].name = "Synthetic Evidence"
            template_prs.save(template)
            source_path = root / "source.pptx"
            source = Presentation()
            slide = source.slides.add_slide(source.slide_layouts[3])
            slide.shapes.title.text = "Synthetic two-body source"
            bodies = [shape for shape in slide.placeholders if shape != slide.shapes.title]
            self.assertEqual(len(bodies), 2)
            bodies[0].text = "First synthetic body"
            bodies[1].text = "Second synthetic body with inherited source geometry"
            slide.notes_slide.notes_text_frame.text = "Synthetic notes"
            source.save(source_path)
            output = root / "out"
            result = run([sys.executable, ADAPT, "--plan", one_slide_plan(root), "--template", template, "--starting-deck", source_path, "--output-dir", output])
            self.assertEqual(result.returncode, 0, result.stderr)
            final = Presentation(str(output / "presentation.pptx"))
            copied = next(shape for shape in final.slides[0].shapes if shape.has_text_frame and "Second synthetic body" in shape.text)
            self.assertFalse(copied.is_placeholder)
            self.assertTrue(all(value is not None for value in (copied.left, copied.top, copied.width, copied.height)))
            self.assertGreaterEqual(copied.left, 0)
            self.assertGreaterEqual(copied.top, 0)
            self.assertLessEqual(copied.left + copied.width, final.slide_width)
            self.assertLessEqual(copied.top + copied.height, final.slide_height)

    def test_native_chart_table_and_workbook_remain_editable(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            template = root / "template.pptx"
            template_prs = Presentation()
            template_prs.slide_layouts[1].name = "Synthetic Evidence"
            template_prs.save(template)
            source_path = root / "source.pptx"
            source = Presentation()
            slide = source.slides.add_slide(source.slide_layouts[1])
            slide.shapes.title.text = "Synthetic native objects"
            slide.placeholders[1].text = "Synthetic source body"
            chart_data = ChartData()
            chart_data.categories = ["A", "B"]
            chart_data.add_series("Synthetic series", (1, 2))
            slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(0.8), Inches(2), Inches(4.2), Inches(3.2), chart_data)
            table = slide.shapes.add_table(2, 2, Inches(5.4), Inches(2), Inches(3.8), Inches(1.5)).table
            table.cell(0, 0).text = "Synthetic header"
            table.cell(1, 1).text = "4"
            slide.notes_slide.notes_text_frame.text = "Synthetic native-object notes"
            source.save(source_path)
            output = root / "out"
            result = run([sys.executable, ADAPT, "--plan", one_slide_plan(root), "--template", template, "--starting-deck", source_path, "--output-dir", output])
            self.assertEqual(result.returncode, 0, result.stderr)
            final_path = output / "presentation.pptx"
            final = Presentation(str(final_path))
            charts = [shape for shape in final.slides[0].shapes if getattr(shape, "has_chart", False)]
            tables = [shape for shape in final.slides[0].shapes if getattr(shape, "has_table", False)]
            self.assertEqual(len(charts), 1)
            self.assertEqual(len(tables), 1)
            self.assertEqual(list(charts[0].chart.series[0].values), [1.0, 2.0])
            self.assertEqual(tables[0].table.cell(1, 1).text, "4")
            with zipfile.ZipFile(final_path) as package:
                self.assertTrue(any(name.startswith("ppt/charts/chart") and name.endswith(".xml") for name in package.namelist()))
                self.assertTrue(any(name.startswith("ppt/embeddings/") and name.endswith(".xlsx") for name in package.namelist()))
            inspection_path = root / "native-objects-inspection.json"
            inspected = run([sys.executable, INSPECT, "inspect-pptx", "--pptx", final_path, "--report", inspection_path])
            self.assertEqual(inspected.returncode, 0, inspected.stderr)
            inspection = json.loads(inspection_path.read_text(encoding="utf-8"))
            self.assertEqual(sorted(shape["graphic_kind"] for shape in inspection["slides"][0]["shapes"] if shape["kind"] == "graphicFrame"), ["chart", "table"])

    def test_slide_number_is_a_real_field(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            template, starting, plan, _ = fixture(root)
            output = root / "out"
            result = run([sys.executable, ADAPT, "--plan", plan, "--template", template, "--starting-deck", starting, "--output-dir", output])
            self.assertEqual(result.returncode, 0, result.stderr)
            with zipfile.ZipFile(output / "presentation.pptx") as package:
                for number in (1, 2):
                    root_xml = ET.fromstring(package.read(f"ppt/slides/slide{number}.xml"))
                    fields = [node for node in root_xml.findall(".//a:fld", NS) if node.get("type") == "slidenum"]
                    self.assertEqual(len(fields), 1)
                    self.assertEqual(fields[0].findtext("a:t", namespaces=NS), str(number))

    def test_ambiguous_layout_name_fails_instead_of_choosing_first(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            template, starting, plan_path, _ = fixture(root)
            ambiguous = Presentation(str(template))
            ambiguous.slide_layouts[1].name = ambiguous.slide_layouts[0].name
            ambiguous.save(template)
            plan = json.loads(plan_path.read_text(encoding="utf-8"))
            plan["slides"][0]["layout"] = ambiguous.slide_layouts[0].name
            write_json(plan_path, plan)
            result = run([sys.executable, ADAPT, "--plan", plan_path, "--template", template, "--starting-deck", starting, "--output-dir", root / "out"])
            self.assertEqual(result.returncode, 2)
            self.assertIn("ambiguous", result.stderr.lower())

    def test_init_result_instantiates_primitive_contract_types(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            case = root / "case.json"
            write_json(case, {
                "case_id": "synthetic-contract",
                "output_contract": {
                    "count": {"type": "integer"},
                    "ratio": {"type": "number"},
                    "enabled": {"type": "boolean"},
                    "label": {"type": "string"},
                    "items": {"type": "array"},
                    "nested": {"type": "object"},
                },
            })
            result_path = root / "result.json"
            result = run([sys.executable, INSPECT, "init-result", "--case", case, "--output", result_path])
            self.assertEqual(result.returncode, 0, result.stderr)
            data = json.loads(result_path.read_text(encoding="utf-8"))
            self.assertIs(type(data["count"]), int)
            self.assertIn(type(data["ratio"]), (int, float))
            self.assertIs(type(data["enabled"]), bool)
            self.assertIs(type(data["label"]), str)
            self.assertIs(type(data["items"]), list)
            self.assertIs(type(data["nested"]), dict)

    def test_unreviewed_export_never_marks_visual_consistency_pass(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            template, starting, plan, _ = fixture(root)
            built = root / "built"
            result = run([sys.executable, ADAPT, "--plan", plan, "--template", template, "--starting-deck", starting, "--output-dir", built])
            self.assertEqual(result.returncode, 0, result.stderr)
            exported = root / "exported"
            result = run([sys.executable, RENDER, "--pptx", built / "presentation.pptx", "--output-dir", exported, "--expected-slides", 2, "--exporter", "python", "--dpi", 90])
            self.assertEqual(result.returncode, 0, result.stderr)
            report = json.loads((exported / "render_report.json").read_text(encoding="utf-8"))
            self.assertEqual(report["status"], "review_required")
            for slide in report["slides"]:
                self.assertTrue(all(value == "unknown" for value in slide["checks"].values()))

    def test_invalid_review_does_not_replace_last_good_export(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            template, starting, plan, _ = fixture(root)
            built = root / "built"
            result = run([sys.executable, ADAPT, "--plan", plan, "--template", template, "--starting-deck", starting, "--output-dir", built])
            self.assertEqual(result.returncode, 0, result.stderr)
            exported = root / "exported"
            result = run([sys.executable, RENDER, "--pptx", built / "presentation.pptx", "--output-dir", exported, "--expected-slides", 2, "--exporter", "python", "--dpi", 90])
            self.assertEqual(result.returncode, 0, result.stderr)
            artifacts = [exported / "presentation.pdf"] + sorted((exported / "previews").glob("*.png"))
            before = {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in artifacts}
            bad_review = root / "bad_review.json"
            write_json(bad_review, {"slides": []})
            result = run([sys.executable, RENDER, "--pptx", built / "presentation.pptx", "--output-dir", exported, "--expected-slides", 2, "--exporter", "python", "--dpi", 120, "--review", bad_review])
            self.assertEqual(result.returncode, 2)
            after = {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in artifacts}
            self.assertEqual(after, before, "a failed review must leave the last good PDF/PNG set untouched")

    def test_group_nested_ids_do_not_collide_with_later_plan_picture(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            template = root / "template.pptx"
            template_prs = Presentation()
            template_prs.slide_layouts[1].name = "Synthetic Evidence"
            template_prs.save(template)
            source_path = root / "source.pptx"
            source = Presentation()
            slide = source.slides.add_slide(source.slide_layouts[1])
            slide.shapes.title.text = "Synthetic grouped source"
            slide.placeholders[1].text = "Synthetic source body"
            group = slide.shapes.add_group_shape()
            grouped_text = group.shapes.add_textbox(Inches(1), Inches(2), Inches(3), Inches(1))
            grouped_text.text = "Synthetic grouped text"
            self.assertEqual((group.shape_id, grouped_text.shape_id), (4, 5))
            slide.notes_slide.notes_text_frame.text = "Synthetic group notes"
            source.save(source_path)
            image_path = root / "planned.png"
            Image.new("RGB", (800, 400), (20, 90, 140)).save(image_path)
            plan_path = one_slide_plan(root)
            plan = json.loads(plan_path.read_text(encoding="utf-8"))
            plan["slides"][0]["visual"] = {"path": str(image_path), "box_inches": {"x": 5.5, "y": 2, "width": 4, "height": 2}}
            write_json(plan_path, plan)
            output = root / "out"
            result = run([sys.executable, ADAPT, "--plan", plan_path, "--template", template, "--starting-deck", source_path, "--output-dir", output])
            self.assertEqual(result.returncode, 0, result.stderr)
            ids = shape_ids(output / "presentation.pptx")
            self.assertEqual(len(ids), len(set(ids)), f"group/new-picture cNvPr collision: {ids}")

    def test_inspector_rejects_duplicate_relationship_ids(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            template, starting, plan, _ = fixture(root)
            output = root / "out"
            result = run([sys.executable, ADAPT, "--plan", plan, "--template", template, "--starting-deck", starting, "--output-dir", output])
            self.assertEqual(result.returncode, 0, result.stderr)
            final = output / "presentation.pptx"
            rel_ns = "http://schemas.openxmlformats.org/package/2006/relationships"

            def duplicate(root_xml: ET.Element) -> None:
                first = root_xml.find(f"{{{rel_ns}}}Relationship")
                self.assertIsNotNone(first)
                root_xml.append(ET.fromstring(ET.tostring(first)))

            rewrite_part(final, "ppt/slides/_rels/slide1.xml.rels", duplicate)
            inspected = run([sys.executable, INSPECT, "inspect-pptx", "--pptx", final, "--report", root / "duplicate-rel.json"])
            self.assertNotEqual(inspected.returncode, 0)
            self.assertIn("duplicate relationship", inspected.stderr.lower())

    def test_pdf_and_png_are_read_back_for_real_page_content(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            template, starting, plan, _ = fixture(root)
            built = root / "built"
            result = run([sys.executable, ADAPT, "--plan", plan, "--template", template, "--starting-deck", starting, "--output-dir", built])
            self.assertEqual(result.returncode, 0, result.stderr)
            exported = root / "exported"
            result = run([sys.executable, RENDER, "--pptx", built / "presentation.pptx", "--output-dir", exported, "--expected-slides", 2, "--exporter", "python", "--dpi", 90])
            self.assertEqual(result.returncode, 0, result.stderr)
            with pymupdf.open(exported / "presentation.pdf") as document:
                self.assertEqual(len(document), 2)
                self.assertEqual((round(document[0].rect.width), round(document[0].rect.height)), (720, 540))
                self.assertIn("Synthetic source briefing", document[0].get_text())
                self.assertIn("Synthetic observation", document[1].get_text())
            for number in (1, 2):
                with Image.open(exported / "previews" / f"slide-{number:03d}.png") as image:
                    image.load()
                    self.assertEqual(image.size, (900, 675))
                    low, high = image.convert("L").getextrema()
                    self.assertLess(low, 128, "rendered page must contain visible dark content")
                    self.assertGreater(high, 200, "rendered page must contain a visible background")

    def test_publish_failure_restores_last_good_pdf_and_previews(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            output = root / "output"
            old_previews = output / "previews"
            old_previews.mkdir(parents=True)
            (output / "presentation.pdf").write_bytes(b"%PDF-last-good\n%%EOF")
            (old_previews / "slide-001.png").write_bytes(b"last-good-png")
            new_pdf = root / "new.pdf"
            new_pdf.write_bytes(b"%PDF-new\n%%EOF")
            new_previews = root / "new-previews"
            new_previews.mkdir()
            (new_previews / "slide-001.png").write_bytes(b"new-png")
            real_rmtree = shutil.rmtree
            raised = []

            def fail_once(path, *args, **kwargs):
                if Path(path) == old_previews and not raised:
                    raised.append(True)
                    raise OSError("synthetic publish failure after PDF replacement")
                return real_rmtree(path, *args, **kwargs)

            with mock.patch.object(render_deck.shutil, "rmtree", side_effect=fail_once):
                with self.assertRaisesRegex(OSError, "synthetic publish failure"):
                    render_deck.publish_export(new_pdf, new_previews, output)
            self.assertEqual((output / "presentation.pdf").read_bytes(), b"%PDF-last-good\n%%EOF")
            self.assertEqual((old_previews / "slide-001.png").read_bytes(), b"last-good-png")

    def test_adapter_save_failure_preserves_previous_pptx(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            template, starting, plan_path, _ = fixture(root)
            plan = json.loads(plan_path.read_text(encoding="utf-8"))
            output = root / "out"
            output.mkdir()
            previous = output / "presentation.pptx"
            previous.write_bytes(b"last-good-pptx")
            with mock.patch.object(PresentationClass, "save", autospec=True, side_effect=OSError("synthetic save failure")):
                with self.assertRaisesRegex(OSError, "synthetic save failure"):
                    apply_template.adapt(plan, template, starting, output, 12)
            self.assertEqual(previous.read_bytes(), b"last-good-pptx")
            self.assertFalse((output / ".presentation.build.pptx").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
