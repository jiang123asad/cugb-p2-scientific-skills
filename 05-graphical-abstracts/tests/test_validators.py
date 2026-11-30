"""Synthetic-only tests for the graphical-abstract validators.

These tests use the bundled fictional example and temporary mutations. They are
not official case results, research evidence, or a quality score.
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


class GraphicalAbstractValidatorTests(unittest.TestCase):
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

    def test_missing_conclusion_role_fails(self):
        def mutate(data):
            for panel in data["panels"]:
                if panel["role"] == "conclusion":
                    panel["role"] = "other"

        result = run([VALIDATE_IR, self.mutated_ir(mutate), "--strict"])
        self.assertNotEqual(result.returncode, 0)

    def test_incomplete_reading_order_fails(self):
        def mutate(data):
            data["reading_order"] = data["reading_order"][:-1]

        result = run([VALIDATE_IR, self.mutated_ir(mutate), "--strict"])
        self.assertNotEqual(result.returncode, 0)

    def test_synthetic_svg_matches_example_ir(self):
        result = run(
            [
                VALIDATE_SVG,
                EXAMPLE_SVG,
                "--ir",
                EXAMPLE_IR,
                "--expect-width",
                "1200",
                "--expect-height",
                "675",
            ]
        )
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)

    def test_svg_missing_required_layer_fails(self):
        svg = self.mutated_svg('id="layer-legend"', 'id="layer-legend-x"')
        result = run([VALIDATE_SVG, svg, "--ir", EXAMPLE_IR])
        self.assertNotEqual(result.returncode, 0)


if __name__ == "__main__":
    unittest.main()
