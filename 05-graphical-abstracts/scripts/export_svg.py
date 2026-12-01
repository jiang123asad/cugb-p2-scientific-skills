#!/usr/bin/env python3
"""Render final SVG to PNG/PDF with PyMuPDF and hash-bind the export record.

No packages are installed. The renderer must already exist in the runtime. PNG is
rasterized from the generated one-page PDF, so both previews have the same source.
Writes are staged and rolled back on failure; visual review remains explicit.

Example:
  python export_svg.py /app/output/graphical_abstract.svg \
    --png /app/output/graphical_abstract.png --png-size 1200x675 \
    --pdf /app/output/graphical_abstract.pdf \
    --checks /app/output/export_checks.json --work-dir /app/work
"""
import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
import xml.etree.ElementTree as ET

from validate_svg import check_pdf, check_png, parse_size


def sha256_bytes(content):
    return hashlib.sha256(content).hexdigest()


def sha256_file(path):
    with open(path, "rb") as handle:
        return sha256_bytes(handle.read())


def atomic_write_json(path, value):
    destination = os.path.abspath(path)
    parent = os.path.dirname(destination)
    os.makedirs(parent, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=parent,
                                         prefix=".export-checks-", suffix=".tmp", delete=False) as handle:
            temporary = handle.name
            json.dump(value, handle, ensure_ascii=False, indent=2, allow_nan=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, destination)
        temporary = None
    finally:
        if temporary and os.path.exists(temporary):
            os.unlink(temporary)


def import_pymupdf():
    try:
        import pymupdf
        return pymupdf
    except ImportError:
        try:
            import fitz
            return fitz
        except ImportError as exc:
            raise RuntimeError("PyMuPDF is unavailable; retain SVG and report that these previews were not rendered") from exc


def viewbox_dimensions(svg_path):
    root = ET.parse(svg_path).getroot()
    view_box = root.attrib.get("viewBox", "")
    values = [float(item) for item in re.split(r"[\s,]+", view_box.strip()) if item]
    if len(values) != 4 or values[2] <= 0 or values[3] <= 0:
        raise ValueError("SVG requires a valid viewBox before export")
    return values[2], values[3]


def renderer_metadata(module):
    version = getattr(module, "VersionBind", None) or getattr(module, "__version__", None)
    if not version:
        raise RuntimeError("actual PyMuPDF version could not be determined")
    return {
        "name": "PyMuPDF",
        "version": str(version),
        "command": [sys.executable, os.path.abspath(__file__)] + sys.argv[1:],
        "exit_status": 0,
    }


def render(source, png_path, pdf_path, png_size, work_dir, checks_path):
    module = import_pymupdf()
    metadata = renderer_metadata(module)
    svg_hash = sha256_file(source)
    view_width, view_height = viewbox_dimensions(source)
    if png_path and not png_size:
        raise ValueError("--png requires explicit --png-size; no default dimensions are substituted")
    if png_size and abs((png_size[0] / png_size[1]) - (view_width / view_height)) > 1e-9 * max(
            png_size[0] / png_size[1], view_width / view_height):
        raise ValueError("requested PNG dimensions do not match the SVG viewBox aspect ratio")
    os.makedirs(work_dir, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".ga-render-", dir=work_dir) as temporary:
        document = module.open(source)
        if document.page_count != 1:
            raise ValueError("SVG renderer did not produce exactly one page")
        pdf_bytes = document.convert_to_pdf()
        document.close()
        pdf_document = module.open("pdf", pdf_bytes)
        if pdf_document.page_count != 1:
            raise ValueError("generated PDF is not one page")
        staged = {}
        if pdf_path:
            staged_pdf = os.path.join(temporary, "preview.pdf")
            with open(staged_pdf, "wb") as handle:
                handle.write(pdf_bytes)
            check_pdf(staged_pdf)
            staged[pdf_path] = staged_pdf
        dimensions = None
        if png_path:
            page = pdf_document[0]
            scale_x = png_size[0] / page.rect.width
            scale_y = png_size[1] / page.rect.height
            pixmap = page.get_pixmap(matrix=module.Matrix(scale_x, scale_y), alpha=False)
            dimensions = (pixmap.width, pixmap.height)
            if dimensions != png_size:
                raise ValueError("renderer produced %dx%d PNG, expected %dx%d" %
                                 (dimensions + png_size))
            staged_png = os.path.join(temporary, "preview.png")
            pixmap.save(staged_png)
            if check_png(staged_png) != png_size:
                raise ValueError("staged PNG dimensions changed during encoding")
            staged[png_path] = staged_png
        pdf_document.close()
        if sha256_file(source) != svg_hash:
            raise RuntimeError("final SVG changed during rendering; no exports were committed")

        exports = {}
        if png_path:
            exports["png"] = {
                "path": os.path.abspath(png_path), "status": "rendered",
                "width": dimensions[0], "height": dimensions[1],
                "sha256": sha256_file(staged[png_path]),
            }
        if pdf_path:
            exports["pdf"] = {
                "path": os.path.abspath(pdf_path), "status": "rendered",
                "page_count": 1, "sha256": sha256_file(staged[pdf_path]),
            }
        checks = {
            "status": "rendered", "svg_path": os.path.abspath(source),
            "svg_sha256": svg_hash, "renderer": metadata, "exports": exports,
            "visual_review": {
                kind: {"status": "pending", "note": "Inspect the actual delivered preview at final viewing size."}
                for kind in exports
            },
            "limitations": ["Container, dimensions and final-source hashes passed; visual review is still pending."],
        }
        commit(staged, checks_path, checks)


