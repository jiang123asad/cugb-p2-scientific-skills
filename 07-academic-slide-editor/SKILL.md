---
name: 07-academic-slide-editor
description: Generate evidence-bound academic PPTX decks and perform source-preserving, slide/shape-scoped iterative edits on supplied starting decks, with immutable baselines, semantic version diffs, genuine template inheritance, additive notes, real PDF/PNG exports, and complete change/font/export records. Use for academic deck generation plus revision; not for unsupported scientific rewriting or whole-deck destructive reconstruction.
---

# Academic slide generation and source-preserving editor

Support two modes without confusing them: **generate** a fixed-length deck from actual scientific sources and template, or **edit/adapt** the actual starting deck through scoped versions. Both modes preserve claim–evidence–source mappings; edit mode additionally proves what changed and what stayed intact.

## Quick start

1. Read `/input/task.md`, `/input/case.json`, sources, the actual template, and any required starting deck.
2. Run `scripts/result_bootstrap.py`; freeze the baseline for edit mode.
3. Generate with `scripts/build_deck.py` or edit with `scripts/scoped_edit.py` plus `scripts/pptx_diff.py`.
4. Export with `scripts/render_deck.py`, inspect all pages, run `scripts/quality_gate.py`, then `scripts/audit_presentation.py`.
5. Finalize with honest status; a technical pass is not scientific approval.

## Trigger and boundary

**Trigger when** asked to generate an academic presentation from supplied research, revise academic slides for audience/language/length, insert a sourced figure/table, change speaker notes, or perform local PPTX edits with version history and per-slide diffs.

**Do not trigger for** decks without supplied/verifiable scientific content; decorative redesign detached from evidence; fabricating charts, citations, numbers, or reviewer results; exact redigitization from unreadable raster images; arbitrary Office automation unrelated to academic content; or tasks that explicitly forbid editing the source deck. Do not produce official answers, formal benchmark outputs, or scientific-quality claims based only on file checks.

## Runtime invariants

1. Read the actual `/input/task.md`, `/input/case.json`, all source papers/materials, the actual template, the actual starting deck whenever edit/adapt is requested or required, and `environment/resources.yaml`. Use case-provided paths and observed tools. Record the actual resources path if the harness resolves it elsewhere.
2. Extract exact `case_id`, audience, language, duration, fixed slide count/range, allowed edits, required outputs, and original `output_contract`. Never silently change fixed audience/time/count, renumber scientific figures/tables, or treat a suggested layout as permission to replace a master.
3. Use `/app/work` for immutable input copies, extraction, version workspaces, logs, and temporary renders. Use `/app/output` for deliverables. Never alter `/input`, the original template, the original starting deck, or the installed Skill.
4. Write an honest partial `/app/output/result.json` before parsing/generation/editing. Preserve every original contract field and nesting/schema, update atomically after each stage, and distinguish missing inputs, unreadable evidence, unsupported edits, tool failures, and successful mechanical checks.
5. Preserve numeric values, decimal precision, units, intervals, signs, conditions, attribution, evidence strength, and original figure/table/equation numbers. Never invent missing scientific content. A user request to “improve” a result does not authorize changing its scientific meaning.
6. Generate genuine editable PPTX content using actual masters/layouts/placeholders. In local edit mode, preserve all untouched slides, masters, layouts, themes, media, embedded objects, and unknown package parts. Do not rebuild the deck from scratch merely to change one text run.
7. Export a real PDF and one real PNG per slide from the actual final deck; inspect all pages. If dependencies or export fail, deliver honest partial artifacts and errors, never fake previews or success records.
8. Budget is **900 seconds and 64 model calls**. Save an honest partial result and a usable PPTX early; target a validated deck with real exports by ~600 seconds, then finish page-level review and the audit. When time is short, prioritize required artifacts and disclosed limitations over extra polish.

## Bootstrap for both modes

Inventory inputs and SHA-256 hashes in `/app/work/source_registry.json`; inventory actual tools/versions from `environment/resources.yaml`. Create `/app/work/constraints.json` with source locators for every fixed constraint. Initialize result and pending records:

```bash
: "${ACADEMIC_EDITOR_SKILL_DIR:?Set this to the actual installed directory containing this SKILL.md}"
test -f "$ACADEMIC_EDITOR_SKILL_DIR/scripts/result_bootstrap.py"
python "$ACADEMIC_EDITOR_SKILL_DIR/scripts/result_bootstrap.py" \
  --case /input/case.json --output /app/output/result.json
```

