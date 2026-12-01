# Source-value chart method

This reference defines the working representation and review procedure. It contains no official-case facts. The validators enforce structure and consistency; they do not establish scientific correctness.

## Evidence, extraction, and data states

Use a stable record for every actual source:

```json
{"source_id":"S1","path":"/input/actual.xlsx","kind":"table","sha256":"ACTUAL_64_HEX_HASH"}
```

Compute hashes from actual bytes. A locator is `{"source_id":"S1","locator":"sheet 'Results', row 7, column C"}`. Use PDF page plus table/figure/note, text heading/lines, table sheet/row/column, and image region as applicable. Preserve source-table headings, footnotes, multipliers, decimal precision, error definitions, category order, and series names. If text extraction and visible inspection disagree, retain both observations and an open uncertainty.

Keep three states separate in notes/results:

- **asserted:** directly supported and plotted;
- **unresolved:** missing, ambiguous, conflicting, or awaiting confirmation;
- **not_applicable:** deliberately outside the workorder, with reason.

Do not infer values from a plotted image when the source table is available. If image digitization is explicitly requested and unavoidable, label values as digitized estimates with method and uncertainty; never mix them silently with exact table cells.

## Mapping IR

The root object requires `schema_version`, exact `case_id`, `sources`, `tables`, `series`, `scales`, `marks`, `mappings`, `legend_entries`, `cell_to_marks`, `mark_to_cells`, and `uncertainties`. IDs match `[A-Za-z_][A-Za-z0-9_.-]*` and remain stable across JSON and SVG. Standard JSON numbers must be finite; use a cell status for NaN/Infinity rather than nonstandard JSON constants.

### Sources, tables, and exact cells

```json
{
  "table_id":"T1","source_id":"S1","locator":"sheet 'Results'",
  "columns":[{"name":"response","label":"Response","unit":"nM","source_column":"C"}],
  "rows":[{"row_id":"R7","source_row":"7","cells":{
    "response":{"raw":"1.50","value":1.5,"unit":"nM","status":"present"}
  }}]
}
```

Column `name` is the stable field used by mappings; `source_column` and `source_row` preserve actual locations. For CSV, `source_row` is the one-based data-record number excluding the header and `source_column` is the actual A/B/... column letter. For XLSX, `source_row` is the physical one-based worksheet row; select a multi-sheet workbook table with `sheet` or `locator:"sheet 'Name'"`. Rows and columns within one frozen table must not alias the same source locator. Cell `raw` retains the literal representation; `value` is the exact typed string/number or `null`; `unit` must equal its column unit; `status` is `present`, `missing`, or `not_applicable`. Use `unitless` for categories and dimensionless quantities. Missing/NaN/Infinity/overflow cells use `value:null` and must not be mapped. Zero is a present numeric value, not missing. Do not discard a source row merely because it is incomplete.

Run `chart_tool.py audit-source --mapping mapping.json --output source_audit.json` after mapping validation. It verifies actual source bytes and rereads every frozen CSV/XLSX cell, requiring exact raw-literal equality and decimal-equivalent typed values. It reports duplicate headers/source locators, missing blanks, true zeros, and non-finite or floating-overflow literals. The reader is deliberately limited to UTF-8 comma CSV and ordinary XLSX worksheet cells (shared, inline, and cached/stored values); Excel display-number formatting and unsupported cell types are not silently reconstructed. Keep units in the reviewed column/scale ledger—the cell reader does not infer them.

### Series and error values

```json
{
  "series_id":"SER1","label":"Source series label","table_id":"T1",
  "row_ids":["R7"],"x_field":"condition","y_field":"response",
  "error":{"field":"response_sem","kind":"SEM","representation":"symmetric"},
  "style":{"color":"#2166AC","symbol":"circle","line_dash":"solid"},
  "source_locators":[{"source_id":"S1","locator":"sheet 'Results', column B heading"}]
}
```

