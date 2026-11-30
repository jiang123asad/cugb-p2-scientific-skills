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
    def write_schema(self, schema):
        self.case_path.write_text(
            json.dumps({"case_id": "SYNTH-CONTRACT-001", "output_contract": schema}),
            encoding="utf-8",
        )

    def test_optional_properties_may_be_omitted_at_every_level(self):
        self.write_schema({
            "type": "object",
            "properties": {
                "needed": {"type": "string"},
                "optional": {"type": "string", "enum": ["x", "y"]},
                "nested": {
                    "type": "object",
                    "properties": {
                        "count": {"type": "number", "minimum": 0},
                        "note": {"type": "string"},
                    },
                    "required": ["count"],
                },
            },
            "required": ["needed", "nested"],
        })
        self.write_result({
            "case_id": "SYNTH-CONTRACT-001", "status": "partial",
            "needed": "yes", "nested": {"count": 1},
        })
        completed = self.run_checker()
        self.assertEqual(0, completed.returncode, completed.stderr or completed.stdout)

    def test_enum_violation_fails(self):
        self.write_schema({
            "type": "object", "properties": {"mode": {"enum": ["x", "y"]}},
            "required": ["mode"],
        })
        self.write_result({"case_id": "SYNTH-CONTRACT-001", "status": "partial", "mode": "z"})
        completed = self.run_checker()
        self.assertNotEqual(0, completed.returncode)
        self.assertIn("enum", completed.stderr)

    def test_minimum_violation_fails(self):
        self.write_schema({
            "type": "object", "properties": {"score": {"type": "number", "minimum": 2}},
            "required": ["score"],
        })
        self.write_result({"case_id": "SYNTH-CONTRACT-001", "status": "partial", "score": 1})
        completed = self.run_checker()
        self.assertNotEqual(0, completed.returncode)
        self.assertIn("minimum", completed.stderr)

    def test_const_items_bounds_and_additional_properties_pass(self):
        self.write_schema({
            "type": "object",
            "properties": {
                "fixed": {"const": "v1"},
                "values": {
                    "type": "array", "minItems": 1, "maxItems": 2,
                    "items": {
                        "type": "object", "properties": {"v": {"type": "number", "maximum": 2}},
                        "required": ["v"], "additionalProperties": False,
                    },
                },
            },
            "required": ["fixed", "values"],
        })
        self.write_result({
            "case_id": "SYNTH-CONTRACT-001", "status": "partial",
            "fixed": "v1", "values": [{"v": 2}],
        })
        completed = self.run_checker()
        self.assertEqual(0, completed.returncode, completed.stderr or completed.stdout)
        self.write_result({
            "case_id": "SYNTH-CONTRACT-001", "status": "partial",
            "fixed": "v1", "values": [{"v": 2, "extra": True}],
        })
        self.assertNotEqual(0, self.run_checker().returncode)

    def test_unknown_type_and_unsupported_keyword_are_input_errors(self):
        for descriptor, phrase in (({"type": "mystery"}, "unknown schema type"),
                                   ({"type": "string", "oneOf": []}, "unsupported schema")):
            self.write_schema({
                "type": "object", "properties": {"optional": descriptor}, "required": [],
            })
            self.write_result({"case_id": "SYNTH-CONTRACT-001", "status": "partial"})
            completed = self.run_checker()
            self.assertEqual(2, completed.returncode, completed.stderr)
            self.assertIn(phrase, completed.stderr)

    def test_absolute_and_parent_artifact_paths_fail(self):
        for requested in (str(self.root / "figure.svg"), "../figure.svg", "sub/../figure.svg"):
            completed = self.run_checker("--require", requested)
            self.assertNotEqual(0, completed.returncode)
            self.assertIn("invalid required artifact path", completed.stderr)


if __name__ == "__main__":
    unittest.main()
