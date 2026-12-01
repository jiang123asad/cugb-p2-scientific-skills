# Delivery and audit contract

## Required final artifact set

Unless the original `output_contract` names different paths, use these canonical files and also reference them from the corresponding contract fields:

```text
/app/output/
  result.json
  presentation.pptx
  presentation.pdf
  previews/slide-001.png ... slide-NNN.png
  source_inventory.json
  evidence_ledger.json
  evidence_map.json
  evidence_matrix.json
  talk_plan.json
  editorial_decisions.md
  speaker_notes.md
  qa.json
  qa.md
  backup_slides.md
  render_report.json
  audit_report.json
  versions/change_log.jsonl
```

The original contract controls field names and required structure. Canonical companion files provide reviewable detail; they do not authorize dropping or renaming contract fields. Store paths relative to `/app/output` in JSON where possible.

## Minimal companion schemas

`talk_plan.json`:

```json
{
  "case_id": "exact source case id",
  "constraints": {"audience": "...", "goal": "...", "slide_count": 2, "total_seconds": 120, "backup_count_rule": "..."},
  "slides": [{"slide": 1, "kind": "evidence", "story_role": "method", "claim": "...", "evidence_strength": "direct", "planned_seconds": 60, "evidence_ids": ["E1"], "number_ids": ["N1"], "visual": {"evidence_id": "E1", "source_id": "paper", "locator": "PDF p. 2, Fig. 1a", "path": "/app/work/figure.png"}, "audience_reason": "...", "transition": "..."}],
  "story_gaps": [{"role": "gap", "reason": "Only explain a genuinely absent/inapplicable core role; do not invent it."}],
  "decisions": [
    {"candidate": "...", "decision": "included", "rationale": "...", "evidence_ids": ["E1"], "disposition": "slide 1"},
    {"candidate": "...", "decision": "excluded", "rationale": "...", "evidence_ids": ["E2"], "disposition": "omitted"}
  ]
}
```

`source_inventory.json` has a top-level `sources` array. Each source has `source_id`, `path`, `sha256`, `role`, and optional `parse_status`/`limitations`. `evidence_ledger.json` has `evidence`, an array of `evidence_id`, `source_id`, `locator`, `excerpt`, `proposition`, `kind`, and `uncertainty`. An evidence entry may designate must-appear values with `key_numbers: [{"number_id": "N1", "display": "42%", "value": 42, "unit": "%", "conditions": "cohort/denominator/condition", "locator": "PDF p. 2, Table 1, row A"}]`. `display` is the exact source-faithful visible string; `value` is finite numeric; `unit` may be empty only for a dimensionless value; `conditions` carries denominator/conditions. When a slide uses that evidence, all its designated numbers are selected by default and their display strings must occur in visible action titles, bullets, or proposition-derived body text (not only a hidden plan claim). Use `number_ids` only to make that selection explicit; do not designate unimportant values merely to create work.

`evidence_map.json` has `slides`, exactly one entry per main slide:

```json
{
  "slides": [{
    "slide": 1,
    "kind": "evidence",
    "story_role": "method",
    "claim": "...",
    "evidence_strength": "direct",
    "evidence": [{"evidence_id": "E1", "source_id": "paper", "locator": "PDF p. 2, ¶1", "supports": "..."}],
    "planned_seconds": 60,
    "speaker_notes": "Non-duplicative delivery and transition",
    "uncertainty": "..."
  }]
}
```

Administrative entries use `kind: "administrative"`, `claim: null`, empty `evidence`, and strength `not_applicable`. An entry can duplicate the ledger locator for independent review; the helper verifies exact normalized source+locator pairs and any referenced evidence IDs against the ledger. Substantive visual bindings must point to ledger evidence used by that same slide. The builder also writes `evidence_matrix.json`: its `slides` exactly mirror the map and `evidence_coverage` gives each ledger item's main slides, Q&A questions, backups, and editorial dispositions. Thus a reviewer can check both page → source and source → page/Q&A without requiring irrelevant full-paper coverage.

`story_role` labels support the narrative audit in build/editorial/audit reports. The report lists the ordered problem/gap/method/result/limitation/conclusion chain and seconds per role. Missing labels/roles produce specific warnings, not a generic scientific-quality failure; use `story_gaps` with a concrete reason when a core role is truly absent or inapplicable. Invalid roles and contradictory gap explanations are errors.

`qa.json`:

```json
{
  "questions": [{
    "id": "Q1",
    "question": "...",
    "challenge_type": "controls",
    "answer_points": ["..."],
    "sources": [{"source_id": "paper", "locator": "PDF p. 2, ¶1"}],
    "uncertainty": "...",
    "answerability": "answerable",
    "backup_slide": "B1"
  }],
  "backup_slides": [{
    "id": "B1",
    "claim": "...",
    "sources": [{"source_id": "paper", "locator": "PDF p. 2, ¶1"}],
    "speaker_notes": "...",
    "uncertainty": "..."
  }]
}
```

Every Q&A and backup source must have a nonempty source ID and locator. An unanswerable question may use a source locator showing the closest relevant limitation and must say what is absent; it must not have an empty source list merely to bypass binding.

