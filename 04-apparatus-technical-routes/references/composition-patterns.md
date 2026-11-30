# Apparatus and technical-route composition patterns

Choose the pattern that matches the source; do not invent a pipe, port, stage, or recycle path to make the page look complete.

## Pattern A — serial apparatus train
Lay out the main equipment left-to-right (or top-to-bottom), with each unit's inlet/outlet ports on the route side. Keep unit labels above and medium/condition labels below. Draw physical connections as plain lines and flows as directed arrows with medium labels. Keep the reading direction consistent.

## Pattern B — split/merge manifold
Use an explicit junction or splitter/combiner symbol; never branch a line at an arbitrary point. Label each branch and preserve its destination. Number process stages only when the source gives an order; otherwise use stage names without implied sequence.

## Pattern C — recycle/counterflow
Route recycle on a separate bus outside the main train, close the path visibly, and label the recycle medium and arrow direction. Do not hide a recycle line behind equipment. Keep connections and flows as separate concepts: a physical pipe can carry a flow in either direction.

## Pattern D — technical roadmap
Use horizontal phases or vertical work packages with a consistent time axis only when the source defines time. Distinguish completed/planned/optional states by label plus shape/pattern, not color alone. Keep dependencies as arrows and avoid mixing a Gantt axis with a free-form flow.

## Pattern E — multi-panel apparatus
Use a dominant overall schematic and bounded insets for a port detail, section, or operating state. Label every inset with its source and scale/zoom relation. Do not duplicate unit labels inconsistently.

## Visual grammar
- Ports sit on the owning unit's boundary and have a visible, uniquely identified anchor (`data-port-id` or stable `port-*` ID); flow arrows begin/end at those declared ports.
- Material, energy, and information use distinguishable line patterns and visible labels.
- A directed flow has a marker only at its `to` end; do not add an unexplained start arrow. Counterflow is a separate evidenced flow.
- Numbered steps use a single numbering convention; generated numbers are marked generated. Badge numbers match exactly through `data-step-number` or standalone text.
- Keep connections, flows, steps, labels, and legend on separate layers.

## Final check
1. Equipment names, counts, ports, connections, and directions match the source.
2. Split/merge and recycle paths are explicit and closed.
3. Stage order and numbering are sourced or marked generated.
4. Units, conditions, and medium labels are present where supplied.
5. Final-size labels do not collide; arrows remain readable in grayscale.
