---
name: apparatus-technical-routes
description: >-
  Draw apparatus, instrument and technical-route figures: numbered components with real connection
  ports, media and signal flows with direction and labels, process stages, sampling points and
  legend, as layered editable SVG plus real PNG/PDF. Use when a task supplies an experimental setup,
  instrument chain, fabrication flow, pipeline or protocol and asks for a schematic of the apparatus
  or the technical route. Do not use for statistical charts, molecular pathway semantics, or free
  illustration with no equipment/flow claim.
---

# Apparatus and technical-route figures

These figures are read as instructions: what connects to what, in which direction, through which
port, at which stage. The common failure is a picture that looks like a lab but cannot be followed —
lines that stop at a box edge with no port, flows that cross without a hop, stages that are implied
rather than labelled.

Read [references/apparatus-drawing-contract.md](references/apparatus-drawing-contract.md) before
drawing. It fixes the grid, the port geometry, the flow routing rules and the label placement that
`scripts/audit_layout.py` checks. Freehand SVG that ignores it will fail the audit, and correctly so.

## 1. Contract and inventory

```bash
mkdir -p /app/work /app/output
python /skills/weekly-skill/scripts/update_result.py --case /input/case.json --result /app/output/result.json \
  --patch /app/work/initial_patch.json --initialize \
  --contract-snapshot /app/work/output_contract.snapshot.json
```

`--initialize` writes the first honest `partial` result with the exact `case_id` and every original
`output_contract` field; `--contract-snapshot` keeps the untouched contract for later comparison.
Read `/input/task.md`, `/input/case.json`, `environment/resources.yaml`, the protocol/paper, and any
supplied drawing or photo of the rig. Inventory each source with path, bytes, SHA-256 and role.

## 2. IR: components, ports, flows, stages

Build `ir.json` (schema enforced by `scripts/validate_ir.py`):

- **components** — id, label, kind (`instrument`, `vessel`, `sensor`, `pump`, `valve`, `computer`,
  `sample`, `waste`, `stage`, `annotation`), evidence locator, and for anything with connections, a
  **port list** (name + side).
- **connections** — from `(component, port)` to `(component, port)`, with `medium` (liquid, gas,
  signal, data, power, light), `direction`, an optional label (flow rate, temperature, voltage) with
  its unit, and the evidence locator.
- **stages** — ordered process steps when the figure is a route rather than a rig, with the entry and
  exit conditions.
- **annotations** — the claims that are not geometry: a bracket over a sub-assembly, a sampling
  point, a temperature, a legend item.

Rules that carry the score:

1. **A connection has two real endpoints.** `A → B` without ports is a line; `A.out → B.in` is a
   connection a reader can follow and a reviewer can check against the protocol.
2. **Direction is a claim.** Flow arrows point the way the medium moves; data arrows point from
   instrument to acquisition. Do not reverse one to make the layout tidier.
3. **Every value keeps its unit and its locator.** "37 °C", not "37"; the page and table it came from.
4. **A component you cannot identify stays unidentified.** Draw it as a generic module labelled with
   the source's own words, and record the gap.

## 3. Render with the engine, then validate three contracts

```bash
python /skills/weekly-skill/scripts/validate_ir.py /app/work/ir.json --strict
python /skills/weekly-skill/scripts/render_route.py render --ir /app/work/ir.json \
  --svg /app/output/apparatus.svg --report /app/output/layout_report.json --strict
python /skills/weekly-skill/scripts/validate_svg.py /app/output/apparatus.svg --ir /app/work/ir.json \
  --expect-width 1200 --expect-height 800 \
  --png /app/output/apparatus.png --pdf /app/output/apparatus.pdf
python /skills/weekly-skill/scripts/audit_layout.py --svg /app/output/apparatus.svg --ir /app/work/ir.json \
  --kind apparatus --report /app/output/layout_audit.json --strict
```

The renderer owns the geometry and satisfies all three contracts at once:

| Contract | What it checks |
|---|---|
| `validate_ir.py --strict` | entity/port/connection/flow coherence: a flow's endpoints must be its connection's endpoints, a source port must be `out`/`bidirectional`, a split needs `cardinality: many`, a directed cycle needs an explicit `recycle` flow |
| `validate_svg.py --ir` | layer and group naming, `data-source-ids`, exact labels, every port group nested in its entity and its label visible, `data-crosses-subsystem` |
| `audit_layout.py --kind apparatus --strict` | port anchors on the boundary and matching any declared `position`, connection endpoints coincident with their named ports, no route through an unrelated component, exactly one arrowhead per directed flow |

What the renderer decides, so you do not have to: column rank from the connection graph (cycles
broken at the back edge), component size from the label and role, port sides from the partner's
direction, orthogonal routing with a return path that travels outside the equipment band, medium
encoded as colour **and** dash, a legend generated from what is drawn, and a step rail when `steps`
exist.

