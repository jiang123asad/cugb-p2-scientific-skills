#!/usr/bin/env python3
"""Audit a final result.json against the case output contract.

Supports the result contract's legacy field maps/lists and a deliberately small
JSON Schema subset: types, per-level required properties, enum, const, numeric
minimum/maximum, array items and size bounds, nested properties, and
additionalProperties=false. Unsupported validation keywords are input errors,
never silently ignored. Standard library only; scientific correctness is out
of scope.

Exit 0: audit passed; 1: audit failure; 2: input/usage error.

Example:
  python check_result.py --case /input/case.json \
    --result /app/output/result.json --artifact-dir /app/output \
    --require figure.svg
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path, PureWindowsPath


class AuditError(Exception):
    pass


MISSING = object()
ANNOTATION_KEYS = {
    "$schema", "$id", "$comment", "title", "description", "default",
    "examples", "deprecated", "readOnly", "writeOnly", "format",
    "contentEncoding", "contentMediaType",
}
FIELD_NAME_KEYS = {"name", "field", "key"}
SUPPORTED_KEYS = {
    "type", "properties", "required", "enum", "const", "minimum",
    "maximum", "items", "minItems", "maxItems", "additionalProperties",
} | ANNOTATION_KEYS | FIELD_NAME_KEYS
SCHEMA_TYPES = {"object", "array", "string", "integer", "number", "boolean", "null"}


def no_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key: " + key)
        result[key] = value
    return result


def load_json(path, label):
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle, object_pairs_hook=no_duplicate_keys)
    except OSError as exc:
        raise AuditError(f"cannot read {label}: {exc}")
    except (json.JSONDecodeError, ValueError) as exc:
        raise AuditError(f"{label} is not valid JSON: {exc}")


def contract_schema(contract):
    """Normalize legacy contracts while retaining their all-fields-required behavior."""
    if isinstance(contract, dict):
        schema_markers = {
            "$schema", "properties", "required", "additionalProperties", "items",
            "enum", "const", "minimum", "maximum", "minItems", "maxItems",
            # Recognize unsupported structural forms as schemas so they produce
            # an explicit error rather than being mistaken for legacy fields.
            "$ref", "oneOf", "anyOf", "allOf", "not", "patternProperties",
            "unevaluatedProperties", "dependentRequired",
        }
        if (isinstance(contract.get("type"), (str, list))
                or any(key in contract for key in schema_markers)):
            return contract
        # A legacy field map has no JSON Schema required list: historically all
        # of its top-level fields were mandatory.
        return {"type": "object", "properties": contract, "required": list(contract)}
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
        return {"type": "object", "properties": fields, "required": list(fields)}
    raise AuditError("output_contract must be an object, JSON Schema object, or field list")


def type_matches(schema_type, value):
    checks = {
        "object": lambda v: isinstance(v, dict),
        "array": lambda v: isinstance(v, list),
        "string": lambda v: isinstance(v, str),
        "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
        "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
        "boolean": lambda v: isinstance(v, bool),
        "null": lambda v: v is None,
    }
    return checks[schema_type](value)


def json_equal(left, right):
    """JSON equality: booleans are not numbers, while 1 and 1.0 are equal."""
    if isinstance(left, bool) or isinstance(right, bool):
        return type(left) is type(right) and left == right
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        return left == right
    if type(left) is not type(right):
        return False
    if isinstance(left, list):
        return len(left) == len(right) and all(json_equal(a, b) for a, b in zip(left, right))
    if isinstance(left, dict):
        return left.keys() == right.keys() and all(json_equal(left[key], right[key]) for key in left)
    return left == right


def require_number(value, path, keyword):
    if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value):
        raise AuditError(f"{path}: {keyword} must be a finite number")


def require_item_count(value, path, keyword):
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise AuditError(f"{path}: {keyword} must be a nonnegative integer")


def check_schema(schema, value, path, errors):
    """Validate schema structure even when an optional value is omitted."""
    if schema is None:
        return  # Legacy string field with no descriptor.
    if not isinstance(schema, dict):
        return  # Legacy field maps may contain non-schema descriptive hints.

    unsupported = sorted(set(schema) - SUPPORTED_KEYS)
    if unsupported:
        raise AuditError(f"{path}: unsupported schema validation keyword(s): {', '.join(unsupported)}")

    expected = schema.get("type")
    if expected is not None:
        expected_types = expected if isinstance(expected, list) else [expected]
        if not expected_types or not all(isinstance(item, str) for item in expected_types):
            raise AuditError(f"{path}: type must be a string or nonempty string array")
        unknown = sorted(set(expected_types) - SCHEMA_TYPES)
        if unknown:
            raise AuditError(f"{path}: unknown schema type(s): {', '.join(unknown)}")

    properties = schema.get("properties")
    if properties is not None and not isinstance(properties, dict):
        raise AuditError(f"{path}: properties must be an object")
    required = schema.get("required", [])
    if not isinstance(required, list) or not all(isinstance(item, str) for item in required):
        raise AuditError(f"{path}: required must be an array of strings")
    if len(set(required)) != len(required):
        raise AuditError(f"{path}: required contains duplicate names")

    enum = schema.get("enum", MISSING)
    if enum is not MISSING and (not isinstance(enum, list) or not enum):
        raise AuditError(f"{path}: enum must be a nonempty array")
    for keyword in ("minimum", "maximum"):
        if keyword in schema:
            require_number(schema[keyword], path, keyword)
    if "minimum" in schema and "maximum" in schema and schema["minimum"] > schema["maximum"]:
        raise AuditError(f"{path}: minimum exceeds maximum")
    for keyword in ("minItems", "maxItems"):
        if keyword in schema:
            require_item_count(schema[keyword], path, keyword)
    if "minItems" in schema and "maxItems" in schema and schema["minItems"] > schema["maxItems"]:
        raise AuditError(f"{path}: minItems exceeds maxItems")
    additional = schema.get("additionalProperties", MISSING)
    if additional is not MISSING and not isinstance(additional, bool):
        raise AuditError(f"{path}: only boolean additionalProperties is supported")
    items = schema.get("items", MISSING)
    if items is not MISSING and not isinstance(items, dict):
        raise AuditError(f"{path}: items must be a schema object; tuple/boolean items are unsupported")

    # Recurse through all child schemas before considering omission, so an
    # unsupported keyword or unknown type cannot hide in an optional property.
    if isinstance(properties, dict):
        for key, child_schema in properties.items():
            if not isinstance(key, str):
                raise AuditError(f"{path}.properties: property names must be strings")
            child_value = MISSING
            if isinstance(value, dict) and key in value:
                child_value = value[key]
            check_schema(child_schema, child_value, f"{path}.{key}", errors)
    if items is not MISSING:
        item_values = value if isinstance(value, list) else []
        if item_values:
            for index, item in enumerate(item_values):
                check_schema(items, item, f"{path}[{index}]", errors)
        else:
            check_schema(items, MISSING, f"{path}[]", errors)

    if value is MISSING:
        return
    if expected is not None and not any(type_matches(item, value) for item in expected_types):
        errors.append(f"{path}: expected type {expected!r}, found {type(value).__name__}")
    if enum is not MISSING and not any(json_equal(value, candidate) for candidate in enum):
        errors.append(f"{path}: value {value!r} is not in enum")
    if "const" in schema and not json_equal(value, schema["const"]):
        errors.append(f"{path}: value {value!r} does not equal const {schema['const']!r}")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append(f"{path}: value {value!r} is below minimum {schema['minimum']!r}")
        if "maximum" in schema and value > schema["maximum"]:
            errors.append(f"{path}: value {value!r} exceeds maximum {schema['maximum']!r}")
    if isinstance(value, dict):
        for key in required:
            if key not in value:
                errors.append(f"{path}: missing required contract field {key!r}")
        if additional is False:
            allowed = set(properties) if isinstance(properties, dict) else set()
            for key in sorted(set(value) - allowed):
                errors.append(f"{path}: additional property {key!r} is not allowed")
    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            errors.append(f"{path}: expected at least {schema['minItems']} item(s), found {len(value)}")
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            errors.append(f"{path}: expected at most {schema['maxItems']} item(s), found {len(value)}")


def resolve_required_artifact(item, artifact_dir):
    path = Path(item)
    windows_path = PureWindowsPath(item)
    if path.is_absolute() or path.drive or windows_path.is_absolute() or windows_path.drive:
        raise ValueError("absolute paths are not allowed")
    if ".." in path.parts or ".." in windows_path.parts:
        raise ValueError("parent traversal ('..') is not allowed")
    root = artifact_dir.resolve()
    resolved = (root / path).resolve()
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise ValueError("resolved path escapes artifact-dir") from exc
    return resolved


def audit_result(case, result, artifact_dir, required=()):
    """Return contract/artifact errors without writing or terminating the process."""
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
    check_schema(contract_schema(case.get("output_contract")), result, "result", errors)
    for item in required:
        try:
            path = resolve_required_artifact(item, artifact_dir)
        except (OSError, ValueError) as exc:
            errors.append(f"invalid required artifact path {item!r}: {exc}")
            continue
        if not path.is_file():
            errors.append(f"required final artifact missing: {path}")
        elif path.stat().st_size == 0:
            errors.append(f"required final artifact is empty: {path}")
    return errors


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", type=Path, required=True, help="case.json with case_id and output_contract")
    parser.add_argument("--result", type=Path, required=True, help="final result.json to audit")
    parser.add_argument("--artifact-dir", type=Path, default=None, help="directory for --require artifacts (default: result directory)")
    parser.add_argument("--require", action="append", default=[], help="relative final artifact path; repeatable")
    args = parser.parse_args(argv)

    try:
        case = load_json(args.case, "case file")
        result = load_json(args.result, "result file")
        artifact_dir = args.artifact_dir if args.artifact_dir is not None else args.result.parent
        errors = audit_result(case, result, artifact_dir, args.require)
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
