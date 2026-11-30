# Relationship-schematic composition patterns

These are reviewed starting points, not evidence. Choose a pattern from the source structure; never force a source into a pattern.

## Pattern A — containment map
Use when the source states whole–part or compartment membership. Draw a closed parent boundary, place every child fully inside, and label the boundary. Do not add flow arrows between parent and child. Keep sibling groups aligned. Use a legend only when color/shape carries a category.

## Pattern B — parallel lanes
Use for co-occurring processes, alternatives, or conditions without asserted order. Align lanes on a shared axis; use undirected guides or whitespace, never arrows that imply sequence. Put shared labels outside lanes and keep lane headings in one type size.

## Pattern C — causal chain with feedback
Use for activation/inhibition cascades. Place the main chain left-to-right or top-to-bottom, put feedback on a separate routed path, and terminate inhibition with a bar. Keep activation and inhibition distinguishable in grayscale through marker shape and line style. Label only sourced mechanisms; unresolved edges stay visibly uncertain.

## Pattern D — temporal sequence
Use when the source explicitly orders events. Use a time axis or numbered stages, not merely paragraph order. Put time labels/units only when sourced. Keep duration (if shown) proportional only when the source supplies durations; otherwise label the diagram as schematic.

## Pattern E — composite mechanism
Use for a mechanism with an inset, detail view, or before/after state. Keep one dominant main view; place the inset in a bounded panel and connect it with a clear zoom/selection cue. Do not duplicate entities with different labels unless the source distinguishes states.

## Layout and typography floor
- Design for the requested final width; verify at 85 mm single-column or 178 mm double-column when the task uses journal widths.
- Keep primary text at 7–9 pt final size, never below 7 pt; use at most three visible type sizes and two families.
- Use 0.8–1.4 pt strokes for ordinary rules; keep arrowheads visibly larger than the stroke.
- Prefer 3–5 semantic hues plus neutrals; no decorative gradients, glow, or shadows.
- Use at least one non-color cue for activation/inhibition, containment, and uncertainty.

## Final composition check
1. Every entity and relation maps to a source locator.
2. Every relation uses the correct visual grammar (containment/parallel/upstream/causal/temporal).
3. No arrow reverses direction, no label collides, and no node is clipped at final size.
4. Legend, labels, units, and panel numbers are complete and consistent.
5. Text remains editable; layers and stable IDs survive a targeted edit.
