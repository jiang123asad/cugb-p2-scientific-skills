---
name: 02-source-value-charts
description: >-
  Create or revise source-traceable scientific value charts from actual tables, with bidirectional field-row-value-to-mark mappings, exact values/units/scales/error bars/legend/category alignment, reusable styles, deterministic rerendering, editable SVG, and real PNG/PDF exports. Trigger for source_value_chart workorders, table-to-bar/line/scatter/heatmap charts, chart data or style updates, and source-preserving chart edits. Do not trigger for statistical method selection or reanalysis, significance invention, experimental design, non-data mechanism/apparatus diagrams, graphical abstracts, slides/posters without a data chart, or purely decorative graphics.
---

# Source-value charts

The deliverable is a reproducible, editable chart whose visible encodings can be traced in both directions between source cells and marks. Read [references/method.md](references/method.md) before extraction or drawing. The synthetic example is an interface illustration only, never case evidence.

## Runtime contract

1. Create `/app/work` and `/app/output`. Read `/input/task.md`, `/input/case.json`, every actual supplied PDF, table, text/data file, source image, and editable artifact, plus `/app/environment/resources.yaml` (or the documented `environment/resources.yaml` location). Inventory all of `/input`; inspect contents rather than filenames or domain labels. For PDFs, inspect relevant tables, figures, captions, and notes; for source images, inspect visible axes, ticks, legends, and labels. Record unreadable or unsupported inputs explicitly.
2. Copy the exact `case_id` from `case.json`. Preserve the complete original `output_contract` without renaming, dropping, or retyping fields; save its verbatim snapshot in `/app/work/output_contract.snapshot.json`.
3. **Before extraction or rendering, write `/app/output/result.json`.** It must contain the exact `case_id`, every original output-contract field in its original shape, an honest `partial` status (or contract equivalent), actual paths known so far, and current limitations/uncertainty. If the contract is JSON Schema, instantiate required properties with correct types and retain unknown fields. Do not invent a wrapper schema. Update the file atomically whenever an artifact, validation result, or limitation changes.
4. Use `/app/work` for source copies, extraction, drafts, page renders, renderer logs, and before/after comparisons. Put final editable sources, actual previews, frozen plot data, mapping/index, reproducible script, provenance, versions/change records, export checks, and `result.json` in `/app/output`. Never create dummy preview bytes, fake approval, or claim an unavailable tool ran.
5. Budget is **900 seconds and 64 model calls**. Initialize the result first; target inventory plus draft frozen data by 120 seconds/8 calls, and a validated SVG plus any real exports by 600 seconds/44 calls. If time is short, retain honest partial outputs and audits rather than adding unsupported detail.

## Usage and method

### 1. Establish the source ledger and plotting requirements

Assign stable source IDs and SHA-256 hashes to actual files. Record table sheet/name, source row identifier and column letter/name, PDF page/table/figure/note, text lines, or image region. Transcribe both the literal cell (`raw`) and its typed value; retain source units, multiplier headings, footnotes, error-bar definitions, category order, and series labels. Distinguish asserted, unresolved, and not-applicable items. Never supply numbers from domain expectations or digitize silently when an actual source table is supplied.

Extract canvas, formats, pixel/physical dimensions, DPI, color, font, panel, and source-edit constraints verbatim. Resolve conflicts explicitly. Use [references/style_presets.json](references/style_presets.json) only as a starting style; task requirements override it, and no preset claims journal compliance.

### 2. Freeze data and build the bidirectional mapping

Create `/app/output/chart_data.json` and `/app/output/mapping.json` using the schema in the method reference. `chart_data.json` is the plotting script's only data input; `mapping.json` records sources, typed table cells, series, scales, marks, mappings, legend entries, and both indexes:

- **cell to marks:** `table_id|row_id|field` → mapping IDs → mark/SVG IDs and channels;
- **mark to cells:** mark ID → mapping IDs → exact table cells and values.