`render_report.json` records the actual exporter/render commands, versions, fonts observed/missing, and unresolved differences. Its `slides` array covers every final page in order; each entry has `slide`, `status`, `observations`, and `checks` for `claims_sources`, `notes`, `layout_text`, `images_fonts`, and `export_consistency`. Each check is `pass`, `fail`, `unknown`, or `not_applicable`; unresolved `fail`/`unknown` checks prevent a passing audit. `versions/change_log.jsonl` contains one JSON object per line with at least `version`, `change`, `reason`, `files`, and `status`; append rather than rewrite history.

## Helper CLI

### Initialize or repair the result skeleton

```bash
cd "$SKILL_DIR"
python scripts/audit_talk.py init-result --case /input/case.json --output /app/output/result.json
```

The initializer understands object-style field contracts, JSON-Schema-like `properties`, and lists of field descriptors. Unknown field specifications become `null`; strings become empty strings and arrays become empty arrays. Numbers/booleans remain `null` to avoid inventing values. Existing values are never overwritten. A missing `case_id`, duplicate JSON key, or unreadable contract is a nonzero failure. Result/report writes use same-directory atomic replacement.

### Deterministic editorial check and editable build

Run from the actual installed Skill root (the directory containing `SKILL.md`), assigned to `SKILL_DIR` as shown by `cd "$SKILL_DIR"` in each block:

```bash
cd "$SKILL_DIR"
python scripts/build_talk.py editorial-check --plan /app/output/talk_plan.json --ledger /app/output/evidence_ledger.json --qa /app/output/qa.json --report /app/output/editorial_report.json
python scripts/build_talk.py build --plan /app/output/talk_plan.json --ledger /app/output/evidence_ledger.json --qa /app/output/qa.json --template /input/template.pptx --output-dir /app/output
```

The build is deterministic across fresh output directories with identical inputs. Substantive slides use `action_title` when present, otherwise `claim`; administrative slides require `title`. Optional `bullets` is an array of source-grounded strings. `visual.path` points to a real supplied image and, on substantive pages, must carry a ledger-bound source/locator; optional visual pointer/use text is added to notes. Every used ledger item needs an included decision, every omitted item needs an exclusion, and an item cannot be both used and excluded. Q&A/backup-only evidence is valid reverse coverage and need not be falsely excluded. Q&A/backup source+locator pairs must exactly match the ledger and each question must share a locator with its linked backup. Question, backup, evidence, source, and key-number IDs must be unique in their respective scopes. Build writes to a staging directory and publishes the related artifact set with rollback; validation/build errors do not intentionally overwrite the last good deck.

### Real export and page review

```bash
cd "$SKILL_DIR"
python scripts/render_talk.py --pptx /app/output/presentation.pptx --output-dir /app/output --expected-slides 12 --exporter auto
# After actually inspecting every page:
python scripts/render_talk.py --pptx /app/output/presentation.pptx --output-dir /app/output --expected-slides 12 --exporter auto --review /app/work/page_review.json --require-reviewed
```

Review JSON is `{"slides": [{"slide": 1, "status": "pass", "observations": "page-specific evidence", "checks": {"claims_sources": "pass", "notes": "pass", "layout_text": "pass", "images_fonts": "pass", "export_consistency": "pass"}}]}` with one ordered entry per slide. Allowed check values are `pass`, `fail`, `unknown`, and `not_applicable`. Do not copy this example as a review without inspection. Without review JSON, export produces real files but a `review_required` report with unknown page checks. `--exporter python` is explicitly limited and does not certify Office rendering fidelity. Review input is validated before publication, and the PDF/previews/report publish transaction restores previous files on failure; the failure report remains honest rather than disguising the error.

### Audit

```bash
cd "$SKILL_DIR"
python scripts/audit_talk.py audit --case /input/case.json --output /app/output --expected-slides 12 --expected-seconds 720 --report /app/output/audit_report.json
```

Checks include:

- exact case ID and all original contract fields recursively, including declared value types; duplicate keys in any input/companion JSON are rejected rather than silently taking the last value;
- required artifact presence, PPTX package/slide count/editable text/nonempty notes, real PDF signature/page count, and CRC-valid PNG previews with exact count;
- exact slide sequence and finite decimal total time in both plan and evidence map, plus per-slide audience reason/transition and both included and excluded editorial decisions;
- evidence/source/ledger exact locator cross-links, substantive visual bindings, designated key-number visibility, and source-bound uncertainty for all substantive pages;
- forward/reverse `evidence_matrix.json` consistency across main slides, Q&A, backups, and editorial dispositions;
- source-bound Q&A and backups, including answerability and exact question/backup locator consistency;
- action/assertion titles, audience/goal rationale, evidence coverage/exclusions, and paper-section-order heuristics;
- final PPTX/PDF SHA-256 continuity with the recorded export operations;
- page-level visual review records for every final slide;
- parseable change records.

Diagnostics are sorted and written deterministically. Any failed check exits `1`; bad CLI/input exits `2`. Warnings do not certify quality and are not a substitute for full visual/source review.

## Version discipline

Checkpoint `result.json` after inventory, evidence ledger, narrative plan, draft PPTX, export, and final audit. Keep intermediate working files in `/app/work/versions` and copy only final deliverables to `/app/output`. If a later step fails, leave the last honest artifact and add a failure change record. Never replace real output with an empty file merely to satisfy a filename check.
