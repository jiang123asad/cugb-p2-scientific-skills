#!/usr/bin/env python3
"""End-to-end synthetic tests; no official case, answer, score, or scientific claim.

With python-pptx installed this creates a real minimal template and exercises plan ->
PPTX -> notes/QA/evidence matrix plus deterministic rebuilds and failure cases. Real Office export is
attempted only when discovered; otherwise that test is skipped and the renderer's real
failure record is tested. PDF rasterization is tested with an actual available renderer.
"""
import argparse
import copy
import hashlib
import importlib.util
import io
import json
import os
import shutil
import struct
import sys
import tempfile
import time
import unittest
import zlib
from unittest import mock
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import build_deck
import quality_gate
import render_deck
import audit_presentation
import result_bootstrap
import evidence_matrix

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
        "schema_version": "1.0", "case_id": "synthetic-production-test",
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

    def test_export_record_cannot_overwrite_input_pptx(self):
        import zipfile
        source = self.folder / "protected-input.pptx"
        presentation = b'''<p:presentation xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><p:sldIdLst><p:sldId id="256" r:id="rId1"/></p:sldIdLst></p:presentation>'''
        rels = b'''<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="slides/slide1.xml"/></Relationships>'''
        with zipfile.ZipFile(str(source), "w") as archive:
            archive.writestr("ppt/presentation.xml", presentation)
            archive.writestr("ppt/_rels/presentation.xml.rels", rels)
            archive.writestr("ppt/slides/slide1.xml", b"<p:sld xmlns:p=\"http://schemas.openxmlformats.org/presentationml/2006/main\"/>")
        before = digest(source)
        with mock.patch("sys.stderr", new=io.StringIO()):
            code = render_deck.main(["--pptx", str(source), "--pdf", str(self.folder / "out.pdf"),
                                     "--preview-dir", str(self.folder / "previews"), "--record", str(source)])
        self.assertEqual(code, 1)
        self.assertEqual(digest(source), before)

    def test_unknown_pdf_count_still_uses_real_renderer_with_warning(self):
        source = self.folder / "unknown-count-input.pdf"
        write_source_pdf(source, ["Synthetic unknown-count renderer test."])
        tools = render_deck.discover_tools({}, path_search=True)
        if not tools["pdf"]:
            self.skipTest("No actual PDF renderer is available")
        with mock.patch("render_deck.pdf_page_count", return_value=(None, "unavailable: synthetic parser limit")):
            result = render_deck.rasterize_pdf(tools["pdf"][0], source, self.folder / "unknown-previews", 96,
                                               self.folder / "unknown-logs")
        self.assertIsNone(result["page_count"])
        self.assertEqual(result["rendered_page_count"], 1)
        self.assertEqual(result["png_count"], 1)
        self.assertTrue(result["warnings"])
        self.assertTrue((self.folder / "unknown-previews" / "slide-001.png").is_file())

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
        (self.folder / "out.pdf").write_bytes(b"stale output that must not survive")
        (self.folder / "out-previews").mkdir()
        (self.folder / "out-previews" / "slide-001.png").write_bytes(b"stale preview")
        try:
            os.environ["PATH"] = str(self.folder / "empty-path")
            with self.assertRaises(render_deck.RenderError):
                render_deck.render(source, None, self.folder / "out.pdf", self.folder / "out-previews",
                                   self.folder / "export_record.json")
        finally:
            os.environ["PATH"] = old_path
        record = json.loads((self.folder / "export_record.json").read_text(encoding="utf-8"))
        self.assertEqual(record["status"], "failed")
        self.assertFalse((self.folder / "out.pdf").exists())
        self.assertFalse((self.folder / "out-previews" / "slide-001.png").exists())
        self.assertEqual(len(record["missing_artifacts"]), 2)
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