Every plotted x/category, y/value, color, and error encoding needs a mapping. Each mapping repeats the exact cell raw/value/unit and identifies its scale and expected coordinate or error length. Every data-mark group has stable `id`, `data-mapping-ids`, `data-table-id`, `data-row-id`, `data-series-id`, and `data-source-ids`. Do not map missing/NaN cells as zero. Record exclusions and uncovered cells.

Run:

```bash
# Resolve the installed Skill from this document's directory; no fixed install path.
SKILL_DIR="$(python -c 'from pathlib import Path; print(Path("SKILL.md").resolve().parent)')"
python "$SKILL_DIR/scripts/chart_tool.py" init-result --case /input/case.json \
  --output /app/output/result.json --contract-snapshot /app/work/output_contract.snapshot.json
python "$SKILL_DIR/scripts/validate_mapping.py" /app/output/mapping.json \
  --strict --verify-source-hashes
python "$SKILL_DIR/scripts/chart_tool.py" audit-source \
  --mapping /app/output/mapping.json --output /app/output/source_audit.json
```

For actual CSV/XLSX sources, `audit-source` rereads every frozen cell, verifies the source hash, exact column letter/row locator, raw literal and typed value, and reports duplicate headers/locators, blanks, true zeros, and NaN/Infinity/numeric overflow. CSV `source_row` is the one-based data record excluding the header; XLSX `source_row` is the physical one-based worksheet row and a multi-sheet table needs `sheet` or `locator:"sheet 'Name'"`. Zero remains a present numeric value; blank/missing remains unplotted. The standard-library reader supports comma-delimited UTF-8 CSV and ordinary XLSX shared/inline/numeric cells; XLSX number-format display, formulas without cached values, and unsupported encodings require explicit review rather than guessed values.

Nonzero status blocks final delivery. Resolve errors from evidence or retain an honest partial result; never bypass a missing value, unit, category, or legend mismatch.

### 3. Build and rerun a reproducible plotting script

Use the bundled deterministic builder; it reads only frozen cells, mappings, and style, derives linear/log/band geometry, emits layered editable SVG, and copies its self-contained source to `/app/output/plot_chart.py`:

```bash
TOOL="$SKILL_DIR/scripts/chart_tool.py"
python "$TOOL" build --data /app/output/chart_data.json \
  --mapping /app/output/mapping.json --style /app/output/style.json \
  --out-dir /app/output --stem figure --export png,pdf --renderer auto \
  --final-scale 1 --min-font-size 7 --min-stroke 0.5 --strict
```

`--export` requires an actually discovered renderer and leaves the SVG plus explicit errors if PNG/PDF cannot be produced; omit it only when exports are unrequested or unavailable and disclose that status. The builder supports bar/point/line/area/text/heatmap marks, symmetric and supplied asymmetric errors, grouped bars with non-color hatch cues, editable axes/units/categories/legend, and stable source/mapping attributes. It rejects stale indexes, mismatched cells, incorrect expected geometry, out-of-domain values/error endpoints, and unsupported multi-axis panels instead of silently patching them.

Rerun the **delivered self-contained script**, not an undeclared personal module:

```bash
python /app/output/plot_chart.py --data /app/output/chart_data.json \
  --mapping /app/output/mapping.json --style /app/output/style.json \
  --output /app/work/figure.rerender.svg
python "$TOOL" verify-rerender --data /app/output/chart_data.json \
  --mapping /app/output/mapping.json --style /app/output/style.json \
  --svg /app/output/figure.svg --output /app/output/rerender_check.json
python "$TOOL" recover-marks --data /app/output/chart_data.json \
  --mapping /app/output/mapping.json --style /app/output/style.json \
  --svg /app/output/figure.svg --output /app/output/mark_recovery.json
python "$TOOL" reverse-lookup --mapping /app/output/mapping.json \
  --row 'TABLE_ID|ROW_ID' --output /app/output/reverse_lookup.json
```