def commit(staged, args_checks, checks):
    backups = {}
    installed = []
    try:
        for destination, temporary in staged.items():
            destination = os.path.abspath(destination)
            backups[destination] = open(destination, "rb").read() if os.path.exists(destination) else None
            os.makedirs(os.path.dirname(destination), exist_ok=True)
            os.replace(temporary, destination)
            installed.append(destination)
        atomic_write_json(os.path.abspath(args_checks), checks)
    except Exception:
        for destination in installed:
            backup = backups[destination]
            if backup is None:
                if os.path.exists(destination):
                    os.unlink(destination)
            else:
                with open(destination, "wb") as handle:
                    handle.write(backup)
        raise


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("svg", help="Final editable SVG; it is never modified")
    parser.add_argument("--png", help="Real PNG preview destination")
    parser.add_argument("--pdf", help="Real one-page PDF destination")
    parser.add_argument("--png-size", type=parse_size, help="Exact required PNG WIDTHxHEIGHT")
    parser.add_argument("--checks", required=True, help="export_checks.json destination")
    parser.add_argument("--work-dir", required=True, help="Writable staging directory such as /app/work")
    parser.add_argument("--renderer", choices=["auto", "pymupdf"], default="auto")
    args = parser.parse_args(argv)
    if not args.png and not args.pdf:
        parser.error("at least one of --png or --pdf is required")
    if args.png_size and not args.png:
        parser.error("--png-size requires --png")
    svg_hash = None
    metadata = {
        "name": "PyMuPDF", "version": "not determined because export failed",
        "command": [sys.executable, os.path.abspath(__file__)] + sys.argv[1:],
        "exit_status": 1,
    }
    try:
        svg_hash = sha256_file(args.svg)
        render(args.svg, args.png, args.pdf, args.png_size, args.work_dir, args.checks)
    except Exception as exc:
        failure = {
            "status": "failed", "svg_path": os.path.abspath(args.svg),
            "svg_sha256": svg_hash, "renderer": metadata,
            "exports": {}, "error": str(exc),
            "limitations": ["Preview export failed; no successful render is claimed. Inspect logs and retain the SVG."],
        }
        try:
            atomic_write_json(args.checks, failure)
        except Exception as write_exc:
            print("EXPORT ERROR: %s; additionally could not write checks: %s" % (exc, write_exc), file=sys.stderr)
            return 1
        print("EXPORT ERROR: %s" % exc, file=sys.stderr)
        return 1
    print("PASS: actual one-page SVG->PDF/PNG render committed; visual review remains pending")
    return 0


if __name__ == "__main__":
    sys.exit(main())
