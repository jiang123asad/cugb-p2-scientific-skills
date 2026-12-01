#!/usr/bin/env python3
"""List or apply expected-old-value edits to leaf objects in native SVG.

Usage:
  python edit_svg.py source.svg --list
  python edit_svg.py source.svg plan.json revised.svg --change-log changes.json

A plan is {"operations":[...]}. Each operation selects exactly one leaf by
"element_id" or numeric "path" (root child indices such as "0/2/1"), and has
"field" ("text" or an attribute name), "expected", "value", "reason", and
nonempty "source_locators". Attribute values are exact strings; null expected
means absent and null value removes an attribute. No operation is written when
any selector, leaf constraint, or expected old value fails. The input is never
modified. Standard library only; no automatic layout or rendering is performed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"


class EditError(Exception):
    pass


def no_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key: " + key)
        result[key] = value
    return result


def load_plan(path):
    try:
        with open(path, encoding="utf-8") as handle:
            value = json.load(handle, object_pairs_hook=no_duplicate_keys)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        raise EditError(f"cannot read edit plan: {exc}") from exc
    if not isinstance(value, dict) or not isinstance(value.get("operations"), list) or not value["operations"]:
        raise EditError("edit plan must contain a nonempty operations array")
    return value


def local(tag):
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def parse_svg(path):
    try:
        ET.register_namespace("", SVG_NS)
        ET.register_namespace("xlink", XLINK_NS)
        tree = ET.parse(path, parser=ET.XMLParser(target=ET.TreeBuilder(insert_comments=True, insert_pis=True)))
    except OSError as exc:
        raise EditError(f"cannot read source SVG: {exc}") from exc
    except ET.ParseError as exc:
        raise EditError(f"source is not valid XML: {exc}") from exc
    if local(tree.getroot().tag) != "svg":
        raise EditError("source root is not SVG")
    return tree


def child_paths(root):
    result = {}

    def walk(element, prefix):
        for index, child in enumerate(element):
            path = f"{prefix}/{index}" if prefix else str(index)
            result[path] = child
            walk(child, path)

    walk(root, "")
    return result


def select(operation, root, by_id, paths, index):
    where = f"operations[{index}]"
    if not isinstance(operation, dict):
        raise EditError(where + ": must be an object")
    has_id = "element_id" in operation
    has_path = "path" in operation
    if has_id == has_path:
        raise EditError(where + ": specify exactly one of element_id or path")
    if has_id:
        target_id = operation["element_id"]
        if not isinstance(target_id, str) or not target_id:
            raise EditError(where + ": element_id must be a nonempty string")
        matches = by_id.get(target_id, [])
        if len(matches) != 1:
            raise EditError(where + f": element_id {target_id!r} has {len(matches)} matches")
        element = matches[0]
    else:
        path = operation["path"]
        if not isinstance(path, str) or not re.fullmatch(r"[0-9]+(?:/[0-9]+)*", path):
            raise EditError(where + ": path must contain numeric root-child indices")
        if path not in paths:
            raise EditError(where + f": numeric child path {path!r} does not exist")
        element = paths[path]
    if len(element):
        raise EditError(where + ": target must be a leaf; select a text/tspan or shape, not a container")
    return element


def current_value(element, field):
    if field == "text":
        return element.text or ""
    return element.get(field)


def inventory(root):
    paths = child_paths(root)
    reverse = {element: path for path, element in paths.items()}
    records = []
    for element in root.iter():
        if element is root:
            continue
        records.append({
            "element_id": element.get("id"),
            "path": reverse.get(element),
            "tag": local(element.tag),
            "leaf": len(element) == 0,
            "text": element.text or "",
            "attributes": dict(element.attrib),
        })
    return {"object_count": len(records), "objects": records,
            "note": "Attributes include presentation/style values; CSS precedence and rendered effects still require preview inspection."}


def apply_plan(tree, plan):
    root = tree.getroot()
    by_id = {}
    for element in root.iter():
        if element.get("id"):
            by_id.setdefault(element.get("id"), []).append(element)
    paths = child_paths(root)
    records = []
    for index, operation in enumerate(plan["operations"]):
        element = select(operation, root, by_id, paths, index)
        where = f"operations[{index}]"
        field = operation.get("field")
        if not isinstance(field, str) or not field or field == "id" or field.startswith("{"):
            raise EditError(where + ": field must be text or a non-ID attribute name")
        for required in ("expected", "value", "reason", "source_locators"):
            if required not in operation:
                raise EditError(where + f": missing {required}")
        if not isinstance(operation["reason"], str) or not operation["reason"].strip():
            raise EditError(where + ": reason must be nonempty")
        locators = operation["source_locators"]
        if not isinstance(locators, list) or not locators or any(
                not isinstance(item, dict) or not isinstance(item.get("source_id"), str)
                or not isinstance(item.get("locator"), str) or not item["locator"].strip()
                for item in locators):
            raise EditError(where + ": source_locators must contain source_id and nonempty locator")
        expected = operation["expected"]
        value = operation["value"]
        if expected is not None and not isinstance(expected, str):
            raise EditError(where + ": expected must be an exact string or null for an absent attribute")
        if value is not None and not isinstance(value, str):
            raise EditError(where + ": value must be a string or null for attribute removal")
        if field == "text" and (expected is None or value is None):
            raise EditError(where + ": text expected/value must be strings")
        before = current_value(element, field)
        if before != expected:
            raise EditError(where + f": expected old value mismatch for {field!r}: expected {expected!r}, found {before!r}")
        if field == "text":
            element.text = value
        elif value is None:
            element.attrib.pop(field, None)
        else:
            element.set(field, value)
        records.append({
            "element_id": element.get("id"), "path": operation.get("path"),
            "field": field, "operation": "set_text" if field == "text" else ("remove_attribute" if value is None else "set_attribute"),
            "before": before, "after": value, "reason": operation["reason"],
            "source_locators": locators, "confirmation": "not_required",
        })
    return records


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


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
    parser.add_argument("source", type=Path)
    parser.add_argument("plan", type=Path, nargs="?")
    parser.add_argument("output", type=Path, nargs="?")
    parser.add_argument("--list", action="store_true", help="list addressable native SVG objects as JSON")
    parser.add_argument("--change-log", type=Path)
    parser.add_argument("--force", action="store_true", help="replace existing output/change-log after all edits validate")
    args = parser.parse_args(argv)
    try:
        tree = parse_svg(args.source)
        if args.list:
            if args.plan or args.output or args.change_log:
                raise EditError("--list does not accept plan, output, or --change-log")
            print(json.dumps(inventory(tree.getroot()), ensure_ascii=False, indent=2))
            return 0
        if args.plan is None or args.output is None or args.change_log is None:
            raise EditError("edit mode requires source, plan, output, and --change-log")
        if args.source.resolve() == args.output.resolve() or args.source.resolve() == args.change_log.resolve():
            raise EditError("output/change-log must differ from source; the original native SVG stays untouched")
        if args.output.resolve() == args.change_log.resolve():
            raise EditError("output and change-log must be different files")
        if not args.force and (args.output.exists() or args.change_log.exists()):
            raise EditError("output or change-log already exists; choose a fresh revision or use --force")
        plan = load_plan(args.plan)
        records = apply_plan(tree, plan)
        serialized = ET.tostring(tree.getroot(), encoding="unicode") + "\n"
        ET.fromstring(serialized)
        log = {
            "schema_version": "1.0", "source": str(args.source), "source_sha256": digest(args.source),
            "output": str(args.output), "operations": records,
            "scope": "native SVG leaf edits only; revalidate and visually inspect actual exports",
        }
        # No destination is touched until parsing, every expected value, and the
        # complete replacement XML have succeeded. Atomic replacement prevents
        # a partial SVG on serialization/write failure.
        old_output = args.output.read_bytes() if args.output.exists() else None
        old_log = args.change_log.read_bytes() if args.change_log.exists() else None
        try:
            atomic_write(args.output, serialized)
            log["output_sha256"] = digest(args.output)
            atomic_write(args.change_log, json.dumps(log, ensure_ascii=False, indent=2) + "\n")
        except Exception:
            # Best-effort restoration covers failure of the second destination,
            # not only expected-old-value validation failures.
            restore(args.change_log, old_log)
            restore(args.output, old_output)
            raise
        print(f"applied {len(records)} leaf edit(s); source unchanged; output and change log written")
        return 0
    except (EditError, OSError, ValueError, ET.ParseError) as exc:
        print("INPUT ERROR: " + str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
