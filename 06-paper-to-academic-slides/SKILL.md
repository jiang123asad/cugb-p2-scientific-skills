---
name: 06-paper-to-academic-slides
description: Convert an actual paper and a supplied PowerPoint template into a fixed-length, editable academic talk with an explicit claim–evidence–source plan, additive speaker notes, real PDF/PNG renders, and auditable runtime records. Use for paper-to-PPT or evidence-bound academic narrative tasks; not for unsourced deck decoration, invented scientific content, or local editing of an existing deck.
---

# Paper to academic slides

Build the talk from the supplied evidence, not from a generic paper-summary pattern. The deliverable is both an editable presentation and its reviewable evidence trail.

## Trigger and boundary

**Trigger when** the request asks to turn a paper, preprint, or research material into an academic PPT/PPTX, designs a paper talk around a supplied template, or requires page-level claim/evidence/source mapping and speaker notes.

**Do not trigger for** a deck with no scientific source material; general copywriting or visual beautification; a literature review whose sources were not supplied; numerical redigitization presented as exact; or an existing-deck-only local edit/version-diff task (use an academic slide editor instead). Do not use this Skill to generate official answers, benchmark scores, or claims that technical validation proves scientific correctness.

## Non-negotiable runtime rules

1. Read the **actual** `/input/task.md`, `/input/case.json`, every source paper/material named by the case, the actual `.pptx`/`.potx` template, any starting deck required by the task, and `environment/resources.yaml`. Resolve resources from the case and runtime, not from filenames invented here. If the resources file is not at the working-directory-relative path, inspect the documented runtime location supplied by the harness; record the path actually read.
2. Treat the task and case as the source of truth for `case_id`, audience, language, duration, exact/minimum/maximum slide count, citation policy, permitted content, required starting deck, and `output_contract`. Do not silently relax a fixed constraint. Conflicts are uncertainties/errors, not permission to guess.
3. Work only in `/app/work`; deliver only in `/app/output`. Never modify `/input`, the template, the starting deck, or the installed Skill.
4. Create directories and an honest partial `/app/output/result.json` before expensive extraction or generation. Preserve the exact `case_id` and every original `output_contract` field with its required shape. Update the same file atomically after each material stage. A missing field is not equivalent to `null`; do not rename contract fields to convenient names.
5. Preserve numeric literals, units, signs, uncertainty intervals, sample sizes, conditions, figure/table/equation numbering, attribution, and evidence strength. “Suggests” must not become “proves”; prior work must not become the paper’s result. Never synthesize a missing figure, data point, citation, source quote, font state, export state, or successful check.
6. All substantive text, tables, and editable diagrams must remain editable. Source figures may be images when extracted from the paper; label any raster formula or non-editable source visual honestly. Do not replace a missing scientific visual with decorative art.
7. Produce a real PDF export and one real PNG render per slide when the required runtime tools are available. If not, emit the honest partial result and precise blocker; never rename a file, create a blank preview, or claim a render occurred.

## Execute this workflow

### 1. Bootstrap and inspect

- Record SHA-256 and byte size for each source and template in `/app/work/source_registry.json`. Classify inputs by what they actually are, not a domain label.
- Inventory relevant programs and Python modules from `environment/resources.yaml`; verify availability before relying on them. Typical optional tools are a PDF text/renderer, `python-pptx`, LibreOffice/PowerPoint, and font tools, but none is guaranteed by this Skill.
- Initialize the result, merging only when deliberately resuming:

```bash
: "${SKILL_DIR:?Set this to the actual installed directory containing this SKILL.md}"
test -f "$SKILL_DIR/scripts/result_bootstrap.py"
python "$SKILL_DIR/scripts/result_bootstrap.py" \
  --case /input/case.json --output /app/output/result.json
```

Resolve `SKILL_DIR` from the runtime's installed-Skill manifest/location, not a global guessed path. The helper is standard-library-only. Inspect its output and manually adapt any contract construct it reports as ambiguous; never discard original contract fields.

- Save `/app/work/constraints.json` with literal constraints and their input locators. Save an initial `/app/output/version_record.json`, `/app/output/change_record.json`, `/app/output/font_record.json`, and `/app/output/export_record.json` with `status: "pending"` and no fabricated successes.

