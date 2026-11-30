"""Synthetic-only tests for the apparatus route validators.

These tests use the bundled fictional example and temporary mutations. They are
not official case results, experimental evidence, or a quality score.
"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[1]
VALIDATE_IR = SKILL_ROOT / "scripts" / "validate_ir.py"
VALIDATE_SVG = SKILL_ROOT / "scripts" / "validate_svg.py"
EXAMPLE_DIR = SKILL_ROOT / "examples"
EXAMPLE_IR = EXAMPLE_DIR / "synthetic_minimal.json"
EXAMPLE_SVG = EXAMPLE_DIR / "synthetic_minimal.svg"


def run(command):
    return subprocess.run(
        [sys.executable, *map(str, command)],
        capture_output=True,
        text=True,
    )


class ApparatusValidatorTests(unittest.TestCase):
    def mutated_ir(self, mutate):
        data = json.loads(EXAMPLE_IR.read_text(encoding="utf-8"))
        mutate(data)
        handle = tempfile.NamedTemporaryFile(
            "w", suffix=".json", delete=False, encoding="utf-8"
        )
        with handle:
            json.dump(data, handle, ensure_ascii=False)
        self.addCleanup(Path(handle.name).unlink, missing_ok=True)
        return Path(handle.name)

    def mutated_svg(self, old, new):
        svg = EXAMPLE_SVG.read_text(encoding="utf-8")
        self.assertIn(old, svg)
        handle = tempfile.NamedTemporaryFile(
            "w", suffix=".svg", delete=False, encoding="utf-8"
        )
        with handle:
            handle.write(svg.replace(old, new, 1))
        self.addCleanup(Path(handle.name).unlink, missing_ok=True)
        return Path(handle.name)

    def test_synthetic_ir_strict_passes(self):
        result = run([VALIDATE_IR, EXAMPLE_IR, "--strict"])
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)

    def test_orphan_flow_reference_fails(self):
        def mutate(data):
            data["flows"][0]["connection_id"] = "NOPE"

        result = run([VALIDATE_IR, self.mutated_ir(mutate), "--strict"])
        self.assertNotEqual(result.returncode, 0)

    @staticmethod
    def split_merge_recycle_ir():
        locator = [{"source_id": "SYNTH_SOURCE", "locator": "hand-authored split/merge/recycle fixture"}]

        def port(port_id, direction, cardinality="one"):
            return {"id": port_id, "label": port_id, "direction": direction,
                    "cardinality": cardinality, "required": True, "source_locators": locator}

        def entity(entity_id, ports):
            return {"id": entity_id, "label": entity_id, "kind": "junction",
                    "ports": ports, "source_locators": locator}

        entities = [
            entity("E_SOURCE", [port("P_SOURCE_OUT", "out"), port("P_RECYCLE_IN", "in")]),
            entity("E_SPLIT", [port("P_SPLIT_IN", "in"), port("P_SPLIT_OUT", "out", "many")]),
            entity("E_A", [port("P_A_IN", "in"), port("P_A_OUT", "out")]),
            entity("E_B", [port("P_B_IN", "in"), port("P_B_OUT", "out")]),
            entity("E_MERGE", [port("P_MERGE_IN", "in", "many"), port("P_MERGE_OUT", "out")]),
        ]
        pairs = [
            (("E_SOURCE", "P_SOURCE_OUT"), ("E_SPLIT", "P_SPLIT_IN"), "main"),
            (("E_SPLIT", "P_SPLIT_OUT"), ("E_A", "P_A_IN"), "main"),
            (("E_SPLIT", "P_SPLIT_OUT"), ("E_B", "P_B_IN"), "main"),
            (("E_A", "P_A_OUT"), ("E_MERGE", "P_MERGE_IN"), "main"),
            (("E_B", "P_B_OUT"), ("E_MERGE", "P_MERGE_IN"), "main"),
            (("E_MERGE", "P_MERGE_OUT"), ("E_SOURCE", "P_RECYCLE_IN"), "recycle"),
        ]
        connections = []
        flows = []
        for index, (source, target, role) in enumerate(pairs, 1):
            connection_id = f"C{index}"
            connections.append({"id": connection_id, "kind": "pipe", "flow_required": True,
                                "endpoints": [{"entity_id": source[0], "port_id": source[1]},
                                              {"entity_id": target[0], "port_id": target[1]}],
                                "source_locators": locator})
            flows.append({"id": f"F{index}", "connection_id": connection_id, "medium": "material",
                          "role": role, "from": {"entity_id": source[0], "port_id": source[1]},
                          "to": {"entity_id": target[0], "port_id": target[1]}, "source_locators": locator})
        return {"schema_version": "1.0", "case_id": "SYNTH-SPLIT-MERGE-RECYCLE",
                "sources": [{"source_id": "SYNTH_SOURCE", "path": "synthetic://split-merge-recycle", "kind": "text"}],
                "entities": entities, "connections": connections, "flows": flows,
                "steps": [{"id": "ST1", "number": 1, "label": "Synthetic route", "numbering": "generated",
                           "entity_ids": [item["id"] for item in entities], "flow_ids": [item["id"] for item in flows],
                           "depends_on": [], "source_locators": locator}],
                "visual_mappings": [], "uncertainties": []}

    def test_hand_authored_split_merge_recycle_ir_still_passes(self):
        handle = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
        with handle:
            json.dump(self.split_merge_recycle_ir(), handle)
        self.addCleanup(Path(handle.name).unlink, missing_ok=True)
        result = run([VALIDATE_IR, Path(handle.name), "--strict"])
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)

    def test_split_cardinality_negative_still_fails(self):
        data = self.split_merge_recycle_ir()
        split = next(item for item in data["entities"] if item["id"] == "E_SPLIT")
        next(item for item in split["ports"] if item["id"] == "P_SPLIT_OUT")["cardinality"] = "one"
        handle = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
        with handle:
            json.dump(data, handle)
        self.addCleanup(Path(handle.name).unlink, missing_ok=True)
        result = run([VALIDATE_IR, Path(handle.name), "--strict"])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("split/merge incidence", result.stderr)

    def test_synthetic_svg_matches_example_ir(self):
        result = run(
            [
                VALIDATE_SVG,
                EXAMPLE_SVG,
                "--ir",
                EXAMPLE_IR,
                "--expect-width",
                "1000",
                "--expect-height",
                "640",
            ]
        )
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)

    def test_svg_missing_required_layer_fails(self):
        svg = self.mutated_svg('id="layer-steps"', 'id="layer-steps-x"')
        result = run([VALIDATE_SVG, svg, "--ir", EXAMPLE_IR])
        self.assertNotEqual(result.returncode, 0)

    def test_svg_group_without_source_ids_fails(self):
        svg = self.mutated_svg('data-source-ids="SYNTH_SOURCE"', 'data-source-ids=""')
        result = run([VALIDATE_SVG, svg, "--ir", EXAMPLE_IR])
        self.assertNotEqual(result.returncode, 0)

    def test_directed_flow_requires_local_marker_end(self):
        svg = self.mutated_svg(' marker-end="url(#arrowhead)"', "")
        result = run([VALIDATE_SVG, svg, "--ir", EXAMPLE_IR])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("requires marker-end", result.stderr)
        missing = self.mutated_svg('marker-end="url(#arrowhead)"', 'marker-end="url(#missing)"')
        result = run([VALIDATE_SVG, missing, "--ir", EXAMPLE_IR])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("existing local SVG marker", result.stderr)

    def test_directed_flow_rejects_unexpected_marker_start(self):
        svg = self.mutated_svg(
            'marker-end="url(#arrowhead)"',
            'marker-start="url(#arrowhead)" marker-end="url(#arrowhead)"',
        )
        result = run([VALIDATE_SVG, svg, "--ir", EXAMPLE_IR])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("unexpected marker-start", result.stderr)

    def test_directed_flow_marker_end_must_match_from_to_geometry(self):
        svg = self.mutated_svg(
            'x1="330" y1="340" x2="640" y2="340"',
            'x1="640" y1="340" x2="330" y2="340"',
        )
        result = run([VALIDATE_SVG, svg, "--ir", EXAMPLE_IR])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("opposite to IR from/to", result.stderr)

    def test_curved_flow_marker_is_checked_without_guessing_endpoints(self):
        svg = self.mutated_svg(
            '<line x1="330" y1="340" x2="640" y2="340" stroke="#1f3b57" stroke-width="3" marker-end="url(#arrowhead)"/>',
            '<path d="M 330 340 C 400 300 560 380 640 340" fill="none" stroke="#1f3b57" stroke-width="3" marker-end="url(#arrowhead)"/>',
        )
        result = run([VALIDATE_SVG, svg, "--ir", EXAMPLE_IR])
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)


if __name__ == "__main__":
    unittest.main()
