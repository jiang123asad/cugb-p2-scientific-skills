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
import os
import re
import struct
import sys
import tempfile
import zipfile
import zlib
from decimal import Decimal, InvalidOperation
from pathlib import Path, PurePosixPath
from typing import Any
from xml.etree import ElementTree as ET

P_NS = "http://schemas.openxmlformats.org/presentationml/2006/main"
A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
NS = {"p": P_NS, "a": A_NS, "r": R_NS, "rel": REL_NS}
ALLOWED_STRENGTHS = {"direct", "supported", "inferred", "speculative", "not_applicable"}
STORY_ROLES = {"problem", "gap", "method", "result", "limitation", "conclusion", "context", "interpretation", "other"}
CORE_STORY_ROLES = ("problem", "gap", "method", "result", "limitation", "conclusion")


class InputError(Exception):
    """An input cannot be parsed or inspected."""


def unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON field {key!r}")
        result[key] = value
    return result


def read_json(path: Path) -> Any:
    try:
        with path.open("r", encoding="utf-8") as handle:
            return json.load(handle, object_pairs_hook=unique_object)
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        raise InputError(f"cannot read JSON {path}: {exc}") from exc


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    temp = Path(temporary)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, path)
    finally:
        if temp.exists():
            temp.unlink()


def write_json(path: Path, value: Any) -> None:
    try:
        atomic_write_text(path, json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n")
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


def contract_type_errors(current: Any, contract: Any, prefix: str = "") -> list[str]:
    """Check declared contract types while allowing null unfinished values."""
    if isinstance(contract, list):
        specs = {item.get("name", item.get("field")): item for item in contract if isinstance(item, dict)}
    elif isinstance(contract, dict):
        raw = contract.get("properties", contract.get("fields", contract))
        specs = raw if isinstance(raw, dict) else {}
    else:
        return []
    if not isinstance(current, dict):
        return [f"output_contract value {prefix or 'result'} must be an object"]
    errors: list[str] = []
    type_names = {"string": str, "array": list, "object": dict, "boolean": bool}
    for key, spec in specs.items():
        if not isinstance(key, str) or key not in current or not isinstance(spec, dict):
            continue
        value = current[key]
        path = f"{prefix}.{key}" if prefix else key
        if isinstance(spec.get("properties"), dict) or isinstance(spec.get("fields"), dict):
            errors.extend(contract_type_errors(value, spec, path))
        elif not spec.get("type") and isinstance(value, dict):
            errors.extend(contract_type_errors(value, spec, path))
        if value is None:
            continue
        expected = spec.get("type")
        expected_types = expected if isinstance(expected, list) else [expected]
        if not expected_types or expected_types == [None]:
            continue
        valid = False
        for kind in expected_types:
            if kind == "null" and value is None:
                valid = True
            elif kind == "integer":
                valid = valid or (isinstance(value, int) and not isinstance(value, bool))
            elif kind == "number":
                valid = valid or (isinstance(value, (int, float)) and not isinstance(value, bool))
            elif kind in type_names:
                valid = valid or isinstance(value, type_names[kind])
        if not valid:
            errors.append(f"output_contract field {path} expects type {expected!r}, got {type(value).__name__}")
    return errors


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


def source_key(item: dict[str, Any]) -> tuple[str, str]:
    return (str(item.get("source_id", "")).strip(), re.sub(r"\s+", " ", str(item.get("locator", ""))).strip())


def decimal_seconds(value: Any) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise InvalidOperation
    result = Decimal(str(value))
    if not result.is_finite():
        raise InvalidOperation
    return result


def check_key_numbers(ledger: dict[str, dict[str, Any]], errors: list[str]) -> dict[str, dict[str, Any]]:
    numbers: dict[str, dict[str, Any]] = {}
    for evidence_id, entry in ledger.items():
        items = entry.get("key_numbers", [])
        if not isinstance(items, list):
            errors.append(f"evidence_ledger evidence {evidence_id}.key_numbers must be an array")
            continue
        for index, number in enumerate(items):
            label = f"evidence {evidence_id}.key_numbers[{index}]"
            if not isinstance(number, dict):
                errors.append(f"{label} must be an object")
                continue
            number_id = number.get("number_id")
            if not isinstance(number_id, str) or not number_id.strip():
                errors.append(f"{label}.number_id is required")
                continue
            if number_id in numbers:
                errors.append(f"duplicate key number ID {number_id}")
            for field in ("display", "unit", "conditions"):
                if not isinstance(number.get(field), str) or (field != "unit" and not number[field].strip()):
                    errors.append(f"{label}.{field} is invalid")
            try:
                decimal_seconds(number.get("value"))
            except (InvalidOperation, ValueError):
                errors.append(f"{label}.value must be finite numeric")
            locator = number.get("locator", entry.get("locator"))
            if not isinstance(locator, str) or not locator.strip():
                errors.append(f"{label}.locator must be nonempty or inherited from evidence")
            numbers[number_id] = {**number, "evidence_id": evidence_id, "source_id": entry.get("source_id"), "locator": locator}
    return numbers


def qa_evidence_ids(qa: dict[str, Any], ledger: dict[str, dict[str, Any]]) -> set[str]:
    used: set[str] = set()
    for group in ("questions", "backup_slides"):
        items = qa.get(group, [])
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict) or not isinstance(item.get("sources"), list):
                continue
            for binding in item["sources"]:
                if not isinstance(binding, dict):
                    continue
                evidence_id = binding.get("evidence_id")
                if evidence_id in ledger and source_key(binding) == source_key(ledger[evidence_id]):
                    used.add(evidence_id)
                else:
                    used.update(eid for eid, entry in ledger.items() if source_key(entry) == source_key(binding))
    return used


