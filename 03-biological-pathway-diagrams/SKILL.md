---
name: biological-pathway-diagrams
description: >-
  Build or edit source-bound biological mechanism and pathway figures: receptors and membranes,
  compartments, gene/protein/complex identity, activation, inhibition, binding, modification and
  transport, branches, feedback loops, legend-to-data mappings, layered editable SVG and real
  PNG/PDF exports. Use when a task asks for a mechanism diagram, pathway figure, signalling
  schematic, or a source-preserving revision of one. Do not use for statistical analysis or
  numerical fitting, experimental design, manuscript prose, graphical abstracts whose spine is
  question-method-result-conclusion, apparatus wiring, or decorative biology art with no
  reviewable mechanism claim.
---

# Biological mechanism and pathway figures

A mechanism figure is a set of statements a reviewer can attack one by one. Every node, arrow and
colour must trace back to the supplied material, and the drawing must survive being opened and
edited by someone else.

This Skill splits the work in two, on purpose:

| Who | Does | Why |
|---|---|---|
| You (the model) | Reads the sources, decides the biology: which entity is which kind, where it sits, which edge means activation, what the main path is, what the legend must say | Judgement, not geometry |
| `scripts/engine.py` | Measures text, builds compartment bands and column ranks, routes orthogonal arrows, sizes terminals, packs the legend, audits the result | Reproducible, and it never forgets a spacing rule |

Do not hand-write SVG. Write `ir.json`, render it, look at the render, fix the IR. That loop is the
whole method.

## 1. Read the actual inputs, then write the contract

```bash
mkdir -p /app/work /app/output
python /skills/weekly-skill/scripts/pathway.py init --case /input/case.json --output /app/output/result.json
```

`init` copies `case_id` verbatim and instantiates every field of the original `output_contract`
with honest `partial` values, so a result file exists before any science happens. Never rename,
drop or retype a contract field. Then read `/input/task.md`, `/input/case.json`,
`environment/resources.yaml` and **every** supplied paper, table, figure and editable source.
Record the canvas size, required formats, DPI, fonts and filename conventions exactly as written.

## 2. Build the mechanism ledger

Create `/app/work/mechanism_ledger.json`: one row per entity, interaction, location, modification,
branch, feedback loop, legend item and requested export, each with a stable id, the source path,
a revisit-able locator (page + figure/panel, table + row + column, or line range), the source
wording, and the IR object it becomes. Rows you cannot resolve stay in the ledger with
`"status": "unresolved"` — an open question is evidence; a silently dropped arrow is a defect.

## 3. Write the IR

`ir.json` is the scientific source of truth. The full schema is enforced by
`scripts/validate_ir.py`; the authoring rules, the identity rules and worked examples are in
[references/method.md](references/method.md). The shape:

```json
{
  "schema_version": "1.0", "case_id": "<verbatim>", "synthetic": false,
  "title": "optional figure title",
  "canvas": {"width": "1200", "height": "820", "viewBox": "0 0 1200 820"},
  "sources":    [{"id": "src-1", "path": "/input/paper.pdf", "kind": "pdf", "version": "v1"}],
  "entities":   [{"id": "egfr", "label": "EGFR", "kind": "receptor", "names": [...],
                  "species": [...], "identifiers": [], "evidence": [...]}],
  "locations":  [{"id": "loc-1", "entity_id": "egfr", "location_id": "plasma-membrane",
                  "relation": "integral_membrane", "evidence": [...]}],
  "edges":      [{"id": "e1", "kind": "activation", "source": "egfr", "target": "ras",
                  "directed": true, "direction": "source_to_target", "evidence": [...]}],
  "topology":   {"main_path": ["e1"], "branches": [], "feedback_loops": []},
  "visual_mappings": [{"id": "map-1", "target_type": "edge", "target_ids": ["e1"],
                       "channel": "marker", "legend_title": "Interaction semantics",
                       "legend_items": [...], "data": [...], "scale": {...}, "evidence": [...]}],
  "uncertainties": []
}
```

Optional `layout` block, when the default reading order is wrong for this figure:

```json
"layout": {"bands": ["extracellular", "plasma-membrane", "cytosol", "nucleus"],
           "legend": "bottom", "edge_labels": "auto", "title": "..."}
```

If labels are too small at the requested printed size, set
`layout.label_scale` to 1.25 as an initial pass. Re-run strict layout and
inspect the export; the supported range is 1–1.6.

Three rules that decide most of the score:

1. **Kind is a claim.** `gene`, `transcript`, `protein`, `protein_family`, `protein_complex`,
   `receptor`, `small_molecule`, `ion`, `compartment`, `membrane`, `cell_type` are different
   things and are drawn differently. Do not promote a family to one member, split a complex into
   subunits, or write a gene where the source measured a protein.
2. **Location is a claim.** A receptor is `integral_membrane` only if the source says it spans the
   membrane. `membrane_associated` is a different drawing. An entity with no evidenced location
   gets a recorded note, not a guessed compartment.
3. **Edge kind is a claim.** Activation, inhibition, binding, modification, transport, conversion,
   recruitment and complex formation have different terminals. `binding` and `complex_formation`
   are undirected; never add an arrowhead to them.

## 4. Validate, render, look

```bash
python /skills/weekly-skill/scripts/validate_ir.py /app/work/ir.json --strict
python /skills/weekly-skill/scripts/pathway.py render --ir /app/work/ir.json \
  --svg /app/output/pathway.svg --report /app/output/layout_report.json --strict
```

