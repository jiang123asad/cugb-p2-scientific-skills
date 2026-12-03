---
name: academic-slide-editor
description: >-
  Generate an evidence-bound academic deck from supplied material, or make precise, minimal,
  auditable edits to an existing one: replace a sentence, move or resize a shape, crop or swap a
  sourced figure, rewrite notes — each operation scoped to a slide and shape, authorised by evidence
  when it changes a number or a claim, and proven by a package diff. Use when a task asks to build a
  talk deck from a paper, or to revise specific pages of a deck without redrawing it. Do not use for
  rewriting a whole deck from scratch when an edit was requested, for prose-only planning, or for
  inventing numbers, figures or references.
---

# Academic slide generation and source-preserving editing

A slide revision is a surgical act. The failure that costs the most is not a wrong word — it is a
"small" edit that silently changes a number, detaches a figure from its source, or redraws nine
slides to fix one. This Skill has two modes and one rule: **the smallest change that satisfies the
request, and a diff that proves it.**

| Mode | When | Path |
|---|---|---|
| A — generate | the task supplies material and a target deck | plan → build → render → audit |
| B — edit | a deck exists and specific pages must change | baseline → operations → diff → render |

## 1. Contract, then mode

```bash
mkdir -p /app/work /app/output
python /skills/weekly-skill/scripts/result_bootstrap.py --case /input/case.json --output /app/output/result.json
```

Read `/input/task.md`, `/input/case.json`, `environment/resources.yaml`, the material, the template,
and any starting deck. Copy `case_id` verbatim. Hash every input into `source_inventory.json`
(path, bytes, SHA-256, role, parse limits) and freeze the starting deck — never edit it in place.

Design decisions in both modes follow [references/slide-design-system.md](references/slide-design-system.md):
margins, type scale, density targets, contain-fit figures, captions with locators, and the per-page
QA gate. Read it before the first build or the first edit.

## Mode A — generate

### A1. Evidence plan

Build `evidence_map.json` (the schema is enforced by `scripts/build_deck.py`; see
[references/evidence-and-plan.md](references/evidence-and-plan.md) for the field-by-field example).
The essentials:

- `constraints.slide_count` equals the slide list length, and `time_seconds` sums exactly to
  `duration_minutes × 60`.
- every slide has `claim`, `audience_takeaway`, at least one `evidence` entry with a one-based
  `pdf_page` and a `verbatim` quote, and `notes.transition` / `notes.emphasis` / `notes.backup`.
- `sources[].sha256` and `bytes` match the real files; the builder verifies them.

One claim per slide, stated in the title. Read the claim column alone: it must be the talk.

### A2. Build and render

```bash
python /skills/weekly-skill/scripts/build_deck.py --plan /app/output/evidence_map.json \
  --template /input/template.pptx --output /app/output/presentation.pptx \
  --resolved-plan /app/output/evidence_map.resolved.json \
  --build-report /app/output/build_report.json
python /skills/weekly-skill/scripts/render_deck.py --pptx /app/output/presentation.pptx \
  --pdf /app/output/presentation.pdf --preview-dir /app/output/previews \
  --record /app/output/export_record.json --dpi 150
```

Read the resolved plan: every slide must bind to a real layout and real placeholders. Then look at
every page and apply the QA gate before going further.

## Mode B — edit

### B1. Freeze and locate

`pptx_diff.py` gives you the baseline map: slide count, shape inventory per slide, and text
fingerprints. Locate the exact `slide_number` + `shape_id` (or placeholder `type`/`idx`) for each
thing the request touches. An edit without a located target is a rewrite in disguise.

### B2. Write the operations file

`operations.json` — one entry per change, each independently reviewable:

```json
{
  "schema_version": "1.0",
  "case_id": "<verbatim>",
  "version": "v2",
  "reason": "reviewer asked for the n to match the paper",
  "operations": [
    {"op": "replace_text", "target": {"slide_number": 5, "shape_id": 12},
     "old": "colony number fell by 60%", "new": "colony number fell by 62% (n = 3)",
     "authorized_scientific_change": true,
     "evidence": [{"source_id": "paper", "pdf_page": 7,
                   "verbatim": "colony number was reduced by 62% (n = 3)"}]},
    {"op": "edit_notes", "target": {"slide_number": 5}, "notes": {"emphasis": "..."}},
    {"op": "move_shape", "target": {"slide_number": 5, "shape_id": 14}, "dx": 180000, "dy": 0},
    {"op": "replace_sourced_image", "target": {"slide_number": 5, "shape_id": 15},
     "asset_path": "/app/work/assets/fig03b-p7.png", "crop": [0, 0, 1, 1],
     "evidence": [{"source_id": "paper", "pdf_page": 7, "verbatim": "Fig. 3b"}]}
  ]
}
```

Rules:

