#!/usr/bin/env python3
"""Audit PPTX lineage, evidence plan, versions/diffs, result contract, and renders.

This is a deterministic mechanical audit, not scientific or visual certification.
Exit 0: no errors; 1: audit errors; 2: invocation/input/setup failure.
"""
import argparse
import difflib
import hashlib
import json
import re
import struct
import sys
import zipfile
import posixpath
from pathlib import Path
import xml.etree.ElementTree as ET

NS = {
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "pr": "http://schemas.openxmlformats.org/package/2006/relationships",
}
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
HEX64 = re.compile(r"^[0-9a-f]{64}$")


class SetupError(Exception):
    pass


class Audit:
    def __init__(self):
        self.errors = []
        self.warnings = []
        self.metrics = {}

    def error(self, message):
        self.errors.append(message)

    def warn(self, message):
        self.warnings.append(message)


def xml_root(data, label):
    try:
        return ET.fromstring(data)
    except (ET.ParseError, ValueError) as exc:
        raise SetupError("invalid XML %s: %s" % (label, exc))


def read_json(path, audit, required=True):
    p = Path(path)
    if not p.is_file():
        message = "missing JSON file: %s" % p
        if required:
            audit.error(message)
            return None
        audit.warn(message)
        return None
    try:
        with p.open("r", encoding="utf-8-sig") as handle:
            value = json.load(handle)
        if not isinstance(value, dict):
            audit.error("JSON root must be an object: %s" % p)
            return None
        return value
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        audit.error("cannot read JSON %s: %s" % (p, exc))
        return None


def open_zip(path, audit, label):
    p = Path(path)
    if not p.is_file():
        raise SetupError("missing %s: %s" % (label, p))
    try:
        archive = zipfile.ZipFile(str(p), "r")
        bad = archive.testzip()
        if bad:
            audit.error("%s has corrupt ZIP member %s" % (label, bad))
        for name in archive.namelist():
            if name.startswith("/") or ".." in Path(name).parts:
                audit.error("%s has unsafe member path %s" % (label, name))
        return archive
    except (OSError, zipfile.BadZipFile, RuntimeError) as exc:
        raise SetupError("cannot open %s %s: %s" % (label, p, exc))


def relationships(archive, source_part, audit):
    rel_part = posixpath.join(posixpath.dirname(source_part), "_rels",
                              posixpath.basename(source_part) + ".rels")
    if rel_part not in archive.namelist():
        audit.error("missing relationships part %s" % rel_part)
        return {}
    root = xml_root(archive.read(rel_part), rel_part)
    result = {}
    for rel in root.findall("pr:Relationship", NS):
        rid = rel.get("Id")
        target = rel.get("Target", "")
        if not rid:
            audit.error("relationship without Id in %s" % rel_part)
            continue
        if rel.get("TargetMode") == "External":
            resolved = target
        elif target.startswith("/"):
            resolved = posixpath.normpath(target.lstrip("/"))
        else:
            resolved = posixpath.normpath(posixpath.join(posixpath.dirname(source_part), target))
        result[rid] = {"type": rel.get("Type", ""), "target": resolved,
                       "external": rel.get("TargetMode") == "External"}
    return result


def related_part(rels, suffix):
    for item in rels.values():
        if not item["external"] and item["type"].endswith(suffix):
            return item["target"]
    return None


def slide_order(archive, audit):
    for required in ("[Content_Types].xml", "ppt/presentation.xml"):
        if required not in archive.namelist():
            audit.error("PPTX lacks %s" % required)
            return []
    presentation = "ppt/presentation.xml"
    root = xml_root(archive.read(presentation), presentation)
    rels = relationships(archive, presentation, audit)
    slides = []
    for node in root.findall("p:sldIdLst/p:sldId", NS):
        rid = node.get("{%s}id" % NS["r"])
        if rid not in rels:
            audit.error("presentation slide has unresolved relationship %s" % rid)
            continue
        item = rels[rid]
        if not item["type"].endswith("/slide"):
            audit.error("presentation relationship %s is not a slide" % rid)
            continue
        if item["target"] not in archive.namelist():
            audit.error("missing slide part %s" % item["target"])
        else:
            slides.append(item["target"])
    if not slides:
        audit.error("presentation contains no resolvable slides")
    return slides


