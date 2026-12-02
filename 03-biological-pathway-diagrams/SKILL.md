---
name: 03-biological-pathway-diagrams
description: >-
  Create or source-preservingly edit evidence-bound biological mechanism and pathway diagrams with disambiguated genes, proteins, families, complexes and species; explicit compartments, membranes and receptors; directed activation, inhibition, binding, modification and transport; branches and feedback; legend-data mappings; layered editable SVG; real PNG/PDF exports; and source/coverage/contract/export audits. Trigger for biological_mechanism_pathway workorders, mechanism/pathway figure generation, or revisions of such figures. Do not trigger for statistical analysis or numerical fitting, experimental design or causal validation, manuscript writing/journal formatting, graphical abstracts whose main structure is question-method-result-conclusion, apparatus wiring, or decorative biological art without source-bound mechanism claims.
---

# Biological mechanism and pathway diagrams

Treat the figure as a set of reviewable biological statements, not as a collection of attractive icons. The evidence-bound intermediate representation (IR) is the scientific source of truth; SVG is an editable view of it. Read [references/method.md](references/method.md) before extraction or drawing. For a new figure, apply [references/visual-rules.md](references/visual-rules.md) during layout; for an edit, preserve the source visual system. Use [references/rubric-evidence.md](references/rubric-evidence.md) only to assemble actual delivery evidence, never as a self-assigned score. Use only actual case materials as evidence. The synthetic example is an interface illustration, never biological evidence or an official case result.

## Runtime contract and invocation

1. Create `/app/work` and `/app/output`. Inventory all of `/input`; read `/input/task.md`, `/input/case.json`, and `environment/resources.yaml` first. Do not trust filenames, domain labels, memory, or a pre-extracted answer layer.
2. Copy `case_id` exactly from `case.json`. Snapshot the complete, unmodified `output_contract` at `/app/work/output_contract.snapshot.json`.
3. **Before detailed scientific extraction, layout, or rendering, save `/app/output/result.json`.** Copy the exact `case_id`; instantiate every original `output_contract` field in its original shape, including required fields and schema types; use an honest `partial` status (or a valid contract equivalent); and record current limitations and uncertainty in designated fields. Do not rename, drop, retype, or wrap contract fields. If it is JSON Schema, preserve unknown/future properties, instantiate all required properties with valid container/scalar types, and add audit properties only where `additionalProperties` permits; otherwise use contract-designated fields and sidecar files. Write a sibling temporary file and atomically replace `result.json` whenever status, artifacts, checks, or limitations change. Use the standard-library initializer:

   ```bash
   python /skills/weekly-skill/scripts/result_bootstrap.py \
     --case /input/case.json --output /app/output/result.json
   ```

   If the helper reports an ambiguous/strict contract, inspect and reconcile the actual schema manually; never bypass the mismatch. Use `--merge` only to preserve an existing truthful result while filling missing fields.
4. Read every supplied primary biological source, PDF, table/data file, image, and editable figure. Inspect actual PDF text, figures, captions and tables; actual table cells and units; visible image content; and source SVG structure. Record unreadable/unsupported inputs. Put extracted text, page renders, drafts, logs, and temporary manifests in `/app/work`. Put final IR, editable SVG, actual exports, mappings, provenance, version/change records, export checks, and `result.json` in `/app/output`. Never use dummy preview bytes, nonexistent paths, invented software state, or prepared answers.

No package installation is needed or permitted for this Skill. Its validators, result initializer and delivery auditor use Python 3 standard library only. Use PDF/image/table readers and SVG-to-PNG/PDF renderers only when actually available in `environment/resources.yaml`; record the real command and version. If no renderer is available, retain the editable source and report the missing export honestly.

## Method

### 1. Establish source and identity ledgers

Assign stable source IDs to actual input paths and versions. Each entity, localization, edge, transport endpoint, modification, data value, and visual mapping needs a revisit-able locator: PDF page plus figure/table/section/paragraph, text heading/lines, table sheet/row/column, or image region/coordinates. Keep direct statements separate from interpretation and unresolved alternatives.

