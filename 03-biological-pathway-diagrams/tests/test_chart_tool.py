"""Synthetic tests for scripts/chart_tool.py; no real biological data are used."""

from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock


sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
TOOL_PATH = ROOT / "scripts" / "chart_tool.py"
MODULE_SPEC = importlib.util.spec_from_file_location("source_data_chart_tool", TOOL_PATH)
assert MODULE_SPEC is not None and MODULE_SPEC.loader is not None
chart_tool = importlib.util.module_from_spec(MODULE_SPEC)
MODULE_SPEC.loader.exec_module(chart_tool)


class ChartToolTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="synthetic-chart-tests-")
        self.work = Path(self.temporary.name)
        self.environment = mock.patch.dict(os.environ, {
            "MPLCONFIGDIR": str(self.work / "mplconfig"),
            "PYTHONDONTWRITEBYTECODE": "1",
        })
        self.environment.start()
        self.spec_path = self.work / "synthetic_spec.json"
        self.source_path = self.work / "synthetic_source.csv"

    def tearDown(self) -> None:
        self.environment.stop()
        self.temporary.cleanup()

    def put_inputs(self, spec: dict, csv_text: str) -> None:
        spec = dict(spec)
        spec.setdefault("synthetic", True)
        spec.setdefault("title", "SYNTHETIC test chart — NOT REAL DATA")
        spec.setdefault("source_locator", "SYNTHETIC unit-test CSV, physical source rows")
        self.spec_path.write_text(json.dumps(spec), encoding="utf-8")
        self.source_path.write_text(csv_text, encoding="utf-8", newline="")

    def base_spec(self, kind: str = "line") -> dict:
        return {
            "kind": kind,
            "x": "time",
            "y": "value",
            "x_label": "Synthetic x",
            "y_label": "Synthetic y",
        }

    def invoke(self, output_name: str = "out") -> tuple[int, Path, str]:
        output = self.work / output_name
        stderr = io.StringIO()
        stdout = io.StringIO()
        with contextlib.redirect_stderr(stderr), contextlib.redirect_stdout(stdout):
            code = chart_tool.main([
                str(self.spec_path), "--source", str(self.source_path),
                "--output", str(output),
            ])
        return code, output, stderr.getvalue()

    def load_json(self, output: Path, name: str) -> dict:
        return json.loads((output / name).read_text(encoding="utf-8"))

    def test_line_group_error_and_artifact_checks(self) -> None:
        spec = self.base_spec("line")
        spec.update({
            "group": "team", "error": "err", "error_label": "Synthetic symmetric error",
            "y_limits": [0, 5], "x_unit": "s", "y_unit": "unitless", "error_unit": "unitless",
        })
        self.put_inputs(spec,
            "time,value,team,err\n"
            "2,4,SYNTH_A,0.2\n"
            "0,1,SYNTH_A,0.1\n"
            "1,2,SYNTH_A,0.1\n"
            "1,2.5,SYNTH_B,0.2\n"
            "0,1.5,SYNTH_B,0.1\n"
            "2,3.5,SYNTH_B,0.2\n"
        )
        code, output, stderr = self.invoke()
        self.assertEqual(code, 0, stderr)
        self.assertEqual({path.name for path in output.iterdir()}, set(chart_tool.ARTIFACT_NAMES))
        source_map = self.load_json(output, "chart_source_map.json")
        expected_hash = hashlib.sha256(self.source_path.read_bytes()).hexdigest()
        self.assertEqual(source_map["source"]["sha256"], expected_hash)
        self.assertEqual(source_map["source_sha256"], expected_hash)
        self.assertEqual(source_map["included_count"], 6)
        self.assertEqual(source_map["records"][0]["row_number"], 2)
        self.assertEqual(source_map["records"][0]["raw_cells"], {
            "x": "2", "y": "4", "group": "SYNTH_A", "error": "0.2"
        })
        self.assertEqual(source_map["records"][0]["parsed_values"]["x"], 2.0)
        self.assertEqual(source_map["records"][0]["units"]["error"], "unitless")
        self.assertEqual(source_map["records"][0]["group"], "SYNTH_A")
        self.assertEqual(source_map["records"][0]["error"], 0.2)
        self.assertEqual(source_map["plot"]["series"][0]["row_numbers"], [3, 4, 2])
        self.assertEqual(source_map["plot"]["error_semantics"],
                         "source-provided symmetric y error; never inferred")
        svg = (output / "chart.svg").read_bytes()
        self.assertIn(b"<text", svg)
        build = self.load_json(output, "chart_build.json")
        self.assertEqual(build["status"], "success")
        self.assertTrue(build["versions"]["matplotlib"])
        self.assertEqual(build["checks"]["svg"]["svg_fonttype"], "none")
        for name, details in build["files"].items():
            self.assertEqual(hashlib.sha256((output / name).read_bytes()).hexdigest(),
                             details["sha256"])
        if build["versions"]["Pillow"] is not None:
            self.assertEqual(build["checks"]["png"]["status"], "passed")
            self.assertTrue(build["checks"]["png"]["verify_then_reopen_load"])
        else:
            self.assertEqual(build["checks"]["png"]["status"], "unavailable")
        if build["versions"]["pypdf"] is not None:
            self.assertEqual(build["checks"]["pdf"]["status"], "passed")
            self.assertEqual(build["checks"]["pdf"]["page_count"], 1)
            self.assertEqual(len(build["checks"]["pdf"]["MediaBox"]), 4)
            metadata = build["checks"]["pdf"]["metadata"]
            self.assertNotIn("D:2026", str(metadata.get("/CreationDate", "")))
        else:
            self.assertEqual(build["checks"]["pdf"]["status"], "unavailable")

    def test_bar_preserves_source_category_order_and_zero_baseline(self) -> None:
        spec = self.base_spec("bar")
        self.put_inputs(spec, "time,value\nCategory_B,2\nCategory_A,1\nCategory_C,3\n")
        code, output, stderr = self.invoke()
        self.assertEqual(code, 0, stderr)
        source_map = self.load_json(output, "chart_source_map.json")
        self.assertEqual(source_map["plot"]["bar_categories"],
                         ["Category_B", "Category_A", "Category_C"])
        self.assertTrue(source_map["plot"]["bar_y_axis_includes_zero"])

    def test_svg_is_deterministic_across_new_output_dirs(self) -> None:
        spec = self.base_spec("scatter")
        self.put_inputs(spec, "time,value\n0,1\n1,2\n")
        code1, output1, error1 = self.invoke("deterministic-one")
        code2, output2, error2 = self.invoke("deterministic-two")
        self.assertEqual((code1, code2), (0, 0), error1 + error2)
        self.assertEqual((output1 / "chart.svg").read_bytes(),
                         (output2 / "chart.svg").read_bytes())

    def test_unknown_explicit_column_fails(self) -> None:
        spec = self.base_spec("line")
        spec["y"] = "not_a_source_column"
        self.put_inputs(spec, "time,value\n0,1\n")
        code, output, stderr = self.invoke()
        self.assertEqual(code, 1)
        self.assertIn("lacks explicitly mapped y column", stderr)
        self.assertFalse(output.exists())

    def test_duplicate_x_fails_without_averaging(self) -> None:
        self.put_inputs(self.base_spec("line"), "time,value\n0,1\n0,2\n")
        code, output, stderr = self.invoke()
        self.assertEqual(code, 1)
        self.assertIn("duplicates x", stderr)
        self.assertFalse(output.exists())

    def test_nonfinite_fails_even_with_missing_skip(self) -> None:
        spec = self.base_spec("line")
        spec["missing"] = "skip"
        self.put_inputs(spec, "time,value\n0,1\n1,NaN\n")
        code, output, stderr = self.invoke()
        self.assertEqual(code, 1)
        self.assertIn("non-finite", stderr)
        self.assertFalse(output.exists())

    def test_missing_skip_records_original_row_and_reason(self) -> None:
        spec = self.base_spec("line")
        spec["missing"] = "skip"
        self.put_inputs(spec, "time,value\n0,1\n1,\n2,3\n")
        code, output, stderr = self.invoke()
        self.assertEqual(code, 0, stderr)
        source_map = self.load_json(output, "chart_source_map.json")
        self.assertEqual(source_map["included_count"], 2)
        self.assertEqual(source_map["skipped_count"], 1)
        skipped = source_map["records"][1]
        self.assertEqual(skipped["status"], "skipped")
        self.assertEqual(skipped["row_number"], 3)
        self.assertEqual(skipped["raw_cells"]["y"], "")
        self.assertIsNone(skipped["parsed_values"]["y"])
        self.assertIn("missing required cell", skipped["skip_reason"])

    def test_missing_without_skip_fails(self) -> None:
        self.put_inputs(self.base_spec("line"), "time,value\n0,1\n1,\n")
        code, output, stderr = self.invoke()
        self.assertEqual(code, 1)
        self.assertIn("missing required cell", stderr)
        self.assertFalse(output.exists())

    def test_missing_matplotlib_mock_returns_2_without_output(self) -> None:
        self.put_inputs(self.base_spec("line"), "time,value\n0,1\n")
        output = self.work / "must-not-exist"
        stderr = io.StringIO()
        with mock.patch.dict(sys.modules, {"matplotlib": None}), contextlib.redirect_stderr(stderr):
            code = chart_tool.main([
                str(self.spec_path), "--source", str(self.source_path),
                "--output", str(output),
            ])
        self.assertEqual(code, 2)
        self.assertIn("Matplotlib is required", stderr.getvalue())
        self.assertFalse(output.exists())

    def test_y_limits_and_error_interval_out_of_range_fail(self) -> None:
        spec = self.base_spec("line")
        spec["y_limits"] = [0, 3]
        self.put_inputs(spec, "time,value\n0,4\n")
        code, output, stderr = self.invoke("out-of-range-y")
        self.assertEqual(code, 1)
        self.assertIn("outside y_limits", stderr)
        self.assertFalse(output.exists())

        spec["error"] = "err"
        self.put_inputs(spec, "time,value,err\n0,2,1.5\n")
        code, output, stderr = self.invoke("out-of-range-error")
        self.assertEqual(code, 1)
        self.assertIn("error interval", stderr)
        self.assertFalse(output.exists())

    def test_required_mapping_cannot_be_guessed(self) -> None:
        spec = self.base_spec("line")
        del spec["x"]
        self.put_inputs(spec, "time,value\n0,1\n")
        code, output, stderr = self.invoke()
        self.assertEqual(code, 1)
        self.assertIn("missing required field 'x'", stderr)
        self.assertFalse(output.exists())

    def test_negative_error_fails(self) -> None:
        spec = self.base_spec("scatter")
        spec["error"] = "err"
        self.put_inputs(spec, "time,value,err\n0,1,-0.1\n")
        code, output, stderr = self.invoke()
        self.assertEqual(code, 1)
        self.assertIn("must be nonnegative", stderr)
        self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
