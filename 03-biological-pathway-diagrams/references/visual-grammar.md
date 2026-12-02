# Visual grammar for evidence-bound pathway figures

This reference defines reusable defaults for `scripts/build_svg.py`. It is a drawing grammar, not biological evidence. The IR and its source locators decide which entities, directions, locations and data values exist; this file only decides how an already asserted statement is rendered. Visual mappings in the IR override the defaults below.

## 1. Readability rules

1. Choose one reading axis. A single pathway reads left to right; a receptor-to-nucleus sequence may read left to right across compartment panels. Do not alternate axes unless the source structure requires it.
2. Keep compartments as labeled panels, membranes as explicit bars, and membrane proteins on the membrane boundary. Do not place a receptor inside a compartment merely because its name sounds intracellular.
3. Separate branches by distinct source ports and vertical lanes. Keep feedback edges visibly returning to their source, not hidden behind a straight arrow.
4. Use redundant encodings for critical semantics: activation has both an arrowhead and a legend entry; inhibition has both a bar terminal and a legend entry. Color alone is insufficient.
5. Keep labels as editable `<text>`/`<tspan>`. Do not convert text to paths, and do not place a raster image behind a text-shaped hole.
6. Leave room for the legend, title and footnote. A crowded figure is a failed figure even when every node is technically present.

## 2. Entity shapes and fills

These defaults come from `KIND_STYLE` and are overridden by an entity mapping.

| Entity kind | Default shape | Default fill / stroke | Reuse note |
|---|---|---|---|
| `gene` | rectangle | amber / brown | Use for a gene, not automatically for its protein. |
| `transcript` | dashed rectangle | pale amber / brown | Preserve isoform/transcript identity. |
| `protein` | rounded rectangle | blue / dark blue | The most common nodal entity. |
| `protein_family` | double rounded rectangle | blue / dark blue | Keep a family collective; do not draw one member as the family. |
| `protein_complex` | hexagon | violet / dark violet | Do not decompose into subunits without evidence. |
| `receptor` | rounded rectangle | pink / dark rose | Place only according to its evidenced location. |
| `small_molecule` | ellipse | green / dark green | Do not imply protein identity from a label alone. |
| `metabolite` | hexagon | lime / olive | Use the actual metabolite name and source. |
| `ion` | circle | cyan / blue | Distinguish charge/species only if evidenced. |
| `lipid` | ellipse | yellow / ochre | A membrane lipid is not automatically a bilayer. |
| `carbohydrate` | hexagon | pale yellow / ochre | Preserve linkage or modification only if stated. |
| `cell_type` | panel or rounded container | slate | A cell type may contain compartments; do not imply a cell membrane unless asserted. |
| `cellular_structure` | dashed container | pale violet / violet | Use for a structure with an evidenced boundary. |

A mapping with `channel: "fill"`, `"stroke"`, `"shape"`, `"node_size"`, `"dash"` or `"opacity"` takes precedence for its `target_ids`. Numeric mappings are scaled only within their declared source domain; do not invent a palette or a range beyond that domain.

## 3. Edge semantics

| IR kind | Direction | Default terminal | Default line | Required visible cue |
|---|---|---|---|---|
| `activation` | source → target | filled arrow | green solid | Arrow + legend entry. |
| `inhibition` | source → target | bar | red solid | Bar + legend entry. |
| `binding` | normally undirected | no invented arrow | slate solid | Legend; a directed binding needs explicit evidence. |
| `modification` | source → target | arrow | blue dashed | Editable type text; optional evidenced site. |
| `transport` | source → target | arrow | teal thick | `data-from-location`, `data-to-location`, and endpoint labels. |
| `conversion` | source → target | arrow | violet solid | Do not use as a generic activation synonym. |
| `recruitment` | source → target | arrow | orange dashed | Distinct from activation. |
| `complex_formation` | per evidence | diamond | olive solid | Do not label as activation automatically. |

A categorical marker/dash/stroke mapping must have one legend item per domain value. A linear/log width mapping must use the source unit declared by the scale. The compiler applies mapping values to the edge but still validates the IR's kind–datum agreement.

## 4. Layout patterns

### Linear pathway

Use one rank per reaction stage. Place the first entity at the left, keep a consistent horizontal gap, and route edges between nearest rectangle ports. If two nodes overlap in x, route vertically rather than making a backwards horizontal segment.

### Branch

A branch begins at a shared origin with at least two evidenced outgoing edges. Give each branch its own vertical lane; do not stack two arrows from the same port. The branch itself is a topology statement, not an invitation to add missing outcomes. The IR branch record must be present.

### Feedback loop

Route the returning edge outside the forward lane, with a distinct path and a visible terminal. The loop's IR record must be closed and its sense must be `positive`, `negative` or `undetermined`; never infer a sign from line color. The compiler marks loop edges in the report but does not add a sign.

### Multi-compartment pathway

Use one panel per evidenced compartment. Place membrane entities on panel boundaries, and place integral receptors on the bar. Entities with only a `within` or side relation go inside the corresponding panel. Entities without a supported location are placed in a dashed “Location not asserted in IR” region, never silently assigned to a compartment.

## 5. Legend and data encoding

- Every mapping has a title and at least one legend item; every item has editable text and a graphical sample.
- The legend must describe the actual marker, dash, fill, size or opacity used in the figure. A legend sample with a different color from its edge is a defect.
- A numeric legend shows the actual source value and unit. Do not add significance, confidence, expression or time unless the IR has a value and unit with evidence.
- Keep `data-encoding-ids` on every mapped entity/edge and `data-mapping-id` on every legend item. These links make the figure reviewable and testable.
- A legend that runs off the canvas is a partial result: reduce the canvas contents, split the figure, or increase the requested canvas only if the task permits it.

## 6. Compiler usage and review

```bash
python scripts/build_svg.py /app/work/ir.json \
  --output /app/work/pathway.draft.svg \
  --report /app/work/layout_report.json
```

The compiler refuses invalid strict IR, stages the SVG, and self-validates the generated XML against the IR. It does not render a preview and does not inspect visual quality. After generation:

1. Open the SVG in a real viewer.
2. Check every label, edge direction, branch, feedback path, compartment boundary, membrane/receptor placement and legend sample.
3. Correct the SVG/IR for overlaps or misleading geometry.
4. Render final PNG/PDF with a renderer actually listed in `environment/resources.yaml`.
5. Run `validate_svg.py` on the final SVG and real exports.
6. Update `result.json`, `versions.json`, `change_log.json` and `export_checks.json` with actual artifacts and limitations.

## 7. Limits

The compiler has no biological knowledge and no hidden case answers. It cannot decide whether an entity is a gene or protein, whether an interaction is activation or inhibition, whether a location is nuclear or cytosolic, or whether a data encoding is scientifically appropriate. Those decisions require source evidence and, when ambiguous, an uncertainty record or human confirmation.