def narrative_audit(plan: dict[str, Any]) -> tuple[dict[str, Any], list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    slides = plan.get("slides", []) if isinstance(plan.get("slides"), list) else []
    roles: dict[str, list[int]] = {}
    role_seconds: dict[str, Decimal] = {}
    unlabelled: list[int] = []
    for index, slide in enumerate(slides, 1):
        if not isinstance(slide, dict) or slide.get("kind") == "administrative":
            continue
        role = slide.get("story_role")
        if role is None:
            unlabelled.append(index)
            continue
        if role not in STORY_ROLES:
            errors.append(f"talk_plan.slides[{index - 1}].story_role {role!r} is invalid")
            continue
        roles.setdefault(role, []).append(index)
        try:
            role_seconds[role] = role_seconds.get(role, Decimal(0)) + decimal_seconds(slide.get("planned_seconds"))
        except (InvalidOperation, ValueError):
            pass
    explained: set[str] = set()
    gaps = plan.get("story_gaps", [])
    if not isinstance(gaps, list):
        errors.append("talk_plan.story_gaps must be an array when supplied")
        gaps = []
    for index, gap in enumerate(gaps):
        if not isinstance(gap, dict) or gap.get("role") not in CORE_STORY_ROLES or not isinstance(gap.get("reason"), str) or not gap["reason"].strip():
            errors.append(f"talk_plan.story_gaps[{index}] needs a core role and concrete reason")
            continue
        if gap["role"] in roles:
            errors.append(f"talk_plan.story_gaps[{index}] role {gap['role']} is also assigned to slides {roles[gap['role']]}")
        explained.add(gap["role"])
    missing = [role for role in CORE_STORY_ROLES if role not in roles and role not in explained]
    if unlabelled:
        warnings.append("Substantive slides lack story_role labels: " + ", ".join(map(str, unlabelled)))
    if missing:
        warnings.append("Core narrative roles are neither present nor explicitly explained in story_gaps: " + ", ".join(missing))
    return ({
        "chain": [{"slide": index, "story_role": slide.get("story_role"), "claim": slide.get("claim")}
                  for index, slide in enumerate(slides, 1) if isinstance(slide, dict)],
        "role_slides": roles,
        "role_seconds": {role: str(value) for role, value in sorted(role_seconds.items())},
        "unlabelled_substantive_slides": unlabelled,
        "unexplained_missing_core_roles": missing,
        "scope": "Explicit narrative labels and timing only; no semantic or scientific certification.",
    }, errors, warnings)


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


def check_source_bindings(bindings: Any, label: str, source_ids: set[str], errors: list[str], ledger: dict[str, dict[str, Any]] | None = None) -> None:
    items = require_array(bindings, label, errors)
    if not items:
        errors.append(f"{label} must contain at least one source")
    ledger_keys = {source_key(entry) for entry in (ledger or {}).values()}
    for index, binding in enumerate(items):
        item_label = f"{label}[{index}]"
        if not isinstance(binding, dict):
            errors.append(f"{item_label} must be an object")
            continue
        if binding.get("source_id") not in source_ids:
            errors.append(f"{item_label} has unknown source_id {binding.get('source_id')!r}")
        if not isinstance(binding.get("locator"), str) or not binding["locator"].strip():
            errors.append(f"{item_label}.locator is required")
        if ledger is not None:
            evidence_id = binding.get("evidence_id")
            if evidence_id is not None:
                entry = ledger.get(evidence_id)
                if entry is None:
                    errors.append(f"{item_label} references unknown evidence_id {evidence_id!r}")
                elif source_key(binding) != source_key(entry):
                    errors.append(f"{item_label} source/locator does not exactly match ledger evidence {evidence_id}")
            elif source_key(binding) not in ledger_keys:
                errors.append(f"{item_label} source/locator is absent from the evidence ledger")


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
    included: set[str] = set()
    kinds = set()
    for index, decision in enumerate(decisions):
        if not isinstance(decision, dict):
            continue
        kinds.add(decision.get("decision"))
        if decision.get("decision") == "excluded":
            ids = decision.get("evidence_ids", [])
            if isinstance(ids, list):
                excluded.update(eid for eid in ids if isinstance(eid, str))
        elif decision.get("decision") == "included":
            ids = decision.get("evidence_ids", [])
            if isinstance(ids, list):
                included.update(eid for eid in ids if isinstance(eid, str))
        rationale = decision.get("rationale")
        if not isinstance(rationale, str) or len(rationale.strip()) < 5:
            buckets["audience_goal_fit"].append(f"editorial decision {index + 1} lacks a concrete rationale")
    if not {"included", "excluded"}.issubset(kinds):
        buckets["inclusion_exclusion"].append("both included and excluded editorial decisions are required")
    all_used = used | qa_evidence_ids(qa, ledger)
    contradictions = sorted(all_used & excluded)
    if contradictions:
        buckets["inclusion_exclusion"].append("evidence is both used and excluded: " + ", ".join(contradictions))
    unaccounted = sorted(set(ledger) - all_used - excluded)
    if unaccounted:
        buckets["inclusion_exclusion"].append("unused evidence lacks main-slide/Q&A use or explicit exclusion: " + ", ".join(unaccounted))
    not_included = sorted(all_used - included)
    if not_included:
        buckets["inclusion_exclusion"].append("used evidence lacks an included decision: " + ", ".join(not_included))
    unused_inclusions = sorted(included - all_used)
    if unused_inclusions:
        buckets["inclusion_exclusion"].append("included evidence has no main-slide/Q&A/backup use: " + ", ".join(unused_inclusions))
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
    errors.extend(contract_type_errors(result, case["output_contract"]))

    required_files = [
        "presentation.pptx", "presentation.pdf", "source_inventory.json",
        "evidence_ledger.json", "evidence_map.json", "evidence_matrix.json", "talk_plan.json",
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
    key_numbers = check_key_numbers(ledger, errors)
    plan = require_object(read_json(args.output / "talk_plan.json"), "talk_plan", errors)
    narrative, narrative_errors, narrative_warnings = narrative_audit(plan)
    errors.extend(narrative_errors)
    warnings.extend(narrative_warnings)
    if plan.get("case_id") != case["case_id"]:
        errors.append("talk_plan.case_id does not exactly match case.json")
    constraints = require_object(plan.get("constraints"), "talk_plan.constraints", errors)
    for field in ("audience", "goal"):
        if not isinstance(constraints.get(field), str) or not constraints[field].strip():
            errors.append(f"talk_plan.constraints.{field} is required")
    if isinstance(constraints.get("slide_count"), bool) or constraints.get("slide_count") != args.expected_slides:
        errors.append("talk_plan.constraints.slide_count differs from fixed slide count")
    try:
        total_seconds = decimal_seconds(constraints.get("total_seconds"))
    except (InvalidOperation, ValueError):
        total_seconds = Decimal(-1)
    if total_seconds != decimal_seconds(args.expected_seconds):
        errors.append("talk_plan.constraints.total_seconds differs from fixed seconds")
    plan_slides = require_array(plan.get("slides"), "talk_plan.slides", errors)
    if [item.get("slide") if isinstance(item, dict) else None for item in plan_slides] != list(range(1, args.expected_slides + 1)):
        errors.append("talk_plan.slides must contain exactly the ordered fixed slides")
    planned_total = Decimal(0)
    plan_number_ids: dict[int, set[str]] = {}
    for index, slide in enumerate(plan_slides):
        if not isinstance(slide, dict):
            errors.append(f"talk_plan.slides[{index}] must be an object")
            continue
        try:
            seconds = decimal_seconds(slide.get("planned_seconds"))
            if seconds <= 0:
                raise InvalidOperation
            planned_total += seconds
        except (InvalidOperation, ValueError):
            errors.append(f"talk_plan.slides[{index}].planned_seconds must be positive finite numeric")
        for field in ("audience_reason", "transition"):
            if not isinstance(slide.get(field), str) or not slide[field].strip():
                errors.append(f"talk_plan.slides[{index}].{field} is required")
        evidence_ids = require_array(slide.get("evidence_ids"), f"talk_plan.slides[{index}].evidence_ids", errors)
        if len(set(x for x in evidence_ids if isinstance(x, str))) != len(evidence_ids):
            errors.append(f"talk_plan.slides[{index}].evidence_ids contains duplicates or non-string values")
        visual = slide.get("visual")
        if visual is not None and not isinstance(visual, dict):
            errors.append(f"talk_plan.slides[{index}].visual must be an object")
            visual = {}
        if isinstance(visual, dict) and visual:
            if any(visual.get(field) is not None for field in ("source_id", "locator", "evidence_id")):
                visual_eid = visual.get("evidence_id")
                if visual_eid is not None:
                    entry = ledger.get(visual_eid)
                    if entry is None:
                        errors.append(f"talk_plan.slides[{index}].visual references unknown evidence_id {visual_eid!r}")
                    elif source_key(visual) != source_key(entry):
                        errors.append(f"talk_plan.slides[{index}].visual source/locator differs from ledger evidence {visual_eid}")
                    if visual_eid not in evidence_ids:
                        errors.append(f"talk_plan.slides[{index}].visual evidence ID is not in slide evidence_ids")
                elif not any(source_key(visual) == source_key(ledger[eid]) for eid in evidence_ids if eid in ledger):
                    errors.append(f"talk_plan.slides[{index}].visual does not exactly match this slide's ledger evidence")
            elif slide.get("kind") != "administrative" and visual.get("path"):
                errors.append(f"talk_plan.slides[{index}].visual.path lacks a ledger source/locator")
        expected_numbers = {number_id for number_id, number in key_numbers.items() if number["evidence_id"] in evidence_ids}
        raw_number_ids = slide.get("number_ids", sorted(expected_numbers))
        if not isinstance(raw_number_ids, list) or any(not isinstance(x, str) for x in raw_number_ids):
            errors.append(f"talk_plan.slides[{index}].number_ids must be an array of strings")
            raw_number_ids = []
        if len(set(raw_number_ids)) != len(raw_number_ids):
            errors.append(f"talk_plan.slides[{index}].number_ids contains duplicates")
        selected_numbers = set(raw_number_ids)
        plan_number_ids[index] = selected_numbers
        if selected_numbers - set(key_numbers):
            errors.append(f"talk_plan.slides[{index}] references unknown key numbers: " + ", ".join(sorted(selected_numbers - set(key_numbers))))
        if expected_numbers - selected_numbers:
            errors.append(f"talk_plan.slides[{index}] omits designated key numbers: " + ", ".join(sorted(expected_numbers - selected_numbers)))
        misplaced = [number_id for number_id in selected_numbers & set(key_numbers) if key_numbers[number_id]["evidence_id"] not in evidence_ids]
        if misplaced:
            errors.append(f"talk_plan.slides[{index}] selects key numbers without their evidence: " + ", ".join(sorted(misplaced)))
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
    if planned_total != decimal_seconds(args.expected_seconds):
        errors.append(f"talk plan seconds sum to {planned_total}; expected {args.expected_seconds}")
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
        decision_ids = decision.get("evidence_ids", [])
        if not isinstance(decision_ids, list) or any(not isinstance(x, str) for x in decision_ids):
            errors.append(f"talk_plan.decisions[{index}].evidence_ids must be an array of strings")
        else:
            unknown = sorted(set(decision_ids) - set(ledger))
            if unknown:
                errors.append(f"talk_plan.decisions[{index}] references unknown evidence IDs: " + ", ".join(unknown))
            if len(set(decision_ids)) != len(decision_ids):
                errors.append(f"talk_plan.decisions[{index}].evidence_ids contains duplicates")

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
            if slide.get("claim") is not None or strength != "not_applicable" or slide.get("evidence"):
                errors.append(f"{label} administrative page must have null claim, empty evidence, and not_applicable strength")
        else:
            if not isinstance(slide.get("claim"), str) or not slide["claim"].strip():
                errors.append(f"{label}.claim is required")
            if strength == "not_applicable":
                errors.append(f"{label} substantive page cannot use not_applicable strength")
            check_source_bindings(slide.get("evidence"), f"{label}.evidence", source_ids, errors, ledger)
            for binding in (slide.get("evidence", []) if isinstance(slide.get("evidence"), list) else []):
                if not isinstance(binding, dict):
                    continue
                evidence_id = binding.get("evidence_id")
                if evidence_id not in ledger:
                    errors.append(f"{label} references unknown evidence_id {evidence_id!r}")
                elif binding.get("source_id") != ledger[evidence_id].get("source_id"):
                    errors.append(f"{label} source does not match ledger for {evidence_id}")
        map_numbers = require_array(slide.get("key_numbers"), f"{label}.key_numbers", errors)
        map_number_ids = [number.get("number_id") for number in map_numbers if isinstance(number, dict)]
        if any(not isinstance(number_id, str) for number_id in map_number_ids) or len(map_number_ids) != len(map_numbers):
            errors.append(f"{label}.key_numbers must contain objects with string number_id values")
        elif set(map_number_ids) != plan_number_ids.get(index, set()) or len(set(map_number_ids)) != len(map_number_ids):
            errors.append(f"{label}.key_numbers IDs differ from talk_plan or contain duplicates")
        for number in map_numbers:
            if not isinstance(number, dict):
                errors.append(f"{label}.key_numbers contains a non-object")
                continue
            expected = key_numbers.get(number.get("number_id"))
            if expected is None:
                continue
            for field in ("evidence_id", "source_id", "locator", "display", "unit", "conditions", "value"):
                if number.get(field) != expected.get(field):
                    errors.append(f"{label} key number {number.get('number_id')} field {field} differs from ledger")
        map_visual = slide.get("visual")
        if index < len(plan_slides) and isinstance(plan_slides[index], dict):
            plan_slide = plan_slides[index]
            plan_evidence_ids = plan_slide.get("evidence_ids", [])
            map_evidence_ids = [binding.get("evidence_id") for binding in slide.get("evidence", []) if isinstance(binding, dict)] if isinstance(slide.get("evidence"), list) else []
            if map_evidence_ids != plan_evidence_ids:
                errors.append(f"{label} ordered evidence_ids differ from talk_plan")
            if "action_title" in plan_slide:
                raw_title = plan_slide.get("action_title")
            elif plan_slide.get("claim") is not None:
                raw_title = plan_slide.get("claim")
            else:
                raw_title = plan_slide.get("title", "")
            expected_title = re.sub(r"\s+", " ", str(raw_title or "")).strip()
            if slide.get("action_title") != expected_title:
                errors.append(f"{label}.action_title differs from talk_plan")
            plan_visual = plan_slide.get("visual")
            for field in ("evidence_id", "source_id", "locator", "use", "pointer", "path"):
                expected_value = plan_visual.get(field) if isinstance(plan_visual, dict) else None
                actual_value = map_visual.get(field) if isinstance(map_visual, dict) else None
                if actual_value != expected_value:
                    errors.append(f"{label}.visual.{field} differs from talk_plan")
        if not isinstance(slide.get("uncertainty"), str) or not slide["uncertainty"].strip():
            errors.append(f"{label}.uncertainty must explicitly state uncertainty or none")
        if not isinstance(slide.get("speaker_notes"), str) or not slide["speaker_notes"].strip():
            errors.append(f"{label}.speaker_notes is required")
        try:
            map_seconds = decimal_seconds(slide.get("planned_seconds"))
            if map_seconds <= 0:
                raise InvalidOperation
        except (InvalidOperation, ValueError):
            errors.append(f"{label}.planned_seconds must be positive finite numeric")
            map_seconds = Decimal(0)
        if index < len(plan_slides) and isinstance(plan_slides[index], dict):
            try:
                plan_seconds = decimal_seconds(plan_slides[index].get("planned_seconds"))
            except (InvalidOperation, ValueError):
                plan_seconds = Decimal(-1)
            if map_seconds != plan_seconds:
                errors.append(f"{label} timing differs from talk_plan")
            if slide.get("claim") != plan_slides[index].get("claim"):
                errors.append(f"{label} claim differs from talk_plan")
            if slide.get("evidence_strength") != plan_slides[index].get("evidence_strength"):
                errors.append(f"{label} evidence strength differs from talk_plan")
            if slide.get("story_role") != plan_slides[index].get("story_role"):
                errors.append(f"{label} story_role differs from talk_plan")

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
            for number_id in sorted(plan_number_ids.get(index, set()) & set(key_numbers)):
                display = key_numbers[number_id].get("display")
                if isinstance(display, str) and display.strip() and display not in slide["text"]:
                    errors.append(f"PPTX slide {index + 1} omits visible key number {number_id} display {display!r}")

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
        check_source_bindings(backup.get("sources"), f"{label}.sources", source_ids, errors, ledger)
    question_ids: set[str] = set()
    for index, question in enumerate(questions):
        label = f"qa.questions[{index}]"
        if not isinstance(question, dict):
            errors.append(f"{label} must be an object")
            continue
        for field in ("id", "question", "challenge_type", "uncertainty"):
            if not isinstance(question.get(field), str) or not question[field].strip():
                errors.append(f"{label}.{field} is required")
        question_id = question.get("id")
        if isinstance(question_id, str) and question_id.strip():
            if question_id in question_ids:
                errors.append(f"duplicate Q&A question ID {question_id}")
            question_ids.add(question_id)
        if not require_array(question.get("answer_points"), f"{label}.answer_points", errors):
            errors.append(f"{label}.answer_points must not be empty")
        if question.get("answerability") not in {"answerable", "partially_answerable", "not_answerable"}:
            errors.append(f"{label}.answerability is invalid")
        if question.get("backup_slide") not in backup_ids:
            errors.append(f"{label} references unknown backup_slide")
        check_source_bindings(question.get("sources"), f"{label}.sources", source_ids, errors, ledger)

    matrix = require_object(read_json(args.output / "evidence_matrix.json"), "evidence_matrix", errors)
    matrix_slides = require_array(matrix.get("slides"), "evidence_matrix.slides", errors)
    if matrix_slides != mapped:
        errors.append("evidence_matrix.slides is stale or differs exactly from evidence_map.slides")
    coverage = require_object(matrix.get("evidence_coverage"), "evidence_matrix.evidence_coverage", errors)
    if set(coverage) != set(ledger):
        errors.append("evidence_matrix.evidence_coverage keys do not exactly match ledger evidence IDs")
    for evidence_id, entry in ledger.items():
        record = coverage.get(evidence_id)
        if not isinstance(record, dict):
            continue
        expected_main = [slide.get("slide") for slide in mapped if isinstance(slide, dict) and any(isinstance(binding, dict) and binding.get("evidence_id") == evidence_id for binding in (slide.get("evidence", []) if isinstance(slide.get("evidence"), list) else []))]
        if record.get("main_slides") != expected_main:
            errors.append(f"evidence_matrix reverse coverage for {evidence_id} has wrong main_slides")
        if record.get("source_id") != entry.get("source_id") or source_key(record) != source_key(entry):
            errors.append(f"evidence_matrix reverse coverage for {evidence_id} has wrong source/locator")
        for group, field in (("questions", "qa_questions"), ("backup_slides", "backup_slides")):
            expected_ids: list[Any] = []
            for item in qa.get(group, []):
                if not isinstance(item, dict) or not isinstance(item.get("sources"), list):
                    continue
                matched = any(isinstance(binding, dict) and ((binding.get("evidence_id") == evidence_id and source_key(binding) == source_key(entry)) or (binding.get("evidence_id") is None and source_key(binding) == source_key(entry))) for binding in item["sources"])
                if matched:
                    expected_ids.append(item.get("id"))
            if record.get(field) != expected_ids:
                errors.append(f"evidence_matrix reverse coverage for {evidence_id} has wrong {field}")
        expected_decisions = [{"decision": decision.get("decision"), "disposition": decision.get("disposition")} for decision in decisions if isinstance(decision, dict) and evidence_id in (decision.get("evidence_ids", []) if isinstance(decision.get("evidence_ids"), list) else [])]
        if record.get("editorial_dispositions") != expected_decisions:
            errors.append(f"evidence_matrix reverse coverage for {evidence_id} has wrong editorial_dispositions")

    editorial_errors, editorial_checks = check_editorial_quality(plan, ledger, qa)
    errors.extend(editorial_errors)

    try:
        lines = (args.output / "versions/change_log.jsonl").read_text(encoding="utf-8").splitlines()
        records = [json.loads(line, object_pairs_hook=unique_object) for line in lines if line.strip()]
        if not records:
            errors.append("change_log.jsonl must contain at least one version record")
        for index, record in enumerate(records):
            if not isinstance(record, dict):
                errors.append(f"change log record {index + 1} must be an object")
                continue
            for field in ("version", "change", "reason", "files", "status"):
                if field not in record or record[field] in (None, "", []):
                    errors.append(f"change log record {index + 1} lacks {field}")
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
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
        "narrative_audit": narrative,
        "scope": "Structural and technical checks only; no scientific or aesthetic certification.",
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
