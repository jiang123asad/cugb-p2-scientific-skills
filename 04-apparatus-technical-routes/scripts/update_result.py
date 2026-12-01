#!/usr/bin/env python3
"""Atomically merge case-specific fields into result.json after contract audit.

The existing result remains byte-for-byte untouched if the merged result violates
case_id, status/state, the original output_contract, or --require artifacts.
Unknown fields already present are retained; the patch is a shallow top-level
merge. Use --initialize only for the first honest partial result. Optionally save
the original output_contract snapshot. Standard library only.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

from check_result import AuditError, audit_result, load_json


def atomic_write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        mode = "wb" if isinstance(content, bytes) else "w"
        options = {} if mode == "wb" else {"encoding": "utf-8", "newline": "\n"}
        with os.fdopen(fd, mode, **options) as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def restore(path, previous):
    if previous is None:
        if path.exists():
            path.unlink()
    else:
        atomic_write(path, previous)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", type=Path, required=True)
    parser.add_argument("--result", type=Path, required=True)
    parser.add_argument("--patch", type=Path, required=True, help="JSON object with fields to merge")
    parser.add_argument("--artifact-dir", type=Path)
    parser.add_argument("--require", action="append", default=[])
    parser.add_argument("--initialize", action="store_true", help="allow a missing result for its first partial write")
    parser.add_argument("--contract-snapshot", type=Path)
    args = parser.parse_args(argv)
    try:
        case = load_json(args.case, "case file")
        patch = load_json(args.patch, "result patch")
        if not isinstance(patch, dict):
            raise AuditError("result patch must be a JSON object")
        if args.result.exists():
            current = load_json(args.result, "existing result")
            if not isinstance(current, dict):
                raise AuditError("existing result must be a JSON object")
        elif args.initialize:
            current = {"case_id": case.get("case_id"), "status": "partial"}
        else:
            raise AuditError("result does not exist; use --initialize with a complete honest partial patch")
        merged = dict(current)
        merged.update(patch)
        artifact_dir = args.artifact_dir if args.artifact_dir is not None else args.result.parent
        errors = audit_result(case, merged, artifact_dir, args.require)
        if errors:
            for message in errors:
                print("ERROR: " + message, file=sys.stderr)
            print("FAIL: result left unchanged", file=sys.stderr)
            return 1
        serialized = json.dumps(merged, ensure_ascii=False, indent=2) + "\n"
        # Validate the complete serialized value before replacing the old result.
        json.loads(serialized)
        if args.contract_snapshot is not None and args.contract_snapshot.resolve() == args.result.resolve():
            raise AuditError("contract snapshot must differ from result path")
        old_result = args.result.read_bytes() if args.result.exists() else None
        old_snapshot = (args.contract_snapshot.read_bytes()
                        if args.contract_snapshot is not None and args.contract_snapshot.exists() else None)
        try:
            atomic_write(args.result, serialized)
            if args.contract_snapshot is not None:
                atomic_write(args.contract_snapshot,
                             json.dumps(case.get("output_contract"), ensure_ascii=False, indent=2) + "\n")
        except Exception:
            if args.contract_snapshot is not None:
                restore(args.contract_snapshot, old_snapshot)
            restore(args.result, old_result)
            raise
        print(f"PASS: contract-valid result atomically updated ({args.result})")
        return 0
    except (AuditError, OSError, ValueError, json.JSONDecodeError) as exc:
        print("INPUT ERROR: " + str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
