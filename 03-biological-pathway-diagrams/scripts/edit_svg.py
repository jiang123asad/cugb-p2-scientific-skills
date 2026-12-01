#!/usr/bin/env python3
"""Apply an expected-value-checked edit plan to an existing SVG.

The editor changes only explicitly addressed DOM text nodes or allowlisted
attributes.  It performs no biological or other scientific inference.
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
from typing import Any, Dict, List, Optional, Sequence, Tuple


# Deliberately an allowlist, not merely a denylist for onclick and href.
ALLOWED_ATTRIBUTES = {
    "alignment-baseline",
    "baseline-shift",
    "clip-rule",
    "color",
    "direction",
    "display",
    "dominant-baseline",
    "fill",
    "fill-opacity",
    "fill-rule",
    "font-family",
    "font-size",
    "font-size-adjust",
    "font-stretch",
    "font-style",
    "font-variant",
    "font-weight",
    "letter-spacing",
    "opacity",
    "paint-order",
    "shape-rendering",
    "stroke",
    "stroke-dasharray",
    "stroke-dashoffset",
    "stroke-linecap",
    "stroke-linejoin",
    "stroke-miterlimit",
    "stroke-opacity",
    "stroke-width",
    "text-anchor",
    "text-decoration",
    "text-rendering",
    "unicode-bidi",
    "vector-effect",
    "visibility",
    "word-spacing",
}
DATA_ATTRIBUTE_RE = re.compile(r"^data-[a-z0-9_.:-]+$")
INTERNAL_URL_RE = re.compile(r"url\(\s*#[A-Za-z_][A-Za-z0-9_.:-]*\s*\)")


class EditError(Exception):
    """A validation or edit error that must prevent successful output."""


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def local_name(name: Any) -> str:
    if not isinstance(name, str):
        return ""
    return name.rsplit("}", 1)[-1]


def load_plan(path: Path) -> Dict[str, Any]:
    try:
        with path.open("r", encoding="utf-8") as handle:
            plan = json.load(handle)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise EditError(f"cannot load plan {path}: {exc}") from exc
    if not isinstance(plan, dict):
        raise EditError("plan must be a JSON object")
    if not isinstance(plan.get("operations"), list):
        raise EditError("plan.operations must be an array")
    return plan


def parse_svg(raw: bytes) -> ET.Element:
    upper = raw.upper()
    if b"<!DOCTYPE" in upper or b"<!ENTITY" in upper:
        raise EditError("SVG must not contain DOCTYPE or ENTITY declarations")

    # Preserve namespace prefixes where ElementTree permits it.  This does not
    # promise byte-for-byte preservation of unrelated source formatting.
    try:
        import io

        for event in ET.iterparse(io.BytesIO(raw), events=("start-ns",)):
            prefix, uri = event[1]
            try:
                ET.register_namespace(prefix or "", uri)
            except ValueError:
                # Reserved generated prefixes cannot be registered; parsing and
                # editing remain safe, and ElementTree will choose a prefix.
                pass
        parser = ET.XMLParser(
            target=ET.TreeBuilder(insert_comments=True, insert_pis=True)
        )
        root = ET.fromstring(raw, parser=parser)
    except (ET.ParseError, UnicodeError) as exc:
        raise EditError(f"SVG XML parse failed: {exc}") from exc
    if local_name(root.tag) != "svg":
        raise EditError("source root element must be SVG")
    return root


def index_ids(root: ET.Element) -> Dict[str, ET.Element]:
    by_id: Dict[str, ET.Element] = {}
    duplicates = set()
    for element in root.iter():
        ident = element.get("id") if isinstance(element.tag, str) else None
        if ident is None:
            continue
        if ident in by_id:
            duplicates.add(ident)
        else:
            by_id[ident] = element
    if duplicates:
        raise EditError(
            "source contains duplicate SVG id(s): "
            + ", ".join(repr(item) for item in sorted(duplicates))
        )
    return by_id


def valid_xml_text(value: str) -> bool:
    for char in value:
        point = ord(char)
        if point in (0x9, 0xA, 0xD):
            continue
        if 0x20 <= point <= 0xD7FF:
            continue
        if 0xE000 <= point <= 0xFFFD:
            continue
        if 0x10000 <= point <= 0x10FFFF:
            continue
        return False
    return True


def validate_field(field: Any) -> str:
    if not isinstance(field, str) or not field:
        raise EditError("operation.field must be a nonempty string")
    lowered = field.lower()
    if lowered == "text":
        return field
    if lowered.startswith("on") or lowered == "href" or lowered.endswith(":href"):
        raise EditError(f"dangerous SVG attribute {field!r} is not allowed")
    if field not in ALLOWED_ATTRIBUTES and not DATA_ATTRIBUTE_RE.fullmatch(lowered):
        raise EditError(f"SVG attribute {field!r} is not in the controlled allowlist")
    return field


def validate_attribute_value(field: str, value: str) -> None:
    if not valid_xml_text(value):
        raise EditError(f"value for {field!r} contains a character invalid in XML 1.0")
    lowered = value.lower()
    if "javascript:" in lowered or "expression(" in lowered:
        raise EditError(f"value for {field!r} contains an active-content construct")
    if "url(" in lowered:
        without_internal = INTERNAL_URL_RE.sub("", lowered)
        if "url(" in without_internal:
            raise EditError(f"value for {field!r} permits only internal url(#id) references")


def element_text(element: ET.Element) -> str:
    return element.text or ""


def apply_operations(
    root: ET.Element, operations: List[Any]
) -> Tuple[List[Dict[str, Any]], List[str]]:
    by_id = index_ids(root)
    records: List[Dict[str, Any]] = []
    touched: List[str] = []

    for index, operation in enumerate(operations):
        if not isinstance(operation, dict):
            raise EditError(f"operation {index} must be a JSON object")
        missing = [key for key in ("id", "field", "expected", "value", "reason") if key not in operation]
        if missing:
            raise EditError(f"operation {index} lacks required key(s): {', '.join(missing)}")
        ident = operation["id"]
        if not isinstance(ident, str) or not ident:
            raise EditError(f"operation {index}.id must be a nonempty string")
        reason = operation["reason"]
        if not isinstance(reason, str) or not reason.strip():
            raise EditError(f"operation {index}.reason must be a nonempty string")
        field = validate_field(operation["field"])
        expected = operation["expected"]
        value = operation["value"]
        if expected is not None and not isinstance(expected, str):
            raise EditError(f"operation {index}.expected must be a string or null")
        if not isinstance(value, str):
            raise EditError(f"operation {index}.value must be a string")
        if not valid_xml_text(value):
            raise EditError(f"operation {index}.value contains a character invalid in XML 1.0")
        element = by_id.get(ident)
        if element is None:
            raise EditError(f"operation {index} addresses unknown SVG id {ident!r}")

        if field == "text":
            if len(element):
                raise EditError(
                    f"operation {index} text target {ident!r} has child elements; "
                    "refusing to discard structured text"
                )
            before: Optional[str] = element_text(element)
        else:
            validate_attribute_value(field, value)
            before = element.get(field)

        if before != expected:
            raise EditError(
                f"operation {index} stale expected for id {ident!r}, field {field!r}: "
                f"expected {expected!r}, current {before!r}"
            )

        if field == "text":
            element.text = value
        else:
            element.set(field, value)
        after: Optional[str] = element_text(element) if field == "text" else element.get(field)
        records.append(
            {
                "index": index,
                "id": ident,
                "field": field,
                "expected": expected,
                "before": before,
                "after": after,
                "reason": reason,
            }
        )
        if ident not in touched:
            touched.append(ident)
    return records, touched


def stage_bytes(directory: Path, data: bytes, prefix: str) -> Path:
    descriptor, name = tempfile.mkstemp(prefix=prefix, dir=str(directory))
    path = Path(name)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return path


def atomic_write(path: Path, data: bytes) -> None:
    staged = stage_bytes(path.parent, data, f".{path.name}.")
    try:
        os.replace(str(staged), str(path))
    finally:
        staged.unlink(missing_ok=True)


def install_pair(entries: Sequence[Tuple[Path, bytes]]) -> None:
    """Stage both files and roll back this invocation if installation fails."""
    directory = entries[0][0].parent
    staged: Dict[Path, Path] = {}
    backups: Dict[Path, Path] = {}
    installed: List[Path] = []
    try:
        for destination, data in entries:
            staged[destination] = stage_bytes(directory, data, f".{destination.name}.")
        for destination, _ in entries:
            if destination.exists():
                backup = stage_bytes(directory, b"", f".{destination.name}.backup.")
                os.replace(str(destination), str(backup))
                backups[destination] = backup
        for destination, _ in entries:
            os.replace(str(staged[destination]), str(destination))
            installed.append(destination)
    except Exception:
        for destination in reversed(installed):
            destination.unlink(missing_ok=True)
        for destination, backup in backups.items():
            if backup.exists():
                os.replace(str(backup), str(destination))
        raise
    finally:
        for path in list(staged.values()) + list(backups.values()):
            path.unlink(missing_ok=True)


def json_bytes(value: Dict[str, Any]) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def serialization_metadata() -> Dict[str, Any]:
    return {
        "serializer": "xml.etree.ElementTree",
        "encoding": "utf-8",
        "xml_declaration": True,
        "byte_preserving": False,
        "comments_and_processing_instructions_preserved": True,
        "boundary": (
            "The complete XML document is reserialized. Only requested DOM text/attributes "
            "are edited, but whitespace, namespace prefixes, empty-element spelling and "
            "attribute order need not be byte-identical. No layout, geometry, scientific "
            "identity, topology, or evidence is inferred."
        ),
    }


def base_report(plan_path: Path, source_path: Path) -> Dict[str, Any]:
    return {
        "schema_version": "1.0",
        "plan": str(plan_path.resolve()),
        "source": str(source_path.resolve()),
        "original_sha256": None,
        "edited_sha256": None,
        "operations": [],
        "touched_ids": [],
        "scientific_inference": "none",
        "serialization": serialization_metadata(),
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path, help="JSON edit plan")
    parser.add_argument("--source", type=Path, required=True, help="Original editable SVG")
    parser.add_argument("--output", type=Path, required=True, help="Output directory")
    args = parser.parse_args(argv)

    report = base_report(args.plan, args.source)
    edited: Optional[bytes] = None
    error: Optional[Exception] = None
    try:
        raw = args.source.read_bytes()
        report["original_sha256"] = sha256(raw)
        plan = load_plan(args.plan)
        root = parse_svg(raw)
        records, touched = apply_operations(root, plan["operations"])
        edited = ET.tostring(root, encoding="utf-8", xml_declaration=True)
        # Catch invalid output before creating either successful artifact.
        ET.fromstring(edited)
        report["operations"] = records
        report["touched_ids"] = touched
        report["edited_sha256"] = sha256(edited)
        report["status"] = "success"
        report["errors"] = []
    except (OSError, UnicodeError, EditError, ET.ParseError, ValueError) as exc:
        error = exc

    try:
        args.output.mkdir(parents=True, exist_ok=True)
        if error is None and edited is not None:
            install_pair(
                (
                    (args.output / "edited.svg", edited),
                    (args.output / "edit_report.json", json_bytes(report)),
                )
            )
            print(f"OK: wrote {args.output / 'edited.svg'} and edit_report.json")
            return 0

        report["status"] = "failed"
        report["edited_sha256"] = None
        report["errors"] = [str(error)]
        # A dedicated output directory must not retain an earlier successful
        # SVG that could be mistaken for the result of this failed plan.
        (args.output / "edited.svg").unlink(missing_ok=True)
        atomic_write(args.output / "edit_report.json", json_bytes(report))
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"ERROR: cannot write edit outputs: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