Resolve `ACADEMIC_EDITOR_SKILL_DIR` from the runtime's installed-Skill manifest/location, never a guessed global path. The standard-library helper refuses accidental overwrite; `--merge` is only for a deliberate resume. Inspect ambiguous contracts manually and retain every field. Initialize `/app/output/change_record.json`, `/app/output/font_record.json`, `/app/output/export_record.json`, and `/app/output/versions/index.json` with pending/empty states, not successes. Details: [references/runtime-and-result.md](references/runtime-and-result.md).

## Mode A — generate an evidence-bound academic deck

1. **Extract before outlining.** Use the actual PDF tools to capture page-bounded verbatim text, captions, source object numbers, visual assets, and access limits. Build the ledger in [references/evidence-and-plan.md](references/evidence-and-plan.md). Do not infer content from filename, domain label, or abstract alone.
2. **Plan the narrative.** For the fixed audience/time/count, draft `/app/work/evidence_map.draft.json` and resolve actual bindings into `/app/output/evidence_map.json`: one primary claim per slide, narrative role, audience takeaway, seconds, source-backed evidence, visual provenance/editability, actual layout/placeholder binding, and notes with `transition`, `emphasis`, and `backup`. Title/closing slides also carry source mappings. No appendices to evade a count cap.
3. **Build from template.** Copy the actual template to `/app/work/versions/v001/build.pptx`; create slides through its real layout objects and fill actual placeholders. Retain slide master, layout, theme, footer, and slide size. A default deck with copied colors is not inheritance. Use native editable text/tables/shapes; source figures and image-only formulas may be raster with explicit limitations. Follow [references/production-and-rendering.md](references/production-and-rendering.md).
4. **Review claims and notes.** Verify source → ledger → slide and slide → ledger → source, including units and qualifiers. Notes must add a spoken link, emphasis, and backup caveat rather than duplicate bullets. Schematics are not data; prior work remains prior work.

Use the executable generation chain after drafting the plan in `/app/work/evidence_map.draft.json`. `build_deck.py` requires actually importable `python-pptx`/Pillow, selects real layouts/placeholders semantically, adds native text/tables/callouts and undistorted sourced images, writes notes, verifies sources/count/time, and records actual bindings:

```bash
python "$ACADEMIC_EDITOR_SKILL_DIR/scripts/build_deck.py" \
  --plan /app/work/evidence_map.draft.json --template /actual/path/template.pptx \
  --output /app/work/versions/v001/build.pptx \
  --resolved-plan /app/output/evidence_map.json \
  --build-report /app/work/versions/v001/build_report.json
```

A dependency/plan/source failure is nonzero and never becomes a fabricated deck. Review the candidate before copying it to final output or creating an accepted version.

## Mode B — source-preserving iterative local editing

Follow [references/local-editing-and-versions.md](references/local-editing-and-versions.md) for every revision.

1. **Freeze the baseline.** Copy the actual starting deck to `/app/work/editor/baseline/starting_deck.pptx`; record its SHA-256 and package inventory. Create semantic baseline text/notes/layout maps. If the task requires both template and starting deck, verify their actual relationship and report conflicts; never substitute one for the other.
2. **Parse the instruction into scoped operations.** Identify target slide(s) by current rendered slide number and stable shape identity (`shape id`, name, placeholder type/index, and text fingerprint). Specify operation (`replace_text`, `restyle_run`, `move_shape`, `replace_sourced_image`, `edit_notes`, `insert_slide`, `delete_slide`, etc.), exact intended content, scientific evidence, reason, and allowed side effects. Ambiguous targets block the edit; do not globally search/replace.
3. **Copy the previous version package.** Modify only targeted slide/notes/relationship parts and necessary metadata. Preserve unrecognized XML attributes/elements and unrelated ZIP members. Avoid serializing the whole package through a library that drops unsupported parts. Any required relationship or content-type update must be explicit and reviewed.
4. **Keep science fixed by default.** Audience/language/compression edits may change wording only within the same evidence strength. Numeric literals, units, numbering, and citations are protected tokens unless the task explicitly requests a correction and the actual source supports it. Never use a requested visual replacement as license to invent data.
5. **Create a version and diff.** Save each candidate under `/app/work/editor/versions/vNNN/`, then produce `/app/output/versions/vNNN/diff.json` using `pptx_diff.py`. Record intended targets, actual changed parts/text/notes, reasons, source references, author/tool, timestamps, parent hash, candidate hash, and verification. Changed masters/layouts/themes or out-of-scope slides fail a local edit unless the task expressly authorizes structural editing.
6. **Render and review each candidate.** Export the candidate or final candidate with a real renderer; inspect targeted and unaffected slides for collateral layout/font changes. Rerender the full final deck even after a local edit. Reject or roll back a candidate with out-of-scope or scientific drift; retain its failure record rather than rewriting history.

