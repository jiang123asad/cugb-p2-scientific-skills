# Source-bound graphical abstract method

This reference defines the working representation and review procedure. It contains no official-case facts.

## Evidence ledger and claim discipline

Use stable source records for actual files:

```json
{"source_id":"S1","path":"/input/actual.pdf","kind":"pdf","sha256":"ACTUAL_HASH"}
```

A source locator is `{"source_id":"S1","locator":"page 5, figure 3B, treated versus control"}`. Use heading/line ranges for text, sheet/row/column for tables, and named regions or coordinates for images. Record extraction/visual disagreements rather than choosing silently. Compute hashes from actual bytes; do not invent them.

Claims must preserve study scope. Correlation does not become causation; a proposed mechanism does not become an observed mechanism; an in-vitro or model-specific result does not become universal. Retain comparators, conditions, units, and qualifications necessary to avoid overstatement. Do not perform new calculations or infer missing significance. If a value is derived by a task-requested transformation, preserve inputs, formula, and uncertainty separately rather than presenting it as a raw source value.

## One-page panel-claim-evidence IR

The root contains `schema_version`, exact `case_id`, `canvas`, `sources`, `panels`, `reading_order`, `claims`, `evidence`, `visual_elements`, `data_mappings`, and `uncertainties`. It should also record one `takeaway`, one `visual_grammar`, exactly three `thumbnail_options` with one selection, `alt_text`, and `limitations`. IDs matching `[A-Za-z_][A-Za-z0-9_.-]*` are shared with SVG. These narrative fields make the editorial decision inspectable; they do not add another story to the four required roles.

### Takeaway, visual grammar, and thumbnails

```json
{"takeaway":{"text":"Treatment is higher than control under the stated conditions; values and units belong here only when sourced.","claim_ids":["CL1"],"source_locators":[{"source_id":"S1","locator":"page 5, figure 3B"}]},
 "visual_grammar":"intervention_comparator",
 "alt_text":"State the comparison, direction, values/units, and important uncertainty without relying on color.",
 "limitations":[{"text":"Retain the evidence-bounding limitation.","source_locators":[{"source_id":"S1","locator":"page 6, limitations"}]}]}
```

Allowed grammars are `intervention_comparator`, `mechanism`, `spatial_scan`, `parallel_patterns`, `single_result`, and evidenced `other`. Choose the grammar from the evidence, not from available icons. The takeaway links to result/conclusion claims and must not outrun their qualifiers. If the source lacks a comparator, effect direction, numerical value, or uncertainty, say so rather than filling the gap.

Record three `thumbnail_options`, each with `id`, `hierarchy`, `reason`, and `selected`. Exactly one is selected after comparing the candidates at equal thumbnail size. This is an editorial sketch step, not three deliverable abstracts. The selected design gives one result the strongest visual weight and keeps question/method/conclusion subordinate.

### Canvas and panels

```json
{"width":1200,"height":675,"unit":"px","page_count":1}
```

Use the task's actual dimensions instead. `page_count` must be 1. Each panel has `id`, `role` (`question`, `method`, `result`, `conclusion`, `context`, or `other`), `title`, unique positive integer `order`, and `source_locators`. At least one panel is required for each of question, method, result, and conclusion. `reading_order` lists every panel ID exactly once, starts with question, ends with conclusion, and orders method before result before conclusion.

### Claims and evidence

```json
{"id":"CL1","panel_id":"P_RESULT","kind":"result","text":"source-bounded core finding",
 "evidence_ids":["EV1"],"source_locators":[{"source_id":"S1","locator":"page 5, results paragraph 2"}]}
```

Evidence has `id`, `kind` (`text`, `table`, `figure`, `numeric`, or `image`), `source_locators`, and optionally `text`, `value`, `unit`, `conditions`, and `qualifier`. Every claim cites at least one evidence ID. A claim in a required-role panel must have the same `kind` as that panel role. Panel claims are the atomic review unit: wording, visual elements, and evidence should all resolve to these IDs.

### Schematic and quantitative visual elements

```json
{"id":"V1","panel_id":"P_RESULT","claim_ids":["CL1"],"encoding":"quantitative",
 "visual_channel":"length","legend_id":"LG1",
 "source_locators":[{"source_id":"S1","locator":"page 5, figure 3B"}]}
```

`encoding` is always explicit:

- **schematic:** topology, sequence, direction, containment, or spatial arrangement. It must not have a data mapping that implies measured magnitude. Arrows require evidence for the relationship and direction.
- **quantitative:** measured/source-provided magnitude encoded by length, area, color, angle, position, or another declared channel. It needs `legend_id` and at least one data mapping.

A quantitative mapping is:

```json
{"element_id":"V1","evidence_id":"EV1","channel":"length","scale":"linear",
 "domain":[0,2],"range":[0,120],"unit":"actual-unit","legend_label":"actual condition",
 "source_locators":[{"source_id":"S1","locator":"table 2, row 3, column 4"}]}
```

Use actual source values and units. `unitless` is valid only when genuinely unitless. `domain` and `range` may be numeric pairs or categorical arrays but must be explicit. The mapping evidence must support at least one claim attached to that visual. Use the same scale and legend semantics across comparable panels; do not encode a categorical condition with a continuous color scale unless justified by actual ordered data.

For each plotted condition/point, add an optional but preferred `id` to the mapping and a `values` array that binds source numbers to actual visual magnitudes:

