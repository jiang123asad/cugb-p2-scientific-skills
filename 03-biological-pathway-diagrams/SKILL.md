---
name: 03-biological-pathway-diagrams
description: >-
  Create or source-preservingly edit evidence-bound biological mechanism and pathway diagrams with disambiguated genes, proteins, families, complexes and species; explicit compartments, membranes and receptors; directed activation, inhibition, binding, modification and transport; branches and feedback; legend-data mappings; and layered editable SVG with real PNG/PDF exports. Trigger for biological_mechanism_pathway workorders, mechanism/pathway figure generation, or revisions of such figures. Do not trigger for statistical analysis or numerical fitting, experimental design or causal validation, manuscript writing/journal formatting, graphical abstracts whose main structure is question-method-result-conclusion, apparatus wiring, or decorative biological art without source-bound mechanism claims.
---

# Biological mechanism and pathway diagrams

Read [references/method.md](references/method.md) before extraction or drawing. The evidence-bound IR is the scientific source of truth; SVG is its editable view. Use actual case materials only. Every bundled example is **SYNTHETIC**, not evidence or an official result.

## Choose one route first

1. **New mechanism diagram:** actual sources → original evidence-bound IR → **manual layout by default** → `validate_ir.py --strict` → layered SVG → `validate_svg.py` → `export_svg.py` on that same final SVG → container checks and visual inspection. [Layout recipes](references/layout-recipes.md) are optional aids, never scientific answers or mandatory auto-layout.
2. **Source-data chart:** use `chart_tool.py` only with an explicit JSON-to-CSV column mapping; it produces chart SVG/PNG/PDF and provenance, not a mechanism IR. Do not infer columns, values, errors, statistics, or biology.
3. **Local SVG edit:** copy the original → expected-value-checked `edit_svg.py` plan → whitelist-only DOM edits → synchronize any affected IR/evidence and revalidate → `export_svg.py` on the resulting final `edited.svg`. Preserve all unaffected source content.

```bash
python "$SKILL_DIR/scripts/validate_ir.py" /app/work/ir.json --strict
python "$SKILL_DIR/scripts/chart_tool.py" SPEC.json --source SOURCE.csv --output NEW_OR_EMPTY_DIR
python "$SKILL_DIR/scripts/edit_svg.py" PLAN.json --source ORIGINAL.svg --output EDIT_DIR
python "$SKILL_DIR/scripts/export_svg.py" FINAL.svg --output /app/output --stem pathway --dpi 300
```

## Runtime contract and honest state

1. Create `/app/work` and `/app/output`; inventory all `/input`; read `task.md`, `case.json`, and `environment/resources.yaml` first. Do not trust filenames, domain labels, memory, or prepared answer layers.
2. Copy `case_id` exactly. Snapshot the complete unmodified `output_contract` at `/app/work/output_contract.snapshot.json`.
3. **Before detailed extraction, layout, or rendering, save `/app/output/result.json`.** Instantiate every original contract field in its original shape and schema type, including required fields; use an honest `partial` or contract-equivalent state and designated limitation/uncertainty fields. Preserve unknown/future properties; add audit properties only where allowed, otherwise use designated fields/sidecars. Atomically replace `result.json` whenever state, artifacts, checks, or limitations change.
4. Read every supplied source, PDF, table, image, and editable figure, including PDF figures/captions/tables, actual cells/units, visible image regions, and source SVG structure. Record unreadable inputs. Work files stay in `/app/work`; final IR/SVG, real exports, mappings, provenance, versions/changes, checks, and result go to `/app/output`. Never invent paths, previews, software state, or answers.
5. No installation or network is assumed. Validators use Python 3 stdlib; charts require available Matplotlib; export requires an actually discovered renderer. Preserve Inkscape → `rsvg-convert` → CairoSVG priority; only when all are unavailable may a genuinely discovered headless Chromium/Chrome/Edge executable render the same final SVG to PNG and PDF. Record real commands/versions. Missing capabilities produce honest limitations, not placeholders or mock artifacts.

## Evidence-bound method

### 1. Sources, identities, and requirements

Assign stable source IDs to actual paths/versions. Every entity, location, edge, transport endpoint, modification, datum, and mapping needs a revisit-able locator: PDF page plus panel/table/section/paragraph, heading/lines, sheet/row/column, or image region/coordinates. Separate direct statements, interpretation, and alternatives.

Preserve label, kind, preferred/other names, evidenced identifiers, and species. Distinguish gene, transcript, protein, family, complex, receptor, other molecule, cell, compartment, and membrane. Never infer identity from typography or similarity; never collapse a family to a member, complex to a subunit, gene to protein, or species-specific claim to a universal one. Leave unresolved alternatives in `uncertainties` unless an explicitly permitted real nomenclature record resolves them.