### 2. Extract an evidence ledger before outlining

Use the actual PDF parser/renderer available. Keep page-number convention explicit: zero-based internal indexes must be converted to one-based PDF page labels in deliverables, and printed paper page numbers must be recorded separately when different.

For each candidate claim, capture a verbatim source excerpt, one-based PDF page, separately observed printed page label, section, original figure/table/equation identifier, panel (when applicable), table cell/range (when applicable), body paragraph identifier or exact locator (when applicable), caption context, evidence kind (experiment, observation, simulation, derivation, review, schematic, prior work, or author interpretation), strength/qualifiers, and limitations. Read caption and nearby results/discussion text together. Record extracted asset path, SHA-256, and crop rectangle where relevant; an image’s existence does not establish what it proves.

Follow [references/narrative-and-evidence.md](references/narrative-and-evidence.md). Keep extraction failures and uncertain mappings visible. Encrypted PDFs, scanned text, image-only formulas, and unextractable figures are handled by the failure protocol below, not by guessing.

### 3. Design the fixed-length narrative

Write `/app/work/narrative_plan.json` and `/app/work/evidence_map.draft.json`, then build the deliverable `/app/output/evidence_map.json` with actual layout bindings, using the schema in the reference. Required top-level data include constraints, sources, slides, timing, and unresolved issues. Every slide has exactly one primary claim, a narrative role, audience takeaway, allotted seconds, evidence entries with source locators, visual provenance, layout/placeholder intent, and additive notes (`transition`, `emphasis`, `backup`).

Build the spine as **question/gap → why it matters → approach → ordered evidence → bounded interpretation → limitations/conclusion**, while following the paper’s actual contribution. A review or theory paper may need a different spine; do not force nonexistent experiments. Title, roadmap, and closing slides still need source mappings (for example, paper metadata or a bounded synthesis of cited slides). Allocate the fixed duration across slides and keep the exact requested slide count. Do not add an appendix to evade a maximum.

Notes must supply a spoken transition, what to emphasize, and qualified backup detail. They must not merely repeat the title and bullets. Keep detailed caveats in notes only when the slide still conveys the necessary qualification.

### 4. Build from the actual template

Copy the template to `/app/work/build/deck.pptx` and manipulate that copy. A visually similar blank deck is not template inheritance. Use the template’s real `slideMaster`, `slideLayout`, theme, and placeholder relationships. Reuse a named layout suitable for each planned slide and bind title/body/content placeholders by placeholder type/index rather than screen coordinates alone. Preserve master-owned footer, theme colors, and layout geometry unless the task explicitly permits changes.

If using `python-pptx`, start with the supplied template and add slides through its actual layout objects. If editing OOXML directly, clone a valid slide and its relationships, update presentation slide IDs and content types, and retain master/layout/theme parts. Do not construct a new default master and merely copy colors. Validate package relationships after every structural operation. Details are in [references/production-and-qa.md](references/production-and-qa.md).

Run the standalone builder after validating the draft plan and source hashes. It imports `python-pptx` lazily and exits `2` with a dependency error if it or Pillow is unavailable:

```bash
python "$SKILL_DIR/scripts/build_deck.py" \
  --plan /app/work/evidence_map.draft.json --template /actual/path/template.pptx \
  --output /app/work/build/deck.pptx \
  --resolved-plan /app/output/evidence_map.json \
  --build-report /app/work/build_report.json
cp /app/work/build/deck.pptx /app/output/academic_talk.pptx
```

The builder verifies exact count/time and every registered source hash/size; chooses actual layouts by declared part/name or deterministic role/visual semantics; fills real placeholders; creates native text/tables/callouts; contain-fits sourced PNG/JPEG images without stretching; binds source/derived image hashes and crop paths; writes real notes; and restores exact template master/layout/theme parts after library serialization. Builds are staged and committed with rollback, so a failed deliberate overwrite does not replace the last good PPTX/resolved plan/report. It never accepts missing evidence or silently invents a replacement visual. Inspect `/app/work/build_report.json` and keep the original template unchanged.

