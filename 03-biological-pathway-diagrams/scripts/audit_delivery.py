#!/usr/bin/env python3
"""Audit a biological pathway delivery without claiming visual inspection.

Runs the bundled strict validators, reconciles the original output contract,
records artifact hashes and coverage, and optionally incorporates a real visual
inspection record. Standard library only; no rendering or scientific inference.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import struct
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
VISUAL_KEYS = (
    "text_fit", "overlap", "direction", "compartments", "markers", "legend", "exports"
)
VISUAL_PASS = {"pass", "passed", "not_applicable"}
VISUAL_RECORDED = {"inspected", "passed", "passed_with_limitations", "partial", "failed"}


class AuditError(Exception):
    pass


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def load_json(path: Path) -> Any:
    try:
        with path.open("r", encoding="utf-8-sig") as handle:
            return json.load(handle)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise AuditError(f"cannot read JSON {path}: {exc}") from exc


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(value, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def run_command(command: Sequence[str]) -> Dict[str, Any]:
    started = time.monotonic()
    try:
        completed = subprocess.run(
            list(command), text=True, encoding="utf-8", errors="replace",
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=180, check=False,
        )
        return {
            "command": list(command), "returncode": completed.returncode,
            "status": "pass" if completed.returncode == 0 else "fail",
            "stdout": completed.stdout[-8000:], "stderr": completed.stderr[-8000:],
            "seconds": round(time.monotonic() - started, 3),
        }
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {
            "command": list(command), "returncode": None, "status": "fail",
            "stdout": "", "stderr": str(exc), "seconds": round(time.monotonic() - started, 3),
        }


def artifact(path: Optional[Path], role: str) -> Optional[Dict[str, Any]]:
    if path is None:
        return None
    record: Dict[str, Any] = {"role": role, "path": str(path), "exists": path.is_file()}
    if not path.is_file():
        record["error"] = "file does not exist or is not a regular file"
        return record
    try:
        data = path.read_bytes()
        record.update({"bytes": len(data), "sha256": sha256(path)})
        if role == "png":
            record["signature_valid"] = data.startswith(PNG_SIGNATURE)
            if record["signature_valid"] and len(data) >= 24 and data[12:16] == b"IHDR":
                width, height = struct.unpack(">II", data[16:24])
                record["pixel_dimensions"] = [width, height]
        elif role == "pdf":
            record["header_valid"] = data.startswith(b"%PDF-")
            record["eof_present"] = b"%%EOF" in data[-2048:]
    except OSError as exc:
        record["error"] = str(exc)
    return record


def contract_descriptors(contract: Any) -> Dict[str, Any]:
    if isinstance(contract, list):
        fields: Dict[str, Any] = {}
        for item in contract:
            if isinstance(item, str) and item:
                fields[item] = None
            elif isinstance(item, dict):
                name = item.get("name", item.get("key", item.get("id")))
                if isinstance(name, str) and name:
                    fields[name] = item
        return fields
    if isinstance(contract, dict):
        if isinstance(contract.get("properties"), dict):
            return dict(contract["properties"])
        if isinstance(contract.get("fields"), dict):
            return dict(contract["fields"])
        if isinstance(contract.get("fields"), list):
            return contract_descriptors(contract["fields"])
        if contract and not set(contract).issubset({"description", "title", "version"}):
            return {key: value for key, value in contract.items() if key not in {"type", "required", "additionalProperties"}}
    return {}


def contract_fields(contract: Any) -> List[str]:
    return list(contract_descriptors(contract))


def json_type_matches(value: Any, kind: str) -> bool:
    return {
        "string": isinstance(value, str),
        "number": isinstance(value, (int, float)) and not isinstance(value, bool),
        "integer": isinstance(value, int) and not isinstance(value, bool),
        "boolean": isinstance(value, bool),
        "array": isinstance(value, list),
        "object": isinstance(value, dict),
        "null": value is None,
    }.get(kind, True)


def validate_contract_value(value: Any, descriptor: Any, trail: str, errors: List[str]) -> None:
    if isinstance(descriptor, str):
        descriptor = {"type": descriptor} if descriptor in {"string", "number", "integer", "boolean", "array", "object", "null"} else {}
    if not isinstance(descriptor, dict):
        return
    kind = descriptor.get("type")
    if isinstance(kind, list):
        if not any(json_type_matches(value, str(candidate)) for candidate in kind):
            errors.append(f"{trail} does not match any declared type {kind}")
        kind = None
    if isinstance(kind, str) and not json_type_matches(value, kind):
        errors.append(f"{trail} has type {type(value).__name__}, expected {kind}")
        return
    enum = descriptor.get("enum")
    if isinstance(enum, list) and value not in enum:
        errors.append(f"{trail} is not in the declared enum")
    if kind == "object" and isinstance(value, dict):
        properties = descriptor.get("properties", {})
        required = descriptor.get("required", [])
        if isinstance(required, list):
            for name in required:
                if isinstance(name, str) and name not in value:
                    errors.append(f"{trail} lacks required property {name}")
        if isinstance(properties, dict):
            for name, child in properties.items():
                if name in value:
                    validate_contract_value(value[name], child, f"{trail}.{name}", errors)
    if kind == "array" and isinstance(value, list) and isinstance(descriptor.get("items"), dict):
        for index, item in enumerate(value):
            validate_contract_value(item, descriptor["items"], f"{trail}[{index}]", errors)


def reconcile_contract(case_path: Optional[Path], result_path: Optional[Path]) -> Dict[str, Any]:
    if case_path is None and result_path is None:
        return {"status": "not_checked", "reason": "case and result were not supplied"}
    errors: List[str] = []
    case: Any = None
    result: Any = None
    try:
        if case_path is not None:
            case = load_json(case_path)
        if result_path is not None:
            result = load_json(result_path)
    except AuditError as exc:
        return {"status": "fail", "errors": [str(exc)]}
    if not isinstance(case, dict) or not isinstance(case.get("case_id"), str):
        errors.append("case.json lacks a nonempty case_id")
    if not isinstance(result, dict):
        errors.append("result.json must be an object")
        return {"status": "fail", "errors": errors}
    if isinstance(case, dict):
        expected = case.get("case_id")
        if result.get("case_id") != expected:
            errors.append("result case_id does not exactly match case.json")
        if "output_contract" not in case:
            errors.append("case.json lacks output_contract")
            descriptors: Dict[str, Any] = {}
        else:
            descriptors = contract_descriptors(case["output_contract"])
        fields = list(descriptors)
        if "output_contract" in case and not fields:
            errors.append("could not extract any original output_contract fields")
        missing = [field for field in fields if field not in result]
        if missing:
            errors.append("result.json lacks original output_contract fields: " + ", ".join(missing))
        for field in fields:
            if field in result:
                validate_contract_value(result[field], descriptors[field], field, errors)
    else:
        errors.append("case.json was not supplied; exact case_id and original fields cannot be checked")
    return {
        "status": "pass" if not errors else "fail", "errors": errors,
        "case_id": result.get("case_id"), "declared_status": result.get("status"),
        "original_fields_checked": contract_fields(case.get("output_contract")) if isinstance(case, dict) else [],
    }


def coverage(ir: Dict[str, Any], svg: Path) -> Dict[str, Any]:
    entities = ir.get("entities", []) if isinstance(ir.get("entities"), list) else []
    edges = ir.get("edges", []) if isinstance(ir.get("edges"), list) else []
    mappings = ir.get("visual_mappings", []) if isinstance(ir.get("visual_mappings"), list) else []
    topology = ir.get("topology", {}) if isinstance(ir.get("topology"), dict) else {}
    errors: List[str] = []
    try:
        root = ET.parse(svg).getroot()
        ids = {element.get("id") for element in root.iter() if element.get("id")}
    except (OSError, ET.ParseError) as exc:
        return {"status": "fail", "errors": [f"cannot parse SVG for coverage: {exc}"]}
    missing_entities = [entity.get("id") for entity in entities if f"entity-{entity.get('id')}" not in ids]
    missing_edges = [edge.get("id") for edge in edges if f"edge-{edge.get('id')}" not in ids]
    legend_items = [item for mapping in mappings for item in mapping.get("legend_items", [])]
    missing_legend = [item.get("id") for item in legend_items if f"legend-item-{item.get('id')}" not in ids]
    if missing_entities:
        errors.append("SVG lacks entity groups: " + ", ".join(str(item) for item in missing_entities))
    if missing_edges:
        errors.append("SVG lacks edge groups: " + ", ".join(str(item) for item in missing_edges))
    if missing_legend:
        errors.append("SVG lacks legend groups: " + ", ".join(str(item) for item in missing_legend))
    return {
        "status": "pass" if not errors else "fail", "errors": errors,
        "entities_total": len(entities), "edges_total": len(edges),
        "locations_total": len(ir.get("locations", [])),
        "sources_total": len(ir.get("sources", [])),
        "visual_mappings_total": len(mappings), "legend_items_total": len(legend_items),
        "main_path_edges_total": len(topology.get("main_path", [])),
        "branches_total": len(topology.get("branches", [])),
        "feedback_loops_total": len(topology.get("feedback_loops", [])),
        "open_uncertainties_total": sum(
            1 for item in ir.get("uncertainties", []) if item.get("status") == "open"
        ),
        "entity_kinds": sorted({str(entity.get("kind")) for entity in entities}),
        "edge_kinds": sorted({str(edge.get("kind")) for edge in edges}),
        "missing_entity_groups": missing_entities,
        "missing_edge_groups": missing_edges,
        "missing_legend_groups": missing_legend,
    }


def edit_fidelity(original: Optional[Path], revised: Path) -> Dict[str, Any]:
    if original is None:
        return {"status": "not_applicable", "reason": "no original SVG supplied"}
    try:
        old_root = ET.parse(original).getroot()
        new_root = ET.parse(revised).getroot()
    except (OSError, ET.ParseError) as exc:
        return {"status": "fail", "errors": [str(exc)]}
    old_ids = {element.get("id") for element in old_root.iter() if element.get("id")}
    new_ids = {element.get("id") for element in new_root.iter() if element.get("id")}
    return {
        "status": "informational",
        "original_sha256": sha256(original), "revised_sha256": sha256(revised),
        "original_ids": len(old_ids), "revised_ids": len(new_ids),
        "preserved_ids": sorted(old_ids & new_ids),
        "added_ids": sorted(new_ids - old_ids), "removed_ids": sorted(old_ids - new_ids),
        "note": "Removed IDs require explicit, evidence-backed change records; this comparison does not authorize removal.",
    }


def visual_record(path: Optional[Path], svg: Path, png: Optional[Path], pdf: Optional[Path]) -> Dict[str, Any]:
    if path is None:
        return {
            "status": "not_recorded",
            "error": "No visual inspection record supplied; automated checks cannot certify visual quality.",
        }
    try:
        record = load_json(path)
    except AuditError as exc:
        return {"status": "fail", "errors": [str(exc)]}
    errors: List[str] = []
    if not isinstance(record, dict):
        return {"status": "fail", "errors": ["visual inspection record must be an object"]}
    status = record.get("status")
    if status not in VISUAL_RECORDED:
        errors.append("visual inspection status must be inspected/passed/passed_with_limitations/partial/failed")
    if not isinstance(record.get("inspector"), str) or not record.get("inspector"):
        errors.append("visual inspection requires a nonempty inspector (agent or human)")
    observations = record.get("observations")
    if not isinstance(observations, dict):
        errors.append("visual inspection requires observations")
        observations = {}
    normalized: Dict[str, Any] = {}
    for key in VISUAL_KEYS:
        value = observations.get(key)
        if not isinstance(value, dict):
            errors.append(f"visual observation {key} is missing")
            continue
        state = value.get("status")
        note = value.get("note")
        if state not in VISUAL_PASS | {"fail", "limited"}:
            errors.append(f"visual observation {key} has invalid status")
        if not isinstance(note, str) or not note.strip():
            errors.append(f"visual observation {key} requires a concrete note")
        normalized[key] = {"status": state, "note": note}
    expected_paths = {str(svg.resolve())}
    if png is not None:
        expected_paths.add(str(png.resolve()))
    if pdf is not None:
        expected_paths.add(str(pdf.resolve()))
    inspected = record.get("artifacts")
    if not isinstance(inspected, list) or not inspected:
        errors.append("visual inspection must list the actual artifacts opened")
        inspected_paths: set[str] = set()
    else:
        inspected_paths = {str(Path(str(item)).resolve()) for item in inspected}
        missing = sorted(expected_paths - inspected_paths)
        if missing:
            errors.append("visual inspection did not list: " + ", ".join(missing))
    has_failure = status == "failed" or any(
        value.get("status") == "fail" for value in normalized.values()
    )
    has_limitations = status in {"partial", "passed_with_limitations"} or any(
        value.get("status") == "limited" for value in normalized.values()
    )
    visual_status = "fail" if errors or has_failure else (
        "recorded_with_limitations" if has_limitations else "recorded"
    )
    return {
        "status": visual_status,
        "declared_status": status, "inspector": record.get("inspector"),
        "inspected_artifacts": sorted(inspected_paths), "observations": normalized,
        "limitations": record.get("limitations", []), "errors": errors,
        "note": "This is an externally supplied observation record; the audit script did not view the images.",
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ir", type=Path, required=True)
    parser.add_argument("--svg", type=Path, required=True)
    parser.add_argument("--png", type=Path)
    parser.add_argument("--pdf", type=Path)
    parser.add_argument("--case", type=Path, required=True)
    parser.add_argument("--result", type=Path, required=True)
    parser.add_argument("--visual-inspection", type=Path)
    parser.add_argument("--original-svg", type=Path)
    parser.add_argument("--expect-width")
    parser.add_argument("--expect-height")
    parser.add_argument("--png-size", help="WIDTHxHEIGHT")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)

    scripts = Path(__file__).resolve().parent
    report: Dict[str, Any] = {
        "schema_version": "pathway-delivery-audit/1.0", "generated_at": utc_now(),
        "automated_checks_only": True,
        "limitations": [
            "No source text, biological truth, aesthetic quality or visual appearance was assessed by this script.",
            "A visual inspection record is evidence supplied by the runtime agent, not an automated image analysis.",
        ],
    }
    try:
        ir = load_json(args.ir)
        if not isinstance(ir, dict):
            raise AuditError("IR must be a JSON object")
        ir_command = [sys.executable, str(scripts / "validate_ir.py"), str(args.ir), "--strict"]
        svg_command = [sys.executable, str(scripts / "validate_svg.py"), str(args.svg), "--ir", str(args.ir)]
        if args.png:
            svg_command.extend(["--png", str(args.png)])
        if args.pdf:
            svg_command.extend(["--pdf", str(args.pdf)])
        if args.expect_width:
            svg_command.extend(["--expect-width", args.expect_width])
        if args.expect_height:
            svg_command.extend(["--expect-height", args.expect_height])
        if args.png_size:
            svg_command.extend(["--png-size", args.png_size])
        report["ir_validation"] = run_command(ir_command)
        report["svg_validation"] = run_command(svg_command)
        report["coverage"] = coverage(ir, args.svg)
        report["contract"] = reconcile_contract(args.case, args.result)
        report["visual_inspection"] = visual_record(args.visual_inspection, args.svg, args.png, args.pdf)
        report["edit_fidelity"] = edit_fidelity(args.original_svg, args.svg)
        report["artifacts"] = [
            value for value in (
                artifact(args.svg, "svg"), artifact(args.png, "png"), artifact(args.pdf, "pdf"),
                artifact(args.ir, "ir"), artifact(args.result, "result"),
                artifact(args.visual_inspection, "visual_inspection"),
            ) if value is not None
        ]
        sibling_records = []
        for role, filename in (
            ("source_map", "source_map.json"), ("versions", "versions.json"),
            ("change_log", "change_log.json"), ("export_checks", "export_checks.json"),
        ):
            candidate = args.svg.parent / filename
            record = artifact(candidate, role)
            if record is not None:
                sibling_records.append(record)
        report["traceability_records"] = sibling_records
        automated_errors = []
        for key in ("ir_validation", "svg_validation", "coverage", "contract"):
            if report[key].get("status") != "pass":
                automated_errors.append(key)
        for record in report["artifacts"]:
            if not record.get("exists") or record.get("error"):
                automated_errors.append(f"artifact:{record.get('role')}")
        if args.png and report["artifacts"]:
            png_record = next(record for record in report["artifacts"] if record["role"] == "png")
            if not png_record.get("signature_valid"):
                automated_errors.append("png_signature")
        if args.pdf:
            pdf_record = next(record for record in report["artifacts"] if record["role"] == "pdf")
            if not pdf_record.get("header_valid") or not pdf_record.get("eof_present"):
                automated_errors.append("pdf_container")
        visual_status = report["visual_inspection"].get("status")
        report["automated_status"] = "pass" if not automated_errors else "fail"
        report["automated_failures"] = sorted(set(automated_errors))
        if automated_errors:
            report["overall_status"] = "failed"
        elif visual_status == "recorded":
            report["overall_status"] = "verified_with_recorded_visual_inspection"
        elif visual_status == "recorded_with_limitations":
            report["overall_status"] = "automated_passed_visual_limitations_recorded"
        elif visual_status == "fail":
            report["overall_status"] = "visual_inspection_failed"
        else:
            report["overall_status"] = "automated_passed_visual_inspection_pending"
        report["rubric_evidence"] = {
            "task_completion": {"status": report["automated_status"], "evidence": ["ir_validation", "svg_validation", "artifacts"]},
            "correctness": {"status": "structural_pass" if report["ir_validation"]["status"] == "pass" and report["svg_validation"]["status"] == "pass" else "structural_fail", "evidence": ["strict IR validation", "SVG/IR semantic binding; scientific truth still requires source review"]},
            "completeness": {"status": report["coverage"]["status"], "evidence": ["entity/edge/legend/topology counts", "missing group lists"]},
            "traceability": {"status": "recorded" if len(sibling_records) == 4 else ("partial" if sibling_records else "not_recorded"), "evidence": ["artifact hashes", "contract reconciliation", "source/version/change/export records when present"]},
            "visual_quality": {"status": visual_status, "evidence": ["visual_inspection record only; never inferred from file existence"]},
            "edit_fidelity": {"status": report["edit_fidelity"]["status"], "evidence": ["original/revised hashes and ID set comparison"]},
        }
        atomic_json(args.output, report)
        print(json.dumps({
            "output": str(args.output), "overall_status": report["overall_status"],
            "automated_status": report["automated_status"],
            "visual_inspection": visual_status,
        }, ensure_ascii=False))
        return 0 if report["automated_status"] == "pass" and visual_status != "fail" else 1
    except (AuditError, OSError) as exc:
        report.update({"overall_status": "failed", "fatal_error": str(exc)})
        atomic_json(args.output, report)
        print(f"audit_delivery: ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