Copy canvas, dimensions, DPI, formats, fonts, colors, filenames, and edit constraints verbatim; retain conflicts as uncertainty.

### 2. Build IR, then draw manually

Build `/app/work/ir.json` per [method.md](references/method.md). Require per-object evidence. Locations distinguish containment, membrane association, and integral placement; receptors need evidenced location, and only supported integral receptors span membranes. Preserve edge kind, source/target, direction, modification type/site, and transport endpoints. Retain parallel branches and closed feedback cycles; never delete feedback for layout or invent its sign.

Bind `visual_mappings` to actual targets, values, units, scale/domain/range, and legend items. Activation/inhibition need non-color cues. Never invent quantities, significance, times, units, scales, or evidence strength. Any nonzero validator exit blocks asserted final export; fix from evidence or remain partial.

Use the requested canvas and reading direction. Make compartments/membranes explicit; keep branch paths separate and feedback visibly closed. Route activation arrows, inhibition bars, undirected binding without invented direction, labeled modifications, and transport between declared locations. Use real `<text>`/`<tspan>`, stable IDs, resolved markers, and required `layer-*` groups. Each entity/edge/legend item must carry the contract IDs and `data-*` provenance/mapping attributes; never wrap a raster screenshot as editable SVG.

### 3. Export, inspect, and deliver

Run `validate_svg.py` with the final IR and exact requested width/height literals; add actual `--png`, `--pdf`, `--png-size WIDTHxHEIGHT`, and repeatable `--require-group ID` only as applicable:

```bash
python "$SKILL_DIR/scripts/validate_svg.py" /app/output/pathway.svg --ir /app/work/ir.json \
  --png /app/output/pathway.png --pdf /app/output/pathway.pdf \
  --expect-width "$REQUESTED_WIDTH" --expect-height "$REQUESTED_HEIGHT"
```

`export_svg.py` must render PNG and PDF from the **same final SVG**. A headless Chromium/Chrome/Edge fallback is a real renderer discovered on `PATH` (or standard Windows `ProgramFiles` locations), never a mock; it uses file-URI loading, screenshot/PDF-print commands, a derived window size, and no PDF header/footer. Open and visually inspect the PNG and rendered PDF pages for clipping, overlap, legibility, fonts/tofu, membrane placement, marker direction/type, branches, feedback closure, legend/data/unit agreement, and edit fidelity even when the browser fallback succeeds. Container or mock-renderer/mock-browser tests are not visual inspection or real-renderer validation. Record commands, versions, exits, stdout/stderr logs, dimensions/DPI, fonts/colors, real hashes, inspection, and residual defects in `export_checks.json`.

For edits, hash/copy the source, preserve IDs/groups/styles/assets/viewBox and unaffected text/geometry, log before/after values and parent/child hashes, and never flatten or redraw unaffected content. Raster-only originals cannot recover vector editability; disclose this. `edit_svg.py` reserializes XML and is not byte-preserving.

Deliver original-contract outputs plus applicable final SVG, real PNG/PDF, IR, source/data maps, versions, change log, export checks, and updated result. Reference only existing artifacts. Missing evidence, ambiguity, validation/export failure, or uninspected output keeps `partial`/`failed` status with exact limitations; never hide defects or claim success.

## Synthetic interface examples only

The files [synthetic_minimal.json](examples/synthetic_minimal.json), [synthetic_minimal.svg](examples/synthetic_minimal.svg), [synthetic_chart.json](examples/synthetic_chart.json), [synthetic_chart.csv](examples/synthetic_chart.csv), and [synthetic_edit_plan.json](examples/synthetic_edit_plan.json) are **ALL SYNTHETIC — fictional interface data, NOT biological evidence, an official case, or a result**. Copy only the interfaces after reading real inputs.

```bash
python "$SKILL_DIR/scripts/validate_ir.py" "$SKILL_DIR/examples/synthetic_minimal.json" --strict
python "$SKILL_DIR/scripts/validate_svg.py" "$SKILL_DIR/examples/synthetic_minimal.svg" \
  --ir "$SKILL_DIR/examples/synthetic_minimal.json" --expect-width 800 --expect-height 500
python "$SKILL_DIR/scripts/chart_tool.py" "$SKILL_DIR/examples/synthetic_chart.json" \
  --source "$SKILL_DIR/examples/synthetic_chart.csv" --output /app/work/synthetic-chart
python "$SKILL_DIR/scripts/edit_svg.py" "$SKILL_DIR/examples/synthetic_edit_plan.json" \
  --source "$SKILL_DIR/examples/synthetic_minimal.svg" --output /app/work/synthetic-edit
```

The synthetic commands demonstrate interfaces only. No bundled PNG/PDF or `result.json` substitutes for real runtime exports, final visual inspection, or case-specific delivery.