```json
{"id":"DM1","element_id":"V1","evidence_id":"EV_TREATED","channel":"length",
 "scale":"linear","domain":[0,2],"range":[0,240],"unit":"actual-unit",
 "legend_label":"actual condition","source_locators":[{"source_id":"S1","locator":"table 2, treated and control rows"}],
 "values":[
  {"id":"DP_CONTROL","label":"Control","evidence_id":"EV_CONTROL","value":1,"encoded_value":120,
   "source_locators":[{"source_id":"S1","locator":"table 2, control row, value column"}]},
  {"id":"DP_TREATED","label":"Treatment","evidence_id":"EV_TREATED","value":2,"encoded_value":240,
   "source_locators":[{"source_id":"S1","locator":"table 2, treated row, value column"}]}
 ]}
```

`encoded_value` is the visual magnitude in the declared `range` coordinates (for example bar length in px), not a second scientific measurement. For a direct linear map, `encoded_value = range[0] + (value-domain[0]) * (range[1]-range[0]) / (domain[1]-domain[0])`. Each point's evidence must be linked to a claim on that visual; its unit and evidence value must match. The validator checks this arithmetic, domain inclusion, duplicate IDs, finite values, and source locators. If a task requests a transformation, record a `transform` with inputs/formula/uncertainty and review its geometry explicitly; the direct raw-value arithmetic check is then intentionally not applied.

Uncertainty records contain `id`, `element_ids`, `issue`, `impact`, `status` (`open`/`resolved`), and optional `resolution`. Include relevant source locators and never mark human confirmation that did not occur. Alt text and limitations do not replace visible uncertainty markers or a visible scope note when those are needed to prevent misreading.

## Reading and visual review

The validator checks collection structure, duplicate IDs, locators, panel coverage, one-page reading order, claim-evidence references, schematic/quantitative separation, mapping completeness, and units. It cannot determine whether a conclusion overstates a paper. Review that manually against the evidence.

On the rendered page, verify that a reader naturally encounters question, method, result, then conclusion; arrows and alignment reinforce rather than contradict this path. The core result should be findable without reading every label. Check that schematics are not mistaken for plots and that all quantitative channels have visible, accurate legends/scales/units. Check accessibility with non-color cues and grayscale inspection when requested.

## Source images, crop, and matched-size comparison

For every supplied source image, record its source ID, actual path/PDF page/printed figure, original pixel dimensions, embedded asset hash where available, displayed viewport, crop rectangle in original-image coordinates, and edits. Keep the original labels or make annotations separately editable. Embed image data rather than linking to an external file. Do not stretch with `preserveAspectRatio="none"`; a crop is a declared evidence operation, not a way to hide inconvenient labels or controls. In the optional scene helper, set `natural_width`, `natural_height`, and `crop:[x,y,width,height]`; it creates a nested SVG viewport, and the SVG validator rejects non-finite, nonpositive, or out-of-bounds crop metadata.

Compare the original and delivered source image side by side at identical displayed width/height and with the identical crop. Inspect direction arrows, control/intervention identity, labels, scale bars, and boundary clipping. A different crop or magnification must be logged. Retain the source image even when adding vector annotations; automatic vectorization is neither required nor evidence of editability.

## Source-preserving edits and versions

Never modify `/input`. Hash and copy supplied editable material; retain viewBox, metadata, groups, IDs, styles, text, and embedded resources except for requested changes. Do not rasterize or flatten. For raster/PDF-only material, distinguish observation from reconstruction and never claim to recover nonexistent layers.

Runtime `versions.json` records actual `version`, `parent`, `file`, `sha256`, and `source_case_id`. Runtime `change_log.json` records `element_id`, `operation`, `before`, `after`, `source_locators`, and `confirmation` (`not_required`/`required`). Do not invent timestamps, authors, approvals, or renderer versions.

## Export and final review

Use an actually available renderer on the final SVG. Confirm exact requested canvas/aspect ratio, real PNG pixel dimensions/DPI where applicable, real one-page PDF, fonts/embedding or disclosed fallback, editable SVG text/groups, no external dependencies, no clipping/overlap/tofu, and matching final-version hashes. Inspect both previews visually; container checks alone cannot establish fidelity. Compare any original image and placed image at matched size/crop. Record a concise alt description that communicates the takeaway, direction, values/units, and uncertainty without color-only references.

`export_checks.json` binds the exact final `svg_sha256` to each delivered preview's SHA-256, actual dimensions/page count, renderer name/version/command/exit status, and visual-review status. The optional `export_svg.py` helper uses an already installed PyMuPDF, renders PNG from the generated one-page PDF, stages outputs, and rolls back a partial commit. It marks visual review `pending`; the actual reviewer must update that record honestly. `validate_svg.py --export-checks` detects stale previews after a source edit. It still cannot prove semantic fidelity.

Initialize `result.json` before extraction/rendering and update it atomically. The optional `result_contract.py` guard accepts actual-field JSON, protects exact `case_id`, preserves unknown fields, verifies contract coverage, and leaves the last valid result untouched when parsing or validation fails. It supports common field-list, field-map, and JSON Schema object contracts; for any other encoding use the manual original contract flow. A failed export removes no editable source and must be represented by an honest partial/failed result with only existing artifact references.

If evidence, layout, fonts, or rendering cannot be completed, preserve the best honest partial source and logs, identify exact limitations in `result.json`, and never fill gaps with plausible scientific content or blank preview files.
