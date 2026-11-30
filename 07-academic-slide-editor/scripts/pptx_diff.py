#!/usr/bin/env python3
"""Deterministically diff two PPTX packages and optionally enforce edit scope.

Standard library only. Reporting a diff does not certify scientific fidelity.
Exit 0: valid diff and, when requested, in scope; 1: scope violation; 2: bad input.
"""
import argparse
import collections
import difflib
import hashlib
import json
import posixpath
import re
import sys
import zipfile
from pathlib import Path
import xml.etree.ElementTree as ET

NS = {
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "pr": "http://schemas.openxmlformats.org/package/2006/relationships",
}


class DiffInputError(Exception):
    pass


def sha(data):
    return hashlib.sha256(data).hexdigest()


def load_package(path):
    p = Path(path)
    if not p.is_file():
        raise DiffInputError("missing PPTX: %s" % p)
    try:
        with zipfile.ZipFile(str(p), "r") as archive:
            names = archive.namelist()
            counts = collections.Counter(names)
            duplicates = sorted(name for name, count in counts.items() if count > 1)
            if duplicates:
                raise DiffInputError("duplicate ZIP members in %s: %s" % (p, duplicates))
            bad = archive.testzip()
            if bad:
                raise DiffInputError("corrupt ZIP member %s in %s" % (bad, p))
            members = {}
            for info in archive.infolist():
                if info.filename.endswith("/"):
                    continue
                name = info.filename
                if name.startswith("/") or ".." in Path(name).parts:
                    raise DiffInputError("unsafe member path %s in %s" % (name, p))
                members[name] = archive.read(name)
    except (OSError, zipfile.BadZipFile, RuntimeError) as exc:
        raise DiffInputError("cannot read PPTX %s: %s" % (p, exc))
    if "[Content_Types].xml" not in members or "ppt/presentation.xml" not in members:
        raise DiffInputError("not a presentation package: %s" % p)
    return {"path": str(p), "bytes": p.stat().st_size,
            "sha256": sha(p.read_bytes()), "members": members}


def parse_xml(package, part):
    try:
        return ET.fromstring(package["members"][part])
    except (ET.ParseError, ValueError) as exc:
        raise DiffInputError("invalid XML %s in %s: %s" % (part, package["path"], exc))


def rels_part(source):
    return posixpath.join(posixpath.dirname(source), "_rels",
                          posixpath.basename(source) + ".rels")


def relationships(package, source):
    part = rels_part(source)
    if part not in package["members"]:
        return {}
    root = parse_xml(package, part)
    answer = {}
    for rel in root.findall("pr:Relationship", NS):
        rid = rel.get("Id")
        target = rel.get("Target", "")
        if rel.get("TargetMode") == "External":
            resolved = target
        elif target.startswith("/"):
            resolved = posixpath.normpath(target.lstrip("/"))
        else:
            resolved = posixpath.normpath(posixpath.join(posixpath.dirname(source), target))
        answer[rid] = {"type": rel.get("Type", ""), "target": resolved,
                       "external": rel.get("TargetMode") == "External"}
    return answer


def slide_inventory(package):
    root = parse_xml(package, "ppt/presentation.xml")
    rels = relationships(package, "ppt/presentation.xml")
    slides = []
    seen_ids = set()
    for position, node in enumerate(root.findall("p:sldIdLst/p:sldId", NS), 1):
        rid = node.get("{%s}id" % NS["r"])
        presentation_id = node.get("id")
        if rid not in rels:
            raise DiffInputError("unresolved slide relationship %s in %s" % (rid, package["path"]))
        part = rels[rid]["target"]
        if part not in package["members"] or not rels[rid]["type"].endswith("/slide"):
            raise DiffInputError("invalid slide target %s in %s" % (part, package["path"]))
        if presentation_id in seen_ids:
            raise DiffInputError("duplicate presentation slide id %s" % presentation_id)
        seen_ids.add(presentation_id)
        slide_rels = relationships(package, part)
        notes = None
        layout = None
        for item in slide_rels.values():
            if not item["external"] and item["type"].endswith("/notesSlide"):
                notes = item["target"]
            if not item["external"] and item["type"].endswith("/slideLayout"):
                layout = item["target"]
        slides.append({"number": position, "part": part, "presentation_id": presentation_id,
                       "relationship_id": rid, "notes_part": notes, "layout_part": layout})
    if not slides:
        raise DiffInputError("no slides in %s" % package["path"])
    return slides


