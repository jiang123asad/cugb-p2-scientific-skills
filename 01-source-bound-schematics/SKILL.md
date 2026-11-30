---
name: 01-source-bound-schematics
description: Build and edit source-traceable biological relationship schematics as layered editable SVG with real PNG/PDF exports, deterministic layout, per-element provenance and export audits; use for editable_relationship_schematic workorders involving containment, parallel, upstream, causal, or temporal relations.
---

# Source-bound relationship schematics

## When to use

Trigger on requests to **create, revise, or repair an editable scientific relationship diagram/mechanism/flow schematic** from supplied papers, text, tables, or sketches, especially `editable_relationship_schematic`, figure03 biological materials, requests for traceable arrows/grouping, layered SVG, or SVG plus PNG/PDF and provenance.

Concrete triggers include: “turn these results into an editable mechanism diagram”; “fix the inhibition arrow without changing the rest of the SVG”; “show which complex contains which subunits and cite every element”; “export this sourced pathway as SVG, PNG, and PDF.”

Do **not** trigger for numerical/statistical chart computation, chart-method selection, literature reviews, manuscript writing, poster/cover layout, artistic illustration, image beautification, or a bitmap-only request with no scientific relationship extraction. Do not infer a pathway merely because a source has a biological label.

## Quick start

1. Read `/input/task.md`, `/input/case.json`, every supplied source, and `environment/resources.yaml`.
2. Run `init-result` before extraction; build `/app/work/ir.json` with source locators.
3. Run `validate-ir`, then `render` (or a targeted edit) and both audits.
4. Run `audit-result` and finalize status, uncertainty and version records honestly.

## Runtime contract (official execution)

1. At start, read `/input/task.md`, `/input/case.json`, **every actual supplied source file**, and `/app/environment/resources.yaml` (if that path does not exist, read `environment/resources.yaml` at the documented runtime location). Enumerate files rather than trusting filenames or domain labels. Facts come only from those files. Read PDFs themselves with an available tool listed in resources; never treat a pre-extracted answer layer as authoritative.
2. Use `/app/work` for extraction, IR drafts, hashes, and intermediates. Put only final artifacts, audits, and `result.json` in `/app/output`. In a local demonstration, substitute explicit input/work/output roots.
3. Create `/app/output/result.json` **before extraction or rendering** with the exact `case_id`, every original `output_contract` field in its original shape, honest `status:"partial"`, uncertainties, and change/export placeholders only where the contract permits. Use `init-result`; never wait for a finished figure. Update it atomically after extraction, IR validation, rendering, and audits. Preserve fields already completed.
4. Budget is 900 seconds and 64 model calls. At the first checkpoint (after inventory and initial result, target <=120 seconds and <=8 calls), save the source inventory and draft IR. At the second checkpoint (target <=600 seconds and <=44 calls), save a validated SVG and whatever real exports/audits are available. If time is short, finish audits and an honest partial result instead of adding detail.
5. Final result must retain exact case identity and all contract fields, identify editable source and exports as required by that contract, and include honest status, source/evidence locators, uncertainties, per-element version/change/export records, and runtime failures. Never invent benchmark scores, native traces, source versions, software state, entities, quantities, or units.

## Method

### 1. Inventory and immutable source identity

Record each source as `S1`, `S2`, … with its absolute runtime path, byte SHA-256, media kind, and available source version. A filename is not a version. Distinguish source version, IR version, element version, and export version. Keep the source bytes unchanged.

For UTF-8 text, use a zero-based UTF-8 byte interval `[start,end)` and exact decoded `quote`; also record one-based lines for human review. `validate-ir` recomputes hashes and slices the actual bytes. For PDF, record the original hash and one-based page plus a page-aware extraction sidecar and exact character interval; the locator remains incomplete until the page text and quote validate. See [references/ir-and-audit.md](references/ir-and-audit.md).

### 2. Extract an explicit IR, not an image prompt

Create `/app/work/ir.json` following the reference schema. Separate:

- **entities**: source-named objects, with stable IDs and labels;
- **attributes**: properties of an entity, linked by `entity_id`, including value/unit only when explicitly sourced;
- **relations**: `containment`, `parallel`, `upstream`, `causal`, or `temporal` with the exact endpoints/members and semantics in the reference;
- **uncertainties**: missing evidence, ambiguity, contradiction, and rendering limitations, each attached to affected IDs.

Every entity, attribute, and relation needs at least one validated source reference, `version`, and `change_record`. A relation endpoint must exist. Do not turn co-occurrence into causation, similarity into containment, or a sequence of paragraphs into temporal order. Keep scientific interpretation in the IR so it can be reviewed independently of drawing.

If sources conflict, retain competing claims as separate claims/uncertainties; do not silently choose one. If evidence is absent, mark `missing_source` and omit the unsupported visual assertion. A tool/export crash is `runtime_failure`, not a scientific contradiction.

### 3. Preserve semantics in the graphic grammar

