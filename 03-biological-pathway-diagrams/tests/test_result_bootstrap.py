#!/usr/bin/env python3
"""Synthetic tests for early result.json contract bootstrapping."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "result_bootstrap.py"


class ResultBootstrapTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="synthetic-result-bootstrap-")
        self.root = Path(self.temporary.name)
        self.case = self.root / "case.json"
        self.output = self.root / "result.json"

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def invoke(self, case: dict, extra: list[str] | None = None) -> subprocess.CompletedProcess:
        self.case.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
        command = [sys.executable, str(SCRIPT), "--case", str(self.case), "--output", str(self.output)]
        if extra:
            command.extend(extra)
        return subprocess.run(
            command, cwd=str(ROOT), text=True, encoding="utf-8", errors="replace",
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
        )

    def test_contract_types_and_operational_fields(self) -> None:
        case = {
            "case_id": "SYNTHETIC-CONTRACT",
            "output_contract": {
                "type": "object",
                "properties": {
                    "count": {"type": "integer"},
                    "ratio": {"type": "number"},
                    "enabled": {"type": "boolean"},
                    "label": {"type": "string"},
                    "items": {"type": "array"},
                    "nested": {"type": "object", "properties": {"value": {"type": "number"}}},
                },
            },
        }
        completed = self.invoke(case)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        result = json.loads(self.output.read_text(encoding="utf-8"))
        self.assertEqual(result["case_id"], "SYNTHETIC-CONTRACT")
        self.assertEqual(result["status"], "partial")
        self.assertIs(type(result["count"]), int)
        self.assertIs(type(result["ratio"]), float)
        self.assertIs(type(result["enabled"]), bool)
        self.assertIs(type(result["label"]), str)
        self.assertIs(type(result["items"]), list)
        self.assertIs(type(result["nested"]), dict)
        self.assertIs(type(result["nested"]["value"]), float)
        self.assertIn("sources", result)
        self.assertIn("uncertainties", result)

    def test_merge_preserves_real_work_and_fills_missing(self) -> None:
        case = {"case_id": "SYNTHETIC-MERGE", "output_contract": {"claim": {"type": "string"}, "confidence": {"type": "number"}}}
        completed = self.invoke(case)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        result = json.loads(self.output.read_text(encoding="utf-8"))
        result["claim"] = "Synthetic established work"
        result["status"] = "in_progress"
        self.output.write_text(json.dumps(result), encoding="utf-8")
        completed = self.invoke(case, ["--merge"])
        self.assertEqual(completed.returncode, 0, completed.stderr)
        merged = json.loads(self.output.read_text(encoding="utf-8"))
        self.assertEqual(merged["claim"], "Synthetic established work")
        self.assertEqual(merged["status"], "in_progress")
        self.assertIn("confidence", merged)

    def test_existing_output_without_merge_fails(self) -> None:
        case = {"case_id": "SYNTHETIC-EXISTS", "output_contract": {"claim": {"type": "string"}}}
        completed = self.invoke(case)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        before = self.output.read_bytes()
        completed = self.invoke(case)
        self.assertEqual(completed.returncode, 2)
        self.assertIn("--merge", completed.stderr)
        self.assertEqual(self.output.read_bytes(), before)

    def test_status_enum_uses_honest_in_progress_value(self) -> None:
        case = {
            "case_id": "SYNTHETIC-STATUS",
            "output_contract": {
                "type": "object",
                "properties": {"status": {"type": "string", "enum": ["in_progress", "complete"]}},
            },
        }
        completed = self.invoke(case)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        result = json.loads(self.output.read_text(encoding="utf-8"))
        self.assertEqual(result["status"], "in_progress")

    def test_strict_contract_missing_operational_fields_fails(self) -> None:
        case = {
            "case_id": "SYNTHETIC-STRICT",
            "output_contract": {
                "type": "object",
                "properties": {"claim": {"type": "string"}},
                "additionalProperties": False,
            },
        }
        completed = self.invoke(case)
        self.assertEqual(completed.returncode, 2)
        self.assertIn("case_id", completed.stderr)
        self.assertFalse(self.output.exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
