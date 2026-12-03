#!/usr/bin/env python3
"""Change one native SVG text element and prove that its source-bound graph survives."""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET

SVG = "http://www.w3.org/2000/svg"
TAG = "{" + SVG + "}"
ET.register_namespace("", SVG)
ET.register_namespace("xlink", "http://www.w3.org/1999/xlink")
ET.register_namespace("inkscape", "http://www.inkscape.org/namespaces/inkscape")


def signature(root):
    # Canonical XML ignores serialization-only namespace and attribute order.
    return hashlib.sha256(ET.canonicalize(ET.tostring(root, encoding="unicode")).encode()).hexdigest()


def revise(source, output, element_id, old, new, evidence):
    if source.resolve() == output.resolve() or output.exists():
        raise ValueError("use a fresh output path; preserve the baseline SVG")
    tree = ET.parse(source, parser=ET.XMLParser(target=ET.TreeBuilder(insert_comments=True, insert_pis=True)))
    baseline = tree.getroot()
    if baseline.tag != TAG + "svg":
        raise ValueError("baseline must be an SVG")
    ids = [e.get("id") for e in baseline.iter() if e.get("id")]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate SVG IDs make the revision ambiguous")
    parent = next((e for e in baseline.iter() if e.get("id") == element_id), None)
    if parent is None:
        raise ValueError(f"missing element ID {element_id!r}")
    if not old or not new.strip() or old == new or not evidence.strip() or "\n" in new:
        raise ValueError("provide distinct, single-line label text and an evidence locator")
    if re.search(r"[\x00-\x1f\ud800-\udfff]", new):
        raise ValueError("invalid SVG text characters")
    matches = [e for e in parent.iter(TAG + "text") if not len(e) and e.text == old]
    if len(matches) != 1:
        raise ValueError("expected exactly one matching single-run native text element; use a more specific ID")
    item = matches[0]
    before = signature(baseline)
    item.text = new
    index = list(parent.iter(TAG + "text")).index(item)
    revised = copy.deepcopy(baseline)
    item.text = old
    after_revert = signature(baseline)
    if before != after_revert:
        raise ValueError("unexpected change outside the label")
    output.parent.mkdir(parents=True, exist_ok=True)
    data = ET.tostring(revised, encoding="utf-8", xml_declaration=True)
    # Verify the actual bytes to be published, including the unique target.
    reread = ET.fromstring(data, parser=ET.XMLParser(target=ET.TreeBuilder(insert_comments=True, insert_pis=True)))
    target = next(e for e in reread.iter() if e.get("id") == element_id)
    revised_target = list(target.iter(TAG + "text"))[index]
    if revised_target.text != new:
        raise ValueError("revised label did not round-trip")
    # Freeze machine-readable labels and all other metadata in the SVG. The
    # edited display label is separate from scientific IDs/source metadata.
    revised_target.text = old
    if signature(reread) != before:
        raise ValueError("serialized revision changed additional XML")
    output.write_bytes(data)
    return {"status": "structural_pass", "element_id": element_id,
            "before": old, "after": new, "evidence": evidence,
            "unchanged_ids": len(ids), "baseline_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
            "revised_sha256": hashlib.sha256(data).hexdigest(),
            "requires_rendered_review": True}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--id", required=True)
    p.add_argument("--old", required=True)
    p.add_argument("--new", required=True)
    p.add_argument("--evidence", required=True)
    p.add_argument("--report", type=Path, required=True)
    a = p.parse_args()
    if a.report.resolve() in {a.input.resolve(), a.output.resolve()} or a.report.exists():
        p.error("report must be a separate fresh file")
    try:
        report = revise(a.input, a.output, a.id, a.old, a.new, a.evidence)
    except (ValueError, OSError, ET.ParseError) as exc:
        p.exit(2, f"{exc}\n")
    a.report.parent.mkdir(parents=True, exist_ok=True)
    a.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
