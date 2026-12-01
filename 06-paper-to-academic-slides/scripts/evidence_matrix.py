#!/usr/bin/env python3
"""Create a slide-level evidence matrix and audit source-to-slide traceability.

The tool checks exact literals, source hashes, PDF page bounds, optional panel/cell/
paragraph locators, visual crops, timing, and text density. PDF text/page extraction is
best-effort: unknown pages, scans, encryption, and parser limits produce explicit
warnings/partial status rather than a fabricated failure or verification. It does not
certify scientific interpretation or rendered visual quality.
Exit 0: no deterministic errors (warnings may yield partial); 1: audit errors; 2: setup.
"""
import argparse
import csv
import hashlib
import importlib
import importlib.util
import json
import os
import posixpath
import re
import struct
import sys
import tempfile
import zipfile
from pathlib import Path
import xml.etree.ElementTree as ET

NS = {
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "pr": "http://schemas.openxmlformats.org/package/2006/relationships",
}
SOURCE_VISUALS = {"source_figure", "source_crop", "source_formula_image"}
SUPPORT = {"direct", "bounded_synthesis", "inference", "context"}


class EvidenceInputError(Exception):
    pass


def load_json(path):
    try:
        with Path(path).open("r", encoding="utf-8-sig") as handle:
            value = json.load(handle)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise EvidenceInputError("cannot read JSON %s: %s" % (path, exc))
    if not isinstance(value, dict):
        raise EvidenceInputError("JSON root must be an object: %s" % path)
    return value


