# Structural symbol library (pathway)

`assets/symbols.svg` contains neutral, editable structural glyphs for pathway figures. They encode **shape grammar only**; they never supply biological claims, entity identities, directions, or data. Source evidence and the case styling always override the defaults.

| Symbol ID | Intended use | Notes |
|---|---|---|
| `sym-compartment` | Cell, organelle, extracellular region | Label it with an evidenced compartment name. |
| `sym-membrane` | Explicit membrane boundary | A receptor spans it only when `integral_membrane` is sourced. |
| `sym-receptor` | Transmembrane or surface receptor | Position across the membrane; do not use for a soluble protein. |
| `sym-protein` | Single protein or molecule | Do not merge a family or complex into one circle. |
| `sym-complex` | Assembled multi-subunit complex | Keep subunits and complex visually distinguishable. |
| `sym-arrow-activation` | Positive regulation | Use only for a sourced activation/promotion edge. |
| `sym-inhibit` | Negative regulation | Terminal bar; never draw an arrowhead on an inhibition. |
| `sym-binding` | Binding without a sourced direction | Dashed line; do not imply activation. |
| `sym-transport` | Directed transport between locations | Name both locations; do not encode concentration by width without data. |
| `sym-legend-swatch` | Legend key | Keep the legend mapping identical to the drawing. |

## Use

1. Reference a symbol in the SVG with `<use href="#sym-protein" x="…" y="…" width="…" height="…"/>` (or `xlink:href`).
2. Inline the referenced definitions so the delivered SVG stays self-contained:

```bash
python "$SKILL_DIR/scripts/inline_symbols.py" \
  --svg /app/output/pathway.svg \
  --library "$SKILL_DIR/assets/symbols.svg" \
  --output /app/output/pathway.svg
```

3. Re-run `validate_svg.py` afterward. External library references are rejected; only used symbols are copied; customized symbols already present are never overwritten.
4. Set `color`/`fill`/`stroke` on the `<use>` or parent group to match the case palette. Do not let the library palette override a data encoding.

The library is synthetic scaffolding, not an official example, result, or biological evidence. If a symbol's shape would imply a claim the source does not support, draw a neutral shape instead.