What you still decide, and must get right in the IR:

1. **Every physical entity needs at least one port**, with a real `direction`. An unresolved
   direction is not drawable, and the validator says so.
2. **`flow.from` / `flow.to` must equal the connection's two endpoints.** A flow that disagrees
   with its own connection is a contradiction, not a style choice.
3. **Medium and channel carry meaning.** `material` for bulk transfer, `energy` for power/heat,
   `information` for signal/data; `channel` adds the line style. Do not label a pressure line as
   bulk material flow — the validator rejects that specific claim.
4. **`crosses_subsystem: true`** on any connection between subsystems, and keep `subsystem` filled.
5. **Steps are the route.** `number` is the reading order, `depends_on` must point at an earlier
   step, `on_failure` names the recovery step, and a `decision` step needs its `condition`.
6. **`port.position` is optional.** Leave it out and the engine places the port on the facing side;
   set it only to pin geometry that the source fixes, because the audit will hold the SVG to it.

## 4. Look at the figure

Open the PNG and the PDF page. The three validators cannot see these:

- Can you trace one medium from source to sink without guessing?
- Do the arrows enter at a port, and does every port have a reason to exist?
- Is the return path obviously a return path, not a second feed?
- Does the step rail read left-to-right with arrows between stages, and is the failure branch
  visibly dashed and separate?
- Are the port labels legible, or do they merge into the component label?
- Would the figure survive being printed at column width?

Write `visual_inspection.json` with the artifacts you opened and what you saw, including defects you
did not fix and why.

If no SVG renderer is installed, `python /skills/weekly-skill/scripts/layout_proof.py <svg> <png>` rasterises the figure
with text drawn as measured blocks. It proves layout, never typography: name its output
`apparatus.layout-proof.png` and never ship it as the requested export.

## 5. Edits

```bash
python /skills/weekly-skill/scripts/edit_svg.py /app/output/apparatus.svg /app/work/edit_plan.json \
  /app/output/apparatus.v2.svg --change-log /app/output/change_log.json
```

`edit_svg.py --list` prints every addressable native object first, so an edit targets a real id
rather than a guessed one. Each plan entry states the target id, the before/after value, the
rationale and the evidence. Unaffected objects must come out byte-identical. When the change is a
component, port or flow, edit the IR and re-render instead — then the diff should be limited to the
affected groups.

## 6. Audit and deliver

Generate a drawing index after final SVG edits, using the accepted IR as input.
It lets a reviewer trace each visual ID back to the source and check port ownership,
flow direction, and step dependencies without searching the whole figure.
The report compares the rendered source IDs with the ledger. Inspect the
reported arrow markers against the expected direction and connection geometry.

```bash
python /skills/weekly-skill/scripts/route_index.py --ir /app/work/ir.json \
  --svg /app/output/apparatus.svg --report /app/output/route_index.json
```

```bash
python /skills/weekly-skill/scripts/verify_exports.py /app/output/export_checks.json --require-visual
python /skills/weekly-skill/scripts/check_result.py --case /input/case.json --result /app/output/result.json \
  --artifact-dir /app/output --require apparatus.svg --require apparatus.png \
  --require apparatus.pdf --require layout_audit.json
```

Deliver the layered SVG, real PNG/PDF, `ir.json`, `source_map.json`, `layout_audit.json`,
`export_checks.json`, `visual_inspection.json`, `change_log.json`, `versions.json`, and `result.json`
with every contract field preserved.

## Failure handling

| Situation | Do |
|---|---|
| Component identity unclear | Draw a generic module with the source's own label; record the uncertainty |
| Port list unknown | Draw the connection at the nearest evidenced side and mark it inferred |
| Conflicting flow direction between sources | Keep both readings in `uncertainties`; draw the better-evidenced one |
| Symbol missing from the library | Draw a simple evidenced primitive; never fake a manufacturer icon |
| Layout audit fails | Move components on the grid, re-route at ports, shorten labels; never shrink below the type floor |
| Renderer unavailable | Keep SVG, report the blocked export, mark partial |

## Bundled examples and tests

- `examples/synthetic_minimal.json` — the smallest possible interface: two components, one flow.
- `examples/synthetic_perfusion.json` — a six-component rig with a recycle loop, a signal line, a
  four-step route and a failure branch; its rendered output is `examples/synthetic_perfusion.svg`.

Both are **synthetic interface examples, not cases and not apparatus claims**.

```bash
python /skills/weekly-skill/scripts/render_route.py render --ir /skills/weekly-skill/examples/synthetic_perfusion.json \
  --svg /tmp/example.svg --report /tmp/example.json --strict
python -m unittest discover -s /skills/weekly-skill/tests -v
```

The suite covers IR validation, deterministic rendering, port anchoring, one-arrowhead flows,
return-path routing, the step rail, the layout audit and honest export failure. Passing is software
evidence, not a case result.