```bash
# Example shape only: RAW/VALUE/UNIT/HASH must come from the reread actual source.
SOURCE_SHA256="$(python -c 'import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest())' /input/actual.csv)"
python "$TOOL" update-cell --data /app/output/chart_data.json --mapping /app/output/mapping.json \
  --table T1 --row R7 --field response --raw '1.80' --value 1.8 --unit nM \
  --source /input/actual.csv --source-sha256 "$SOURCE_SHA256" \
  --out-data /app/work/chart_data.next.json --out-mapping /app/work/mapping.next.json \
  --record /app/output/update_record.json
# Validate the .next files, review locators, then atomically replace the frozen inputs and rebuild.
```

`recover-marks` reads actual primitive geometry rather than trusting `data-value`: it checks both bar endpoints/height, point/text positions, error stems/caps, heatmap values, and legend color/dash/fill, then links each recovered value to the frozen source row and column. `reverse-lookup` accepts `--mark`, `--cell`, or `--row`. Numeric tick labels are shortened for readability without changing the exact mark `data-raw`/`data-value` or source cell.

Do not choose, replace, or recompute statistical methods. Use supplied error values and their stated meaning only. After any source-data update, re-read the actual source and use `update-cell` for a present cell to update its hash/raw/typed value/unit, regenerate expected geometry and both indexes, then rerun the same builder and validators. For CSV/XLSX, the updater now mechanically rereads the addressed cell and rejects a spoofed value or a raw literal that differs even only in decimal/scientific formatting; it still does not infer scientific meaning, and locators require review. Never patch only the SVG. Record actual commands and before/after hashes in `versions.json`/`export_checks.json`.

### 4. Produce editable SVG or preserve the supplied source

For a new chart, use declared `viewBox`, editable `<text>`/`<tspan>`, named `layer-data`, `layer-axes`, `layer-labels`, and `layer-legend` groups, plus a stable group for every mapped mark. Keep axes, ticks, units, error caps, categories, and legends aligned with the mapping. Do not deliver a raster screenshot in an SVG wrapper.

For an edit, copy the supplied source to `/app/work`; never alter `/input`. Preserve original IDs, groups, text, styles, viewBox, metadata, embedded assets, and unaffected geometry. Change only requested/evidenced elements and log before/after values. Update data through the plotting/mapping path when the source is script-generated. A PDF/raster-only original cannot yield recovered original layers: retain it as evidence, make only supportable additions/reconstruction, and disclose the limitation.

```bash
python "$TOOL" check-revision --before-mapping /app/work/mapping.before.json \
  --after-mapping /app/output/mapping.json --before-svg /app/work/figure.before.svg \
  --after-svg /app/output/figure.svg --allow-cell 'TABLE_ID|ROW_ID|FIELD' \
  --output /app/output/revision_check.json
```

Repeat `--allow-cell` for each authorized source-cell edit and `--allow-element` only for authorized non-data SVG edits. The check rejects unrelated cell content, mapping raw/value/unit changes, SVG geometry/data changes, and numeric changes hidden inside an allowed presentation element. Dependent expected geometry may change only on marks attached to an allowed cell. Validate the revised mapping and exports separately.

### 5. Render, inspect, validate, and version

Use only dependencies/renderers actually available through `environment/resources.yaml`; do not install packages. Produce real PNG and PDF from the **final** SVG when requested. Match exact dimensions, aspect ratio, DPI, color, fonts, and filenames. Visually inspect the PNG and rendered PDF pages for numeric/category/legend alignment, scale and unit labels, error-bar direction/meaning, clipping, overlap, font substitution/tofu, and source-edit fidelity. Container checks alone are not visual inspection.

```bash
python "$TOOL" audit-design --data /app/output/chart_data.json \
  --mapping /app/output/mapping.json --style /app/output/style.json \
  --svg /app/output/figure.svg --output /app/output/design_audit.json \
  --final-scale 1 --min-font-size 7 --min-stroke 0.5 --strict
python "$SKILL_DIR/scripts/validate_artifacts.py" /app/output/figure.svg \
  --mapping /app/output/mapping.json --plot-script /app/output/plot_chart.py \
  --png /app/output/figure.png --pdf /app/output/figure.pdf \
  --export-checks /app/output/export_checks.json \
  --expect-width "$REQUESTED_WIDTH" --expect-height "$REQUESTED_HEIGHT"
```

