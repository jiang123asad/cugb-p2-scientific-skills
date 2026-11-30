#!/usr/bin/env python3
"""Deterministic, standard-library checks for 08-research-talk-content.

Commands:
  init-result --case CASE --output RESULT
  audit --case CASE --output DIRECTORY --expected-slides N
        --expected-seconds N --report REPORT

Audit failures exit 1. Invalid CLI, JSON, or package inputs exit 2.
The checks are technical and structural; they do not certify science.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import struct
import sys
import zipfile
import zlib
from pathlib import Path, PurePosixPath
from typing import Any
from xml.etree import ElementTree as ET

P_NS = "http://schemas.openxmlformats.org/presentationml/2006/main"
A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
NS = {"p": P_NS, "a": A_NS, "r": R_NS, "rel": REL_NS}
ALLOWED_STRENGTHS = {"direct", "supported", "inferred", "speculative", "not_applicable"}


class InputError(Exception):
    """An input cannot be parsed or inspected."""


def read_json(path: Path) -> Any:
    try:
        with path.open("r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise InputError(f"cannot read JSON {path}: {exc}") from exc


def write_json(path: Path, value: Any) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    except OSError as exc:
        raise InputError(f"cannot write JSON {path}: {exc}") from exc


def initial_value(spec: Any) -> Any:
    if not isinstance(spec, dict):
        return None
    # Schema defaults describe a valid value, not an observed delivery.  Build
    # neutral placeholders instead of importing claims or nonexistent artifacts.
    if isinstance(spec.get("properties"), dict):
        return {key: initial_value(value) for key, value in spec["properties"].items()}
    if isinstance(spec.get("fields"), dict):
        return {key: initial_value(value) for key, value in spec["fields"].items()}
    kind = spec.get("type")
    if isinstance(kind, list):
        kind = next((item for item in kind if item != "null"), "null")
    if kind == "string":
        return ""
    if kind == "array":
        return []
    if kind == "object":
        return {}
    return None


def contract_skeleton(contract: Any) -> dict[str, Any]:
    if isinstance(contract, dict):
        properties = contract.get("properties")
        if isinstance(properties, dict):
            return {key: initial_value(value) for key, value in properties.items()}
        return {key: initial_value(value) for key, value in contract.items()}
    if isinstance(contract, list):
        result: dict[str, Any] = {}
        for item in contract:
            if isinstance(item, str):
                result[item] = None
            elif isinstance(item, dict):
                name = item.get("name", item.get("field"))
                if not isinstance(name, str) or not name:
                    raise InputError("output_contract list entry lacks a field name")
                result[name] = initial_value(item)
            else:
                raise InputError("output_contract list entries must be strings or objects")
        return result
    raise InputError("output_contract must be an object or array")


def merge_missing(current: Any, required: Any) -> Any:
    if not isinstance(current, dict) or not isinstance(required, dict):
        return current
    for key, value in required.items():
        if key not in current:
            current[key] = value
        else:
            current[key] = merge_missing(current[key], value)
    return current


def command_init(args: argparse.Namespace) -> int:
    case = read_json(args.case)
    if not isinstance(case, dict) or not isinstance(case.get("case_id"), (str, int)):
        raise InputError("case.json must contain a string or integer case_id")
    if "output_contract" not in case:
        raise InputError("case.json lacks output_contract")
    required = contract_skeleton(case["output_contract"])
    is_new = not args.output.exists()
    if not is_new:
        result = read_json(args.output)
        if not isinstance(result, dict):
            raise InputError("existing result.json must be an object")
        if result.get("case_id") != case["case_id"]:
            raise InputError("existing result.json has a different case_id")
    else:
        result = {"case_id": case["case_id"]}
    merge_missing(result, required)
    result["case_id"] = case["case_id"]
    if is_new:
        for field in ("status", "state"):
            if field in required:
                result[field] = "partial"
    elif "status" in required and not result.get("status"):
        result["status"] = "partial"
    write_json(args.output, result)
    print(f"wrote {args.output} with {len(required)} contract fields")
    return 0


def resolve_part(source: str, target: str) -> str:
    if target.startswith("/"):
        return str(PurePosixPath(target.lstrip("/")))
    base = PurePosixPath(source).parent
    parts: list[str] = []
    for part in (base / target).parts:
        if part in ("", "."):
            continue
        if part == "..":
            if parts:
                parts.pop()
        else:
            parts.append(part)
    return "/".join(parts)


def relationships(package: zipfile.ZipFile, source: str) -> dict[str, dict[str, str]]:
    rel_path = str(PurePosixPath(source).parent / "_rels" / (PurePosixPath(source).name + ".rels"))
    if rel_path not in package.namelist():
        return {}
    try:
        root = ET.fromstring(package.read(rel_path))
    except (ET.ParseError, KeyError) as exc:
        raise InputError(f"invalid relationships part {rel_path}: {exc}") from exc
    result = {}
    for rel in root.findall(f"{{{REL_NS}}}Relationship"):
        rel_id = rel.get("Id", "")
        result[rel_id] = {
            "target": rel.get("Target", ""),
            "type": rel.get("Type", ""),
            "mode": rel.get("TargetMode", "Internal"),
        }
    return result


def pptx_notes_and_text(path: Path) -> dict[str, Any]:
    if not zipfile.is_zipfile(path):
        raise InputError(f"not a valid PPTX/ZIP: {path}")
    with zipfile.ZipFile(path) as package:
        bad = package.testzip()
        if bad:
            raise InputError(f"PPTX CRC failure in {bad}")
        names = set(package.namelist())
        required = {"ppt/presentation.xml", "ppt/_rels/presentation.xml.rels"}
        if not required.issubset(names):
            raise InputError("PPTX lacks presentation XML or relationships")
        try:
            presentation = ET.fromstring(package.read("ppt/presentation.xml"))
        except ET.ParseError as exc:
            raise InputError(f"invalid presentation XML: {exc}") from exc
        rels = relationships(package, "ppt/presentation.xml")
        slide_parts: list[str] = []
        for slide_id in presentation.findall(".//p:sldIdLst/p:sldId", NS):
            rel_id = slide_id.get(f"{{{R_NS}}}id", "")
            rel = rels.get(rel_id)
            if not rel or not rel["type"].endswith("/slide"):
                raise InputError(f"slide ID {rel_id!r} lacks a slide relationship")
            target = resolve_part("ppt/presentation.xml", rel["target"])
            if target not in names:
                raise InputError(f"missing slide part {target}")
            slide_parts.append(target)
        slides = []
        for number, part in enumerate(slide_parts, 1):
            try:
                root = ET.fromstring(package.read(part))
            except ET.ParseError as exc:
                raise InputError(f"invalid slide XML {part}: {exc}") from exc
            text = " ".join(node.text or "" for node in root.findall(".//a:t", NS)).strip()
            slide_rels = relationships(package, part)
            notes_part = None
            for rel in slide_rels.values():
                if rel["type"].endswith("/notesSlide") and rel["mode"] != "External":
                    notes_part = resolve_part(part, rel["target"])
                    break
            notes_text = ""
            if notes_part and notes_part in names:
                notes_root = ET.fromstring(package.read(notes_part))
                body_texts: list[str] = []
                for shape in notes_root.findall(".//p:sp", NS):
                    placeholder = shape.find("./p:nvSpPr/p:nvPr/p:ph", NS)
                    if placeholder is not None and placeholder.get("type", "body") == "body":
                        body_texts.extend(node.text or "" for node in shape.findall(".//a:t", NS))
                if not body_texts:
                    body_texts = [node.text or "" for node in notes_root.findall(".//a:t", NS)]
                notes_text = " ".join(body_texts).strip()
            slides.append({"slide": number, "part": part, "text": text, "notes": notes_text})
        return {"slide_count": len(slide_parts), "slides": slides}


def pdf_page_count(path: Path) -> int:
    data = path.read_bytes()
    if not data.startswith(b"%PDF-") or b"%%EOF" not in data[-2048:]:
        raise InputError(f"not a complete PDF: {path}")
    count = len(re.findall(rb"/Type\s*/Page(?!s)\b", data))
    if count < 1:
        raise InputError("PDF page objects are absent or unsupported/compressed")
    return count


def png_dimensions(path: Path) -> tuple[int, int]:
    data = path.read_bytes()
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise InputError(f"not a PNG: {path}")
    offset = 8
    saw_ihdr = False
    saw_iend = False
    dimensions = (0, 0)
    while offset < len(data):
        if offset + 12 > len(data):
            raise InputError(f"truncated PNG chunk: {path}")
        length = struct.unpack(">I", data[offset : offset + 4])[0]
        kind = data[offset + 4 : offset + 8]
        end = offset + 12 + length
        if end > len(data):
            raise InputError(f"truncated PNG data: {path}")
        payload = data[offset + 8 : offset + 8 + length]
        expected = struct.unpack(">I", data[offset + 8 + length : end])[0]
        actual = zlib.crc32(kind + payload) & 0xFFFFFFFF
        if expected != actual:
            raise InputError(f"PNG CRC failure in {kind!r}: {path}")
        if kind == b"IHDR":
            if saw_ihdr or length != 13:
                raise InputError(f"invalid PNG IHDR: {path}")
            dimensions = struct.unpack(">II", payload[:8])
            if dimensions[0] < 1 or dimensions[1] < 1:
                raise InputError(f"invalid PNG dimensions: {path}")
            saw_ihdr = True
        if kind == b"IEND":
            saw_iend = True
            if end != len(data):
                raise InputError(f"trailing data after PNG IEND: {path}")
            break
        offset = end
    if not saw_ihdr or not saw_iend:
        raise InputError(f"PNG lacks IHDR or IEND: {path}")
    return dimensions


def require_object(value: Any, label: str, errors: list[str]) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    errors.append(f"{label} must be an object")
    return {}


def require_array(value: Any, label: str, errors: list[str]) -> list[Any]:
    if isinstance(value, list):
        return value
    errors.append(f"{label} must be an array")
    return []


def missing_contract_paths(current: Any, required: Any, prefix: str = "") -> list[str]:
    missing: list[str] = []
    if not isinstance(required, dict):
        return missing
    if not isinstance(current, dict):
        return [prefix or "result"]
    for key, value in required.items():
        path = f"{prefix}.{key}" if prefix else key
        if key not in current:
            missing.append(path)
        else:
            missing.extend(missing_contract_paths(current[key], value, path))
    return missing


def check_sources(output: Path, errors: list[str]) -> set[str]:
    inventory = require_object(read_json(output / "source_inventory.json"), "source_inventory", errors)
    sources = require_array(inventory.get("sources"), "source_inventory.sources", errors)
    ids: set[str] = set()
    for index, source in enumerate(sources):
        label = f"source_inventory.sources[{index}]"
        if not isinstance(source, dict):
            errors.append(f"{label} must be an object")
            continue
        source_id = source.get("source_id")
        if not isinstance(source_id, str) or not source_id.strip():
            errors.append(f"{label}.source_id is required")
            continue
        if source_id in ids:
            errors.append(f"duplicate source_id {source_id}")
        ids.add(source_id)
        if not isinstance(source.get("path"), str) or not source["path"].strip():
            errors.append(f"{label}.path is required")
        digest = source.get("sha256")
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            errors.append(f"{label}.sha256 must be 64 lowercase hex characters")
    return ids


def check_ledger(output: Path, source_ids: set[str], errors: list[str]) -> dict[str, dict[str, Any]]:
    ledger = require_object(read_json(output / "evidence_ledger.json"), "evidence_ledger", errors)
    entries = require_array(ledger.get("evidence"), "evidence_ledger.evidence", errors)
    result: dict[str, dict[str, Any]] = {}
    for index, entry in enumerate(entries):
        label = f"evidence_ledger.evidence[{index}]"
        if not isinstance(entry, dict):
            errors.append(f"{label} must be an object")
            continue
        evidence_id = entry.get("evidence_id")
        if not isinstance(evidence_id, str) or not evidence_id:
            errors.append(f"{label}.evidence_id is required")
            continue
        if evidence_id in result:
            errors.append(f"duplicate evidence_id {evidence_id}")
        result[evidence_id] = entry
        for field in ("locator", "excerpt", "proposition", "kind", "uncertainty"):
            if not isinstance(entry.get(field), str) or not entry[field].strip():
                errors.append(f"{label}.{field} is required")
        if entry.get("source_id") not in source_ids:
            errors.append(f"{label} references unknown source_id {entry.get('source_id')!r}")
    return result


def check_source_bindings(bindings: Any, label: str, source_ids: set[str], errors: list[str]) -> None:
    items = require_array(bindings, label, errors)
    if not items:
        errors.append(f"{label} must contain at least one source")
    for index, binding in enumerate(items):
        item_label = f"{label}[{index}]"
        if not isinstance(binding, dict):
            errors.append(f"{item_label} must be an object")
            continue
        if binding.get("source_id") not in source_ids:
            errors.append(f"{item_label} has unknown source_id {binding.get('source_id')!r}")
        if not isinstance(binding.get("locator"), str) or not binding["locator"].strip():
            errors.append(f"{item_label}.locator is required")


def check_render_report(output: Path, expected_slides: int, errors: list[str]) -> None:
    report = require_object(read_json(output / "render_report.json"), "render_report", errors)
    for field, relative in (("pptx_sha256", "presentation.pptx"), ("pdf_sha256", "presentation.pdf")):
        path = output / relative
        if path.is_file():
            actual = hashlib.sha256(path.read_bytes()).hexdigest()
            if report.get(field) != actual:
                errors.append(f"render_report.{field} does not match the final {relative}")
    if not report.get("commands"):
        errors.append("render_report.commands must record the actual export/render operations")
    entries = require_array(report.get("slides"), "render_report.slides", errors)
    if [item.get("slide") if isinstance(item, dict) else None for item in entries] != list(range(1, expected_slides + 1)):
        errors.append("render_report.slides must review every final slide in order")
    required_checks = {"claims_sources", "notes", "layout_text", "images_fonts", "export_consistency"}
    for index, entry in enumerate(entries):
        label = f"render_report.slides[{index}]"
        if not isinstance(entry, dict):
            errors.append(f"{label} must be an object")
            continue
        if entry.get("status") != "pass":
            errors.append(f"{label} visual/export status is not pass")
        checks = require_object(entry.get("checks"), f"{label}.checks", errors)
        missing = sorted(required_checks - set(checks))
        if missing:
            errors.append(f"{label} lacks review checks {', '.join(missing)}")
        for check in sorted(required_checks & set(checks)):
            if checks[check] not in {"pass", "not_applicable"}:
                errors.append(f"{label}.{check} is not pass/not_applicable")
        if not isinstance(entry.get("observations"), str) or not entry["observations"].strip():
            errors.append(f"{label}.observations must record page-level inspection evidence")


def check_editorial_quality(
    plan: dict[str, Any], ledger: dict[str, dict[str, Any]], qa: dict[str, Any]
) -> tuple[list[str], dict[str, str]]:
    """Consistent, deliberately conservative editorial gates (not semantic proof)."""
    buckets: dict[str, list[str]] = {
        "action_titles": [], "audience_goal_fit": [], "evidence_coverage": [],
        "non_paper_section_order": [], "inclusion_exclusion": [], "qa_backup_answerability": [],
    }
    generic = {
        "abstract", "introduction", "background", "method", "methods", "materials and methods",
        "results", "experiments", "discussion", "conclusion", "conclusions", "summary", "overview",
    }
    used: set[str] = set()
    generic_count = 0
    slides = plan.get("slides", []) if isinstance(plan.get("slides"), list) else []
    for index, slide in enumerate(slides):
        if not isinstance(slide, dict) or slide.get("kind") == "administrative":
            continue
        title = str(slide.get("action_title", slide.get("claim", "")) or "").strip()
        normalized = re.sub(r"\s+", " ", title).lower().strip(" :.-")
        if len(title) < 8:
            buckets["action_titles"].append(f"slide {index + 1} lacks a specific action/assertion title")
        if normalized in generic:
            generic_count += 1
            buckets["action_titles"].append(f"slide {index + 1} uses paper-section label {title!r} instead of an assertion")
        ids = slide.get("evidence_ids", [])
        if not ids:
            buckets["evidence_coverage"].append(f"slide {index + 1} has no evidence coverage")
        used.update(eid for eid in ids if isinstance(eid, str))
        reason = slide.get("audience_reason")
        if not isinstance(reason, str) or len(reason.strip()) < 8:
            buckets["audience_goal_fit"].append(f"slide {index + 1} lacks audience/goal placement rationale")
    if generic_count >= 3:
        buckets["non_paper_section_order"].append("three or more substantive headlines reproduce paper-section labels")
    decisions = plan.get("decisions", []) if isinstance(plan.get("decisions"), list) else []
    excluded: set[str] = set()
    kinds = set()
    for index, decision in enumerate(decisions):
        if not isinstance(decision, dict):
            continue
        kinds.add(decision.get("decision"))
        if decision.get("decision") == "excluded":
            ids = decision.get("evidence_ids", [])
            if isinstance(ids, list):
                excluded.update(eid for eid in ids if isinstance(eid, str))
        rationale = decision.get("rationale")
        if not isinstance(rationale, str) or len(rationale.strip()) < 5:
            buckets["audience_goal_fit"].append(f"editorial decision {index + 1} lacks a concrete rationale")
    if not {"included", "excluded"}.issubset(kinds):
        buckets["inclusion_exclusion"].append("both included and excluded editorial decisions are required")
    unaccounted = sorted(set(ledger) - used - excluded)
    if unaccounted:
        buckets["inclusion_exclusion"].append("unused evidence lacks explicit exclusion: " + ", ".join(unaccounted))
    backups = qa.get("backup_slides", []) if isinstance(qa.get("backup_slides"), list) else []
    backup_map = {b.get("id"): b for b in backups if isinstance(b, dict)}
    questions = qa.get("questions", []) if isinstance(qa.get("questions"), list) else []
    for index, question in enumerate(questions):
        if not isinstance(question, dict):
            continue
        label = f"Q&A {index + 1}"
        if question.get("answerability") == "not_answerable":
            points = question.get("answer_points", [])
            text = " ".join(p for p in points if isinstance(p, str)) + " " + str(question.get("uncertainty", ""))
            if not re.search(r"not (?:reported|supplied|available|answerable)|absent|cannot|unknown|未提供|无法|不确定", text, re.I):
                buckets["qa_backup_answerability"].append(f"{label} does not identify the absent evidence")
        backup = backup_map.get(question.get("backup_slide"))
        if backup is not None:
            def keys(value: Any) -> set[tuple[str, str]]:
                return {
                    (str(x.get("source_id", "")), re.sub(r"\s+", " ", str(x.get("locator", ""))).strip())
                    for x in value if isinstance(x, dict)
                } if isinstance(value, list) else set()
            if not keys(question.get("sources")).intersection(keys(backup.get("sources"))):
                buckets["qa_backup_answerability"].append(f"{label} and its backup share no exact source locator")
    errors = [f"{check}: {message}" for check, messages in buckets.items() for message in messages]
    checks = {check: ("fail" if messages else "pass") for check, messages in buckets.items()}
    return errors, checks


def check_talk_guidance(
    plan: dict[str, Any], ledger: dict[str, dict[str, Any]], qa: dict[str, Any]
) -> tuple[list[str], dict[str, str]]:
    """Advisory Assertion–Evidence/UNH checks; never semantic or delivery proof.

    These diagnostics intentionally do not become errors: legacy plans without
    an internal brief or explicit result role remain valid audit inputs.
    """
    warnings: list[str] = []
    checks = {
        "key_message_count": "pass",
        "conclusion_sentence_titles": "not_applicable",
        "result_visual_evidence": "not_applicable",
        "qa_priority_scope": "pass",
        "qa_evidence_pointers": "pass",
    }
    brief = plan.get("talk_brief", plan.get("brief", {}))
    if not isinstance(brief, dict):
        brief = {}
    messages = brief.get("key_messages", plan.get("key_messages"))
    valid_messages = (isinstance(messages, list) and 1 <= len(messages) <= 3
                      and all(isinstance(item, str) and item.strip() for item in messages))
    if not valid_messages:
        checks["key_message_count"] = "warn"
        warnings.append("talk brief must contain 1–3 nonempty key_messages (talk_brief.key_messages or top-level key_messages)")

    result_roles = {"result", "results", "finding", "findings", "data"}
    discussion_roles = {"discussion", "interpretation", "implication", "implications", "conclusion"}
    generic = {
        "result", "results", "discussion", "conclusion", "conclusions", "summary",
        "key result", "key findings", "model performance", "性能", "结果", "讨论", "结论",
    }
    targeted_titles = 0
    result_slides = 0
    slides = plan.get("slides", []) if isinstance(plan.get("slides"), list) else []
    for index, slide in enumerate(slides):
        if not isinstance(slide, dict) or slide.get("kind") == "administrative":
            continue
        evidence_kinds = {
            str(ledger[eid].get("kind", "")).lower()
            for eid in slide.get("evidence_ids", [])
            if isinstance(eid, str) and eid in ledger
        } if isinstance(slide.get("evidence_ids"), list) else set()
        declared_roles = {
            str(slide.get(field, "")).strip().lower()
            for field in ("role", "page_role", "section", "kind")
        }
        is_result = bool(declared_roles & result_roles or evidence_kinds & result_roles)
        is_discussion = bool(declared_roles & discussion_roles or evidence_kinds & discussion_roles)
        if not (is_result or is_discussion):
            continue
        targeted_titles += 1
        title = str(slide.get("action_title", slide.get("claim", slide.get("title", ""))) or "").strip()
        normalized = re.sub(r"\s+", " ", title).lower().strip(" :.-")
        words = re.findall(r"[A-Za-z0-9]+(?:[-'][A-Za-z0-9]+)*", title)
        cjk = re.findall(r"[\u3400-\u9fff]", title)
        short_topic = (not title or normalized in generic
                       or (not cjk and len(words) <= 3)
                       or (cjk and len(cjk) < 8 and len(words) <= 1))
        if short_topic:
            checks["conclusion_sentence_titles"] = "warn"
            warnings.append(f"slide {index + 1} result/discussion title may be a topic-style short title; use a complete conclusion sentence")
        if is_result:
            result_slides += 1
            visual = slide.get("visual")
            direct_visual = False
            if isinstance(visual, dict):
                locator = str(visual.get("locator", "")).strip()
                path = str(visual.get("path", "")).strip()
                source_id = str(visual.get("source_id", "")).strip()
                evidence_id = str(visual.get("evidence_id", "")).strip()
                direct_visual = bool(
                    (source_id and locator) or (evidence_id and locator)
                    or (path and (locator or slide.get("evidence_ids")))
                )
            if not direct_visual:
                checks["result_visual_evidence"] = "warn"
                warnings.append(f"slide {index + 1} result page lacks direct visual evidence with a source locator")
    if targeted_titles and checks["conclusion_sentence_titles"] == "not_applicable":
        checks["conclusion_sentence_titles"] = "pass"
    if result_slides and checks["result_visual_evidence"] == "not_applicable":
        checks["result_visual_evidence"] = "pass"

    questions = qa.get("questions", []) if isinstance(qa.get("questions"), list) else []
    if len(questions) > 10:
        checks["qa_priority_scope"] = "warn"
        warnings.append("Q&A contains more than 10 questions; retain only the highest-probability challenges in the main preparation set")
    for index, question in enumerate(questions):
        if not isinstance(question, dict):
            continue
        sources = question.get("sources", []) if isinstance(question.get("sources"), list) else []
        exact_locator = any(isinstance(binding, dict) and str(binding.get("source_id", "")).strip()
                            and str(binding.get("locator", "")).strip() for binding in sources)
        evidence_ids = question.get("evidence_ids", [])
        evidence_pointer = isinstance(evidence_ids, list) and any(
            isinstance(eid, str) and eid in ledger for eid in evidence_ids
        )
        backup_pointer = isinstance(question.get("backup_slide"), str) and question["backup_slide"].strip()
        if not (exact_locator or evidence_pointer) or not backup_pointer:
            checks["qa_evidence_pointers"] = "warn"
            warnings.append(f"Q&A {index + 1} lacks an exact evidence locator or linked backup-slide pointer")
    return sorted(set(warnings)), checks


def command_audit(args: argparse.Namespace) -> int:
    errors: list[str] = []
    warnings: list[str] = []
    case = read_json(args.case)
    if not isinstance(case, dict) or "case_id" not in case or "output_contract" not in case:
        raise InputError("case must contain case_id and output_contract")
    required = contract_skeleton(case["output_contract"])
    result = require_object(read_json(args.output / "result.json"), "result", errors)
    if result.get("case_id") != case["case_id"]:
        errors.append("result.case_id does not exactly match case.json")
    for path in missing_contract_paths(result, required):
        errors.append(f"missing output_contract field {path}")

    required_files = [
        "presentation.pptx", "presentation.pdf", "source_inventory.json",
        "evidence_ledger.json", "evidence_map.json", "talk_plan.json",
        "editorial_decisions.md", "speaker_notes.md", "qa.json", "qa.md",
        "backup_slides.md", "render_report.json", "versions/change_log.jsonl",
    ]
    for relative in required_files:
        path = args.output / relative
        if not path.is_file() or path.stat().st_size == 0:
            errors.append(f"missing or empty required artifact {relative}")

    try:
        pptx = pptx_notes_and_text(args.output / "presentation.pptx")
        if pptx["slide_count"] != args.expected_slides:
            errors.append(f"PPTX has {pptx['slide_count']} slides; expected {args.expected_slides}")
    except (InputError, OSError) as exc:
        pptx = {"slide_count": 0, "slides": []}
        errors.append(str(exc))
    try:
        pages = pdf_page_count(args.output / "presentation.pdf")
        if pages != args.expected_slides:
            errors.append(f"PDF has {pages} pages; expected {args.expected_slides}")
    except (InputError, OSError) as exc:
        errors.append(str(exc))

    preview_dir = args.output / "previews"
    actual_previews = sorted(path.name for path in preview_dir.glob("*.png")) if preview_dir.is_dir() else []
    expected_previews = [f"slide-{number:03d}.png" for number in range(1, args.expected_slides + 1)]
    if actual_previews != expected_previews:
        errors.append("PNG preview names/count do not exactly match the fixed slide count")
    dimensions = []
    for name in expected_previews:
        try:
            dimensions.append(png_dimensions(preview_dir / name))
        except (InputError, OSError) as exc:
            errors.append(str(exc))
    if dimensions and len(set(dimensions)) != 1:
        warnings.append("PNG preview dimensions differ across slides")
    check_render_report(args.output, args.expected_slides, errors)

    source_ids = check_sources(args.output, errors)
    ledger = check_ledger(args.output, source_ids, errors)
    plan = require_object(read_json(args.output / "talk_plan.json"), "talk_plan", errors)
    if plan.get("case_id") != case["case_id"]:
        errors.append("talk_plan.case_id does not exactly match case.json")
    constraints = require_object(plan.get("constraints"), "talk_plan.constraints", errors)
    for field in ("audience", "goal"):
        if not isinstance(constraints.get(field), str) or not constraints[field].strip():
            errors.append(f"talk_plan.constraints.{field} is required")
    if constraints.get("slide_count") != args.expected_slides:
        errors.append("talk_plan.constraints.slide_count differs from fixed slide count")
    if constraints.get("total_seconds") != args.expected_seconds:
        errors.append("talk_plan.constraints.total_seconds differs from fixed seconds")
    plan_slides = require_array(plan.get("slides"), "talk_plan.slides", errors)
    if [item.get("slide") if isinstance(item, dict) else None for item in plan_slides] != list(range(1, args.expected_slides + 1)):
        errors.append("talk_plan.slides must contain exactly the ordered fixed slides")
    planned_total = 0.0
    for index, slide in enumerate(plan_slides):
        if not isinstance(slide, dict):
            errors.append(f"talk_plan.slides[{index}] must be an object")
            continue
        seconds = slide.get("planned_seconds")
        if not isinstance(seconds, (int, float)) or isinstance(seconds, bool) or seconds <= 0:
            errors.append(f"talk_plan.slides[{index}].planned_seconds must be positive")
        else:
            planned_total += seconds
        for field in ("audience_reason", "transition"):
            if not isinstance(slide.get(field), str) or not slide[field].strip():
                errors.append(f"talk_plan.slides[{index}].{field} is required")
        evidence_ids = require_array(slide.get("evidence_ids"), f"talk_plan.slides[{index}].evidence_ids", errors)
        if slide.get("kind") == "administrative":
            if slide.get("claim") is not None or evidence_ids or slide.get("evidence_strength") != "not_applicable":
                errors.append(f"talk_plan.slides[{index}] administrative page has a claim/evidence/strength mismatch")
        else:
            if not isinstance(slide.get("claim"), str) or not slide["claim"].strip():
                errors.append(f"talk_plan.slides[{index}].claim is required")
            if not evidence_ids:
                errors.append(f"talk_plan.slides[{index}] substantive page needs evidence_ids")
            if slide.get("evidence_strength") not in ALLOWED_STRENGTHS - {"not_applicable"}:
                errors.append(f"talk_plan.slides[{index}].evidence_strength is invalid")
        for evidence_id in evidence_ids:
            if evidence_id not in ledger:
                errors.append(f"talk_plan.slides[{index}] references unknown evidence_id {evidence_id!r}")
    if abs(planned_total - args.expected_seconds) > 1e-6:
        errors.append(f"talk plan seconds sum to {planned_total:g}; expected {args.expected_seconds}")
    decisions = require_array(plan.get("decisions"), "talk_plan.decisions", errors)
    if not decisions:
        errors.append("talk_plan.decisions must record inclusion/exclusion rationale")
    decision_kinds = {item.get("decision") for item in decisions if isinstance(item, dict)}
    if not {"included", "excluded"}.issubset(decision_kinds):
        errors.append("talk_plan.decisions must contain both included and excluded candidates")
    for index, decision in enumerate(decisions):
        if not isinstance(decision, dict) or decision.get("decision") not in {"included", "excluded"}:
            errors.append(f"talk_plan.decisions[{index}] needs decision included/excluded")
            continue
        for field in ("candidate", "rationale", "disposition"):
            if not isinstance(decision.get(field), str) or not decision[field].strip():
                errors.append(f"talk_plan.decisions[{index}].{field} is required")

    evidence_map = require_object(read_json(args.output / "evidence_map.json"), "evidence_map", errors)
    mapped = require_array(evidence_map.get("slides"), "evidence_map.slides", errors)
    if [item.get("slide") if isinstance(item, dict) else None for item in mapped] != list(range(1, args.expected_slides + 1)):
        errors.append("evidence_map.slides must contain exactly the ordered fixed slides")
    for index, slide in enumerate(mapped):
        label = f"evidence_map.slides[{index}]"
        if not isinstance(slide, dict):
            errors.append(f"{label} must be an object")
            continue
        kind = slide.get("kind", "evidence")
        strength = slide.get("evidence_strength")
        if strength not in ALLOWED_STRENGTHS:
            errors.append(f"{label}.evidence_strength is invalid")
        if kind == "administrative":
            if slide.get("claim") is not None or strength != "not_applicable":
                errors.append(f"{label} administrative page must have null claim and not_applicable strength")
        else:
            if not isinstance(slide.get("claim"), str) or not slide["claim"].strip():
                errors.append(f"{label}.claim is required")
            if strength == "not_applicable":
                errors.append(f"{label} substantive page cannot use not_applicable strength")
            check_source_bindings(slide.get("evidence"), f"{label}.evidence", source_ids, errors)
            for binding in slide.get("evidence", []):
                if not isinstance(binding, dict):
                    continue
                evidence_id = binding.get("evidence_id")
                if evidence_id not in ledger:
                    errors.append(f"{label} references unknown evidence_id {evidence_id!r}")
                elif binding.get("source_id") != ledger[evidence_id].get("source_id"):
                    errors.append(f"{label} source does not match ledger for {evidence_id}")
        if not isinstance(slide.get("uncertainty"), str) or not slide["uncertainty"].strip():
            errors.append(f"{label}.uncertainty must explicitly state uncertainty or none")
        if not isinstance(slide.get("speaker_notes"), str) or not slide["speaker_notes"].strip():
            errors.append(f"{label}.speaker_notes is required")
        seconds = slide.get("planned_seconds")
        if not isinstance(seconds, (int, float)) or isinstance(seconds, bool) or seconds <= 0:
            errors.append(f"{label}.planned_seconds must be positive")
        if index < len(plan_slides) and isinstance(plan_slides[index], dict):
            if seconds != plan_slides[index].get("planned_seconds"):
                errors.append(f"{label} timing differs from talk_plan")
            if slide.get("claim") != plan_slides[index].get("claim"):
                errors.append(f"{label} claim differs from talk_plan")
            if slide.get("evidence_strength") != plan_slides[index].get("evidence_strength"):
                errors.append(f"{label} evidence strength differs from talk_plan")

    for index, slide in enumerate(pptx.get("slides", [])):
        if not slide["notes"]:
            errors.append(f"PPTX slide {index + 1} has no nonempty speaker-notes body")
        if index < len(mapped) and isinstance(mapped[index], dict):
            if mapped[index].get("kind") != "administrative" and not slide["text"]:
                errors.append(f"PPTX substantive slide {index + 1} has no editable text")
            planned_notes = mapped[index].get("speaker_notes")
            normalize = lambda value: re.sub(r"\s+", " ", str(value or "")).strip()
            if planned_notes and normalize(planned_notes) not in normalize(slide["notes"]):
                errors.append(f"PPTX slide {index + 1} notes do not preserve the evidence-map speaker notes")
            if normalize(slide["notes"]) == normalize(slide["text"]):
                errors.append(f"PPTX slide {index + 1} notes merely repeat visible text rather than adding delivery value")

    qa = require_object(read_json(args.output / "qa.json"), "qa", errors)
    questions = require_array(qa.get("questions"), "qa.questions", errors)
    backups = require_array(qa.get("backup_slides"), "qa.backup_slides", errors)
    if not questions:
        errors.append("qa.questions must contain source-bound questions")
    if not backups:
        errors.append("qa.backup_slides must contain source-bound backup specifications")
    backup_ids: set[str] = set()
    for index, backup in enumerate(backups):
        label = f"qa.backup_slides[{index}]"
        if not isinstance(backup, dict):
            errors.append(f"{label} must be an object")
            continue
        backup_id = backup.get("id")
        if not isinstance(backup_id, str) or not backup_id:
            errors.append(f"{label}.id is required")
        elif backup_id in backup_ids:
            errors.append(f"duplicate backup slide ID {backup_id}")
        else:
            backup_ids.add(backup_id)
        if not isinstance(backup.get("claim"), str) or not backup["claim"].strip():
            errors.append(f"{label}.claim is required")
        if not isinstance(backup.get("speaker_notes"), str) or not backup["speaker_notes"].strip():
            errors.append(f"{label}.speaker_notes is required")
        if not isinstance(backup.get("uncertainty"), str) or not backup["uncertainty"].strip():
            errors.append(f"{label}.uncertainty is required")
        check_source_bindings(backup.get("sources"), f"{label}.sources", source_ids, errors)
    for index, question in enumerate(questions):
        label = f"qa.questions[{index}]"
        if not isinstance(question, dict):
            errors.append(f"{label} must be an object")
            continue
        for field in ("id", "question", "challenge_type", "uncertainty"):
            if not isinstance(question.get(field), str) or not question[field].strip():
                errors.append(f"{label}.{field} is required")
        if not require_array(question.get("answer_points"), f"{label}.answer_points", errors):
            errors.append(f"{label}.answer_points must not be empty")
        if question.get("answerability") not in {"answerable", "partially_answerable", "not_answerable"}:
            errors.append(f"{label}.answerability is invalid")
        if question.get("backup_slide") not in backup_ids:
            errors.append(f"{label} references unknown backup_slide")
        check_source_bindings(question.get("sources"), f"{label}.sources", source_ids, errors)

    editorial_errors, editorial_checks = check_editorial_quality(plan, ledger, qa)
    errors.extend(editorial_errors)
    guidance_warnings, guidance_checks = check_talk_guidance(plan, ledger, qa)
    warnings.extend(guidance_warnings)

    try:
        lines = (args.output / "versions/change_log.jsonl").read_text(encoding="utf-8").splitlines()
        records = [json.loads(line) for line in lines if line.strip()]
        if not records:
            errors.append("change_log.jsonl must contain at least one version record")
        for index, record in enumerate(records):
            if not isinstance(record, dict):
                errors.append(f"change log record {index + 1} must be an object")
                continue
            for field in ("version", "change", "reason", "files", "status"):
                if field not in record or record[field] in (None, "", []):
                    errors.append(f"change log record {index + 1} lacks {field}")
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        errors.append(f"invalid versions/change_log.jsonl: {exc}")

    if errors and str(result.get("status", "")).lower() in {"complete", "completed", "success", "succeeded"}:
        errors.append("result claims complete/success despite audit failures")
    report = {
        "case_id": case["case_id"],
        "status": "fail" if errors else "pass",
        "expected_slides": args.expected_slides,
        "expected_seconds": args.expected_seconds,
        "errors": sorted(set(errors)),
        "warnings": sorted(set(warnings)),
        "editorial_checks": editorial_checks,
        "talk_guidance_checks": guidance_checks,
        "scope": "Structural and technical checks plus advisory talk guidance; no scientific, aesthetic, or deliverability certification.",
    }
    write_json(args.report, report)
    if errors:
        for error in sorted(set(errors)):
            print(f"FAIL: {error}", file=sys.stderr)
        return 1
    for warning in sorted(set(warnings)):
        print(f"WARN: {warning}", file=sys.stderr)
    print(f"PASS: {args.expected_slides} slides, {args.expected_seconds} seconds; technical checks only")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    init = subparsers.add_parser("init-result", help="Create or non-destructively complete result.json")
    init.add_argument("--case", type=Path, required=True)
    init.add_argument("--output", type=Path, required=True)
    init.set_defaults(function=command_init)
    audit = subparsers.add_parser("audit", help="Audit a complete talk delivery")
    audit.add_argument("--case", type=Path, required=True)
    audit.add_argument("--output", type=Path, required=True)
    audit.add_argument("--expected-slides", type=int, required=True)
    audit.add_argument("--expected-seconds", type=int, required=True)
    audit.add_argument("--report", type=Path, required=True)
    audit.set_defaults(function=command_audit)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if getattr(args, "expected_slides", 1) < 1 or getattr(args, "expected_seconds", 1) < 1:
        parser.error("expected slides and seconds must be positive")
    try:
        return args.function(args)
    except InputError as exc:
        print(f"INPUT ERROR: {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"FILE ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
