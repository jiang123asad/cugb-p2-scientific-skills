---
name: 05-graphical-abstracts
description: >-
  Create or edit source-traceable one-page graphical abstracts with question-method-core result-conclusion panels, panel-claim-evidence mappings, explicit reading order, and layered editable SVG plus real previews. Trigger for graphical_abstract workorders, paper/research visual summaries, mechanism-and-result summary pages, or source-preserving revisions of these figures. Do not trigger for pure apparatus wiring, numerical fitting or statistical reanalysis, manuscript writing, experimental design, journal manuscript formatting, posters/slides without a one-page abstract, or decorative illustrations without claims and evidence.
---

# Graphical abstracts

Compress the supplied research into one evidence-bound reading path. Do not make a collage of every finding and do not promote a hypothesis into a result. Read [references/method.md](references/method.md) before drawing. The synthetic example defines an interface only, never case evidence.

## Quick start

1. Read `/input/task.md`, `/input/case.json`, every supplied source, and `environment/resources.yaml`.
2. Write `/app/output/result.json` with the exact `case_id` and full contract before extraction; build the panel-claim-evidence IR.
3. Validate the IR, compose the one-page editable SVG (optionally reusing the symbol library), then validate IR↔SVG.
4. Render real PNG/PDF, inspect them, and run the advisory layout audit.
5. Audit the result contract and finalize status, uncertainty and version records honestly.

## Runtime contract

1. Create `/app/work` and `/app/output`. Read `/input/task.md`, `/input/case.json`, every actual supplied PDF, text file, table, image, and editable artifact, and `environment/resources.yaml`. Inventory all of `/input`; inspect content rather than filenames or domain labels. For PDFs, inspect relevant body text, figures, captions, and tables; for tables, inspect actual cells and units; for images, inspect visible encodings. Record unreadable or unsupported inputs explicitly.
2. Copy the exact `case_id` from `case.json`. Preserve the complete original `output_contract` without renaming, dropping, or retyping fields. Save its verbatim snapshot in `/app/work/output_contract.snapshot.json`.
3. **Before extraction or rendering, write `/app/output/result.json`.** Include exact `case_id`, every original output-contract field in its original shape, an honest `partial` status (or contract equivalent), known paths, and current limitations/uncertainty. If the contract is JSON Schema, instantiate all required properties with correct types and preserve unknown fields rather than filtering them; do not invent a wrapper schema. Update atomically as artifacts and checks complete.
4. Use `/app/work` for extraction, page renders, drafts, and logs. Put final editable sources, actual previews, panel/claim/evidence IR, data mappings, provenance, versions/change records, export checks, and `result.json` in `/app/output`. Never create dummy previews or claim unavailable software ran.
5. Budget is **900 seconds and 64 model calls**. At the first checkpoint (inventory plus initial result, target <=120 seconds/8 calls), save the source inventory and draft IR. At the second checkpoint (target <=600 seconds/44 calls), save a validated SVG and whatever real exports/checks are available. If time is short, finish evidence/audit records and an honest partial result rather than adding visual detail.

Resolve the actual installed Skill directory from this document's location; do not assume a fixed mount path. Run the commands below from the installed Skill root, or prefix relative paths with `$SKILL_DIR`:

```bash
SKILL_DIR="$(python -c 'from pathlib import Path; print(Path("SKILL.md").resolve().parent)')"
test -f "$SKILL_DIR/SKILL.md" || { echo "SKILL_DIR is not the installed Skill root" >&2; exit 2; }
```

## Method

### 1. Build the evidence ledger and select the main line

Assign source IDs to real paths. Record revisit-able locators for every claim and encoded value: PDF page plus section/figure/table, text heading/lines, table sheet/row/column, or image region. Separate source-supported findings from interpretation and unknowns. No number, biological/scientific entity, arrow, spatial relation, mechanism, or conclusion may come from general knowledge alone.

Select one primary question, the minimum method chain needed to understand the answer, the core evidenced result(s), and a conclusion no stronger than the evidence. Put secondary detail in a caption/notes only if requested. Preserve qualifications, comparators, conditions, units, and uncertainty.

### 2. Specify panel-claim-evidence and reading order

Create `/app/work/ir.json` following the method reference:

- Four required roles are **question → method → core result → conclusion**; multiple panels may share a role when necessary.
- Each panel has a unique reading position. `reading_order` covers every panel exactly once, starts with the question, ends with the conclusion, and places method before result.
- Every claim belongs to a panel and cites evidence IDs. Every evidence item has actual source locators. Result/conclusion wording remains tied to the cited evidence.
- Every visual element declares `schematic` or `quantitative`. Schematics encode topology, sequence, or spatial relationships and must not masquerade as measured values. Quantitative elements require evidence-backed data/visual mappings with channel, scale, domain, range, unit (or `unitless`), and legend label.