Use the package-scoped editor for supported local operations (`replace_text`, `edit_notes`, `move_shape`, and `replace_sourced_image`). It freezes the baseline, requires stable multi-component targets/fingerprints, protects scientific tokens, copies the parent package, preserves unknown parts, and writes candidate, operations, scope diff, version record, index, and change record. It leaves status `candidate`, not accepted/final, pending scientific/render review:

```bash
python "$ACADEMIC_EDITOR_SKILL_DIR/scripts/scoped_edit.py" \
  --baseline /input/actual_start.pptx --parent /app/work/editor/versions/v002/candidate.pptx \
  --operations /app/work/editor/v003.operations.json \
  --work-root /app/work/editor --output-root /app/output
```

For the first version, omit `--parent`. A target/protected-token/scope error returns `1`, retains an unchanged candidate and rejected version record, and never overwrites the baseline. Missing existing notes parts are an honest unsupported case rather than permission for a destructive library round-trip. Operation schemas are in [references/local-editing-and-versions.md](references/local-editing-and-versions.md).

Explicit independent diff CLI for a slide-3-only text/notes edit (the scoped editor invokes the same unchanged helper automatically):

```bash
python "$ACADEMIC_EDITOR_SKILL_DIR/scripts/pptx_diff.py" \
  --before /app/work/editor/versions/v002/candidate.pptx \
  --after /app/work/editor/versions/v003/candidate.pptx \
  --output /app/work/editor/versions/v003/recheck-diff.json \
  --expect-slide 3 --allow-part docProps/core.xml --enforce-scope
```

The command returns `0` for an in-scope diff, `1` for scope/package violations, and `2` for invocation or unreadable input. Without `--enforce-scope`, it reports differences but does not approve them.

## Render, records, and audit

Use only available tools. Record actual commands/versions, attempts, failures, hashes, page/PNG counts, font requests/availability/substitution observations, and renderer limits. Export PPTX → PDF → per-page PNG where supported; name previews `slide-001.png` etc. Inspect clipping, overflow, tiny autofit text, missing glyphs, image crops/aspect, figure labels, notes, and template fidelity. Technical checks do not certify science.

```bash
python "$ACADEMIC_EDITOR_SKILL_DIR/scripts/render_deck.py" \
  --pptx /app/output/academic_talk.pptx --resources environment/resources.yaml \
  --pdf /app/output/academic_talk.pdf --preview-dir /app/output/previews \
  --record /app/output/export_record.json --dpi 150
python "$ACADEMIC_EDITOR_SKILL_DIR/scripts/quality_gate.py" \
  --plan /app/output/evidence_map.json --pptx /app/output/academic_talk.pptx \
  --preview-dir /app/output/previews --review /app/work/page_review.json \
  --report /app/output/quality_report.json
```

The renderer discovers actual resources/PATH tools and verifies versions/counts/hashes. The quality gate checks each action title/primary claim, evidence fit, audience relevance, readable exhibit, additive notes, and limitations, and emits a per-page visual checklist. It returns `review_required` without an explicit complete review and never assigns a quality score.

Final audit example (edit mode):

```bash
python "$ACADEMIC_EDITOR_SKILL_DIR/scripts/audit_presentation.py" \
  --mode edit --case /input/case.json --result /app/output/result.json \
  --pptx /app/output/academic_talk.pptx --template /actual/path/template.pptx \
  --baseline /app/work/editor/baseline/starting_deck.pptx \
  --plan /app/output/evidence_map.json --pdf /app/output/academic_talk.pdf \
  --preview-dir /app/output/previews --font-record /app/output/font_record.json \
  --export-record /app/output/export_record.json --change-record /app/output/change_record.json \
  --version-index /app/output/versions/index.json \
  --report /app/work/final_audit.json
```

For generation, use `--mode generate`, omit `--baseline`, and retain `--version-index`. The audit checks mechanics, lineage, contract fields, evidence-plan completeness, version/diff references, and render structure. It does not prove claim correctness or visual/narrative quality; perform and record those reviews separately.