def visible_text(package, part):
    if not part or part not in package["members"]:
        return []
    root = parse_xml(package, part)
    paragraphs = []
    for paragraph in root.findall(".//a:p", NS):
        text = "".join(node.text or "" for node in paragraph.findall(".//a:t", NS))
        if text:
            paragraphs.append(text)
    # Some valid non-paragraph text containers are still captured deterministically.
    if not paragraphs:
        paragraphs = [node.text or "" for node in root.findall(".//a:t", NS) if node.text]
    return paragraphs


def semantic_node(node):
    return (node.tag, tuple(sorted(node.attrib.items())),
            (node.text or "") if (node.text or "").strip() else "",
            tuple(semantic_node(child) for child in list(node)))


def semantic_equal(before, after, part):
    if not part.endswith((".xml", ".rels")) and part != "[Content_Types].xml":
        return False
    try:
        return semantic_node(parse_xml(before, part)) == semantic_node(parse_xml(after, part))
    except DiffInputError:
        return False


def classify_part(part):
    if re.match(r"ppt/slides/slide[^/]*\.xml$", part):
        return "slide"
    if re.match(r"ppt/notesSlides/notesSlide[^/]*\.xml$", part):
        return "notes"
    if part.startswith("ppt/slideMasters/"):
        return "slide_master"
    if part.startswith("ppt/slideLayouts/"):
        return "slide_layout"
    if part.startswith("ppt/theme/"):
        return "theme"
    if part.startswith("ppt/media/"):
        return "media"
    if part.startswith("ppt/embeddings/"):
        return "embedded_object"
    if part.endswith(".rels"):
        return "relationships"
    if part.startswith("docProps/"):
        return "metadata"
    return "other"


def text_diff(before, after, before_part, after_part):
    old = visible_text(before, before_part)
    new = visible_text(after, after_part)
    if old == new:
        return []
    return list(difflib.unified_diff(old, new, fromfile=before_part or "absent",
                                     tofile=after_part or "absent", lineterm=""))


def build_report(before, after):
    before_members = before["members"]
    after_members = after["members"]
    names = sorted(set(before_members) | set(after_members))
    changes = []
    for name in names:
        if name not in before_members:
            state = "added"
            old_hash = None
            new_hash = sha(after_members[name])
        elif name not in after_members:
            state = "removed"
            old_hash = sha(before_members[name])
            new_hash = None
        elif before_members[name] != after_members[name]:
            state = "changed"
            old_hash = sha(before_members[name])
            new_hash = sha(after_members[name])
        else:
            continue
        changes.append({"part": name, "state": state, "kind": classify_part(name),
                        "before_sha256": old_hash, "after_sha256": new_hash,
                        "semantic_equal": (state == "changed" and
                                           semantic_equal(before, after, name))})
    before_slides = slide_inventory(before)
    after_slides = slide_inventory(after)
    slide_text = []
    notes_text = []
    for number in range(1, max(len(before_slides), len(after_slides)) + 1):
        old = before_slides[number - 1] if number <= len(before_slides) else None
        new = after_slides[number - 1] if number <= len(after_slides) else None
        old_part = old["part"] if old else None
        new_part = new["part"] if new else None
        slide_lines = text_diff(before, after, old_part, new_part)
        notes_lines = text_diff(before, after, old["notes_part"] if old else None,
                                new["notes_part"] if new else None)
        if slide_lines:
            slide_text.append({"slide_number": number, "before_part": old_part,
                               "after_part": new_part, "unified_diff": slide_lines})
        if notes_lines:
            notes_text.append({"slide_number": number, "before_part": old["notes_part"] if old else None,
                               "after_part": new["notes_part"] if new else None,
                               "unified_diff": notes_lines})
    return {
        "schema_version": "1.0",
        "scope": "mechanical ZIP/XML/text diff; not scientific or visual approval",
        "before": {k: before[k] for k in ("path", "bytes", "sha256")},
        "after": {k: after[k] for k in ("path", "bytes", "sha256")},
        "before_slides": before_slides,
        "after_slides": after_slides,
        "changed_parts": changes,
        "slide_text_diffs": slide_text,
        "notes_text_diffs": notes_text,
    }


