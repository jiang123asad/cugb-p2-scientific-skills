---
name: source-bound-schematics
description: >-
  Produce or revise a source-bound scientific schematic — a layered, editable SVG built from an
  evidence-linked IR, exported to real PNG/PDF and audited for overflow, collisions, connector
  correctness, contrast and legend-to-source agreement. Use when a task asks for a research
  schematic, experimental workflow figure, conceptual model or mechanism-adjacent diagram that must
  stay editable and traceable to supplied material. Do not use for statistical charts, biological
  pathway semantics, apparatus wiring with ports, or decorative illustration with no source claim.
---

# Source-bound scientific schematics

A schematic is a claim about structure: this leads to that, this belongs inside that, this is bigger
than that. The score lives in three places — whether the structure matches the material, whether the
figure is legible as drawn, and whether someone else can open it and change one label.

The tooling enforces all three, but only if you drive it in this order: **IR → render → look →
audit → fix the IR**. Do not write SVG by hand, and do not accept a render you have not opened.

## 1. Contract and inventory

```bash
mkdir -p /app/work /app/output
python /skills/weekly-skill/scripts/schematic_tool.py init-result --case /input/case.json --output /app/output/result.json
```

Read `/input/task.md`, `/input/case.json`, `environment/resources.yaml` and every supplied source.
`init-result` preserves the exact `case_id` and instantiates every `output_contract` field with
honest `partial` values, so a truthful result exists before any drawing. Hash each source into
`source_inventory.json` (path, bytes, SHA-256, role, parse limits).

Record the canvas, required formats, DPI, fonts and filenames verbatim. They are constraints, not
suggestions: the export audit compares literals.

## 2. Build the IR

Resolve each uncertain locator directly against the source. For a unique quotation,
the following command returns a ready-to-use `source_refs` entry (UTF-8 byte range
for text, or verified page text for a PDF). Supply `--page`, `--sidecar` and
`--sidecar-ref` for PDF mode (PyMuPDF required). The sidecar reference must resolve
from the IR file; `--source-ref` must match the source manifest path exactly.
Read the surrounding source before using the quotation to support an arrow.

```bash
python /skills/weekly-skill/scripts/locate_evidence.py --source /input/source.txt \
  --source-id S1 --quote 'the exact source wording'
```

The schema and its semantics are specified in [references/ir-and-audit.md](references/ir-and-audit.md);
composition choices are in [references/composition-patterns.md](references/composition-patterns.md).
Read both before the first IR — retrofitting structure after rendering is wasted work.

What the IR must carry, at minimum:

- **nodes** with a stable id, a display label, a semantic `role`, and an evidence locator
  (source path + page/figure/table/line). No evidence, no node.
- **groups/containers** for anything the figure claims is inside something else, with the same
  evidence discipline as nodes.
- **edges** with a direction and a meaning (flow, containment, dependency, feedback), not just a
  line between two boxes.
- **annotations** for the claims that are not geometry: a bracket, a note, a stage label, a value
  with a unit.
- **legend/source map** entries that connect what is drawn to where it came from.

Three rules that decide most of the score:

1. **Every visible element is either evidenced or explicitly marked as inferred.** Inferred elements
   go in the result's uncertainty list, not silently into the figure.
2. **Structure beats decoration.** If the material says A feeds B and B feeds C, the layout must read
   left-to-right or top-to-bottom in that order. A radial arrangement of the same three boxes is a
   different, weaker claim.
3. **One visual variable, one meaning.** Size means magnitude, or emphasis, or nothing — never all
   three on one figure. Colour means category, or status, or nothing.

## 3. Validate and render

```bash
python /skills/weekly-skill/scripts/schematic_tool.py validate-ir --ir /app/work/ir.json
python /skills/weekly-skill/scripts/schematic_tool.py render --ir /app/work/ir.json \
  --out-dir /app/output --stem schematic --strict-design
```

`render` writes the layered SVG, the real PNG/PDF (via a discovered renderer), the design audit and
the export record. `--strict-design` fails on any overflow, collision, connector error, contrast
failure or legend/source mismatch — fix the IR, then re-render. Never relax the thresholds to get a
green run.