`row_ids` defines exactly which source rows belong to the series. Every named field must exist in the table. Symmetric error uses `field` and `representation:"symmetric"`. Asymmetric supplied bounds use `low_field`, `high_field`, and `representation:"bounds"`; asymmetric supplied magnitudes use those fields and `representation:"magnitudes"`. `kind` preserves the source definition (for example SD, SEM, or 95% CI); use `unknown` only with an open uncertainty. Never calculate a different error meaning or convert bounds/magnitudes without an explicit task-supported derivation.

### Scales

```json
{
  "scale_id":"Y","axis":"y","type":"linear","domain":[0,2.5],
  "range":[360,40],"unit":"nM","label":"Response (nM)","label_svg_id":"axis-y",
  "source_locators":[{"source_id":"S1","locator":"figure 3 y-axis and table units"}]
}
```

Types are `linear`, `log`, `band`, or `categorical`. Linear/log domains and ranges contain two finite numbers; log domains and mapped values must be positive. Band/categorical domains are unique strings and ranges are numeric pairs. Every scale has `label_svg_id`, whose SVG text must exactly equal `label`. Every band scale also has `tick_svg_ids`, an object mapping each domain category to its SVG text ID; keys must exactly equal the domain and visible tick text must equal the category. The non-`unitless` unit must appear literally in the scale label. Preserve the requested/source scale, units, and multipliers; do not silently switch scales, truncate error bars, or change units. Values outside a declared domain produce warnings (errors under `--strict`) because they may be clipped.

### Marks and field-row-value mappings

```json
{
  "mark_id":"M1","svg_id":"mark-M1","mark_type":"bar",
  "series_id":"SER1","row_id":"R7",
  "source_locators":[{"source_id":"S1","locator":"sheet 'Results', row 7"}]
}
```

Allowed types are `bar`, `point`, `line`, `area`, `errorbar`, `text`, and `heatmap_cell`. A mark group can contain a primary primitive and its error primitives; every data-bearing group still has one stable mark record.

Each mapping contains:

```json
{
  "mapping_id":"MAP_Y1","table_id":"T1","row_id":"R7","field":"response",
  "raw":"1.50","value":1.5,"unit":"nM","series_id":"SER1","mark_id":"M1",
  "channel":"y","scale_id":"Y","expected_coordinate":168.0,
  "source_locators":[{"source_id":"S1","locator":"sheet 'Results', R7C3"}]
}
```

`raw`, `value`, and `unit` must exactly match the referenced present cell; the mark, series, row, and table must agree. Common channels are `x`, `y`, `color`, `error`, `error_low`, and `error_high`. Numeric x/y and bound mappings require `expected_coordinate`; symmetric/asymmetric magnitude mappings require `expected_length`. Tolerance defaults to `1e-6`, or set a justified nonnegative `tolerance` in the mapping. Expected geometry is derived from the declared scale, not a statistical result. Band/category values must occur in the scale domain.

For linear scales, coordinate is `r0 + (v-d0)*(r1-r0)/(d1-d0)`. For log scales use base-10 logarithms. Symmetric error length is the distance between scaled `y-error` and `y+error` on a log scale, or the scaled magnitude on a linear scale. Asymmetric low/high lengths use the corresponding endpoints. Bounds use their direct scaled coordinates. These are geometry checks only.

Each series/row requires x and y mappings, plus every declared error mapping. Additional encodings also require mappings. All rows and series referenced by a mark must be represented in both indexes.

### Bidirectional indexes and legend/category alignment

`cell_to_marks` is an object whose key is exactly `table_id|row_id|field` and whose value is the sorted array of mapping IDs for that cell. `mark_to_cells` is an object whose key is a mark ID and whose value is the sorted array of mapping IDs attached to that mark. Generate both from `mappings`; do not curate them independently. The validator reconstructs and requires exact key/array equality, rejects duplicate mapping IDs, and checks that every mark has at least one mapping.

