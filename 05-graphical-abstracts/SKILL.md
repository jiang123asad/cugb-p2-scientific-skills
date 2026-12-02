---
name: graphical-abstracts
description: >-
  Design a single-page graphical abstract that carries one claim: problem, approach, key result and
  conclusion in a visual spine, with a minimal word budget, consistent geometry, a legend where an
  encoding needs one, and real editable SVG plus PNG/PDF exports. Use when a task asks for a
  graphical abstract, visual summary, table-of-contents graphic or single-figure paper summary. Do
  not use for multi-panel result figures, slide decks, or decorative illustration that makes no
  scientific claim.
---

# Graphical abstracts

A graphical abstract is read in three seconds at thumbnail size, then for thirty seconds at full
size. Both readings must work. That single constraint decides everything below: one claim, one
visual spine, very few words, and geometry that survives being shrunk to a third.

## 1. Contract and sources

```bash
mkdir -p /app/work /app/output
python /skills/weekly-skill/scripts/result_contract.py write /input/case.json /app/work/fields.json /app/output/result.json \
  --snapshot /app/work/output_contract.snapshot.json
```

Read `/input/task.md`, `/input/case.json`, `environment/resources.yaml` and the paper. The abstract
must be built from the paper's own claim — the result the authors would put in the title, not a
summary of everything they did.

## 2. Decide the one claim before drawing

Write `claim.json` first:

```json
{"claim": "One sentence with the finding and its direction",
 "blocks": [
   {"role": "problem",   "text": "<= 8 words", "evidence": [{"source_id": "paper", "page": 1, "object": "Abstract", "verbatim": "..."}]},
   {"role": "approach",  "text": "<= 8 words", "evidence": [...]},
   {"role": "result",    "text": "<= 10 words, with the number", "evidence": [...]},
   {"role": "conclusion","text": "<= 10 words", "evidence": [...]}
 ],
 "word_budget": 40}
```

- The four roles are fixed; a fifth block is allowed only if the paper's logic needs it (a comparator,
  a mechanism step) and it must earn its space.
- The `result` block carries the number that makes the claim true, with its unit.
- Total words on the canvas ≤ 40, excluding axis labels and the legend. A graphical abstract with 80
  words is a poster.

## 3. Build the visual spine

Read [references/method.md](references/method.md) for the IR and the composition rules, then write
`scene.json` and render:

```bash
python /skills/weekly-skill/scripts/validate_ir.py /app/work/scene.json --strict
python /skills/weekly-skill/scripts/render_scene.py /app/work/scene.json /app/output/graphical_abstract.svg
python /skills/weekly-skill/scripts/export_svg.py /app/output/graphical_abstract.svg \
  --png /app/output/graphical_abstract.png --pdf /app/output/graphical_abstract.pdf \
  --checks /app/output/export_checks.json --work-dir /app/work
```

Composition rules that decide the score:

1. **One reading path.** Left→right or top→bottom, four stations, no branch that leads nowhere. If a
   reader has to choose a route, the abstract has failed.
2. **One dominant element.** The key result is visually the largest thing on the page — 35–45% of the
   area. Everything else supports it. Four equal panels is a table, not an abstract.
3. **Arrows carry the argument.** Each arrow is a step in the logic (treatment → effect → mechanism),
   not decoration. No arrow without a direction that means something.
4. **Style is uniform.** One corner radius, one stroke weight, one type family, two type sizes
   (heading 13–16 u, label 10–11 u), one accent colour plus neutrals. Mixed radii and three stroke
   weights read as clip art.
5. **Legible at one third.** Every label must still be readable when the page is scaled to 33%. That
   sets the type floor: 10 u on a 1200 u canvas is the minimum, and the result number should be
   noticeably larger.
6. **Colour is never the only cue.** Category differences also get shape or label; direction gets an
   arrowhead; magnitude gets size or a number.

## 4. Export and inspect

Open the PNG at full size and again at one third. Check:

- the claim is readable without any other text;
- the dominant element is obviously dominant;
- no label collides with an arrow, a shape edge or another label;
- the number in the `result` block matches the paper exactly, with its unit;
- nothing important sits within 24 u of the edge (print trim and thumbnail crops);
- the PDF is one page and the same layout.

Record the artifacts you opened and what you saw in `visual_inspection.json`.

## 5. Measure it the way a reader will

```bash
python /skills/weekly-skill/scripts/thumbnail_check.py /app/output/graphical_abstract.svg \
  --report /app/output/thumbnail_report.json --strict
```

This gate converts the two subjective criteria into numbers:

- **legibility** — the smallest text on the page, expressed in points at the printed figure width
  (170 mm for a full-width journal figure, 85 mm for a single column) and at one-third screen scale.
  Below 5.5 pt it fails, because a graphical abstract that cannot be read in print has no reader.
- **hierarchy** — the area share of the largest element (target ≥ 25%), the panel count (≤ 5) and the
  word count (budget 60; over that is a review finding, not a failure).

Fix the scene, not the threshold. If the text is too small, the page is carrying too much: cut a
block or shorten a label before shrinking type.

## 6. Audit and deliver

```bash
python /skills/weekly-skill/scripts/validate_svg.py /app/output/graphical_abstract.svg \
  --ir /app/work/scene.json --png /app/output/graphical_abstract.png \
  --pdf /app/output/graphical_abstract.pdf
python /skills/weekly-skill/scripts/result_contract.py check /input/case.json /app/output/result.json
```

Deliver the editable SVG, real PNG/PDF, `scene.json`, `claim.json`, `source_map.json`,
`export_checks.json`, `thumbnail_report.json`, `visual_inspection.json`, and `result.json` with every
contract field preserved.

## Failure handling

| Situation | Do |
|---|---|
| Paper's claim is ambiguous | State the strongest supported claim; list the alternative in `uncertainties` |
| Result number unavailable | Use the qualitative claim only; never invent or round a number into existence |
| Too much content for 40 words | Cut blocks, not words from every block; the result block is the last to shrink |
| Labels collide at thumbnail size | Shorten labels, enlarge the dominant element, reduce block count |
| Renderer unavailable | Keep the SVG, report the blocked export, mark the result partial |
| Supplied figure is raster only | Use it faithfully as the dominant element and disclose limited editability |

## Bundled example and tests

`examples/synthetic_minimal.json` is a **synthetic interface example, not a case**. Run
`python -m unittest discover -s /skills/weekly-skill/tests -v` for validation, rendering, export-check and contract tests
on invented data in temporary directories.
