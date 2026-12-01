#!/usr/bin/env python3
"""Synthetic regression tests for port-aware routes, native edits and exports."""
import copy
import hashlib
import json
import struct
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
EXAMPLE_IR = ROOT / "examples" / "synthetic_minimal.json"
EXAMPLE_SVG = ROOT / "examples" / "synthetic_minimal.svg"
LOCATOR = [{"source_id": "SYNTH_SOURCE", "locator": "synthetic regression fixture"}]


def run(script, *args):
    return subprocess.run([sys.executable, str(SCRIPTS / script), *map(str, args)],
                          capture_output=True, text=True)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def tiny_png(path):
    """A real 1x1 PNG container, explicitly not a render of the example SVG."""
    def chunk(kind, payload):
        return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload) & 0xffffffff)
    data = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
    data += chunk(b"IDAT", zlib.compress(b"\x00\x00\x00\x00")) + chunk(b"IEND", b"")
    Path(path).write_bytes(data)


class TempCase(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="synthetic-route-regression-")
        self.root = Path(self.temp.name)
        self.ir = json.loads(EXAMPLE_IR.read_text(encoding="utf-8"))
        self.svg = EXAMPLE_SVG.read_text(encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def write_ir(self, value=None, name="ir.json"):
        path = self.root / name
        path.write_text(json.dumps(self.ir if value is None else value), encoding="utf-8")
        return path

    def write_svg(self, value=None, name="figure.svg"):
        path = self.root / name
        path.write_text(self.svg if value is None else value, encoding="utf-8")
        return path


class RouteIrTests(TempCase):
    def test_same_connection_counterflow_is_not_split_or_merge(self):
        for entity in self.ir["entities"]:
            entity["ports"][0]["direction"] = "bidirectional"
        reverse = copy.deepcopy(self.ir["flows"][0])
        reverse["id"] = "F_REVERSE"
        reverse["from"], reverse["to"] = reverse["to"], reverse["from"]
        reverse["role"] = "recycle"
        self.ir["flows"].append(reverse)
        completed = run("validate_ir.py", self.write_ir(), "--strict")
        self.assertEqual(0, completed.returncode, completed.stderr)

    def test_pressure_channel_cannot_assert_main_material_bulk_flow(self):
        flow = self.ir["flows"][0]
        flow.update({"channel": "pressure", "medium": "material", "role": "main", "bulk_transport": True})
        completed = run("validate_ir.py", self.write_ir(), "--strict")
        self.assertNotEqual(0, completed.returncode)
        self.assertIn("pressure", completed.stderr)

    def test_cross_subsystem_declaration_is_required(self):
        self.ir["connections"][0].pop("crosses_subsystem")
        completed = run("validate_ir.py", self.write_ir(), "--strict")
        self.assertNotEqual(0, completed.returncode)
        self.assertIn("cross-subsystem", completed.stderr)

    def test_workflow_stage_does_not_need_a_physical_port(self):
        value = {
            "schema_version": "1.1", "case_id": "SYNTH-WORKFLOW",
            "sources": [{"source_id": "SYNTH_SOURCE", "path": "synthetic://workflow", "kind": "text"}],
            "entities": [{"id": "E_STAGE", "label": "Synthetic stage", "kind": "stage",
                          "object_role": "route_stage", "ports": [], "source_locators": LOCATOR}],
            "connections": [], "flows": [],
            "steps": [{"id": "ST_STAGE", "number": 1, "label": "Synthetic stage", "kind": "operation",
                       "numbering": "generated", "entity_ids": ["E_STAGE"], "flow_ids": [],
                       "depends_on": [], "source_locators": LOCATOR}],
            "visual_mappings": [], "uncertainties": [],
        }
        completed = run("validate_ir.py", self.write_ir(value), "--strict")
        self.assertEqual(0, completed.returncode, completed.stderr)

    def test_decision_condition_and_failure_reference_are_checked(self):
        step = self.ir["steps"][0]
        step.update({"kind": "decision", "on_failure": ["MISSING"]})
        completed = run("validate_ir.py", self.write_ir(), "--strict")
        self.assertNotEqual(0, completed.returncode)
        self.assertIn("condition", completed.stderr)
        self.assertIn("on_failure", completed.stderr)

    def test_nonfinite_port_position_fails(self):
        self.ir["entities"][0]["ports"][0]["position"] = [0, "not-a-number"]
        completed = run("validate_ir.py", self.write_ir(), "--strict")
        self.assertNotEqual(0, completed.returncode)
        self.assertIn("position", completed.stderr)


class SourceAndGeometryTests(TempCase):
    def test_missing_named_port_group_fails_source_validation(self):
        start = self.svg.index('      <g id="port-P_PUMP_OUT"')
        end = self.svg.index('      </g>', start) + len('      </g>\n')
        path = self.write_svg(self.svg[:start] + self.svg[end:])
        completed = run("validate_svg.py", path, "--ir", EXAMPLE_IR)
        self.assertNotEqual(0, completed.returncode)
        self.assertIn("port-P_PUMP_OUT", completed.stderr)

    def test_ir_entity_in_wrong_layer_fails(self):
        path = self.write_svg()
        tree = ET.parse(path)
        root = tree.getroot()
        parents = {child: parent for parent in root.iter() for child in parent}
        pump = next(e for e in root.iter() if e.get("id") == "entity-E_PUMP")
        labels = next(e for e in root.iter() if e.get("id") == "layer-labels")
        parents[pump].remove(pump)
        labels.append(pump)
        tree.write(path, encoding="unicode")
        completed = run("validate_svg.py", path, "--ir", EXAMPLE_IR)
        self.assertNotEqual(0, completed.returncode)
        self.assertIn("layer-entities", completed.stderr)

    def test_ir_label_mismatch_fails(self):
        path = self.write_svg(self.svg.replace("Synthetic pump</text>", "Wrong pump</text>", 1))
        completed = run("validate_svg.py", path, "--ir", EXAMPLE_IR)
        self.assertNotEqual(0, completed.returncode)
        self.assertIn("exact IR label", completed.stderr)

    def test_off_canvas_ir_port_position_fails_layout_audit(self):
        self.ir["entities"][0]["ports"][0]["position"] = [9999, 9999]
        completed = run("audit_layout.py", "--svg", EXAMPLE_SVG, "--ir", self.write_ir())
        self.assertNotEqual(0, completed.returncode)
        self.assertIn("port_coordinate_mismatch", completed.stderr)

    def test_detached_connection_from_named_port_fails(self):
        path = self.write_svg(self.svg.replace('x1="330" y1="340" x2="650" y2="340" stroke="#1f3b57" stroke-width="3"/>',
                                               'x1="330" y1="340" x2="648" y2="340" stroke="#1f3b57" stroke-width="3"/>', 1))
        completed = run("audit_layout.py", "--svg", path, "--ir", EXAMPLE_IR)
        self.assertNotEqual(0, completed.returncode)
        self.assertIn("connection_port_mismatch", completed.stderr)

    def test_missing_or_start_marker_fails(self):
        for old, new, code in ((' marker-end="url(#arrowhead)"', "", "flow_marker_end_missing"),
                               (' marker-end="url(#arrowhead)"', ' marker-start="url(#arrowhead)"', "flow_marker_start_unexpected")):
            path = self.write_svg(self.svg.replace(old, new, 1))
            completed = run("audit_layout.py", "--svg", path, "--ir", EXAMPLE_IR)
            self.assertNotEqual(0, completed.returncode)
            self.assertIn(code, completed.stderr)

    def test_fixed_marker_direction_is_checked(self):
        path = self.write_svg(self.svg.replace('orient="auto-start-reverse"', 'orient="180"', 1))
        completed = run("audit_layout.py", "--svg", path, "--ir", EXAMPLE_IR)
        self.assertNotEqual(0, completed.returncode)
        self.assertIn("flow_marker_orientation_mismatch", completed.stderr)

    def test_route_through_unrelated_entity_fails(self):
        blocker = {"id": "E_BLOCK", "label": "Synthetic blocker", "kind": "stage",
                   "object_role": "route_stage", "ports": [], "source_locators": LOCATOR}
        self.ir["entities"].append(blocker)
        insertion = '<g id="entity-E_BLOCK" data-source-ids="SYNTH_SOURCE"><rect x="470" y="320" width="30" height="40"/><text x="485" y="345">Synthetic blocker</text></g>'
        path = self.write_svg(self.svg.replace('  </g>\n  <g id="layer-steps">', "    " + insertion + '\n  </g>\n  <g id="layer-steps">', 1))
        completed = run("audit_layout.py", "--svg", path, "--ir", self.write_ir())
        self.assertNotEqual(0, completed.returncode)
        self.assertIn("crosses_unrelated_entity", completed.stderr)

    def test_crossing_without_shared_port_is_reported_nonconnected(self):
        specs = [("A", 100, 250, (200, 300)), ("B", 800, 250, (800, 300)),
                 ("C", 450, 80, (500, 180)), ("D", 450, 500, (500, 500))]
        self.ir.update({"entities": [], "connections": [], "flows": [], "steps": [], "visual_mappings": []})
        entity_svg, connection_svg = [], []
        for name, x, y, anchor in specs:
            entity_id, port_id = "E_" + name, "P_" + name
            self.ir["entities"].append({"id": entity_id, "label": "Synthetic " + name, "kind": "unit",
                "object_role": "instrument", "ports": [{"id": port_id, "label": "port " + name,
                "direction": "unknown", "cardinality": "one", "required": True,
                "position": list(anchor), "source_locators": LOCATOR}], "source_locators": LOCATOR})
            entity_svg.append(f'<g id="entity-{entity_id}" data-source-ids="SYNTH_SOURCE"><rect x="{x}" y="{y}" width="100" height="100"/><text>{name}</text><g id="port-{port_id}" data-source-ids="SYNTH_SOURCE"><circle cx="{anchor[0]}" cy="{anchor[1]}" r="3"/></g></g>')
        for connection_id, first, second in (("C_H", ("E_A", "P_A"), ("E_B", "P_B")),
                                             ("C_V", ("E_C", "P_C"), ("E_D", "P_D"))):
            self.ir["connections"].append({"id": connection_id, "kind": "pipe", "flow_required": False,
                "endpoints": [{"entity_id": first[0], "port_id": first[1]}, {"entity_id": second[0], "port_id": second[1]}],
                "source_locators": LOCATOR})
        connection_svg = ['<g id="connection-C_H" data-source-ids="SYNTH_SOURCE"><line x1="200" y1="300" x2="800" y2="300"/></g>',
                          '<g id="connection-C_V" data-source-ids="SYNTH_SOURCE"><line x1="500" y1="180" x2="500" y2="500"/></g>']
        svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 640"><g id="layer-connections">' + "".join(connection_svg) + '</g><g id="layer-entities">' + "".join(entity_svg) + '</g><g id="layer-steps"/><g id="layer-labels"/></svg>'
        report = self.root / "crossing.json"
        completed = run("audit_layout.py", "--svg", self.write_svg(svg), "--ir", self.write_ir(), "--report", report)
        self.assertEqual(0, completed.returncode, completed.stderr)
        value = json.loads(report.read_text(encoding="utf-8"))
        self.assertEqual([{"connections": ["C_H", "C_V"], "connected": False,
                           "reason": "no shared IR entity/port endpoint"}], value["crossings"])
        self.assertIn("nonjunction_crossing", completed.stderr)

    def test_forward_and_reverse_channel_readback_is_reported(self):
        report = self.root / "audit.json"
        completed = run("audit_layout.py", "--svg", EXAMPLE_SVG, "--ir", EXAMPLE_IR, "--report", report)
        self.assertEqual(0, completed.returncode, completed.stderr)
        value = json.loads(report.read_text(encoding="utf-8"))
        self.assertEqual(1, len(value["channels"]))
        channel = value["channels"][0]
        self.assertEqual("E_PUMP.P_PUMP_OUT -> E_VESSEL.P_VESSEL_IN", channel["forward"])
        self.assertEqual("E_VESSEL.P_VESSEL_IN <- E_PUMP.P_PUMP_OUT", channel["reverse_readback"])
        self.assertEqual("pass", channel["geometry_status"])
        self.assertEqual("pass", channel["marker_status"])


class NativeEditTests(TempCase):
    def test_list_and_expected_old_value_edit_preserve_source(self):
        listed = run("edit_svg.py", EXAMPLE_SVG, "--list")
        self.assertEqual(0, listed.returncode, listed.stderr)
        objects = json.loads(listed.stdout)["objects"]
        circle = next(item for item in objects if item["tag"] == "circle" and item["attributes"].get("cx") == "330")
        plan = {"operations": [{"path": circle["path"], "field": "fill", "expected": "#ffffff",
                                "value": "#000000", "reason": "synthetic style edit", "source_locators": LOCATOR}]}
        plan_path = self.root / "plan.json"
        plan_path.write_text(json.dumps(plan), encoding="utf-8")
        output = self.root / "revised.svg"
        log = self.root / "changes.json"
        before = sha(EXAMPLE_SVG)
        completed = run("edit_svg.py", EXAMPLE_SVG, plan_path, output, "--change-log", log)
        self.assertEqual(0, completed.returncode, completed.stderr)
        self.assertEqual(before, sha(EXAMPLE_SVG))
        revised = output.read_text(encoding="utf-8")
        self.assertIn('fill="#000000"', revised)
        self.assertIn('id="layer-entities"', revised)
        record = json.loads(log.read_text(encoding="utf-8"))["operations"][0]
        self.assertEqual("#ffffff", record["before"])
        self.assertEqual("#000000", record["after"])

    def test_expected_mismatch_rolls_back_existing_output(self):
        plan = {"operations": [{"element_id": "arrowhead", "field": "orient", "expected": "WRONG",
                                "value": "0", "reason": "synthetic negative edit", "source_locators": LOCATOR}]}
        # marker is not a leaf? It has a path, so use the leaf path through numeric target instead.
        listed = json.loads(run("edit_svg.py", EXAMPLE_SVG, "--list").stdout)["objects"]
        marker_path = next(item for item in listed if item["tag"] == "path" and item["attributes"].get("fill") == "#1f3b57")
        plan["operations"][0] = {"path": marker_path["path"], "field": "fill", "expected": "WRONG",
                                 "value": "#000000", "reason": "synthetic negative edit", "source_locators": LOCATOR}
        plan_path = self.root / "bad-plan.json"
        plan_path.write_text(json.dumps(plan), encoding="utf-8")
        output = self.write_svg(name="existing.svg")
        log = self.root / "existing-log.json"
        log.write_text("original-log", encoding="utf-8")
        before, log_before = output.read_bytes(), log.read_bytes()
        completed = run("edit_svg.py", EXAMPLE_SVG, plan_path, output, "--change-log", log, "--force")
        self.assertNotEqual(0, completed.returncode)
        self.assertEqual(before, output.read_bytes())
        self.assertEqual(log_before, log.read_bytes())

    def test_nonleaf_target_is_rejected(self):
        plan = {"operations": [{"element_id": "entity-E_PUMP", "field": "text", "expected": "",
                                "value": "bad", "reason": "synthetic negative edit", "source_locators": LOCATOR}]}
        path = self.root / "nonleaf.json"
        path.write_text(json.dumps(plan), encoding="utf-8")
        completed = run("edit_svg.py", EXAMPLE_SVG, path, self.root / "bad.svg", "--change-log", self.root / "bad-log.json")
        self.assertNotEqual(0, completed.returncode)
        self.assertIn("leaf", completed.stderr)


class ResultAndExportTests(TempCase):
    def make_contract(self):
        case = self.root / "case.json"
        case.write_text(json.dumps({"case_id": "SYNTH-RESULT", "output_contract": {
            "type": "object", "properties": {"figure": {"type": "string"}, "notes": {"type": "array"}},
            "required": ["figure", "notes"], "additionalProperties": True,
        }}), encoding="utf-8")
        return case

    def test_result_update_preserves_fields_and_failed_patch_rolls_back(self):
        case = self.make_contract()
        self.write_svg()
        result = self.root / "result.json"
        patch = self.root / "patch.json"
        patch.write_text(json.dumps({"figure": "figure.svg", "notes": [], "status": "partial", "future": {"keep": 1}}), encoding="utf-8")
        snapshot = self.root / "contract.json"
        completed = run("update_result.py", "--case", case, "--result", result, "--patch", patch,
                        "--artifact-dir", self.root, "--require", "figure.svg", "--initialize", "--contract-snapshot", snapshot)
        self.assertEqual(0, completed.returncode, completed.stderr)
        before = result.read_bytes()
        self.assertTrue(snapshot.exists())
        patch.write_text(json.dumps({"figure": 7, "future": {"keep": 2}}), encoding="utf-8")
        failed = run("update_result.py", "--case", case, "--result", result, "--patch", patch, "--artifact-dir", self.root)
        self.assertNotEqual(0, failed.returncode)
        self.assertEqual(before, result.read_bytes())
        self.assertEqual({"keep": 1}, json.loads(before)["future"])
        patch.write_text(json.dumps({"figure": "figure.svg", "notes": [], "status": "complete", "future": {"keep": 2}}), encoding="utf-8")
        failed_snapshot = run("update_result.py", "--case", case, "--result", result, "--patch", patch,
                              "--artifact-dir", self.root, "--require", "figure.svg", "--contract-snapshot", self.root)
        self.assertNotEqual(0, failed_snapshot.returncode)
        self.assertEqual(before, result.read_bytes())

    def test_duplicate_result_keys_are_rejected(self):
        case = self.make_contract()
        result = self.root / "result.json"
        result.write_text('{"case_id":"SYNTH-RESULT","case_id":"OTHER","status":"partial","figure":"x","notes":[]}', encoding="utf-8")
        completed = run("check_result.py", "--case", case, "--result", result)
        self.assertEqual(2, completed.returncode)
        self.assertIn("duplicate JSON key", completed.stderr)

    def test_export_hash_binding_and_visual_requirement(self):
        svg = self.write_svg()
        png = self.root / "figure.png"
        tiny_png(png)  # Container fixture only, not represented as a rendered figure.
        manifest = self.root / "export_checks.json"
        record = {"svg": "figure.svg", "svg_sha256": sha(svg), "exports": [{
            "path": "figure.png", "format": "png", "sha256": sha(png), "source_sha256": sha(svg),
            "pixel_size": [1, 1], "renderer": {"name": "synthetic-container-writer", "command": "test fixture", "returncode": 0},
            "visual_readback": {"status": "not_performed", "notes": "not a rendered figure"},
        }]}
        manifest.write_text(json.dumps(record), encoding="utf-8")
        completed = run("verify_exports.py", manifest)
        self.assertEqual(0, completed.returncode, completed.stderr)
        visual = run("verify_exports.py", manifest, "--require-visual")
        self.assertNotEqual(0, visual.returncode)
        svg.write_text(self.svg + "\n", encoding="utf-8")
        stale = run("verify_exports.py", manifest)
        self.assertNotEqual(0, stale.returncode)
        self.assertIn("current final SVG", stale.stderr)


if __name__ == "__main__":
    unittest.main()
