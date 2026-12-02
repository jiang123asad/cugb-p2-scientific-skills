#!/usr/bin/env python3
"""Synthetic tests for end-to-end pathway delivery auditing."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "audit_delivery.py"
VISUAL_KEYS = ("text_fit", "overlap", "direction", "compartments", "markers", "legend", "exports")


class AuditDeliveryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="synthetic-audit-delivery-")
        self.root = Path(self.temporary.name)
        self.ir = self.root / "ir.json"
        self.svg = self.root / "pathway.svg"
        self.ir.write_bytes((ROOT / "examples" / "synthetic_minimal.json").read_bytes())
        self.svg.write_bytes((ROOT / "examples" / "synthetic_minimal.svg").read_bytes())
        self.case = self.root / "case.json"
        self.result = self.root / "result.json"
        self.output = self.root / "verification_report.json"
        case_id = json.loads(self.ir.read_text(encoding="utf-8"))["case_id"]
        self.case.write_text(json.dumps({
            "case_id": case_id,
            "output_contract": {
                "type": "object",
                "properties": {
                    "case_id": {"type": "string"}, "status": {"type": "string"},
                    "main_result": {"type": "object"}, "sources": {"type": "array"},
                    "uncertainties": {"type": "array"}, "change_records": {"type": "array"},
                },
            },
        }), encoding="utf-8")
        self.result.write_text(json.dumps({
            "case_id": case_id, "status": "complete", "main_result": {"svg": str(self.svg)},
            "sources": ["src-synthetic"], "uncertainties": [], "change_records": [],
        }), encoding="utf-8")

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def invoke(self, extra: list[str] | None = None) -> subprocess.CompletedProcess:
        command = [
            sys.executable, str(SCRIPT), "--ir", str(self.ir), "--svg", str(self.svg),
            "--case", str(self.case), "--result", str(self.result), "--output", str(self.output),
            "--expect-width", "800", "--expect-height", "500",
        ]
        if extra:
            command.extend(extra)
        return subprocess.run(
            command, cwd=str(ROOT), text=True, encoding="utf-8", errors="replace",
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
        )

    def visual_json(self, status: str = "passed", omit: str | None = None) -> Path:
        observations = {
            key: {"status": "pass", "note": f"Synthetic rendered inspection: {key} checked."}
            for key in VISUAL_KEYS if key != omit
        }
        path = self.root / "visual_inspection.json"
        path.write_text(json.dumps({
            "status": status, "inspector": "agent",
            "artifacts": [str(self.svg.resolve())], "observations": observations,
            "limitations": ["Synthetic fixture only"],
        }), encoding="utf-8")
        return path

    def test_automated_pass_does_not_claim_visual_inspection(self) -> None:
        completed = self.invoke()
        self.assertEqual(completed.returncode, 0, completed.stderr)
        report = json.loads(self.output.read_text(encoding="utf-8"))
        self.assertEqual(report["automated_status"], "pass")
        self.assertEqual(report["overall_status"], "automated_passed_visual_inspection_pending")
        self.assertEqual(report["visual_inspection"]["status"], "not_recorded")
        self.assertEqual(report["coverage"]["entities_total"], 5)
        self.assertEqual(report["coverage"]["edges_total"], 1)
        self.assertEqual(report["contract"]["status"], "pass")

    def test_explicit_visual_record_is_linked_to_actual_svg(self) -> None:
        completed = self.invoke(["--visual-inspection", str(self.visual_json())])
        self.assertEqual(completed.returncode, 0, completed.stderr)
        report = json.loads(self.output.read_text(encoding="utf-8"))
        self.assertEqual(report["overall_status"], "verified_with_recorded_visual_inspection")
        self.assertEqual(report["visual_inspection"]["status"], "recorded")
        self.assertIn(str(self.svg.resolve()), report["visual_inspection"]["inspected_artifacts"])

    def test_visual_limitations_remain_visible(self) -> None:
        visual = self.visual_json(status="partial")
        data = json.loads(visual.read_text(encoding="utf-8"))
        data["observations"]["text_fit"] = {"status": "limited", "note": "Synthetic small label remains marginal."}
        visual.write_text(json.dumps(data), encoding="utf-8")
        completed = self.invoke(["--visual-inspection", str(visual)])
        self.assertEqual(completed.returncode, 0, completed.stderr)
        report = json.loads(self.output.read_text(encoding="utf-8"))
        self.assertEqual(report["overall_status"], "automated_passed_visual_limitations_recorded")
        self.assertEqual(report["visual_inspection"]["status"], "recorded_with_limitations")

    def test_missing_visual_observation_fails(self) -> None:
        completed = self.invoke(["--visual-inspection", str(self.visual_json(omit="direction"))])
        self.assertEqual(completed.returncode, 1)
        report = json.loads(self.output.read_text(encoding="utf-8"))
        self.assertEqual(report["overall_status"], "visual_inspection_failed")
        self.assertIn("direction", " ".join(report["visual_inspection"]["errors"]))

    def test_broken_svg_fails_and_reports_missing_group(self) -> None:
        tree = ET.parse(self.svg)
        root = tree.getroot()
        for child in list(root):
            if child.get("id") == "layer-legend":
                root.remove(child)
        tree.write(self.svg, encoding="utf-8", xml_declaration=True)
        completed = self.invoke()
        self.assertEqual(completed.returncode, 1)
        report = json.loads(self.output.read_text(encoding="utf-8"))
        self.assertEqual(report["automated_status"], "fail")
        self.assertIn("svg_validation", report["automated_failures"])

    def test_missing_contract_field_fails(self) -> None:
        result = json.loads(self.result.read_text(encoding="utf-8"))
        del result["main_result"]
        self.result.write_text(json.dumps(result), encoding="utf-8")
        completed = self.invoke()
        self.assertEqual(completed.returncode, 1)
        report = json.loads(self.output.read_text(encoding="utf-8"))
        self.assertEqual(report["contract"]["status"], "fail")
        self.assertIn("main_result", " ".join(report["contract"]["errors"]))

    def test_contract_type_mismatch_fails(self) -> None:
        case = json.loads(self.case.read_text(encoding="utf-8"))
        case["output_contract"]["properties"]["repetitions"] = {"type": "integer"}
        self.case.write_text(json.dumps(case), encoding="utf-8")
        result = json.loads(self.result.read_text(encoding="utf-8"))
        result["repetitions"] = 1.5
        self.result.write_text(json.dumps(result), encoding="utf-8")
        completed = self.invoke()
        self.assertEqual(completed.returncode, 1)
        report = json.loads(self.output.read_text(encoding="utf-8"))
        self.assertEqual(report["contract"]["status"], "fail")
        self.assertIn("expected integer", " ".join(report["contract"]["errors"]))

    def test_invalid_png_is_not_accepted_as_export(self) -> None:
        png = self.root / "pathway.png"
        png.write_bytes(b"not a PNG")
        completed = self.invoke(["--png", str(png)])
        self.assertEqual(completed.returncode, 1)
        report = json.loads(self.output.read_text(encoding="utf-8"))
        self.assertIn("png_signature", report["automated_failures"])

    def test_edit_fidelity_reports_preserved_and_added_ids(self) -> None:
        original = self.root / "original.svg"
        original.write_bytes(self.svg.read_bytes())
        tree = ET.parse(self.svg)
        root = tree.getroot()
        ET.SubElement(root, "g", {"id": "synthetic-added-group"})
        tree.write(self.svg, encoding="utf-8", xml_declaration=True)
        completed = self.invoke(["--original-svg", str(original)])
        self.assertEqual(completed.returncode, 0, completed.stderr)
        report = json.loads(self.output.read_text(encoding="utf-8"))
        fidelity = report["edit_fidelity"]
        self.assertIn("layer-entities", fidelity["preserved_ids"])
        self.assertIn("synthetic-added-group", fidelity["added_ids"])
        self.assertEqual(fidelity["removed_ids"], [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
