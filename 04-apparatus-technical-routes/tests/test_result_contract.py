#!/usr/bin/env python3
"""Synthetic-only tests for the shared result-contract audit.

They use invented contract fields and temporary files. They are not official
case results or a scientific-quality check.
"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[1]
CHECKER = SKILL_ROOT / "scripts" / "check_result.py"

CASE = {
    "case_id": "SYNTH-CONTRACT-001",
    "output_contract": {
        "figure": {"type": "string"},
        "data": {"type": "array"},
        "records": {
            "type": "object",
            "properties": {"audit": {"type": "string"}},
        },
    },
}

RESULT = {
    "case_id": "SYNTH-CONTRACT-001",
    "status": "partial",
    "figure": "figure.svg",
    "data": [],
    "records": {"audit": "export_checks.json"},
}


class ResultContractTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="synthetic-result-contract-")
        self.root = Path(self.temp.name)
        self.case_path = self.root / "case.json"
        self.result_path = self.root / "result.json"
        self.case_path.write_text(json.dumps(CASE), encoding="utf-8")
        self.write_result(RESULT)
        (self.root / "figure.svg").write_text("<svg/>", encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def write_result(self, value):
        self.result_path.write_text(json.dumps(value), encoding="utf-8")

    def run_checker(self, *extra):
        return subprocess.run(
            [
                sys.executable,
                str(CHECKER),
                "--case",
                str(self.case_path),
                "--result",
                str(self.result_path),
                "--artifact-dir",
                str(self.root),
                *extra,
            ],
            capture_output=True,
            text=True,
        )

    def test_contract_case_id_and_artifact_pass(self):
        completed = self.run_checker("--require", "figure.svg")
        self.assertEqual(0, completed.returncode, completed.stderr or completed.stdout)

    def test_missing_contract_field_fails(self):
        result = dict(RESULT)
        result.pop("data")
        self.write_result(result)
        completed = self.run_checker()
        self.assertNotEqual(0, completed.returncode)

    def test_wrong_case_id_fails(self):
        result = dict(RESULT)
        result["case_id"] = "WRONG-CASE"
        self.write_result(result)
        completed = self.run_checker()
        self.assertNotEqual(0, completed.returncode)

    def test_wrong_nested_type_fails(self):
        result = dict(RESULT)
        result["records"] = {"audit": 7}
        self.write_result(result)
        completed = self.run_checker()
        self.assertNotEqual(0, completed.returncode)

    def test_required_artifact_missing_fails(self):
        completed = self.run_checker("--require", "missing.png")
        self.assertNotEqual(0, completed.returncode)

    def test_field_list_contract_passes(self):
        self.case_path.write_text(
            json.dumps({"case_id": "SYNTH-LIST-002", "output_contract": ["alpha", "beta"]}),
            encoding="utf-8",
        )
        self.write_result({"case_id": "SYNTH-LIST-002", "status": "partial", "alpha": "a", "beta": []})
        completed = self.run_checker()
        self.assertEqual(0, completed.returncode, completed.stderr or completed.stdout)


if __name__ == "__main__":
    unittest.main()