Before drawing, create `/app/work/mechanism_ledger.json` with one row per source-backed entity, interaction, location, modification, transport endpoint, branch, feedback loop, legend item and requested export. Each row records a stable ledger ID, exact source ID/locator, source wording or table cell, intended IR object, requested status, and any ambiguity. Include required-but-unresolved rows with an open uncertainty; do not silently omit them. After IR construction, reconcile every asserted ledger row to an IR ID and every IR object back to a ledger row. This ledger is the coverage checklist for the final SVG, not a license to add unsupported content.

For every biological entity, preserve display label, kind, preferred name, aliases/old names, identifiers when evidenced, and species with evidence. Distinguish **gene, transcript, protein, protein family, protein complex, receptor, other molecule, cell type, compartment, and membrane**. Do not infer identity from capitalization, italics, a similar label, or general knowledge. Do not turn a family into one member, a complex into one subunit, a gene into its protein, or a species-specific result into a universal claim. If an external nomenclature authority is explicitly allowed by the task, record the actual consulted record; otherwise leave ambiguity open rather than filling it from memory.

Extract requested canvas, dimensions, DPI, formats, fonts, colors, filenames, and edit constraints verbatim. Preserve conflicts as uncertainty; never silently select a convenient requirement.

### 2. Build and validate the biological IR

Create `/app/work/ir.json` using [references/method.md](references/method.md):

- `entities`, `locations`, and `edges` carry per-element evidence locators. Locations distinguish containment, membrane association, and integral membrane placement. A receptor must have an evidenced location; draw a transmembrane receptor only when `integral_membrane` is supported.
- Edge `kind` distinguishes `activation`, `inhibition`, `binding`, `modification`, `transport`, `conversion`, `recruitment`, and `complex_formation`. `source`, `target`, `directed`, and `direction` define topology. Modification names its evidenced type and optional known site. Transport records evidenced `from_location` and `to_location`; the source-to-target route must agree with them.
- `topology.branches` and `topology.feedback_loops` retain parallel paths and closed directed cycles. Never delete a feedback edge merely to make layout acyclic. Declare feedback sign only when supported; otherwise use `undetermined` and uncertainty as appropriate.
- `visual_mappings` joins targets, actual data values and units, scale/domain/range, and legend items. Color, marker, dash, width, shape, and size are semantics, not decoration. Include non-color cues for activation/inhibition and other critical distinctions. Do not invent concentrations, expression values, significance, confidence, times, units, scales, or evidence strength.

Run:

```bash
python /skills/weekly-skill/scripts/validate_ir.py /app/work/ir.json --strict
```

Any nonzero exit blocks final asserted export. Resolve errors from actual evidence or preserve an honest partial IR/result. Do not bypass an error by deleting an unsupported scientific statement while leaving it in the drawing. After the IR passes, save the final IR and `source_map.json` in `/app/output`; the source map must connect every entity, location, edge, mapping, branch and feedback loop to its ledger/source locators. Reconcile required-but-unresolved ledger rows explicitly instead of counting only successfully drawn objects.

### 3. Lay out a layered editable SVG

Honor the requested canvas and reading direction. Place compartments as labeled containers and membranes as explicit boundaries; position receptor and membrane domains only as evidenced. Route source-to-target activation with an arrow, inhibition with a bar terminal, binding without an invented direction, modification with a type label, and transport across the declared locations. Keep branches visibly separate and feedback paths visibly closed. Avoid crossings that reverse apparent direction or suggest unsupported interactions.

For new figures, follow the concrete spacing, shape, terminal, typography, branch/feedback and legend rules in [references/visual-rules.md](references/visual-rules.md). Use a left-to-right main path when no compartment hierarchy is needed; for an evidenced receptor–cytosol–nucleus cascade, prefer a top-to-bottom spatial hierarchy with the membrane as a horizontal boundary. Measure labels with the actual renderer, reserve legend space, and do not place nodes before choosing the main reading axis. Do not use generic auto-layout as a substitute for this biological layout or for rendered inspection.

