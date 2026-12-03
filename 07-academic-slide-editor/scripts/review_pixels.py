#!/usr/bin/env python3
"""Compare before/after PowerPoint exports without confusing page order or edit scope."""
import argparse
import hashlib
import json
from pathlib import Path


def compare(before, after, expected, dpi=108, windows=None):
    import pymupdf
    from PIL import Image, ImageChops

    expected = set(expected)
    windows = windows or {}
    pages, errors = [], []
    with pymupdf.open(before) as original, pymupdf.open(after) as revised:
        count = len(original)
        if len(revised) != count or not count or expected - set(range(1, count + 1)):
            raise ValueError("mismatched page counts or invalid allowed page numbers")
        for index in range(count):
            number = index + 1
            left = original[index].get_pixmap(dpi=dpi, colorspace=pymupdf.csRGB, alpha=False)
            right = revised[index].get_pixmap(dpi=dpi, colorspace=pymupdf.csRGB, alpha=False)
            size = left.width, left.height
            permitted = number in expected
            changed_box = None
            channels = []
            if size != (right.width, right.height):
                errors.append(f"page {number} dimensions changed")
            else:
                diff = ImageChops.difference(Image.frombytes("RGB", size, left.samples),
                                             Image.frombytes("RGB", size, right.samples))
                changed_box = diff.getbbox()
                channels = diff.getextrema()
                if changed_box and not permitted:
                    errors.append(f"page {number} changed outside the allowed visible scope")
                if changed_box and number in windows:
                    x0, y0, x1, y1 = windows[number]
                    w, h = size
                    if not (x0*w <= changed_box[0] and y0*h <= changed_box[1] and
                            x1*w >= changed_box[2] and y1*h >= changed_box[3]):
                        errors.append(f"page {number} changed outside the intended edit rectangle")
            pages.append({"page": number, "visible_change_allowed": permitted, "size_px": size,
                          "change_bbox_px": changed_box, "channel_ranges": channels})
    return {"status": "fail" if errors else "pass", "errors": errors, "pages": pages, "dpi": dpi,
            "before_pdf_sha256": hashlib.sha256(before.read_bytes()).hexdigest(),
            "after_pdf_sha256": hashlib.sha256(after.read_bytes()).hexdigest(),
            "limit": "Use one exporter for both decks; notes-only edits may have identical slide pixels. Check package diff and visually inspect edited pages."}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--before", type=Path, required=True)
    p.add_argument("--after", type=Path, required=True)
    p.add_argument("--allow", type=int, nargs="*", default=[])
    p.add_argument("--report", type=Path, required=True)
    p.add_argument("--window", action="append", default=[], nargs=5,
                   metavar=("PAGE", "X0", "Y0", "X1", "Y1"))
    a = p.parse_args()
    if a.report.resolve() in {a.before.resolve(), a.after.resolve()}:
        p.error("report must not replace a PDF")
    try:
        windows = {}
        for raw_number, *coordinates in a.window:
            number = int(raw_number)
            x0, y0, x1, y1 = map(float, coordinates)
            if number not in a.allow or number in windows or not (0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1):
                raise ValueError("window requires one allowed page and a normalized x0 y0 x1 y1 rectangle")
            windows[number] = (x0, y0, x1, y1)
        report = compare(a.before, a.after, a.allow, windows=windows)
    except (ImportError, OSError, RuntimeError, ValueError) as exc:
        report = {"status": "unavailable", "errors": [str(exc)]}
    a.report.parent.mkdir(parents=True, exist_ok=True)
    a.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return int(report["status"] != "pass")


if __name__ == "__main__":
    raise SystemExit(main())
