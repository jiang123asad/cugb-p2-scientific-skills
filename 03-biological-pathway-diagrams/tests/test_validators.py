#!/usr/bin/env python3
"""SYNTHETIC regression tests only; no official biological case, result, or score."""
from __future__ import annotations

import copy
import importlib.util
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest import mock
import xml.etree.ElementTree as ET
import zlib

SKILL_DIR = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = SKILL_DIR / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))
try:
    SPEC = importlib.util.spec_from_file_location("pathway_validate_svg", SCRIPTS_DIR / "validate_svg.py")
    validator = importlib.util.module_from_spec(SPEC)
    assert SPEC.loader is not None
    SPEC.loader.exec_module(validator)
finally:
    sys.path.pop(0)


def png_chunk(kind, payload):
    return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF)


def synthetic_png():
    """Real 2x1 RGB PNG made only from synthetic bytes."""
    raw = b"\x00" + b"\x30\x60\x90" * 2
    return b"\x89PNG\r\n\x1a\n" + png_chunk(b"IHDR", struct.pack(">IIBBBBB", 2, 1, 8, 2, 0, 0, 0)) + png_chunk(b"IDAT", zlib.compress(raw)) + png_chunk(b"IEND", b"")


class PathwaySvgTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="synthetic-pathway-test-")
        self.root_dir = Path(self.temp.name)
        self.ir = json.loads((SKILL_DIR / "examples" / "synthetic_minimal.json").read_text(encoding="utf-8"))
        self.svg = (SKILL_DIR / "examples" / "synthetic_minimal.svg").read_bytes()

    def tearDown(self):
        self.temp.cleanup()

    def document_errors(self, svg=None, ir=None):
        root = ET.fromstring(svg if svg is not None else self.svg)
        errors = []
        validator.validate_svg_document(root, ir or self.ir, [], "800", "500", errors)
        return errors

    def test_synthetic_example_and_activation_semantics_remain_valid(self):
        self.assertEqual([], validator.validate_document(self.ir, strict=True))
        self.assertEqual([], self.document_errors())
        root = ET.fromstring(self.svg)
        marker = next(node for node in root.iter() if node.get("id") == "marker-activation")
        self.assertEqual("arrow", marker.get("data-marker-shape"))

    def test_synthetic_bidirectional_activation_and_inhibition_are_rejected(self):
        root = ET.fromstring(self.svg)
        edge = next(node for node in root.iter() if node.get("id") == "edge-activation-a-b")
        line = next(node for node in edge.iter() if validator.local_name(node.tag) == "path")
        line.set("marker-start", "url(#marker-activation)")
        errors = self.document_errors(ET.tostring(root))
        self.assertTrue(any("bidirectional appearance" in error for error in errors), errors)

        inhibition_ir = copy.deepcopy(self.ir)
        inhibition_ir["edges"][0]["kind"] = "inhibition"
        root = ET.fromstring(self.svg)
        edge = next(node for node in root.iter() if node.get("id") == "edge-activation-a-b")
        edge.set("data-kind", "inhibition")
        marker = next(node for node in root.iter() if node.get("id") == "marker-activation")
        marker.set("data-marker-shape", "bar")
        line = next(node for node in edge.iter() if validator.local_name(node.tag) == "path")
        line.set("marker-start", "url(#marker-activation)")
        errors = self.document_errors(ET.tostring(root), inhibition_ir)
        self.assertTrue(any("bidirectional appearance" in error for error in errors), errors)

    def test_synthetic_inhibition_correct_bar_and_wrong_arrow(self):
        inhibition_ir = copy.deepcopy(self.ir)
        inhibition_ir["edges"][0]["kind"] = "inhibition"
        root = ET.fromstring(self.svg)
        edge = next(node for node in root.iter() if node.get("id") == "edge-activation-a-b")
        edge.set("data-kind", "inhibition")
        marker = next(node for node in root.iter() if node.get("id") == "marker-activation")
        marker.set("data-marker-shape", "bar")
        self.assertEqual([], self.document_errors(ET.tostring(root), inhibition_ir))
        marker.set("data-marker-shape", "arrow")
        errors = self.document_errors(ET.tostring(root), inhibition_ir)
        self.assertTrue(any("data-marker-shape='bar'" in error for error in errors), errors)

    def test_synthetic_png_verify_reopen_load_forge_and_limit(self):
        path = self.root_dir / "synthetic.png"
        path.write_bytes(synthetic_png())
        events = []
        class FakeImage:
            size = (2, 1)
            fail = False
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def verify(self): events.append("verify")
            def load(self):
                events.append("load")
                if self.fail: raise OSError("synthetic forged decode")
        class FakeModule:
            @staticmethod
            def open(stream):
                events.append("open")
                return FakeImage()
        original_import = validator.importlib.import_module
        with mock.patch.object(validator.importlib, "import_module", side_effect=lambda name: FakeModule if name == "PIL.Image" else original_import(name)):
            self.assertEqual([], validator.validate_png(path, (2, 1), []))
        self.assertEqual(["open", "verify", "open", "load"], events)
        FakeImage.fail = True
        with mock.patch.object(validator.importlib, "import_module", side_effect=lambda name: FakeModule if name == "PIL.Image" else original_import(name)):
            errors = validator.validate_png(path, (2, 1), [])
        self.assertTrue(any("forged decode" in error for error in errors), errors)
        def missing(name):
            if name == "PIL.Image": raise ImportError("synthetic missing Pillow")
            return original_import(name)
        warnings = []
        with mock.patch.object(validator.importlib, "import_module", side_effect=missing):
            self.assertEqual([], validator.validate_png(path, (2, 1), warnings))
        self.assertTrue(any("not performed" in warning for warning in warnings))


if __name__ == "__main__":
    unittest.main(verbosity=2)
