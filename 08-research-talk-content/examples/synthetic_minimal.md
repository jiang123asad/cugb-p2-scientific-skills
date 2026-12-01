# Synthetic minimal example — not an official answer

All material, identifiers, and claims below are invented solely to demonstrate the interface.

## Synthetic inputs

`/input/task.md`:

```text
Prepare a two-slide, 120-second talk for methods collaborators. Goal: decide whether the invented comparison supports a causal claim. Use the supplied two-page note and simple template.
```

`/input/case.json`:

```json
{
  "case_id": "synthetic-talk-001",
  "output_contract": {
    "presentation": {"type": "string"},
    "evidence": {"type": "array"},
    "status": {"type": "string"},
    "uncertainty": {"type": "array"}
  },
  "materials": ["synthetic_note.pdf"],
  "template": "synthetic_template.pptx"
}
```

`synthetic_note.pdf` is an actually supplied two-page invented note in this hypothetical example. Its complete synthetic scientific text is: page 1, paragraph 2, “Group A received treatment X; group B received no treatment.” Page 2, paragraph 1, “Assignment was not randomized.” No such official file is bundled with this Skill.

## Synthetic working decisions

- Audience: methods collaborators; no basic definition of randomization needed.
- Narrative: comparison definition first (`story_role: "method"`), causal boundary second (`story_role: "limitation"`)—not a section-by-section paper summary.
- The two-page note supplies no separate problem, gap, result, or conclusion passage; the plan records those four `story_gaps` with that reason rather than inventing a full-paper chain.
- Inclusion: non-random assignment is included because it determines the goal.
- Exclusion: invented background history is omitted as irrelevant; no historical claims are fabricated.
- Time: slide 1 = 60 seconds, slide 2 = 60 seconds; Q&A is outside the slot.

Synthetic evidence entries:

```json
{
  "evidence": [
    {"evidence_id": "E1", "source_id": "note", "locator": "PDF p. 1, ¶2", "excerpt": "Group A received treatment X; group B received no treatment.", "proposition": "The note defines a comparison.", "kind": "method", "uncertainty": "None beyond transcription."},
    {"evidence_id": "E2", "source_id": "note", "locator": "PDF p. 2, ¶1", "excerpt": "Assignment was not randomized.", "proposition": "Causal attribution is not established.", "kind": "limitation", "uncertainty": "Other design details are not supplied."}
  ]
}
```

The quoted sentences are fictitious example data, not scientific findings or official answers. The second evidence item supports a limitation, not proof that no causal effect exists.

## Synthetic final paths and checks

The run would create `presentation.pptx`, `presentation.pdf`, `previews/slide-001.png`, `previews/slide-002.png`, the evidence/plan/Q&A/version companions, and a `result.json` with exactly `presentation`, `evidence`, `status`, `uncertainty`, plus the required `case_id`. Q1 asks whether the comparison is causal, cites E2's locator, and links backup B1 showing the assignment limitation.

Set `SKILL_DIR` to the actual installed Skill root (the directory containing `SKILL.md`), then run:

```bash
cd "$SKILL_DIR"
python scripts/audit_talk.py init-result --case /input/case.json --output /app/output/result.json
python scripts/build_talk.py editorial-check --plan /app/output/talk_plan.json --ledger /app/output/evidence_ledger.json --qa /app/output/qa.json --report /app/output/editorial_report.json
python scripts/build_talk.py build --plan /app/output/talk_plan.json --ledger /app/output/evidence_ledger.json --qa /app/output/qa.json --template /input/synthetic_template.pptx --output-dir /app/output
python scripts/render_talk.py --pptx /app/output/presentation.pptx --output-dir /app/output --expected-slides 2 --exporter auto
# Supply actual per-page observations before final audit:
python scripts/render_talk.py --pptx /app/output/presentation.pptx --output-dir /app/output --expected-slides 2 --exporter auto --review /app/work/page_review.json --require-reviewed
python scripts/audit_talk.py audit --case /input/case.json --output /app/output --expected-slides 2 --expected-seconds 120 --report /app/output/audit_report.json
```

Expected audit success applies only after real files and all companion schemas exist. Missing or empty stand-ins must fail; no successful formal-case output is included here.
