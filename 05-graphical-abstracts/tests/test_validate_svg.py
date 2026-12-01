import contextlib
import copy
import hashlib
import io
import json
import pathlib
import struct
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import render_scene
import validate_svg


def png_chunk(kind, payload):
    return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload) & 0xffffffff)


def make_png(width=2, height=2, trailing=b""):
    row = b"\x00" + bytes((40, 90, 140, 255)) * width
    raw = row * height
    return (b"\x89PNG\r\n\x1a\n"
            + png_chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
            + png_chunk(b"IDAT", zlib.compress(raw)) + png_chunk(b"IEND", b"") + trailing)


def make_pdf(page_count=1):
    kids = " ".join("%d 0 R" % (3 + index * 2) for index in range(page_count))
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        ("<< /Type /Pages /Kids [%s] /Count %d >>" % (kids, page_count)).encode("ascii"),
    ]
    for index in range(page_count):
        page_id = 3 + index * 2
        content_id = page_id + 1
        objects.append(("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 120 60] /Contents %d 0 R >>" % content_id).encode("ascii"))
        objects.append(b"<< /Length 0 >>\nstream\n\nendstream")
    content = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for number, body in enumerate(objects, 1):
        offsets.append(len(content))
        content.extend(("%d 0 obj\n" % number).encode("ascii") + body + b"\nendobj\n")
    xref = len(content)
    content.extend(("xref\n0 %d\n" % (len(objects) + 1)).encode("ascii"))
    content.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        content.extend(("%010d 00000 n \n" % offset).encode("ascii"))
    content.extend(("trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" %
                    (len(objects) + 1, xref)).encode("ascii"))
    return bytes(content)


def file_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class SVGValidationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = pathlib.Path(self.tmp.name)
        self.spec = json.loads((ROOT / "examples" / "synthetic_minimal.json").read_text(encoding="utf-8"))
        self.svg = self.dir / "abstract.svg"
        render_scene.atomic_write_tree(render_scene.build_svg(self.spec), self.svg)

    def tearDown(self):
        self.tmp.cleanup()

    def run_validator(self, *extra):
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = validate_svg.main([str(self.svg)] + list(extra))
        return code, stdout.getvalue() + stderr.getvalue()

    def test_generated_svg_has_editable_text_and_groups(self):
        code, output = self.run_validator("--ir", str(ROOT / "examples" / "synthetic_minimal.json"),
                                          "--expect-width", "1200", "--expect-height", "675")
        self.assertEqual(0, code, output)
        root = ET.parse(self.svg).getroot()
        texts = [item for item in root.iter() if validate_svg.local_name(item.tag) == "text"]
        self.assertGreater(len(texts), 10)

    def test_ir_canvas_aspect_mismatch_is_rejected(self):
        spec = copy.deepcopy(self.spec)
        spec["canvas"]["height"] = 1200
        path = self.dir / "wrong-aspect.json"
        path.write_text(json.dumps(spec), encoding="utf-8")
        code, output = self.run_validator("--ir", str(path))
        self.assertEqual(1, code)
        self.assertIn("aspect ratio differs", output)

    def test_png_trailing_bytes_are_rejected(self):
        path = self.dir / "trailing.png"
        path.write_bytes(make_png(trailing=b"junk"))
        with self.assertRaisesRegex(ValueError, "trailing bytes"):
            validate_svg.check_png(path)

    def test_png_scanline_length_is_checked(self):
        content = (b"\x89PNG\r\n\x1a\n"
                   + png_chunk(b"IHDR", struct.pack(">IIBBBBB", 2, 2, 8, 6, 0, 0, 0))
                   + png_chunk(b"IDAT", zlib.compress(b"\x00\x00")) + png_chunk(b"IEND", b""))
        path = self.dir / "short.png"
        path.write_bytes(content)
        with self.assertRaisesRegex(ValueError, "scanline length"):
            validate_svg.check_png(path)

    def test_valid_png_dimensions_are_returned(self):
        path = self.dir / "valid.png"
        path.write_bytes(make_png(3, 2))
        self.assertEqual((3, 2), validate_svg.check_png(path))

    def test_multipage_pdf_is_rejected(self):
        path = self.dir / "two-pages.pdf"
        path.write_bytes(make_pdf(2))
        with self.assertRaisesRegex(ValueError, "exactly one page"):
            validate_svg.check_pdf(path)

    def test_real_looking_eof_junk_is_not_pdf(self):
        path = self.dir / "fake.pdf"
        path.write_bytes(b"%PDF-1.4\n/Root /Pages\n" + b"x" * 120 + b"%%EOF")
        with self.assertRaisesRegex(ValueError, "startxref"):
            validate_svg.check_pdf(path)

    def test_source_image_stretching_is_rejected(self):
        text = self.svg.read_text(encoding="utf-8")
        href = "data:image/png;base64," + __import__("base64").b64encode(make_png(1, 1)).decode("ascii")
        image = '<image href="%s" width="100" height="50" preserveAspectRatio="none" data-source-ids="SYNTH_SOURCE"/>' % href
        self.svg.write_text(text.replace("</svg>", image + "</svg>"), encoding="utf-8")
        code, output = self.run_validator()
        self.assertEqual(1, code)
        self.assertIn("can distort source geometry", output)

    def test_export_hashes_bind_final_source_and_previews(self):
        png = self.dir / "abstract.png"
        pdf = self.dir / "abstract.pdf"
        png.write_bytes(make_png(2, 1))
        pdf.write_bytes(make_pdf())
        checks = {
            "status": "rendered", "svg_sha256": file_hash(self.svg),
            "renderer": {"name": "unit-test-container", "version": "1", "command": ["test"]},
            "exports": {
                "png": {"status": "rendered", "sha256": file_hash(png), "width": 2, "height": 1},
                "pdf": {"status": "rendered", "sha256": file_hash(pdf), "page_count": 1},
            },
        }
        check_path = self.dir / "checks.json"
        check_path.write_text(json.dumps(checks), encoding="utf-8")
        code, output = self.run_validator("--png", str(png), "--pdf", str(pdf),
                                          "--export-checks", str(check_path))
        self.assertEqual(0, code, output)
        self.svg.write_text(self.svg.read_text(encoding="utf-8") + "\n", encoding="utf-8")
        code, output = self.run_validator("--png", str(png), "--pdf", str(pdf),
                                          "--export-checks", str(check_path))
        self.assertEqual(1, code)
        self.assertIn("re-export stale previews", output)


if __name__ == "__main__":
    unittest.main()
