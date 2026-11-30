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

The root contains `schema_version`, exact `case_id`, `canvas`, `sources`, `panels`, `reading_order`, `claims`, `evidence`, `visual_elements`, `data_mappings`, and `uncertainties`. IDs matching `[A-Za-z_][A-Za-z0-9_.-]*` are shared with SVG.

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

Uncertainty records contain `id`, `element_ids`, `issue`, `impact`, `status` (`open`/`resolved`), and optional `resolution`. Include relevant source locators and never mark human confirmation that did not occur.

## Optional deterministic renderer and design QA

This is an optional fallback for simple, strictly validated IRs; manual composition remains the default. `scripts/render_ir.py` consumes the one-page IR and produces real SVG text/vector groups. Its bento layout places pre-result question/method panels in a narrow reading column, gives result panels the dominant central area, and places conclusion last. Every adjacent `reading_order` pair has a corresponding numbered reading arrow with endpoints on panel boundaries. Claims retain `claim-*` groups, visible evidence badges, and `data-evidence-ids`; visuals retain `visual-*` groups and claim/source attributes.

Schematics always carry a visible `SCHEMATIC` / `not to scale` label and cannot have quantitative mappings. Quantitative length, position, area, color, and angle encodings interpolate only the declared domain/range, display source evidence values/units, and have a unique `legend_id` with scale/domain/range semantics. Evidence values must be present, within numeric domains, and unit-consistent. Duplicate legend IDs and unsupported channels are errors rather than silent substitutes.

`scripts/design_qa.py` checks estimated final-size text legibility, collisions/clipping, one-page structure, reading order and connector endpoints, dominant result area (largest result exceeds each non-result by at least 15%), claim/evidence consistency, redundant non-color cues, schematic/quantitative separation, and visible legend/value/unit agreement. These are geometric/consistency heuristics, not scientific review or a font engine. The builder compares two in-memory builds, runs QA before export, and writes `design_qa.json` and `export_checks.json`.

Real exports use only actually imported CairoSVG or discovered Inkscape/`rsvg-convert`. `--export png` and `--export pdf` request formats; `--png-width`/`--png-height` set exact raster dimensions. Missing/failed renderers produce an honest partial status and no dummy files. The runtime retains responsibility for early and atomic `result.json` updates under the exact original output contract. `scripts/test_renderer.py` runs synthetic success, determinism, malformed reading order, schematic/data confusion, legibility/unit failure, and export-discovery tests in temporary directories.

## Reading and visual review

The validator checks collection structure, duplicate IDs, locators, panel coverage, one-page reading order, claim-evidence references, schematic/quantitative separation, mapping completeness, and units. It cannot determine whether a conclusion overstates a paper. Review that manually against the evidence.

On the rendered page, verify that a reader naturally encounters question, method, result, then conclusion; arrows and alignment reinforce rather than contradict this path. The core result should be findable without reading every label. Check that schematics are not mistaken for plots and that all quantitative channels have visible, accurate legends/scales/units. Check accessibility with non-color cues and grayscale inspection when requested.

## Source-preserving edits and versions

Never modify `/input`. Hash and copy supplied editable material; retain viewBox, metadata, groups, IDs, styles, text, and embedded resources except for requested changes. Do not rasterize or flatten. For raster/PDF-only material, distinguish observation from reconstruction and never claim to recover nonexistent layers.

Runtime `versions.json` records actual `version`, `parent`, `file`, `sha256`, and `source_case_id`. Runtime `change_log.json` records `element_id`, `operation`, `before`, `after`, `source_locators`, and `confirmation` (`not_required`/`required`). Do not invent timestamps, authors, approvals, or renderer versions.

## Export and final review

Use an actually available renderer on the final SVG. Confirm exact requested canvas/aspect ratio, real PNG pixel dimensions/DPI where applicable, real one-page PDF, fonts/embedding or disclosed fallback, editable SVG text/groups, no external dependencies, no clipping/overlap/tofu, and matching final-version hashes. Inspect both previews visually; container checks alone cannot establish fidelity.

If evidence, layout, fonts, or rendering cannot be completed, preserve the best honest partial source and logs, identify exact limitations in `result.json`, and never fill gaps with plausible scientific content or blank preview files.
