---
name: 04-apparatus-technical-routes
description: >-
  Build or edit source-traceable experimental apparatus diagrams, numbered process flows, material/energy/information routes, and technical roadmaps as layered editable SVG with rendered previews. Trigger for apparatus_and_technical_route workorders, equipment-port-hookups, step sequences, split/merge/recycle flows, or source-preserving revisions of these figures. Do not trigger for numerical fitting, statistical analysis, judging whether an experiment is scientifically sound, manuscript/journal formatting, purely decorative graphics, or graphical abstracts whose primary structure is question-method-result-conclusion.
---

# Apparatus and technical routes

Create the requested figure from the case materials, not from domain expectations. The scientific graph is the product; layout is a view of that graph. Read [references/method.md](references/method.md) before drawing. The synthetic example is an interface illustration only, never case evidence.

## Quick start

1. Read `/input/task.md`, `/input/case.json`, every supplied source, and `environment/resources.yaml`.
2. Write `/app/output/result.json` with the exact `case_id` and full contract before extraction; build the IR.
3. Validate the IR, compose the layered editable SVG (optionally reusing the symbol library), then validate IR↔SVG.
4. Render real PNG/PDF, inspect them, and run the advisory layout audit.
5. Audit the result contract and finalize status, uncertainty and version records honestly.

## Runtime contract

