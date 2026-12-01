# Structural symbol library (apparatus)

`assets/symbols.svg` contains neutral, editable structural glyphs for apparatus and technical-route figures. They encode **equipment and route grammar only**; they never invent a component, port, connection, flow, or stage.

| Symbol ID | Intended use | Notes |
|---|---|---|
| `sym-unit` | Generic apparatus unit with inlet/outlet stubs | Ports exist only where the source describes them. |
| `sym-pump` | Pump | Do not use for a passive vessel. |
| `sym-vessel` | Vessel or tank | Label medium/condition only when sourced. |
| `sym-valve` | Valve or flow-control element | Keep orientation consistent with the route. |
| `sym-junction` | Split/merge junction | Never branch a line at an arbitrary point. |
| `sym-flow-arrow` | Directed material/energy/information flow | Direction must match the IR flow, not merely the pipe. |
| `sym-recycle-arrow` | Recycle or counterflow path | Close the path visibly; label the medium. |
| `sym-step-badge` | Step number or stage badge | Add editable text separately. |
| `sym-port` | Named port marker | Place on the owning unit's boundary. |

## Use

1. Reference a symbol with `<use href="#sym-flow-arrow" x="…" y="…" width="…" height="…"/>`.
2. Inline only used definitions so the delivered SVG is self-contained:

```bash
python "$SKILL_DIR/scripts/inline_symbols.py" \
  --svg /app/output/figure.svg \
  --library "$SKILL_DIR/assets/symbols.svg" \
  --output /app/output/figure.svg
```

3. Re-run `validate_svg.py`. External references are rejected; existing customized symbols are preserved.
4. Connections and flows are separate concepts: a physical connection can exist without a directed flow only when the IR says so. A `sym-port` instance still needs a stable outer `port-PORT_ID` group, source IDs and an explicit boundary anchor matching the IR position. A flow symbol or marker points along the declared from/to path; never rotate a glyph merely to compensate for reversed endpoint data.

The library is synthetic scaffolding, not an official case, result, or experimental evidence.
