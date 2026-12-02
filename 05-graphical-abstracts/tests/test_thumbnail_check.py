#!/usr/bin/env python3
"""Tests for the thumbnail/legibility gate on a synthetic scene."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import thumbnail_check  # noqa: E402

EXAMPLE = ROOT / "examples" / "synthetic_minimal.json"


def build_scene(work: Path) -> Path:
    svg = work / "abstract.svg"
    result = subprocess.run([sys.executable, str(SCRIPTS / "render_scene.py"),
                             str(EXAMPLE), str(svg)],
                            capture_output=True, text=True, timeout=120)
    if result.returncode != 0:
        raise AssertionError(result.stderr)
    return svg


class ThumbnailTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.svg = build_scene(Path(cls.tmp.name))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_example_passes_the_gate(self):
        report = thumbnail_check.inspect(self.svg)
        self.assertEqual(report["status"], "pass", report["findings"])
        self.assertGreaterEqual(report["dominant_element"]["share"], 0.25)

    def test_smallest_text_is_reported_with_both_scales(self):
        report = thumbnail_check.inspect(self.svg)
        text = report["text"]
        self.assertGreater(text["pt_at_print"], 5.5)
        # One-third scale is a screen measurement in points-at-96-dpi, so it is
        # numerically larger than the print figure; what matters is that it is
        # reported and that it scales with the smallest size.
        self.assertAlmostEqual(text["pt_at_one_third_scale"],
                               text["smallest"]["size"] / 3.0 * 72.0 / 25.4, places=2)

    def test_tiny_type_fails_at_print_width(self):
        report = thumbnail_check.inspect(self.svg, print_width_mm=40.0)
        codes = [finding["code"] for finding in report["findings"]]
        self.assertIn("text_too_small_at_print", codes)
        self.assertEqual(report["status"], "fail")

    def test_word_budget_is_a_review_finding_not_a_failure(self):
        report = thumbnail_check.inspect(self.svg, max_words=5)
        codes = {finding["code"]: finding["severity"] for finding in report["findings"]}
        self.assertEqual(codes.get("word_budget_exceeded"), "review")
        self.assertEqual(report["status"], "review")

    def test_word_count_handles_latin_and_cjk(self):
        self.assertEqual(thumbnail_check.count_words("signal 2 vs 1 unit"), 5)
        self.assertEqual(thumbnail_check.count_words("细胞信号"), 4)

    def test_cli_writes_a_report(self):
        report_path = Path(self.tmp.name) / "report.json"
        code = thumbnail_check.main([str(self.svg), "--report", str(report_path)])
        self.assertEqual(code, 0)
        data = json.loads(report_path.read_text(encoding="utf-8"))
        self.assertIn("findings", data)
        self.assertIn("dominant_element", data)


if __name__ == "__main__":
    unittest.main(verbosity=2)
