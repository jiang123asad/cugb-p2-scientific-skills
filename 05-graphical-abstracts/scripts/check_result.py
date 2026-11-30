#!/usr/bin/env python3
"""Audit a final result.json against the case output contract.

Checks the exact case_id, every required contract field (including nested object
properties when the contract is JSON Schema), basic JSON types, a non-empty
status, and optionally that requested final artifacts exist. Standard library
only. This audit checks contract mechanics, not scientific correctness.

Exit 0: audit passed; 1: audit failure; 2: input/usage error.

Example:
  python check_result.py --case /input/case.json \
    --result /app/output/result.json --artifact-dir /app/output \
    --require figure.svg
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


class AuditError(Exception):
    pass


def load_json(path, label):
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except OSError as exc:
        raise AuditError(f"cannot read {label}: {exc}")
    except json.JSONDecodeError as exc:
        raise AuditError(f"{label} is not valid JSON: {exc}")


def contract_fields(contract):
    if isinstance(contract, dict):
        if isinstance(contract.get("properties"), dict):
            required = [key for key in contract.get("required", []) if isinstance(key, str)]
            return contract["properties"], required
        return contract, []
    if isinstance(contract, list):
        fields = {}
        for index, item in enumerate(contract):
            if isinstance(item, str) and item.strip():
                fields[item] = None
            elif isinstance(item, dict):
                name = item.get("name") or item.get("field") or item.get("key")
                if not isinstance(name, str) or not name.strip():
                    raise AuditError(f"output_contract[{index}] has no field name")
                fields[name] = item
            else:
                raise AuditError(f"output_contract[{index}] must be a string or object")
        return fields, []
    raise AuditError("output_contract must be an object, JSON Schema object, or field list")


def type_matches(schema_type, value):
    if isinstance(schema_type, list):
        return any(type_matches(item, value) for item in schema_type)
    checks = {
        "object": lambda v: isinstance(v, dict),
        "array": lambda v: isinstance(v, list),
        "string": lambda v: isinstance(v, str),
        "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
        "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
        "boolean": lambda v: isinstance(v, bool),
        "null": lambda v: v is None,
    }
    check = checks.get(schema_type)
    return True if check is None else check(value)


def check_fields(fields, actual, path, errors):
    for key, schema in fields.items():
        if key not in actual:
            errors.append(f"{path}: missing contract field {key!r}")
            continue
        value = actual[key]
        if not isinstance(schema, dict):
            continue
        expected = schema.get("type")
        if expected is not None and not type_matches(expected, value):
            errors.append(f"{path}.{key}: expected type {expected!r}, found {type(value).__name__}")
            continue
        properties = schema.get("properties")
        if isinstance(properties, dict):
            if not isinstance(value, dict):
                errors.append(f"{path}.{key}: nested object required")
            else:
                check_fields(properties, value, f"{path}.{key}", errors)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", type=Path, required=True, help="case.json with case_id and output_contract")
    parser.add_argument("--result", type=Path, required=True, help="final result.json to audit")
    parser.add_argument("--artifact-dir", type=Path, default=None, help="directory for --require artifacts (default: result directory)")
    parser.add_argument("--require", action="append", default=[], help="requested final artifact; repeatable")
    args = parser.parse_args(argv)

    try:
        case = load_json(args.case, "case file")
        result = load_json(args.result, "result file")
        if not isinstance(case, dict):
            raise AuditError("case file must contain a JSON object")
        if "case_id" not in case:
            raise AuditError("case file has no case_id")
        if not isinstance(result, dict):
            raise AuditError("result must be a JSON object")

        errors = []
        if result.get("case_id") != case["case_id"]:
            errors.append(
                f"result.case_id must exactly equal {case['case_id']!r}, "
                f"found {result.get('case_id')!r}"
            )

        status_key, status_value = None, None
        for key in ("status", "state"):
            if key in result:
                status_key = key
                status_value = result.get(key)
                break
        if status_key is None:
            errors.append("result has no status/state field")
        elif not isinstance(status_value, str) or not status_value.strip():
            errors.append(f"result.{status_key} must be a non-empty string")

        fields, required = contract_fields(case.get("output_contract"))
        check_fields(fields, result, "result", errors)
        for key in required:
            if key not in result:
                errors.append(f"result: missing required contract field {key!r}")

        artifact_dir = args.artifact_dir if args.artifact_dir is not None else args.result.parent
        for item in args.require:
            path = Path(item)
            if not path.is_absolute():
                path = artifact_dir / path
            if not path.is_file():
                errors.append(f"required final artifact missing: {path}")
            elif path.stat().st_size == 0:
                errors.append(f"required final artifact is empty: {path}")

        for message in errors:
            print("ERROR: " + message, file=sys.stderr)
        if errors:
            print(f"FAIL: {len(errors)} result audit error(s)", file=sys.stderr)
            return 1
        print(f"PASS: result contract audit ({args.result})")
        return 0
    except AuditError as exc:
        print(f"INPUT ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
