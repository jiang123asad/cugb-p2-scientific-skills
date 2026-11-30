# Synthetic minimal example (not an official case or result)

All names and statements in this directory are invented solely to exercise the interface. `source.txt` is synthetic training material; `case.json` and `ir.json` demonstrate the contract, not biological knowledge. No score, benchmark result, or official-case output is included.

From the Skill directory, run:

```bash
# Run from the installed Skill directory; no fixed /skills path is assumed.
SKILL_DIR="$(python -c 'from pathlib import Path; print(Path("SKILL.md").resolve().parent)')"
TOOL="$SKILL_DIR/scripts/schematic_tool.py"
WORK="$(mktemp -d)"
python "$TOOL" init-result --case "$SKILL_DIR/examples/synthetic/case.json" --output "$WORK/result.json"
python "$TOOL" validate-ir --ir "$SKILL_DIR/examples/synthetic/ir.json"
python "$TOOL" render --ir "$SKILL_DIR/examples/synthetic/ir.json" \
  --out-dir "$WORK/output" --stem schematic --renderer auto
python "$TOOL" audit-design --ir "$SKILL_DIR/examples/synthetic/ir.json" \
  --svg "$WORK/output/schematic.svg" --output "$WORK/output/design_audit.json" --strict
python "$TOOL" verify-rerender --ir "$SKILL_DIR/examples/synthetic/ir.json" \
  --svg "$WORK/output/schematic.svg" --output "$WORK/output/rerender_check.json"
```

For a local `audit-result` demonstration, copy `$WORK/result.json` and fill its example fields with the generated artifact paths, set `case_id` to `synthetic-minimal`, set `status` to `complete`, clear the initialization uncertainty, and add any renderer/font warnings as `rendering_limitation` entries. Then run:

```bash
python "$TOOL" audit-result --case "$SKILL_DIR/examples/synthetic/case.json" \
  --result "$WORK/result.json" --artifact-dir "$WORK/output"
```

Expected checks are qualitative structural assertions: validation exits zero; SVG parses and contains the nine named layers and stable element IDs; PNG has the declared dimensions; PDF has valid header/xref/EOF; the export audit contains all three real artifact hashes and one export record per element; design/rerender audits pass. If no high-fidelity renderer is installed, fallback typography warnings are expected and remain disclosed. Tampering with a source quote, changing an endpoint to an unknown ID, deleting a required result field, introducing overflow/collisions/low contrast, or editing without a version increment must cause a nonzero validation/audit result.

Run the executable synthetic regression suite from the Skill directory:

```bash
python -m unittest discover -s "$SKILL_DIR/tests" -v
```

A source-preserving edit changes only a sourced label/relation and its version/change record in a copied IR, retains unchanged IDs/layout/source refs, rerenders, and passes `audit-edit`. Do not edit `source.txt` to make an assertion agree with the diagram. The test suite uses only temporary directories and the invented fixture above.