def template_hashes(template, suffix, audit):
    prefix = "ppt/" + suffix + "/"
    answer = {}
    for name in template.namelist():
        if name.startswith(prefix) and name.endswith(".xml") and "/_rels/" not in name:
            answer[name] = hashlib.sha256(template.read(name)).hexdigest()
    if not answer:
        audit.error("template has no %s XML parts" % suffix)
    return answer


def audit_lineage(deck, template, slides, plan_slides, audit):
    template_layouts = template_hashes(template, "slideLayouts", audit)
    template_masters = template_hashes(template, "slideMasters", audit)
    layout_hash_to_names = {}
    for name, data in template_layouts.items():
        layout_hash_to_names.setdefault(hashlib.sha256(template.read(name)).hexdigest(), []).append(name)
    master_hashes = set(template_masters.values())
    plan_by_part = {}
    for item in plan_slides:
        if isinstance(item, dict) and item.get("layout_part"):
            plan_by_part.setdefault(item["layout_part"], []).append(item.get("slide_number"))
    lineage = []
    for index, slide in enumerate(slides, 1):
        rels = relationships(deck, slide, audit)
        layout = related_part(rels, "/slideLayout")
        if not layout or layout not in deck.namelist():
            audit.error("slide %d (%s) lacks a resolvable slide layout" % (index, slide))
            continue
        layout_hash = hashlib.sha256(deck.read(layout)).hexdigest()
        if layout_hash not in layout_hash_to_names:
            audit.error("slide %d uses layout %s not byte-identical to a supplied template layout" %
                        (index, layout))
        layout_rels = relationships(deck, layout, audit)
        master = related_part(layout_rels, "/slideMaster")
        if not master or master not in deck.namelist():
            audit.error("layout %s lacks a resolvable slide master" % layout)
            master_hash = None
        else:
            master_hash = hashlib.sha256(deck.read(master)).hexdigest()
            if master_hash not in master_hashes:
                audit.error("layout %s resolves to a non-template master %s" % (layout, master))
        if layout in plan_by_part and index not in plan_by_part[layout]:
            audit.warn("slide %d uses layout %s not declared for that slide in plan" % (index, layout))
        lineage.append({"slide": slide, "layout": layout, "master": master,
                        "template_layout_match": layout_hash in layout_hash_to_names,
                        "template_master_match": master_hash in master_hashes})
    audit.metrics["lineage"] = lineage


def normalized(text):
    return re.sub(r"\s+", " ", text).strip().casefold()