The renderer is discovered (`cairosvg`, `rsvg-convert`, `inkscape`, `vl-convert`) and falls back
explicitly; a fallback render is recorded as such in the export checks, and the result says so.

## 4. Look at the figure

When CairoSVG, librsvg and Inkscape are unavailable, use the discovered PyMuPDF
backend to render the actual SVG to PDF and rasterize that PDF. Compare terminal
markers and glyphs with the source SVG before accepting the exports.

Open the PNG and the rendered PDF page. The audit cannot see these:

| Look for | Typical cause in the IR |
|---|---|
| A label that fits its box but reads badly (all caps, no hierarchy) | label style not set per role |
| Two arrows that look like one path when they are two | edges sharing an anchor |
| A container whose contents do not look contained | group padding too small |
| A legend that explains the colours but not the shapes | mapping missing a channel |
| Empty half-canvas | content not distributed across the declared canvas |
| A figure that would not survive A4 print | `--final-scale` not set for the target size |

Record what you opened and what you saw in `visual_inspection.json`, with concrete observations and
any residual defect. "Looks good" is not an observation.

## 5. Edits: change one thing, prove it

For a revision, keep the supplied editable source and edit the copy:

```bash
python /skills/weekly-skill/scripts/schematic_tool.py local-edit --input /app/work/original.svg \
  --output /app/output/schematic.svg --element-id <id> \
  --expected-old "<current text>" --new-text "<new text>" \
  --expected-version v1 --new-version v2 \
  --rationale "<why>" --evidence "<source locator>" --audit /app/output/edit_audit.json
```

`local-edit` refuses when the current text or version does not match, so a stale target cannot be
silently overwritten. For multi-element edits, change the IR and re-render, then prove the rest is
untouched:

```bash
python /skills/weekly-skill/scripts/schematic_tool.py verify-rerender --ir /app/work/ir.json --svg /app/output/schematic.svg
python /skills/weekly-skill/scripts/schematic_tool.py audit-edit --before-ir /app/work/ir.before.json \
  --after-ir /app/work/ir.json --before-svg /app/work/before.svg \
  --after-svg /app/output/schematic.svg --output /app/output/edit_audit.json
```

A byte-identical re-render from unchanged IR is the evidence that the tool is deterministic; a diff
limited to the intended ids is the evidence that the edit was scoped.

## 6. Audit and deliver

```bash
python /skills/weekly-skill/scripts/schematic_tool.py audit-design --ir /app/work/ir.json \
  --svg /app/output/schematic.svg --output /app/output/design_audit.json --strict
python /skills/weekly-skill/scripts/schematic_tool.py audit-result --case /input/case.json \
  --result /app/output/result.json --artifact-dir /app/output
```

Deliver the editable SVG, real PNG/PDF, the IR, `source_map.json`, `design_audit.json`,
`export_checks.json`, `visual_inspection.json`, `change_log.json`, `versions.json` and an updated
`result.json` whose every contract field is preserved and whose paths all exist.

## Failure handling

| Situation | Do |
|---|---|
| Source missing or unreadable | State what is missing; deliver the evidenced subset; mark partial |
| Structure ambiguous in the material | Draw the supported reading, list the alternative in `uncertainties` |
| IR validation fails | Fix the claim or the locator; never delete the evidence requirement |
| Design audit fails | Change the IR (size, grouping, label length), re-render; never lower thresholds |
| No renderer available | Keep the SVG, report the export as blocked, do not fabricate a preview |
| Canvas too small for the content | Reduce content to what the canvas can hold legibly, or report the conflict |
| Supplied source is raster only | Disclose that editability cannot be recovered; trace only evidenced additions |

## Bundled example and tests

`examples/synthetic/` is a **synthetic interface example, not a case and not a scientific claim**.
`python -m unittest discover -s /skills/weekly-skill/tests -v` exercises validation, deterministic rendering, the design
audit, scoped local edits and failure paths on invented data in temporary directories. A green run
is software evidence, not a case result.
