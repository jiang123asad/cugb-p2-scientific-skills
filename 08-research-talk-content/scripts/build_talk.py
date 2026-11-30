#!/usr/bin/env python3
"""Deterministically build an editable research talk from source-bound JSON.

This helper creates native PowerPoint text/picture objects and real notes parts.
It never invents scientific content and never claims PDF/PNG export. Use
render_talk.py for export and page-level review. Python 3 + python-pptx are
required for building; all planning/validation errors are reported honestly.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import zipfile
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

try:
    from pptx import Presentation
    import pptx
    from pptx.enum.shapes import PP_PLACEHOLDER
    from pptx.util import Inches, Pt
    from PIL import Image
except ImportError as exc:  # audited separately; building must fail clearly
    Presentation = None
    PPTX_IMPORT_ERROR = exc
else:
    PPTX_IMPORT_ERROR = None

GENERIC_TITLES = {
    "abstract", "introduction", "background", "methods", "method", "materials and methods",
    "results", "discussion", "conclusion", "conclusions", "summary", "overview", "outline",
    "literature review", "related work", "experiments", "experiment", "analysis",
}
ANSWERABILITY = {"answerable", "partially_answerable", "not_answerable"}
STRENGTHS = {"direct", "supported", "inferred", "speculative"}


class BuildError(Exception):
    """The plan, evidence, template, or environment cannot support a build."""


def read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise BuildError(f"cannot read JSON {path}: {exc}") from exc


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def decimal_seconds(value: Any) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise InvalidOperation
    return Decimal(str(value))


def clean_action_title(slide: dict[str, Any]) -> str:
    value = slide.get("action_title", slide.get("claim", slide.get("title", "")))
    return re.sub(r"\s+", " ", str(value or "")).strip()


def source_key(item: dict[str, Any]) -> tuple[str, str]:
    return (str(item.get("source_id", "")).strip(), re.sub(r"\s+", " ", str(item.get("locator", ""))).strip())


def validate_qa(qa: Any, ledger: dict[str, dict[str, Any]]) -> list[str]:
    errors: list[str] = []
    if not isinstance(qa, dict):
        return ["qa.json must be an object"]
    questions = qa.get("questions")
    backups = qa.get("backup_slides")
    if not isinstance(questions, list) or not questions:
        errors.append("qa.questions must be a nonempty array")
        questions = questions if isinstance(questions, list) else []
    if not isinstance(backups, list) or not backups:
        errors.append("qa.backup_slides must be a nonempty array")
        backups = backups if isinstance(backups, list) else []
    backup_map: dict[str, dict[str, Any]] = {}
    ledger_keys = {source_key(entry) for entry in ledger.values()}
    for i, backup in enumerate(backups):
        label = f"qa.backup_slides[{i}]"
        if not isinstance(backup, dict):
            errors.append(f"{label} must be an object")
            continue
        bid = backup.get("id")
        if not isinstance(bid, str) or not bid.strip():
            errors.append(f"{label}.id is required")
            continue
        if bid in backup_map:
            errors.append(f"duplicate backup ID {bid}")
        backup_map[bid] = backup
        for field in ("claim", "speaker_notes", "uncertainty"):
            if not isinstance(backup.get(field), str) or not backup[field].strip():
                errors.append(f"{label}.{field} is required")
        sources = backup.get("sources")
        if not isinstance(sources, list) or not sources:
            errors.append(f"{label}.sources must be nonempty")
            continue
        for binding in sources:
            if not isinstance(binding, dict) or source_key(binding) not in ledger_keys:
                errors.append(f"{label} contains a source/locator absent from evidence ledger")
    for i, question in enumerate(questions):
        label = f"qa.questions[{i}]"
        if not isinstance(question, dict):
            errors.append(f"{label} must be an object")
            continue
        for field in ("id", "question", "challenge_type", "uncertainty"):
            if not isinstance(question.get(field), str) or not question[field].strip():
                errors.append(f"{label}.{field} is required")
        points = question.get("answer_points")
        if not isinstance(points, list) or not points or any(not isinstance(p, str) or not p.strip() for p in points):
            errors.append(f"{label}.answer_points must contain nonempty strings")
        if question.get("answerability") not in ANSWERABILITY:
            errors.append(f"{label}.answerability is invalid")
        if question.get("answerability") == "not_answerable":
            text = " ".join(p for p in points if isinstance(p, str)) + " " + str(question.get("uncertainty", "")) if isinstance(points, list) else str(question.get("uncertainty", ""))
            if not re.search(r"not (?:reported|supplied|available|answerable)|absent|cannot|unknown|未提供|无法|不确定", text, re.I):
                errors.append(f"{label} must explicitly state what evidence is absent")
        sources = question.get("sources")
        if not isinstance(sources, list) or not sources:
            errors.append(f"{label}.sources must be nonempty")
            sources = []
        for binding in sources:
            if not isinstance(binding, dict):
                errors.append(f"{label} contains a non-object source")
                continue
            evidence_id = binding.get("evidence_id")
            if evidence_id is not None:
                entry = ledger.get(evidence_id)
                if entry is None or source_key(binding) != source_key(entry):
                    errors.append(f"{label} evidence/source/locator binding is inconsistent")
            elif source_key(binding) not in ledger_keys:
                errors.append(f"{label} contains a source/locator absent from evidence ledger")
        backup = backup_map.get(question.get("backup_slide"))
        if backup is None:
            errors.append(f"{label} references unknown backup_slide")
        elif sources and isinstance(backup.get("sources"), list):
            qkeys = {source_key(x) for x in sources if isinstance(x, dict)}
            bkeys = {source_key(x) for x in backup["sources"] if isinstance(x, dict)}
            if not qkeys.intersection(bkeys):
                errors.append(f"{label} and backup {question.get('backup_slide')} share no exact source locator")
    return errors


def validate_plan(plan: Any, ledger_doc: Any, qa: Any = None) -> tuple[list[str], list[str], dict[str, dict[str, Any]]]:
    errors: list[str] = []
    warnings: list[str] = []
    if not isinstance(plan, dict):
        return ["talk_plan.json must be an object"], [], {}
    entries = ledger_doc.get("evidence") if isinstance(ledger_doc, dict) else None
    if not isinstance(entries, list):
        return ["evidence_ledger.json must contain an evidence array"], [], {}
    ledger: dict[str, dict[str, Any]] = {}
    for i, entry in enumerate(entries):
        if not isinstance(entry, dict):
            errors.append(f"evidence[{i}] must be an object")
            continue
        eid = entry.get("evidence_id")
        if not isinstance(eid, str) or not eid:
            errors.append(f"evidence[{i}].evidence_id is required")
            continue
        if eid in ledger:
            errors.append(f"duplicate evidence ID {eid}")
        ledger[eid] = entry
        for field in ("source_id", "locator", "excerpt", "proposition", "kind", "uncertainty"):
            if not isinstance(entry.get(field), str) or not entry[field].strip():
                errors.append(f"evidence {eid} lacks {field}")
    constraints = plan.get("constraints")
    if not isinstance(constraints, dict):
        constraints = {}
        errors.append("talk_plan.constraints must be an object")
    for field in ("audience", "goal"):
        if not isinstance(constraints.get(field), str) or len(constraints[field].strip()) < 3:
            errors.append(f"constraints.{field} must concretely state the fixed audience/goal")
    count = constraints.get("slide_count")
    total = constraints.get("total_seconds")
    if isinstance(count, bool) or not isinstance(count, int) or count < 1:
        errors.append("constraints.slide_count must be a positive integer")
        count = 0
    try:
        total_decimal = decimal_seconds(total)
        if total_decimal <= 0:
            raise InvalidOperation
    except (InvalidOperation, ValueError):
        total_decimal = Decimal(0)
        errors.append("constraints.total_seconds must be positive numeric")
    slides = plan.get("slides")
    if not isinstance(slides, list):
        slides = []
        errors.append("talk_plan.slides must be an array")
    if [s.get("slide") if isinstance(s, dict) else None for s in slides] != list(range(1, count + 1)):
        errors.append("slides must exactly match the fixed ordered slide count")
    seconds = Decimal(0)
    used: set[str] = set()
    generic_substantive = 0
    for i, slide in enumerate(slides):
        label = f"slides[{i}]"
        if not isinstance(slide, dict):
            errors.append(f"{label} must be an object")
            continue
        try:
            value = decimal_seconds(slide.get("planned_seconds"))
            if value <= 0:
                raise InvalidOperation
            seconds += value
        except (InvalidOperation, ValueError):
            errors.append(f"{label}.planned_seconds must be positive numeric")
        for field in ("audience_reason", "transition"):
            if not isinstance(slide.get(field), str) or len(slide[field].strip()) < 8:
                errors.append(f"{label}.{field} must explain audience fit / narrative connection")
        eids = slide.get("evidence_ids")
        if not isinstance(eids, list):
            eids = []
            errors.append(f"{label}.evidence_ids must be an array")
        if slide.get("kind") == "administrative":
            if slide.get("claim") is not None or eids or slide.get("evidence_strength") != "not_applicable":
                errors.append(f"{label} administrative claim/evidence/strength mismatch")
            if not isinstance(slide.get("title"), str) or not slide["title"].strip():
                errors.append(f"{label}.title is required for an administrative page")
        else:
            title = clean_action_title(slide)
            normalized = title.lower().strip(" :.-")
            if len(title) < 8 or normalized in GENERIC_TITLES:
                generic_substantive += 1
                errors.append(f"{label} needs a specific action/assertion title, not a paper-section label")
            if not isinstance(slide.get("claim"), str) or not slide["claim"].strip():
                errors.append(f"{label}.claim is required")
            if not eids:
                errors.append(f"{label} substantive page lacks evidence coverage")
            if slide.get("evidence_strength") not in STRENGTHS:
                errors.append(f"{label}.evidence_strength is invalid")
        for eid in eids:
            if eid not in ledger:
                errors.append(f"{label} references unknown evidence ID {eid!r}")
            else:
                used.add(eid)
    if seconds != total_decimal:
        errors.append(f"planned seconds sum to {seconds}; fixed total is {total_decimal}")
    decisions = plan.get("decisions")
    if not isinstance(decisions, list):
        decisions = []
        errors.append("talk_plan.decisions must be an array")
    kinds = {d.get("decision") for d in decisions if isinstance(d, dict)}
    if not {"included", "excluded"}.issubset(kinds):
        errors.append("editorial decisions must include both included and excluded candidates")
    excluded_evidence: set[str] = set()
    for i, decision in enumerate(decisions):
        if not isinstance(decision, dict) or decision.get("decision") not in {"included", "excluded"}:
            errors.append(f"decisions[{i}] needs included/excluded decision")
            continue
        for field in ("candidate", "rationale", "disposition"):
            if not isinstance(decision.get(field), str) or len(decision[field].strip()) < 5:
                errors.append(f"decisions[{i}].{field} must record a concrete editorial reason/disposition")
        if decision.get("decision") == "excluded":
            excluded_evidence.update(x for x in decision.get("evidence_ids", []) if isinstance(x, str))
    unaccounted = sorted(set(ledger) - used - excluded_evidence)
    if unaccounted:
        errors.append("ledger evidence lacks slide use or explicit exclusion: " + ", ".join(unaccounted))
    if generic_substantive >= 3:
        errors.append("narrative appears to reproduce paper-section order rather than audience/goal logic")
    if qa is not None:
        errors.extend(validate_qa(qa, ledger))
    if not any(isinstance(s, dict) and s.get("kind") == "administrative" for s in slides):
        warnings.append("No administrative opening page; verify that the fixed narrative still orients the audience.")
    return sorted(set(errors)), sorted(set(warnings)), ledger


def remove_all_slides(prs: Any) -> None:
    for slide_id in list(prs.slides._sldIdLst):
        prs.part.drop_rel(slide_id.rId)
        prs.slides._sldIdLst.remove(slide_id)


def all_slide_layouts(prs: Any) -> list[Any]:
    return [layout for master in prs.slide_masters for layout in master.slide_layouts]


def select_layout(prs: Any, slide: dict[str, Any], index: int) -> Any:
    requested = slide.get("layout")
    layouts = all_slide_layouts(prs)
    if requested:
        part = str(requested).lstrip("/")
        part_matches = [layout for layout in layouts if str(layout.part.partname).lstrip("/") == part]
        if len(part_matches) == 1:
            return part_matches[0]
        if len(part_matches) > 1:
            raise BuildError(f"slide {index} layout partname is not unique: {requested!r}")
        name_matches = [layout for layout in layouts if layout.name == requested]
        if len(name_matches) == 1:
            return name_matches[0]
        if len(name_matches) > 1:
            choices = ", ".join(str(layout.part.partname).lstrip("/") for layout in name_matches)
            raise BuildError(f"slide {index} layout name {requested!r} is ambiguous across slide masters; use an exact partname: {choices}")
        raise BuildError(f"slide {index} requests absent template layout {requested!r}")
    if index == 1:
        for layout in layouts:
            if "title" in layout.name.lower() and "content" not in layout.name.lower():
                return layout
    for layout in layouts:
        placeholders = list(layout.placeholders)
        if any(p.placeholder_format.type in {PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT} for p in placeholders):
            return layout
    if layouts:
        return layouts[min(6, len(layouts) - 1)]
    raise BuildError("template has no actual slide layouts")


def set_runs_font(paragraph: Any, minimum: float) -> None:
    paragraph.font.size = Pt(minimum)
    for run in paragraph.runs:
        run.font.size = Pt(minimum)


def fill_text_shape(shape: Any, lines: list[str], font_pt: float) -> None:
    frame = shape.text_frame
    frame.clear()
    frame.word_wrap = True
    if not lines:
        lines = [""]
    for i, line in enumerate(lines):
        paragraph = frame.paragraphs[0] if i == 0 else frame.add_paragraph()
        paragraph.text = line
        paragraph.space_after = Pt(6)
        set_runs_font(paragraph, font_pt)


def body_placeholder(slide: Any) -> Any | None:
    for shape in slide.placeholders:
        kind = shape.placeholder_format.type
        if kind in {PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT, PP_PLACEHOLDER.SUBTITLE}:
            return shape
    return None


def add_textbox(slide: Any, left: int, top: int, width: int, height: int, lines: list[str], size: float) -> Any:
    shape = slide.shapes.add_textbox(left, top, width, height)
    fill_text_shape(shape, lines, size)
    return shape


def contain_box(image_size: tuple[int, int], box: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    iw, ih = image_size
    x, y, w, h = box
    if iw <= 0 or ih <= 0 or w <= 0 or h <= 0:
        raise BuildError("image and target box dimensions must be positive")
    scale = min(w / iw, h / ih)
    dw, dh = int(iw * scale), int(ih * scale)
    return x + (w - dw) // 2, y + (h - dh) // 2, dw, dh


def make_notes(slide: dict[str, Any], evidence: list[dict[str, Any]]) -> str:
    supplied = str(slide.get("speaker_notes", slide.get("notes", ""))).strip()
    sections = [supplied] if supplied else []
    if slide.get("kind") != "administrative":
        sections.append("Delivery claim: " + str(slide.get("claim", "")).strip())
    sections.extend([
        "Audience purpose: " + str(slide.get("audience_reason", "")).strip(),
        f"Timing: {slide.get('planned_seconds')} seconds; reserve time for the stated transition.",
    ])
    visual = slide.get("visual")
    if isinstance(visual, dict):
        pointer = visual.get("pointer", visual.get("use", visual.get("locator", "")))
        if pointer:
            sections.append("Point at: " + str(pointer))
    uncertainty = slide.get("uncertainty")
    if not uncertainty and evidence:
        uncertainty = " ".join(str(e.get("uncertainty", "")) for e in evidence)
    sections.append("Caveat: " + (str(uncertainty).strip() if uncertainty else "No additional caveat beyond the cited source scope."))
    sections.append("Transition: " + str(slide.get("transition", "")).strip())
    return "\n".join(section for section in sections if section)


def canonicalize_zip(path: Path) -> None:
    temp = path.with_suffix(path.suffix + ".canonical")
    with zipfile.ZipFile(path, "r") as source, zipfile.ZipFile(temp, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as target:
        for name in sorted(source.namelist()):
            data = source.read(name)
            info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 0
            info.external_attr = 0o600 << 16
            target.writestr(info, data)
    temp.replace(path)


def render_markdown(plan: dict[str, Any], ledger: dict[str, dict[str, Any]], qa: Any, output: Path) -> None:
    decisions = ["# Editorial decisions", "", "Generated from talk_plan.json; rationales remain presenter-supplied.", ""]
    for item in plan.get("decisions", []):
        decisions.extend([f"## {item.get('candidate', '')}", f"- Decision: {item.get('decision', '')}", f"- Rationale: {item.get('rationale', '')}", f"- Disposition: {item.get('disposition', '')}", f"- Evidence: {', '.join(item.get('evidence_ids', [])) or 'none'}", ""])
    (output / "editorial_decisions.md").write_text("\n".join(decisions), encoding="utf-8")
    if qa is None:
        return
    qlines = ["# Source-bound Q&A", ""]
    for question in qa.get("questions", []):
        qlines.extend([
            f"## {question.get('id', '')}: {question.get('question', '')}",
            f"- Challenge: {question.get('challenge_type', '')}",
            f"- Answerability: {question.get('answerability', '')}",
            "- Answer: " + " ".join(question.get("answer_points", [])),
            "- Sources: " + "; ".join(f"{s.get('source_id', '')} — {s.get('locator', '')}" for s in question.get("sources", [])),
            f"- Uncertainty: {question.get('uncertainty', '')}",
            f"- Backup: {question.get('backup_slide', '')}", "",
        ])
    (output / "qa.md").write_text("\n".join(qlines), encoding="utf-8")
    blines = ["# Backup-slide specifications", "", "These specifications do not silently add slides to the fixed main deck.", ""]
    for backup in qa.get("backup_slides", []):
        blines.extend([
            f"## {backup.get('id', '')}: {backup.get('claim', '')}",
            "- Sources: " + "; ".join(f"{s.get('source_id', '')} — {s.get('locator', '')}" for s in backup.get("sources", [])),
            f"- Notes: {backup.get('speaker_notes', '')}",
            f"- Uncertainty: {backup.get('uncertainty', '')}", "",
        ])
    (output / "backup_slides.md").write_text("\n".join(blines), encoding="utf-8")


def build_deck(plan: dict[str, Any], ledger: dict[str, dict[str, Any]], template: Path | None, output: Path) -> dict[str, Any]:
    if Presentation is None:
        raise BuildError(f"python-pptx/Pillow is unavailable: {PPTX_IMPORT_ERROR}; no PPTX was created and no package installation was attempted")
    if template is not None:
        if not template.is_file():
            raise BuildError(f"actual template is missing: {template}")
        prs = Presentation(str(template))
        template_mode = "actual_template"
        template_hash = sha256(template)
    else:
        prs = Presentation()
        template_mode = "library_default_noncompliant_if_template_required"
        template_hash = None
    remove_all_slides(prs)
    prs.core_properties.created = datetime(2000, 1, 1)
    prs.core_properties.modified = datetime(2000, 1, 1)
    prs.core_properties.last_modified_by = ""
    prs.core_properties.revision = 1
    prs.core_properties.title = str(plan.get("case_id", "Source-bound research talk"))
    prs.core_properties.subject = "Deterministically built from talk_plan.json and evidence_ledger.json"
    prs.core_properties.comments = "Native editable content; scientific claims remain bound to the supplied evidence ledger."
    slide_records: list[dict[str, Any]] = []
    map_entries: list[dict[str, Any]] = []
    notes_lines = ["# Speaker notes", "", "The same additive notes are stored in the PPTX notes body on each slide.", ""]
    width, height = prs.slide_width, prs.slide_height
    for index, item in enumerate(plan["slides"], 1):
        layout = select_layout(prs, item, index)
        slide = prs.slides.add_slide(layout)
        evidence = [ledger[eid] for eid in item.get("evidence_ids", []) if eid in ledger]
        title = clean_action_title(item)
        if slide.shapes.title is not None:
            title_shape = slide.shapes.title
        else:
            title_shape = add_textbox(slide, Inches(0.55), Inches(0.30), width - Inches(1.10), Inches(0.65), [title], 28)
        fill_text_shape(title_shape, [title], 28)
        visual = item.get("visual") if isinstance(item.get("visual"), dict) else {}
        image_path = Path(visual.get("path", "")) if visual.get("path") else None
        if image_path is not None and not image_path.is_file():
            raise BuildError(f"slide {index} visual is missing: {image_path}")
        body = body_placeholder(slide)
        safe_left, safe_top = Inches(0.65), Inches(1.30)
        safe_width, safe_height = width - Inches(1.30), height - Inches(2.05)
        if image_path is not None:
            body_width = int(safe_width * 0.50)
            image_box = (safe_left + int(safe_width * 0.54), safe_top, int(safe_width * 0.46), safe_height - Inches(0.25))
        else:
            body_width = safe_width
            image_box = None
        supplied_bullets = item.get("bullets", item.get("bullet_points", []))
        if isinstance(supplied_bullets, str):
            supplied_bullets = [supplied_bullets]
        if not isinstance(supplied_bullets, list) or any(not isinstance(x, str) for x in supplied_bullets):
            raise BuildError(f"slide {index} bullets must be an array of strings")
        lines = list(supplied_bullets)
        if not lines and evidence:
            lines = [str(entry["proposition"]) for entry in evidence]
        if not lines and item.get("kind") == "administrative":
            lines = [str(item.get("subtitle", item.get("audience_reason", "")))]
        if body is not None:
            body.left, body.top, body.width, body.height = safe_left, safe_top, body_width, safe_height - Inches(0.35)
            fill_text_shape(body, lines, 18)
        else:
            body = add_textbox(slide, safe_left, safe_top, body_width, safe_height - Inches(0.35), lines, 18)
        if image_path is not None and image_box is not None:
            with Image.open(image_path) as image:
                pixels = image.size
            x, y, w, h = contain_box(pixels, image_box)
            picture = slide.shapes.add_picture(str(image_path), x, y, w, h)
            picture.name = f"Source visual slide {index:03d}"
        if evidence:
            citations = [f"{entry['evidence_id']}: {entry['source_id']} — {entry['locator']}" for entry in evidence]
            add_textbox(slide, safe_left, height - Inches(0.62), safe_width, Inches(0.35), ["Sources: " + " | ".join(citations)], 12)
        notes = make_notes(item, evidence)
        notes_frame = slide.notes_slide.notes_text_frame
        notes_frame.text = notes
        for paragraph in notes_frame.paragraphs:
            set_runs_font(paragraph, 12)
        uncertainty = str(item.get("uncertainty", "")).strip()
        if not uncertainty:
            uncertainty = " ".join(str(entry.get("uncertainty", "")) for entry in evidence).strip() or "No additional uncertainty stated for this administrative page."
        bindings = [{"evidence_id": e["evidence_id"], "source_id": e["source_id"], "locator": e["locator"], "supports": e["proposition"]} for e in evidence]
        map_entries.append({
            "slide": index, "kind": item.get("kind", "evidence"), "claim": item.get("claim"),
            "evidence_strength": item.get("evidence_strength"), "evidence": bindings,
            "planned_seconds": item.get("planned_seconds"), "speaker_notes": notes,
            "uncertainty": uncertainty,
        })
        notes_lines.extend([f"## Slide {index}: {title}", "", notes, ""])
        slide_records.append({
            "slide": index, "layout": layout.name, "layout_part": str(layout.part.partname).lstrip("/"),
            "title": title, "native_text_shapes": sum(1 for shape in slide.shapes if shape.has_text_frame and shape.text.strip()),
            "pictures": sum(1 for shape in slide.shapes if shape.shape_type == 13),
            "notes_characters": len(notes), "evidence_ids": item.get("evidence_ids", []),
        })
    output.mkdir(parents=True, exist_ok=True)
    destination = output / "presentation.pptx"
    prs.save(destination)
    canonicalize_zip(destination)
    write_json(output / "evidence_map.json", {"slides": map_entries})
    (output / "speaker_notes.md").write_text("\n".join(notes_lines), encoding="utf-8")
    return {
        "status": "pass", "template_mode": template_mode, "template_sha256": template_hash,
        "environment": {"python": sys.version.split()[0], "python-pptx": pptx.__version__},
        "pptx": "presentation.pptx", "pptx_sha256": sha256(destination),
        "slide_count": len(prs.slides), "total_seconds": plan["constraints"]["total_seconds"],
        "slides": slide_records,
        "scope": "Deterministic editable PPTX build only; export, visual quality, and scientific validity require separate review.",
    }


def command_build(args: argparse.Namespace) -> int:
    plan = read_json(args.plan)
    ledger_doc = read_json(args.ledger)
    qa = read_json(args.qa) if args.qa else None
    errors, warnings, ledger = validate_plan(plan, ledger_doc, qa)
    report = {
        "status": "fail" if errors else "pending", "errors": errors, "warnings": warnings,
        "inputs": {"plan": str(args.plan), "ledger": str(args.ledger), "qa": str(args.qa) if args.qa else None},
        "input_sha256": {"plan": sha256(args.plan), "ledger": sha256(args.ledger), "qa": sha256(args.qa) if args.qa else None},
    }
    if errors:
        write_json(args.output_dir / "build_report.json", report)
        for error in errors:
            print(f"FAIL: {error}", file=sys.stderr)
        return 1
    try:
        result = build_deck(plan, ledger, args.template, args.output_dir)
    except BuildError:
        raise
    except Exception as exc:
        raise BuildError(f"PPTX build failed without claiming success: {type(exc).__name__}: {exc}") from exc
    report.update(result)
    report["status"] = "pass"
    render_markdown(plan, ledger, qa, args.output_dir)
    write_json(args.output_dir / "build_report.json", report)
    log = args.output_dir / "versions" / "change_log.jsonl"
    log.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "version": "deterministic-build", "change": "Built native PPTX, additive notes, evidence map, and Q&A companions",
        "reason": "Apply the fixed source-bound talk plan without changing count or time",
        "files": ["presentation.pptx", "evidence_map.json", "speaker_notes.md", "build_report.json"],
        "affected_slides": list(range(1, len(plan["slides"]) + 1)), "status": "built_export_pending",
    }
    with log.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
    print(f"PASS: built {len(plan['slides'])} editable slides; PDF/PNG export and visual review remain pending")
    return 0


def command_check(args: argparse.Namespace) -> int:
    plan = read_json(args.plan)
    ledger_doc = read_json(args.ledger)
    qa = read_json(args.qa) if args.qa else None
    errors, warnings, _ = validate_plan(plan, ledger_doc, qa)
    report = {"status": "fail" if errors else "pass", "errors": errors, "warnings": warnings,
              "checks": ["fixed_count_time", "action_titles", "audience_goal_fit", "evidence_coverage", "non_paper_section_narrative", "inclusion_exclusion", "qa_backup_answerability"]}
    write_json(args.report, report)
    for error in errors:
        print(f"FAIL: {error}", file=sys.stderr)
    if errors:
        return 1
    print("PASS: editorial structure checks; semantic/source review is still required")
    return 0


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(description=__doc__)
    sub = root.add_subparsers(dest="command", required=True)
    for name, function in (("build", command_build), ("editorial-check", command_check)):
        command = sub.add_parser(name)
        command.add_argument("--plan", type=Path, required=True)
        command.add_argument("--ledger", type=Path, required=True)
        command.add_argument("--qa", type=Path)
        if name == "build":
            command.add_argument("--template", type=Path)
            command.add_argument("--output-dir", type=Path, required=True)
        else:
            command.add_argument("--report", type=Path, required=True)
        command.set_defaults(function=function)
    return root


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        return args.function(args)
    except BuildError as exc:
        print(f"BUILD ERROR: {exc}", file=sys.stderr)
        if getattr(args, "output_dir", None):
            write_json(args.output_dir / "build_report.json", {"status": "fail", "errors": [str(exc)], "warnings": []})
        return 2
    except OSError as exc:
        print(f"FILE ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
