#!/usr/bin/env python3
"""Run page-level visual QA checklists and a substantive narrative quality gate.

Standard library only. Automated checks locate missing evidence/text/notes and common
readability risks; they cannot judge scientific or visual quality. Acceptance therefore
requires a real per-page review record and actual rendered PNGs.
Exit 0: accepted; 1: automated failure, review required, or rejection; 2: setup error.
"""
import argparse
import difflib
import hashlib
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
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
NARRATIVE_CHECKS = ("action_title", "one_primary_claim", "evidence_fit", "audience_relevance",
                    "readable_exhibit", "additive_notes", "limitations")
VISUAL_CHECKS = ("full_page_inspected", "no_text_overflow_or_clipping", "no_placeholder_footer_collision",
                 "fonts_glyphs_legible", "exhibit_labels_units_legible", "image_aspect_crop_correct",
                 "citation_legible", "notes_reviewed")


class QualityInputError(Exception):
    pass


def normalized(text):
    return re.sub(r"\s+", " ", str(text or "")).strip().casefold()


def contains_literal(text, literal):
    """Match exact literal text without accepting a substring of another number."""
    haystack = re.sub(r"\s+", " ", str(text or "")).strip()
    needle = re.sub(r"\s+", " ", str(literal or "")).strip()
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


def load_json(path):
    try:
        with Path(path).open("r", encoding="utf-8-sig") as handle:
            value = json.load(handle)
        if not isinstance(value, dict):
            raise QualityInputError("JSON root must be an object: %s" % path)
        return value
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise QualityInputError("cannot read JSON %s: %s" % (path, exc))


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


def xml_root(data, label):
    try:
        return ET.fromstring(data)
    except ET.ParseError as exc:
        raise QualityInputError("invalid XML in %s: %s" % (label, exc))


def rels_part(source):
    return posixpath.join(posixpath.dirname(source), "_rels", posixpath.basename(source) + ".rels")


def relationships(archive, source):
    part = rels_part(source)
    if part not in archive.namelist():
        return {}
    root = xml_root(archive.read(part), part)
    answer = {}
    for rel in root.findall("pr:Relationship", NS):
        target = rel.get("Target", "")
        if rel.get("TargetMode") == "External":
            resolved = target
        elif target.startswith("/"):
            resolved = posixpath.normpath(target.lstrip("/"))
        else:
            resolved = posixpath.normpath(posixpath.join(posixpath.dirname(source), target))
        answer[rel.get("Id")] = {"type": rel.get("Type", ""), "target": resolved,
                                "external": rel.get("TargetMode") == "External"}
    return answer


def related_part(rels, suffix):
    for rel in rels.values():
        if not rel["external"] and rel["type"].endswith(suffix):
            return rel["target"]
    return None


def pptx_pages(path):
    try:
        with zipfile.ZipFile(str(path), "r") as archive:
            if archive.testzip():
                raise QualityInputError("PPTX has a corrupt ZIP member")
            presentation = "ppt/presentation.xml"
            root = xml_root(archive.read(presentation), presentation)
            rels = relationships(archive, presentation)
            pages = []
            for number, node in enumerate(root.findall("p:sldIdLst/p:sldId", NS), 1):
                rid = node.get("{%s}id" % NS["r"])
                if rid not in rels or not rels[rid]["type"].endswith("/slide"):
                    raise QualityInputError("unresolved presentation slide relationship %s" % rid)
                part = rels[rid]["target"]
                slide_root = xml_root(archive.read(part), part)
                slide_rels = relationships(archive, part)
                notes_part = related_part(slide_rels, "/notesSlide")
                notes_root = xml_root(archive.read(notes_part), notes_part) if notes_part in archive.namelist() else None
                slide_text = "\n".join(node.text or "" for node in slide_root.findall(".//a:t", NS))
                notes_text = "\n".join(node.text or "" for node in notes_root.findall(".//a:t", NS)) \
                    if notes_root is not None else ""
                sizes = []
                for xpath in (".//a:rPr", ".//a:defRPr", ".//a:endParaRPr"):
                    for item in slide_root.findall(xpath, NS):
                        if item.get("sz"):
                            try:
                                sizes.append(int(item.get("sz")) / 100.0)
                            except ValueError:
                                pass
                pictures = []
                for picture in slide_root.findall(".//p:pic", NS):
                    extent = picture.find("p:spPr/a:xfrm/a:ext", NS)
                    if extent is not None:
                        pictures.append([int(extent.get("cx", "0")), int(extent.get("cy", "0"))])
                pages.append({"slide_number": number, "part": part, "slide_text": slide_text,
                              "notes_part": notes_part, "notes_text": notes_text,
                              "explicit_font_sizes_pt": sizes, "pictures_emu": pictures,
                              "table_count": len(slide_root.findall(".//a:tbl", NS)),
                              "shape_count": len(slide_root.findall(".//p:sp", NS)) +
                                             len(slide_root.findall(".//p:graphicFrame", NS)) +
                                             len(pictures)})
            return pages
    except (OSError, zipfile.BadZipFile, KeyError) as exc:
        raise QualityInputError("cannot inspect PPTX %s: %s" % (path, exc))


