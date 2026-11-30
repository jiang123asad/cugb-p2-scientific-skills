# Chart composition and data-encoding playbook

Use this after the source table is frozen and before drawing. The source decides the chart; never choose a chart that the data cannot support.

## Chart selection
| Source structure | Use | Avoid |
|---|---|---|
| Categories with one measure | vertical/horizontal bars | pie charts with many slices |
| Ordered time/sequence | line or point-line | bars implying independent categories |
| Two continuous measures | scatter | connecting points without an order |
| Matrix of categories × categories | heatmap | 3-D bars or area distortion |
| Distribution with supplied summaries | box/violin only if the source defines them | inventing quartiles/SD from raw-looking images |
| Part-to-whole with a real total | stacked bar/100% bar | pie with non-exhaustive categories |

## Encoding rules
- Bars start at zero unless the task explicitly requires a truncated axis; if truncated, disclose it.
- Use one value axis unless the source defines a dual-axis relationship; do not invent a second axis.
- Put units in the axis title or tick label exactly as sourced; preserve multipliers (×10³, %, mM).
- Map category order, series order, color, marker, hatch, and legend in one table. A color without a legend is a defect when it encodes a category.
- Error bars require the source's stated meaning (SD, SEM, CI, range). Direction, cap, and n must match; otherwise omit and disclose.
- Significance marks require a supplied test and level; never infer stars from visual distance.
- Label values only where the task asks or where exact readout matters; do not clutter every mark.
- For heatmaps, keep a labeled colorbar with units/domain; use a perceptually ordered palette and do not imply a category scale for continuous values.

## Composition patterns
- **Single panel:** title/caption, plot, axis labels, legend, source note.
- **Small multiples:** shared scales where comparison is intended; repeat units once per row/column; consistent category order.
- **Inset:** use for a detail or residual, not to hide a broken main panel; bound it and state its scale.
- **Source edit:** preserve the original SVG IDs and geometry outside the requested marks; update the data/mapping first, then regenerate geometry, then rerender.

## Final data check
1. Every visible mark maps to a source cell/value and back.
2. Ticks, scale type, units, and multiplier headings agree with the source.
3. Category and legend order agree with the mapping table.
4. Error bars and significance marks have supplied definitions.
5. The SVG contains editable text and stable mark groups; PNG/PDF come from the final SVG.
