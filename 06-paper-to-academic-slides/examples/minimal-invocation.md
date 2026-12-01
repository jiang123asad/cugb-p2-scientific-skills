# Synthetic minimal invocation example

**This is a synthetic interface example only. It is not an official case, a prepared answer, a test result, or evidence of performance.** The filenames, paper statement, and one-slide plan below are invented solely to show invocation and output wiring. A real run must read the actual task, case, paper, template, resources, and complete output contract.

Suppose a runtime supplied:

- `/input/task.md`: “Make exactly one slide for methods colleagues, one minute, using the supplied template.”
- `/input/case.json`: `case_id` = `synthetic-demo` and an `output_contract` with a `presentation` string field.
- `/input/synthetic_paper.pdf`: a legible toy paper whose page 1 explicitly says, “Toy method B reduced the synthetic error from 3.0 units to 2.0 units under condition C.”
- `/input/synthetic_template.pptx`: a real template with a title-and-content layout.
- `environment/resources.yaml`: actual available parser and renderer entries.

Resolve the installed Skill directory once from the actual runtime location; no `/skills/...` path is assumed:

```bash
: "${SKILL_DIR:?Set to the actual installed 06-paper-to-academic-slides directory}"
test -f "$SKILL_DIR/SKILL.md"
```

Bootstrap the honest partial result:

```bash
python "$SKILL_DIR/scripts/result_bootstrap.py" \
  --case /input/case.json --output /app/output/result.json
```

The evidence ledger would quote the entire toy sentence, retain `3.0 units`, `2.0 units`, and `condition C`, and cite PDF page 1. The one-slide plan would have one bounded claim (“In the synthetic condition C, method B coincides with the stated error decrease”), one direct evidence item, the actual template `layout_part`, and notes containing a transition, emphasis on the restricted condition, and backup that no generality is claimed. The numeric example must not be transferred to any real case.

Build, genuinely export/render, and run the separate quality gate:

```bash
python "$SKILL_DIR/scripts/build_deck.py" \
  --plan /app/work/evidence_map.draft.json --template /input/synthetic_template.pptx \
  --output /app/work/build/deck.pptx --resolved-plan /app/output/evidence_map.json \
  --build-report /app/work/build_report.json
cp /app/work/build/deck.pptx /app/output/academic_talk.pptx
python "$SKILL_DIR/scripts/render_deck.py" \
  --pptx /app/output/academic_talk.pptx --resources environment/resources.yaml \
  --pdf /app/output/academic_talk.pdf --preview-dir /app/output/previews \
  --record /app/output/export_record.json
python "$SKILL_DIR/scripts/quality_gate.py" \
  --plan /app/output/evidence_map.json --pptx /app/output/academic_talk.pptx \
  --preview-dir /app/output/previews --build-report /app/work/build_report.json \
  --review /app/work/page_review.json --report /app/output/quality_report.json
python "$SKILL_DIR/scripts/evidence_matrix.py" \
  --plan /app/output/evidence_map.json --pptx /app/output/academic_talk.pptx \
  --build-report /app/work/build_report.json \
  --output /app/output/evidence_audit.json --csv /app/output/evidence_matrix.csv
```

Then run:

```bash
python "$SKILL_DIR/scripts/audit_presentation.py" \
  --case /input/case.json --result /app/output/result.json \
  --pptx /app/output/academic_talk.pptx --template /input/synthetic_template.pptx \
  --plan /app/output/evidence_map.json --pdf /app/output/academic_talk.pdf \
  --preview-dir /app/output/previews --font-record /app/output/font_record.json \
  --export-record /app/output/export_record.json --change-record /app/output/change_record.json \
  --version-record /app/output/version_record.json --report /app/work/audit.json
```

Illustrative output wiring only: `presentation` would point to `academic_talk.pptx`; operational artifacts would name `academic_talk.pdf`, `previews/slide-001.png`, `evidence_map.json`, `evidence_audit.json`, `evidence_matrix.csv`, and the records. If export failed, the result would remain `partial`, identify the missing PDF/PNG artifacts and real error, and would not contain the illustrative success wiring. Unknown PDF page counts or source-text parser limits remain explicit warnings/partial in the evidence audit rather than being invented or automatically treated as scientific failure.