def inspect_preview(path):
    try:
        with Path(path).open("rb") as handle:
            header = handle.read(24)
        if len(header) < 24 or header[:8] != PNG_SIGNATURE or header[12:16] != b"IHDR":
            return {"present": True, "valid": False, "error": "invalid PNG signature/IHDR"}
        width, height = struct.unpack(">II", header[16:24])
        return {"present": True, "valid": width >= 2 and height >= 2,
                "dimensions": [width, height], "bytes": path.stat().st_size,
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
    except OSError as exc:
        return {"present": True, "valid": False, "error": str(exc)}


def check_action_title(slide, actual_text, errors, warnings):
    title = slide.get("action_title") or slide.get("claim")
    if not isinstance(title, str) or not title.strip():
        errors.append("missing action title/primary claim")
        return
    if normalized(title) not in normalized(actual_text):
        errors.append("planned action title is not visible in the actual PPTX")
    if normalized(title) in ("introduction", "background", "methods", "results", "discussion",
                             "conclusion", "summary", "overview", "研究背景", "研究方法", "结果", "结论"):
        errors.append("topic label is not an action title conveying the slide's claim")
    if len(title) > 180:
        warnings.append("action title exceeds 180 characters; inspect wrapping and density")
    if not isinstance(slide.get("claim"), str) or not slide.get("claim", "").strip():
        errors.append("exactly one string primary claim is required")
    if isinstance(slide.get("primary_claims"), list) and len(slide["primary_claims"]) != 1:
        errors.append("primary_claims, when used, must contain exactly one claim")


def check_evidence(slide, source_ids, actual_text, errors, warnings):
    evidence = slide.get("evidence")
    if not isinstance(evidence, list) or not evidence:
        errors.append("no evidence supports the primary claim")
        return
    for index, entry in enumerate(evidence, 1):
        if not isinstance(entry, dict):
            errors.append("evidence %d is not an object" % index)
            continue
        if entry.get("source_id") not in source_ids:
            errors.append("evidence %d cites an unknown source" % index)
        if entry.get("support") not in ("direct", "bounded_synthesis", "inference", "context"):
            errors.append("evidence %d has invalid support classification" % index)
        for field in ("verbatim", "section", "object", "strength", "limitations", "evidence_kind"):
            if not isinstance(entry.get(field), str) or not entry.get(field, "").strip():
                errors.append("evidence %d lacks %s" % (index, field))
        literals = entry.get("numeric_literals", [])
        if not isinstance(literals, list):
            errors.append("evidence %d numeric_literals must be a list of exact strings" % index)
            continue
        for literal in literals:
            if not isinstance(literal, str) or not literal.strip():
                errors.append("evidence %d numeric literals must be nonempty exact strings" % index)
                continue
            token = literal
            if not contains_literal(entry.get("verbatim", ""), token):
                errors.append("numeric literal %r is absent from its verbatim evidence" % token)
            if not contains_literal(actual_text, token):
                errors.append("numeric literal %r declared as carried to slide is not visible" % token)
        if entry.get("support") == "inference":
            label = normalized(slide.get("uncertainty")) + normalized(actual_text)
            if not any(token in label for token in ("inference", "interpret", "interpretation", "推断", "解释")):
                warnings.append("inference evidence needs an explicit interpretation label visible or in uncertainty")


def check_notes(slide, actual_slide_text, actual_notes, errors):
    notes = slide.get("notes")
    if not isinstance(notes, dict):
        errors.append("speaker notes plan is missing")
        return
    values = []
    for key in ("transition", "emphasis", "backup"):
        value = notes.get(key)
        if not isinstance(value, str) or len(value.strip()) < 3:
            errors.append("notes lack substantive %s" % key)
            continue
        values.append(normalized(value))
        if normalized(value) not in normalized(actual_notes):
            errors.append("actual speaker notes do not contain planned %s" % key)
        if normalized(value) and normalized(value) in normalized(actual_slide_text):
            errors.append("notes %s merely repeats visible slide text" % key)
    if len(set(values)) != len(values):
        errors.append("transition/emphasis/backup notes duplicate one another")
    if not normalized(actual_notes):
        errors.append("actual PPTX speaker notes are empty")
    elif normalized(actual_notes) == normalized(actual_slide_text):
        errors.append("actual notes duplicate the slide")
    elif len(actual_notes) > 40 and normalized(actual_slide_text):
        ratio = difflib.SequenceMatcher(None, normalized(actual_notes), normalized(actual_slide_text)).ratio()
        if ratio > 0.92:
            errors.append("actual notes are non-additive (similarity %.3f)" % ratio)
    limitations = [entry.get("limitations", "") for entry in slide.get("evidence", [])
                   if isinstance(entry, dict) and entry.get("limitations")]
    for limitation in limitations:
        if normalized(limitation) not in normalized(actual_notes):
            errors.append("an evidence limitation is absent from speaker notes")
    visual = slide.get("visual", {})
    visual_limitation = visual.get("limitation") if isinstance(visual, dict) else None
    for value, label in ((slide.get("uncertainty"), "slide uncertainty"),
                         (visual_limitation, "visual limitation")):
        if value and normalized(value) not in normalized(actual_notes):
            errors.append("%s is absent from speaker notes" % label)


def human_page(review, number):
    if not isinstance(review, dict):
        return None
    pages = review.get("slides")
    if not isinstance(pages, list):
        return None
    matches = [item for item in pages if isinstance(item, dict) and item.get("slide_number") == number]
    return matches[0] if len(matches) == 1 else None


def passed(value):
    return value is True or value == "pass"


def evaluate(plan, pages, previews=None, review=None, build_report=None):
    errors, warnings = [], []
    slides = plan.get("slides") if isinstance(plan, dict) else None
    if not isinstance(slides, list) or not slides:
        raise QualityInputError("evidence plan requires a nonempty slides list")
    if len(slides) != len(pages):
        errors.append("plan/PPTX slide count mismatch: %d versus %d" % (len(slides), len(pages)))
    constraints = plan.get("constraints", {})
    if not isinstance(constraints.get("audience"), str) or not constraints.get("audience", "").strip():
        errors.append("fixed audience is missing from constraints")
    duration = constraints.get("duration_minutes")
    times = [item.get("time_seconds") if isinstance(item, dict) else None for item in slides]
    if not isinstance(duration, (int, float)) or isinstance(duration, bool) or duration < 0:
        errors.append("constraints.duration_minutes must be a nonnegative number")
    elif (not all(isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0
                  for value in times)):
        errors.append("every slide requires nonnegative numeric time_seconds")
    elif abs(sum(times) - duration * 60) > 0.01:
        errors.append("slide timing sums to %.3fs, not fixed duration %.3fs" % (sum(times), duration * 60))
    source_ids = {item.get("source_id") for item in plan.get("sources", []) if isinstance(item, dict)}
    build_items = build_report.get("slides", []) if isinstance(build_report, dict) else []
    if not isinstance(build_items, list):
        raise QualityInputError("build report slides must be a list")
    build_slides = {item.get("slide_number"): item for item in build_items if isinstance(item, dict)}
    reports = []
    for index, slide in enumerate(slides, 1):
        page = pages[index - 1] if index <= len(pages) else {"slide_text": "", "notes_text": "",
                                                             "explicit_font_sizes_pt": [], "pictures_emu": []}
        local_errors, local_warnings = [], []
        if not isinstance(slide, dict) or slide.get("slide_number") != index:
            local_errors.append("plan slide numbers must be contiguous and one-based")
            slide = slide if isinstance(slide, dict) else {}
        check_action_title(slide, page["slide_text"], local_errors, local_warnings)
        check_evidence(slide, source_ids, page["slide_text"], local_errors, local_warnings)
        takeaway = slide.get("audience_takeaway")
        if not isinstance(takeaway, str) or len(takeaway.strip()) < 3:
            local_errors.append("audience_takeaway is missing or empty")
        elif normalized(takeaway) in ("this is important", "important results", "for discussion"):
            local_errors.append("audience takeaway is generic rather than relevant to the declared audience")
        if normalized(takeaway) == normalized(slide.get("claim")):
            local_warnings.append("audience takeaway repeats the claim; review whether it states an audience-specific consequence")
        check_notes(slide, page["slide_text"], page["notes_text"], local_errors)
        sizes = page.get("explicit_font_sizes_pt", [])
        if sizes and min(sizes) < 9:
            local_errors.append("explicit font size below 9 pt is not readable for a talk")
        elif sizes and min(sizes) < 11:
            local_warnings.append("explicit text below 11 pt requires page-level legibility review")
        text_characters = len(page.get("slide_text", ""))
        if text_characters > 1400:
            local_warnings.append("slide exceeds 1400 text characters; inspect density and splitting within fixed count")
        elif text_characters > 900:
            local_warnings.append("slide exceeds 900 text characters; inspect information density and legibility")
        if (text_characters > 700 and isinstance(slide.get("time_seconds"), (int, float))
                and not isinstance(slide.get("time_seconds"), bool) and slide.get("time_seconds") < 30):
            local_warnings.append("dense slide has under 30 seconds; verify realistic speech pacing and content priority")
        if any(width <= 0 or height <= 0 for width, height in page.get("pictures_emu", [])):
            local_errors.append("picture has nonpositive extent")
        built = build_slides.get(index, {})
        placement = built.get("visual", {}).get("placement", {}) if built else {}
        if placement and placement.get("source_pixels") and placement.get("placement_emu"):
            px_w, px_h = placement["source_pixels"]
            _, _, emu_w, emu_h = placement["placement_emu"]
            if px_h and emu_h and abs((emu_w / emu_h) / (px_w / px_h) - 1) > 0.01:
                local_errors.append("builder image aspect ratio differs from source pixels by more than 1%")
        preview_path = Path(previews) / ("slide-%03d.png" % index) if previews else None
        preview = inspect_preview(preview_path) if preview_path and preview_path.is_file() else \
            {"present": False, "valid": False}
        if previews and not preview["valid"]:
            local_errors.append("actual valid per-slide PNG is missing: slide-%03d.png" % index)
        visual_checklist = {key: "not_reviewed" for key in VISUAL_CHECKS}
        narrative_review = {key: "not_reviewed" for key in NARRATIVE_CHECKS}
        page_review = human_page(review, index)
        human_errors = []
        if page_review:
            visual = page_review.get("visual", {})
            narrative = page_review.get("narrative", {})
            for key in VISUAL_CHECKS:
                visual_checklist[key] = visual.get(key, "not_reviewed")
                if not passed(visual_checklist[key]):
                    human_errors.append("visual check not passed: %s" % key)
            for key in NARRATIVE_CHECKS:
                narrative_review[key] = narrative.get(key, "not_reviewed")
                if not passed(narrative_review[key]):
                    human_errors.append("narrative check not passed: %s" % key)
            if not preview["valid"]:
                human_errors.append("human visual acceptance lacks a valid actual slide PNG")
        reports.append({
            "slide_number": index, "slide_part": page.get("part"), "notes_part": page.get("notes_part"),
            "action_title": slide.get("action_title") or slide.get("claim"),
            "primary_claim": slide.get("claim"), "audience_takeaway": takeaway,
            "automated": {"status": "fail" if local_errors else "pass",
                          "errors": local_errors, "warnings": local_warnings,
                          "explicit_font_range_pt": [min(sizes), max(sizes)] if sizes else None,
                          "shape_count": page.get("shape_count"), "table_count": page.get("table_count"),
                          "text_characters": text_characters, "planned_seconds": slide.get("time_seconds")},
            "preview": preview, "visual_checklist": visual_checklist,
            "narrative_review": narrative_review, "human_errors": human_errors,
            "review_comment": page_review.get("comment", "") if page_review else ""
        })
        errors.extend("slide %d: %s" % (index, item) for item in local_errors)
        warnings.extend("slide %d: %s" % (index, item) for item in local_warnings)
        errors.extend("slide %d review: %s" % (index, item) for item in human_errors)
    if review:
        if not isinstance(review.get("reviewer"), str) or not review.get("reviewer", "").strip():
            errors.append("review record lacks reviewer identity")
        if not isinstance(review.get("reviewed_at"), str) or not review.get("reviewed_at", "").strip():
            errors.append("review record lacks actual reviewed_at timestamp")
        reviewed_numbers = [item.get("slide_number") for item in review.get("slides", [])
                            if isinstance(item, dict)] if isinstance(review.get("slides"), list) else []
        if sorted(reviewed_numbers) != list(range(1, len(slides) + 1)) or len(set(reviewed_numbers)) != len(reviewed_numbers):
            errors.append("review must cover every slide exactly once")
    if errors:
        status = "rejected" if review else "failed"
    elif review:
        status = "accepted"
    else:
        status = "review_required"
    return {
        "schema_version": "1.0", "status": status,
        "scope": "page-level narrative and visual QA; automated checks alone cannot certify science or design",
        "automated_error_count": len(errors), "warning_count": len(warnings),
        "errors": errors, "warnings": warnings, "slides": reports,
        "acceptance_rule": "accepted requires zero errors, every narrative/visual review check passed, and actual valid PNGs",
        "unresolved_judgments": [] if status == "accepted" else
            ["Scientific fidelity and rendered readability require reviewer judgments; no automated quality score is assigned."]
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", required=True, help="resolved evidence_map.json")
    parser.add_argument("--pptx", required=True)
    parser.add_argument("--preview-dir", help="actual final slide PNGs; required for acceptance")
    parser.add_argument("--review", help="per-page human/agent review JSON")
    parser.add_argument("--build-report", help="optional build_deck report for image aspect checks")
    parser.add_argument("--report", required=True)
    args = parser.parse_args(argv)
    try:
        plan = load_json(args.plan)
        pages = pptx_pages(args.pptx)
        review = load_json(args.review) if args.review else None
        build_report = load_json(args.build_report) if args.build_report else None
        report = evaluate(plan, pages, args.preview_dir, review, build_report)
        atomic_json(args.report, report)
        print(json.dumps({"status": report["status"], "errors": report["errors"],
                          "warnings": report["warnings"], "report": str(Path(args.report).resolve())},
                         ensure_ascii=True, indent=2))
        return 0 if report["status"] == "accepted" else 1
    except QualityInputError as exc:
        report = {"schema_version": "1.0", "status": "setup_error", "errors": [str(exc)],
                  "scope": "no quality approval; input/setup failure"}
        try:
            atomic_json(args.report, report)
        except OSError:
            pass
        print("quality_gate: ERROR: %s" % str(exc).encode("ascii", "backslashreplace").decode("ascii"), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