- **A number, unit, claim or figure identity is protected.** Changing one requires
  `authorized_scientific_change: true` **and** an evidence entry with a page and a verbatim quote.
  Cosmetic edits must not trip the protection check — if they do, your `old` string was wrong.
- **`old` must match the current text exactly.** Read it from the baseline; a near-match is a
  different edit than the one you meant.
- **One operation, one intention.** Do not bundle a reword and a move in one entry; a reviewer must
  be able to accept one and reject the other.
- **Geometry in EMU integers**, relative to the current shape, and inside the layout's content bounds.
- **Figures keep their aspect ratio.** `crop` is normalised fractions; a crop that removes an axis,
  a unit or a legend is a scientific change, not a layout change.

### B3. Apply, diff, enforce scope

```bash
python /skills/weekly-skill/scripts/scoped_edit.py --baseline /input/starting_deck.pptx \
  --operations /app/work/editor/operations.json \
  --work-root /app/work/editor --output-root /app/output
python /skills/weekly-skill/scripts/pptx_diff.py --before /input/starting_deck.pptx \
  --after /app/output/presentation.pptx --output /app/output/deck_diff.json \
  --expect-slide 5 --enforce-scope
python /skills/weekly-skill/scripts/render_deck.py --pptx /app/output/presentation.pptx \
  --pdf /app/output/presentation.pdf --preview-dir /app/output/previews \
  --record /app/output/export_record.json --dpi 150
```

`--enforce-scope` fails if any part changed that the operations did not authorise. A clean diff is
the evidence that the edit was minimal: unchanged slides must be byte-identical, unchanged shapes
must keep their ids, and notes must stay attached to their slides.

### B4. Re-render the touched pages, and their neighbours

For unchanged slide count/order, export the baseline and candidate using the
same Office backend and run a full-deck pixel comparison (PyMuPDF and Pillow).
Pass only the slide numbers allowed to change visibly. Notes-only operations may
have no visible changes. Review the reported rectangles against the intended
edit and keep the package scope audit as separate evidence.
Add `--window 3 0.05 0.05 0.95 0.25` when only a bounded region on slide 3
may change. Coordinates are normalized, from the upper left through the lower
right corner; include a small margin around the target.

```bash
python /skills/weekly-skill/scripts/review_pixels.py --before /app/work/baseline.pdf \
  --after /app/output/presentation.pdf --allow 3 \
  --report /app/output/rendered_scope.json
```

Check the edited page **and** the pages on either side: a text change that grows a box pushes into
the footer, and a moved figure collides with a caption. Then run the page QA gate on the whole deck.

## 3. Audit and deliver

```bash
python /skills/weekly-skill/scripts/audit_presentation.py --case /input/case.json --mode edit \
  --result /app/output/result.json --pptx /app/output/presentation.pptx \
  --template /input/template.pptx --baseline /input/starting_deck.pptx \
  --version-index /app/output/version_index.json \
  --plan /app/output/evidence_map.resolved.json --pdf /app/output/presentation.pdf \
  --preview-dir /app/output/previews --font-record /app/output/font_record.json \
  --export-record /app/output/export_record.json \
  --change-record /app/output/change_record.json --expected-slides 12
```

(`--mode generate` and drop `--baseline` for mode A.)

Deliver: `presentation.pptx`, `presentation.pdf`, `previews/slide-NNN.png`, the plan and its resolved
binding, `deck_diff.json`, `change_record.json`, `version_index.json`, `export_record.json`,
`font_record.json`, and `result.json` with every contract field preserved. Each change record names
the slide, the shape, the before/after value, the evidence, and the reason.

## Failure handling

| Situation | Do |
|---|---|
| Target shape or slide not found | Stop and report the actual inventory; do not guess an id |
| `old` text does not match | Re-read the baseline; never "fix" it by replacing the whole shape |
| Protected token blocks a cosmetic edit | Your operation touches a number or claim; split it or correct `old` |
| Diff shows out-of-scope changes | Revert and re-run with tighter targets; never widen the scope |
| Figure replacement without evidence | Refuse the operation and record why |
| Layout overflow after an edit | Reflow text, move the shape inside bounds, or split — not shrink below the floor |
| Render or export fails | Keep the PPTX and the diff; ship no placeholder PDF |

## Scope

The Skill edits and assembles decks. It does not re-analyse data, invent figures, or turn a
schematic into a result. When the request needs evidence the material does not contain, the honest
answer is a recorded gap, not a plausible sentence.

## Bundled example and self-test

[examples/minimal-invocation.md](examples/minimal-invocation.md) shows a synthetic three-slide
generation and a two-operation edit. `python /skills/weekly-skill/scripts/test_synthetic.py` covers build, scoped edit,
protected-token refusal, diff enforcement and export failure on invented data in a temporary
directory. Passing it is software evidence, not a case result.
