#!/usr/bin/env python3
"""Synthetic template-application tests using temporary directories only."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from xml.etree import ElementTree as ET

from PIL import Image
from pptx import Presentation
from pptx.util import Inches

ROOT = Path(__file__).resolve().parents[1]
ADAPT = ROOT / "scripts" / "apply_template.py"
RENDER = ROOT / "scripts" / "render_deck.py"
INSPECT = ROOT / "scripts" / "audit_deck.py"
AUDIT = INSPECT
_adapt_spec = importlib.util.spec_from_file_location("template_adapter_for_production_tests", ADAPT)
assert _adapt_spec is not None and _adapt_spec.loader is not None
apply_template = importlib.util.module_from_spec(_adapt_spec)
_adapt_spec.loader.exec_module(apply_template)


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def run(command: list[object]) -> subprocess.CompletedProcess[str]:
    return subprocess.run([str(x) for x in command], capture_output=True, text=True, check=False)


def fixture(root: Path) -> tuple[Path, Path, Path, Path]:
    template = root / "synthetic_template.pptx"
    template_prs = Presentation()
    template_prs.slide_layouts[0].name = "Synthetic Title"
    template_prs.slide_layouts[1].name = "Synthetic Evidence"
    template_prs.save(template)
    starting = root / "synthetic_start.pptx"
    source = Presentation()
    first = source.slides.add_slide(source.slide_layouts[0])
    first.shapes.title.text = "Synthetic source briefing"
    first.placeholders[1].text = "Original administrative scope"
    first.notes_slide.notes_text_frame.text = "Original opening notes must survive."
    second = source.slides.add_slide(source.slide_layouts[1])
    second.shapes.title.text = "Synthetic observation under condition C"
    second.placeholders[1].text = "Synthetic observation: value 4 under condition C."
    second.notes_slide.notes_text_frame.text = "Original evidence notes must survive; do not imply significance."
    annotation = second.shapes.add_textbox(Inches(1), Inches(4.8), Inches(5), Inches(0.5))
    paragraph = annotation.text_frame.paragraphs[0]
    run_object = paragraph.add_run()
    run_object.text = "Retain this editable annotation."
    run_object.hyperlink.address = "https://example.invalid/synthetic"
    # Keep the source unique while forcing copied IDs 2/3 to collide with the
    # destination title/body placeholders created from the template.
    second.shapes.title._element.nvSpPr.cNvPr.set("id", "10")
    second.placeholders[1]._element.nvSpPr.cNvPr.set("id", "11")
    annotation._element.nvSpPr.cNvPr.set("id", "2")
    image_path = root / "synthetic_figure.png"
    Image.new("RGB", (1600, 900), (35, 100, 150)).save(image_path)
    picture = second.shapes.add_picture(str(image_path), Inches(6.5), Inches(2), Inches(4), Inches(3))
    picture._element.nvPicPr.cNvPr.set("id", "3")
    source.save(starting)
    plan = root / "deck_plan.json"
    write_json(plan, {
        "case_id": "synthetic-adapter-test",
        "constraints": {"audience": "methods collaborators", "goal": "retain the bounded synthetic observation", "slide_count": 2, "total_seconds": 120, "footer": "Synthetic source-bound briefing", "page_numbers": True},
        "slides": [
            {"slide": 1, "source_slide": 1, "layout": "Synthetic Title", "kind": "administrative", "claim": None, "evidence_strength": "not_applicable", "planned_seconds": 20, "source_locators": [], "speaker_notes": "State the synthetic scope and fixed two-slide timing.", "uncertainty": "No scientific claim on this page."},
            {"slide": 2, "source_slide": 2, "layout": "Synthetic Evidence", "kind": "evidence", "claim": "The synthetic source reports value 4 only under condition C.", "evidence_strength": "direct", "planned_seconds": 100, "source_locators": [{"source_id": "synthetic-note", "locator": "page 1, paragraph 1"}], "speaker_notes": "State condition C and do not imply significance or causality.", "uncertainty": "No uncertainty estimate is supplied."},
        ],
    })
    return template, starting, plan, image_path


class AdapterProductionTests(unittest.TestCase):
    def test_layout_selection_covers_all_masters_and_disambiguates_names(self) -> None:
        def layout(name: str, part: str) -> SimpleNamespace:
            return SimpleNamespace(name=name, part=SimpleNamespace(partname=part))
        first = layout("Shared", "/ppt/slideLayouts/slideLayout1.xml")
        second = layout("Second master", "/ppt/slideLayouts/slideLayout20.xml")
        duplicate = layout("Shared", "/ppt/slideLayouts/slideLayout21.xml")
        prs = SimpleNamespace(slide_masters=[SimpleNamespace(slide_layouts=[first]),
                                             SimpleNamespace(slide_layouts=[second, duplicate])],
                              slide_layouts=[first])
        self.assertIs(apply_template.select_layout(prs, "ppt/slideLayouts/slideLayout20.xml"), second)
        with self.assertRaises(apply_template.AdaptError) as caught:
            apply_template.select_layout(prs, "Shared")
        self.assertIn("ambiguous across slide masters", str(caught.exception))

    def test_end_to_end_copied_shape_ids_are_unique_and_content_survives(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            template, starting, plan, _ = fixture(root)
            output = root / "unique-ids"
            adapted = run([sys.executable, ADAPT, "--plan", plan, "--template", template,
                           "--starting-deck", starting, "--output-dir", output])
            self.assertEqual(adapted.returncode, 0, adapted.stderr)
            p_ns = "http://schemas.openxmlformats.org/presentationml/2006/main"
            with zipfile.ZipFile(output / "presentation.pptx") as package:
                slide_parts = sorted(name for name in package.namelist()
                                     if name.startswith("ppt/slides/slide") and name.endswith(".xml"))
                self.assertEqual(len(slide_parts), 2)
                for part in slide_parts:
                    root_xml = ET.fromstring(package.read(part))
                    ids = [int(node.get("id", "0")) for node in root_xml.iter(f"{{{p_ns}}}cNvPr")]
                    self.assertEqual(len(ids), len(set(ids)), part)
                    self.assertTrue(all(value > 0 for value in ids), part)
            report = json.loads((output / "build_report.json").read_text(encoding="utf-8"))
            self.assertTrue(any(slide["shape_id_reassignments"] for slide in report["slides"]))
            self.assertTrue(any("animation/timing" in warning for warning in report["warnings"]))
            final = Presentation(str(output / "presentation.pptx"))
            text = "\n".join(shape.text for shape in final.slides[1].shapes if shape.has_text_frame)
            self.assertIn("Retain this editable annotation", text)
            self.assertEqual(sum(shape.shape_type == 13 for shape in final.slides[1].shapes), 1)

    def test_page_level_animation_omission_is_warned_without_id_collision(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            template, starting, plan, _ = fixture(root)
            source = Presentation(str(starting))
            second = source.slides[1]
            retained = [shape for shape in second.shapes
                        if not shape.is_placeholder]
            for shape_id, shape in zip((20, 21), retained):
                shape.element.xpath(".//p:cNvPr")[0].set("id", str(shape_id))
            p_ns = "http://schemas.openxmlformats.org/presentationml/2006/main"
            second.element.append(second.element.makeelement(f"{{{p_ns}}}timing", {}))
            source.save(starting)
            output = root / "animation-warning"
            adapted = run([sys.executable, ADAPT, "--plan", plan, "--template", template,
                           "--starting-deck", starting, "--output-dir", output])
            self.assertEqual(adapted.returncode, 0, adapted.stderr)
            report = json.loads((output / "build_report.json").read_text(encoding="utf-8"))
            self.assertFalse(any(slide["shape_id_reassignments"] for slide in report["slides"]))
            self.assertTrue(any("source slide-level animation/timing was not migrated"
                                in warning for warning in report["warnings"]))
            with zipfile.ZipFile(output / "presentation.pptx") as package:
                self.assertNotIn(b"<p:timing", package.read("ppt/slides/slide2.xml"))

    def test_placeholder_inheritance_requires_idx_and_semantic_type(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            incompatible = root / "wrong-type.pptx"
            prs = Presentation()
            slide = prs.slides.add_slide(prs.slide_layouts[1])
            slide.placeholders[1]._element.nvSpPr.nvPr.ph.set("type", "title")
            prs.save(incompatible)
            report_path = root / "wrong-type.json"
            inspected = run([sys.executable, INSPECT, "inspect-pptx", "--pptx", incompatible, "--report", report_path])
            self.assertEqual(inspected.returncode, 1)
            errors = json.loads(report_path.read_text(encoding="utf-8"))["errors"]
            self.assertTrue(any("compatible idx and semantic type" in error for error in errors))

            compatible = root / "title-compatible.pptx"
            prs = Presentation()
            slide = prs.slides.add_slide(prs.slide_layouts[1])
            slide.placeholders[0]._element.nvSpPr.nvPr.ph.set("type", "ctrTitle")
            prs.save(compatible)
            compatible_report = root / "title-compatible.json"
            inspected = run([sys.executable, INSPECT, "inspect-pptx", "--pptx", compatible, "--report", compatible_report])
            self.assertEqual(inspected.returncode, 0, inspected.stderr)

    def test_real_inheritance_preservation_contain_fit_and_determinism(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            template, starting, plan, _ = fixture(root)
            hashes = []
            for name in ("out-a", "out-b"):
                output = root / name
                result = run([sys.executable, ADAPT, "--plan", plan, "--template", template, "--starting-deck", starting, "--output-dir", output])
                self.assertEqual(result.returncode, 0, result.stderr)
                hashes.append(hashlib.sha256((output / "presentation.pptx").read_bytes()).hexdigest())
            self.assertEqual(hashes[0], hashes[1], "fresh adaptations must be byte-identical")
            final_path = root / "out-a" / "presentation.pptx"
            final = Presentation(str(final_path))
            self.assertEqual(len(final.slides), 2)
            self.assertEqual([slide.slide_layout.name for slide in final.slides], ["Synthetic Title", "Synthetic Evidence"])
            self.assertIn("Original opening notes", final.slides[0].notes_slide.notes_text_frame.text)
            self.assertIn("Original evidence notes", final.slides[1].notes_slide.notes_text_frame.text)
            all_text = "\n".join(shape.text for shape in final.slides[1].shapes if shape.has_text_frame)
            self.assertIn("Retain this editable annotation", all_text)
            hyperlinks = [run.hyperlink.address for shape in final.slides[1].shapes if shape.has_text_frame for paragraph in shape.text_frame.paragraphs for run in paragraph.runs if run.hyperlink.address]
            self.assertIn("https://example.invalid/synthetic", hyperlinks)
            pictures = [shape for shape in final.slides[1].shapes if shape.shape_type == 13]
            self.assertEqual(len(pictures), 1)
            self.assertAlmostEqual(pictures[0].width / pictures[0].height, 1600 / 900, delta=0.02)
            self.assertLess(pictures[0].width * pictures[0].height, final.slide_width * final.slide_height)
            for number, slide in enumerate(final.slides, 1):
                texts = [shape.text for shape in slide.shapes if shape.has_text_frame]
                self.assertTrue(any(str(number) == text.strip() for text in texts))
                self.assertTrue(any("Synthetic source-bound briefing" in text for text in texts))
            inspection_path = root / "inspection.json"
            inspected = run([sys.executable, INSPECT, "inspect-pptx", "--pptx", final_path, "--report", inspection_path])
            self.assertEqual(inspected.returncode, 0, inspected.stderr)
            final_report = json.loads(inspection_path.read_text(encoding="utf-8"))
            template_path = root / "template_inspection.json"
            inspected = run([sys.executable, INSPECT, "inspect-pptx", "--pptx", template, "--report", template_path])
            self.assertEqual(inspected.returncode, 0, inspected.stderr)
            template_report = json.loads(template_path.read_text(encoding="utf-8"))
            final_themes = sorted((theme["fonts"], theme["colors"]).__repr__() for theme in final_report["themes"])
            template_themes = sorted((theme["fonts"], theme["colors"]).__repr__() for theme in template_report["themes"])
            self.assertEqual(final_themes, template_themes)
            for slide in final_report["slides"]:
                self.assertIsNotNone(slide["layout"])
                self.assertIsNotNone(slide["master"])
                self.assertIsNotNone(slide["theme"])
                self.assertTrue(slide["notes_text"])
                for picture in slide["pictures"]:
                    self.assertLess(picture.get("aspect_deviation", 0), 0.02)

    def test_missing_layout_and_fixed_time_failure(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            template, starting, plan_path, _ = fixture(root)
            plan = json.loads(plan_path.read_text(encoding="utf-8"))
            plan["slides"][1]["layout"] = "Absent Layout"
            plan["slides"][1]["planned_seconds"] = 90
            write_json(plan_path, plan)
            output = root / "failed"
            result = run([sys.executable, ADAPT, "--plan", plan_path, "--template", template, "--starting-deck", starting, "--output-dir", output])
            self.assertEqual(result.returncode, 1)
            self.assertFalse((output / "presentation.pptx").exists())
            report = json.loads((output / "build_report.json").read_text(encoding="utf-8"))
            self.assertEqual(report["status"], "fail")
            self.assertTrue(any("fixed total" in error for error in report["errors"]))
            # A valid-time plan reaches layout resolution and fails honestly there.
            plan["slides"][1]["planned_seconds"] = 100
            write_json(plan_path, plan)
            result = run([sys.executable, ADAPT, "--plan", plan_path, "--template", template, "--starting-deck", starting, "--output-dir", output])
            self.assertEqual(result.returncode, 2)
            self.assertIn("absent from actual template", result.stderr)

    def test_missing_python_pptx_is_honest_failure(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            template, starting, plan, _ = fixture(root)
            output = root / "no-pptx-library"
            result = run([sys.executable, "-S", ADAPT, "--plan", plan, "--template", template, "--starting-deck", starting, "--output-dir", output])
            self.assertEqual(result.returncode, 2)
            self.assertFalse((output / "presentation.pptx").exists())
            self.assertIn("python-pptx", result.stderr)
            self.assertEqual(json.loads((output / "build_report.json").read_text(encoding="utf-8"))["status"], "fail")

    def test_complete_original_audit_contract(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            template, starting, plan, _ = fixture(root)
            output = root / "complete"
            result = run([sys.executable, ADAPT, "--plan", plan, "--template", template, "--starting-deck", starting, "--output-dir", output])
            self.assertEqual(result.returncode, 0, result.stderr)
            shutil.copyfile(plan, output / "deck_plan.json")
            note = root / "synthetic_note.txt"
            note.write_text("Synthetic observation: value 4 under condition C.\n", encoding="utf-8")
            write_json(output / "source_inventory.json", {"sources": [{"source_id": "synthetic-note", "path": str(note), "sha256": hashlib.sha256(note.read_bytes()).hexdigest(), "role": "invented test source"}]})
            write_json(output / "environment_report.json", {"python": sys.version.split()[0], "scope": "synthetic test environment"})
            checks = ("layout", "bounds", "fonts", "colors", "figures", "footer", "notes_sources", "export_consistency")
            review = root / "review.json"
            write_json(review, {"slides": [{"slide": n, "status": "pass", "observations": "Synthetic test fixture: exported page, template relationship, notes/source continuity, and contain-fit reviewed for audit-contract execution.", "checks": {key: "pass" for key in checks}} for n in (1, 2)]})
            result = run([sys.executable, RENDER, "--pptx", output / "presentation.pptx", "--output-dir", output, "--expected-slides", 2, "--exporter", "python", "--review", review, "--dpi", 90])
            self.assertEqual(result.returncode, 0, result.stderr)
            case = root / "case.json"
            write_json(case, {"case_id": "synthetic-adapter-test", "output_contract": {"presentation": {"type": "string"}, "source_map": {"type": "array"}, "rendering": {"type": "object"}, "status": {"type": "string"}, "uncertainty": {"type": "array"}}})
            write_json(output / "result.json", {"case_id": "synthetic-adapter-test", "presentation": "presentation.pptx", "source_map": ["evidence_map.json"], "rendering": {"report": "render_report.json", "exporter": "limited Python test renderer"}, "status": "complete", "uncertainty": ["Synthetic test only; no formal-case quality claim."]})
            audited = run([sys.executable, AUDIT, "audit", "--case", case, "--output", output, "--template", template, "--starting-deck", starting, "--expected-slides", 2, "--expected-seconds", 120, "--min-font-pt", 12, "--report", output / "audit_report.json"])
            self.assertEqual(audited.returncode, 0, audited.stderr)
            self.assertEqual(json.loads((output / "audit_report.json").read_text(encoding="utf-8"))["status"], "pass")

    def test_real_export_and_corrupt_input_failure(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            template, starting, plan, _ = fixture(root)
            built = root / "built"
            result = run([sys.executable, ADAPT, "--plan", plan, "--template", template, "--starting-deck", starting, "--output-dir", built])
            self.assertEqual(result.returncode, 0, result.stderr)
            exported = root / "exported"
            result = run([sys.executable, RENDER, "--pptx", built / "presentation.pptx", "--output-dir", exported, "--expected-slides", 2, "--exporter", "python", "--dpi", 90])
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue((exported / "presentation.pdf").read_bytes().startswith(b"%PDF-"))
            self.assertEqual(len(list((exported / "previews").glob("slide-*.png"))), 2)
            report = json.loads((exported / "render_report.json").read_text(encoding="utf-8"))
            self.assertEqual(report["status"], "review_required")
            self.assertTrue(all(set(slide["checks"]) == {"layout", "bounds", "fonts", "colors", "figures", "footer", "notes_sources", "export_consistency"} for slide in report["slides"]))
            bad = root / "bad.pptx"
            bad.write_bytes(b"invalid")
            result = run([sys.executable, RENDER, "--pptx", bad, "--output-dir", root / "bad-output", "--expected-slides", 1, "--exporter", "python"])
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse((root / "bad-output" / "presentation.pdf").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