Use a declared `viewBox`, real `<text>`/`<tspan>` labels, stable IDs, and named groups `layer-compartments`, `layer-membranes`, `layer-entities`, `layer-edges`, `layer-labels`, and `layer-legend`. Each IR entity has `entity-<id>` with `data-kind`, `data-label`, `data-source-ids`, and editable text; each edge has `edge-<id>` with `data-kind` and `data-source-ids`; each legend item has `legend-item-<id>` and `data-mapping-id`. Use `data-encoding-ids` on mapped targets and resolve all SVG marker references. Do not deliver a raster screenshot in an SVG wrapper as the editable source. Before export, reconcile the mechanism ledger against these stable IDs and the visible rendered content; a present group with an unreadable or misleading label is not complete.

For an edit task, copy the supplied editable source into `/app/work` and edit that copy. Preserve original IDs, groups, styles, embedded assets, viewBox, unaffected text and geometry. Modify only evidenced targets, put additions in named groups, and log before/after values and parent/child hashes. Do not flatten, screenshot-replace, or redraw unaffected content. A raster-only original cannot recover full editability: disclose this and vectorize only evidence-backed additions if requested.

### 4. Render and inspect real PNG/PDF exports

Use an actually available renderer from `environment/resources.yaml`; do not install one. Produce real PNG and PDF from the **final** SVG when requested, matching filenames, aspect ratio, exact physical/pixel dimensions, DPI, color settings, and font requirements. Open and visually inspect the PNG and rendered PDF pages for clipping, overlap, legibility, font substitution/tofu, membrane placement, marker direction/type, branches, feedback closure, legend agreement, units, and edit fidelity. File signatures alone are not visual inspection.

Record renderer command/version, exit status, actual dimensions/DPI where available, fonts/fallbacks, color observations, artifact SHA-256 hashes, inspection outcome, and residual defects in `export_checks.json`. On failure, preserve SVG and logs, omit nonexistent previews, and set `partial`/`failed` accurately.

After actually opening the PNG and a rendered PDF page, write `/app/output/visual_inspection.json` using the schema in [references/visual-rules.md](references/visual-rules.md). List the exact artifact paths opened and record concrete observations for text fit, overlap, direction, compartments, markers, legend and exports. Use `limited`/`partial`/`failed` for remaining defects. Never copy the example's `pass` values without inspection; the delivery audit treats a missing record as visual inspection pending, not as a pass.

### 5. Validate, version, and deliver

```bash
python /skills/weekly-skill/scripts/validate_svg.py \
  /app/output/pathway.svg --ir /app/work/ir.json \
  --png /app/output/pathway.png --pdf /app/output/pathway.pdf \
  --expect-width "$REQUESTED_WIDTH" --expect-height "$REQUESTED_HEIGHT"
```

Use the exact literals parsed from `task.md` for `REQUESTED_WIDTH` and `REQUESTED_HEIGHT` (for example `1200` or `180mm`), never defaults. Add `--png-size WIDTHxHEIGHT` when specified. Omit unavailable or unrequested preview arguments and explain why. Add `--require-group ID` for additional required layers. Nonzero exits identify invalid IR/XML, missing provenance/layers/editable labels, unresolved markers, inconsistent edge direction, invalid canvas expectations, external dependencies, legend mismatches, or malformed PNG/PDF containers. These checks do **not** prove scientific correctness or visual quality.

Then run the delivery audit from any working directory:

```bash
python /skills/weekly-skill/scripts/audit_delivery.py \
  --ir /app/work/ir.json --svg /app/output/pathway.svg \
  --png /app/output/pathway.png --pdf /app/output/pathway.pdf \
  --case /input/case.json --result /app/output/result.json \
  --visual-inspection /app/output/visual_inspection.json \
  --expect-width "$REQUESTED_WIDTH" --expect-height "$REQUESTED_HEIGHT" \
  --output /app/output/verification_report.json
```