class DeterministicRegressionTests(SyntheticBase):
    """Reproduce package, result, renderer, and evidence regressions locally."""

    def test_duplicate_relationship_id_is_rejected(self):
        import zipfile
        path = self.folder / "duplicate-relationship.pptx"
        rels = b'''<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
        <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>
        <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesSlide" Target="../notesSlides/notesSlide1.xml"/>
        </Relationships>'''
        with zipfile.ZipFile(str(path), "w") as archive:
            archive.writestr("ppt/slides/_rels/slide1.xml.rels", rels)
            archive.writestr("ppt/slideLayouts/slideLayout1.xml", b"<x/>")
            archive.writestr("ppt/notesSlides/notesSlide1.xml", b"<x/>")
        audit = audit_presentation.Audit()
        with zipfile.ZipFile(str(path), "r") as archive:
            audit_presentation.relationships(archive, "ppt/slides/slide1.xml", audit)
        self.assertTrue(any("duplicate relationship" in item.casefold() for item in audit.errors), audit.errors)

    def test_duplicate_presentation_slide_id_is_rejected(self):
        import zipfile
        path = self.folder / "duplicate-slide-id.pptx"
        presentation = b'''<p:presentation xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><p:sldIdLst><p:sldId id="256" r:id="rId1"/><p:sldId id="256" r:id="rId2"/></p:sldIdLst></p:presentation>'''
        rels = b'''<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="slides/slide1.xml"/><Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="slides/slide2.xml"/></Relationships>'''
        with zipfile.ZipFile(str(path), "w") as archive:
            archive.writestr("[Content_Types].xml", b"<Types/>")
            archive.writestr("ppt/presentation.xml", presentation)
            archive.writestr("ppt/_rels/presentation.xml.rels", rels)
            archive.writestr("ppt/slides/slide1.xml", b"<x/>")
            archive.writestr("ppt/slides/slide2.xml", b"<x/>")
        audit = audit_presentation.Audit()
        with zipfile.ZipFile(str(path), "r") as archive:
            self.assertEqual(len(audit_presentation.slide_order(archive, audit)), 2)
        self.assertTrue(any("duplicate presentation slide id" in item.casefold() for item in audit.errors), audit.errors)

    def test_duplicate_shape_id_is_rejected(self):
        import zipfile
        path = self.folder / "duplicate-shape-id.pptx"
        slide_xml = b'''<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><p:cSld><p:spTree><p:sp><p:nvSpPr><p:cNvPr id="7" name="one"/></p:nvSpPr><p:txBody><a:p><a:r><a:t>Claim</a:t></a:r></a:p></p:txBody></p:sp><p:sp><p:nvSpPr><p:cNvPr id="7" name="two"/></p:nvSpPr></p:sp></p:spTree></p:cSld></p:sld>'''
        with zipfile.ZipFile(str(path), "w") as archive:
            archive.writestr("ppt/slides/slide1.xml", slide_xml)
        plan = {"schema_version": "1.0", "sources": [{"source_id": "S1", "path": "synthetic", "sha256": "0" * 64, "bytes": 1}],
                "constraints": {"slide_count": 1, "duration_minutes": 1},
                "slides": [{"slide_number": 1, "slide_id": "s01", "role": "evidence", "claim": "Claim",
                            "audience_takeaway": "Synthetic takeaway", "time_seconds": 60, "layout_part": "", "status": "built",
                            "evidence": [{"source_id": "S1", "support": "direct", "pdf_page": 1, "section": "S", "object": "P1",
                                          "verbatim": "Claim", "evidence_kind": "observation", "strength": "Synthetic", "limitations": "Synthetic", "numeric_literals": []}],
                            "notes": {"transition": "Synthetic transition", "emphasis": "Synthetic emphasis", "backup": "Synthetic backup"}, "placeholders": []}]}
        audit = audit_presentation.Audit()
        with zipfile.ZipFile(str(path), "r") as archive:
            audit_presentation.audit_plan_and_slides(archive, ["ppt/slides/slide1.xml"], plan, audit)
        self.assertTrue(any("duplicate shape id" in item.casefold() for item in audit.errors), audit.errors)

    def test_extra_canonical_preview_is_not_ignored(self):
        preview = self.folder / "previews"
        preview.mkdir()
        write_source_png(preview / "slide-001.png")
        write_source_png(preview / "slide-002.png")
        audit = audit_presentation.Audit()
        audit_presentation.audit_previews(preview, 1, audit)
        self.assertTrue(any("extra" in item.casefold() and "slide-002.png" in item for item in audit.errors), audit.errors)

    def test_bootstrap_merge_reports_actual_status(self):
        case_path = self.folder / "case.json"
        result_path = self.folder / "result.json"
        write_json(case_path, {"case_id": "synthetic-contract", "output_contract": {"properties": {
            "case_id": {"type": "string"}, "status": {"type": "string", "enum": ["partial", "complete"]},
            "presentation": {"type": "string"}}}})
        write_json(result_path, {"case_id": "synthetic-contract", "status": "complete", "presentation": "deck.pptx"})
        stream = io.StringIO()
        with mock.patch("sys.stdout", new=stream):
            code = result_bootstrap.main(["--case", str(case_path), "--output", str(result_path), "--merge"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(stream.getvalue())["status"], "complete")

    def test_bootstrap_merge_refuses_case_id_change(self):
        case_path = self.folder / "case.json"
        result_path = self.folder / "result.json"
        write_json(case_path, {"case_id": "new-case", "output_contract": {"properties": {"case_id": {"type": "string"}, "status": {"type": "string"}}}})
        write_json(result_path, {"case_id": "old-case", "status": "partial"})
        with mock.patch("sys.stderr", new=io.StringIO()):
            code = result_bootstrap.main(["--case", str(case_path), "--output", str(result_path), "--merge"])
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(result_path.read_text(encoding="utf-8"))["case_id"], "old-case")

    def test_importable_pymupdf_is_discovered_without_path_tools(self):
        if importlib.util.find_spec("pymupdf") is None:
            self.skipTest("PyMuPDF is not importable in this runtime")
        with mock.patch("render_deck.shutil.which", return_value=None):
            tools = render_deck.discover_tools({}, path_search=True)
        self.assertTrue(any(tool["kind"] == "pymupdf" for tool in tools["pdf"]), tools)

    def test_unknown_pdf_page_count_is_warning_not_parser_crash(self):
        path = self.folder / "unknown-pages.pdf"
        path.write_bytes(b"%PDF-1.4\n% synthetic unknown page tree\n%%EOF\n")
        with mock.patch("render_deck.importlib.util.find_spec", return_value=None):
            count, method = render_deck.pdf_page_count(path)
        self.assertIsNone(count)
        self.assertIn("unavailable", method)

    def test_early_render_failure_removes_stale_exports(self):
        pdf = self.folder / "stale.pdf"
        previews = self.folder / "previews"
        previews.mkdir()
        preview = previews / "slide-001.png"
        pdf.write_bytes(b"stale")
        preview.write_bytes(b"stale")
        with mock.patch("sys.stderr", new=io.StringIO()):
            code = render_deck.main(["--pptx", str(self.folder / "missing.pptx"), "--pdf", str(pdf),
                                     "--preview-dir", str(previews), "--record", str(self.folder / "record.json")])
        self.assertEqual(code, 1)
        self.assertFalse(pdf.exists())
        self.assertFalse(preview.exists())
        record = json.loads((self.folder / "record.json").read_text(encoding="utf-8"))
        self.assertEqual(record["status"], "failed")
        self.assertIn(str(pdf.resolve()), record.get("missing_artifacts", []))

    def test_malformed_numeric_literals_are_quality_errors_not_exceptions(self):
        plan = make_plan(self.folder)
        slide = plan["slides"][0]
        slide["evidence"][0]["numeric_literals"] = None
        errors, warnings = [], []
        quality_gate.check_evidence(slide, {"S1"}, "2.0 units 3.0 units", errors, warnings)
        self.assertTrue(any("numeric_literals" in item for item in errors), errors)

    def test_numeric_literal_cannot_match_inside_a_different_number(self):
        plan = make_plan(self.folder)
        slide = plan["slides"][0]
        slide["evidence"][0]["numeric_literals"] = ["2.0 units"]
        errors, warnings = [], []
        quality_gate.check_evidence(slide, {"S1"}, "12.0 units", errors, warnings)
        self.assertTrue(any("2.0 units" in item and "not visible" in item for item in errors), errors)

    def test_quality_gate_checks_fixed_duration(self):
        plan = make_plan(self.folder)
        plan["constraints"]["duration_minutes"] = 3
        pages = []
        for slide in plan["slides"]:
            pages.append({"slide_number": slide["slide_number"], "part": "synthetic", "slide_text": (slide["action_title"] + " " + " ".join(slide.get("bullets", [])) + " 2.0 units 3.0 units"),
                          "notes_text": build_deck.notes_text(slide), "explicit_font_sizes_pt": [], "pictures_emu": []})
        report = quality_gate.evaluate(plan, pages)
        self.assertTrue(any("timing" in item or "duration" in item for item in report["errors"]), report["errors"])

    def test_plan_rejects_non_list_numeric_literals(self):
        plan = make_plan(self.folder)
        plan["slides"][0]["evidence"][0]["numeric_literals"] = "2.0 units"
        with self.assertRaises(build_deck.BuildError):
            build_deck.validate_plan(plan)

    def test_table_cells_must_be_supplied_text(self):
        plan = make_plan(self.folder)
        plan["slides"][0]["visual"]["table"]["rows"][0][1] = None
        with self.assertRaises(build_deck.BuildError):
            build_deck.validate_plan(plan)


