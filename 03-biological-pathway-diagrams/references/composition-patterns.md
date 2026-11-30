# Biological pathway composition patterns

Use these as layout recipes after the entity/edge IR is evidence-bound. They do not add biological claims.

## Pattern A — membrane receptor to cytosolic cascade
Place the extracellular compartment at the top, the membrane as a thin explicit boundary, and the cytosol below. Draw an integral receptor spanning the membrane only when the source supports it. Route ligand binding to the receptor without an activation arrow unless activation is stated. Put the cascade in one reading direction and route feedback on a separate lower/upper path.

## Pattern B — compartment-to-compartment transport
Draw each compartment as a labeled closed container. Put the transporter on the boundary and show the transported species on both sides only when the source does. Use a directional transport arrow with the source and destination locations named; do not turn concentration differences into arrow width without data.

## Pattern C — complex assembly and modification
Distinguish subunits, family members, and the assembled complex. Use containment/adjacency for assembly, a labeled modification mark for phosphate/acetylation/etc., and a separate binding line without an invented direction. Do not merge a family into one member or label a complex as a protein.

## Pattern D — branching and feedback
Keep parallel branches visibly separate and merge only at an evidenced node. Preserve every feedback edge; route it as a closed path with a clear direction. Use an inhibition bar for negative feedback and an arrow for positive feedback only when the sign is sourced; otherwise mark the sign undetermined.

## Pattern E — multi-panel mechanism
Use one dominant mechanism panel and put legends, conditions, or a detail inset in bounded secondary areas. Keep entity labels identical across panels. Do not repeat the same entity with a different species/name unless the source distinguishes the state.

## Visual grammar
- Activation: open arrowhead; inhibition: terminal bar; binding: line without an arrow unless direction is sourced; modification: labeled mark; transport: arrow with locations; conversion: arrow with substrate/product labels.
- Use color plus shape/line style. Never rely on red/green alone.
- Keep compartments and membranes on separate layers; keep entity, edge, label, and legend groups distinct.

## Final check
1. Gene/transcript/protein/family/complex/species are not conflated.
2. Every edge has the right type, direction, endpoints, and source locator.
3. Branches and feedback remain visible and closed.
4. Compartments, membranes, receptors, and transport routes agree with the source.
5. A final-size render is legible and no label/arrow collides.
