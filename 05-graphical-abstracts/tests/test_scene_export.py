import contextlib
import copy
import importlib.util
import io
import json
import pathlib
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import export_svg
import render_scene
import validate_svg

HAS_PYMUPDF = importlib.util.find_spec("pymupdf") is not None or importlib.util.find_spec("fitz") is not None
IMAGE_HREF = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="


class SceneAndExportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = pathlib.Path(self.tmp.name)
        self.spec = json.loads((ROOT / "examples" / "synthetic_minimal.json").read_text(encoding="utf-8"))
        self.svg = self.dir / "synthetic.svg"
        render_scene.atomic_write_tree(render_scene.build_svg(self.spec), self.svg)

    def tearDown(self):
        self.tmp.cleanup()

    def test_data_bars_derive_from_source_values(self):
        root = ET.parse(self.svg).getroot()
        elements = {item.get("id"): item for item in root.iter()}
        # the fixture declares range [0, 150] for domain [0, 2], so 1 unit -> 75 px
        self.assertEqual("75", elements["BAR_CONTROL"].get("width"))
        self.assertEqual("150", elements["BAR_TREATED"].get("width"))
        self.assertEqual("1 synthetic-unit", elements["VALUE_CONTROL"].text)
        self.assertEqual("2", elements["VALUE_TREATED"].get("data-value"))

    def test_arrows_have_explicit_vector_heads(self):
        root = ET.parse(self.svg).getroot()
        elements = {item.get("id"): item for item in root.iter()}
        arrow = elements["ARROW_METHOD_1"]
        self.assertEqual("g", validate_svg.local_name(arrow.tag))
        self.assertEqual(1, len([item for item in arrow if validate_svg.local_name(item.tag) == "path"]))

    def test_decorative_background_is_behind_visual_group(self):
        root = ET.parse(self.svg).getroot()
        panel = next(item for item in root.iter() if item.get("id") == "panel-P_RESULT")
        children = list(panel)
        self.assertEqual("BG_RESULT", children[0].get("id"))
        self.assertEqual("visual-V_RESULT", children[1].get("id"))

    def test_inconsistent_data_point_stops_scene_generation(self):
        spec = copy.deepcopy(self.spec)
        spec["data_mappings"][0]["values"][0]["encoded_value"] = 999
        with self.assertRaisesRegex(ValueError, "IR validation failed"):
            render_scene.build_svg(spec)

    def test_nondecorative_primitive_requires_source(self):
        spec = copy.deepcopy(self.spec)
        spec["primitives"].append({"id": "UNSOURCED", "type": "circle", "group": "visual-V_RESULT",
                                   "cx": 10, "cy": 10, "r": 5})
        with self.assertRaisesRegex(ValueError, "requires source_ids"):
            render_scene.build_svg(spec)

    def test_source_image_crop_is_nested_without_stretching(self):
        spec = copy.deepcopy(self.spec)
        spec["primitives"].append({
            "id": "SOURCE_CROP", "type": "image", "group": "visual-V_RESULT",
            "source_ids": ["SYNTH_SOURCE"], "href": IMAGE_HREF,
            "x": 350, "y": 510, "width": 40, "height": 40,
            "natural_width": 2, "natural_height": 2, "crop": [0.5, 0.5, 1, 1],
        })
        crop_svg = self.dir / "crop.svg"
        render_scene.atomic_write_tree(render_scene.build_svg(spec), crop_svg)
        root = ET.parse(crop_svg).getroot()
        elements = {item.get("id"): item for item in root.iter()}
        self.assertEqual("0.5 0.5 1 1", elements["SOURCE_CROP"].get("viewBox"))
        self.assertEqual("xMidYMid meet", elements["SOURCE_CROP_SOURCE"].get("preserveAspectRatio"))
        self.assertEqual(0, validate_svg.main([str(crop_svg)]))

    def test_out_of_bounds_source_crop_is_rejected(self):
        spec = copy.deepcopy(self.spec)
        spec["primitives"].append({
            "id": "SOURCE_CROP", "type": "image", "group": "visual-V_RESULT",
            "source_ids": ["SYNTH_SOURCE"], "href": IMAGE_HREF,
            "x": 350, "y": 510, "width": 40, "height": 40,
            "natural_width": 2, "natural_height": 2, "crop": [1.5, 0, 1, 1],
        })
        with self.assertRaisesRegex(ValueError, "outside the natural image bounds"):
            render_scene.build_svg(spec)

    @unittest.skipUnless(HAS_PYMUPDF, "PyMuPDF renderer is unavailable")
    def test_actual_png_pdf_export_and_pdf_text_readback(self):
        png = self.dir / "synthetic.png"
        pdf = self.dir / "synthetic.pdf"
        checks = self.dir / "export_checks.json"
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = export_svg.main([str(self.svg), "--png", str(png), "--png-size", "1200x675",
                                    "--pdf", str(pdf), "--checks", str(checks), "--work-dir", str(self.dir)])
        self.assertEqual(0, code, stdout.getvalue() + stderr.getvalue())
        self.assertEqual((1200, 675), validate_svg.check_png(png))
        validate_svg.check_pdf(pdf)
        record = json.loads(checks.read_text(encoding="utf-8"))
        self.assertEqual("rendered", record["status"])
        self.assertEqual("pending", record["visual_review"]["png"]["status"])
        try:
            import pymupdf as renderer
        except ImportError:
            import fitz as renderer
        document = renderer.open(pdf)
        self.assertEqual(1, document.page_count)
        page_text = document[0].get_text()
        self.assertIn("Control", page_text)
        self.assertIn("2 synthetic-unit", page_text)
        document.close()
        code = validate_svg.main([str(self.svg), "--ir", str(ROOT / "examples" / "synthetic_minimal.json"),
                                  "--png", str(png), "--pdf", str(pdf), "--png-size", "1200x675",
                                  "--expect-width", "1200", "--expect-height", "675",
                                  "--export-checks", str(checks)])
        self.assertEqual(0, code)

    @unittest.skipUnless(HAS_PYMUPDF, "PyMuPDF renderer is unavailable")
    def test_failed_aspect_export_preserves_last_good_previews(self):
        png = self.dir / "synthetic.png"
        pdf = self.dir / "synthetic.pdf"
        checks = self.dir / "export_checks.json"
        code = export_svg.main([str(self.svg), "--png", str(png), "--png-size", "1200x675",
                                "--pdf", str(pdf), "--checks", str(checks), "--work-dir", str(self.dir)])
        self.assertEqual(0, code)
        old_png, old_pdf = png.read_bytes(), pdf.read_bytes()
        with contextlib.redirect_stderr(io.StringIO()):
            code = export_svg.main([str(self.svg), "--png", str(png), "--png-size", "1000x1000",
                                    "--pdf", str(pdf), "--checks", str(checks), "--work-dir", str(self.dir)])
        self.assertEqual(1, code)
        self.assertEqual(old_png, png.read_bytes())
        self.assertEqual(old_pdf, pdf.read_bytes())
        self.assertEqual("failed", json.loads(checks.read_text(encoding="utf-8"))["status"])


if __name__ == "__main__":
    unittest.main()
