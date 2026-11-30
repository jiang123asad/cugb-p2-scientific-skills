# Structural symbol library (graphical abstract)

`assets/symbols.svg` contains neutral, editable structural glyphs for one-page abstracts. They encode **page grammar only**; they never supply a question, method, result, unit, or conclusion.

| Symbol ID | Intended use | Notes |
|---|---|---|
| `sym-panel` | Panel frame | Keep the core-result panel dominant by area. |
| `sym-step-badge` | Panel number or sequence badge | Add editable text separately. |
| `sym-arrow` | Reading-path arrow | Direction must match the declared reading order. |
| `sym-result-bar` | Quantitative bar | Provide real axis, scale, unit, and legend from the source. |
| `sym-axis` | L-shaped axis | Label ticks and units; do not invent a scale. |
| `sym-legend-item` | Legend key | Keep it identical to the visual encoding. |
| `sym-conclusion-bracket` | Conclusion span bracket | Use only when the bracket communicates grouping, not emphasis. |

## Use

1. Reference a symbol with `<use href="#sym-panel" x="…" y="…" width="…" height="…"/>`.
2. Inline used definitions so the delivered SVG stays self-contained:

```bash
python "$SKILL_DIR/scripts/inline_symbols.py" \
  --svg /app/output/graphical_abstract.svg \
  --library "$SKILL_DIR/assets/symbols.svg" \
  --output /app/output/graphical_abstract.svg
```

3. Re-run `validate_svg.py`. External references are rejected; existing customized symbols are preserved.
4. A schematic glyph must never masquerade as a measured quantitative mark. Use `sym-result-bar`/`sym-axis` only with evidence-backed values and units.

The library is synthetic scaffolding, not an official case, result, or research evidence.
