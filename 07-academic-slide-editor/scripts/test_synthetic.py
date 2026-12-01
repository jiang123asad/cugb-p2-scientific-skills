#!/usr/bin/env python3
"""End-to-end synthetic tests; no official case, answer, score, or scientific claim.

With python-pptx installed this creates a real minimal template and exercises plan ->
PPTX -> notes/QA plus deterministic rebuilds and failure cases. Real Office export is
attempted only when discovered; otherwise that test is skipped and the renderer's real
failure record is tested. PDF rasterization is tested with an actual available renderer.
"""
import argparse
import copy
import hashlib
import importlib.util
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import unittest
import zlib
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import build_deck
import quality_gate
import render_deck
import scoped_edit
import pptx_diff
import audit_presentation

HAS_PPTX = importlib.util.find_spec("pptx") is not None and importlib.util.find_spec("PIL") is not None
WORK_ROOT = None


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_json(path, value):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def pdf_escape(text):
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def write_source_pdf(path, sentences):
    """Create a small valid one-page synthetic source PDF, not a deck render."""
    commands = ["BT /F1 10 Tf 72 740 Td"]
    for index, sentence in enumerate(sentences):
        if index:
            commands.append("0 -24 Td")
        commands.append("(%s) Tj" % pdf_escape(sentence))
    commands.append("ET")
    stream = (" ".join(commands)).encode("ascii")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    data = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for number, value in enumerate(objects, 1):
        offsets.append(len(data))
        data.extend(("%d 0 obj\n" % number).encode("ascii"))
        data.extend(value)
        data.extend(b"\nendobj\n")
    xref = len(data)
    data.extend(("xref\n0 %d\n" % (len(objects) + 1)).encode("ascii"))
    data.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        data.extend(("%010d 00000 n \n" % offset).encode("ascii"))
    data.extend(("trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" %
                 (len(objects) + 1, xref)).encode("ascii"))
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_bytes(bytes(data))


def png_chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)