def audit_plan_and_slides(deck, slides, plan, audit):
    if not isinstance(plan, dict):
        return []
    if plan.get("schema_version") != "1.0":
        audit.error("evidence plan schema_version must be '1.0'")
    if plan.get("mode") not in ("generate", "edit"):
        audit.error("evidence plan mode must be generate or edit")
    sources = plan.get("sources")
    slides_plan = plan.get("slides")
    if not isinstance(sources, list) or not sources:
        audit.error("evidence plan requires a nonempty sources list")
        sources = []
    if not isinstance(slides_plan, list) or not slides_plan:
        audit.error("evidence plan requires a nonempty slides list")
        return []
    source_ids = set()
    for source in sources:
        if not isinstance(source, dict):
            audit.error("source record is not an object")
            continue
        sid = source.get("source_id")
        if not sid or sid in source_ids:
            audit.error("missing or duplicate source_id %r" % sid)
        source_ids.add(sid)
        if not source.get("path"):
            audit.error("source %s lacks actual path" % sid)
        if not HEX64.match(str(source.get("sha256", ""))):
            audit.error("source %s lacks a lowercase SHA-256" % sid)
        if not isinstance(source.get("bytes"), int) or source.get("bytes") < 0:
            audit.error("source %s lacks nonnegative byte size" % sid)
    if len(slides_plan) != len(slides):
        audit.error("plan/PPTX slide count mismatch: %d versus %d" % (len(slides_plan), len(slides)))
    constraints = plan.get("constraints", {})
    if isinstance(constraints, dict):
        expected = constraints.get("slide_count")
        if expected is not None and expected != len(slides):
            audit.error("fixed slide_count %r does not match PPTX count %d" % (expected, len(slides)))
        duration = constraints.get("duration_minutes")
        times = [s.get("time_seconds") for s in slides_plan if isinstance(s, dict)]
        if isinstance(duration, (int, float)) and len(times) == len(slides_plan):
            if not all(isinstance(t, (int, float)) and not isinstance(t, bool) and t >= 0 for t in times):
                audit.error("every slide requires nonnegative numeric time_seconds")
            elif abs(sum(times) - duration * 60) > 0.01:
                audit.error("slide timing sums to %.3fs, not duration %.3fs" %
                            (sum(times), duration * 60))
    else:
        audit.error("plan constraints must be an object")

    for index, item in enumerate(slides_plan, 1):
        if not isinstance(item, dict):
            audit.error("plan slide %d is not an object" % index)
            continue
        if item.get("slide_number") != index:
            audit.error("plan slide numbers must be contiguous and one-based at %d" % index)
        for field in ("slide_id", "role", "claim", "audience_takeaway", "layout_part", "status"):
            if not isinstance(item.get(field), str) or not item.get(field).strip():
                audit.error("plan slide %d lacks nonempty %s" % (index, field))
        evidence = item.get("evidence")
        if not isinstance(evidence, list) or not evidence:
            audit.error("plan slide %d has no claim-evidence-source entries" % index)
            evidence = []
        for eindex, entry in enumerate(evidence, 1):
            if not isinstance(entry, dict):
                audit.error("slide %d evidence %d is not an object" % (index, eindex))
                continue
            if entry.get("source_id") not in source_ids:
                audit.error("slide %d evidence %d has unknown source_id" % (index, eindex))
            if entry.get("support") not in ("direct", "bounded_synthesis", "inference", "context"):
                audit.error("slide %d evidence %d has invalid support" % (index, eindex))
            page = entry.get("pdf_page")
            if not isinstance(page, int) or isinstance(page, bool) or page < 1:
                audit.error("slide %d evidence %d requires one-based pdf_page" % (index, eindex))
            for field in ("section", "object", "verbatim", "evidence_kind", "strength", "limitations"):
                if not isinstance(entry.get(field), str) or not entry.get(field).strip():
                    audit.error("slide %d evidence %d lacks %s" % (index, eindex, field))
            literals = entry.get("numeric_literals")
            if not isinstance(literals, list):
                audit.error("slide %d evidence %d numeric_literals must be a list" % (index, eindex))
            elif isinstance(entry.get("verbatim"), str):
                for literal in literals:
                    if str(literal) not in entry["verbatim"]:
                        audit.warn("slide %d numeric literal %r is not in its recorded verbatim span" %
                                   (index, literal))
        notes = item.get("notes")
        if not isinstance(notes, dict) or any(not isinstance(notes.get(k), str) or
                                              not notes.get(k).strip()
                                              for k in ("transition", "emphasis", "backup")):
            audit.error("plan slide %d requires additive notes transition/emphasis/backup" % index)
        placeholders = item.get("placeholders")
        if not isinstance(placeholders, list):
            audit.error("plan slide %d placeholders must be a list" % index)
            placeholders = []
        for ph in placeholders:
            if not isinstance(ph, dict) or not isinstance(ph.get("idx"), int) or isinstance(ph.get("idx"), bool):
                audit.error("plan slide %d placeholder requires integer idx" % index)
            elif not ph.get("purpose"):
                audit.error("plan slide %d placeholder lacks purpose" % index)

        if index > len(slides):
            continue
        slide = slides[index - 1]
        root = xml_root(deck.read(slide), slide)
        slide_text = " ".join(t.text or "" for t in root.findall(".//a:t", NS))
        actual_ph = set()
        for ph in root.findall(".//p:ph", NS):
            # CT_Placeholder idx defaults to 0 when omitted (common for titles).
            raw_idx = ph.get("idx", "0")
            try:
                actual_ph.add(int(raw_idx))
            except ValueError:
                audit.error("slide %d has noninteger placeholder idx" % index)
        for ph in placeholders:
            if isinstance(ph, dict) and isinstance(ph.get("idx"), int) and ph["idx"] not in actual_ph:
                audit.error("slide %d lacks planned placeholder idx %s" % (index, ph["idx"]))
        if item.get("layout_part"):
            rels = relationships(deck, slide, audit)
            actual_layout = related_part(rels, "/slideLayout")
            if actual_layout != item["layout_part"]:
                audit.error("slide %d layout %r differs from plan %r" %
                            (index, actual_layout, item["layout_part"]))
            notes_part = related_part(rels, "/notesSlide")
            notes_text = ""
            if notes_part and notes_part in deck.namelist():
                notes_root = xml_root(deck.read(notes_part), notes_part)
                notes_text = " ".join(t.text or "" for t in notes_root.findall(".//a:t", NS))
            else:
                audit.error("slide %d has no speaker-notes part" % index)
            if not normalized(notes_text):
                audit.error("slide %d has empty speaker notes" % index)
            elif normalized(notes_text) == normalized(slide_text):
                audit.error("slide %d notes merely duplicate slide text" % index)
            elif len(notes_text) > 40 and normalized(slide_text):
                ratio = difflib.SequenceMatcher(None, normalized(notes_text), normalized(slide_text)).ratio()
                if ratio > 0.92:
                    audit.warn("slide %d notes are highly similar to slide text (%.3f)" % (index, ratio))
            if isinstance(notes, dict):
                for key in ("transition", "emphasis", "backup"):
                    value = notes.get(key)
                    if isinstance(value, str) and value.strip() and normalized(value) not in normalized(notes_text):
                        audit.warn("slide %d actual notes do not contain planned %s verbatim" % (index, key))
    return slides_plan