Omit unrequested export arguments and their matching visual-inspection paths. For an edit task, add `--original-svg /app/work/original.svg`; the audit reports preserved/added/removed IDs, and every removal still needs an evidence-backed change record. Append every real validator/audit invocation, exit status, timestamp and log/report path to `/app/output/validation_history.jsonl`; retain failed iterations and the correction that followed. The audit fails on automated contract/coverage/container defects or a failed visual record. If no visual record exists, it explicitly returns `automated_passed_visual_inspection_pending`, never a visual-quality pass.

Deliver applicable original-contract outputs plus final `pathway.svg`, real `pathway.png`/`pathway.pdf` when requested, `ir.json`, `source_map.json`, `data_visual_map.json` (or the IR equivalent), `versions.json`, `change_log.json`, `export_checks.json`, `visual_inspection.json`, `verification_report.json`, `validation_history.jsonl`, and updated `result.json`. Versions include case/source/model-or-tool versions actually known, parent/source hashes, and artifact hashes. Change records identify each added/removed/modified entity, edge, localization, legend item, and data mapping with before/after content and evidence. Record open uncertainty and human-confirmation needs. `result.json` must retain every original contract field and point only to existing final artifacts.

## Dependencies, limits, and failure handling

- **Dependencies:** Python 3 standard library for validation, result initialization and delivery audit; actual supplied readers/renderers listed in resources. No network, install, personal files, hidden answer, or manual desktop step is assumed.
- **Missing source:** state exactly what is absent; omit unsupported entities/edges/values from asserted graphics and preserve a partial result.
- **Ambiguous identity/species/kind:** retain candidates and locators in `uncertainties`; do not merge or choose by plausibility. Request human confirmation when it changes the figure.
- **Unknown direction/location/modification/conflict:** do not invent an arrow, membrane crossing, site, branch, or feedback sign. Use an explicit unresolved note only if the task permits, and keep it out of asserted mechanism geometry.
- **IR/SVG validation failure:** stop final export, retain logs and the last honest partial result, fix the cause from evidence, then rerun both validators.
- **Missing/illegible font or crowded canvas:** use only available declared fonts, revise layout within the requested dimensions, and disclose substitutions. Never silently crop, shrink to illegibility, or drop a required branch.
- **Renderer/export failure:** keep editable source and exact error logs; never create blank placeholders or claim a successful preview.
- **Scope:** the Skill expresses supplied evidence; it does not perform statistical reanalysis, prove causality, validate experimental logic, or judge study quality.

## Clearly labeled synthetic minimal example

[examples/synthetic_minimal.json](examples/synthetic_minimal.json) and [examples/synthetic_minimal.svg](examples/synthetic_minimal.svg) are a **SYNTHETIC MINIMAL INPUT AND ILLUSTRATIVE OUTPUT — NOT AN OFFICIAL CASE, REAL BIOLOGICAL CLAIM, OR RESULT**. They demonstrate one fictional membrane receptor, one fictional cytosolic protein, an evidenced synthetic activation edge, species/name fields, and a categorical legend mapping. Copy only the interface after reading real inputs; never reuse its names, source, or assertions.

```bash
python /skills/weekly-skill/scripts/validate_ir.py \
  /skills/weekly-skill/examples/synthetic_minimal.json --strict
python /skills/weekly-skill/scripts/validate_svg.py \
  /skills/weekly-skill/examples/synthetic_minimal.svg \
  --ir /skills/weekly-skill/examples/synthetic_minimal.json \
  --expect-width 800 --expect-height 500
python -B -m unittest discover -s /skills/weekly-skill/tests -v
```

Both validators and the synthetic test suite return 0 for the bundled fictional fixtures. No synthetic PNG/PDF or `result.json` is supplied as a substitute for actual runtime exports and case-specific results.