def write_source_png(path, width=320, height=160):
    rows = []
    for y in range(height):
        row = bytearray([0])
        for x in range(width):
            row.extend((40 + (x * 120 // width), 90 + (y * 100 // height), 150))
        rows.append(bytes(row))
    data = (b"\x89PNG\r\n\x1a\n" +
            png_chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) +
            png_chunk(b"IDAT", zlib.compress(b"".join(rows), 9)) + png_chunk(b"IEND", b""))
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_bytes(data)


def source_record(path, sid, kind):
    return {"source_id": sid, "path": str(Path(path).resolve()), "sha256": digest(path),
            "bytes": Path(path).stat().st_size, "kind": kind, "access": "readable"}


def make_plan(folder):
    source_pdf = folder / "synthetic-source.pdf"
    source_png = folder / "synthetic-schematic.png"
    sentences = [
        "Under toy condition C, synthetic method B reported 2.0 units versus 3.0 units for A.",
        "The synthetic schematic is context, not measured evidence.",
    ]
    write_source_pdf(source_pdf, sentences)
    write_source_png(source_png)
    sources = [source_record(source_pdf, "S1", "paper"), source_record(source_png, "S2", "image")]
    limitations = "Synthetic condition C only; no generality or causality is claimed."
    return {
        "schema_version": "1.0", "case_id": "synthetic-production-test", "mode": "generate",
        "constraints": {"audience": "synthetic methods reviewers", "duration_minutes": 2,
                        "slide_count": 2, "slide_count_rule": "exact", "language": "en",
                        "template_path": str((folder / "template.pptx").resolve())},
        "sources": sources,
        "slides": [
            {"slide_number": 1, "slide_id": "s01", "role": "evidence",
             "claim": "Toy B reports 2.0 units under condition C",
             "action_title": "Toy B reports 2.0 units under condition C",
             "audience_takeaway": "Reviewers can inspect the stated synthetic comparison without extrapolation.",
             "time_seconds": 60,
             "bullets": ["Condition C bounds this synthetic comparison."],
             "evidence": [{"source_id": "S1", "support": "direct", "pdf_page": 1,
                           "section": "Synthetic result", "object": "synthetic statement 1",
                           "verbatim": sentences[0], "evidence_kind": "observation",
                           "strength": "A stated toy observation, not independently reproduced.",
                           "numeric_literals": ["2.0 units", "3.0 units"], "limitations": limitations}],
             "visual": {"kind": "editable_table", "source_id": "S1", "object": "synthetic statement 1",
                        "asset_path": "", "crop": "", "editable": True, "limitation": "Toy values only.",
                        "table": {"headers": ["Method", "Reported value"],
                                  "rows": [["B", "2.0 units"], ["A", "3.0 units"]]}},
             "callouts": [{"text": "Condition C only", "x": 0.68, "y": 0.72, "w": 0.24, "h": 0.1}],
             "layout_part": "", "placeholders": [],
             "notes": {"transition": "Open by defining the narrow synthetic comparison.",
                       "emphasis": "Stress that condition C is a boundary, not a footnote to ignore.",
                       "backup": "If asked, state that no independent reproduction or causal claim was performed."},
             "uncertainty": "Synthetic fixture only.", "status": "planned"},
            {"slide_number": 2, "slide_id": "s02", "role": "limitations",
             "claim": "The synthetic schematic supplies context rather than measured evidence",
             "action_title": "The synthetic schematic supplies context rather than measured evidence",
             "audience_takeaway": "Reviewers should not interpret the contextual image as a quantitative result.",
             "time_seconds": 60, "bullets": ["Use the original source statement for interpretation."],
             "evidence": [{"source_id": "S1", "support": "context", "pdf_page": 1,
                           "section": "Synthetic visual note", "object": "synthetic statement 2",
                           "verbatim": sentences[1], "evidence_kind": "schematic",
                           "strength": "Explicitly contextual and non-quantitative.",
                           "numeric_literals": [], "limitations": "The schematic cannot support effect sizes."}],
             "visual": {"kind": "source_figure", "source_id": "S2", "object": "synthetic schematic",
                        "asset_path": str(source_png.resolve()), "crop": "", "editable": False,
                        "limitation": "Raster synthetic schematic; no underlying measurements."},
             "layout_part": "", "placeholders": [],
             "notes": {"transition": "Move from the stated comparison to the evidential role of the visual.",
                       "emphasis": "Distinguish navigation and context from quantitative support.",
                       "backup": "For questions, point to the explicit synthetic statement rather than reading values from pixels."},
             "uncertainty": "", "status": "planned"}
        ],
        "unresolved_issues": []
    }


def protected_hashes(path):
    import zipfile
    prefixes = ("ppt/slideMasters/", "ppt/slideLayouts/", "ppt/theme/")
    with zipfile.ZipFile(str(path), "r") as archive:
        return {name: hashlib.sha256(archive.read(name)).hexdigest()
                for name in archive.namelist() if name.startswith(prefixes)}


class SyntheticBase(unittest.TestCase):
    def setUp(self):
        if WORK_ROOT:
            folder = Path(WORK_ROOT) / self.id().split(".")[-1]
            folder.mkdir(parents=True, exist_ok=True)
            self.temp = None
            self.folder = folder
        else:
            self.temp = tempfile.TemporaryDirectory(prefix="academic-slides-test-")
            self.folder = Path(self.temp.name)

    def tearDown(self):
        if self.temp:
            self.temp.cleanup()


class StandardLibraryTests(SyntheticBase):
    def test_dependency_error_is_explicit(self):
        if HAS_PPTX:
            # The dependency is available here; verify the normal import contract instead.
            modules = build_deck.require_pptx()
            self.assertTrue(modules[0].__version__)
        else:
            with self.assertRaises(build_deck.DependencyError) as caught:
                build_deck.require_pptx()
            self.assertIn("python-pptx", str(caught.exception))

    def test_result_merge_rejects_other_case_without_rewrite(self):
        case = self.folder / "case.json"
        result_path = self.folder / "result.json"
        write_json(case, {"case_id": "new-case", "output_contract": {"status": {"type": "string"}}})
        original = b'{"case_id":"other-case","status":"complete","observation":"keep"}\n'
        result_path.write_bytes(original)
        completed = subprocess.run([sys.executable, str(HERE / "result_bootstrap.py"),
                                    "--case", str(case), "--output", str(result_path), "--merge"],
                                   capture_output=True, text=True, check=False)
        self.assertNotEqual(completed.returncode, 0)
        self.assertIn("case_id differs", completed.stderr)
        self.assertEqual(result_path.read_bytes(), original)

    def test_layout_selection_covers_all_masters_and_rejects_ambiguity(self):
        def layout(name, part):
            return SimpleNamespace(name=name, part=SimpleNamespace(partname=part), placeholders=[])
        first = layout("Shared", "/ppt/slideLayouts/slideLayout1.xml")
        second = layout("Second master", "/ppt/slideLayouts/slideLayout20.xml")
        duplicate = layout("Shared", "/ppt/slideLayouts/slideLayout21.xml")
        prs = SimpleNamespace(slide_masters=[SimpleNamespace(slide_layouts=[first]),
                                             SimpleNamespace(slide_layouts=[second, duplicate])],
                              slide_layouts=[first], slide_width=1, slide_height=1, slides=[])
        selected = build_deck.choose_layout(prs, {"slide_number": 1,
                                                  "layout_part": "ppt/slideLayouts/slideLayout20.xml"})
        self.assertIs(selected, second)
        self.assertEqual(len(build_deck.inventory_template(prs)["layouts"]), 3)
        with self.assertRaises(build_deck.BuildError):
            build_deck.choose_layout(prs, {"slide_number": 1, "layout_name": "Shared"})
        with self.assertRaises(build_deck.BuildError):
            build_deck.choose_layout(prs, {"slide_number": 1, "role": "evidence"})
        with self.assertRaises(build_deck.BuildError):
            build_deck.choose_layout(prs, {"slide_number": 1,
                                           "layout_part": "/ppt/slideLayouts/slideLayout20.xml"})

    def test_real_pdf_raster_component_and_count(self):
        source = self.folder / "raster-input.pdf"
        write_source_pdf(source, ["Synthetic raster component test."])
        tools = render_deck.discover_tools({}, path_search=True)
        if not tools["pdf"]:
            if importlib.util.find_spec("pymupdf") is not None:
                tools["pdf"] = [{"kind": "pymupdf", "name": "pymupdf", "argv": [], "origin": "test declared module"}]
            else:
                self.skipTest("No actual PDF renderer in resources/PATH and no importable PyMuPDF")
        tool = tools["pdf"][0]
        result = render_deck.rasterize_pdf(tool, source, self.folder / "previews", 96,
                                           self.folder / "logs")
        self.assertEqual(result["page_count"], 1)
        self.assertEqual(result["png_count"], 1)
        self.assertTrue((self.folder / "previews" / "slide-001.png").is_file())

    def test_missing_office_is_honest_failure(self):
        source = self.folder / "input.pptx"
        # A structurally minimal package is sufficient for the pre-export slide-count check.
        import zipfile
        presentation = b'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:presentation xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><p:sldIdLst><p:sldId id="256" r:id="rId1"/></p:sldIdLst></p:presentation>'''
        rels = b'''<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="slides/slide1.xml"/></Relationships>'''
        with zipfile.ZipFile(str(source), "w") as archive:
            archive.writestr("ppt/presentation.xml", presentation)
            archive.writestr("ppt/_rels/presentation.xml.rels", rels)
            archive.writestr("ppt/slides/slide1.xml", b"<p:sld xmlns:p=\"http://schemas.openxmlformats.org/presentationml/2006/main\"/>")
        old_path = os.environ.get("PATH", "")
        previous_pdf = b"previous restorable PDF bytes"
        previous_png = b"previous restorable PNG bytes"
        (self.folder / "out.pdf").write_bytes(previous_pdf)
        (self.folder / "out-previews").mkdir()
        (self.folder / "out-previews" / "slide-001.png").write_bytes(previous_png)
        try:
            os.environ["PATH"] = str(self.folder / "empty-path")
            with self.assertRaises(render_deck.RenderError):
                render_deck.render(source, None, self.folder / "out.pdf", self.folder / "out-previews",
                                   self.folder / "export_record.json")
        finally:
            os.environ["PATH"] = old_path
        record = json.loads((self.folder / "export_record.json").read_text(encoding="utf-8"))
        self.assertEqual(record["status"], "failed")
        # A failed new render must not destroy the previous restorable artifacts.
        # The failed record and new input hash prevent them being mistaken for this run.
        self.assertEqual((self.folder / "out.pdf").read_bytes(), previous_pdf)
        self.assertEqual((self.folder / "out-previews" / "slide-001.png").read_bytes(), previous_png)
        self.assertEqual(record["input_pptx"]["sha256"], digest(source))
        self.assertEqual(record["preserved_previous_artifacts"], True)
        self.assertEqual(record["missing_artifacts"], [])
        self.assertIn("no usable Office", record["error"])
    def test_failed_export_command_is_recorded_without_output(self):
        script = self.folder / "synthetic_failing_office.py"
        script.write_text("import sys\nprint('synthetic-renderer 1.0' if '--version' in sys.argv else 'intentional export failure')\nsys.exit(0 if '--version' in sys.argv else 3)\n", encoding="utf-8")
        source = self.folder / "unused-input.pptx"
        source.write_bytes(b"synthetic failure fixture")
        tool = {"kind": "libreoffice", "name": "synthetic-failing-office",
                "argv": [sys.executable, str(script)], "executable": sys.executable, "origin": "synthetic test"}
        with self.assertRaises(render_deck.RenderError) as caught:
            render_deck.export_pdf(tool, source, self.folder / "never.pdf", self.folder / "work",
                                   self.folder / "logs")
        self.assertEqual(len(caught.exception.attempts), 2)
        self.assertEqual(caught.exception.attempts[-1]["exit_code"], 3)
        self.assertFalse((self.folder / "never.pdf").exists())

    def test_export_record_binding_rejects_stale_pdf_and_previews(self):
        pptx = self.folder / "final.pptx"
        pdf = self.folder / "final.pdf"
        preview = self.folder / "previews" / "slide-001.png"
        pptx.write_bytes(b"synthetic final package identity")
        write_source_pdf(pdf, ["Synthetic audit fixture only."])
        write_source_png(preview, 32, 18)
        record = {
            "status": "complete",
            "input_pptx": {"path": str(pptx.resolve()), "sha256": digest(pptx)},
            "pdf": {"path": str(pdf.resolve()), "sha256": digest(pdf)},
            "previews": {"png_count": 1, "images": [
                {"path": str(preview.resolve()), "sha256": digest(preview)}
            ]}
        }
        audit = audit_presentation.Audit()
        audit_presentation.audit_export_record(record, pptx, pdf, self.folder / "previews", 1, audit)
        self.assertEqual(audit.errors, [])
        record["input_pptx"]["sha256"] = "0" * 64
        record["previews"]["images"][0]["sha256"] = "1" * 64
        audit_presentation.audit_export_record(record, pptx, pdf, self.folder / "previews", 1, audit)
        self.assertTrue(any("input PPTX hash" in item for item in audit.errors))
        self.assertTrue(any("preview 1 hash" in item for item in audit.errors))

    def test_verified_staging_publishes_real_component_outputs(self):
        staged = self.folder / "staged"
        staged_previews = staged / "previews"
        staged_pdf = staged / "export.pdf"
        write_source_pdf(staged_pdf, ["Synthetic staged PDF component."])
        first = staged_previews / "slide-001.png"
        second = staged_previews / "slide-002.png"
        write_source_png(first, 32, 18)
        write_source_png(second, 32, 18)
        final_pdf = self.folder / "final" / "deck.pdf"
        final_previews = self.folder / "final" / "previews"
        final_previews.mkdir(parents=True)
        final_pdf.write_bytes(b"previous PDF")
        (final_previews / "slide-999.png").write_bytes(b"obsolete preview")
        exported = {"path": str(staged_pdf), "sha256": digest(staged_pdf), "page_count": 2}
        images = {"png_count": 2, "images": [
            {"path": str(first), "sha256": digest(first)},
            {"path": str(second), "sha256": digest(second)}
        ]}
        render_deck.publish_rendered_outputs(exported, images, staged_pdf, staged_previews,
                                             final_pdf, final_previews)
        self.assertEqual(final_pdf.read_bytes(), staged_pdf.read_bytes())
        self.assertEqual(exported["path"], str(final_pdf.resolve()))
        self.assertEqual([Path(item["path"]).name for item in images["images"]],
                         ["slide-001.png", "slide-002.png"])
        self.assertFalse((final_previews / "slide-999.png").exists())
        for index in (1, 2):
            self.assertEqual((final_previews / ("slide-%03d.png" % index)).read_bytes(),
                             (staged_previews / ("slide-%03d.png" % index)).read_bytes())


@unittest.skipUnless(HAS_PPTX, "python-pptx/Pillow not importable; PPTX dependency tests skipped")
class ProductionTests(SyntheticBase):
    def setUp(self):
        super().setUp()
        import pptx
        self.template = self.folder / "template.pptx"
        presentation = pptx.Presentation()
        presentation.core_properties.title = "Real minimal synthetic template"
        presentation.save(str(self.template))
        self.template_hash = digest(self.template)
        self.plan = make_plan(self.folder)
        self.plan_path = self.folder / "evidence_map.json"
        write_json(self.plan_path, self.plan)

    def build(self, name="deck"):
        return build_deck.build_deck(
            self.plan_path, self.template, self.folder / (name + ".pptx"),
            self.folder / (name + "-evidence-map.json"), self.folder / (name + "-build.json"))

    def test_build_notes_native_exhibits_lineage_and_determinism(self):
        import zipfile
        import xml.etree.ElementTree as ET
        first = self.build("first")
        time.sleep(1.1)  # Force wall-clock metadata to differ before normalization.
        second = self.build("second")
        output = self.folder / "first.pptx"
        self.assertEqual(digest(output), digest(self.folder / "second.pptx"), "PPTX build is not deterministic")
        self.assertEqual(digest(self.template), self.template_hash, "template was modified")
        output_protected = protected_hashes(output)
        template_protected = protected_hashes(self.template)
        self.assertFalse(set(template_protected) - set(output_protected))
        for part, expected_hash in template_protected.items():
            self.assertEqual(output_protected[part], expected_hash, part)
        with zipfile.ZipFile(str(output), "r") as archive:
            names = archive.namelist()
            slides = sorted(name for name in names if name.startswith("ppt/slides/slide") and name.endswith(".xml"))
            notes = sorted(name for name in names if name.startswith("ppt/notesSlides/notesSlide") and name.endswith(".xml"))
            self.assertEqual(len(slides), 2)
            self.assertEqual(len(notes), 2)
            all_slide_xml = b"".join(archive.read(name) for name in slides)
            self.assertIn(b"<a:tbl>", all_slide_xml)
            self.assertIn(b"<p:pic>", all_slide_xml)
            all_notes = b"".join(archive.read(name) for name in notes).decode("utf-8")
            self.assertIn("Transition", all_notes)
            self.assertIn("condition C", all_notes)
        resolved = json.loads((self.folder / "first-evidence-map.json").read_text(encoding="utf-8"))
        self.assertEqual([item["status"] for item in resolved["slides"]], ["built", "built"])
        for slide in resolved["slides"]:
            self.assertTrue(slide["layout_part"].startswith("ppt/slideLayouts/"))
            self.assertTrue(any(item["purpose"] == "title" for item in slide["placeholders"]))
        report = quality_gate.evaluate(resolved, quality_gate.pptx_pages(output), build_report=first)
        self.assertEqual(report["status"], "review_required")
        self.assertEqual(report["errors"], [])
        self.assertEqual(len(report["slides"]), 2)
        self.assertTrue(all(set(item["visual_checklist"]) == set(quality_gate.VISUAL_CHECKS)
                            for item in report["slides"]))

    def test_failure_does_not_modify_template_or_claim_output(self):
        bad = copy.deepcopy(self.plan)
        bad["sources"][0]["sha256"] = "0" * 64
        path = self.folder / "bad-plan.json"
        write_json(path, bad)
        with self.assertRaises(build_deck.BuildError):
            build_deck.build_deck(path, self.template, self.folder / "bad.pptx",
                                  self.folder / "bad-resolved.json", self.folder / "bad-build.json")
        self.assertFalse((self.folder / "bad.pptx").exists())
        self.assertFalse((self.folder / "bad-build.json").exists())
        self.assertEqual(digest(self.template), self.template_hash)

    def test_narrative_failure_is_not_a_pass(self):
        report = self.build("quality")
        resolved_path = self.folder / "quality-evidence-map.json"
        resolved = json.loads(resolved_path.read_text(encoding="utf-8"))
        resolved["slides"][0]["action_title"] = "Results"
        resolved["slides"][0]["notes"]["backup"] = resolved["slides"][0]["notes"]["emphasis"]
        result = quality_gate.evaluate(resolved, quality_gate.pptx_pages(self.folder / "quality.pptx"),
                                       build_report=report)
        self.assertEqual(result["status"], "failed")
        self.assertTrue(any("action title" in item for item in result["errors"]))
        self.assertTrue(any("duplicate" in item for item in result["errors"]))

    def test_real_potx_becomes_presentation_without_replacing_lineage(self):
        import zipfile
        potx = self.folder / "template.potx"
        with zipfile.ZipFile(str(self.template), "r") as source, zipfile.ZipFile(str(potx), "w") as target:
            for info in source.infolist():
                data = source.read(info.filename)
                if info.filename == "[Content_Types].xml":
                    data = data.replace(b"presentationml.presentation.main+xml",
                                        b"presentationml.template.main+xml")
                target.writestr(info, data)
        report = build_deck.build_deck(self.plan_path, potx, self.folder / "from-potx.pptx",
                                       self.folder / "from-potx.json", self.folder / "from-potx-build.json")
        self.assertTrue(report["output"]["potx_converted_to_presentation"])
        with zipfile.ZipFile(str(self.folder / "from-potx.pptx"), "r") as archive:
            content = archive.read("[Content_Types].xml")
            self.assertIn(b"presentationml.presentation.main+xml", content)
            self.assertNotIn(b"presentationml.template.main+xml", content)
        output_parts = protected_hashes(self.folder / "from-potx.pptx")
        for part, expected_hash in protected_hashes(potx).items():
            self.assertEqual(output_parts[part], expected_hash, part)

    def test_body_placeholder_font_size_is_inherited_not_overridden(self):
        import pptx
        presentation = pptx.Presentation(str(self.template))
        slide = presentation.slides.add_slide(presentation.slide_layouts[1])
        body = slide.placeholders[1]
        build_deck.set_body(body, ["Inherit the synthetic template body size"], "fallback", pptx.util)
        for paragraph in body.text_frame.paragraphs:
            for run in paragraph.runs:
                self.assertIsNone(run.font.size, "placeholder run must inherit layout/theme size")
        textbox = slide.shapes.add_textbox(0, 0, 100000, 100000)
        build_deck.set_body(textbox, ["Non-placeholder fallback"], "fallback", pptx.util)
        self.assertEqual(textbox.text_frame.paragraphs[0].runs[0].font.size, pptx.util.Pt(20))

    def test_full_real_export_when_office_is_available(self):
        built = self.build("render")
        tools = render_deck.discover_tools({}, path_search=True)
        if not tools["office"] or not tools["pdf"]:
            self.skipTest("No actual Office/LibreOffice plus PDF renderer pair discovered; full export not claimed")
        record = render_deck.render(self.folder / "render.pptx", None, self.folder / "render.pdf",
                                    self.folder / "render-previews", self.folder / "export-record.json")
        self.assertEqual(record["status"], "complete")
        self.assertEqual(record["previews"]["png_count"], 2)
        self.assertEqual(record["input_pptx"]["sha256"], digest(self.folder / "render.pptx"))


@unittest.skipUnless(HAS_PPTX, "python-pptx/Pillow not importable; scoped-edit fixtures skipped")
class ScopedEditTests(SyntheticBase):
    def setUp(self):
        super().setUp()
        import pptx
        self.template = self.folder / "template.pptx"
        pptx.Presentation().save(str(self.template))
        self.plan = make_plan(self.folder)
        self.plan_path = self.folder / "evidence_map.json"
        write_json(self.plan_path, self.plan)
        self.baseline = self.folder / "baseline-source.pptx"
        self.build_report = build_deck.build_deck(
            self.plan_path, self.template, self.baseline, self.folder / "resolved.json",
            self.folder / "build.json")
        self.baseline_hash = digest(self.baseline)
        self.package = pptx_diff.load_package(self.baseline)
        self.slides = pptx_diff.slide_inventory(self.package)

    def shape_target(self, slide_number, predicate):
        report = self.build_report["slides"][slide_number - 1]
        matches = [shape for shape in report["shapes"] if predicate(shape)]
        self.assertEqual(len(matches), 1)
        shape = matches[0]
        return {"slide_number": slide_number, "slide_part": self.slides[slide_number - 1]["part"],
                "shape_id": shape["shape_id"], "shape_name": shape["shape_name"],
                "text_fingerprint": shape["text_fingerprint"]}

    def notes_target(self, slide_number):
        slide = self.slides[slide_number - 1]
        root = scoped_edit.parse_xml(self.package["members"][slide["notes_part"]], slide["notes_part"])
        body = scoped_edit.notes_body(root)
        return {"slide_number": slide_number, "slide_part": slide["part"],
                "notes_fingerprint": scoped_edit.fingerprint(scoped_edit.shape_text(body))}

    def apply(self, spec, baseline=None, parent=None, work="work", output="output"):
        path = self.folder / (spec["version_id"] + "-operations.json")
        write_json(path, spec)
        return scoped_edit.apply_version(path, baseline or self.baseline, self.folder / work,
                                         self.folder / output, parent)

    def spec(self, version, operations):
        return {"case_id": "synthetic-production-test", "version_id": version,
                "instruction": "Apply only the declared synthetic local edit", "reason": "Exercise scoped production editing",
                "author": "synthetic test", "operations": operations}

    def chart_connector_baseline(self, name="chart-connector-baseline.pptx"):
        """Add a real native chart/workbook and connected connector to a synthetic deck."""
        import pptx
        from pptx.chart.data import ChartData
        from pptx.enum.chart import XL_CHART_TYPE
        from pptx.enum.shapes import MSO_CONNECTOR
        from pptx.util import Inches
        from lxml import etree
        presentation = pptx.Presentation(str(self.baseline))
        chart_data = ChartData()
        chart_data.categories = ["Synthetic A", "Synthetic B"]
        chart_data.add_series("Toy series", (2.0, 3.0))
        presentation.slides[1].shapes.add_chart(
            XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(1), Inches(2), Inches(4), Inches(2), chart_data)
        title = self.shape_target(1, lambda item: item.get("placeholder") and
                                  item["placeholder"]["type"] in ("TITLE", "CENTER_TITLE"))
        callout = self.shape_target(1, lambda item: item["text_fingerprint"] == scoped_edit.fingerprint("Condition C only"))
        connector = presentation.slides[0].shapes.add_connector(
            MSO_CONNECTOR.STRAIGHT, Inches(1), Inches(1), Inches(2), Inches(2))
        connection_props = connector._element.find("p:nvCxnSpPr/p:cNvCxnSpPr", scoped_edit.NS)
        for tag, shape_id in (("stCxn", title["shape_id"]), ("endCxn", callout["shape_id"])):
            node = etree.SubElement(connection_props, "{%s}%s" % (scoped_edit.NS["a"], tag))
            node.set("id", str(shape_id))
            node.set("idx", "0")
        destination = self.folder / name
        presentation.save(str(destination))
        return destination, title, callout

    def test_unrelated_parent_hash_is_rejected_before_version_creation(self):
        unrelated = self.folder / "unrelated-parent.pptx"
        unrelated.write_bytes(self.baseline.read_bytes() + b"unrelated-parent-bytes")
        title = self.shape_target(1, lambda item: item.get("placeholder") and
                                  item["placeholder"]["type"] in ("TITLE", "CENTER_TITLE"))
        with self.assertRaises(scoped_edit.SetupError) as caught:
            self.apply(self.spec("v001", [{"operation": "replace_text", "target": title,
                                           "old": "Toy B reports", "new": "Synthetic B reports"}]),
                       parent=unrelated)
        self.assertIn("current case version index", str(caught.exception))
        self.assertFalse((self.folder / "work/versions/v001").exists())
        self.assertFalse((self.folder / "output/versions/index.json").exists())

    def test_index_baseline_mismatch_is_rejected_before_version_creation(self):
        unrelated = self.folder / "other-chain-parent.pptx"
        unrelated.write_bytes(self.baseline.read_bytes() + b"other-chain")
        index_path = self.folder / "output/versions/index.json"
        index_path.parent.mkdir(parents=True)
        write_json(index_path, {"case_id": "synthetic-production-test",
                                "baseline": {"sha256": "0" * 64},
                                "versions": [{"candidate_sha256": digest(unrelated)}]})
        title = self.shape_target(1, lambda item: item.get("placeholder") and
                                  item["placeholder"]["type"] in ("TITLE", "CENTER_TITLE"))
        with self.assertRaises(scoped_edit.SetupError) as caught:
            self.apply(self.spec("v001", [{"operation": "replace_text", "target": title,
                                           "old": "Toy B reports", "new": "Synthetic B reports"}]),
                       parent=unrelated)
        self.assertIn("baseline hash differs", str(caught.exception))
        self.assertFalse((self.folder / "work/versions/v001").exists())
        self.assertFalse((self.folder / "output/versions/v001").exists())

    def test_text_notes_move_versions_and_existing_diff_cli(self):
        title = self.shape_target(1, lambda item: item.get("placeholder") and
                                  item["placeholder"]["type"] in ("TITLE", "CENTER_TITLE"))
        first = self.apply(self.spec("v001", [{"operation": "replace_text", "target": title,
                                               "old": "Toy B reports", "new": "Synthetic B reports"}]))
        self.assertEqual(first["status"], "candidate")
        first_diff = json.loads((self.folder / "output/versions/v001/diff.json").read_text(encoding="utf-8"))
        self.assertEqual(first_diff["scope_violations"], [])
        self.assertEqual([item["slide_number"] for item in first_diff["slide_text_diffs"]], [1])
        self.assertEqual(digest(self.baseline), self.baseline_hash)
        second = self.apply(self.spec("v002", [{"operation": "edit_notes", "target": self.notes_target(2),
                                                "notes": {"transition": "Link the contextual visual without adding a result.",
                                                          "emphasis": "Keep the non-quantitative limitation explicit for reviewers.",
                                                          "backup": "Answer questions from the recorded source statement only."}}]),
                            parent=first["candidate_path"])
        self.assertEqual(second["status"], "candidate")
        second_diff = json.loads((self.folder / "output/versions/v002/diff.json").read_text(encoding="utf-8"))
        self.assertEqual(second_diff["slide_text_diffs"], [])
        self.assertEqual([item["slide_number"] for item in second_diff["notes_text_diffs"]], [2])
        callout = self.shape_target(1, lambda item: item["text_fingerprint"] == scoped_edit.fingerprint("Condition C only"))
        third = self.apply(self.spec("v003", [{"operation": "move_shape", "target": callout, "dx": 1000}]),
                           parent=second["candidate_path"])
        self.assertEqual(third["status"], "candidate")
        index = json.loads((self.folder / "output/versions/index.json").read_text(encoding="utf-8"))
        self.assertEqual([item["version_id"] for item in index["versions"]], ["v001", "v002", "v003"])
        self.assertEqual(index["final_version"], "")
        self.assertTrue(all(item["verification"]["baseline_unchanged"] for item in index["versions"]))
        compatible = pptx_diff.main(["--before", second["candidate_path"], "--after", third["candidate_path"],
                                     "--output", str(self.folder / "compatible-diff.json"),
                                     "--expect-slide", "1", "--enforce-scope"])
        self.assertEqual(compatible, 0)

    def test_scoped_edit_determinism_and_unknown_part_preservation(self):
        modified = self.folder / "baseline-with-unknown.pptx"
        slide_one = self.slides[0]["part"]
        extended = self.package["members"][slide_one].replace(
            b"<p:sld ", b'<p:sld xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" xmlns:p14="http://schemas.microsoft.com/office/powerpoint/2010/main" mc:Ignorable="p14" p14:custom="keep" ', 1)
        scoped_edit.write_candidate(self.baseline, modified, {slide_one: extended},
                                    {"ppt/customData/unknown.bin": b"keep-me\x00\xff"})
        title = self.shape_target(1, lambda item: item.get("placeholder") and
                                  item["placeholder"]["type"] in ("TITLE", "CENTER_TITLE"))
        spec = self.spec("v001", [{"operation": "replace_text", "target": title,
                                   "old": "Toy B reports", "new": "Synthetic B reports"}])
        first = self.apply(spec, baseline=modified, work="work-a", output="output-a")
        second = self.apply(spec, baseline=modified, work="work-b", output="output-b")
        self.assertEqual(first["candidate_sha256"], second["candidate_sha256"])
        package = pptx_diff.load_package(first["candidate_path"])
        self.assertEqual(package["members"]["ppt/customData/unknown.bin"], b"keep-me\x00\xff")
        self.assertIn(b'mc:Ignorable="p14"', package["members"][slide_one])
        self.assertIn(b'p14:custom="keep"', package["members"][slide_one])
        self.assertEqual(digest(modified), digest(self.folder / "work-a/baseline/starting_deck.pptx"))

    def test_scientific_drift_and_ambiguous_target_are_rejected(self):
        title = self.shape_target(1, lambda item: item.get("placeholder") and
                                  item["placeholder"]["type"] in ("TITLE", "CENTER_TITLE"))
        changed = self.apply(self.spec("v001", [{"operation": "replace_text", "target": title,
                                                 "old": "2.0", "new": "9.9"}]))
        self.assertEqual(changed["status"], "rejected")
        self.assertIn("protected scientific tokens", changed["error"])
        self.assertEqual(changed["candidate_sha256"], self.baseline_hash)
        ambiguous = dict(title)
        ambiguous = {"slide_number": 1, "slide_part": title["slide_part"], "shape_id": title["shape_id"]}
        rejected = self.apply(self.spec("v002", [{"operation": "replace_text", "target": ambiguous,
                                                  "old": "Toy B reports", "new": "Synthetic B reports"}]))
        self.assertEqual(rejected["status"], "rejected")
        self.assertIn("at least two stable identity", rejected["error"])
        index = json.loads((self.folder / "output/versions/index.json").read_text(encoding="utf-8"))
        self.assertEqual([item["status"] for item in index["versions"]], ["rejected", "rejected"])

    def test_out_of_scope_diff_is_failure(self):
        candidate = self.folder / "out-of-scope.pptx"
        part = self.slides[1]["part"]
        changed = self.package["members"][part].replace(b"schematic", b"altered", 1)
        scoped_edit.write_candidate(self.baseline, candidate, {part: changed}, {})
        code = pptx_diff.main(["--before", str(self.baseline), "--after", str(candidate),
                               "--output", str(self.folder / "out-of-scope-diff.json"),
                               "--expect-slide", "1", "--enforce-scope"])
        self.assertEqual(code, 1)
        report = json.loads((self.folder / "out-of-scope-diff.json").read_text(encoding="utf-8"))
        self.assertTrue(report["scope_violations"])

    def test_sourced_image_replacement_is_scoped_and_shared_media_retained(self):
        replacement = self.folder / "replacement.png"
        write_source_png(replacement, 160, 160)
        picture_id = self.build_report["slides"][1]["visual"]["shape_id"]
        target = self.shape_target(2, lambda item: item["shape_id"] == picture_id)
        record = self.apply(self.spec("v001", [{"operation": "replace_sourced_image", "target": target,
                                                "asset_path": str(replacement), "asset_sha256": digest(replacement),
                                                "evidence": {"source_id": "S2", "pdf_page": 1,
                                                             "verbatim": "Synthetic replacement fixture.",
                                                             "source_sha256": digest(replacement)}}]))
        self.assertEqual(record["status"], "candidate")
        diff = json.loads((self.folder / "output/versions/v001/diff.json").read_text(encoding="utf-8"))
        self.assertEqual(diff["scope_violations"], [])
        self.assertTrue(any(item["kind"] == "media" and item["state"] == "added" for item in diff["changed_parts"]))
        original_media = [name for name in self.package["members"] if name.startswith("ppt/media/")]
        candidate_package = pptx_diff.load_package(record["candidate_path"])
        for name in original_media:
            self.assertEqual(candidate_package["members"][name], self.package["members"][name])

    def test_image_replacement_clears_or_explicitly_recomputes_crop(self):
        import xml.etree.ElementTree as ET
        replacement = self.folder / "crop-replacement.png"
        write_source_png(replacement, 160, 160)
        picture_id = self.build_report["slides"][1]["visual"]["shape_id"]
        target = self.shape_target(2, lambda item: item["shape_id"] == picture_id)
        slide_part = self.slides[1]["part"]
        cropped = self.package["members"][slide_part].replace(
            b"</a:blip>", b'</a:blip><a:srcRect l="10000" t="20000" r="30000" b="5000"/>', 1)
        cropped_baseline = self.folder / "cropped-baseline.pptx"
        scoped_edit.write_candidate(self.baseline, cropped_baseline, {slide_part: cropped}, {})
        operation = {"operation": "replace_sourced_image", "target": target,
                     "asset_path": str(replacement), "asset_sha256": digest(replacement),
                     "evidence": {"source_id": "S2", "pdf_page": 1,
                                  "verbatim": "Synthetic crop replacement fixture.",
                                  "source_sha256": digest(replacement)}}
        first = self.apply(self.spec("v001", [operation]), baseline=cropped_baseline)
        self.assertEqual(first["status"], "candidate")
        candidate = pptx_diff.load_package(first["candidate_path"])
        root = ET.fromstring(candidate["members"][slide_part])
        picture = next(item for item in root.findall(".//p:pic", scoped_edit.NS)
                       if int(item.find("p:nvPicPr/p:cNvPr", scoped_edit.NS).get("id")) == picture_id)
        self.assertIsNone(picture.find("p:blipFill/a:srcRect", scoped_edit.NS),
                          "old source crop must not be silently applied to a different image")
        self.assertEqual(first["operations"][0]["crop"]["mode"], "full_replacement")
        explicit = dict(operation)
        explicit["crop"] = [40, 20, 120, 140]
        second = self.apply(self.spec("v002", [explicit]), parent=first["candidate_path"])
        candidate = pptx_diff.load_package(second["candidate_path"])
        root = ET.fromstring(candidate["members"][slide_part])
        picture = next(item for item in root.findall(".//p:pic", scoped_edit.NS)
                       if int(item.find("p:nvPicPr/p:cNvPr", scoped_edit.NS).get("id")) == picture_id)
        crop = picture.find("p:blipFill/a:srcRect", scoped_edit.NS)
        self.assertEqual({key: crop.get(key) for key in ("l", "t", "r", "b")},
                         {"l": "25000", "t": "12500", "r": "25000", "b": "12500"})
        extent = picture.find("p:spPr/a:xfrm/a:ext", scoped_edit.NS)
        actual_ratio = int(extent.get("cx")) / int(extent.get("cy"))
        self.assertAlmostEqual(actual_ratio, 80 / 120, delta=0.01)
        self.assertEqual(second["operations"][0]["crop"]["visible_pixels"], [80, 120])

    def test_image_media_name_collision_never_reuses_different_bytes(self):
        replacement = self.folder / "collision-replacement.png"
        write_source_png(replacement, 90, 60)
        collision_name = "ppt/media/scoped_%s.png" % digest(replacement)[:20]
        collision_baseline = self.folder / "collision-baseline.pptx"
        scoped_edit.write_candidate(self.baseline, collision_baseline, {},
                                    {collision_name: b"different pre-existing media bytes"})
        picture_id = self.build_report["slides"][1]["visual"]["shape_id"]
        target = self.shape_target(2, lambda item: item["shape_id"] == picture_id)
        record = self.apply(self.spec("v001", [{
            "operation": "replace_sourced_image", "target": target,
            "asset_path": str(replacement), "asset_sha256": digest(replacement),
            "evidence": {"source_id": "S2", "pdf_page": 1,
                         "verbatim": "Synthetic media collision fixture.",
                         "source_sha256": digest(replacement)}}]), baseline=collision_baseline)
        self.assertEqual(record["status"], "candidate")
        candidate = pptx_diff.load_package(record["candidate_path"])
        self.assertEqual(candidate["members"][collision_name], b"different pre-existing media bytes")
        self.assertNotEqual(record["operations"][0]["new_media"], collision_name)
        self.assertEqual(candidate["members"][record["operations"][0]["new_media"]], replacement.read_bytes())

    def test_chart_workbook_connector_ids_and_run_formatting_survive_local_edit(self):
        import xml.etree.ElementTree as ET
        augmented, title, callout = self.chart_connector_baseline()
        before = pptx_diff.load_package(augmented)
        chart_parts = {name: data for name, data in before["members"].items()
                       if name.startswith("ppt/charts/") or name.startswith("ppt/embeddings/")}
        self.assertTrue(any(name.startswith("ppt/charts/chart") and name.endswith(".xml") for name in chart_parts))
        self.assertTrue(any(name.startswith("ppt/embeddings/") for name in chart_parts))
        record = self.apply(self.spec("v001", [
            {"operation": "replace_text", "target": title,
             "old": "Toy B reports", "new": "Synthetic B reports"},
            {"operation": "move_shape", "target": callout, "dx": 1000}
        ]), baseline=augmented)
        self.assertEqual(record["status"], "candidate")
        after = pptx_diff.load_package(record["candidate_path"])
        for name, data in chart_parts.items():
            self.assertEqual(after["members"][name], data, name)
        def title_run_properties(package):
            root = ET.fromstring(package["members"][self.slides[0]["part"]])
            shape = next(item for item in root.findall(".//p:sp", scoped_edit.NS)
                         if item.find("p:nvSpPr/p:cNvPr", scoped_edit.NS).get("id") == str(title["shape_id"]))
            return [ET.tostring(node) for node in shape.findall(".//a:rPr", scoped_edit.NS)]
        self.assertEqual(title_run_properties(after), title_run_properties(before),
                         "text editing must not replace run fonts/language/hyperlink properties")
        slide = ET.fromstring(after["members"][self.slides[0]["part"]])
        self.assertEqual([node.get("id") for node in slide.findall(".//a:stCxn", scoped_edit.NS)],
                         [str(title["shape_id"])])
        self.assertEqual([node.get("id") for node in slide.findall(".//a:endCxn", scoped_edit.NS)],
                         [str(callout["shape_id"])])
        moved = next(shape for shape in slide.findall(".//p:sp", scoped_edit.NS)
                     if shape.find("p:nvSpPr/p:cNvPr", scoped_edit.NS) is not None and
                     shape.find("p:nvSpPr/p:cNvPr", scoped_edit.NS).get("id") == str(callout["shape_id"]))
        self.assertIsNotNone(moved)

    def test_new_broken_connector_and_chart_workbook_are_integrity_regressions(self):
        import xml.etree.ElementTree as ET
        import zipfile
        augmented, title, callout = self.chart_connector_baseline("integrity-baseline.pptx")
        before = pptx_diff.load_package(augmented)
        slide_part = self.slides[0]["part"]
        slide = ET.fromstring(before["members"][slide_part])
        slide.find(".//a:stCxn", scoped_edit.NS).set("id", "999999")
        changed_slide = ET.tostring(slide, encoding="utf-8", xml_declaration=True)
        workbook = next(name for name in before["members"] if name.startswith("ppt/embeddings/"))
        broken = self.folder / "broken-integrity.pptx"
        with zipfile.ZipFile(str(augmented), "r") as source, zipfile.ZipFile(str(broken), "w") as target:
            for info in source.infolist():
                if info.filename == workbook:
                    continue
                target.writestr(info, changed_slide if info.filename == slide_part else source.read(info.filename))
        after = pptx_diff.load_package(broken)
        report = pptx_diff.build_report(before, after)
        self.assertTrue(any(item["kind"] == "connector_reference" for item in report["integrity_regressions"]))
        self.assertTrue(any(item["kind"] == "missing_internal_target" and item["target"] == workbook
                            for item in report["integrity_regressions"]))
        changed_parts = {item["part"] for item in report["changed_parts"]}
        violations = pptx_diff.enforce_scope(report, {1}, changed_parts)
        self.assertTrue(any("integrity regression" in item for item in violations))


def main():
    global WORK_ROOT
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work-dir", help="keep synthetic test artifacts under this new/empty directory")
    parser.add_argument("--report", help="write actual unittest result summary JSON")
    args = parser.parse_args()
    if args.work_dir:
        WORK_ROOT = Path(args.work_dir).resolve()
        WORK_ROOT.mkdir(parents=True, exist_ok=True)
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    summary = {
        "schema_version": "1.0", "synthetic": True,
        "status": "passed" if result.wasSuccessful() else "failed",
        "tests_run": result.testsRun, "failures": [str(item[0]) for item in result.failures],
        "errors": [str(item[0]) for item in result.errors],
        "skipped": [{"test": str(item[0]), "reason": item[1]} for item in result.skipped],
        "python_pptx_importable": HAS_PPTX,
        "scope": "synthetic production-chain tests only; no official score or scientific certification"
    }
    if args.report:
        write_json(args.report, summary)
    print(json.dumps(summary, ensure_ascii=True, indent=2))
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