- **containment**: a closed parent boundary encloses all children; no implication of flow or causality.
- **parallel**: members occupy an aligned set and any guide is undirected; no arrow and no invented order.
- **upstream**: `from` is upstream of `to`; directed open arrow `from → to`, not proof of direct causation.
- **causal**: direction is `from → to`; `polarity:"positive"` uses an arrow, `"negative"` a terminal inhibition bar, and `"unspecified"` a dashed arrow plus an uncertainty. Never convert inhibition to activation.
- **temporal**: `from` precedes `to`; directed dashed time arrow and a time label only if sourced. Temporal order alone is not causality.

Do not use decorative arrows. Keep groups, nodes, attributes, relations, labels, legend, and annotations on separate named SVG layers. Text remains SVG `<text>` (never outlined), element IDs remain stable, and source references remain in `data-*` metadata.

### 4. Deterministic layout and source-preserving edit

Run `render` to obtain the same geometry and bytes for the same normalized IR and tool version. Automatic layout uses stable IDs, explicit semantic ranks, containment bounds, relation-aware spacing, and no randomness or wall-clock values. It is a readable baseline, not a promise of publication-quality composition. Run `audit-design` at the **actual final scale** and repair reported overflow, collisions, connector ambiguity/crossings, small text/strokes, contrast, missing non-color cues, and legend/source-map gaps; set explicit `layout` boxes only when needed. `verify-rerender` must pass on the delivered SVG, not merely on an intermediate.

For an edit request, copy the prior IR/SVG into `/app/work` and make a **targeted IR change**: retain unchanged entity IDs, source refs, layout, labels, and element versions; increment only affected element versions and append old/new values, rationale, and new evidence to their change records. Re-render exports from the revised IR and run `audit-edit` on before/after IR and SVG. It checks source hashes, unchanged scientific SVG elements, version/change-record drift, and removals. Never regenerate the whole scientific model from a screenshot, overwrite original sources, or silently delete an element that became unsupported. Record deletion in an IR `edit_record` with rationale/evidence and explain it.

### 5. Render real deliverables and audit them

The standard-library renderer writes:

- `schematic.svg`: layered, XML-parseable, editable vector source with selectable text;
- `schematic.png`: an actual zlib/PNG raster with declared pixel dimensions and RGB color;
- `schematic.pdf`: an actual vector PDF with page geometry and parseable xref;
- `export_audit.json`: selected renderer/version/commands, hashes, byte sizes, dimensions, per-element export records, and warnings;
- `design_audit.json`: executable final-size overflow/collision/connector/contrast/non-color-cue/legend/source-map checks and a byte-identical rerender result.

`render --renderer auto` selects CairoSVG when actually importable, then a discovered `rsvg-convert`, Inkscape, or `vl-convert` executable; it records the real backend and export commands. Use an explicitly named backend to make unavailability an error. The dependency-free PNG/PDF backend is the fallback preview: its small bitmap/Helvetica text is not publication typography, non-ASCII fallback text may be replaced, and PDF base fonts are **not embedded**. The audit must say so. Use only a renderer available in the declared runtime resources; never claim font embedding, visual inspection, or export success without inspecting the actual output.

Validate XML, relations, source hashes/spans, layer IDs, PNG signature/IHDR/chunks, PDF header/xref/EOF, artifact existence, and final-size design. A passing structural/export/design audit is not scientific approval. Obtain requested human confirmation when the task requires it; otherwise leave it explicitly unconfirmed.

## Commands and dependencies

Requires Python 3.10+ standard library only for the included tools; no package installation or network access. Optional external PDF extraction/rendering tools may be used **only** when listed in the actual resources file and their real versions are recorded.

```bash
# Run from the directory containing this SKILL.md; resolve the actual install location.
SKILL_DIR="$(python -c 'from pathlib import Path; print(Path("SKILL.md").resolve().parent)')"
TOOL="$SKILL_DIR/scripts/schematic_tool.py"

# Earliest deliverable; preserves the case's output_contract field skeleton.
python "$TOOL" init-result --case /input/case.json --output /app/output/result.json

# Strict IR and source-locator validation; nonzero exit on any error.
python "$TOOL" validate-ir --ir /app/work/ir.json

# Deterministic layered SVG, selected real PNG/PDF exports, and both audits.
# final_scale = requested_final_width_pt / canvas.width (both in the same unit).
python "$TOOL" render --ir /app/work/ir.json --out-dir /app/output --stem schematic \
  --renderer auto --final-scale 1 --min-font-size 7 --min-stroke 0.5

# Independent final-artifact gate and byte-identical rebuild check.
python "$TOOL" audit-design --ir /app/work/ir.json --svg /app/output/schematic.svg \
  --output /app/output/design_audit.json --final-scale 1 --strict
python "$TOOL" verify-rerender --ir /app/work/ir.json --svg /app/output/schematic.svg \
  --output /app/output/rerender_check.json

# For an edit, retain before/after evidence and prove that untouched elements stayed unchanged.
python "$TOOL" audit-edit --before-ir /app/work/before.ir.json --after-ir /app/work/ir.json \
  --before-svg /app/work/before.svg --after-svg /app/output/schematic.svg \
  --output /app/output/edit_audit.json

# Verify final contract keys, exact case_id, paths, design status, and per-element records.
python "$TOOL" audit-result --case /input/case.json --result /app/output/result.json \
  --artifact-dir /app/output
```