`legend_entries` contains exactly one entry per series:

```json
{"legend_id":"LEG_SER1","series_id":"SER1","label":"Source series label",
 "svg_id":"legend-SER1","style":{"color":"#2166AC","symbol":"circle","line_dash":"solid"},
 "source_locators":[{"source_id":"S1","locator":"figure 3 legend, first entry"}]}
```

Entry label and style must equal the series label/style. Legend SVG IDs must be unique. For every band scale, each associated series must cover exactly the declared categories without omissions or duplicates; multiple series using that scale must align to the same category set. Preserve source category labels verbatim unless a requested, logged edit changes them.

### Uncertainty

Each uncertainty has `id`, `issue`, `impact`, `status` (`open` or `resolved`), `affected_ids`, and optional `resolution`. Cite evidence where relevant. Missing columns, NaN, unreadable source content, unclear error meaning, scale/unit/legend mismatch, digitization, and font/export failures belong here and in `result.json`. An open uncertainty is preferable to an invented repair.

## Plotting and deterministic updates

`chart_data.json` contains `case_id`, `sources`, and `tables`; its sources/tables must exactly equal the frozen records embedded in `mapping.json`. `style.json` contains visual parameters only (`width`, `height`, palette/font/stroke/grid/error/legend controls); the builder supplies documented defaults for omitted visual fields. `scripts/chart_tool.py build` reads data+mapping+style, validates exact cells/indexes/geometry, computes linear/log/band/categorical coordinates, and writes SVG with editable text plus a self-contained `plot_chart.py` copy. Do not hard-code a second divergent copy of values in the script. Validators and builder need only Python 3.10+ standard library; export uses a separately discovered renderer.

Stable mark groups carry `id`, `data-mark-id`, `data-mapping-ids`, `data-table-id`, `data-row-id`, `data-series-id`, `data-source-ids`, and exact y `data-value`/`data-raw`/`data-unit`. Error groups preserve kind, representation, and actual low/high values. Grouped bars are offset together with their error bars; later series also receive hatch cues. The builder rejects values/error endpoints outside declared domains rather than silently clipping them. It supports one x and one y scale per chart; build separate panels explicitly rather than hiding a multi-axis assumption.

On a data update:

1. preserve the previous source/output hashes and copy the prior version in `/app/work`;
2. re-read actual changed cells and update hashes, locators, raw/value/unit, and missing states; for a present cell, `chart_tool.py update-cell` requires the actual source path and matching SHA-256, mechanically rereads the addressed CSV/XLSX cell, requires exact raw and decimal-equivalent typed-value agreement, updates exact frozen/mapping cells, and regenerates geometry/indexes (it does not infer scientific meaning);
3. regenerate mappings, expected geometry, and both indexes from the same cells (the updater performs this mechanical step);
4. run mapping validation, rerun the same plotting CLI, and compare the SVG to the prior version;
5. rerender both previews from the new final SVG and repeat visual/export checks;
6. log every data/mark/legend/style change and update `result.json` atomically.

For unchanged inputs, require a repeated run to produce the same SVG SHA-256. If a plotting dependency embeds timestamps or random IDs, disable/remove them deterministically and disclose the actual procedure; never claim byte determinism without comparing hashes.

Use `recover-marks` to recover numeric values from actual SVG primitive geometry and link them to source rows/columns. Bar recovery checks the top, height, and baseline rather than only one endpoint; zero-length error bars remain valid when their stem and two caps align. Legend fill/color/dash is checked against the series. Use `reverse-lookup --mark/--cell/--row` for the opposite direction. Axis ticks use a compact four-significant-digit/scientific representation to avoid long-label overflow; exact source `raw` and typed mark metadata are never reformatted.

