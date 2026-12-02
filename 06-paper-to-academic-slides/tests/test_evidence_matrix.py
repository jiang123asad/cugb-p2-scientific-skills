#!/usr/bin/env python3
"""Independent synthetic tests for the optional evidence-matrix helper.

The fixtures are local and minimal. PDF extraction is replaced with explicit synthetic
results so pass/error/partial behavior is deterministic whether or not a PDF parser is
installed. No production builder, renderer, official case, or scientific claim is used.
"""
import copy
import hashlib
import importlib.util
import io
import json
import struct
import sys
import tempfile
import unittest
import zipfile
import zlib
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "scripts" / "evidence_matrix.py"
SPEC = importlib.util.spec_from_file_location("optional_evidence_matrix", MODULE_PATH)
evidence_matrix = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = evidence_matrix
SPEC.loader.exec_module(evidence_matrix)


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n",
                          encoding="utf-8")


def png_chunk(kind, data):
    return (struct.pack(">I", len(data)) + kind + data +
            struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF))


def write_png(path, width=40, height=20):
    """Write a complete tiny RGB PNG without requiring Pillow."""
    row = b"\x00" + (b"\x28\x5a\x96" * width)
    pixels = row * height
    data = (b"\x89PNG\r\n\x1a\n" +
            png_chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) +
            png_chunk(b"IDAT", zlib.compress(pixels)) +
            png_chunk(b"IEND", b""))
    Path(path).write_bytes(data)


def write_pptx(path, slide_texts):
    """Write only the OOXML package parts read by pptx_slide_texts."""
    presentation = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<p:presentation xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">',
        '<p:sldIdLst>'
    ]
    relationships = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    ]
    slides = []
    for index, text in enumerate(slide_texts, 1):
        presentation.append('<p:sldId id="%d" r:id="rId%d"/>' % (255 + index, index))
        relationships.append(
            '<Relationship Id="rId%d" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" '
            'Target="slides/slide%d.xml"/>' % (index, index)
        )
        slides.append((
            "ppt/slides/slide%d.xml" % index,
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
            'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
            '<p:cSld><p:spTree><p:sp><p:txBody><a:p><a:r><a:t>%s</a:t></a:r></a:p>'
            '</p:txBody></p:sp></p:spTree></p:cSld></p:sld>' % escape(text)
        ))
    presentation.extend(["</p:sldIdLst>", "</p:presentation>"])
    relationships.append("</Relationships>")
    with zipfile.ZipFile(str(path), "w") as archive:
        archive.writestr("ppt/presentation.xml", "".join(presentation))
        archive.writestr("ppt/_rels/presentation.xml.rels", "".join(relationships))
        for name, xml in slides:
            archive.writestr(name, xml)


class EvidenceMatrixSyntheticTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="evidence-matrix-synthetic-")
        self.folder = Path(self.temporary.name)
        self.source = self.folder / "synthetic-source.pdf"
        # A PDF signature selects the PDF path; extraction itself is explicitly mocked.
        self.source.write_bytes(b"%PDF-1.4\n% independent synthetic source fixture\n%%EOF\n")
        self.asset = self.folder / "synthetic-figure.png"
        write_png(self.asset)
        self.deck = self.folder / "synthetic-deck.pptx"
        self.visible_text = "Synthetic method B yielded 2.0 units under condition C."
        write_pptx(self.deck, [self.visible_text])
        self.verbatim = self.visible_text
        self.plan = {
            "schema_version": "1.0",
            "case_id": "independent-evidence-matrix-synthetic",
            "constraints": {
                "duration_minutes": 1,
                "slide_count": 1,
                "slide_count_rule": "exact",
                "language": "en"
            },
            "sources": [{
                "source_id": "S1",
                "path": str(self.source),
                "sha256": digest(self.source),
                "bytes": self.source.stat().st_size,
                "kind": "paper",
                "access": "readable"
            }],
            "slides": [{
                "slide_number": 1,
                "slide_id": "s01",
                "role": "evidence",
                "claim": "Synthetic method B yielded 2.0 units under condition C.",
                "time_seconds": 60,
                "evidence": [{
                    "source_id": "S1",
                    "support": "direct",
                    "pdf_page": 1,
                    "printed_page": "7",
                    "section": "Synthetic Results",
                    "object": "Fig. 2",
                    "panel": "b",
                    "table_cell": "B2",
                    "paragraph": "Results paragraph 2",
                    "verbatim": self.verbatim,
                    "evidence_kind": "observation",
                    "strength": "Synthetic stated observation only.",
                    "numeric_literals": ["2.0 units"],
                    "limitations": "Condition C only; no generality is claimed."
                }],
                "visual": {
                    "kind": "source_crop",
                    "source_id": "S1",
                    "object": "Fig. 2b",
                    "asset_path": str(self.asset),
                    "asset_sha256": digest(self.asset),
                    "crop": [0, 0, 20, 10],
                    "editable": False,
                    "limitation": "Raster synthetic crop."
                }
            }],
            "unresolved_issues": []
        }
        self.plan_path = self.folder / "evidence_map.json"
        self.build_report_path = self.folder / "build_report.json"
        write_json(self.build_report_path, {
            "slides": [{
                "slide_number": 1,
                "visual": {"placement": {
                    "source_pixels": [40, 20],
                    "placement_emu": [0, 0, 400, 200]
                }}
            }]
        })
        self.extracted = {
            "page_count": 1,
            "texts": [self.verbatim + " Additional synthetic context."],
            "printed_labels": ["7"],
            "parser": "controlled synthetic extraction",
            "warnings": []
        }

    def tearDown(self):
        self.temporary.cleanup()

    def run_audit(self, plan=None, extraction=None, slide_text=None):
        if slide_text is not None:
            write_pptx(self.deck, [slide_text])
        write_json(self.plan_path, copy.deepcopy(plan if plan is not None else self.plan))
        with mock.patch.object(evidence_matrix, "extract_pdf",
                               return_value=copy.deepcopy(extraction or self.extracted)):
            return evidence_matrix.audit(self.plan_path, self.deck, self.build_report_path)

    def test_pass_records_all_source_locations_numbers_visual_and_timing(self):
        report = self.run_audit()
        self.assertEqual(report["status"], "pass")
        self.assertEqual(report["errors"], [])
        self.assertEqual(report["warnings"], [])
        self.assertEqual(report["summary"], {
            "slides": 1, "evidence_rows": 1, "numeric_literal_checks": 1,
            "visuals": 1, "errors": 0, "warnings": 0
        })
        row = report["evidence_rows"][0]
        self.assertEqual(row["claim"], self.plan["slides"][0]["claim"])
        self.assertEqual(row["time_seconds"], 60)
        self.assertEqual(row["pdf_page"], 1)
        self.assertEqual(row["printed_page"], "7")
        self.assertEqual(row["observed_printed_label"], "7")
        self.assertEqual(row["section"], "Synthetic Results")
        self.assertEqual(row["object"], "Fig. 2")
        self.assertEqual(row["panel"], "b")
        self.assertEqual(row["table_cell"], "B2")
        self.assertEqual(row["paragraph"], "Results paragraph 2")
        self.assertEqual(row["verbatim"], self.verbatim)
        self.assertEqual(row["source_text_status"], "verified")
        self.assertEqual(row["numeric_literals"], [{
            "literal": "2.0 units", "in_verbatim": True,
            "on_slide": True, "in_extracted_source": True
        }])
        visual = report["visual_rows"][0]
        self.assertEqual(visual["declared_asset_sha256"], digest(self.asset))
        self.assertEqual(visual["actual_asset_sha256"], digest(self.asset))
        self.assertEqual(visual["crop"], [0, 0, 20, 10])
        self.assertTrue(visual["crop_valid"])
        self.assertEqual(visual["image_size"], [40, 20])
        self.assertTrue(visual["aspect_ratio_preserved"])
        self.assertTrue(report["sources"][0]["hash_match"])
        self.assertTrue(report["sources"][0]["bytes_match"])

    def test_known_out_of_range_pdf_page_is_an_error(self):
        plan = copy.deepcopy(self.plan)
        plan["slides"][0]["evidence"][0]["pdf_page"] = 2
        report = self.run_audit(plan)
        self.assertEqual(report["status"], "error")
        self.assertTrue(any("PDF page 2 exceeds source page count 1" in item
                            for item in report["errors"]))

    def test_source_and_visual_hash_mismatches_are_errors(self):
        plan = copy.deepcopy(self.plan)
        plan["sources"][0]["sha256"] = "0" * 64
        plan["slides"][0]["visual"]["asset_sha256"] = "f" * 64
        report = self.run_audit(plan)
        self.assertEqual(report["status"], "error")
        self.assertTrue(any("source S1 SHA-256 differs" in item for item in report["errors"]))
        self.assertTrue(any("visual asset SHA-256 differs" in item for item in report["errors"]))

    def test_key_numeric_literal_missing_from_slide_is_an_error(self):
        report = self.run_audit(slide_text="Synthetic method B yielded a value under condition C.")
        self.assertEqual(report["status"], "error")
        self.assertTrue(any("numeric literal '2.0 units' is not visible in the PPTX" in item
                            for item in report["errors"]))
        literal = report["evidence_rows"][0]["numeric_literals"][0]
        self.assertTrue(literal["in_verbatim"])
        self.assertFalse(literal["on_slide"])

    def test_key_numeric_literal_missing_from_verbatim_is_an_error(self):
        plan = copy.deepcopy(self.plan)
        plan["slides"][0]["evidence"][0]["verbatim"] = (
            "Synthetic method B yielded a value under condition C."
        )
        report = self.run_audit(plan)
        self.assertEqual(report["status"], "error")
        self.assertTrue(any("absent from verbatim evidence" in item for item in report["errors"]))

    def test_crop_outside_known_image_bounds_is_an_error(self):
        plan = copy.deepcopy(self.plan)
        plan["slides"][0]["visual"]["crop"] = [0, 0, 41, 20]
        report = self.run_audit(plan)
        self.assertEqual(report["status"], "error")
        self.assertTrue(any("crop exceeds source image bounds" in item for item in report["errors"]))

    def test_unknown_pages_scans_and_missing_parser_are_partial_not_errors(self):
        cases = {
            "unknown_page_count": {
                "page_count": None, "texts": None, "printed_labels": [], "parser": None,
                "warnings": ["PDF page/text mapping is unknown; affected evidence is partial."]
            },
            "scanned_page": {
                "page_count": 1, "texts": [""], "printed_labels": ["7"],
                "parser": "controlled synthetic extraction",
                "warnings": ["PDF page(s) have no extractable text; visual/OCR review is required."]
            },
            "no_parser": {
                "page_count": None, "texts": None, "printed_labels": [], "parser": None,
                "warnings": ["no compatible PDF parser is importable"]
            }
        }
        expected_text_status = {"unknown_page_count": "unknown", "scanned_page": "unavailable",
                                "no_parser": "unknown"}
        for name, extraction in cases.items():
            with self.subTest(name=name):
                report = self.run_audit(extraction=extraction)
                self.assertEqual(report["status"], "partial")
                self.assertEqual(report["errors"], [])
                self.assertGreaterEqual(len(report["warnings"]), 1)
                self.assertEqual(report["evidence_rows"][0]["source_text_status"],
                                 expected_text_status[name])

    def test_cli_writes_json_csv_and_returns_zero_for_partial(self):
        write_json(self.plan_path, self.plan)
        unknown = {
            "page_count": None, "texts": None, "printed_labels": [], "parser": None,
            "warnings": ["no compatible PDF parser is importable"]
        }
        output = self.folder / "evidence_audit.json"
        csv_path = self.folder / "evidence_matrix.csv"
        stdout = io.StringIO()
        with mock.patch.object(evidence_matrix, "extract_pdf", return_value=unknown):
            with redirect_stdout(stdout):
                return_code = evidence_matrix.main([
                    "--plan", str(self.plan_path), "--pptx", str(self.deck),
                    "--build-report", str(self.build_report_path),
                    "--output", str(output), "--csv", str(csv_path)
                ])
        self.assertEqual(return_code, 0)
        self.assertTrue(output.is_file())
        self.assertTrue(csv_path.is_file())
        report = json.loads(output.read_text(encoding="utf-8"))
        self.assertEqual(report["status"], "partial")
        self.assertIn("Fig. 2", csv_path.read_text(encoding="utf-8-sig"))
        self.assertEqual(json.loads(stdout.getvalue())["summary"]["errors"], 0)

    def test_cli_returns_one_for_a_deterministic_error(self):
        plan = copy.deepcopy(self.plan)
        plan["slides"][0]["evidence"][0]["pdf_page"] = 2
        write_json(self.plan_path, plan)
        stdout = io.StringIO()
        with mock.patch.object(evidence_matrix, "extract_pdf", return_value=self.extracted):
            with redirect_stdout(stdout):
                return_code = evidence_matrix.main([
                    "--plan", str(self.plan_path), "--pptx", str(self.deck),
                    "--output", str(self.folder / "error-audit.json")
                ])
        self.assertEqual(return_code, 1)
        self.assertEqual(json.loads(stdout.getvalue())["status"], "error")


if __name__ == "__main__":
    unittest.main(verbosity=2)