def atomic_json(path, value):
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=destination.name + ".", suffix=".tmp",
                                     dir=str(destination.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(value, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, str(destination))
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def normalized(text):
    return re.sub(r"\s+", " ", str(text or "")).strip()


def contains_literal(text, literal):
    """Whitespace-tolerant exact matching with numeric substring boundaries."""
    haystack = normalized(text)
    needle = normalized(literal)
    if not needle:
        return False
    for match in re.finditer(re.escape(needle), haystack):
        start, end = match.span()
        if needle[0] in "+-.0123456789" and start and (haystack[start - 1].isalnum() or haystack[start - 1] in "._"):
            continue
        if needle[-1].isdigit() and end < len(haystack) and haystack[end] in ".0123456789":
            continue
        return True
    return False


def pptx_slide_texts(path):
    """Read actual slide order and editable text without certifying package lineage."""
    try:
        with zipfile.ZipFile(str(path), "r") as archive:
            if archive.testzip():
                raise EvidenceInputError("PPTX has a corrupt ZIP member")
            presentation = "ppt/presentation.xml"
            root = ET.fromstring(archive.read(presentation))
            rel_root = ET.fromstring(archive.read("ppt/_rels/presentation.xml.rels"))
            rels = {item.get("Id"): item for item in rel_root.findall("pr:Relationship", NS)}
            texts = []
            for node in root.findall("p:sldIdLst/p:sldId", NS):
                rid = node.get("{%s}id" % NS["r"])
                rel = rels.get(rid)
                if rel is None or not rel.get("Type", "").endswith("/slide"):
                    raise EvidenceInputError("unresolved slide relationship %s" % rid)
                target = rel.get("Target", "")
                part = (posixpath.normpath(target.lstrip("/")) if target.startswith("/") else
                        posixpath.normpath(posixpath.join("ppt", target)))
                slide = ET.fromstring(archive.read(part))
                texts.append(" ".join(item.text or "" for item in slide.findall(".//a:t", NS)))
            return texts
    except EvidenceInputError:
        raise
    except (OSError, zipfile.BadZipFile, KeyError, ET.ParseError, ValueError) as exc:
        raise EvidenceInputError("cannot inspect PPTX %s: %s" % (path, exc))


def extract_pdf(path):
    """Return page/text data or explicit unknowns; never infer an unknown page count."""
    errors = []
    for module_name in ("pypdf", "pymupdf"):
        try:
            if importlib.util.find_spec(module_name) is None:
                continue
            module = importlib.import_module(module_name)
            if module_name == "pypdf":
                reader = module.PdfReader(str(path))
                if reader.is_encrypted:
                    errors.append("pypdf: encrypted PDF requires a legitimately supplied password")
                    continue
                texts = [(page.extract_text() or "") for page in reader.pages]
                try:
                    labels = [str(item) for item in reader.page_labels]
                except Exception:
                    labels = []
                parser = "pypdf " + str(getattr(module, "__version__", "unknown"))
            else:
                document = module.open(str(path))
                if getattr(document, "needs_pass", False):
                    document.close()
                    errors.append("pymupdf: encrypted PDF requires a legitimately supplied password")
                    continue
                texts = [page.get_text() or "" for page in document]
                labels = []
                try:
                    labels = [str(page.get_label()) for page in document]
                except Exception:
                    pass
                count = document.page_count
                document.close()
                parser = "pymupdf " + str(getattr(module, "VersionBind", getattr(module, "__version__", "unknown")))
                return {"page_count": count, "texts": texts, "printed_labels": labels,
                        "parser": parser, "warnings": []}
            return {"page_count": len(texts), "texts": texts, "printed_labels": labels,
                    "parser": parser,
                    "warnings": ["PDF page(s) have no extractable text; visual/OCR review is required."] if any(not item.strip() for item in texts) else []}
        except Exception as exc:
            errors.append("%s: %s" % (module_name, exc))
    detail = "; ".join(errors) if errors else "no compatible PDF parser is importable"
    return {"page_count": None, "texts": None, "printed_labels": [], "parser": None,
            "warnings": ["PDF page/text mapping is unknown (%s); affected evidence is partial, not automatically invalid." % detail]}


def inspect_source(source, verify_text):
    path = Path(str(source.get("path", "")))
    record = {"source_id": source.get("source_id"), "path": str(path),
              "declared_sha256": source.get("sha256"), "declared_bytes": source.get("bytes"),
              "actual_sha256": None, "actual_bytes": None, "hash_match": None, "bytes_match": None,
              "page_count": None, "texts": None, "printed_labels": [], "parser": None,
              "is_pdf": path.suffix.casefold() == ".pdf", "warnings": []}
    if not path.is_file():
        record["warnings"].append("source file is missing")
        return record
    with path.open("rb") as handle:
        if handle.read(5) == b"%PDF-":
            record["is_pdf"] = True
    record["actual_sha256"] = sha256_file(path)
    record["actual_bytes"] = path.stat().st_size
    record["hash_match"] = record["actual_sha256"] == source.get("sha256")
    record["bytes_match"] = record["actual_bytes"] == source.get("bytes")
    if verify_text and record["is_pdf"]:
        record.update(extract_pdf(path))
    return record


def image_size(path):
    """Read PNG dimensions directly; use Pillow for other formats when available."""
    try:
        with Path(path).open("rb") as handle:
            header = handle.read(24)
        if len(header) >= 24 and header[:8] == b"\x89PNG\r\n\x1a\n" and header[12:16] == b"IHDR":
            return list(struct.unpack(">II", header[16:24])), "PNG IHDR"
    except OSError:
        raise
    if importlib.util.find_spec("PIL") is not None:
        image = importlib.import_module("PIL.Image")
        with image.open(str(path)) as source:
            return list(source.size), "Pillow"
    return None, "unavailable: non-PNG image dimensions require Pillow"


def valid_crop(crop):
    if crop in (None, "", []):
        return True
    values = ([crop.get(key) for key in ("left", "top", "right", "bottom")]
              if isinstance(crop, dict) else crop)
    return (isinstance(values, list) and len(values) == 4 and
            all(isinstance(item, int) and not isinstance(item, bool) for item in values) and
            0 <= values[0] < values[2] and 0 <= values[1] < values[3])


def audit(plan_path, pptx_path, build_report_path=None, verify_source_text=True):
    plan = load_json(plan_path)
    slide_texts = pptx_slide_texts(pptx_path)
    build_report = load_json(build_report_path) if build_report_path else {}
    build_items = build_report.get("slides", [])
    if not isinstance(build_items, list):
        raise EvidenceInputError("build report slides must be a list")
    build_slides = {item.get("slide_number"): item for item in build_items if isinstance(item, dict)}
    errors, warnings = [], []
    sources = plan.get("sources", [])
    slides = plan.get("slides", [])
    if not isinstance(sources, list) or not sources:
        errors.append("plan requires a nonempty sources list")
        sources = []
    if not isinstance(slides, list) or not slides:
        errors.append("plan requires a nonempty slides list")
        slides = []
    if len(slides) != len(slide_texts):
        errors.append("plan/PPTX slide count mismatch: %d versus %d" % (len(slides), len(slide_texts)))
    source_records = {}
    source_reports = []
    for source in sources:
        if not isinstance(source, dict) or not source.get("source_id"):
            errors.append("source record lacks source_id")
            continue
        sid = source["source_id"]
        if sid in source_records:
            errors.append("duplicate source_id %s" % sid)
            continue
        try:
            inspected = inspect_source(source, verify_source_text)
        except OSError as exc:
            inspected = {"source_id": sid, "path": source.get("path"), "page_count": None,
                         "texts": None, "printed_labels": [], "warnings": [str(exc)]}
        source_records[sid] = inspected
        if inspected.get("hash_match") is False:
            errors.append("source %s SHA-256 differs from the evidence plan" % sid)
        if inspected.get("bytes_match") is False:
            errors.append("source %s byte size differs from the evidence plan" % sid)
        if inspected.get("actual_sha256") is None:
            errors.append("source %s cannot be read: %s" % (sid, "; ".join(inspected["warnings"])))
        for warning in inspected.get("warnings", []):
            if inspected.get("actual_sha256") is not None or "missing" not in warning:
                warnings.append("source %s: %s" % (sid, warning))
        public = {key: value for key, value in inspected.items() if key != "texts"}
        source_reports.append(public)
    if not verify_source_text:
        warnings.append("Source-text verification was disabled; source-to-slide verification is partial.")

    rows, visual_rows, slide_summaries = [], [], []
    times = []
    for index in range(1, len(slides) + 1):
        slide = slides[index - 1]
        if not isinstance(slide, dict):
            errors.append("slide %d is not an object" % index)
            continue
        actual_text = slide_texts[index - 1] if index <= len(slide_texts) else ""
        if slide.get("slide_number") != index:
            errors.append("slide numbers must be contiguous and one-based at %d" % index)
        times.append(slide.get("time_seconds"))
        evidence = slide.get("evidence")
        if not isinstance(evidence, list) or not evidence:
            errors.append("slide %d has no evidence entries" % index)
            evidence = []
        slide_literal_checks = 0
        for eindex, entry in enumerate(evidence, 1):
            if not isinstance(entry, dict):
                errors.append("slide %d evidence %d is not an object" % (index, eindex))
                continue
            sid = entry.get("source_id")
            source = source_records.get(sid)
            if source is None:
                errors.append("slide %d evidence %d cites unknown source %r" % (index, eindex, sid))
            if entry.get("support") not in SUPPORT:
                errors.append("slide %d evidence %d has invalid support" % (index, eindex))
            page = entry.get("pdf_page")
            if not isinstance(page, int) or isinstance(page, bool) or page < 1:
                errors.append("slide %d evidence %d requires one-based pdf_page" % (index, eindex))
                page = None
            for key in ("panel", "table_cell", "paragraph"):
                if key in entry and (not isinstance(entry[key], str) or not entry[key].strip()):
                    errors.append("slide %d evidence %d %s must be a nonempty source locator string" % (index, eindex, key))
            page_text = None
            printed_label = None
            text_status = "not_applicable"
            if source is not None and source.get("texts") is not None:
                count = source.get("page_count")
                if page is not None and count is not None and page > count:
                    errors.append("slide %d evidence %d PDF page %d exceeds source page count %d" %
                                  (index, eindex, page, count))
                elif page is not None:
                    page_text = source["texts"][page - 1]
                    labels = source.get("printed_labels", [])
                    printed_label = labels[page - 1] if page <= len(labels) else None
                    if (entry.get("printed_page") and printed_label
                            and normalized(entry["printed_page"]) != normalized(printed_label)):
                        warnings.append("slide %d evidence %d printed_page %r differs from PDF label %r; inspect page-label convention" %
                                        (index, eindex, entry["printed_page"], printed_label))
                    if not page_text.strip():
                        text_status = "unavailable"
                    else:
                        verbatim_match = normalized(entry.get("verbatim")) in normalized(page_text)
                        text_status = "verified" if verbatim_match else "mismatch"
                        if not verbatim_match:
                            warnings.append("slide %d evidence %d verbatim span was not found on PDF page %s; inspect extraction/mapping" %
                                            (index, eindex, page))
            elif source is not None and source.get("is_pdf"):
                text_status = "unknown"
                count = source.get("page_count")
                if page is not None and count is not None and page > count:
                    errors.append("slide %d evidence %d PDF page %d exceeds source page count %d" %
                                  (index, eindex, page, count))
            literals = entry.get("numeric_literals", [])
            literal_results = []
            if not isinstance(literals, list):
                errors.append("slide %d evidence %d numeric_literals must be a list" % (index, eindex))
                literals = []
            for literal in literals:
                if not isinstance(literal, str) or not literal.strip():
                    errors.append("slide %d evidence %d numeric literal must be a nonempty exact string" % (index, eindex))
                    continue
                slide_literal_checks += 1
                in_verbatim = contains_literal(entry.get("verbatim"), literal)
                on_slide = contains_literal(actual_text, literal)
                in_source = contains_literal(page_text, literal) if page_text and page_text.strip() else None
                if not in_verbatim:
                    errors.append("slide %d numeric literal %r is absent from verbatim evidence" % (index, literal))
                if not on_slide:
                    errors.append("slide %d numeric literal %r is not visible in the PPTX" % (index, literal))
                if in_source is False:
                    warnings.append("slide %d numeric literal %r was not found in extracted page text; verify PDF mapping visually" %
                                    (index, literal))
                literal_results.append({"literal": literal, "in_verbatim": in_verbatim,
                                        "on_slide": on_slide, "in_extracted_source": in_source})
            rows.append({"slide_number": index, "slide_id": slide.get("slide_id"), "role": slide.get("role"),
                         "claim": slide.get("claim"), "time_seconds": slide.get("time_seconds"),
                         "evidence_index": eindex, "source_id": sid, "support": entry.get("support"),
                         "pdf_page": page, "printed_page": entry.get("printed_page"),
                         "observed_printed_label": printed_label, "section": entry.get("section"),
                         "object": entry.get("object"), "panel": entry.get("panel"),
                         "table_cell": entry.get("table_cell"), "paragraph": entry.get("paragraph"),
                         "verbatim": entry.get("verbatim"), "evidence_kind": entry.get("evidence_kind"),
                         "strength": entry.get("strength"), "limitations": entry.get("limitations"),
                         "numeric_literals": literal_results, "source_text_status": text_status})
        visual = slide.get("visual", {"kind": "none"})
        if not isinstance(visual, dict):
            errors.append("slide %d visual must be an object" % index)
            visual = {}
        kind = visual.get("kind", "none")
        visual_row = {"slide_number": index, "kind": kind, "source_id": visual.get("source_id"),
                      "object": visual.get("object"), "asset_path": visual.get("asset_path"),
                      "declared_asset_sha256": visual.get("asset_sha256"), "actual_asset_sha256": None,
                      "crop": visual.get("crop"), "image_size": None, "crop_valid": None,
                      "aspect_ratio_preserved": None}
        if kind in SOURCE_VISUALS:
            if visual.get("source_id") not in source_records:
                errors.append("slide %d visual cites unknown source %r" % (index, visual.get("source_id")))
            asset = Path(str(visual.get("asset_path", "")))
            if not asset.is_file():
                errors.append("slide %d visual asset is missing: %s" % (index, asset))
            else:
                visual_row["actual_asset_sha256"] = sha256_file(asset)
                if visual.get("asset_sha256") != visual_row["actual_asset_sha256"]:
                    if visual.get("asset_sha256"):
                        errors.append("slide %d visual asset SHA-256 differs from plan" % index)
                    else:
                        warnings.append("slide %d visual has no declared asset_sha256; actual hash recorded but identity was not pre-bound" % index)
                try:
                    size, size_method = image_size(asset)
                    visual_row["image_size"] = size
                    visual_row["image_size_method"] = size_method
                    if size is None:
                        warnings.append("slide %d image dimensions are unknown; crop bounds require visual review" % index)
                except Exception as exc:
                    warnings.append("slide %d image dimensions could not be read: %s" % (index, exc))
                crop = visual.get("crop")
                visual_row["crop_valid"] = valid_crop(crop)
                if not visual_row["crop_valid"]:
                    errors.append("slide %d crop must be integer [left, top, right, bottom] with positive area" % index)
                elif crop not in (None, "", []) and visual_row.get("image_size"):
                    values = ([crop.get(key) for key in ("left", "top", "right", "bottom")]
                              if isinstance(crop, dict) else crop)
                    width, height = visual_row["image_size"]
                    if values[2] > width or values[3] > height:
                        errors.append("slide %d crop exceeds source image bounds" % index)
            if visual.get("editable") is True:
                errors.append("slide %d raster source visual is incorrectly marked editable" % index)
            built = build_slides.get(index, {})
            placement = built.get("visual", {}).get("placement", {}) if isinstance(built, dict) else {}
            if placement.get("source_pixels") and placement.get("placement_emu"):
                px_w, px_h = placement["source_pixels"]
                _, _, emu_w, emu_h = placement["placement_emu"]
                if px_h and emu_h:
                    ratio_ok = abs((emu_w / emu_h) / (px_w / px_h) - 1) <= 0.01
                    visual_row["aspect_ratio_preserved"] = ratio_ok
                    if not ratio_ok:
                        errors.append("slide %d source image aspect ratio differs by more than 1%%" % index)
        visual_rows.append(visual_row)
        characters = len(actual_text)
        if characters > 900:
            warnings.append("slide %d has %d text characters; inspect density and splitting within the fixed count" % (index, characters))
        seconds = slide.get("time_seconds")
        if (characters > 700 and isinstance(seconds, (int, float)) and not isinstance(seconds, bool)
                and seconds < 30):
            warnings.append("slide %d combines dense text with under 30 seconds; speech pacing is unrealistic without review" % index)
        slide_summaries.append({"slide_number": index, "claim": slide.get("claim"),
                                "evidence_count": len(evidence), "numeric_literal_checks": slide_literal_checks,
                                "text_characters": characters, "time_seconds": seconds})
    constraints = plan.get("constraints", {})
    if isinstance(constraints, dict):
        expected = constraints.get("slide_count")
        if expected is not None and expected != len(slide_texts):
            errors.append("constraints.slide_count %r differs from PPTX slide count %d" % (expected, len(slide_texts)))
        duration = constraints.get("duration_minutes")
        if isinstance(duration, (int, float)) and not isinstance(duration, bool):
            if not all(isinstance(item, (int, float)) and not isinstance(item, bool) and item >= 0 for item in times):
                errors.append("every slide requires nonnegative numeric time_seconds")
            elif abs(sum(times) - duration * 60) > 0.01:
                errors.append("slide timing sums to %.3fs, not fixed duration %.3fs" % (sum(times), duration * 60))
    else:
        errors.append("constraints must be an object")
    source_text_partial = any(row["source_text_status"] in ("unknown", "unavailable", "mismatch") for row in rows)
    status = "error" if errors else ("partial" if warnings or source_text_partial or not verify_source_text else "pass")
    return {"schema_version": "1.0", "status": status,
            "scope": "deterministic evidence mechanics plus best-effort source text; not scientific or visual certification",
            "summary": {"slides": len(slide_summaries), "evidence_rows": len(rows),
                        "numeric_literal_checks": sum(item["numeric_literal_checks"] for item in slide_summaries),
                        "visuals": len(visual_rows), "errors": len(errors), "warnings": len(warnings)},
            "errors": errors, "warnings": warnings, "sources": source_reports,
            "slides": slide_summaries, "evidence_rows": rows, "visual_rows": visual_rows,
            "unresolved_review": ["Verify scientific claim strength, panel/cell semantics, and rendered readability against the original source."]}


def write_csv(path, rows):
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    fields = ["slide_number", "slide_id", "role", "claim", "time_seconds", "evidence_index",
              "source_id", "support", "pdf_page", "printed_page", "observed_printed_label",
              "section", "object", "panel", "table_cell", "paragraph", "evidence_kind",
              "strength", "limitations", "verbatim", "source_text_status", "numeric_literals"]
    with destination.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            value = dict(row)
            value["numeric_literals"] = json.dumps(value.get("numeric_literals", []), ensure_ascii=False)
            writer.writerow(value)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", required=True, help="resolved evidence_map.json")
    parser.add_argument("--pptx", required=True)
    parser.add_argument("--build-report", help="optional builder report for crop/aspect provenance")
    parser.add_argument("--output", required=True, help="full evidence audit JSON")
    parser.add_argument("--csv", help="optional page/evidence matrix CSV")
    parser.add_argument("--no-source-text", action="store_true",
                        help="skip PDF text extraction and explicitly return partial verification")
    args = parser.parse_args(argv)
    try:
        report = audit(args.plan, args.pptx, args.build_report, not args.no_source_text)
        atomic_json(args.output, report)
        if args.csv:
            write_csv(args.csv, report["evidence_rows"])
        print(json.dumps({"status": report["status"], "summary": report["summary"],
                          "errors": report["errors"], "warnings": report["warnings"],
                          "output": str(Path(args.output).resolve()),
                          "csv": str(Path(args.csv).resolve()) if args.csv else None},
                         ensure_ascii=True, indent=2))
        return 1 if report["errors"] else 0
    except (EvidenceInputError, OSError, ValueError) as exc:
        print("evidence_matrix: ERROR: %s" % str(exc).encode("ascii", "backslashreplace").decode("ascii"), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