Run:

```bash
python "$SKILL_DIR/scripts/validate_ir.py" /app/work/ir.json --strict
```

Resolve all errors from actual sources or deliver an explicit partial result. Do not “fix” missing evidence by inventing a claim or numeric mapping.

### 3. Compose a one-page editable SVG

Honor the requested canvas and reading direction. Use clear panel titles/numbers, a dominant core-result panel, restrained decoration, legible labels, aligned arrows, and accessible color plus non-color cues. Maintain scale/unit/legend consistency. Distinguish observed relationships from proposed mechanisms by labels or line style only when that distinction is source-supported.

Use SVG `<text>`/`<tspan>` for editable text and stable named groups: `layer-panels`, `layer-arrows`, `layer-labels`, `layer-legend`, plus `panel-*` and `visual-*` groups. Attach `data-source-ids` to panel and visual groups. Include a declared `viewBox`; do not deliver a raster image inside an SVG wrapper as the editable source.

Optional structural glyphs: [assets/symbols.svg](assets/symbols.svg) provides neutral panel, step-badge, arrow, result-bar, axis, legend-item and bracket symbols; usage and styling rules are in [references/symbol-library.md](references/symbol-library.md). Reference them with `<use href="#sym-…">` and inline only the used definitions so the delivered SVG stays self-contained:

```bash
python "$SKILL_DIR/scripts/inline_symbols.py" \
  --svg /app/output/graphical_abstract.svg \
  --library "$SKILL_DIR/assets/symbols.svg" \
  --output /app/output/graphical_abstract.svg
```

The library supplies page grammar only; source evidence and task/data styling override its defaults. Never leave an external library reference in the delivered SVG; a schematic glyph must never masquerade as a measured quantitative mark.

For source-preserving edits, copy the original to `/app/work`; retain original IDs, groups, embedded assets, styles, and unaffected geometry. Modify only evidenced elements, place changes in named groups, and log before/after content. Never flatten the source or replace it with a screenshot. If the only source is raster, disclose that full editability cannot be recovered and vectorize only evidence-backed additions.

### 4. Render real previews and inspect the page

Use only renderers listed or actually available in `environment/resources.yaml`; do not install packages. Render the final SVG to real PNG and PDF as requested. Match exact canvas/aspect ratio, pixel dimensions or physical size, DPI, color settings, and filenames. Inspect the PNG and rendered PDF visually for reading order, clipping, overlap, font substitution/tofu, arrow direction, legends, units, grayscale/color-accessibility cues, and fidelity to the editable source. A signature/parser check is not visual inspection.

Record actual renderer command/version, exit status, dimensions, font/fallback observations, color observations, hashes, and residual defects in `export_checks.json`. If rendering fails or no renderer exists, retain the SVG and logs, omit nonexistent previews, and report `partial`/`failed` accurately.

### 5. Validate, version, and deliver

```bash
python "$SKILL_DIR/scripts/validate_svg.py" \
  /app/output/graphical_abstract.svg --ir /app/work/ir.json \
  --png /app/output/graphical_abstract.png \
  --pdf /app/output/graphical_abstract.pdf \
  --expect-width "$REQUESTED_WIDTH" --expect-height "$REQUESTED_HEIGHT"
```

```bash
# Advisory semantic-layout audit: reading order, panel dominance, overlap, visible units.
python "$SKILL_DIR/scripts/audit_layout.py" --svg /app/output/graphical_abstract.svg \
  --ir /app/work/ir.json --report /app/output/layout_audit.json
```

```bash
# Final contract audit: exact case_id, contract fields/types, requested artifacts.
python "$SKILL_DIR/scripts/check_result.py" --case /input/case.json \
  --result /app/output/result.json --artifact-dir /app/output \
  --require graphical_abstract.svg
```

The layout audit is advisory: warnings flag a reading order that does not match a top-to-bottom/left-to-right scan, a core-result panel smaller than another panel, overlapping panels, or a declared unit that is not visible. Fix what is a real defect or record why the composition intentionally differs; `--strict` makes warnings fail. It does not certify scientific correctness.

Add one `--require` per artifact the task actually requests (for example a requested `graphical_abstract.png`/`graphical_abstract.pdf`, the IR when the contract requests it, or an edited source). A nonzero exit means fix the named result/artifact or keep the correct partial status; this audit does not certify scientific correctness.