`--strict` fails on any measured geometry defect: node overlap, label wider than its box, a routed
line crossing an unrelated entity, a label colliding with a box, a band outside the content area,
or a text/fill contrast below 4.5:1. Read the violation list, change the IR (kind, location,
`layout.bands`, or drop a legend item), and render again. Do not lower the check to get a pass.

Then export and inspect what a reader will actually see:

```bash
python /skills/weekly-skill/scripts/pathway.py export --svg /app/output/pathway.svg \
  --png /app/output/pathway.png --pdf /app/output/pathway.pdf \
  --report /app/output/export_checks.json
python /skills/weekly-skill/scripts/pathway.py check --ir /app/work/ir.json --svg /app/output/pathway.svg \
  --png /app/output/pathway.png --pdf /app/output/pathway.pdf \
  --strict-ir --output /app/output/verification_report.json
```

`check` takes the expected canvas literals from `ir.json` by default, so a task that requires
different dimensions does not silently keep the example's 1200×820. Pass `--expect-width` or
`--expect-height` only when the task fixes a literal that intentionally differs from the IR canvas.
A failed geometry check is always an error; it is not downgraded to a warning.

`export` discovers a real renderer (cairosvg, rsvg-convert, resvg, Inkscape, Chromium, LibreOffice)
and records the exact command and version. If none is installed it exits 2 and says so: keep the
editable SVG, report the missing export, and never fabricate a preview. If any requested export is
missing, `pathway.py all` must return nonzero as well; do not report a complete result. `check`
re-runs the IR validator, the SVG document validator and the geometry audit against the final files,
and fails on mismatch or when either bundled validator cannot be imported.

Open the PNG and the rendered PDF page and write `/app/output/visual_inspection.json` with the
artifact paths you opened and what you saw: text fit, arrow terminals, membrane placement, branch
separation, loop closure, legend agreement, crop. Automated checks prove structure, never
biological correctness.

## 5. Edit tasks

For a display-only, single-line label revision, use the original SVG as the
baseline, with a stable SVG ID, exact current text and a source locator:

```bash
python /skills/weekly-skill/scripts/revise_label.py --input /app/work/baseline.svg \
  --output /app/output/revised.svg --id entity-E1 --old OLD --new NEW \
  --evidence 'source page and passage authorizing the display label' \
  --report /app/output/edit_scope.json
```

This compares the serialized SVG against the baseline with the one text edit
reverted. It leaves scientific identity metadata, edge geometry, and layer IDs
intact. Re-export and check the edited label at final size. If the instruction
changes scientific identity, topology, or wrapping, use the IR path below and
record the affected elements.

Copy the supplied editable source into `/app/work` and edit the copy. Change only the evidenced
targets, keep every other id, group, style and text intact, put additions in named groups, and log
before/after values. Re-render and re-check the edited file. If the source is raster only, say so:
editability cannot be recovered by tracing.

## 6. Deliver

`result.json` (updated, every contract field preserved, only existing paths), `pathway.svg`,
real `pathway.png`/`pathway.pdf` when requested, `ir.json`, `source_map.json`,
`data_visual_map.json`, `layout_report.json`, `export_checks.json`, `visual_inspection.json`,
`verification_report.json`, `versions.json`, `change_log.json`. Versions carry case/source/tool
versions actually observed and artifact hashes. Anything unresolved goes in `uncertainties` and in
the result's own limitation fields — not into a footnote of the chat.

## Failure handling

| Situation | Do |
|---|---|
| Source missing or unreadable | State exactly what is missing, omit unsupported entities and edges, deliver a partial result |
| Identity/species/kind ambiguous | Keep both candidates in `uncertainties`, draw neither as fact until resolved |
| Direction or compartment unknown | Do not invent an arrow or a membrane crossing; leave it out and record the gap |
| IR validation fails | Fix the claim from evidence; never delete an unsupported statement but keep it drawn |
| Geometry check fails | Change kind/location/band order/legend, then re-render; never edit the checker |
| No renderer available | Keep SVG, report `export` blocked, mark the result partial |
| Canvas too small for the content | Reduce entity count only by merging evidenced duplicates, or report the conflict |

## Scope

This Skill expresses supplied evidence. It does not re-analyse data, test causality, judge study
quality, or invent expression values, confidence scores or time points.

## Bundled example and tests

`examples/synthetic_minimal.json` is a **synthetic interface example, not a case and not a
biological claim**: a fictional ligand, receptor, adaptor, kinase pair, repressor and gene across
extracellular space, plasma membrane, cytosol and nucleus, with a branch and a negative feedback
loop. Its rendered output `examples/synthetic_minimal.svg` is produced by the same engine.

```bash
python /skills/weekly-skill/scripts/pathway.py render \
  --ir /skills/weekly-skill/examples/synthetic_minimal.json \
  --svg /tmp/example.svg --report /tmp/example.json --strict
python /skills/weekly-skill/scripts/validate_ir.py \
  /skills/weekly-skill/examples/synthetic_minimal.json --strict
python /skills/weekly-skill/scripts/validate_svg.py /tmp/example.svg \
  --ir /skills/weekly-skill/examples/synthetic_minimal.json \
  --expect-width 1200 --expect-height 820
python -B -m unittest discover -s /skills/weekly-skill/tests -v
```

`scripts/layout_proof.py` is a diagnostic rasteriser for runs with no SVG renderer. It draws text
as measured blocks, so it proves layout and never typography; label its output
`pathway.layout-proof.png` and never ship it as the requested export.