1. Create `/app/work` and `/app/output`. Read `/input/task.md`, `/input/case.json`, every actual supplied PDF, text file, table, image, and editable artifact, and `environment/resources.yaml`. Inventory all of `/input`; inspect content rather than trusting filenames or domain labels. For PDFs, inspect relevant text, figures, captions, and tables; for tables, inspect actual cells and units; for images, inspect visible features. Record unreadable or unsupported items explicitly.
2. Copy the exact `case_id` from `case.json`. Preserve the complete original `output_contract` without renaming, dropping, or retyping fields. Save its verbatim snapshot in `/app/work/output_contract.snapshot.json`.
3. **Before extraction or rendering, write `/app/output/result.json`.** It must contain the exact `case_id`, every field required by the original output contract in its original shape, an honest `partial` status (or the contract's equivalent), actual output paths known so far, and limitations/uncertainty in the designated fields. If the contract is JSON Schema, instantiate all required properties with the correct container/scalar types and retain unknown future fields rather than filtering them. Do not wrap the result in a new schema. Update this file atomically whenever an artifact, validation result, or limitation changes.
4. Use `/app/work` for extracted text, page renders, drafts, renderer logs, and temporary manifests. Put final editable sources, real previews, IR, mappings, provenance, versions/change records, and export checks in `/app/output`. Never write fabricated preview bytes or claim an unavailable tool ran.
5. Budget is **900 seconds and 64 model calls**. At the first checkpoint (inventory plus initial result, target <=120 seconds/8 calls), save the source inventory and draft IR. At the second checkpoint (target <=600 seconds/44 calls), save a validated SVG and whatever real exports/checks are available. If time is short, finish evidence/audit records and an honest partial result rather than adding visual detail.

Resolve the actual installed Skill directory from this document's location; do not assume a fixed mount path. Run the commands below from the installed Skill root, or prefix relative paths with `$SKILL_DIR`:

```bash
SKILL_DIR="$(python -c 'from pathlib import Path; print(Path("SKILL.md").resolve().parent)')"
test -f "$SKILL_DIR/SKILL.md" || { echo "SKILL_DIR is not the installed Skill root" >&2; exit 2; }
```

## Method

### 1. Establish the evidence ledger

Assign stable source IDs to actual paths. For every scientific element, record a locator that another reviewer can revisit: PDF page plus figure/table/paragraph; text line/heading; table sheet, row, and column; or image region. Distinguish direct observations from unresolved interpretation. A plausible component, port, connection, value, direction, or conclusion without evidence stays out of the asserted drawing and is listed as uncertain/missing.

Extract the task's canvas, export formats, pixel size or physical dimensions, resolution, color, font, and edit constraints verbatim. Resolve conflicting instructions explicitly instead of silently choosing one.

### 2. Build and validate the IR before layout

First inventory **physical setup** separately from **operating workflow**. In the setup, classify each evidenced object as `instrument`, `sample`, `environment`, `control`, `junction`, or `other`; in the workflow, use `process`, `route_stage`, `decision`, `failure`, or `terminator`. Record `subsystem` when routes cross subsystem boundaries. Do not force workflow stages to have physical ports.

Create `/app/work/ir.json` using the entity-port-connection-step-flow model specified in the method reference:

- **Entities** are evidenced apparatus units, junctions, samples, environments, controls, or route stages. Physical ports have stable IDs, labels, direction, cardinality, and `position:[x,y]` in final SVG viewBox coordinates.
- **Connections** are physical/logical endpoint pairs between named source/target ports. Set `crosses_subsystem:true` when the endpoint subsystems differ. A geometric crossing without a shared declared port is **not** a junction.
- **Flows** separately assert direction and medium. Use `channel` (`bulk`, `pressure`, `signal`, `beam`, `mechanical`, `temporal`, `other`) and an exact visible `label`; retain `condition` where applicable. Pressure/signal/beam/temporal channels do not by themselves assert bulk transport. Multiple evidenced flows may share one connection for counterflow or distinct media.
- **Steps** carry source-aligned or explicitly generated numbering and dependencies. Use `kind` for operation/decision/branch/merge/terminal/failure, exact `condition` text for decisions, and `on_failure` step IDs for failure routes; do not disguise a failure/retry route as an ordered `depends_on` edge.
- Every entity, port, connection, flow, step, and visual/data mapping has per-element source locators. Quantities retain value, unit, and evidence; visual channels are mapped rather than implied by decoration.

Run:

```bash
python "$SKILL_DIR/scripts/validate_ir.py" /app/work/ir.json --strict
```

Treat every error as a drawing blocker. Resolve it from evidence or record an honest partial result; never silence a topology error by deleting the element.

### 3. Lay out a real editable source

Generate SVG with a declared `viewBox` and requested canvas. Keep text as `<text>`/`<tspan>`, not outlined glyphs or a raster screenshot. Use stable IDs and named groups: `layer-entities`, `layer-connections`, `layer-steps`, `layer-labels`, and, when needed, `layer-legend`. Each IR object has a corresponding `entity-*`, `connection-*`, `flow-*`, or `step-*` group in its designated layer with `data-source-ids` and exact visible IR labels. Nest every `port-PORT_ID` group inside its owning entity, give it `data-source-ids` plus `data-anchor-x`/`data-anchor-y` (or a circle/rect/ellipse anchor), and place the anchor on the body boundary at the IR `position`. Mark cross-subsystem connection groups with `data-crosses-subsystem="true"`. Keep arrowheads, line styles, colors, and legends consistent with the IR.

Optional structural glyphs: [assets/symbols.svg](assets/symbols.svg) provides neutral unit, pump, vessel, valve, junction, flow, recycle, step-badge and port symbols; usage and styling rules are in [references/symbol-library.md](references/symbol-library.md). Reference them with `<use href="#sym-…">` and inline only the used definitions so the delivered SVG stays self-contained:

```bash
python "$SKILL_DIR/scripts/inline_symbols.py" \
  --svg /app/output/figure.svg --library "$SKILL_DIR/assets/symbols.svg" \
  --output /app/output/figure.svg
```

The library supplies equipment/route grammar only; source evidence and task styling override its defaults. Never leave an external library reference in the delivered SVG.

For an edit task, copy the supplied source to `/app/work` and edit that copy. Preserve original IDs, groups, embedded assets, styles, and unaffected geometry; place revisions in named groups and log before/after values. Do not flatten a source, replace it with a screenshot, or redraw unaffected content unnecessarily. A raster-only original cannot be represented as a genuinely layered source: provide only evidence-backed vector additions and disclose the limitation.

For targeted native SVG edits, list leaf objects and apply an expected-old-value plan to a fresh revision. Every operation selects one leaf by ID or numeric child path, names `field`, exact `expected`, `value`, evidence and reason. Any mismatch aborts the whole edit before output replacement; never update the supplied source in place:

```bash
python "$SKILL_DIR/scripts/edit_svg.py" /app/work/source.svg --list > /app/work/svg-objects.json
python "$SKILL_DIR/scripts/edit_svg.py" /app/work/source.svg /app/work/edit-plan.json \
  /app/output/figure.svg --change-log /app/output/change_log.json
```

Reopen the revised SVG and actual preview; check requested changes, neighboring labels/ports/arrows, and CSS precedence. The editor performs no automatic layout.

Use a deterministic left-to-right or task-specified main sequence, explicit junctions for split/merge, and visibly closed recycle paths. Route each connector exactly to its declared port anchors, with source-bound explicit waypoints for cross-subsystem routes; never pass through an unrelated entity. Each directed flow path runs from `from` to `to` and has exactly one local `marker-end` arrowhead (not `marker-start`); use `orient="auto"`/`auto-start-reverse` or a numeric angle matching the final segment. Do not infer a missing pipe merely to make the layout neat.

### 4. Render and inspect actual exports

Use only renderers listed or actually available through `environment/resources.yaml`; do not install dependencies. Produce real PNG and PDF renders from the final SVG when requested. Match the task's canvas, aspect ratio, pixel dimensions/DPI, color settings, and filenames. Open and visually inspect the rendered PNG and rendered PDF pages for clipping, overlap, font substitution/tofu, arrowheads, line direction, legends, labels, and source-edit fidelity. Basic file signatures are not visual inspection.

Record actual renderer command/version, return status, dimensions, fonts/fallbacks, color observations, hashes, and remaining defects in `export_checks.json`. Bind the manifest to the final source with `svg`, `svg_sha256`, and an `exports` array; each export records relative `path`, `format`, `sha256`, the same `source_sha256`, actual `renderer` `{name,version,command,returncode}`, optional PNG `pixel_size`, and `visual_readback` `{status,notes}`. Then run:

```bash
python "$SKILL_DIR/scripts/verify_exports.py" /app/output/export_checks.json --require-visual
```

This detects stale exports after a source edit; it does not turn an unexamined container into visual inspection. If a renderer is absent or fails, preserve the SVG and logs, omit the nonexistent preview, and mark `partial`/`failed` honestly.

### 5. Validate, version, and deliver

```bash
python "$SKILL_DIR/scripts/validate_svg.py" \
  /app/output/figure.svg --ir /app/work/ir.json \
  --png /app/output/figure.png --pdf /app/output/figure.pdf \
  --expect-width "$REQUESTED_WIDTH" --expect-height "$REQUESTED_HEIGHT"
```

```bash
# Advisory semantic-layout audit: connection/flow endpoints, directions, step numbers.
python "$SKILL_DIR/scripts/audit_layout.py" --svg /app/output/figure.svg \
  --ir /app/work/ir.json --report /app/output/layout_audit.json
```

```bash
# Final contract audit: exact case_id, contract fields/types, requested artifacts.
python "$SKILL_DIR/scripts/check_result.py" --case /input/case.json \
  --result /app/output/result.json --artifact-dir /app/output \
  --require figure.svg
```

For incremental result updates, merge a top-level JSON patch only after the same contract/artifact audit. An invalid patch leaves the prior result unchanged; `--initialize` is only for the first honest partial result:

```bash
python "$SKILL_DIR/scripts/update_result.py" --case /input/case.json \
  --result /app/output/result.json --patch /app/work/final-fields.json \
  --artifact-dir /app/output --require figure.svg \
  --contract-snapshot /app/work/output_contract.snapshot.json
```

The layout audit is advisory: errors flag missing/off-boundary/mismatched named ports, detached connections, reversed flows, missing/misoriented arrow markers, routes through unrelated entities, and omitted decision conditions; warnings cover unverifiable geometry, nonjunction crossings and step/failure-label visibility. Its report includes forward and reverse readback of every flow channel. Fix errors or record why the composition intentionally differs; `--strict` makes warnings fail. It does not certify apparatus correctness.

Add one `--require` per artifact the task actually requests (for example a requested `figure.png`/`figure.pdf`, the IR when the contract requests it, or an edited source). A nonzero exit means fix the named result/artifact or keep the correct partial status; this audit does not certify apparatus correctness.

Set `REQUESTED_WIDTH` and `REQUESTED_HEIGHT` to the exact literal values parsed from `task.md` (for example `1200` or `180mm`); never substitute defaults. Omit preview arguments for previews that were not requested or could not be rendered; document that omission. Use `--png-size WIDTHxHEIGHT` when pixel dimensions are specified. Add `--require-group ID` for task-specific layers. The validator returns nonzero on malformed XML/IR references, duplicate IDs, missing layers or source IDs, absent editable text, invalid canvas expectations, external dependencies, or invalid PNG/PDF containers. It does **not** prove scientific correctness or visual fidelity.

Deliver at least the applicable contract outputs: final `figure.svg`, real `figure.png`/`figure.pdf`, `ir.json`, `data_visual_map.json` (or the equivalent IR section), `source_map.json`, `versions.json`, `change_log.json`, `export_checks.json`, an advisory `layout_audit.json`, a passing `check_result.py` contract audit, and updated `result.json`. Include source/case identifiers, artifact hashes, parent version, per-element edits, uncertainty, and human-confirmation needs. Ensure `result.json` points only to existing final artifacts and retains every original contract field.

## Rubric gate and case router

Read [references/composition-patterns.md](references/composition-patterns.md) before composing the apparatus or route.

Route the case: **create** → evidence ledger/IR → manual editable SVG composition → real exports; **edit** → edit a copy of the supplied source, preserve IDs, groups and unaffected geometry, and log targeted changes; **repair** → inspect the existing figure, fix the smallest evidence-supported defect first, and never redraw unaffected content. A case may combine routes.

Before finalizing, check each public dimension against actual artifacts:

- **Actual effect (40):** requested figure/files exist; equipment, ports, connections, flow directions, step order/numbering, splits, merges, recycles and data mappings agree with the source; all required components and export formats are present; connection/flow/step/source records are independently reviewable.
- **Use gain (25):** the entity-port-connection-flow IR, composition patterns, validators and targeted edits reduce redraws and re-exports; record actual commands and hashes; do not claim an unmeasured baseline or score.
- **Innovation (15):** separate connection/flow semantics, port-aware routing, split/merge/recycle preservation, evidence-locator auditing and geometry-constraint auditing are the differentiators; demonstrate them in artifacts.
- **Reliability (10):** missing or ambiguous port/direction/numbering, conflicting input and renderer failure each have an explicit outcome; never invent a pipe, stage, or flow to complete a drawing.
- **Ecosystem (10):** reusable composition patterns, a neutral symbol library, validator/audit CLIs, clearly labeled synthetic input/output examples, negative tests, dependencies and limits are included.

A technically valid SVG with a wrong apparatus topology is not complete.

## Failure handling and limits

- **Missing material:** state exactly what is absent; do not draw the unsupported item as fact.
- **Ambiguous port, direction, numbering, or conflict:** retain alternatives in uncertainty records, use a clearly marked unresolved annotation only if the task permits, and request human confirmation in the result.
- **Invalid topology:** stop final export until fixed; a partial IR and result are preferable to a plausible false diagram.
- **Text/canvas overflow:** revise layout within requested dimensions; never shrink labels to illegibility or crop content silently.
- **Missing font/renderer:** disclose substitutions or export failure; never claim embedded fonts or a successful render without checking.
- **No evidence for a scientific judgment:** this Skill expresses the supplied method; it does not validate the experiment's scientific merit.

## Clearly labeled synthetic minimal example

[examples/synthetic_minimal.json](examples/synthetic_minimal.json) and [examples/synthetic_minimal.svg](examples/synthetic_minimal.svg) are **SYNTHETIC MINIMAL EXAMPLES — NOT AN OFFICIAL CASE OR RESULT**. They show one fictional pump-to-vessel connection, one directed flow, one generated step, locators, a channel mapping, and the corresponding layered editable SVG. Adapt the schema and visual grammar, not the invented content, after reading real case files.

```bash
python "$SKILL_DIR/scripts/validate_ir.py" \
  "$SKILL_DIR/examples/synthetic_minimal.json" --strict
python "$SKILL_DIR/scripts/validate_svg.py" \
  "$SKILL_DIR/examples/synthetic_minimal.svg" \
  --ir "$SKILL_DIR/examples/synthetic_minimal.json" \
  --expect-width 1000 --expect-height 640
python "$SKILL_DIR/scripts/audit_layout.py" \
  --svg "$SKILL_DIR/examples/synthetic_minimal.svg" \
  --ir "$SKILL_DIR/examples/synthetic_minimal.json"
python -m unittest discover -s "$SKILL_DIR/tests" -v
```

Both validator commands return 0 for the bundled synthetic pair and the layout audit reports no errors; the unittest suite adds negative mutations (orphan flow reference, missing layer/source IDs, detached or off-boundary ports, reversed/missing markers, routes through unrelated units, pressure-as-bulk semantics, stale exports), plus native-edit expected-old-value and result/export rollback tests.
