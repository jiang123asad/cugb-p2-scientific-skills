---
name: 05-graphical-abstracts
description: >-
  Create or edit source-traceable one-page graphical abstracts with one evidence-bound scientific takeaway, fit-for-evidence visual grammar, question-method-core result-conclusion panels, panel-claim-evidence mappings, explicit reading order, and layered editable SVG plus real previews. Trigger for graphical_abstract workorders, paper/research visual summaries, mechanism-and-result summary pages, or source-preserving revisions of these figures. Do not trigger for pure apparatus wiring, numerical fitting or statistical reanalysis, manuscript writing, experimental design, journal manuscript formatting, posters/slides without a one-page abstract, or decorative illustrations without claims and evidence.
---

# Graphical abstracts

Compress the supplied research into **one** evidence-bound scientific takeaway and reading path. Do not make a collage of every finding, a miniature full paper, or several parallel stories; do not promote a hypothesis into a result. Read [references/method.md](references/method.md) before drawing. The synthetic example defines an interface only, never case evidence.

Set `SKILL_DIR=/skills/weekly-skill` in the installed runtime. All helper references below use `$SKILL_DIR`; helpers are optional when an equivalent actual tool is available, and none installs dependencies.

## Runtime contract

1. Create `/app/work` and `/app/output`. Read `/input/task.md`, `/input/case.json`, every actual supplied PDF, text file, table, image, and editable artifact, and `environment/resources.yaml`. Inventory all of `/input`; inspect content rather than filenames or domain labels. For PDFs, inspect relevant body text, figures, captions, and tables; for tables, inspect actual cells and units; for images, inspect visible encodings and source labels. Record unreadable or unsupported inputs explicitly.
2. Copy the exact `case_id` from `case.json`. Preserve the complete original `output_contract` without renaming, dropping, or retyping fields. Save its verbatim value in `/app/work/output_contract.snapshot.json`.
3. **Before extraction or rendering, write `/app/output/result.json`.** Include exact `case_id`, every original output-contract field in its original shape, an honest `partial` status (or contract equivalent), known paths, and current limitations/uncertainty. If the contract is JSON Schema, instantiate all required properties with correct types and preserve unknown fields rather than filtering them; do not invent a wrapper schema. Update atomically as artifacts and checks complete. A late failure must leave the last valid result intact, then apply an honest partial/failed patch rather than deleting the source or fabricating exports.
4. Use `/app/work` for extraction, page renders, thumbnail drafts, and logs. Put final editable sources, actual previews, panel/claim/evidence IR, data mappings, provenance, versions/change records, export checks, and `result.json` in `/app/output`. Never create dummy previews or claim unavailable software ran.

For a supported contract encoding, the optional guard can atomically initialize, patch, and check actual fields. Prepare `/app/work/initial_fields.json` with real partial values and every contract field; never copy contract descriptions as results:

```bash
python "$SKILL_DIR/scripts/result_contract.py" write /input/case.json \
  /app/work/initial_fields.json /app/output/result.json \
  --snapshot /app/work/output_contract.snapshot.json
python "$SKILL_DIR/scripts/result_contract.py" update /input/case.json \
  /app/output/result.json /app/work/actual_patch.json \
  --snapshot /app/work/output_contract.snapshot.json
python "$SKILL_DIR/scripts/result_contract.py" check /input/case.json /app/output/result.json
```

If the guard reports an unsupported contract, use the original manual contract-preserving flow; do not guess a schema.

## Method

### 1. Build the evidence ledger and commit to one takeaway

Assign source IDs to real paths. Record revisit-able locators for every claim and encoded value: PDF page plus section/figure/table, text heading/lines, table sheet/row/column, or image region. Separate source-supported findings from interpretation and unknowns. No number, biological/scientific entity, arrow, spatial relation, mechanism, or conclusion may come from general knowledge alone.

Write one sentence naming the studied system, intervention/comparator or organizing relationship, direction of the core result, key value(s) and units when evidenced, uncertainty, and the scope limitation needed to prevent overstatement. Link it to result/conclusion claim IDs and exact evidence. If a numeric direction, comparator, unit, or uncertainty is absent, do not invent it: use a qualitative bounded takeaway and disclose the omission. A proposal or correlation stays labeled as such.