`check-revision` compares before/after frozen cells, mapping records, and identified SVG subtrees. Only listed cells may change content; dependent expected coordinates/lengths may change on their affected marks. An `--allow-element` presentation permission never authorizes numeric geometry/data changes on an unrelated mark. Preserve the report and separately rerun mapping, source, artifact, and export validation.

## SVG and source-preserving edits

New SVG uses `layer-data`, `layer-axes`, `layer-labels`, and `layer-legend`. Every mark record's `svg_id` identifies a `<g>` with exact `data-mapping-ids`, `data-table-id`, `data-row-id`, `data-series-id`, and all relevant `data-source-ids`. Text remains editable; no scripts, external resources, or raster-wrapper chart is allowed.

For edits, `change_log.json` has this shape:

```json
{
  "source_sha256":"ACTUAL_ORIGINAL_SVG_HASH",
  "output_sha256":"ACTUAL_FINAL_SVG_HASH",
  "canvas_changed":false,
  "changes":[{"element_id":"mark-M1","operation":"update","before":{"data-value":"1.5"},
    "after":{"data-value":"1.8"},"source_locators":[{"source_id":"S1","locator":"sheet 'Results', R7C3"}],
    "confirmation":"not_required"}]
}
```

Operations are `add`, `update`, or `remove`. Preserve original identified elements not listed as changed; artifact validation compares their XML structure and content. Log every changed SVG ID, including changed child primitives and containing named layers (for example `mark-M1`, `mark-M1-bar`, `mark-M1-error`, and `layer-data`). Removed IDs must be logged, added IDs must be new, and updated IDs must exist on both sides. If canvas dimensions/viewBox change, set `canvas_changed:true` only when the task requires it. Record real before/after content and required human confirmation; never fabricate authors, timestamps, approval, or tool versions.

## Export and final review

Render the final SVG using an actually available renderer. `chart_tool.py export` and `build --export png,pdf` discover CairoSVG, VlConvert CLI, `rsvg-convert`, or Inkscape, record actual versions/commands/hashes, and structurally inspect the resulting PNG/PDF. Rendering is staged in a temporary directory and committed only after all requested formats pass; SVG mutation during rendering, renderer failure, invalid output, or commit failure restores the previous artifacts and records a failure report. A changed-SVG rebuild without exports removes all prior PNG/PDF as stale, including when the old report is missing, and rolls that removal back if the build fails. If no renderer exists the command fails explicitly, preserves SVG and prior artifacts, and creates no placeholder previews. VlConvert is optional; no package is installed by the Skill. Container success does not prove font embedding or visual fidelity.

`audit-design` and `build` also check final-scale fonts/strokes, conservative text overflow/collisions, text/stroke contrast, mark mapping IDs, exact units/axis/category/legend text, and byte-identical rerendering. Set `final_scale = requested_final_width_pt / style.width` when SVG units are points; otherwise record the actual conversion. Decorative grid strokes are exempt from the contrast warning but remain visually reviewed. Repair the frozen data/mapping/style and rebuild rather than editing only SVG.

Check exact physical/pixel canvas, PNG dimensions/DPI when requested, PDF readability/page rendering, fonts/fallbacks, editable text/groups, colors and non-color cues, error caps, category order, legends, and absence of clipping or external resources. Render the PDF back to an image for visual inspection when tools permit. Record actual commands, versions, exit codes, hashes, and remaining defects in `export_checks.json`.

PNG validation checks signature, chunk boundaries, CRCs, required chunks, and dimensions. PDF validation checks container/xref markers and reads an uncompressed MediaBox when present. With `--export-checks`, artifact validation requires every reported format, matching final paths and hashes, actual/report PNG dimensions and numeric SVG canvas agreement, and actual/report PDF page boxes plus SVG aspect-ratio agreement when the box is readable. A compressed or indirect page box is reported unknown rather than invented. Neither format check proves a successful visual render, matching pixels, font embedding, scientific correctness, or publication compliance. Save honest partial outputs early and retain logs when export fails.