Run commands from this Skill directory or use the installed script's absolute path. CLI errors, validation errors, missing files, and export failures exit nonzero; do not catch and relabel them as success. A minimal **entirely synthetic** input and expected structural checks are in [examples/synthetic/example.md](examples/synthetic/example.md); it is not an official case, result, whiteboard, or score.

## Final artifact and evidence gate

Do not mark complete until all applicable checks have machine-readable evidence in the final output:

| Rubric concern | Required final evidence and action |
|---|---|
| Task completion | Re-read `task.md` and `output_contract`; map every requested panel, relation, annotation, format, and edit to an existing file and element ID. Run `audit-result`; retain missing work as `partial`. |
| Correctness | Compare each visible entity/relation/direction/polarity/attribute to the validated IR quote; run `validate-ir` and inspect final PNG/PDF. A layout pass never overrides wrong semantics. |
| Completeness | Check all required layers, legend entries, labels, sourced units, panel IDs, uncertainties, and exports. `audit-design` must have no error; disclose unrequested or unsupported elements rather than padding. |
| Verifiability | Deliver `ir.json` only if permitted, exact source refs, per-element versions/change/export records, renderer commands, artifact hashes, `design_audit.json`, `rerender_check.json`, and `edit_audit.json` for edits. |
| Use gain and efficiency | When comparison evidence is requested, rerun the same frozen input/canvas/export settings and record actual elapsed time, manual repair count, and before/after hashes. Do not claim a gain, score, or baseline without an actual run. Prefer targeted IR edits over redrawing. |
| Final visual quality | Inspect at requested physical/pixel size for reading order, alignment, whitespace, arrow attachment/crossings, clipping, font substitution/tofu, contrast, and distinguishability without color. Repair and rerun **all** affected audits. |

Version every rerender with IR/source/SVG/PNG/PDF SHA-256, tool/renderer versions, actual command, status, and unresolved defects. Never use timestamps, random IDs, or fabricated environment fields to fill gaps.

## Result and failure handling

Use `status:"complete"` only when required source validation, editable source, requested exports, and audits all pass. Use `partial` when some useful artifacts exist but evidence, confirmation, or exports remain incomplete. Use `failed` when no requested artifact can be produced. Within uncertainties/failures use distinct kinds:

- `missing_source`: absent input, unsupported entity/relation/attribute, or unverifiable locator;
- `contradiction`: incompatible sourced statements, with both locators preserved;
- `runtime_failure`: parser/renderer/filesystem/tool failure, with actual command/error and completed artifacts retained.

Do not convert one category into another. Do not hide a failure by deleting earlier partial output. Write result updates to a temporary file in `/app/work`, then replace `result.json` atomically. Report exact unresolved element IDs and avoid unsupported numerical precision or units.

## Rubric gate and case router

Read [references/composition-patterns.md](references/composition-patterns.md) before composing.

Route the case: **create** → evidence ledger/IR → layout → editable SVG → exports; **edit** → preserve IDs, source references and unaffected geometry, change only requested elements; **repair** → audit the existing figure first, fix the smallest evidence-supported set, then rerender. A case may combine routes.

Score the final deliverable against the public dimensions before claiming completion:

- **Actual effect (40):** exact requested files/formats, source-correct entities/relations/values, complete labels/units/legend/panel identifiers, and a source→element→export trace.
- **Use gain (25):** deterministic rebuild, targeted edits, and design/export audits reduce redraw work; record actual commands and hashes, and never claim a baseline comparison that was not run.
- **Innovation (15):** the explicit IR, semantic relation grammar, source-locator validation, and export audit are the differentiators—demonstrate them in artifacts.
- **Reliability (10):** distinguish missing source, contradiction, and tool failure; preserve partial outputs and real exit codes.
- **Ecosystem (10):** reusable composition patterns, commands, dependencies, synthetic example, and known limits are present.

If an actual-effect item is missing, fix it before adding polish. A green structural audit is not scientific approval.

## Limits and self-check

The included renderer supports the five relation types above and simple rectangular schematics; it does not perform scientific inference, statistical plotting, arbitrary SVG editing, OCR, PDF text extraction, advanced path routing, CMYK conversion, font discovery/embedding, or journal-specific compliance certification. Complex figures may need explicit layout and an available external renderer. A non-ASCII fallback preview must carry a warning even when files are structurally valid. Final self-check: exact case/contract, all elements sourced, all relations semantically correct, original sources unchanged, deterministic rebuild, targeted edit history, editable text/layers, real exports opened or structurally inspected, and uncertainties/status synchronized.