def audit_pdf(path, expected_pages, audit):
    p = Path(path)
    if not p.is_file():
        audit.error("missing real PDF export: %s" % p)
        return
    try:
        data = p.read_bytes()
    except OSError as exc:
        audit.error("cannot read PDF %s: %s" % (p, exc))
        return
    if not data.lstrip()[:1024].startswith(b"%PDF-"):
        audit.error("PDF lacks %PDF- header: %s" % p)
    if b"%%EOF" not in data[-4096:]:
        audit.error("PDF lacks trailing %%EOF: %s" % p)
    if re.search(rb"/Encrypt\b", data):
        audit.error("exported PDF appears encrypted: %s" % p)
    count = len(re.findall(rb"/Type\s*/Page(?!s)\b", data))
    audit.metrics["pdf_page_markers"] = count
    if count and count != expected_pages:
        audit.error("PDF page count %d differs from slide count %d" % (count, expected_pages))
    if not count:
        audit.warn("PDF page count not inferable by mechanical page markers; inspect with a real PDF parser")


def audit_previews(directory, expected, audit):
    folder = Path(directory)
    if not folder.is_dir():
        audit.error("missing preview directory: %s" % folder)
        return
    for index in range(1, expected + 1):
        path = folder / ("slide-%03d.png" % index)
        if not path.is_file():
            audit.error("missing slide preview %s" % path)
            continue
        try:
            with path.open("rb") as handle:
                header = handle.read(24)
            if len(header) < 24 or header[:8] != PNG_SIGNATURE or header[12:16] != b"IHDR":
                audit.error("not a structurally valid PNG with IHDR: %s" % path)
                continue
            width, height = struct.unpack(">II", header[16:24])
            if width < 2 or height < 2:
                audit.error("preview has unusable dimensions %dx%d: %s" % (width, height, path))
        except (OSError, struct.error) as exc:
            audit.error("cannot inspect preview %s: %s" % (path, exc))
    extras = [p.name for p in folder.glob("slide-*.png")
              if not re.match(r"^slide-\d{3}\.png$", p.name)]
    for name in extras:
        audit.warn("noncanonical preview filename: %s" % name)