@unittest.skipUnless(HAS_PPTX, "python-pptx/Pillow not importable; PPTX dependency tests skipped")
class BuildRecoveryRegressionTests(SyntheticBase):
    def setUp(self):
        super().setUp()
        import pptx
        self.template = self.folder / "template.pptx"
        presentation = pptx.Presentation()
        presentation.save(str(self.template))
        self.plan = make_plan(self.folder)
        self.plan_path = self.folder / "plan.json"
        write_json(self.plan_path, self.plan)

    def build(self, plan_path=None, overwrite=False):
        return build_deck.build_deck(plan_path or self.plan_path, self.template, self.folder / "deck.pptx",
                                     self.folder / "resolved.json", self.folder / "build.json", overwrite=overwrite)

    def test_visual_hash_is_recorded_in_resolved_plan_and_report(self):
        report = self.build()
        resolved = json.loads((self.folder / "resolved.json").read_text(encoding="utf-8"))
        expected = digest(self.folder / "synthetic-schematic.png")
        self.assertEqual(resolved["slides"][1]["visual"].get("asset_sha256"), expected)
        self.assertEqual(report["slides"][1]["visual"].get("source_sha256"), expected)

    def test_generated_package_passes_plan_relationship_and_lineage_audit(self):
        import zipfile
        self.build()
        plan = json.loads((self.folder / "resolved.json").read_text(encoding="utf-8"))
        audit = audit_presentation.Audit()
        with zipfile.ZipFile(str(self.folder / "deck.pptx"), "r") as deck, zipfile.ZipFile(str(self.template), "r") as template:
            slides = audit_presentation.slide_order(deck, audit)
            planned = audit_presentation.audit_plan_and_slides(deck, slides, plan, audit)
            audit_presentation.audit_lineage(deck, template, slides, planned, audit)
        self.assertEqual(audit.errors, [])
        self.assertEqual(len(slides), 2)

    def test_crop_is_hash_bound_and_aspect_preserved(self):
        cropped = copy.deepcopy(self.plan)
        cropped["slides"][1]["visual"]["crop"] = [10, 20, 210, 140]
        path = self.folder / "crop-plan.json"
        write_json(path, cropped)
        report = self.build(path)
        crop = report["slides"][1]["visual"]["crop"]
        placement = report["slides"][1]["visual"]["placement"]
        self.assertEqual(placement["source_pixels"], [200, 120])
        self.assertTrue(Path(crop["derived_path"]).is_file())
        self.assertEqual(crop["derived_sha256"], digest(crop["derived_path"]))
        _, _, width, height = placement["placement_emu"]
        self.assertAlmostEqual(width / height, 200 / 120, delta=0.01)

    def test_commit_failure_rolls_back_replaced_deck(self):
        self.build()
        paths = [self.folder / name for name in ("deck.pptx", "resolved.json", "build.json")]
        before = [digest(path) for path in paths]
        changed = copy.deepcopy(self.plan)
        changed["slides"][0]["audience_takeaway"] = "A changed but valid synthetic takeaway."
        path = self.folder / "changed-plan.json"
        write_json(path, changed)
        real_replace = build_deck.replace_from_staged
        def fail_resolved(staged, final):
            if staged.name == "resolved.json":
                raise OSError("synthetic commit interruption")
            return real_replace(staged, final)
        with mock.patch("build_deck.replace_from_staged", side_effect=fail_resolved):
            with self.assertRaises(OSError):
                self.build(path, overwrite=True)
        self.assertEqual([digest(path) for path in paths], before)

    def test_wrong_visual_hash_fails_before_creating_crop(self):
        bad = copy.deepcopy(self.plan)
        bad["slides"][1]["visual"]["crop"] = [0, 0, 100, 100]
        bad["slides"][1]["visual"]["asset_sha256"] = "0" * 64
        path = self.folder / "bad-hash.json"
        write_json(path, bad)
        with self.assertRaises(build_deck.BuildError):
            self.build(path)
        self.assertFalse((self.folder / "deck-assets" / "slide-002-crop.png").exists())

    def test_failed_overwrite_preserves_last_good_build(self):
        self.build()
        paths = [self.folder / name for name in ("deck.pptx", "resolved.json", "build.json")]
        before = [digest(path) for path in paths]
        bad = copy.deepcopy(self.plan)
        bad["slides"][1]["visual"]["asset_sha256"] = "0" * 64
        path = self.folder / "bad-overwrite.json"
        write_json(path, bad)
        with self.assertRaises(build_deck.BuildError):
            self.build(path, overwrite=True)
        self.assertEqual([digest(path) for path in paths], before)