Keep source figure/table numbering in captions and references. Crop without changing meaning; never stretch or selectively erase error bars/labels. Tables may be simplified only with all displayed values and units traceable and omitted rows/columns disclosed. Redraw only from legitimate source data, label it “redrawn from …”, and retain the original reference. Otherwise insert the original visual with provenance.

### 5. Render, inspect, and iterate

Export the actual PPTX to PDF using an available real Office-compatible renderer, then render each PDF page to PNG at a legible deterministic resolution. Name previews `slide-001.png`, `slide-002.png`, etc. Inspect every slide, not a contact sheet alone, for overflow, clipping, tiny text, distorted images, placeholder collisions, font substitution, missing glyphs, wrong numbering, and unreadable evidence citations. Record renderer command/version, timestamps, output hashes, page/image counts, failures, and any fallback in `export_record.json`.

The rendering wrapper discovers declared tools in the actual resources file, PATH, and importable PyMuPDF; supports LibreOffice or PowerPoint COM export and common PDF rasterizers; and verifies versions, outputs, and all available counts. Unknown PDF page counts are explicit warnings with a real-render PNG/PPTX cross-check, never invented counts:

```bash
python "$SKILL_DIR/scripts/render_deck.py" \
  --pptx /app/output/academic_talk.pptx --resources environment/resources.yaml \
  --pdf /app/output/academic_talk.pdf --preview-dir /app/output/previews \
  --record /app/output/export_record.json --dpi 150
```

Then run the page-level narrative/visual gate. Without `--review`, it writes actionable per-page checklists and exits `1` with `review_required`; `accepted` requires every page, every substantive narrative check, actual PNGs, and an explicit review record. Its report is not a score:

```bash
python "$SKILL_DIR/scripts/quality_gate.py" \
  --plan /app/output/evidence_map.json --pptx /app/output/academic_talk.pptx \
  --preview-dir /app/output/previews --build-report /app/work/build_report.json \
  --review /app/work/page_review.json --report /app/output/quality_report.json
```

Run the independent evidence-matrix audit to retain one row per slide/evidence assertion, including PDF/printed page, section, object, panel/cell/paragraph locators, exact numeric checks, source text status, visual hashes/crops, timing, and density:

```bash
python "$SKILL_DIR/scripts/evidence_matrix.py" \
  --plan /app/output/evidence_map.json --pptx /app/output/academic_talk.pptx \
  --build-report /app/work/build_report.json \
  --output /app/output/evidence_audit.json --csv /app/output/evidence_matrix.csv
```

This audit is best-effort for actual PDF text: unavailable parsers, encryption, scans, and unknown page counts produce explicit warnings and `partial`, not an automatic hard failure. Deterministic defects such as an out-of-range known page, changed source/asset hash, missing slide literal, invalid crop, or wrong duration remain errors. `--no-source-text` deliberately skips source-text comparison and records partial verification. Warnings do not certify the affected evidence; inspect the source visually.

Inventory requested/embedded/available fonts and observed substitutions in `font_record.json`; “not observed” is not “available on all machines.” After any content or layout change, rerender all affected outputs and update hashes. Run the deterministic audit:

```bash
python "$SKILL_DIR/scripts/audit_presentation.py" \
  --case /input/case.json --result /app/output/result.json \
  --pptx /app/output/academic_talk.pptx --template /actual/path/template.pptx \
  --plan /app/output/evidence_map.json --pdf /app/output/academic_talk.pdf \
  --preview-dir /app/output/previews --font-record /app/output/font_record.json \
  --export-record /app/output/export_record.json --change-record /app/output/change_record.json \
  --version-record /app/output/version_record.json --report /app/work/audit.json
```

The audit checks mechanics and declared provenance only. **A zero exit does not certify scientific correctness, narrative quality, or visual quality.** Perform a separate source-to-slide scientific review and record unresolved judgments.

### 6. Finalize honestly

Ensure `/app/output` contains the editable `academic_talk.pptx`, real `academic_talk.pdf`, `previews/slide-*.png`, `evidence_map.json`, `quality_report.json`, `result.json`, `version_record.json`, `change_record.json`, `font_record.json`, and `export_record.json`, or a partial result explicitly listing each missing artifact and blocker. When the independent evidence audit is run, also retain `evidence_audit.json` and `evidence_matrix.csv`. The result should point to actual relative paths, include source/uncertainty/change information, preserve the contract, and distinguish `complete`, `partial`, and `failed`. Do not mark complete with missing required exports, unresolved contradictions, unreviewed slides, a wrong slide count, or deterministic evidence-audit errors.

