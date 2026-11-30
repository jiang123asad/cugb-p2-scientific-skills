# Synthetic minimal invocation example

**Synthetic interface example only—not an official case, prepared answer, formal test output, or performance claim.** Real runs must use the actual task, case, scientific sources, template/starting deck, resources, and full output contract. Do not reuse the toy statement or values.

Assume a synthetic case `synthetic-editor-demo` requests exactly two one-minute slides for peer reviewers and then one local notes-only revision. Inputs are a real toy PDF, `synthetic_template.pptx`, and (for edit mode) `synthetic_start.pptx` whose second slide has a uniquely identified body shape. The toy source page 1 states: “Under toy condition C, synthetic method B reported 2.0 units versus 3.0 units for A.” This sentence is only an illustration of protected values, units, condition, and attribution.

Resolve the actual installed Skill directory; no global `/skills/...` path is assumed:

```bash
: "${ACADEMIC_EDITOR_SKILL_DIR:?Set to the actual installed 07-academic-slide-editor directory}"
test -f "$ACADEMIC_EDITOR_SKILL_DIR/SKILL.md"
```

Bootstrap before extraction:

```bash
python "$ACADEMIC_EDITOR_SKILL_DIR/scripts/result_bootstrap.py" \
  --case /input/case.json --output /app/output/result.json
```

Build `evidence_map.json` with two slide records, the exact toy source excerpt and PDF page, actual template layout part/placeholder indices, 60 seconds per slide, and additive notes. Build from the real template with `build_deck.py`, writing a resolved plan and build report. If the actual task instead says edit/adapt, freeze `synthetic_start.pptx` as the baseline and preserve its package rather than generating a replacement.

For the synthetic notes-only revision on slide 2, create a versioned operations JSON with `operation: edit_notes`, the exact slide part, parent notes fingerprint, and new transition/emphasis/backup. Then run the package-scoped editor:

```bash
python "$ACADEMIC_EDITOR_SKILL_DIR/scripts/scoped_edit.py" \
  --baseline /input/synthetic_start.pptx \
  --parent /app/work/editor/versions/v001/candidate.pptx \
  --operations /app/work/v002.operations.json \
  --work-root /app/work/editor --output-root /app/output
```

The editor writes `/app/work/editor/versions/v002/candidate.pptx`, `/app/output/versions/v002/diff.json`, `version.json`, the version index, and change record. For an independent comparison, use the unchanged diff helper:

```bash
python "$ACADEMIC_EDITOR_SKILL_DIR/scripts/pptx_diff.py" \
  --before /app/work/editor/versions/v001/candidate.pptx \
  --after /app/work/editor/versions/v002/candidate.pptx \
  --output /app/work/editor/versions/v002/recheck-diff.json \
  --expect-slide 2 --allow-part docProps/core.xml --enforce-scope
```

A notes part related to slide 2 is expected to differ; slide 1, scientific text, masters/layouts/themes, and source media must not. If the diff shows otherwise, reject the candidate and retain the failure record.

After genuinely exporting the accepted deck and rendering both PNG pages, run the quality gate and then the audit:

```bash
python "$ACADEMIC_EDITOR_SKILL_DIR/scripts/render_deck.py" \
  --pptx /app/output/academic_talk.pptx --resources environment/resources.yaml \
  --pdf /app/output/academic_talk.pdf --preview-dir /app/output/previews \
  --record /app/output/export_record.json
python "$ACADEMIC_EDITOR_SKILL_DIR/scripts/quality_gate.py" \
  --plan /app/output/evidence_map.json --pptx /app/output/academic_talk.pptx \
  --preview-dir /app/output/previews --review /app/work/page_review.json \
  --report /app/output/quality_report.json
```

```bash
python "$ACADEMIC_EDITOR_SKILL_DIR/scripts/audit_presentation.py" \
  --mode edit --case /input/case.json --result /app/output/result.json \
  --pptx /app/output/academic_talk.pptx --template /input/synthetic_template.pptx \
  --baseline /app/work/editor/baseline/starting_deck.pptx \
  --plan /app/output/evidence_map.json --pdf /app/output/academic_talk.pdf \
  --preview-dir /app/output/previews --font-record /app/output/font_record.json \
  --export-record /app/output/export_record.json --change-record /app/output/change_record.json \
  --version-index /app/output/versions/index.json --report /app/work/audit.json
```

Illustrative wiring only: the contract’s presentation field would reference `academic_talk.pptx`; operational artifacts would name the PDF, previews, plan, version index/diff, and records. If the renderer is unavailable, `result.json` remains `partial`, names missing PDF/PNGs and the actual blocker, and does not claim this illustrative success path occurred.
