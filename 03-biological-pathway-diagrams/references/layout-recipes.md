# Reusable layout recipes for editable pathway SVG

These are geometry and readability aids only. They supply **no biological identities, interactions, directions, locations, quantities, or conclusions**. Build and strictly validate the evidence-bound IR first. Manual layout is the default; these recipes neither require nor implement automatic layout. Adapt every suggestion to the requested canvas, actual labels, available fonts, and source-preserving edit constraints.

## 1. Shared grid and spacing

- Establish a declared `viewBox` first. Choose a base grid such as 8 or 10 viewBox units, then snap major node centers, compartment boundaries, label baselines, and connector bends to multiples of it. A grid is a consistency aid, not evidence.
- As starting ranges for a medium canvas, use outer margins of 48–72 units, 96–160 units between successive node columns, 80–128 units between parallel node rows, and at least 24–40 units of clear space around an edge label. Reduce or increase these only after measuring actual content.
- Size each node from its visible label and marker clearance, not from an arbitrary icon. Keep at least 12–20 units of internal horizontal padding and 8–14 units above/below a single-line label. Reserve terminal space so an arrow or bar does not cover text.
- Keep unrelated nodes at least one clear grid band apart. Do not resolve crowding by silently dropping branches, cropping, or shrinking below the requested legibility/font requirements.
- Place nodes before routing edges. Keep a simple coordinate ledger for node bounds, connection ports, compartment bounds, connector lanes, and legend bounds so every route can be reviewed.
- Preserve stable IDs and the required named layers. Geometry helpers may propose coordinates, but a reviewer must be able to adjust each group without regenerating the scientific graph.

## 2. Labels and text wrapping

- Use real `<text>` and `<tspan>` elements. Wrap by rendered/measured width where a font-aware tool is available; otherwise use a conservative estimate and verify the real render. Do not assume a fixed character count fits every font or language.
- Prefer two or three deliberate lines over one clipped line. Break at semantic word boundaries; do not split identifiers, accession-like strings, numeric values, or units merely to fit. Keep a value and its unit on the same line when possible.
- Use consistent line height, approximately 1.15–1.35 times the actual font size, and center multiline labels as a block rather than as independent guesses.
- Put long edge labels in a clear lane beside the route, with a small white/canvas-colored backing only if it does not obscure another statement. Keep modification labels close to their own edge.
- Check every wrapped label in both PNG and rendered PDF. Font substitution can change width even when SVG XML is valid.

## 3. Linear cascade

**Use only when the IR supplies an ordered path.** Arrange the main path left-to-right or top-to-bottom according to the requested reading direction.

1. Put successive node centers on one shared grid line when no compartment boundary intervenes.
2. Keep forward edges straight or use one consistent orthogonal style. Avoid unnecessary bends that make order ambiguous.
3. Place edge labels on the same relative side of the main route, leaving a separate free lane for later feedback or branch connectors.
4. If a long path must wrap, use a deliberate row/column break and a clearly directed connector; do not snake back in a way that reverses apparent reading order.
5. Stop connectors at node boundaries. Activation uses the declared arrow terminal; inhibition uses the declared bar terminal; neither terminal should point into empty space.

## 4. Parallel branches and convergence

**Use only for evidenced branch/convergence topology.**

- Put the branch origin in a stable split column/row. Allocate one lane per outgoing path before drawing connectors; a starting vertical separation of 80–120 units is often readable on a medium canvas.
- Keep sibling branches visually parallel where practical, but do not imply equivalence, stoichiometry, strength, or simultaneity through symmetry.
- Route each outgoing connector from a distinct port or with distinct short segments. A shared trunk must not make separate IR edges look like one unsupported edge.
- At convergence, preserve separate incoming routes until the evidenced target. Do not add a junction node or combine arrows unless that structure exists in the IR.
- Avoid branch crossings by changing lane assignment or moving whole subtrees. If a crossing is unavoidable, use a clear gap/jump convention consistently and verify that it cannot be read as a new interaction.
- Compare every visible divergence and convergence with `topology.branches` and the edge list.

## 5. Feedback loops

**Use only for a closed directed cycle declared in `topology.feedback_loops`.**

