# Apparatus and technical-route composition patterns

Choose the pattern that matches the source; do not invent a pipe, port, stage, or recycle path to make the page look complete.

## Physical setup versus operating workflow

Use separate named panels/layers when the workorder needs both. The setup shows instrument, sample, environment and control objects with named boundary ports; the workflow shows operations, decisions, branch/merge points, terminal and failure states. Link the two through stable entity/step IDs, not by redrawing a temporal dependency as a pipe. For every channel read forward from supply/sample to destination and backward from destination to source, checking medium, direction, label, condition and units. Pressure-sense, signal, optical-beam and temporal routes remain distinct from bulk material transport.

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
- Ports sit on the owning unit's boundary at declared coordinates; connections and flow arrows begin/end at those exact named ports.
- A directed flow path follows IR `from`→`to` and carries one local `marker-end`; a crossing without a shared declared port is not a junction.
- Material/bulk, pressure, energy, signal/information, and beam routes use distinguishable line patterns and visible labels; pressure lines do not imply bulk flow.
- Cross-subsystem paths use explicit source-bound waypoints and never cross unrelated equipment.
- Decision conditions and failure targets are visible; failure/retry routes are not silently converted to normal chronological dependencies.
- Numbered steps use a single numbering convention; generated numbers are marked generated.
- Keep connections, flows, steps, labels, and legend on separate layers.

## Final check
1. Equipment names, counts, ports, connections, and directions match the source.
2. Split/merge and recycle paths are explicit and closed.
3. Stage order and numbering are sourced or marked generated.
4. Units, conditions, and medium labels are present where supplied.
5. Final-size labels do not collide; arrows remain readable in grayscale.