def contract_fields(contract):
    if isinstance(contract, list):
        names = []
        for item in contract:
            if isinstance(item, str):
                names.append(item)
            elif isinstance(item, dict) and isinstance(item.get("name", item.get("key", item.get("id"))), str):
                names.append(item.get("name", item.get("key", item.get("id"))))
        return names
    if isinstance(contract, dict):
        if isinstance(contract.get("properties"), dict):
            return list(contract["properties"])
        if "fields" in contract:
            return contract_fields(contract["fields"])
        return list(contract)
    return []


def audit_result(case, result, audit):
    if not isinstance(case, dict) or not isinstance(result, dict):
        return
    if result.get("case_id") != case.get("case_id"):
        audit.error("result case_id does not exactly match actual case")
    fields = contract_fields(case.get("output_contract"))
    if not fields:
        audit.error("actual output_contract has no discoverable fields; manual schema audit required")
    for field in fields:
        if field not in result:
            audit.error("result missing original output_contract field %s" % field)
    if result.get("status") not in ("complete", "partial", "failed"):
        audit.error("result status must be complete, partial, or failed")
    for field in ("sources", "uncertainties", "errors", "change_records"):
        if field in result and not isinstance(result[field], list):
            audit.error("result operational field %s must be a list" % field)


def audit_versions(index, index_path, mode, baseline_path, final_pptx_path, audit):
    if not isinstance(index, dict):
        return
    if index.get("schema_version") != "1.0":
        audit.error("version index schema_version must be '1.0'")
    versions = index.get("versions")
    if not isinstance(versions, list) or not versions:
        audit.error("version index requires at least one version")
        return
    ids = set()
    records = {}
    for position, version in enumerate(versions, 1):
        if not isinstance(version, dict):
            audit.error("version %d is not an object" % position)
            continue
        vid = version.get("version_id")
        if not isinstance(vid, str) or not vid or vid in ids:
            audit.error("missing or duplicate version_id at position %d" % position)
        ids.add(vid)
        records[vid] = version
        if not version.get("parent"):
            audit.error("version %s lacks parent" % vid)
        if not HEX64.match(str(version.get("candidate_sha256", ""))):
            audit.error("version %s lacks candidate SHA-256" % vid)
        if version.get("status") not in ("candidate", "accepted", "rejected", "final"):
            audit.error("version %s has invalid status" % vid)
        diff_path = version.get("diff_path")
        if not diff_path:
            audit.error("version %s lacks diff_path" % vid)
        else:
            relative = Path(diff_path)
            if relative.is_absolute() or ".." in relative.parts:
                audit.error("version %s diff_path must be safe and output-relative" % vid)
            else:
                resolved = Path(index_path).parent.parent / relative
                if not resolved.is_file():
                    audit.error("version %s diff does not exist: %s" % (vid, resolved))
        for field in ("instruction", "reason", "verification", "timestamp_utc"):
            if not isinstance(version.get(field), str) or not version.get(field).strip():
                audit.error("version %s lacks %s" % (vid, field))
        if not isinstance(version.get("targets"), list):
            audit.error("version %s targets must be a list" % vid)
    final = index.get("final_version")
    if final not in ids:
        audit.error("version index final_version does not identify a recorded version")
    else:
        if records[final].get("status") != "final":
            audit.error("final_version record must have status 'final'")
        try:
            actual_final = hashlib.sha256(Path(final_pptx_path).read_bytes()).hexdigest()
            if records[final].get("candidate_sha256") != actual_final:
                audit.error("final version candidate hash differs from delivered PPTX")
        except OSError as exc:
            audit.error("cannot hash delivered PPTX for version check: %s" % exc)
    if mode == "edit":
        baseline = index.get("baseline")
        if not isinstance(baseline, dict) or not HEX64.match(str(baseline.get("sha256", ""))):
            audit.error("edit mode requires baseline SHA-256 in version index")
        elif baseline_path:
            try:
                actual = hashlib.sha256(Path(baseline_path).read_bytes()).hexdigest()
                if actual != baseline["sha256"]:
                    audit.error("version index baseline hash differs from actual starting deck")
            except OSError as exc:
                audit.error("cannot hash baseline: %s" % exc)