def enforce_scope(report, expected_slides, allowed_parts):
    violations = []
    before_slides = report["before_slides"]
    after_slides = report["after_slides"]
    if [s["part"] for s in before_slides] != [s["part"] for s in after_slides]:
        violations.append("slide order/count/parts changed; structural editing is outside local scope")
    allowed = set(allowed_parts)
    scoped_parts = set()
    for slides in (before_slides, after_slides):
        for slide in slides:
            if slide["number"] not in expected_slides:
                continue
            scoped_parts.add(slide["part"])
            scoped_parts.add(rels_part(slide["part"]))
            if slide["notes_part"]:
                scoped_parts.add(slide["notes_part"])
                scoped_parts.add(rels_part(slide["notes_part"]))
    protected = {"slide_master", "slide_layout", "theme"}
    for change in report["changed_parts"]:
        part = change["part"]
        if change["kind"] in protected:
            violations.append("protected master/layout/theme changed: %s" % part)
        elif part in allowed:
            continue
        elif part in scoped_parts:
            continue
        else:
            violations.append("out-of-scope %s: %s" % (change["state"], part))
    for item in report["slide_text_diffs"]:
        if item["slide_number"] not in expected_slides:
            violations.append("text changed on undeclared slide %d" % item["slide_number"])
    for item in report["notes_text_diffs"]:
        if item["slide_number"] not in expected_slides:
            violations.append("notes changed on undeclared slide %d" % item["slide_number"])
    return sorted(set(violations))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--before", required=True, help="parent/baseline PPTX")
    parser.add_argument("--after", required=True, help="candidate/revised PPTX")
    parser.add_argument("--output", required=True, help="JSON diff destination")
    parser.add_argument("--expect-slide", type=int, action="append", default=[],
                        help="slide whose slide/notes parts may change; repeatable")
    parser.add_argument("--allow-part", action="append", default=[],
                        help="exact non-protected package part exception; repeatable")
    parser.add_argument("--enforce-scope", action="store_true",
                        help="return 1 for structural/protected/out-of-scope changes")
    args = parser.parse_args(argv)
    if any(number < 1 for number in args.expect_slide):
        parser.error("--expect-slide values must be positive")
    try:
        before = load_package(args.before)
        after = load_package(args.after)
        report = build_report(before, after)
        report["declared_scope"] = {"slides": sorted(set(args.expect_slide)),
                                    "allowed_parts": sorted(set(args.allow_part)),
                                    "enforced": args.enforce_scope}
        violations = enforce_scope(report, set(args.expect_slide), set(args.allow_part)) \
            if args.enforce_scope else []
        report["scope_violations"] = violations
        report["status"] = "scope_violation" if violations else "reported"
        destination = Path(args.output)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                               encoding="utf-8")
        print(json.dumps({"output": str(destination), "status": report["status"],
                          "changed_part_count": len(report["changed_parts"]),
                          "slide_text_diff_count": len(report["slide_text_diffs"]),
                          "notes_text_diff_count": len(report["notes_text_diffs"]),
                          "scope_violations": violations}, ensure_ascii=True, indent=2))
        return 1 if violations else 0
    except (DiffInputError, OSError, UnicodeError) as exc:
        print("pptx_diff: ERROR: %s" % str(exc).encode("ascii", "backslashreplace").decode("ascii"), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
