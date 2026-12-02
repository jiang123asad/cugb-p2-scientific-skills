#!/usr/bin/env python3
"""Create an honest partial result.json while preserving output_contract shape.

Standard library only. Empty scientific values are neutral containers/scalars,
never fabricated observations. The contract's declared type is preserved.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

SCHEMA_KEYS = {
    "type", "properties", "items", "required", "description", "title", "default",
    "enum", "format", "additionalProperties", "$ref", "oneOf", "anyOf", "allOf",
    "minimum", "maximum", "minItems", "maxItems",
}
HONEST_STATUSES = ("partial", "in_progress", "pending", "running")


class ContractError(Exception):
    pass


def load_json(path: Path) -> Dict[str, Any]:
    try:
        with path.open("r", encoding="utf-8-sig") as handle:
            value = json.load(handle)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ContractError(f"cannot read JSON {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise ContractError(f"expected a JSON object in {path}")
    return value


def looks_like_schema(value: Any) -> bool:
    return isinstance(value, dict) and bool(SCHEMA_KEYS.intersection(value))


def extract_fields(contract: Any) -> Tuple[Dict[str, Any], List[str]]:
    ambiguities: List[str] = []
    if isinstance(contract, list):
        fields: Dict[str, Any] = {}
        for index, item in enumerate(contract):
            if isinstance(item, str) and item:
                fields[item] = None
            elif isinstance(item, dict):
                name = item.get("name", item.get("key", item.get("id")))
                if not isinstance(name, str) or not name:
                    raise ContractError(f"contract list item {index} lacks name/key/id")
                fields[name] = item
            else:
                raise ContractError(f"unsupported contract list item {index}")
        return fields, ambiguities
    if not isinstance(contract, dict):
        raise ContractError("output_contract must be an object or list")
    if isinstance(contract.get("properties"), dict):
        return dict(contract["properties"]), ambiguities
    if "fields" in contract:
        raw = contract["fields"]
        if isinstance(raw, dict):
            return dict(raw), ambiguities
        if isinstance(raw, list):
            return extract_fields(raw)
        raise ContractError("output_contract.fields must be an object or list")
    if not contract:
        raise ContractError("output_contract is empty")
    if set(contract).issubset({"description", "title", "version"}):
        raise ContractError("output_contract contains metadata but no fields")
    if "type" in contract and "properties" not in contract:
        ambiguities.append("contract has type but no properties; inspect required shape manually")
    return dict(contract), ambiguities


def empty_value(descriptor: Any, trail: str, ambiguities: List[str]) -> Any:
    if isinstance(descriptor, str):
        if descriptor in {"object", "array", "string", "number", "integer", "boolean", "null"}:
            descriptor = {"type": descriptor}
        else:
            ambiguities.append(f"{trail} uses descriptive string; neutral null assigned")
            return None
    if not isinstance(descriptor, dict):
        if descriptor is not None:
            ambiguities.append(f"{trail} has non-schema descriptor; neutral null assigned")
        return None
    if any(key in descriptor for key in ("$ref", "oneOf", "anyOf", "allOf")):
        ambiguities.append(f"{trail} uses composition/reference; inspect manually")
        return None
    kind = descriptor.get("type")
    if isinstance(kind, list):
        non_null = [item for item in kind if item != "null"]
        kind = non_null[0] if len(non_null) == 1 else None
    if kind is None and isinstance(descriptor.get("properties"), dict):
        kind = "object"
    if kind == "object":
        properties = descriptor.get("properties", {})
        if not isinstance(properties, dict):
            ambiguities.append(f"{trail} has malformed properties; using empty object")
            return {}
        return {
            name: empty_value(child, f"{trail}.{name}", ambiguities)
            for name, child in properties.items()
        }
    if kind == "array":
        item_descriptor = descriptor.get("items")
        if isinstance(item_descriptor, dict) and descriptor.get("minItems", 0) > 0:
            ambiguities.append(f"{trail} requires array items; no scientific item is fabricated")
        return []
    if kind == "string":
        return ""
    if kind == "number":
        return 0.0
    if kind == "integer":
        return 0
    if kind == "boolean":
        return False
    if kind == "null":
        return None
    if "fields" in descriptor:
        try:
            nested, nested_ambiguities = extract_fields(descriptor)
            ambiguities.extend(f"{trail}: {item}" for item in nested_ambiguities)
            return {
                name: empty_value(child, f"{trail}.{name}", ambiguities)
                for name, child in nested.items()
            }
        except ContractError:
            ambiguities.append(f"{trail} has ambiguous fields; neutral null assigned")
    return None


def merge_missing(target: Dict[str, Any], skeleton: Dict[str, Any]) -> None:
    for key, value in skeleton.items():
        if key not in target:
            target[key] = value
        elif isinstance(target[key], dict) and isinstance(value, dict):
            merge_missing(target[key], value)


def atomic_write_json(path: Path, value: Any) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, temporary = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(value, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except OSError as exc:
        raise ContractError(f"cannot write {path}: {exc}") from exc


def choose_status(fields: Dict[str, Any]) -> str:
    descriptor = fields.get("status")
    if isinstance(descriptor, dict) and isinstance(descriptor.get("enum"), list):
        allowed = [value for value in descriptor["enum"] if isinstance(value, str)]
        for candidate in HONEST_STATUSES:
            if candidate in allowed:
                return candidate
        raise ContractError(
            "status enum has no honest partial/in_progress/pending/running value; reconcile the contract manually"
        )
    return "partial"


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", type=Path, required=True, help="actual input case.json")
    parser.add_argument("--output", type=Path, required=True, help="destination result.json")
    parser.add_argument("--merge", action="store_true", help="preserve existing result and fill only missing fields")
    args = parser.parse_args(argv)
    try:
        case = load_json(args.case)
        if not isinstance(case.get("case_id"), str) or not case["case_id"]:
            raise ContractError("actual case.json lacks a nonempty case_id")
        if "output_contract" not in case:
            raise ContractError("actual case.json lacks output_contract")
        fields, ambiguities = extract_fields(case["output_contract"])
        contract = case["output_contract"]
        strict = isinstance(contract, dict) and isinstance(contract.get("properties"), dict) and contract.get("additionalProperties") is False
        if strict and any(key not in fields for key in ("case_id", "status")):
            raise ContractError("strict output_contract must declare case_id and status; reconcile manually")
        skeleton = {name: empty_value(descriptor, name, ambiguities) for name, descriptor in fields.items()}
        operational = {
            "case_id": case["case_id"], "status": choose_status(fields),
            "sources": [], "artifacts": {},
            "uncertainties": ["Initialized before source processing; no scientific validation has been performed."],
            "errors": [], "change_records": [],
        }
        for key, value in operational.items():
            if key not in skeleton:
                if strict:
                    ambiguities.append(f"strict contract excludes operational field {key}; use declared fields")
                    continue
                skeleton[key] = value
        skeleton["case_id"] = case["case_id"]
        if skeleton.get("status") in (None, ""):
            skeleton["status"] = choose_status(fields)
        if args.output.exists():
            if not args.merge:
                raise ContractError("output exists; use --merge only for deliberate resume")
            result = load_json(args.output)
            merge_missing(result, skeleton)
            result["case_id"] = case["case_id"]
            if result.get("status") in (None, ""):
                result["status"] = choose_status(fields)
        else:
            result = skeleton
        atomic_write_json(args.output, result)
        for message in ambiguities:
            print(f"AMBIGUOUS: {message}", file=sys.stderr)
        print(json.dumps({
            "output": str(args.output), "case_id": case["case_id"],
            "contract_fields": list(fields), "status": result.get("status", "partial"),
            "ambiguities": ambiguities,
        }, ensure_ascii=False))
        return 0
    except ContractError as exc:
        print(f"result_bootstrap: ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
