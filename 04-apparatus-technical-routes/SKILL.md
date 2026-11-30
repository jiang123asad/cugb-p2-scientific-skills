---
name: 04-apparatus-technical-routes
description: >-
  Build or edit source-traceable experimental apparatus diagrams, numbered process flows, material/energy/information routes, and technical roadmaps as layered editable SVG with rendered previews. Trigger for apparatus_and_technical_route workorders, equipment-port-hookups, step sequences, split/merge/recycle flows, or source-preserving revisions of these figures. Do not trigger for numerical fitting, statistical analysis, judging whether an experiment is scientifically sound, manuscript/journal formatting, purely decorative graphics, or graphical abstracts whose primary structure is question-method-result-conclusion.
---

# Apparatus and technical routes

Create the requested figure from the case materials, not from domain expectations. The scientific graph is the product; layout is a view of that graph. Read [references/method.md](references/method.md) before drawing. The synthetic example is an interface illustration only, never case evidence.

## Runtime contract

1. Create `/app/work` and `/app/output`. Read `/input/task.md`, `/input/case.json`, every actual supplied PDF, text file, table, image, and editable artifact, and `environment/resources.yaml`. Inventory all of `/input`; inspect content rather than trusting filenames or domain labels. For PDFs, inspect relevant text, figures, captions, and tables; for tables, inspect actual cells and units; for images, inspect visible features. Record unreadable or unsupported items explicitly.
2. Copy the exact `case_id` from `case.json`. Preserve the complete original `output_contract` without renaming, dropping, or retyping fields. Save its verbatim snapshot in `/app/work/output_contract.snapshot.json`.
3. **Before extraction or rendering, write `/app/output/result.json`.** It must contain the exact `case_id`, every field required by the original output contract in its original shape, an honest `partial` status (or the contract's equivalent), actual output paths known so far, and limitations/uncertainty in the designated fields. If the contract is JSON Schema, instantiate all required properties with the correct container/scalar types and retain unknown future fields rather than filtering them. Do not wrap the result in a new schema. Update this file atomically whenever an artifact, validation result, or limitation changes.
4. Use `/app/work` for extracted text, page renders, drafts, renderer logs, and temporary manifests. Put final editable sources, real previews, IR, mappings, provenance, versions/change records, and export checks in `/app/output`. Never write fabricated preview bytes or claim an unavailable tool ran.

## Method

Resolve the actual installed Skill root (or run from it); never assume a fixed challenge mount:

```bash
export SKILL_DIR="$(python -c 'import os; print(os.path.realpath(os.environ.get("SKILL_DIR", os.getcwd())))')"
test -f "$SKILL_DIR/SKILL.md" || { echo "SKILL_DIR is not the installed Skill root" >&2; exit 2; }
```

### 1. Establish the evidence ledger

Assign stable source IDs to actual paths. For every scientific element, record a locator that another reviewer can revisit: PDF page plus figure/table/paragraph; text line/heading; table sheet, row, and column; or image region. Distinguish direct observations from unresolved interpretation. A plausible component, port, connection, value, direction, or conclusion without evidence stays out of the asserted drawing and is listed as uncertain/missing.

Extract the task's canvas, export formats, pixel size or physical dimensions, resolution, color, font, and edit constraints verbatim. Resolve conflicting instructions explicitly instead of silently choosing one.

### 2. Build and validate the IR before layout

Create `/app/work/ir.json` using the entity-port-connection-step-flow model specified in the method reference:

- **Entities** are evidenced apparatus units, junctions, or route stages; ports belong to entities and declare direction and cardinality.
- **Connections** are physical/logical endpoint pairs. **Flows** separately assert direction and medium, allowing recycle and counterflows without rewriting the connection.
- **Steps** carry source-aligned or explicitly generated numbering and dependencies. Split/merge behavior and recycle edges must be explicit.
- Every entity, port, connection, flow, step, and visual/data mapping has per-element source locators. Quantities retain value, unit, and evidence; visual channels are mapped rather than implied by decoration.

Run:

```bash
python "$SKILL_DIR/scripts/validate_ir.py" /app/work/ir.json --strict
```

Treat every error as a drawing blocker. Resolve it from evidence or record an honest partial result; never silence a topology error by deleting the element.

### 3. Lay out or edit the real editable source

Generate SVG with a declared `viewBox` and requested canvas. This manual path is the default: mechanism and route figures require case-specific layout judgment, not a generic automatic grid. The optional deterministic helper `python "$SKILL_DIR/scripts/render_ir.py" /app/work/ir.json --output-dir /app/output --basename figure` is a fallback for a simple, strictly validated IR; do not ship an automatic layout that is rigid, crowded, or misleading. Keep text as `<text>`/`<tspan>`, not outlined glyphs or a raster screenshot. Use stable IDs and named groups: `layer-entities`, `layer-connections`, `layer-steps`, `layer-labels`, and, when needed, `layer-legend`. Each IR object has a corresponding `entity-*`, `connection-*`, `flow-*`, or `step-*` group with `data-source-ids`. Keep arrowheads, line styles, colors, and legends consistent with the IR.

For an edit task, copy the supplied source to `/app/work` and edit that copy. Preserve original IDs, groups, embedded assets, styles, and unaffected geometry; place revisions in named groups and log before/after values. Do not flatten a source, replace it with a screenshot, or redraw unaffected content unnecessarily. A raster-only original cannot be represented as a genuinely layered source: provide only evidence-backed vector additions and disclose the limitation.

Use a deterministic left-to-right or task-specified main sequence, explicit junctions for split/merge, and visibly closed recycle paths. Route connectors to their declared ports. Do not infer a missing pipe merely to make the layout neat.

### 4. Render and inspect actual exports

Use only renderers listed or actually available through `environment/resources.yaml`; do not install dependencies. Produce real PNG and PDF renders from the final SVG when requested. Match the task's canvas, aspect ratio, pixel dimensions/DPI, color settings, and filenames. Open and visually inspect the rendered PNG and rendered PDF pages for clipping, overlap, font substitution/tofu, arrowheads, line direction, legends, labels, and source-edit fidelity. Basic file signatures are not visual inspection.

Record actual renderer command/version, return status, dimensions, fonts/fallbacks, color observations, hashes, and remaining defects in `export_checks.json`. If a renderer is absent or fails, preserve the SVG and logs, omit the nonexistent preview, and mark `partial`/`failed` honestly.

### 5. Validate, version, and deliver

```bash
python "$SKILL_DIR/scripts/validate_svg.py" \
  /app/output/figure.svg --ir /app/work/ir.json \
  --png /app/output/figure.png --pdf /app/output/figure.pdf \
  --expect-width "$REQUESTED_WIDTH" --expect-height "$REQUESTED_HEIGHT"
```

Set `REQUESTED_WIDTH` and `REQUESTED_HEIGHT` to the exact literal values parsed from `task.md` (for example `1200` or `180mm`); never substitute defaults. Omit preview arguments for previews that were not requested or could not be rendered; document that omission. Use `--png-size WIDTHxHEIGHT` when pixel dimensions are specified. Add `--require-group ID` for task-specific layers. The validator returns nonzero on malformed XML/IR references, duplicate IDs, missing layers or source IDs, absent editable text, invalid canvas expectations, external dependencies, or invalid PNG/PDF containers. It does **not** prove scientific correctness or visual fidelity.

Deliver at least the applicable contract outputs: final `figure.svg`, real `figure.png`/`figure.pdf`, `ir.json`, `data_visual_map.json` (or the equivalent IR section), `source_map.json`, `versions.json`, `change_log.json`, `export_checks.json`, and updated `result.json`. Include source/case identifiers, artifact hashes, parent version, per-element edits, uncertainty, and human-confirmation needs. Ensure `result.json` points only to existing final artifacts and retains every original contract field.

## Rubric gate and case router

Read [references/composition-patterns.md](references/composition-patterns.md) before laying out the apparatus or route.

Route the case: **create** → evidence/IR → manual composition (optional deterministic fallback for simple IRs) → exports; **edit** → preserve ports, IDs, groups and unaffected geometry, change only requested elements; **repair** → audit the existing figure, then fix the smallest supported defect set.

Before finalizing, check the public dimensions:

- **Actual effect (40):** the requested apparatus/route exists as a usable figure; equipment names/counts, ports, connections, flow directions, step order and values agree with the source; the six elements (entities, spatial relation, data encoding, labels/legend, editable source, export) are covered; the source→element→render record is reviewable.
- **Use gain (25):** an explicit entity-port-flow IR, composition recipes and deterministic checks reduce redraws; record real commands/hashes; do not claim an unmeasured baseline gain.
- **Innovation (15):** separation of physical connections from directed flows, port-bound routing, and split/merge/recycle validation are the differentiators.
- **Reliability (10):** ambiguous ports/directions, missing media, overflow and export failure are handled honestly without inventing a pipe or stage.
- **Ecosystem (10):** reusable patterns, validators, synthetic example, dependencies and limits are present.

## Failure handling and limits

- **Missing material:** state exactly what is absent; do not draw the unsupported item as fact.
- **Ambiguous port, direction, numbering, or conflict:** retain alternatives in uncertainty records, use a clearly marked unresolved annotation only if the task permits, and request human confirmation in the result.
- **Invalid topology:** stop final export until fixed; a partial IR and result are preferable to a plausible false diagram.
- **Text/canvas overflow:** revise layout within requested dimensions; never shrink labels to illegibility or crop content silently.
- **Missing font/renderer:** disclose substitutions or export failure; never claim embedded fonts or a successful render without checking.
- **No evidence for a scientific judgment:** this Skill expresses the supplied method; it does not validate the experiment's scientific merit.

## Clearly labeled synthetic minimal example

[examples/synthetic_minimal.json](examples/synthetic_minimal.json) is a **SYNTHETIC MINIMAL EXAMPLE — NOT AN OFFICIAL CASE OR RESULT**. It shows one pump-to-vessel connection, one directed flow, one step, locators, and a channel mapping. Adapt the schema, not its scientific content, after reading real case files.
