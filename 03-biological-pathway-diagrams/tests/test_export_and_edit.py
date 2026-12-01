#!/usr/bin/env python3
"""Standard-library tests for controlled SVG editing and real export plumbing."""

from __future__ import annotations

import hashlib
import json
import struct
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zlib
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import edit_svg  # noqa: E402
import export_svg  # noqa: E402


SVG = """<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="40" height="20" viewBox="0 0 40 20">
  <g id="entity-demo" data-kind="protein" data-label="Old label">
    <rect id="shape" x="1" y="1" width="10" height="10" fill="#ff0000" stroke="#111111" stroke-width="2"/>
    <text id="label" x="1" y="18">Old label</text>
    <text id="unrelated" x="20" y="18">Keep this text</text>
  </g>
</svg>
"""

# This test-only executable is invoked as a real child process. It implements
# the Inkscape and Chromium-family CLI subsets used by export_svg and writes
# genuine containers. No test discovers or invokes a browser installed locally.
MOCK_RENDERER = r'''import pathlib
import struct
import sys
import urllib.parse
import urllib.request
import zlib

if "--version" in sys.argv:
    print("mock-renderer 1.0")
    raise SystemExit(0)

args = sys.argv[1:]
if any(item.startswith("--screenshot=") or item.startswith("--print-to-pdf=") for item in args):
    assert "--headless" in args
    assert "--disable-gpu" in args
    if sys.platform.startswith("linux"):
        assert "--no-sandbox" in args
    screenshot = next((item for item in args if item.startswith("--screenshot=")), None)
    pdf_print = next((item for item in args if item.startswith("--print-to-pdf=")), None)
    assert (screenshot is None) != (pdf_print is None)
    if screenshot is not None:
        fmt = "png"
        out = pathlib.Path(screenshot.split("=", 1)[1])
        assert any(item.startswith("--window-size=") for item in args)
    else:
        fmt = "pdf"
        out = pathlib.Path(pdf_print.split("=", 1)[1])
        assert "--no-pdf-header-footer" in args
    uri = next(item for item in args if item.startswith("file:"))
    parsed = urllib.parse.urlparse(uri)
    source = pathlib.Path(urllib.request.url2pathname(parsed.path))
else:
    source = pathlib.Path(next(item for item in args if item.lower().endswith(".svg")))
    fmt = next(item.split("=", 1)[1] for item in args if item.startswith("--export-type="))
    out = pathlib.Path(next(item.split("=", 1)[1] for item in args if item.startswith("--export-filename=")))
raw = source.read_bytes()
if ('data-mock-fail="' + fmt + '"').encode() in raw:
    print("synthetic " + fmt + " failure", file=sys.stderr)
    raise SystemExit(7)

if fmt == "png":
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)
    width, height = 2, 3
    scanlines = b"".join(b"\x00" + bytes([40 + y, 80, 120]) * width for y in range(height))
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(scanlines))
           + chunk(b"IEND", b""))
    out.write_bytes(png)
elif fmt == "pdf":
    content = b"0.2 0.4 0.6 rg\n0 0 200 100 re\nf\n"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 100] /Resources << >> /Contents 4 0 R >>",
        b"<< /Length " + str(len(content)).encode() + b" >>\nstream\n" + content + b"endstream",
    ]
    pdf = b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(len(pdf))
        pdf += str(number).encode() + b" 0 obj\n" + body + b"\nendobj\n"
    xref = len(pdf)
    pdf += b"xref\n0 5\n0000000000 65535 f \n"
    for offset in offsets:
        pdf += ("%010d 00000 n \n" % offset).encode()
    pdf += (b"trailer\n<< /Size 5 /Root 1 0 R >>\nstartxref\n"
            + str(xref).encode() + b"\n%%EOF\n")
    out.write_bytes(pdf)
else:
    raise SystemExit(9)
'''


def operation(ident, field, expected, value, reason="Synthetic test edit"):
    return {
        "id": ident,
        "field": field,
        "expected": expected,
        "value": value,
        "reason": reason,
    }


class EditSvgTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.directory = Path(self.temporary.name)
        self.source = self.directory / "source.svg"
        self.source.write_text(SVG, encoding="utf-8")
        self.original_hash = hashlib.sha256(self.source.read_bytes()).hexdigest()

    def tearDown(self):
        self.temporary.cleanup()

    def run_plan(self, operations, source=None):
        plan = self.directory / "plan.json"
        plan.write_text(json.dumps({"operations": operations}), encoding="utf-8")
        output = self.directory / "output"
        completed = subprocess.run(
            [
                sys.executable,
                str(SCRIPTS / "edit_svg.py"),
                str(plan),
                "--source",
                str(source or self.source),
                "--output",
                str(output),
            ],
            cwd=str(ROOT),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        return completed, output

    def test_label_edit_and_unrelated_id_text_preservation(self):
        completed, output = self.run_plan([operation("label", "text", "Old label", "New label")])
        self.assertEqual(completed.returncode, 0, completed.stderr)
        root = ET.parse(str(output / "edited.svg")).getroot()
        by_id = {element.get("id"): element for element in root.iter()}
        self.assertEqual(by_id["label"].text, "New label")
        self.assertEqual(by_id["unrelated"].text, "Keep this text")
        report = json.loads((output / "edit_report.json").read_text(encoding="utf-8"))
        self.assertEqual(report["status"], "success")
        self.assertEqual(report["operations"][0]["before"], "Old label")
        self.assertEqual(report["operations"][0]["after"], "New label")
        self.assertEqual(report["touched_ids"], ["label"])
        self.assertEqual(report["original_sha256"], self.original_hash)
        self.assertEqual(
            report["edited_sha256"], hashlib.sha256((output / "edited.svg").read_bytes()).hexdigest()
        )
        self.assertFalse(report["serialization"]["byte_preserving"])
        self.assertEqual(hashlib.sha256(self.source.read_bytes()).hexdigest(), self.original_hash)

    def test_style_and_data_attribute_edits(self):
        completed, output = self.run_plan(
            [
                operation("shape", "fill", "#ff0000", "#00ff00"),
                operation("shape", "stroke-width", "2", "4"),
                operation("shape", "data-kind", None, "synthetic-style"),
            ]
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        root = ET.parse(str(output / "edited.svg")).getroot()
        shape = next(element for element in root.iter() if element.get("id") == "shape")
        self.assertEqual(shape.get("fill"), "#00ff00")
        self.assertEqual(shape.get("stroke-width"), "4")
        self.assertEqual(shape.get("data-kind"), "synthetic-style")
        report = json.loads((output / "edit_report.json").read_text(encoding="utf-8"))
        self.assertEqual([item["before"] for item in report["operations"]], ["#ff0000", "2", None])

    def test_stale_expected_fails_without_successful_svg(self):
        first, output = self.run_plan([operation("label", "text", "Old label", "First edit")])
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertTrue((output / "edited.svg").exists())
        completed, output = self.run_plan([operation("label", "text", "Stale", "New label")])
        self.assertNotEqual(completed.returncode, 0)
        self.assertFalse((output / "edited.svg").exists())
        report = json.loads((output / "edit_report.json").read_text(encoding="utf-8"))
        self.assertEqual(report["status"], "failed")
        self.assertIn("stale expected", report["errors"][0])

    def test_unknown_id_fails(self):
        completed, output = self.run_plan([operation("does-not-exist", "text", "x", "y")])
        self.assertNotEqual(completed.returncode, 0)
        self.assertFalse((output / "edited.svg").exists())
        self.assertIn("unknown SVG id", completed.stderr)

    def test_duplicate_source_id_fails(self):
        duplicate = self.directory / "duplicate.svg"
        duplicate.write_text(
            '<svg xmlns="http://www.w3.org/2000/svg"><g id="same"/><text id="same">x</text></svg>',
            encoding="utf-8",
        )
        completed, output = self.run_plan([operation("same", "text", "x", "y")], source=duplicate)
        self.assertNotEqual(completed.returncode, 0)
        self.assertFalse((output / "edited.svg").exists())
        self.assertIn("duplicate SVG id", completed.stderr)

    def test_dangerous_attributes_fail(self):
        for field in ("onload", "onclick", "href", "xlink:href"):
            with self.subTest(field=field):
                completed, output = self.run_plan([operation("shape", field, None, "javascript:alert(1)")])
                self.assertNotEqual(completed.returncode, 0)
                self.assertFalse((output / "edited.svg").exists())
                self.assertIn("not allowed", completed.stderr)

    def test_bundled_synthetic_edit_plan_is_actionable(self):
        output = self.directory / "bundled-output"
        completed = subprocess.run(
            [
                sys.executable,
                str(SCRIPTS / "edit_svg.py"),
                str(ROOT / "examples" / "synthetic_edit_plan.json"),
                "--source",
                str(ROOT / "examples" / "synthetic_minimal.svg"),
                "--output",
                str(output),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertTrue((output / "edited.svg").is_file())
        self.assertTrue((output / "edit_report.json").is_file())


class ExportSvgTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.directory = Path(self.temporary.name)
        self.mock_path = self.directory / "mock_renderer.py"
        self.mock_path.write_text(MOCK_RENDERER, encoding="utf-8")
        self.renderer = export_svg.Renderer(
            kind="inkscape",
            path=str(self.mock_path),
            command_prefix=(sys.executable, str(self.mock_path)),
            version_command=(sys.executable, str(self.mock_path), "--version"),
        )
        self.browser_renderer = export_svg.Renderer(
            kind="browser",
            path=str(self.mock_path),
            command_prefix=(sys.executable, str(self.mock_path)),
            version_command=(sys.executable, str(self.mock_path), "--version"),
        )
        self.source = self.directory / "final.svg"
        self.source.write_text(SVG, encoding="utf-8")

    def tearDown(self):
        self.temporary.cleanup()

    def invoke(self, output, source=None, renderer=None):
        selected = renderer or self.renderer
        with mock.patch.object(export_svg, "discover_renderer", return_value=selected):
            with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
                return export_svg.main(
                    [
                        str(source or self.source),
                        "--output",
                        str(output),
                        "--stem",
                        "preview",
                        "--dpi",
                        "144",
                    ]
                )

    def test_mock_renderer_creates_and_checks_real_png_pdf(self):
        output = self.directory / "success"
        self.assertEqual(self.invoke(output), 0)
        png = output / "preview.png"
        pdf = output / "preview.pdf"
        self.assertTrue(png.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertTrue(pdf.read_bytes().startswith(b"%PDF-"))
        report = json.loads((output / "export_checks.json").read_text(encoding="utf-8"))
        self.assertEqual(report["status"], "success")
        self.assertEqual(report["version"]["value"], "mock-renderer 1.0")
        self.assertEqual(report["version"]["exit_code"], 0)
        self.assertEqual(len(report["attempts"]), 2)
        self.assertTrue(all(item["exit_code"] == 0 for item in report["attempts"]))
        sources = [
            next(item for item in attempt["command"] if item.lower().endswith(".svg"))
            for attempt in report["attempts"]
        ]
        self.assertEqual(sources, [str(self.source.resolve()), str(self.source.resolve())])
        self.assertEqual(report["outputs"]["png"]["sha256"], hashlib.sha256(png.read_bytes()).hexdigest())
        self.assertEqual(report["outputs"]["pdf"]["sha256"], hashlib.sha256(pdf.read_bytes()).hexdigest())
        for item in [report["version"], *report["attempts"]]:
            self.assertTrue(Path(item["stdout_file"]).is_file())
            self.assertTrue(Path(item["stderr_file"]).is_file())
        if report["outputs"]["png"]["checks"]["available"]:
            self.assertEqual(report["outputs"]["png"]["checks"]["dimensions"], [2, 3])
            self.assertTrue(report["outputs"]["png"]["checks"]["reopened_and_loaded"])
        else:
            self.assertTrue(report["limitations"])
        if report["outputs"]["pdf"]["checks"]["available"]:
            self.assertEqual(report["outputs"]["pdf"]["checks"]["page_count"], 1)
            self.assertEqual(report["outputs"]["pdf"]["checks"]["mediabox"], [0.0, 0.0, 200.0, 100.0])
        else:
            self.assertTrue(report["limitations"])

    def test_mock_browser_fallback_creates_and_checks_real_png_pdf(self):
        output = self.directory / "browser-success"
        self.assertEqual(self.invoke(output, renderer=self.browser_renderer), 0)
        png = output / "preview.png"
        pdf = output / "preview.pdf"
        self.assertTrue(png.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertTrue(pdf.read_bytes().startswith(b"%PDF-"))
        report = json.loads((output / "export_checks.json").read_text(encoding="utf-8"))
        self.assertEqual(report["status"], "success")
        self.assertEqual(report["renderer"]["kind"], "browser")
        self.assertEqual(report["version"]["value"], "mock-renderer 1.0")
        self.assertEqual(report["version"]["exit_code"], 0)
        self.assertEqual(len(report["attempts"]), 2)
        png_command, pdf_command = [item["command"] for item in report["attempts"]]
        self.assertIn("--headless", png_command)
        self.assertIn("--headless", pdf_command)
        self.assertIn("--disable-gpu", png_command)
        self.assertIn("--disable-gpu", pdf_command)
        self.assertIn("--window-size=60,30", png_command)
        self.assertIn("--no-pdf-header-footer", pdf_command)
        self.assertTrue(any(item.startswith("--screenshot=") for item in png_command))
        self.assertTrue(any(item.startswith("--print-to-pdf=") for item in pdf_command))
        self.assertEqual(png_command[-1], self.source.resolve().as_uri())
        self.assertEqual(pdf_command[-1], self.source.resolve().as_uri())
        if sys.platform.startswith("linux"):
            self.assertIn("--no-sandbox", png_command)
            self.assertIn("--no-sandbox", pdf_command)
        else:
            self.assertNotIn("--no-sandbox", png_command)
            self.assertNotIn("--no-sandbox", pdf_command)
        self.assertEqual(report["outputs"]["png"]["sha256"], hashlib.sha256(png.read_bytes()).hexdigest())
        self.assertEqual(report["outputs"]["pdf"]["sha256"], hashlib.sha256(pdf.read_bytes()).hexdigest())
        for item in [report["version"], *report["attempts"]]:
            self.assertTrue(Path(item["stdout_file"]).is_file())
            self.assertTrue(Path(item["stderr_file"]).is_file())

    def test_mock_browser_failure_is_nonzero_without_placeholders(self):
        failing = self.directory / "browser-failing.svg"
        failing.write_text(SVG.replace("<svg ", '<svg data-mock-fail="pdf" ', 1), encoding="utf-8")
        output = self.directory / "browser-failure"
        self.assertNotEqual(self.invoke(output, source=failing, renderer=self.browser_renderer), 0)
        self.assertFalse((output / "preview.png").exists())
        self.assertFalse((output / "preview.pdf").exists())
        report = json.loads((output / "export_checks.json").read_text(encoding="utf-8"))
        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["renderer"]["kind"], "browser")
        self.assertEqual(report["attempts"][-1]["exit_code"], 7)
        self.assertIn(
            "synthetic pdf failure",
            Path(report["attempts"][-1]["stderr_file"]).read_text(encoding="utf-8"),
        )

    def test_renderer_failure_is_nonzero_and_commits_no_placeholders(self):
        failing = self.directory / "failing.svg"
        failing.write_text(SVG.replace("<svg ", '<svg data-mock-fail="pdf" ', 1), encoding="utf-8")
        output = self.directory / "failure"
        self.assertNotEqual(self.invoke(output, source=failing), 0)
        self.assertFalse((output / "preview.png").exists())
        self.assertFalse((output / "preview.pdf").exists())
        report = json.loads((output / "export_checks.json").read_text(encoding="utf-8"))
        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["attempts"][-1]["exit_code"], 7)
        self.assertIn("synthetic pdf failure", Path(report["attempts"][-1]["stderr_file"]).read_text(encoding="utf-8"))

    def test_no_discovered_renderer_is_an_honest_failure(self):
        output = self.directory / "missing"
        with mock.patch.object(
            export_svg, "discover_renderer", side_effect=export_svg.ExportError("none discovered")
        ):
            with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
                code = export_svg.main([str(self.source), "--output", str(output)])
        self.assertNotEqual(code, 0)
        self.assertFalse((output / "figure.png").exists())
        self.assertFalse((output / "figure.pdf").exists())
        report = json.loads((output / "export_checks.json").read_text(encoding="utf-8"))
        self.assertEqual(report["status"], "failed")
        self.assertIn("none discovered", report["errors"])


if __name__ == "__main__":
    unittest.main()
