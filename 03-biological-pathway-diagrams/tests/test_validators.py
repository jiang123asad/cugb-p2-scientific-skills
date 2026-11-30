"""Synthetic-only tests for the biological pathway validators.

These tests use the bundled fictional example and temporary mutations. They are
not official case results, biological evidence, or a quality score.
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


class BiologicalPathwayValidatorTests(unittest.TestCase):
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

    def test_invalid_edge_kind_fails(self):
        def mutate(data):
            data["edges"][0]["kind"] = "magic"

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
                "800",
                "--expect-height",
                "500",
            ]
        )
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)

    def test_svg_missing_required_layer_fails(self):
        svg = self.mutated_svg('id="layer-legend"', 'id="layer-legend-x"')
        result = run([VALIDATE_SVG, svg, "--ir", EXAMPLE_IR])
        self.assertNotEqual(result.returncode, 0)

    def test_svg_edge_kind_mismatch_fails(self):
        svg = self.mutated_svg('data-kind="activation"', 'data-kind="inhibition"')
        result = run([VALIDATE_SVG, svg, "--ir", EXAMPLE_IR])
        self.assertNotEqual(result.returncode, 0)
    def entity_use_svg(self, reference, symbol_body=None):
        svg = EXAMPLE_SVG.read_text(encoding="utf-8")
        old = '<rect x="170" y="85" width="45" height="100" rx="10" fill="#fca5a5"/>'
        self.assertIn(old, svg)
        svg = svg.replace(old, f'<use href="{reference}"/>', 1)
        if symbol_body is not None:
            svg = svg.replace(
                "</defs>",
                f'<symbol id="sym-synthetic-entity" viewBox="0 0 45 100">{symbol_body}</symbol></defs>',
                1,
            )
        handle = tempfile.NamedTemporaryFile("w", suffix=".svg", delete=False, encoding="utf-8")
        with handle:
            handle.write(svg)
        self.addCleanup(Path(handle.name).unlink, missing_ok=True)
        return Path(handle.name)

    def test_entity_use_of_local_vector_symbol_passes(self):
        svg = self.entity_use_svg("#sym-synthetic-entity", '<rect x="0" y="0" width="45" height="100"/>')
        result = run([VALIDATE_SVG, svg, "--ir", EXAMPLE_IR])
        self.assertEqual(0, result.returncode, result.stderr or result.stdout)

    def test_entity_use_missing_or_external_reference_fails(self):
        missing = self.entity_use_svg("#sym-missing")
        external = self.entity_use_svg("https://example.com/symbols.svg#sym-synthetic-entity")
        for svg in (missing, external):
            result = run([VALIDATE_SVG, svg, "--ir", EXAMPLE_IR])
            self.assertNotEqual(0, result.returncode)

    def test_entity_use_symbol_without_vector_primitive_fails(self):
        svg = self.entity_use_svg("#sym-synthetic-entity", '<text x="0" y="10">not a shape</text>')
        result = run([VALIDATE_SVG, svg, "--ir", EXAMPLE_IR])
        self.assertNotEqual(0, result.returncode)
        self.assertIn("no vector graphical primitive", result.stderr)


if __name__ == "__main__":
    unittest.main()
