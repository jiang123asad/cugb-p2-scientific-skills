#!/usr/bin/env python3
"""Synthetic production tests; no official case data or scientific claims."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path, PurePosixPath
from types import SimpleNamespace
from unittest import mock
from xml.etree import ElementTree as ET

try:
    from pptx import Presentation
except ImportError:  # the suite skips instead of erroring in a bare environment
    Presentation = None
    PPTX_AVAILABLE = False
else:
    PPTX_AVAILABLE = True

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "scripts" / "build_talk.py"
RENDER = ROOT / "scripts" / "render_talk.py"
AUDIT = ROOT / "scripts" / "audit_talk.py"
_build_spec = importlib.util.spec_from_file_location("talk_build_for_production_tests", ROOT / "scripts" / "build_talk.py")
assert _build_spec is not None and _build_spec.loader is not None
build_talk = importlib.util.module_from_spec(_build_spec)
_build_spec.loader.exec_module(build_talk)
_audit_spec = importlib.util.spec_from_file_location("talk_audit_for_production_tests", AUDIT)
assert _audit_spec is not None and _audit_spec.loader is not None
audit_talk = importlib.util.module_from_spec(_audit_spec)
_audit_spec.loader.exec_module(audit_talk)
_render_spec = importlib.util.spec_from_file_location("talk_render_for_production_tests", RENDER)
assert _render_spec is not None and _render_spec.loader is not None
render_talk = importlib.util.module_from_spec(_render_spec)
_render_spec.loader.exec_module(render_talk)


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def run(command: list[object]) -> subprocess.CompletedProcess[str]:
    return subprocess.run([str(x) for x in command], capture_output=True, text=True, check=False)


def fixture(root: Path) -> tuple[Path, Path, Path, Path]:
    template = root / "synthetic_template.pptx"
    prs = Presentation()
    prs.save(template)
    ledger = root / "evidence_ledger.json"
    write_json(ledger, {"evidence": [
        {"evidence_id": "E1", "source_id": "synthetic-note", "locator": "page 1, paragraph 2", "excerpt": "Group A received treatment X; group B received no treatment.", "proposition": "The invented note defines two comparison groups.", "kind": "method", "uncertainty": "No other design details are supplied."},
        {"evidence_id": "E2", "source_id": "synthetic-note", "locator": "page 2, paragraph 1", "excerpt": "Assignment was not randomized.", "proposition": "The invented note does not establish causal attribution.", "kind": "limitation", "uncertainty": "Other confounding controls are not supplied."},
    ]})
    common = {"audience_reason": "Methods collaborators need this evidence to assess the causal decision.", "uncertainty": "Only the invented note is available."}
    plan = root / "talk_plan.json"
    write_json(plan, {
        "case_id": "synthetic-production-test", "constraints": {"audience": "methods collaborators", "goal": "decide whether the comparison supports causal attribution", "slide_count": 2, "total_seconds": 120},
        "slides": [
            {"slide": 1, "layout": "Title Slide", "kind": "evidence", "story_role": "method", "action_title": "The note defines treatment and comparison groups", "claim": "The invented note defines treatment and comparison groups.", "evidence_strength": "direct", "evidence_ids": ["E1"], "planned_seconds": 60, "transition": "Next, the assignment limitation bounds interpretation.", **common},
            {"slide": 2, "layout": "Title and Content", "kind": "evidence", "story_role": "limitation", "action_title": "Non-random assignment bounds causal attribution", "claim": "The invented note does not establish causal attribution.", "evidence_strength": "direct", "evidence_ids": ["E2"], "planned_seconds": 60, "transition": "Close by stating what additional design evidence would be needed.", **common},
        ],
        "decisions": [
            {"candidate": "Comparison definition and assignment limitation", "decision": "included", "rationale": "Both are decisive for the methods audience's causal goal.", "evidence_ids": ["E1", "E2"], "disposition": "slides 1 and 2"},
            {"candidate": "Unsupplied historical background", "decision": "excluded", "rationale": "It is absent from the source and would consume time without supporting the goal.", "evidence_ids": [], "disposition": "omitted; no content invented"},
        ],
    })
    qa = root / "qa.json"
    binding = {"evidence_id": "E2", "source_id": "synthetic-note", "locator": "page 2, paragraph 1"}
    write_json(qa, {
        "questions": [{"id": "Q1", "question": "Does the comparison prove causality?", "challenge_type": "limitations", "answer_points": ["No causal attribution is established because assignment was not randomized."], "sources": [binding], "uncertainty": "Other design details are not supplied.", "answerability": "answerable", "backup_slide": "B1"}],
        "backup_slides": [{"id": "B1", "claim": "Non-random assignment is the stated causal boundary.", "sources": [binding], "speaker_notes": "Answer that no causal attribution is established because assignment was not randomized.", "uncertainty": "Other design details are not supplied."}],
    })
    return template, plan, ledger, qa


def complete_fixture(root: Path) -> tuple[Path, Path]:
    """Build a fully auditable synthetic delivery for independent audit tests."""
    template, plan, ledger, qa = fixture(root)
    output = root / "complete"
    result = run([sys.executable, BUILD, "build", "--plan", plan, "--ledger", ledger, "--qa", qa, "--template", template, "--output-dir", output])
    if result.returncode:
        raise AssertionError(result.stderr)
    for source in (plan, ledger, qa):
        shutil.copyfile(source, output / source.name)
    note = root / "synthetic_note.txt"
    note.write_text("Synthetic note fixture only.\n", encoding="utf-8")
    write_json(output / "source_inventory.json", {"sources": [{"source_id": "synthetic-note", "path": str(note), "sha256": hashlib.sha256(note.read_bytes()).hexdigest(), "role": "invented test source"}]})
    checks = ("claims_sources", "notes", "layout_text", "images_fonts", "export_consistency")
    review = root / "review.json"
    write_json(review, {"slides": [{"slide": n, "status": "pass", "observations": "Synthetic test fixture: every exported page and its source/notes mapping reviewed for audit-contract execution.", "checks": {key: "pass" for key in checks}} for n in (1, 2)]})
    result = run([sys.executable, RENDER, "--pptx", output / "presentation.pptx", "--output-dir", output, "--expected-slides", 2, "--exporter", "python", "--review", review, "--dpi", 90])
    if result.returncode:
        raise AssertionError(result.stderr)
    case = root / "case.json"
    write_json(case, {"case_id": "synthetic-production-test", "output_contract": {"presentation": {"type": "string"}, "evidence": {"type": "array"}, "status": {"type": "string"}, "uncertainty": {"type": "array"}}})
    write_json(output / "result.json", {"case_id": "synthetic-production-test", "presentation": "presentation.pptx", "evidence": ["evidence_map.json"], "status": "complete", "uncertainty": ["Synthetic test only; limited Python renderer is disclosed."]})
    return output, case


def audit_fixture(output: Path, case: Path) -> subprocess.CompletedProcess[str]:
    return run([sys.executable, AUDIT, "audit", "--case", case, "--output", output, "--expected-slides", 2, "--expected-seconds", 120, "--report", output / "audit_report.json"])


@unittest.skipUnless(PPTX_AVAILABLE, 'python-pptx is not installed')
class TalkProductionTests(unittest.TestCase):
    def test_init_result_ignores_completion_and_nonexistent_artifact_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            case = root / "case.json"
            write_json(case, {"case_id": "init-defaults", "output_contract": {"type": "object", "properties": {
                "status": {"type": "string", "default": "complete"},
                "state": {"type": "string", "default": "complete"},
                "presentation": {"type": "string", "default": "not-created.pptx"},
                "artifacts": {"type": "object", "properties": {"pdf": {"type": "string", "default": "not-created.pdf"}}},
            }}})
            result_path = root / "result.json"
            initialized = run([sys.executable, AUDIT, "init-result", "--case", case, "--output", result_path])
            self.assertEqual(initialized.returncode, 0, initialized.stderr)
            result = json.loads(result_path.read_text(encoding="utf-8"))
            self.assertEqual(result["status"], "partial")
            self.assertEqual(result["state"], "partial")
            self.assertEqual(result["presentation"], "")
            self.assertEqual(result["artifacts"]["pdf"], "")
            self.assertFalse((root / "not-created.pptx").exists())
            self.assertFalse((root / "not-created.pdf").exists())

    def test_layout_selection_covers_all_masters_and_disambiguates_names(self) -> None:
        def layout(name: str, part: str) -> SimpleNamespace:
            return SimpleNamespace(name=name, part=SimpleNamespace(partname=part), placeholders=[])
        first = layout("Shared", "/ppt/slideLayouts/slideLayout1.xml")
        second = layout("Second master", "/ppt/slideLayouts/slideLayout20.xml")
        duplicate = layout("Shared", "/ppt/slideLayouts/slideLayout21.xml")
        prs = SimpleNamespace(slide_masters=[SimpleNamespace(slide_layouts=[first]),
                                             SimpleNamespace(slide_layouts=[second, duplicate])],
                              slide_layouts=[first])
        self.assertIs(build_talk.select_layout(prs, {"layout": "ppt/slideLayouts/slideLayout20.xml"}, 1), second)
        with self.assertRaises(build_talk.BuildError) as caught:
            build_talk.select_layout(prs, {"layout": "Shared"}, 1)
        self.assertIn("ambiguous across slide masters", str(caught.exception))

    def test_build_editorial_success_determinism_and_real_inheritance(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            template, plan, ledger, qa = fixture(root)
            hashes = []
            for name in ("out-a", "out-b"):
                output = root / name
                result = run([sys.executable, BUILD, "build", "--plan", plan, "--ledger", ledger, "--qa", qa, "--template", template, "--output-dir", output])
                self.assertEqual(result.returncode, 0, result.stderr)
                deck = output / "presentation.pptx"
                hashes.append(hashlib.sha256(deck.read_bytes()).hexdigest())
                self.assertTrue((output / "evidence_map.json").is_file())
                self.assertIn("Non-random assignment", (output / "qa.md").read_text(encoding="utf-8") + (output / "backup_slides.md").read_text(encoding="utf-8"))
            self.assertEqual(hashes[0], hashes[1], "fresh deterministic builds must be byte-identical")
            final = Presentation(str(root / "out-a" / "presentation.pptx"))
            self.assertEqual(len(final.slides), 2)
            for slide in final.slides:
                notes = slide.notes_slide.notes_text_frame.text
                self.assertIn("Timing:", notes)
                self.assertIn("Transition:", notes)
                self.assertIn("Audience purpose:", notes)
                self.assertTrue(any(shape.has_text_frame and shape.text.strip() for shape in slide.shapes))
            with zipfile.ZipFile(root / "out-a" / "presentation.pptx") as package:
                rel_ns = "http://schemas.openxmlformats.org/package/2006/relationships"
                for number in (1, 2):
                    rels = ET.fromstring(package.read(f"ppt/slides/_rels/slide{number}.xml.rels"))
                    layout = next(node for node in rels.findall(f"{{{rel_ns}}}Relationship") if node.get("Type", "").endswith("/slideLayout"))
                    layout_part = f"ppt/{PurePosixPath('slides') / layout.get('Target', '')}"
                    layout_part = str(PurePosixPath(layout_part))
                    # Normalize ../ in the relationship target.
                    parts: list[str] = []
                    for part in PurePosixPath("ppt/slides", layout.get("Target", "")).parts:
                        if part == "..": parts.pop()
                        elif part not in ("", "."): parts.append(part)
                    layout_part = "/".join(parts)
                    layout_rels = ET.fromstring(package.read(str(PurePosixPath(layout_part).parent / "_rels" / (PurePosixPath(layout_part).name + ".rels"))))
                    master = next(node for node in layout_rels.findall(f"{{{rel_ns}}}Relationship") if node.get("Type", "").endswith("/slideMaster"))
                    master_parts: list[str] = []
                    for part in PurePosixPath(layout_part).parent.joinpath(master.get("Target", "")).parts:
                        if part == "..": master_parts.pop()
                        elif part not in ("", "."): master_parts.append(part)
                    master_part = "/".join(master_parts)
                    master_rels = ET.fromstring(package.read(str(PurePosixPath(master_part).parent / "_rels" / (PurePosixPath(master_part).name + ".rels"))))
                    self.assertTrue(any(node.get("Type", "").endswith("/theme") for node in master_rels.findall(f"{{{rel_ns}}}Relationship")))
            check = run([sys.executable, BUILD, "editorial-check", "--plan", plan, "--ledger", ledger, "--qa", qa, "--report", root / "editorial.json"])
            self.assertEqual(check.returncode, 0, check.stderr)

    def test_invalid_time_action_title_and_qa_fail_without_deck(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            template, plan_path, ledger, qa_path = fixture(root)
            plan = json.loads(plan_path.read_text(encoding="utf-8"))
            plan["slides"][0]["action_title"] = "Introduction"
            plan["slides"][0]["planned_seconds"] = 30
            write_json(plan_path, plan)
            qa = json.loads(qa_path.read_text(encoding="utf-8"))
            qa["questions"][0]["backup_slide"] = "missing"
            write_json(qa_path, qa)
            output = root / "failed"
            result = run([sys.executable, BUILD, "build", "--plan", plan_path, "--ledger", ledger, "--qa", qa_path, "--template", template, "--output-dir", output])
            self.assertEqual(result.returncode, 1)
            self.assertFalse((output / "presentation.pptx").exists())
            report = json.loads((output / "build_report.json").read_text(encoding="utf-8"))
            self.assertEqual(report["status"], "fail")
            self.assertTrue(any("action" in error for error in report["errors"]))
            self.assertTrue(any("backup" in error for error in report["errors"]))

    def test_missing_python_pptx_is_honest_failure(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            template, plan, ledger, qa = fixture(root)
            output = root / "no-pptx-library"
            result = run([sys.executable, "-S", BUILD, "build", "--plan", plan, "--ledger", ledger, "--qa", qa, "--template", template, "--output-dir", output])
            self.assertEqual(result.returncode, 2)
            self.assertFalse((output / "presentation.pptx").exists())
            self.assertIn("python-pptx", result.stderr)
            self.assertEqual(json.loads((output / "build_report.json").read_text(encoding="utf-8"))["status"], "fail")

    def test_complete_original_audit_contract(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            output, case = complete_fixture(Path(temporary))
            audited = audit_fixture(output, case)
            self.assertEqual(audited.returncode, 0, audited.stderr)
            report = json.loads((output / "audit_report.json").read_text(encoding="utf-8"))
            self.assertEqual(report["status"], "pass")
            self.assertTrue((output / "evidence_matrix.json").is_file())
            self.assertEqual(report["narrative_audit"]["role_seconds"]["method"], "60")

    def test_infinite_time_and_unbound_visual_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            _, plan_path, ledger_path, qa_path = fixture(root)
            plan = json.loads(plan_path.read_text(encoding="utf-8"))
            plan["constraints"]["total_seconds"] = "Infinity"
            plan["slides"][0]["planned_seconds"] = "Infinity"
            plan["slides"][0]["visual"] = {"evidence_id": "E1", "source_id": "synthetic-note", "locator": "page 99, Fig. 99"}
            errors, _, _ = build_talk.validate_plan(plan, json.loads(ledger_path.read_text(encoding="utf-8")), json.loads(qa_path.read_text(encoding="utf-8")))
            self.assertTrue(any("positive finite numeric" in error for error in errors), errors)
            self.assertTrue(any("visual evidence/source/locator binding is inconsistent" in error for error in errors), errors)

    def test_key_number_is_required_on_visible_slide(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            _, plan_path, ledger_path, qa_path = fixture(root)
            ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
            ledger["evidence"][0]["key_numbers"] = [{"number_id": "N1", "display": "42 participants", "value": 42, "unit": "participants", "conditions": "invented group A only", "locator": "page 1, paragraph 2"}]
            plan = json.loads(plan_path.read_text(encoding="utf-8"))
            plan["slides"][0]["bullets"] = ["The source reports 42 participants in invented group A."]
            errors, _, _ = build_talk.validate_plan(plan, ledger, json.loads(qa_path.read_text(encoding="utf-8")))
            self.assertEqual(errors, [], errors)
            plan["slides"][0].pop("bullets")
            errors, _, _ = build_talk.validate_plan(plan, ledger, json.loads(qa_path.read_text(encoding="utf-8")))
            self.assertTrue(any("N1 display '42 participants' is absent" in error for error in errors), errors)
            plan["slides"][0]["number_ids"] = []
            errors, _, _ = build_talk.validate_plan(plan, ledger, json.loads(qa_path.read_text(encoding="utf-8")))
            self.assertTrue(any("omits key numbers designated by its evidence: N1" in error for error in errors), errors)

    def test_qa_only_evidence_has_reverse_coverage_without_exclusion(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            _, plan_path, ledger_path, qa_path = fixture(root)
            ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
            ledger["evidence"].append({"evidence_id": "E3", "source_id": "synthetic-note", "locator": "page 2, paragraph 3", "excerpt": "The comparison was not preregistered.", "proposition": "Preregistration is not reported.", "kind": "limitation", "uncertainty": "Only the invented note is available."})
            plan = json.loads(plan_path.read_text(encoding="utf-8"))
            plan["decisions"].append({"candidate": "Preregistration status", "decision": "included", "rationale": "Reserve this limitation for the anticipated reproducibility question.", "evidence_ids": ["E3"], "disposition": "Q&A backup B1"})
            qa = json.loads(qa_path.read_text(encoding="utf-8"))
            qa["backup_slides"][0]["sources"].append({"evidence_id": "E3", "source_id": "synthetic-note", "locator": "page 2, paragraph 3"})
            errors, _, _ = build_talk.validate_plan(plan, ledger, qa)
            self.assertEqual(errors, [], errors)

    def test_narrative_audit_names_missing_chain_and_role_seconds(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            _, plan_path, _, _ = fixture(root)
            report, errors, warnings = build_talk.narrative_audit(json.loads(plan_path.read_text(encoding="utf-8")))
            self.assertEqual(errors, [])
            self.assertEqual(report["role_seconds"], {"limitation": "60", "method": "60"})
            self.assertEqual(report["unexplained_missing_core_roles"], ["problem", "gap", "result", "conclusion"])
            self.assertTrue(any("Core narrative roles" in warning for warning in warnings))

    def test_audit_rejects_locator_mismatch_and_duplicate_question_id(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            output, case = complete_fixture(Path(temporary))
            evidence_map_path = output / "evidence_map.json"
            evidence_map = json.loads(evidence_map_path.read_text(encoding="utf-8"))
            evidence_map["slides"][0]["evidence"][0]["locator"] = "page 99, Fig. 99"
            write_json(evidence_map_path, evidence_map)
            qa_path = output / "qa.json"
            qa = json.loads(qa_path.read_text(encoding="utf-8"))
            qa["questions"].append(dict(qa["questions"][0]))
            write_json(qa_path, qa)
            audited = audit_fixture(output, case)
            self.assertEqual(audited.returncode, 1)
            report = json.loads((output / "audit_report.json").read_text(encoding="utf-8"))
            self.assertTrue(any("does not exactly match ledger evidence E1" in error for error in report["errors"]), report["errors"])
            self.assertTrue(any("duplicate Q&A question ID Q1" in error for error in report["errors"]), report["errors"])

    def test_invalid_review_preserves_last_good_pdf_and_previews(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            output, _ = complete_fixture(root)
            paths = [output / "presentation.pdf", *(output / "previews" / f"slide-{n:03d}.png" for n in (1, 2))]
            before = [hashlib.sha256(path.read_bytes()).hexdigest() for path in paths]
            bad_review = root / "bad-review.json"
            bad_review.write_text("{not json", encoding="utf-8")
            result = run([sys.executable, RENDER, "--pptx", output / "presentation.pptx", "--output-dir", output, "--expected-slides", 2, "--exporter", "python", "--review", bad_review, "--dpi", 90])
            self.assertEqual(result.returncode, 2)
            after = [hashlib.sha256(path.read_bytes()).hexdigest() for path in paths]
            self.assertEqual(after, before)
            self.assertEqual(json.loads((output / "render_report.json").read_text(encoding="utf-8"))["status"], "fail")

    def test_build_failure_restores_last_good_deck(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            template, plan_path, ledger_path, qa_path = fixture(root)
            output = root / "recovery"
            args = SimpleNamespace(plan=plan_path, ledger=ledger_path, qa=qa_path, template=template, output_dir=output)
            self.assertEqual(build_talk.command_build(args), 0)
            deck = output / "presentation.pptx"
            before = hashlib.sha256(deck.read_bytes()).hexdigest()
            with mock.patch.object(build_talk, "canonicalize_zip", side_effect=build_talk.BuildError("injected canonicalization failure")):
                with self.assertRaises(build_talk.BuildError):
                    build_talk.command_build(args)
            self.assertEqual(hashlib.sha256(deck.read_bytes()).hexdigest(), before)
            self.assertTrue((output / "evidence_map.json").is_file())

    def test_atomic_init_preserves_previous_result_on_replace_failure(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            case = root / "case.json"
            write_json(case, {"case_id": "atomic-init", "output_contract": {"status": {"type": "string"}, "new_field": {"type": "array"}}})
            result = root / "result.json"
            original = {"case_id": "atomic-init", "status": "partial", "custom": "keep"}
            write_json(result, original)
            with mock.patch.object(audit_talk.os, "replace", side_effect=OSError("injected replace failure")):
                with self.assertRaises(audit_talk.InputError):
                    audit_talk.command_init(SimpleNamespace(case=case, output=result))
            self.assertEqual(json.loads(result.read_text(encoding="utf-8")), original)

    def test_output_contract_type_mismatch_is_named(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            output, case = complete_fixture(Path(temporary))
            result_path = output / "result.json"
            result = json.loads(result_path.read_text(encoding="utf-8"))
            result["presentation"] = ["not", "a", "string"]
            write_json(result_path, result)
            audited = audit_fixture(output, case)
            self.assertEqual(audited.returncode, 1)
            report = json.loads((output / "audit_report.json").read_text(encoding="utf-8"))
            self.assertTrue(any("output_contract field presentation expects type 'string'" in error for error in report["errors"]), report["errors"])

    def test_duplicate_json_fields_are_rejected_everywhere(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            duplicate = root / "duplicate.json"
            duplicate.write_text('{"case_id": "first", "case_id": "second"}', encoding="utf-8")
            with self.assertRaises(audit_talk.InputError):
                audit_talk.read_json(duplicate)
            with self.assertRaises(build_talk.BuildError):
                build_talk.read_json(duplicate)
            review = root / "review.json"
            review.write_text('{"slides": [], "slides": []}', encoding="utf-8")
            with self.assertRaises(render_talk.RenderError):
                render_talk.load_review(review, 1, render_talk.TALK_CHECKS)

    def test_administrative_title_survives_null_claim(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            template, plan_path, ledger_path, qa_path = fixture(root)
            plan = json.loads(plan_path.read_text(encoding="utf-8"))
            first = plan["slides"][0]
            first.update({"kind": "administrative", "title": "Synthetic causal review", "claim": None, "evidence_strength": "not_applicable", "evidence_ids": []})
            first.pop("action_title")
            first.pop("story_role")
            plan["decisions"][0]["evidence_ids"] = ["E2"]
            plan["decisions"].append({"candidate": "Comparison definition", "decision": "excluded", "rationale": "The opening page is administrative and the two-slide slot is reserved for the causal boundary.", "evidence_ids": ["E1"], "disposition": "omitted from this synthetic variant"})
            write_json(plan_path, plan)
            output = root / "administrative"
            result = run([sys.executable, BUILD, "build", "--plan", plan_path, "--ledger", ledger_path, "--qa", qa_path, "--template", template, "--output-dir", output])
            self.assertEqual(result.returncode, 0, result.stderr)
            deck = Presentation(str(output / "presentation.pptx"))
            self.assertEqual(deck.slides[0].shapes.title.text, "Synthetic causal review")
            evidence_map = json.loads((output / "evidence_map.json").read_text(encoding="utf-8"))
            self.assertEqual(evidence_map["slides"][0]["action_title"], "Synthetic causal review")

    def test_real_python_export_and_honest_failure(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            template, plan, ledger, qa = fixture(root)
            built = root / "built"
            result = run([sys.executable, BUILD, "build", "--plan", plan, "--ledger", ledger, "--qa", qa, "--template", template, "--output-dir", built])
            self.assertEqual(result.returncode, 0, result.stderr)
            exported = root / "exported"
            result = run([sys.executable, RENDER, "--pptx", built / "presentation.pptx", "--output-dir", exported, "--expected-slides", 2, "--exporter", "python", "--dpi", 90])
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue((exported / "presentation.pdf").read_bytes().startswith(b"%PDF-"))
            for number in (1, 2):
                self.assertTrue((exported / "previews" / f"slide-{number:03d}.png").read_bytes().startswith(b"\x89PNG"))
            report = json.loads((exported / "render_report.json").read_text(encoding="utf-8"))
            self.assertEqual(report["status"], "review_required")
            self.assertEqual(report["pptx_sha256"], hashlib.sha256((built / "presentation.pptx").read_bytes()).hexdigest())
            self.assertTrue(all(slide["status"] == "unknown" for slide in report["slides"]))
            bad = root / "bad.pptx"
            bad.write_bytes(b"not a presentation")
            failed = root / "failed-render"
            result = run([sys.executable, RENDER, "--pptx", bad, "--output-dir", failed, "--expected-slides", 1, "--exporter", "python"])
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse((failed / "presentation.pdf").exists())
            self.assertEqual(json.loads((failed / "render_report.json").read_text(encoding="utf-8"))["status"], "fail")


if __name__ == "__main__":
    unittest.main(verbosity=2)
