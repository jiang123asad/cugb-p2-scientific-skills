# Biological mechanism and pathway diagrams Skill

An evidence-bound Skill for generating or editing biological mechanism/pathway figures with an editable SVG source, source locators, semantic edge types, explicit compartments/membranes, data-driven legends, and real PNG/PDF exports.

The Skill is designed for a fixed scientific drawing workorder. It does not carry hidden case answers, infer missing biology, or fabricate source locators, measurements, renderer status or visual inspections.

## Quick start

```bash
# 1. Read /input/task.md, /input/case.json and actual resources; save an honest partial result first.
python scripts/result_bootstrap.py --case /input/case.json --output /app/output/result.json

# 2. Build and strictly validate the evidence-bound IR.
python scripts/validate_ir.py /app/work/ir.json --strict

# 3. Compile an editable SVG draft from that IR.
python scripts/build_svg.py /app/work/ir.json \
  --output /app/work/pathway.draft.svg \
  --report /app/work/layout_report.json

# 4. Inspect and revise the SVG, then validate the final SVG and real exports.
python scripts/validate_svg.py /app/output/pathway.svg \
  --ir /app/work/ir.json --png /app/output/pathway.png --pdf /app/output/pathway.pdf \
  --expect-width "$REQUESTED_WIDTH" --expect-height "$REQUESTED_HEIGHT"
```

Use the exact width/height literals from the actual task, not the example values. `build_svg.py` accepts `--width` and `--height` when the requested canvas differs from the IR canvas.

## What is included

| Path | Purpose |
|---|---|
| `SKILL.md` | Trigger conditions, runtime contract and complete workflow. |
| `references/method.md` | IR schema, location/edge semantics, SVG contract and validation rules. |
| `references/visual-grammar.md` | Reusable entity/edge shapes, layout patterns, legend rules and compiler limits. |
| `scripts/validate_ir.py` | Strict stdlib validator for entity identity, evidence, topology, mappings and uncertainty. |
| `scripts/validate_svg.py` | SVG/IR binding validator plus real PNG/PDF container checks. |
| `scripts/build_svg.py` | Deterministic IR-to-editable-SVG compiler with panels, membranes, branches, feedback paths and legends. |
| `scripts/result_bootstrap.py` | Atomic early `result.json` initialization preserving output-contract names and JSON types. |
| `examples/synthetic_minimal.json` | Clearly marked fictional interface example, not a case or biological claim. |
| `examples/synthetic_generated.svg` | Compiler output for the synthetic example, also not a formal result. |
| `tests/` | Standard-library synthetic tests for the compiler and result bootstrap. |

## Design principles

- **Evidence first.** Every asserted entity, location, edge, mapping and datum carries a revisit-able source locator. Ambiguity remains in `uncertainties`; it is never resolved by plausibility.
- **Semantics before decoration.** Activation, inhibition, binding, modification, transport, conversion, recruitment and complex formation use distinct terminals/styles and legend entries.
- **Editable by construction.** Named layers and groups, stable IDs, real `<text>` labels, vector primitives, marker references and mapping links are generated directly.
- **Deterministic drafting.** Given the same validated IR, the compiler produces the same SVG bytes; output is staged and self-validated before replacement.
- **Honest failure.** Invalid IR, missing locations, unsupported rendering, missing fonts or failed exports are reported; no blank preview or invented success is substituted.

## Compiler behavior

`build_svg.py`:

- refuses IR that fails strict validation;
- preserves the IR canvas and exact root width/height, or accepts explicit overrides;
- creates `layer-compartments`, `layer-membranes`, `layer-edges`, `layer-entities`, `layer-labels` and `layer-legend`;
- assigns entities to evidenced compartment panels and places integral receptors on membrane bars;
- places entities lacking a supported location in a dashed “Location not asserted in IR” region;
- routes branches and feedback edges distinctly without inventing a feedback sign;
- applies mapping-driven markers, colors, widths, shapes, opacity and node size;
- renders every legend item and mapping link as editable SVG content;
- writes a layout report with hashes, warnings and self-validation status.

The compiler is a starting-point generator. It cannot certify scientific correctness, text fit, edge clarity, membrane orientation or visual quality; those require source reading and rendered inspection.

## Dependencies and limits

Python 3 standard library is sufficient for the validators, compiler and result bootstrap. Actual PDF/PNG export requires a renderer that is already available in `environment/resources.yaml`; the Skill must not install packages, use a fake renderer or claim a preview that was not produced. Fonts, color management and page dimensions follow the actual environment and task requirements.

## Tests

```bash
python -B -m unittest discover -s tests -v
python scripts/validate_ir.py examples/synthetic_minimal.json --strict
python scripts/validate_svg.py examples/synthetic_generated.svg \
  --ir examples/synthetic_minimal.json --expect-width 800 --expect-height 500
```

Tests use only fictional synthetic fixtures. Passing them demonstrates software behavior, not a biological conclusion or an official benchmark score.

## Scope boundary

This Skill does not perform statistical analysis, causal validation, experimental design, manuscript writing, journal formatting or decorative biological illustration. It expresses supplied evidence and explicitly reports unresolved identity, direction, location, modification, data or rendering constraints.