## Outputs and finalization

Deliver `/app/output/academic_talk.pptx`, `academic_talk.pdf`, `previews/slide-*.png`, `evidence_map.json`, `quality_report.json`, `result.json`, `change_record.json`, `font_record.json`, `export_record.json`, and `versions/index.json` plus actual per-version diff JSON files. If any required artifact cannot be produced, keep the exact contract and an honest `partial`/`failed` result naming blockers and missing paths. `complete` requires correct fixed constraints, real inspected exports, preserved evidence, resolved edit scope, and no undisclosed failures.

## Synthetic production and editor self-test

```bash
python "$ACADEMIC_EDITOR_SKILL_DIR/scripts/test_synthetic.py" \
  --work-dir /app/work/synthetic-test --report /app/work/synthetic-test-report.json
```

Use a new empty test work directory for each independent run. The synthetic suite exercises real template generation, deterministic rebuilds, notes/native exhibits, renderer failure/rasterization, scoped text/notes/move/image edits, unknown-part preservation, immutable baselines, scientific-token and ambiguity rejection, out-of-scope diffs, and the unchanged `pptx_diff.py` CLI. Missing `python-pptx` skips dependency fixtures; missing Office/LibreOffice skips full export while still testing the honest failure record. Skips are not passes and no score is produced.

## Pre-flight

- Fixed audience, language, time and slide count were read from the task, not assumed.
- Every requested artifact exists under `/app/output`; `result.json` references only real files and keeps the original contract.
- Every page was rendered and visually reviewed; notes are additive and source-bound.
- Unresolved issues are disclosed in `result.json`; a technical audit is not scientific approval.

## Rubric gate and case router

Read [references/slide-patterns.md](references/slide-patterns.md) before choosing page or edit operations.

Route the case: **generate** → evidence ledger → fixed narrative plan → template-bound build; **scoped edit** → freeze baseline → resolve exact target → copy/modify only target parts → diff → render all pages; **repair** → inspect the existing deck, fix the smallest affected pages, and retain a rejected-candidate record. Do not rebuild the whole deck to avoid a local edit.

Check the public dimensions before finalizing:

- **Actual effect (40):** exact count/order, editable PPTX, notes, real PDF/PNGs, source-correct numbers/citations, and a page-level evidence map; for edits, the requested scope changed and everything else is preserved; six dimensions (paper line, page structure, exhibit citation, logic, template, export) are covered.
- **Use gain (25):** stable target selection, scoped package edits, semantic diff and batch render reduce manual repair; record actual hashes/diffs, not an unmeasured claim.
- **Innovation (15):** protected scientific tokens, immutable baseline, scope-enforced diff, and template-aware local editing are the differentiators.
- **Reliability (10):** ambiguous target, out-of-scope diff, missing media/font and export failure produce a rejected candidate or honest partial, never a silent global rewrite.
- **Ecosystem (10):** reusable slide archetypes, edit matrix, helper CLIs, synthetic tests and limits are included.

## Failure handling and limits

| Condition | Required behavior |
|---|---|
| Encrypted PDF | Use only a supplied legitimate password and supported parser; otherwise record encryption and partial extraction. Never bypass protection or guess content. |
| Unextractable figure/scanned text | Use available OCR/page crops with explicit provenance and uncertainty; verify numbers visually. Use labeled original crop or disclose unavailable figure, never a plausible substitute. |
| Formula is an image | Retain original crop and mark non-editable, or transcribe only if fully legible and verify every symbol. Record OCR uncertainty. |
| Missing fonts/layouts | Use another actual layout or editable non-master shapes; record adaptation. Substitute fonts only if permitted, record actual substitution, and rerender. |
| Ambiguous edit target | Do not edit. Record the ambiguity and candidate targets in result/change log; deliver previous valid version as partial. |
| Out-of-scope package diff | Reject/roll back candidate, preserve diff and reason, do not bless the changed file as final. |
| Export failure | Retain editable PPTX/plan/diffs, capture real error, mark PDF/PNG missing, and remain partial. |
| Slide-count/time conflict | Obey explicit task constraint, record tradeoff; never silently drop evidence or add hidden appendix. |
| Library damages unknown parts | Switch to package-level scoped editing or stop with partial; do not claim preservation. |

No exact data recovery from bitmap, experimental reproduction, universal renderer fidelity, or automated scientific validation is promised. See [examples/minimal-invocation.md](examples/minimal-invocation.md) for a synthetic generation-plus-local-edit invocation.
