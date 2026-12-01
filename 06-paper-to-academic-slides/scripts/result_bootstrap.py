#!/usr/bin/env python3
"""Initialize a partial result while preserving output_contract field names.

Standard library only. This helper deliberately leaves scientific values empty.
"""
import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

SCHEMA_KEYS = {
    "type", "properties", "items", "required", "description", "title",
    "default", "enum", "format", "additionalProperties", "$ref", "oneOf",
    "anyOf", "allOf", "minimum", "maximum", "minItems", "maxItems"
}
TYPES = {"object", "array", "string", "number", "integer", "boolean", "null"}


class ContractError(Exception):
    pass


def load_json(path):
    try:
        with Path(path).open("r", encoding="utf-8-sig") as handle:
            value = json.load(handle)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ContractError("cannot read JSON %s: %s" % (path, exc))
    if not isinstance(value, dict):
        raise ContractError("expected a JSON object in %s" % path)
    return value


def is_schema(value):
    return isinstance(value, dict) and bool(SCHEMA_KEYS.intersection(value))


def extract_fields(contract):
    """Return (ordered field mapping, ambiguity messages)."""
    ambiguities = []
    if isinstance(contract, list):
        fields = {}
        for index, item in enumerate(contract):
            if isinstance(item, str) and item:
                fields[item] = None
            elif isinstance(item, dict):
                name = item.get("name", item.get("key", item.get("id")))
                if not isinstance(name, str) or not name:
                    raise ContractError("contract fields list item %d lacks name/key/id" % index)
                fields[name] = item
            else:
                raise ContractError("unsupported contract fields list item %d" % index)
        return fields, ambiguities
    if not isinstance(contract, dict):
        raise ContractError("output_contract must be an object or a list")

    if isinstance(contract.get("properties"), dict):
        return dict(contract["properties"]), ambiguities
    if "fields" in contract:
        raw = contract["fields"]
        if isinstance(raw, dict):
            return dict(raw), ambiguities
        if isinstance(raw, list):
            return extract_fields(raw)
        raise ContractError("output_contract.fields must be an object or list")

    # A direct field map is common in small case files. Metadata-only wrappers
    # are ambiguous and reported rather than silently discarded.
    if not contract:
        raise ContractError("output_contract is empty")
    if set(contract).issubset({"description", "title", "version"}):
        raise ContractError("output_contract contains metadata but no fields")
    if "type" in contract and "properties" not in contract:
        ambiguities.append("contract has a type but no properties; inspect required shape manually")
    return dict(contract), ambiguities


def empty_value(descriptor, ambiguities, trail):
    """Create a neutral value of the declared JSON type, never a default result."""
    if isinstance(descriptor, str):
        if descriptor in TYPES:
            descriptor = {"type": descriptor}
        else:
            ambiguities.append("%s uses descriptive string; neutral null assigned" % trail)
            return None
    if not isinstance(descriptor, dict):
        if descriptor is not None:
            ambiguities.append("%s has non-schema descriptor; neutral null assigned" % trail)
        return None
    if is_schema(descriptor) and any(k in descriptor for k in ("$ref", "oneOf", "anyOf", "allOf")):
        ambiguities.append("%s uses composition/reference; inspect and validate manually" % trail)
    kind = descriptor.get("type")
    if isinstance(kind, list):
        non_null = [item for item in kind if item != "null"]
        if len(non_null) == 1:
            kind = non_null[0]
        else:
            return None
    if kind == "object" or (kind is None and isinstance(descriptor.get("properties"), dict)):
        props = descriptor.get("properties", {})
        if not isinstance(props, dict):
            ambiguities.append("%s has malformed properties; using empty object" % trail)
            return {}
        return {
            name: empty_value(sub, ambiguities, trail + "." + name)
            for name, sub in props.items()
        }
    if kind == "array":
        return []
    if kind == "string":
        return ""
    if kind == "null":
        return None
    if kind in ("number", "integer", "boolean"):
        # Zero/false would be fabricated observations or success flags.
        return None
    if "fields" in descriptor:
        try:
            nested, nested_amb = extract_fields(descriptor)
            ambiguities.extend(trail + ": " + item for item in nested_amb)
            return {name: empty_value(sub, ambiguities, trail + "." + name)
                    for name, sub in nested.items()}
        except ContractError:
            ambiguities.append("%s has ambiguous fields; neutral null assigned" % trail)
    return None