Set `REQUESTED_WIDTH` and `REQUESTED_HEIGHT` to the exact literal values parsed from `task.md` (for example `1200` or `180mm`); never substitute defaults. Use `--png-size WIDTHxHEIGHT` when specified; omit unavailable/unrequested previews and explain why. Add `--require-group ID` for additional task layers. Nonzero exit identifies malformed SVG/IR references, missing one-page/layer provenance structure, duplicate IDs, absent editable text, invalid canvas expectations, external dependencies, or malformed PNG/PDF containers. It does not prove scientific correctness or aesthetic quality.

Deliver applicable contract outputs: final layered SVG, real PNG/PDF previews, `ir.json`, `panel_claim_evidence.json` (or equivalent IR section), `data_visual_map.json`, `source_map.json`, `versions.json`, `change_log.json`, `export_checks.json`, an advisory `layout_audit.json`, a passing `check_result.py` contract audit, and updated `result.json`. Versions include parent/source hashes and actual per-element changes. `result.json` must reference only existing artifacts and retain every original output-contract field, uncertainty, and human-confirmation need.

## Rubric gate and case router

Read [references/composition-patterns.md](references/composition-patterns.md) before composing the one-page abstract.

Route the case: **create** → evidence ledger → one question-method-result-conclusion line → manual editable SVG composition → real exports; **edit** → edit a copy of the supplied source, preserve IDs, groups and unaffected geometry, and log targeted changes; **repair** → inspect the existing page, fix the smallest evidence-supported defect first. A case may combine routes.

Before finalizing, check each public dimension against actual artifacts:

- **Actual effect (40):** requested one-page abstract/files exist; the question, method, core result and conclusion are source-supported; entities, spatial relations, quantitative encodings, legends and units agree with the source; the panel-claim-evidence chain is independently reviewable.
- **Use gain (25):** the panel/claim/evidence IR, composition patterns, validators and targeted edits reduce redraws and re-exports; record actual commands and hashes; do not claim an unmeasured baseline or score.
- **Innovation (15):** explicit reading order, schematic-versus-quantitative separation, panel-claim-evidence binding, evidence-locator auditing and spatial/dominance auditing are the differentiators; demonstrate them in artifacts.
- **Reliability (10):** missing result/value/unit, conflicting claims and renderer failure each have an explicit outcome; never invent a result or quantitative scale to fill the page.
- **Ecosystem (10):** reusable composition patterns, a neutral symbol library, validator/audit CLIs, clearly labeled synthetic input/output examples, negative tests, dependencies and limits are included.

A readable page with an unsupported or misread core result is not complete.

## Failure handling and limits

- **Missing key result/value/unit:** omit the unsupported encoding, retain an evidence-backed partial abstract if possible, and state the gap.
- **Conflicting claims or ambiguous entity identity:** preserve the conflict in uncertainty; do not choose by plausibility.
- **Too much content:** prioritize the main question-method-result-conclusion line; do not shrink text below legibility or create extra pages.
- **Schematic versus data ambiguity:** label the visual as unresolved and do not assign a quantitative scale without data.
- **Missing font/renderer or export failure:** disclose the exact failure and retain editable source; never substitute blank/placeholder previews.
- **Scientific scope:** the Skill expresses source evidence; it does not perform new statistical analysis, prove causality, or judge study validity.

## Clearly labeled synthetic minimal example

[examples/synthetic_minimal.json](examples/synthetic_minimal.json) and [examples/synthetic_minimal.svg](examples/synthetic_minimal.svg) are **SYNTHETIC MINIMAL EXAMPLES — NOT AN OFFICIAL CASE OR RESULT**. They demonstrate four ordered panels, claim-evidence links, one schematic arrow, one explicitly synthetic quantitative bar mapping, provenance, and the corresponding layered editable SVG. Copy the structure only after reading real inputs; never reuse its claims or values.

```bash
python "$SKILL_DIR/scripts/validate_ir.py" \
  "$SKILL_DIR/examples/synthetic_minimal.json" --strict
python "$SKILL_DIR/scripts/validate_svg.py" \
  "$SKILL_DIR/examples/synthetic_minimal.svg" \
  --ir "$SKILL_DIR/examples/synthetic_minimal.json" \
  --expect-width 1200 --expect-height 675
python "$SKILL_DIR/scripts/audit_layout.py" \
  --svg "$SKILL_DIR/examples/synthetic_minimal.svg" \
  --ir "$SKILL_DIR/examples/synthetic_minimal.json"
python -m unittest discover -s "$SKILL_DIR/tests" -v
```

Both validator commands return 0 for the bundled synthetic pair and the layout audit reports no errors; the unittest suite adds negative mutations (missing conclusion role, incomplete reading order, missing layer, non-spatial reading order, missing visible unit, missing/external symbol references).