def audit_baseline_preservation(deck, baseline, audit):
    protected = ("ppt/slideMasters/", "ppt/slideLayouts/", "ppt/theme/")
    before = {name for name in baseline.namelist() if name.startswith(protected) and not name.endswith("/")}
    after = {name for name in deck.namelist() if name.startswith(protected) and not name.endswith("/")}
    for name in sorted(before - after):
        audit.error("local edit removed protected part %s" % name)
    for name in sorted(before & after):
        if hashlib.sha256(baseline.read(name)).digest() != hashlib.sha256(deck.read(name)).digest():
            audit.error("local edit changed protected master/layout/theme part %s" % name)
    audit.metrics["baseline_protected_parts"] = len(before)


def audit_export_record(record, pptx_path, pdf_path, preview_dir, expected_pages, audit):
    """Bind every declared render to the exact delivered PPTX/PDF/PNG bytes."""
    if not isinstance(record, dict):
        return
    if record.get("status") != "complete":
        audit.error("export_record status is not complete")
    try:
        actual_pptx_hash = hashlib.sha256(Path(pptx_path).read_bytes()).hexdigest()
        input_record = record.get("input_pptx", {})
        if input_record.get("sha256") != actual_pptx_hash:
            audit.error("export_record input PPTX hash differs from delivered PPTX")
        recorded_input = input_record.get("path")
        if recorded_input and Path(recorded_input).resolve() != Path(pptx_path).resolve():
            audit.error("export_record input PPTX path differs from delivered PPTX")
    except OSError as exc:
        audit.error("cannot verify export_record input PPTX: %s" % exc)
    pdf_record = record.get("pdf")
    if not isinstance(pdf_record, dict):
        audit.error("export_record lacks PDF details")
    else:
        try:
            actual_pdf = Path(pdf_path).resolve()
            if Path(str(pdf_record.get("path", ""))).resolve() != actual_pdf:
                audit.error("export_record PDF path differs from requested final PDF")
            if pdf_record.get("sha256") != hashlib.sha256(actual_pdf.read_bytes()).hexdigest():
                audit.error("export_record PDF hash differs from delivered PDF")
            if pdf_record.get("page_count") is not None and pdf_record.get("page_count") != expected_pages:
                audit.error("export_record PDF page count differs from slide count")
        except OSError as exc:
            audit.error("cannot verify export_record PDF: %s" % exc)
    previews = record.get("previews")
    images = previews.get("images") if isinstance(previews, dict) else None
    if not isinstance(images, list) or len(images) != expected_pages or \
            (isinstance(previews, dict) and previews.get("png_count") != expected_pages):
        audit.error("export_record does not contain exactly one preview record per slide")
        images = images if isinstance(images, list) else []
    for index in range(1, expected_pages + 1):
        item = images[index - 1] if index <= len(images) and isinstance(images[index - 1], dict) else {}
        actual = Path(preview_dir) / ("slide-%03d.png" % index)
        try:
            recorded_path = Path(str(item.get("path", ""))).resolve()
            if recorded_path != actual.resolve():
                audit.error("export_record preview %d path differs from final preview" % index)
            if not actual.is_file():
                # audit_previews supplies the missing-file diagnostic too.
                continue
            if item.get("sha256") != hashlib.sha256(actual.read_bytes()).hexdigest():
                audit.error("export_record preview %d hash differs from delivered PNG" % index)
        except OSError as exc:
            audit.error("cannot verify export_record preview %d: %s" % (index, exc))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True)
    parser.add_argument("--mode", required=True, choices=("generate", "edit"))
    parser.add_argument("--result", required=True)
    parser.add_argument("--pptx", required=True)
    parser.add_argument("--template", required=True)
    parser.add_argument("--baseline", help="actual starting deck; required in edit mode")
    parser.add_argument("--version-index", required=True)
    parser.add_argument("--plan", required=True)
    parser.add_argument("--pdf", required=True)
    parser.add_argument("--preview-dir", required=True)
    parser.add_argument("--font-record", required=True)
    parser.add_argument("--export-record", required=True)
    parser.add_argument("--change-record", required=True)
    parser.add_argument("--expected-slides", type=int)
    parser.add_argument("--report", help="write full JSON audit report here")
    parser.add_argument("--warnings-as-errors", action="store_true")
    args = parser.parse_args(argv)
    if args.mode == "edit" and not args.baseline:
        parser.error("--baseline is required in edit mode")
    audit = Audit()
    deck = template = baseline = None
    try:
        case = read_json(args.case, audit)
        result = read_json(args.result, audit)
        plan = read_json(args.plan, audit)
        version_index = read_json(args.version_index, audit)
        font_record = read_json(args.font_record, audit)
        export_record = read_json(args.export_record, audit)
        change_record = read_json(args.change_record, audit)
        if case is not None and result is not None:
            audit_result(case, result, audit)
        if plan is not None and plan.get("mode") != args.mode:
            audit.error("plan mode differs from CLI mode")
        audit_versions(version_index, args.version_index, args.mode, args.baseline, args.pptx, audit)
        deck = open_zip(args.pptx, audit, "PPTX")
        template = open_zip(args.template, audit, "template")
        if args.mode == "edit":
            baseline = open_zip(args.baseline, audit, "baseline")
            audit_baseline_preservation(deck, baseline, audit)
        slides = slide_order(deck, audit)
        audit.metrics["slide_count"] = len(slides)
        if args.expected_slides is not None and args.expected_slides != len(slides):
            audit.error("expected %d slides, found %d" % (args.expected_slides, len(slides)))
        plan_slides = audit_plan_and_slides(deck, slides, plan, audit) if plan is not None else []
        audit_lineage(deck, template, slides, plan_slides, audit)
        expected = args.expected_slides if args.expected_slides is not None else len(slides)
        audit_pdf(args.pdf, expected, audit)
        audit_previews(args.preview_dir, expected, audit)
        if export_record is not None:
            audit_export_record(export_record, args.pptx, args.pdf, args.preview_dir, expected, audit)
        if not audit.errors and audit.warnings:
            audit.warn("mechanical audit has warnings; scientific and visual review remain necessary")
        if not audit.errors and not audit.warnings:
            audit.metrics["notice"] = "mechanical checks only; not scientific or visual certification"
        code = 1 if audit.errors or (args.warnings_as_errors and audit.warnings) else 0
    except SetupError as exc:
        audit.error(str(exc))
        code = 2
    except (OSError, KeyError, ET.ParseError, ValueError) as exc:
        audit.error("unexpected audit input failure: %s" % exc)
        code = 2
    finally:
        if deck is not None:
            deck.close()
        if template is not None:
            template.close()
        if baseline is not None:
            baseline.close()
    report = {"status": "error" if code else "ok", "errors": audit.errors,
              "warnings": audit.warnings, "metrics": audit.metrics,
              "scope": "mechanical package/plan/contract/render checks; not scientific certification"}
    if args.report:
        try:
            target = Path(args.report)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        except OSError as exc:
            print("audit_presentation: cannot write report: %s" % exc, file=sys.stderr)
            code = 2
    print(json.dumps(report, ensure_ascii=True, indent=2))
    return code


if __name__ == "__main__":
    sys.exit(main())
