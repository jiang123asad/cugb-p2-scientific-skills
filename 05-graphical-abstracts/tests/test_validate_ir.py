import copy
import json
import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import validate_ir


class IRValidationTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((ROOT / "examples" / "synthetic_minimal.json").read_text(encoding="utf-8"))

    def errors(self, data):
        errors, warnings = validate_ir.validate(data)
        self.assertEqual([], warnings)
        return errors

    def test_synthetic_example_is_valid(self):
        self.assertEqual([], self.errors(self.data))

    def test_legacy_mapping_without_point_values_remains_valid(self):
        data = copy.deepcopy(self.data)
        del data["data_mappings"][0]["values"]
        self.assertEqual([], self.errors(data))

    def test_unit_mismatch_is_rejected(self):
        data = copy.deepcopy(self.data)
        data["data_mappings"][0]["unit"] = "wrong-unit"
        errors = self.errors(data)
        self.assertTrue(any("mapping unit" in error for error in errors))

    def test_source_value_must_match_its_evidence(self):
        data = copy.deepcopy(self.data)
        data["data_mappings"][0]["values"][0]["value"] = 1.2
        errors = self.errors(data)
        self.assertTrue(any("differs from evidence" in error for error in errors))

    def test_linear_encoded_value_is_checked(self):
        data = copy.deepcopy(self.data)
        data["data_mappings"][0]["values"][1]["encoded_value"] = 200
        errors = self.errors(data)
        self.assertTrue(any("expected 150" in error for error in errors))

    def test_source_value_outside_domain_is_rejected(self):
        data = copy.deepcopy(self.data)
        data["evidence"][2]["value"] = 3
        data["data_mappings"][0]["values"][1]["value"] = 3
        data["data_mappings"][0]["values"][1]["encoded_value"] = 360
        errors = self.errors(data)
        self.assertTrue(any("outside" in error for error in errors))

    def test_nonfinite_json_number_is_input_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "nan.json"
            path.write_text('{"x": NaN}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "non-finite"):
                validate_ir.load_json(path)

    def test_malformed_reading_order_does_not_crash(self):
        data = copy.deepcopy(self.data)
        data["reading_order"] = [{}]
        errors = self.errors(data)
        self.assertTrue(any("must be a string panel ID" in error for error in errors))

    def test_claim_reference_containing_object_does_not_crash(self):
        data = copy.deepcopy(self.data)
        data["claims"][0]["evidence_ids"] = [{}]
        errors = self.errors(data)
        self.assertTrue(any("must be a string ID" in error for error in errors))

    def test_thumbnail_decision_requires_exactly_one_selection(self):
        data = copy.deepcopy(self.data)
        data["thumbnail_options"][1]["selected"] = True
        errors = self.errors(data)
        self.assertTrue(any("exactly one option" in error for error in errors))

    def test_takeaway_must_include_result_or_conclusion(self):
        data = copy.deepcopy(self.data)
        data["takeaway"]["claim_ids"] = ["CL_QUESTION"]
        errors = self.errors(data)
        self.assertTrue(any("result or conclusion" in error for error in errors))

    def test_numeric_evidence_requires_explicit_unit(self):
        data = copy.deepcopy(self.data)
        del data["evidence"][2]["unit"]
        errors = self.errors(data)
        self.assertTrue(any("requires an explicit unit" in error for error in errors))


if __name__ == "__main__":
    unittest.main()
