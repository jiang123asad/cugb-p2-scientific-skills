#!/usr/bin/env python3
"""Atomic, contract-preserving result.json initialization and updates.

Commands:
  result_contract.py write CASE.json FIELDS.json RESULT.json [--snapshot FILE]
  result_contract.py update CASE.json RESULT.json PATCH.json [--snapshot FILE]
  result_contract.py check CASE.json RESULT.json

FIELDS/PATCH are actual case values, not copied output-contract descriptions.
The tool preserves unknown fields, protects case_id, and never fabricates values.
Only Python's standard library is required.
"""
import argparse
import copy
import json
import os
import sys
import tempfile


def no_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key: %s" % key)
        result[key] = value
    return result


def reject_constant(value):
    raise ValueError("non-finite JSON number is not allowed: %s" % value)


def load_json(path):
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle, object_pairs_hook=no_duplicate_keys,
                         parse_constant=reject_constant)


def atomic_write_json(path, value):
    destination = os.path.abspath(path)
    parent = os.path.dirname(destination)
    os.makedirs(parent, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=parent,
                                         prefix=".result-", suffix=".tmp", delete=False) as handle:
            temporary = handle.name
            json.dump(value, handle, ensure_ascii=False, indent=2, allow_nan=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, destination)
        temporary = None
    finally:
        if temporary and os.path.exists(temporary):
            os.unlink(temporary)


def case_parts(case):
    if not isinstance(case, dict):
        raise ValueError("case.json root must be an object")
    case_id = case.get("case_id")
    if not isinstance(case_id, str) or not case_id.strip():
        raise ValueError("case.json requires a nonempty case_id")
    if "output_contract" not in case:
        raise ValueError("case.json has no output_contract; use the original manual workflow")
    return case_id, case["output_contract"]


def contract_fields(contract):
    """Return declared top-level result fields for common contract encodings."""
    if isinstance(contract, list):
        if all(isinstance(item, str) and item for item in contract):
            return list(contract)
        raise ValueError("list output_contract must contain field-name strings")
    if not isinstance(contract, dict):
        raise ValueError("unsupported output_contract; preserve it manually")
    properties = contract.get("properties")
    if isinstance(properties, dict):
        return list(properties)
    fields = contract.get("fields")
    if isinstance(fields, dict):
        return list(fields)
    if isinstance(fields, list) and all(isinstance(item, str) and item for item in fields):
        return list(fields)
    # A plain mapping is an exemplar/name-to-requirement contract. Its keys are
    # fields, but its descriptive values are never copied into the result.
    return list(contract)


def require_contract_fields(result, fields):
    missing = [field for field in fields if field not in result]
    if missing:
        raise ValueError("result is missing original output-contract fields: " + ", ".join(missing))


def protect_case_id(result, case_id):
    if "case_id" in result and result["case_id"] != case_id:
        raise ValueError("case_id cannot differ from case.json")
    result["case_id"] = case_id


def snapshot_contract(path, contract):
    if not path:
        return
    if os.path.exists(path):
        existing = load_json(path)
        if existing != contract:
            raise ValueError("existing output-contract snapshot differs from case.json")
    else:
        atomic_write_json(path, contract)


def deep_merge(original, patch):
    if isinstance(original, dict) and isinstance(patch, dict):
        result = copy.deepcopy(original)
        for key, value in patch.items():
            result[key] = deep_merge(result[key], value) if key in result else copy.deepcopy(value)
        return result
    return copy.deepcopy(patch)


def matches_type(value, expected):
    types = {
        "object": dict, "array": list, "string": str,
        "boolean": bool, "null": type(None),
    }
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected in types:
        return isinstance(value, types[expected])
    return True


def check_schema(value, schema, path, errors):
    if not isinstance(schema, dict):
        return
    expected = schema.get("type")
    expected_types = expected if isinstance(expected, list) else [expected] if isinstance(expected, str) else []
    if expected_types and not any(matches_type(value, item) for item in expected_types):
        errors.append(path + ": expected JSON type " + "/".join(expected_types))
        return
    if "enum" in schema and value not in schema["enum"]:
        errors.append(path + ": value is outside the declared enum")
    if isinstance(value, dict):
        for field in schema.get("required", []):
            if field not in value:
                errors.append(path + ": missing required property " + field)
        properties = schema.get("properties", {})
        if isinstance(properties, dict):
            for field, child_schema in properties.items():
                if field in value:
                    check_schema(value[field], child_schema, path + "." + field, errors)
    if isinstance(value, list) and isinstance(schema.get("items"), dict):
        for pos, item in enumerate(value):
            check_schema(item, schema["items"], "%s[%d]" % (path, pos), errors)


def command_write(args):
    case = load_json(args.case)
    case_id, contract = case_parts(case)
    fields = load_json(args.fields)
    if not isinstance(fields, dict):
        raise ValueError("actual fields must be a JSON object")
    result = copy.deepcopy(fields)
    protect_case_id(result, case_id)
    require_contract_fields(result, contract_fields(contract))
    snapshot_contract(args.snapshot, contract)
    atomic_write_json(args.result, result)


def command_update(args):
    case = load_json(args.case)
    case_id, contract = case_parts(case)
    current = load_json(args.result)
    patch = load_json(args.patch)
    if not isinstance(current, dict) or not isinstance(patch, dict):
        raise ValueError("result and patch must be JSON objects")
    protect_case_id(current, case_id)
    protect_case_id(patch, case_id)
    result = deep_merge(current, patch)
    protect_case_id(result, case_id)
    require_contract_fields(result, contract_fields(contract))
    snapshot_contract(args.snapshot, contract)
    atomic_write_json(args.result, result)


def command_check(args):
    case = load_json(args.case)
    case_id, contract = case_parts(case)
    result = load_json(args.result)
    if not isinstance(result, dict):
        raise ValueError("result.json must be an object")
    protect_case_id(result, case_id)
    require_contract_fields(result, contract_fields(contract))
    errors = []
    if isinstance(contract, dict) and isinstance(contract.get("properties"), dict):
        check_schema(result, contract, "result", errors)
    if errors:
        raise ValueError("; ".join(errors))
    print("PASS: exact case_id and all original output-contract fields are present")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    write = subparsers.add_parser("write", help="Atomically write an early actual-field result")
    write.add_argument("case")
    write.add_argument("fields")
    write.add_argument("result")
    write.add_argument("--snapshot")
    write.set_defaults(function=command_write)
    update = subparsers.add_parser("update", help="Atomically deep-merge an actual-field patch")
    update.add_argument("case")
    update.add_argument("result")
    update.add_argument("patch")
    update.add_argument("--snapshot")
    update.set_defaults(function=command_update)
    check = subparsers.add_parser("check", help="Check case_id, contract coverage and JSON Schema types")
    check.add_argument("case")
    check.add_argument("result")
    check.set_defaults(function=command_check)
    args = parser.parse_args(argv)
    try:
        args.function(args)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print("RESULT CONTRACT ERROR: %s" % exc, file=sys.stderr)
        return 2
    if args.command != "check":
        print("PASS: atomic result write preserved case_id, contract fields and unknown fields")
    return 0


if __name__ == "__main__":
    sys.exit(main())