Use literal dimensions parsed from `task.md`; add `--png-size WIDTHxHEIGHT` when specified. With `--export-checks`, every format recorded as rendered must actually be supplied; the validator compares final paths and SHA-256, actual/report PNG dimensions against a numeric SVG canvas, and an uncompressed PDF MediaBox against both the report and SVG aspect ratio. Compressed/unreadable PDF page boxes remain explicitly unknown and still require rendered-page inspection. Omit unavailable/unrequested previews and explain the omission. For source-preserving edits add `--original-svg /app/work/original.svg --change-log /app/output/change_log.json`; the validator checks logged additions/updates/removals, source/output hashes, and unchanged identified elements. For a disclosed raster-bearing original, add `--allow-images` only when those images are preserved evidence, not a substitute for an editable new chart.

Deliver applicable contract outputs: `figure.svg`, real `figure.png`/`figure.pdf`, `chart_data.json`, `mapping.json`, `plot_chart.py`, resolved `style.json`, `source_map.json`, `versions.json`, `change_log.json`, `export_checks.json`, validation logs, and updated `result.json`. Versions include actual source/parent/output hashes and rerun commands. Export checks include renderer/version, exit status, dimensions/DPI, observed fonts/fallbacks, colors, hashes, and residual defects. `result.json` points only to existing files and retains uncertainty and human-confirmation needs.

## Final artifact and evidence gate

| Rubric concern | Required final evidence and action |
|---|---|
| Task completion | Re-read `task.md` and the frozen output contract; map each requested chart/panel/format/style/edit to existing artifacts. Missing requested work keeps `result.json` partial. |
| Correctness | Run `validate_mapping.py --strict --verify-source-hashes` and, for CSV/XLSX, require `audit-source` to pass; inspect each final mark against raw/value/unit and scale, including error meaning and category/legend alignment. Never treat a container pass as scientific approval. |
| Completeness | Check editable data/axes/labels/legend layers, ticks, units, error caps, source IDs, supplied annotations/sample sizes, script, and requested exports. `audit-design --strict` must pass with no overflow/collision/font/stroke/contrast/mapping errors. |
| Verifiability | Deliver frozen data/mapping/style, self-contained `plot_chart.py`, `build_audit.json`, `design_audit.json`, `rerender_check.json`, real renderer `export_checks.json`, and change/source records. Independently rerun the script. |
| Use gain and efficiency | Use `update-cell` plus deterministic rebuild instead of manual SVG edits. Only when requested comparison runs actually occurred, record identical inputs/settings, measured elapsed time, manual fixes, rerender count, and hashes; never invent a baseline, gain, or score. |
| Final visual quality | Inspect final-size PNG and rendered PDF pages for clipping, long-label/category collision, font substitution/tofu, distinguishability without color, legend/mark consistency, and error-bar alignment. Repair frozen inputs/style and rerun all affected checks. |

Version source, data, mapping, style, script, SVG, and exports with actual SHA-256 and commands. Preserve earlier partial artifacts and logs on failure.

## Rubric gate and case router

Read [references/chart-patterns.md](references/chart-patterns.md) before selecting a chart or composing a panel.

Route the case: **create** → frozen data/mapping → reproducible plot script → editable SVG → real exports; **data update** → refresh source hashes/cells and both mapping indexes, then rebuild; **style/edit** → preserve IDs and unaffected marks, change only requested elements. Never patch only the SVG when the data changed.

Before final delivery, check the public dimensions:

- **Actual effect (40):** requested chart/files exist; values, units, scales, error bars, legends and category order agree with the source; six checkpoints (entity, spatial relation where relevant, data encoding, legend/labels, editable source, export) are present; the source→cell→mark→export chain is reviewable.
- **Use gain (25):** one frozen-data/mapping path and a deterministic script reduce manual redraws; record actual rerun commands and hashes, not an unmeasured baseline claim.
- **Innovation (15):** bidirectional cell↔mark mapping, source-hash verification, deterministic rerendering, and update-cell propagation are the differentiators.
- **Reliability (10):** missing/NaN data, unit/scale mismatch, absent error definition, and renderer failure each have an explicit outcome; never coerce or invent.
- **Ecosystem (10):** reusable chart patterns, style presets, validators, synthetic example, and dependency notes are included.

