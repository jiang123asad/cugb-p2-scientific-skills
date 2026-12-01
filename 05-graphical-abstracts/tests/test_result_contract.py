import copy
import json
import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import result_contract


class ResultContractTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = pathlib.Path(self.tmp.name)
        self.case = {
            "case_id": "SYNTHETIC-RESULT-001",
            "output_contract": {
                "type": "object",
                "required": ["case_id", "status", "outputs", "uncertainties"],
                "properties": {
                    "case_id": {"type": "string"},
                    "status": {"type": "string", "enum": ["partial", "complete", "failed"]},
                    "outputs": {"type": "object", "required": ["svg"],
                                "properties": {"svg": {"type": ["string", "null"]}}},
                    "uncertainties": {"type": "array", "items": {"type": "string"}},
                },
            },
        }
        self.case_path = self.write_json("case.json", self.case)
        self.initial = {
            "case_id": "SYNTHETIC-RESULT-001", "status": "partial",
            "outputs": {"svg": None, "editable_groups": True},
            "uncertainties": ["No render attempted"], "unknown_but_real": {"keep": 7},
        }
        self.initial_path = self.write_json("initial.json", self.initial)
        self.result = self.dir / "result.json"
        self.snapshot = self.dir / "output_contract.snapshot.json"

    def tearDown(self):
        self.tmp.cleanup()

    def write_json(self, name, value):
        path = self.dir / name
        path.write_text(json.dumps(value), encoding="utf-8")
        return path

    def write_initial(self):
        return result_contract.main(["write", str(self.case_path), str(self.initial_path),
                                     str(self.result), "--snapshot", str(self.snapshot)])

    def test_early_write_and_atomic_update_preserve_fields(self):
        self.assertEqual(0, self.write_initial())
        early = json.loads(self.result.read_text(encoding="utf-8"))
        self.assertEqual("partial", early["status"])
        self.assertEqual({"keep": 7}, early["unknown_but_real"])
        patch_path = self.write_json("patch.json", {"status": "complete", "outputs": {"svg": "graphical_abstract.svg"},
                                                   "uncertainties": []})
        code = result_contract.main(["update", str(self.case_path), str(self.result), str(patch_path),
                                     "--snapshot", str(self.snapshot)])
        self.assertEqual(0, code)
        final = json.loads(self.result.read_text(encoding="utf-8"))
        self.assertEqual("graphical_abstract.svg", final["outputs"]["svg"])
        self.assertTrue(final["outputs"]["editable_groups"])
        self.assertEqual({"keep": 7}, final["unknown_but_real"])
        self.assertEqual(self.case["output_contract"], json.loads(self.snapshot.read_text(encoding="utf-8")))
        self.assertEqual(0, result_contract.main(["check", str(self.case_path), str(self.result)]))

    def test_wrong_case_patch_leaves_last_valid_result_untouched(self):
        self.assertEqual(0, self.write_initial())
        before = self.result.read_bytes()
        patch_path = self.write_json("wrong.json", {"case_id": "OTHER", "status": "complete"})
        code = result_contract.main(["update", str(self.case_path), str(self.result), str(patch_path)])
        self.assertEqual(2, code)
        self.assertEqual(before, self.result.read_bytes())

    def test_missing_contract_field_does_not_create_result(self):
        initial = copy.deepcopy(self.initial)
        del initial["uncertainties"]
        path = self.write_json("missing.json", initial)
        code = result_contract.main(["write", str(self.case_path), str(path), str(self.result)])
        self.assertEqual(2, code)
        self.assertFalse(self.result.exists())

    def test_snapshot_case_mismatch_is_rejected(self):
        self.assertEqual(0, self.write_initial())
        changed = copy.deepcopy(self.case)
        changed["output_contract"]["description"] = "different contract version"
        changed_path = self.write_json("changed-case.json", changed)
        patch_path = self.write_json("status.json", {"status": "failed"})
        code = result_contract.main(["update", str(changed_path), str(self.result), str(patch_path),
                                     "--snapshot", str(self.snapshot)])
        self.assertEqual(2, code)
        self.assertEqual("partial", json.loads(self.result.read_text(encoding="utf-8"))["status"])

    def test_final_schema_type_error_is_reported(self):
        self.assertEqual(0, self.write_initial())
        invalid = copy.deepcopy(self.initial)
        invalid["status"] = 42
        self.result.write_text(json.dumps(invalid), encoding="utf-8")
        self.assertEqual(2, result_contract.main(["check", str(self.case_path), str(self.result)]))


if __name__ == "__main__":
    unittest.main()