def merge_missing(target, skeleton, path=""):
    """Fill absent object keys without replacing existing truthful work."""
    if not isinstance(target, dict) or not isinstance(skeleton, dict):
        return
    for key, value in skeleton.items():
        if key not in target:
            target[key] = value
        elif isinstance(target[key], dict) and isinstance(value, dict):
            merge_missing(target[key], value, path + "." + key)


def atomic_write_json(path, value):
    destination = Path(path)
    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
        fd, temporary = tempfile.mkstemp(prefix=destination.name + ".", suffix=".tmp",
                                         dir=str(destination.parent))
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(value, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, str(destination))
    except OSError as exc:
        raise ContractError("cannot write %s: %s" % (path, exc))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True, help="actual input case.json")
    parser.add_argument("--output", required=True, help="destination result.json")
    parser.add_argument("--merge", action="store_true",
                        help="preserve existing result and fill only missing fields")
    args = parser.parse_args(argv)
    try:
        case = load_json(args.case)
        if "case_id" not in case or case["case_id"] in (None, ""):
            raise ContractError("actual case.json lacks a nonempty case_id")
        if "output_contract" not in case:
            raise ContractError("actual case.json lacks output_contract")
        contract = case["output_contract"]
        fields, ambiguities = extract_fields(contract)
        strict = (isinstance(contract, dict) and isinstance(contract.get("properties"), dict)
                  and contract.get("additionalProperties") is False)
        if strict and any(key not in fields for key in ("case_id", "status")):
            raise ContractError("strict output_contract must declare case_id and status; reconcile runtime requirements manually")
        skeleton = {
            name: empty_value(descriptor, ambiguities, name)
            for name, descriptor in fields.items()
        }
        # Operational fields are required by the runtime brief, but a strict
        # contract may declare their own shape. Existing declarations win.
        operational = {
            "case_id": case["case_id"],
            "status": "partial",
            "sources": [],
            "uncertainties": [
                "Initialized before source processing; no scientific validation has been performed."
            ],
            "artifacts": {},
            "errors": [],
            "change_records": []
        }
        for key, value in operational.items():
            if key not in skeleton:
                if strict:
                    ambiguities.append("strict contract excludes generic operational field %s; use declared fields" % key)
                    continue
                skeleton[key] = value
        skeleton["case_id"] = case["case_id"]
        output = Path(args.output)
        existing = None
        if output.exists():
            if not args.merge:
                raise ContractError("output exists; use --merge only for deliberate resume")
            existing = load_json(output)
            existing_case = existing.get("case_id")
            if existing_case not in (None, "") and existing_case != case["case_id"]:
                raise ContractError("refusing to resume result for a different case_id: %r versus %r" %
                                    (existing_case, case["case_id"]))
        status_descriptor = fields.get("status")
        if ((existing is None or existing.get("status") in (None, ""))
                and isinstance(status_descriptor, dict) and isinstance(status_descriptor.get("enum"), list)
                and "partial" not in status_descriptor["enum"]):
            raise ContractError("status enum does not permit honest 'partial'; reconcile actual status vocabulary manually")
        if skeleton.get("status") in (None, ""):
            skeleton["status"] = "partial"

        if existing is not None:
            result = existing
            merge_missing(result, skeleton)
            result["case_id"] = case["case_id"]
            if result.get("status") in (None, ""):
                result["status"] = "partial"
        else:
            result = skeleton
        atomic_write_json(output, result)
        for message in ambiguities:
            print("AMBIGUOUS: " + message.encode("ascii", "backslashreplace").decode("ascii"), file=sys.stderr)
        print(json.dumps({"output": str(output), "case_id": case["case_id"],
                          "contract_fields": list(fields), "status": result.get("status"),
                          "ambiguities": ambiguities}, ensure_ascii=True))
        return 0
    except ContractError as exc:
        print("result_bootstrap: ERROR: %s" % str(exc).encode("ascii", "backslashreplace").decode("ascii"), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
