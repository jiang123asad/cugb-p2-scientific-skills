#!/usr/bin/env python3
"""Verify that export_checks.json binds real previews to the final SVG bytes.

This checks hashes, PNG/PDF containers, renderer success records, optional PNG
pixel_size, and (with --require-visual) explicit visual readback. It neither
renders nor proves scientific correctness. All paths are relative to the
manifest directory; absolute paths and traversal are rejected.
"""
from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

from check_result import AuditError, load_json, resolve_required_artifact
from validate_svg import check_pdf, check_png


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path, help="export_checks.json for the final source/exports")
    parser.add_argument("--require-visual", action="store_true", help="fail unless every export records visual_readback.status=passed")
    args = parser.parse_args(argv)
    errors = []
    try:
        manifest = load_json(args.manifest, "export manifest")
        if not isinstance(manifest, dict):
            raise AuditError("export manifest must be an object")
        root = args.manifest.resolve().parent
        svg_name = manifest.get("svg")
        if not isinstance(svg_name, str):
            raise AuditError("manifest.svg must be a relative path")
        svg = resolve_required_artifact(svg_name, root)
        if not svg.is_file():
            raise AuditError("final SVG does not exist: " + str(svg))
        source_hash = sha256(svg)
        if manifest.get("svg_sha256") != source_hash:
            errors.append("manifest svg_sha256 does not match the current final SVG")
        exports = manifest.get("exports")
        if not isinstance(exports, list) or not exports:
            raise AuditError("manifest.exports must be a nonempty array")
        for index, record in enumerate(exports):
            where = f"exports[{index}]"
            if not isinstance(record, dict):
                errors.append(where + ": must be an object")
                continue
            name = record.get("path")
            if not isinstance(name, str):
                errors.append(where + ": path must be a relative string")
                continue
            try:
                path = resolve_required_artifact(name, root)
                if not path.is_file() or path.stat().st_size == 0:
                    errors.append(where + ": export is missing or empty")
                    continue
                actual_hash = sha256(path)
                if record.get("sha256") != actual_hash:
                    errors.append(where + ": sha256 does not match current export bytes")
                if record.get("source_sha256") != source_hash:
                    errors.append(where + ": export is not bound to the current final SVG hash")
                renderer = record.get("renderer")
                if (not isinstance(renderer, dict) or not isinstance(renderer.get("command"), str)
                        or not renderer["command"].strip() or renderer.get("returncode") != 0
                        or not isinstance(renderer.get("name"), str) or not renderer["name"].strip()):
                    errors.append(where + ": renderer needs actual name, command, and returncode=0")
                fmt = record.get("format")
                if fmt == "png":
                    dimensions = check_png(path)
                    expected = record.get("pixel_size")
                    if expected is not None and (not isinstance(expected, list) or len(expected) != 2
                                                 or list(dimensions) != expected):
                        errors.append(where + f": PNG dimensions {dimensions} do not match pixel_size {expected}")
                elif fmt == "pdf":
                    check_pdf(path)
                else:
                    errors.append(where + ": format must be png or pdf")
                visual = record.get("visual_readback")
                if args.require_visual and (not isinstance(visual, dict) or visual.get("status") != "passed"):
                    errors.append(where + ": actual visual readback is not recorded as passed")
            except (OSError, ValueError) as exc:
                errors.append(where + ": " + str(exc))
    except (AuditError, OSError, ValueError) as exc:
        print("INPUT ERROR: " + str(exc), file=sys.stderr)
        return 2
    for message in errors:
        print("ERROR: " + message, file=sys.stderr)
    if errors:
        print(f"FAIL: {len(errors)} export/source consistency error(s)", file=sys.stderr)
        return 1
    print("PASS: exports and visual-readback records match the final SVG; scientific review remains separate")
    return 0


if __name__ == "__main__":
    sys.exit(main())