## Synthetic production self-test

Run the original, local synthetic fixture (never an official answer or score) to test build/determinism/failure behavior before relying on a runtime:

```bash
python "$SKILL_DIR/scripts/test_synthetic.py" \
  --work-dir /app/work/synthetic-test --report /app/work/synthetic-test-report.json
```

It uses a real minimal PPTX template when `python-pptx` is importable, real available PDF rasterization, explicit failure cases, and deterministic duplicate builds. Use a new empty test work directory for each independent run. A missing Office/LibreOffice exporter is reported as a skipped full-export test, while the no-exporter failure path is still tested. Read the JSON summary; never convert skips into passes.

## Rubric gate and case router

Read [references/slide-patterns.md](references/slide-patterns.md) before planning pages.

Route the case: **paper→new deck** → evidence ledger → fixed-count narrative plan → template-bound build → real render/QA; **template swap/adapt** → inspect actual layouts, use the template adapter/helper, then verify inheritance; **repair** → inspect the final PPTX/PDF first, fix the smallest affected pages, and rerender the whole deck. A case may combine routes.

Check the public dimensions before finalizing:

- **Actual effect (40):** exact count/order/audience/time/language, editable PPTX, notes and real PDF/PNG; numbers/units/figure numbers agree with the paper; all six elements (paper line, page structure, exhibit citation, delivery logic, template constraint, export/render) are present; every page has a source locator and build/export record.
- **Use gain (25):** the evidence-plan→layout-binding→render chain replaces manual deck assembly; record actual commands and page-level review, not an unmeasured baseline claim.
- **Innovation (15):** claim/evidence planning, semantic layout/placeholder selection, native exhibit binding, and render/hash QA are the differentiators.
- **Reliability (10):** missing figure/font/layout, overflow, wrong count and export failure have explicit fallbacks; never fabricate a slide or preview.
- **Ecosystem (10):** reusable slide patterns, template rules, synthetic example, dependencies and limitations are included.

A valid PPTX that does not follow the template or source is not complete.

## Failure handling and limits

| Condition | Required action |
|---|---|
| Encrypted PDF | Try only an explicitly supplied legitimate password and supported tool. Otherwise record encryption, retain any legitimately available metadata, mark affected evidence unresolved, and deliver partial output; do not bypass protection. |
| Scanned/unextractable text | Use OCR only if provided; label OCR text and confidence problems. Verify numbers visually. Do not infer unreadable content. |
| Figure cannot be extracted | Render the containing page/crop with provenance if lawful and supported, or use a labeled “figure unavailable” text explanation. Never invent a replacement dataset or curve. |
| Formula is an image | Insert the cropped original or faithfully transcribe only if every symbol is legible; label image-only formulas non-editable and record the limitation. |
| Missing font | Prefer template-safe available alternatives only when permitted; record requested/substituted fonts and rerender. Never claim original typography survived. |
| Too few placeholders/layouts | Select another actual template layout or add ordinary editable shapes without altering the master. Record the adaptation; do not delete required evidence or silently change slide count. |
| Export/render failure | Preserve the PPTX and plan, capture the real error, mark exports missing, and return nonzero/partial status internally. Do not fabricate PDFs/PNGs. |
| Inputs disagree or constraints cannot fit | Keep the contradiction and alternatives in uncertainties; follow the explicit higher-priority task constraint and report the tradeoff. |
| No supported PPTX library | Use careful OOXML package editing if feasible; otherwise deliver the evidence plan and partial result rather than a fake PPTX. |

This Skill does not perform independent reproduction of experiments, validate a paper’s conclusions, recover exact data from raster images, or guarantee cross-platform rendering. See [examples/minimal-invocation.md](examples/minimal-invocation.md) for a clearly synthetic invocation, and [references/runtime-and-result.md](references/runtime-and-result.md) for result/update rules.
