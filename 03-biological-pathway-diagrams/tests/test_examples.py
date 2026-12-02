#!/usr/bin/env python3
"""Read-only compatibility tests for the restored best-scoring 03 baseline."""

from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]


class RestoredExampleTests(unittest.TestCase):
    def run_check(self, script: str, args: list[str]) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(ROOT / "scripts" / script), *args],
            cwd=str(ROOT), text=True, encoding="utf-8", errors="replace",
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
        )

    def test_synthetic_ir_passes_strict_validation(self) -> None:
        completed = self.run_check("validate_ir.py", [str(ROOT / "examples" / "synthetic_minimal.json"), "--strict"])
        self.assertEqual(completed.returncode, 0, completed.stderr)

    def test_synthetic_svg_matches_ir_and_canvas(self) -> None:
        completed = self.run_check("validate_svg.py", [
            str(ROOT / "examples" / "synthetic_minimal.svg"),
            "--ir", str(ROOT / "examples" / "synthetic_minimal.json"),
            "--expect-width", "800", "--expect-height", "500",
        ])
        self.assertEqual(completed.returncode, 0, completed.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