- Keep the forward/main path on its normal grid and reserve an outer return lane for feedback. Route the return around node labels and branch lanes rather than through the main cluster.
- Use orthogonal or smooth routes consistently, with enough bend radius/spacing to show the complete closed path. The visual loop must correspond to the ordered IR cycle.
- Place the terminal marker at the evidenced semantic target. `source_to_target` uses `marker-end`; an explicitly supported `target_to_source` serialization uses `marker-start`. Do not add a blanket prohibition on reverse serialization, but never let geometry reverse the IR meaning.
- Do not remove a feedback edge merely to make layout acyclic. Do not close a visual loop that is absent from the IR.
- Show positive/negative sign only when supported. `undetermined` must not acquire an invented plus/minus annotation.
- Inspect the final render at normal viewing size to ensure the return route, direction, and terminal remain visible and are not confused with a parallel branch.

## 6. Multiple compartments, membranes, and transport

**Draw only locations and relations supported by the IR.**

- Draw compartments as labeled containers with enough header/padding space that labels do not overlap contained nodes. Keep a consistent gap between nested boundaries and child content.
- Represent a membrane as an explicit band/boundary with a stable ID. A starting band thickness of 16–28 units may be adjusted to canvas scale; thickness has no quantitative meaning.
- An `integral_membrane` entity may cross the band only when supported. A `membrane_associated` entity should contact the supported side without appearing to span it. A `within` entity stays inside its container and must not accidentally intersect a boundary.
- Keep side labels outside connector lanes. Do not infer extracellular/cytosolic/nuclear orientation from canvas position or receptor naming.
- For transport, place the evidenced source and target states in their declared locations and connect `from_location` to `to_location` consistently with the IR. Cross a membrane at a clear, approximately perpendicular segment; avoid crossing at a crowded node or label.
- Put `data-from-location` and `data-to-location` on the transport edge group exactly as in the IR. Check that the visible origin, destination, marker, and declared endpoints all agree.
- Multiple membranes need separate lanes and labels. Do not merge compartments for visual simplicity.

## 7. Connector routing and terminal geometry

- Prefer direct segments for short relations and orthogonal routes for dense diagrams. Maintain at least 12–24 units between unrelated parallel connectors and more where labels or wide strokes intervene.
- Use explicit connection ports on node boundaries. Keep terminal markers outside node fills and prevent marker scaling from hiding the target border.
- Use the IR marker semantics: activation arrow, inhibition bar, no invented terminal on undirected binding, and resolved internal `url(#id)` references. Reuse markers only when their semantics and visual mapping match.
- Route labels before finalizing nearby bends. Avoid diagonal segments that cross compartment labels, small acute-angle approaches, and paths that pass through unrelated nodes.
- Geometry may change for readability; scientific source/target, direction, kind, and evidence may not change without an evidenced IR/change-log update.

## 8. Quantitative and categorical legends

**Legend content must come from actual IR data and `visual_mappings`; these rules govern presentation only.**

- Reserve a legend region outside the mechanism’s connector lanes. Align swatches and labels to the same grid, with roughly 12–20 units between swatch and text and 8–14 units between rows.
- For categorical mappings, use one discrete swatch per actual domain value. Match the target’s marker, stroke, dash, width, fill, shape, or size exactly; keep labels and values aligned with their data records.
- For linear/log mappings, show the actual scale type, source unit, and in-domain endpoints/ticks required by the task. Do not manufacture intermediate observations or imply measurements at legend ticks. A log scale must be identifiable as such.
- Preserve redundant non-color cues for critical mechanism distinctions. Check grayscale/legibility where relevant; do not use color alone to rescue an ambiguous terminal.
- Keep numeric formatting consistent and faithful to source precision requirements. Never add units, significance, confidence, conditions, or times to make the legend appear complete.
- Ensure every mapped target has `data-encoding-ids`, every legend item has its mapping ID and editable label, and no unused decorative swatch looks like data.

## 9. Final geometry and render checklist

1. Re-run strict IR validation and SVG/IR validation after the last geometry or label change.
2. Confirm canvas literals, `viewBox`, aspect ratio, requested pixel/physical dimensions, and DPI.
3. Check node bounds, multiline labels, ports, and marker terminals for clipping/overlap at actual export size.
4. Trace every edge from semantic source to target; verify activation/inhibition terminals, branches, closed feedback, compartment membership, membrane placement, and transport endpoints against the IR.
5. Compare every legend swatch, value, unit, scale, and mapping with actual target appearance and data.
6. Inspect the real PNG and rendered PDF pages, not only SVG XML or file signatures. Record font fallback/tofu, color/line-width changes, residual collisions, and edit fidelity.
7. Export both formats from the same final SVG. Mock-renderer tests and validator success do not replace real-renderer export or visual inspection.