@unittest.skipUnless(HAS_PPTX, "python-pptx/Pillow not importable; evidence-matrix PPTX tests skipped")
class EvidenceMatrixTests(SyntheticBase):
    def setUp(self):
        super().setUp()
        import pptx
        self.template = self.folder / "template.pptx"
        pptx.Presentation().save(str(self.template))
        plan = make_plan(self.folder)
        plan["slides"][0]["evidence"][0]["table_cell"] = "B2"
        plan["slides"][0]["evidence"][0]["paragraph"] = "P1"
        plan["slides"][1]["evidence"][0]["panel"] = "A"
        self.plan_path = self.folder / "plan.json"
        write_json(self.plan_path, plan)
        self.deck = self.folder / "deck.pptx"
        self.resolved = self.folder / "resolved.json"
        self.build_report = self.folder / "build.json"
        build_deck.build_deck(self.plan_path, self.template, self.deck, self.resolved, self.build_report)

    def test_matrix_traces_page_panel_cell_paragraph_numbers_and_hash(self):
        report = evidence_matrix.audit(self.resolved, self.deck, self.build_report)
        self.assertEqual(report["status"], "pass", report["warnings"] + report["errors"])
        self.assertEqual(report["summary"]["evidence_rows"], 2)
        self.assertEqual(report["summary"]["numeric_literal_checks"], 2)
        first, second = report["evidence_rows"]
        self.assertEqual((first["pdf_page"], first["table_cell"], first["paragraph"]), (1, "B2", "P1"))
        self.assertEqual(second["panel"], "A")
        self.assertTrue(all(row["source_text_status"] == "verified" for row in report["evidence_rows"]))
        self.assertEqual(report["visual_rows"][1]["actual_asset_sha256"], digest(self.folder / "synthetic-schematic.png"))
        self.assertTrue(report["visual_rows"][1]["aspect_ratio_preserved"])

    def test_unknown_pdf_extraction_is_partial_without_deterministic_error(self):
        unknown = {"page_count": None, "texts": None, "printed_labels": [], "parser": None,
                   "warnings": ["synthetic parser limitation"]}
        with mock.patch("evidence_matrix.extract_pdf", return_value=unknown):
            report = evidence_matrix.audit(self.resolved, self.deck, self.build_report)
        self.assertEqual(report["status"], "partial")
        self.assertEqual(report["errors"], [])
        self.assertTrue(all(row["source_text_status"] == "unknown" for row in report["evidence_rows"]))
        self.assertTrue(any("parser limitation" in item for item in report["warnings"]))

    def test_out_of_range_page_and_changed_number_are_errors(self):
        plan = json.loads(self.resolved.read_text(encoding="utf-8"))
        plan["slides"][0]["evidence"][0]["pdf_page"] = 99
        plan["slides"][0]["evidence"][0]["numeric_literals"] = ["9.9 units"]
        path = self.folder / "wrong-evidence.json"
        write_json(path, plan)
        report = evidence_matrix.audit(path, self.deck, self.build_report)
        self.assertEqual(report["status"], "error")
        self.assertTrue(any("exceeds source page count" in item for item in report["errors"]))
        self.assertTrue(any("9.9 units" in item for item in report["errors"]))

    def test_cli_writes_matrix_and_returns_zero_for_explicit_partial(self):
        output = self.folder / "evidence-audit.json"
        csv_path = self.folder / "evidence-matrix.csv"
        with mock.patch("sys.stdout", new=io.StringIO()):
            code = evidence_matrix.main(["--plan", str(self.resolved), "--pptx", str(self.deck),
                                         "--build-report", str(self.build_report), "--output", str(output),
                                         "--csv", str(csv_path), "--no-source-text"])
        self.assertEqual(code, 0)
        report = json.loads(output.read_text(encoding="utf-8"))
        self.assertEqual(report["status"], "partial")
        self.assertIn("slide_number", csv_path.read_text(encoding="utf-8-sig").splitlines()[0])
        self.assertEqual(len(csv_path.read_text(encoding="utf-8-sig").splitlines()), 3)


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