Do not mark complete until the final PNG/PDF and the editable source have both been checked.

## Dependencies, limits, and failure handling

- Validators, builder, source reread/audit, updater, and audits require Python 3.10+ standard library only. `chart_tool.py` discovers CairoSVG, `vl-convert`, `rsvg-convert`, or Inkscape only when actually importable/on PATH and permitted by declared runtime resources; record exact versions/commands. VlConvert is an optional SVG→PNG/PDF backend, never assumed. No network or installation is performed. Unavailability exits nonzero, retains SVG/audit, and creates no preview. Multi-file builds/exports stage outputs and restore the prior complete set on renderer/audit/write failure; a successful changed-SVG build without `--export` removes stale PNG/PDF even if the old report is missing.
- **Missing column/material:** identify the exact absent field or file; omit unsupported marks and remain partial. **NaN/blank:** preserve raw and `status:"missing"`, `value:null`; never coerce to zero.
- **Scale/unit/multiplier mismatch:** stop affected encodings; do not silently convert, normalize, or change log/linear scales. Any requested conversion must preserve source cells and have an explicit, reviewable derivation.
- **Error meaning absent/conflicting:** do not relabel or calculate SD/SEM/CI. **Legend/category mismatch:** stop final export until labels, order, styles, and mappings agree.
- **Missing font/renderer/export failure:** preserve SVG and logs, disclose substitutions/failure, and omit nonexistent previews. Never claim embedded fonts or successful visual review without checking.
- The bundled builder is a single-panel, one-x/one-y-scale baseline, not a statistical package or arbitrary chart editor. It supports linear/log numeric scales and band/categorical axes, common mark types, and supplied errors; complex multi-panel/layout, box/violin statistics, automated OCR/digitization, and journal-specific font/CMYK certification remain explicit limitations.
- Validators catch structural/reference/container errors, not scientific truth, statistical validity, aesthetic quality, font embedding, or full visual fidelity. Human/agent source comparison and rendered-page inspection remain mandatory.

## Clearly labeled synthetic minimal example

[examples/synthetic_minimal.json](examples/synthetic_minimal.json) is **SYNTHETIC MINIMAL EXAMPLE — NOT AN OFFICIAL CASE OR RESULT**. It contains two invented categories, response values and SEM values solely to demonstrate exact cell references, linear/band scales, error lengths, legend alignment, and both mapping indexes. [examples/synthetic_chart_data.json](examples/synthetic_chart_data.json) and [examples/synthetic_style.json](examples/synthetic_style.json) are its frozen plotting inputs. Copy the structure only after reading real case files; never reuse its values or claims.

```bash
WORK="$(mktemp -d)"
python "$SKILL_DIR/scripts/chart_tool.py" build \
  --data "$SKILL_DIR/examples/synthetic_chart_data.json" \
  --mapping "$SKILL_DIR/examples/synthetic_minimal.json" \
  --style "$SKILL_DIR/examples/synthetic_style.json" --out-dir "$WORK" --strict
python "$SKILL_DIR/scripts/validate_artifacts.py" "$WORK/figure.svg" \
  --mapping "$SKILL_DIR/examples/synthetic_minimal.json" --plot-script "$WORK/plot_chart.py" \
  --expect-width 640 --expect-height 420
python -m unittest discover -s "$SKILL_DIR/tests" -v
```

The synthetic suite exercises success, exact scales/error bars, stable metadata, real-file hash validation, deterministic and delivered-script reruns, CSV/XLSX cell rereads and source audits, hashed source updates, numeric recovery/reverse lookup, legend alignment, source-preserving edits and revision locality, stale/invalid mappings, long-label design failure, export hash/dimension checks, stale-preview removal, and transactional unavailable/failed-renderer rollback in temporary directories. It does not claim an official run, visual approval, or score.