Select **one** visual grammar suited to that evidence: `intervention_comparator`, `mechanism`, `spatial_scan`, `parallel_patterns`, or `single_result` (`other` requires an explicit rationale). Use the minimum method chain needed to understand the answer. The result panel is the visual focus; secondary findings stay out or in requested notes, not as competing storylines. Preserve conditions, comparators, direction, units, sample size/variability/significance when supplied, and limitations.

Before full layout, draft three small thumbnail concepts in `/app/work` (separate simple SVGs or the IR `thumbnail_options` records). Compare them at the same small viewing size and select the one whose hierarchy communicates the takeaway without a long caption. Record why the other two were rejected. Do not select by decoration or panel count.

### 2. Specify panel-claim-evidence and reading order

Create `/app/work/ir.json` following the method reference:

- Four required roles are **question → method → core result → conclusion**; multiple panels may share a role only when needed for the single takeaway.
- Each panel has a unique reading position. `reading_order` covers every panel exactly once, starts with the question, ends with the conclusion, and places method before result.
- Every claim belongs to a panel and cites evidence IDs. Every evidence item has actual source locators. Result/conclusion wording remains tied to the cited evidence.
- Record `takeaway`, `visual_grammar`, the three thumbnail decisions, `alt_text`, and `limitations`. Alt text states the main relationship, direction, values/units, and material uncertainty without referring to color alone.
- Every visual element declares `schematic` or `quantitative`. Schematics encode topology, sequence, or spatial relationships and must not masquerade as measured values. Quantitative elements require evidence-backed data/visual mappings with channel, scale, domain, range, unit (or `unitless`), and legend label.
- For plotted marks, use mapping `values` records with `value`, `encoded_value`, `evidence_id`, and locators. Copy source figure/table values exactly; give each condition its own evidence ID. A linear map must reproduce every encoded value deterministically. Record any requested transformation separately with inputs/formula/uncertainty rather than hiding it in a raw-value mapping.

Run:

```bash
python "$SKILL_DIR/scripts/validate_ir.py" /app/work/ir.json --strict
```

Resolve all errors from actual sources or deliver an explicit partial result. Do not “fix” missing evidence by inventing a claim or numeric mapping. For simple authored scenes, an optional source-linked primitive/data helper is available:

```bash
python "$SKILL_DIR/scripts/render_scene.py" /app/work/ir.json /app/work/draft.svg
```

It supports editable text, basic primitives, arrows, embedded source images, and data-linked linear bars. It does not automatically redraw a supplied scientific figure and is not a substitute for manual source-preserving edits or layout judgement.

### 3. Compose a one-page editable SVG

Honor the requested canvas and reading direction. Use clear panel titles/numbers, a dominant core-result panel, restrained decoration, legible labels, aligned arrows with visible direction, and accessible color plus non-color cues. Maintain scale/unit/legend consistency and direct-label values where possible. Distinguish observed relationships from proposed mechanisms by labels or line style only when that distinction is source-supported.

Use SVG `<text>`/`<tspan>` for editable text and stable named groups: `layer-panels`, `layer-arrows`, `layer-labels`, `layer-legend`, plus `panel-*` and `visual-*` groups. Attach `data-source-ids` to panel and visual groups. Put decorative backgrounds behind evidence marks. Include a declared `viewBox` with the same aspect ratio as the IR canvas; do not deliver a raster image inside an SVG wrapper as the editable source.

For a supplied source image, retain the actual asset and its labels where feasible, embed it, attach its source ID, and record original file/page/figure, natural dimensions, placement, crop rectangle, and any edits. Preserve aspect ratio; never use `preserveAspectRatio="none"` to force a fit. Compare original and placed image at the same displayed dimensions and with the same crop, checking that labels, marks, and direction were not clipped or stretched. Do not automatically redraw it merely to make the package look vector-based.

For source-preserving edits, copy the original to `/app/work`; retain original IDs, groups, embedded assets, styles, and unaffected geometry. Modify only evidenced elements, place changes in named groups, and log before/after content. Never flatten the source or replace it with a screenshot. If the only source is raster, disclose that full editability cannot be recovered and vectorize only evidence-backed additions.

### 4. Render real previews and inspect the page

Use only renderers listed or actually available in `environment/resources.yaml`; do not install packages. Render the **final** SVG to real PNG and PDF as requested. Match exact canvas/aspect ratio, pixel dimensions or physical size, DPI, color settings, and filenames. When PyMuPDF is actually available, this helper stages exports, verifies one-page PDF/PNG containers, binds both to the final SVG hash, and rolls back partial commits:

```bash
python "$SKILL_DIR/scripts/export_svg.py" /app/output/graphical_abstract.svg \
  --png /app/output/graphical_abstract.png --png-size WIDTHxHEIGHT \
  --pdf /app/output/graphical_abstract.pdf \
  --checks /app/output/export_checks.json --work-dir /app/work
```

With another available renderer, perform equivalent actual exports and record the same hashes/metadata. Inspect the delivered PNG and rendered PDF visually at final size for the single takeaway, reading order, clipping, overlap, font substitution/tofu, arrow direction, numeric labels, legends, units, uncertainty/limitations, grayscale/color-accessibility cues, source-image crop/aspect, and fidelity to the editable source. Re-open the SVG to confirm that text and groups remain editable. A signature/parser check is not visual inspection.

Record actual renderer command/version, exit status, dimensions, font/fallback observations, color observations, final SVG/preview hashes, source-image comparison, visual-review outcome, and residual defects in `export_checks.json`. If rendering fails or no renderer exists, retain the SVG and logs, omit nonexistent previews from `result.json`, mark exports failed/unavailable, and report `partial`/`failed` accurately. The helper writes a failed check record without claiming previews.

### 5. Validate, version, and deliver

```bash
python "$SKILL_DIR/scripts/validate_svg.py" \
  /app/output/graphical_abstract.svg --ir /app/work/ir.json \
  --png /app/output/graphical_abstract.png \
  --pdf /app/output/graphical_abstract.pdf \
  --expect-width "$REQUESTED_WIDTH" --expect-height "$REQUESTED_HEIGHT" \
  --export-checks /app/output/export_checks.json
```

Set `REQUESTED_WIDTH` and `REQUESTED_HEIGHT` to the exact literal values parsed from `task.md` (for example `1200` or `180mm`); never substitute defaults. Use `--png-size WIDTHxHEIGHT` when specified; omit unavailable/unrequested previews and explain why. Add `--require-group ID` for additional task layers. Nonzero exit identifies malformed SVG/IR references, aspect/crop risks, missing one-page/layer provenance structure, duplicate IDs, absent editable text, invalid canvas expectations, external dependencies, malformed PNG/PDF containers, or stale source/preview hashes. It does not prove scientific correctness or aesthetic quality.

Run the result-contract check after the final atomic update. Deliver applicable contract outputs: final layered SVG, real PNG/PDF previews, `ir.json`, `panel_claim_evidence.json` (or equivalent IR section), `data_visual_map.json`, `source_map.json`, `versions.json`, `change_log.json`, `export_checks.json`, `alt_text` (in the IR and/or a contract text file), and updated `result.json`. Versions include parent/source hashes and actual per-element changes. `result.json` must reference only existing artifacts and retain every original output-contract field, uncertainty, limitations, and human-confirmation need.

## Failure handling and limits

- **Missing key result/value/unit:** omit the unsupported encoding, retain an evidence-backed partial abstract if possible, and state the gap.
- **Conflicting claims or ambiguous entity identity:** preserve the conflict in uncertainty; do not choose by plausibility.
- **Too much content:** preserve the single takeaway and core evidence; do not shrink text below legibility, add parallel stories, or create extra pages.
- **Schematic versus data ambiguity:** label the visual as unresolved and do not assign a quantitative scale without data.
- **Source-image crop or aspect uncertainty:** retain an uncropped/aspect-preserved view when possible, record the exact crop and comparison, and request confirmation if the crop changes meaning.
- **Missing font/renderer or export failure:** disclose the exact failure and retain editable source; never substitute blank/placeholder previews. Restore the last valid result and apply a failure patch atomically.
- **Scientific scope:** the Skill expresses source evidence; it does not perform new statistical analysis, prove causality, or judge study validity.

## Clearly labeled synthetic minimal example

[examples/synthetic_minimal.json](examples/synthetic_minimal.json) is **SYNTHETIC MINIMAL EXAMPLE — NOT AN OFFICIAL CASE OR RESULT**. It demonstrates one intervention/control takeaway, three thumbnail decisions, four ordered panels, claim-evidence links, source-linked primitives, two exactly mapped quantitative bars, explicit units/direction/uncertainty/limitations, provenance, and alt text. Copy the structure only after reading real inputs; never reuse its claims or values.

```bash
python "$SKILL_DIR/scripts/render_scene.py" \
  "$SKILL_DIR/examples/synthetic_minimal.json" /app/work/synthetic.svg
```
