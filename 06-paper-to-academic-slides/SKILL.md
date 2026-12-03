---
name: paper-to-academic-slides
description: >-
  Turn a real paper into a fixed-length academic deck: extract the argument and its numbers with
  page-level locators, plan one claim per slide with a time budget, bind every slide to the supplied
  PPTX template, place source figures without distortion, write speaker notes, and export a deck
  that matches its PDF and PNG previews. Use when a task supplies a paper or research material plus
  slide count, duration and template and asks for a talk deck. Do not use for prose summaries with
  no deck, for editing an existing deck in place (use the slide editor), or for inventing results,
  numbers or figures the paper does not contain.
---

# Paper to academic slides

The deck is not a summary of the paper. It is an argument built from the paper's evidence, sized to
a speaking time, delivered inside someone else's template. Three things get graded, in this order:
the science on each page is traceable, the pages form a line a speaker can follow, and the deck looks
like a designed object rather than a text dump.

## 1. Contract first

```bash
mkdir -p /app/work /app/output
python /skills/weekly-skill/scripts/result_bootstrap.py --case /input/case.json --output /app/output/result.json
```

Read `/input/task.md`, `/input/case.json`, `environment/resources.yaml`, the paper, every figure and
supplement, and the template. Copy `case_id` verbatim; instantiate every `output_contract` field with
honest `partial` values before writing any slide.

## 2. Read the paper as evidence, not as prose

Produce `paper_notes.json`: for each section, the claim it makes, the exhibit that supports it
(figure/table number + page), the exact numbers with units, and the limitations the authors state.

Then extract exhibits into `/app/work/assets/`: one file per figure or panel, named
`fig03b-p7.png`, with the crop that keeps axes, units, legends, scale bars and significance marks.
A figure you cannot extract cleanly is a figure you describe, not a figure you redraw from memory.

## 3. Plan the narrative, one claim per slide

Build `evidence_map.json`. The schema below is enforced by `scripts/build_deck.py`; getting it right
the first time is most of the efficiency gain:

```json
{
  "schema_version": "1.0",
  "mode": "generate",
  "constraints": {"slide_count": 12, "duration_minutes": 12,
                  "audience": "...", "template": "/input/template.pptx"},
  "sources": [{"source_id": "paper", "path": "/input/paper.pdf", "kind": "pdf",
               "sha256": "<actual>", "bytes": 123456}],
  "slides": [
    {"slide_number": 1, "slide_id": "s01", "role": "title",
     "claim": "Full sentence the audience should remember",
     "action_title": "Same claim, written for the slide title",
     "audience_takeaway": "What changes in their understanding",
     "bullets": ["max 12 words each"],
     "evidence": [{"source_id": "paper", "pdf_page": 1, "section": "Abstract",
                   "object": "Fig. 1", "verbatim": "quoted text from the page",
                   "evidence_kind": "figure", "strength": "primary",
                   "support": "direct", "limitations": "n = 1 cell line"}],
     "visual": {"kind": "source_figure", "source_id": "paper",
                "asset_path": "/app/work/assets/fig01-p1.png", "crop": [0, 0, 1, 1]},
     "notes": {"transition": "sentence that leads into this slide",
               "emphasis": "what to say out loud, not on the slide",
               "backup": "answer to the obvious objection"},
     "time_seconds": 45}
  ]
}
```

Rules the validator enforces, and why they matter:

- `constraints.slide_count` equals the number of slides, and `time_seconds` sums **exactly** to
  `duration_minutes × 60`. A plan that overshoots the talk is not a plan.
- `slide_number` is contiguous and one-based.
- Every slide has `claim`, `audience_takeaway` and at least one `evidence` entry with a one-based
  `pdf_page`, a `verbatim` quote, `support` (`direct` / `bounded_synthesis` / `inference` /
  `context`), and `limitations`. If a slide cannot cite a page, it does not belong in the deck.
- `notes` needs all three fields: `transition`, `emphasis`, `backup`. Notes carry what the slide
  cannot: the link to the previous slide, the caveat, the answer to the question you expect.
- `sources[].sha256` and `bytes` must match the real files; the builder verifies them.

Narrative rules (these decide whether the deck reads as an argument):

1. **One claim per slide, in the title.** "Knockdown reduces colony number by 62%" — not "Results".
2. **The claim column, read top to bottom, is the talk.** If it does not flow, fix the plan, not the
   typography.
3. **Fixed role vocabulary:** `title`, `question`, `gap`, `approach`, `method`, `result`,
   `mechanism`, `comparison`, `limitation`, `conclusion`, `acknowledgement`. Every role must earn its
   slide; a 10-minute talk does not need five `result` slides and no `limitation`.
4. **Time budget is per slide.** 12 slides / 12 minutes = 60 s each; a slide at 8 s is decoration.
5. **Numbers come from the paper, with units and n.** Never round to a nicer number, never quote a
   schematic as data, never present someone else's result as this paper's.

## 4. Bind to the actual template

Before building, check the plan against the original PDF with PyMuPDF:

```bash
python /skills/weekly-skill/scripts/verify_pdf_evidence.py --plan /app/output/evidence_map.json \
  --report /app/output/pdf_evidence_checks.json
```

Fix wrong page numbers or wrong quotes against the page itself. Scans, panel
labels, and quotations outside the extracted text layer require a manual check
against the visible page. A text match does not by itself support the claim.

For a source-paper visual use `visual.pdf_region: {"page": 4, "bbox": [55, 92, 480, 390]}`
with that visual's PDF `source_id`. The box uses top-left PDF points on the
actual page. The builder extracts the region itself (PyMuPDF), so no detached
image asset or additional crop is needed. Include axes, scales and legends.

```bash
python /skills/weekly-skill/scripts/build_deck.py --plan /app/output/evidence_map.json \
  --template /input/template.pptx --output /app/output/presentation.pptx \
  --resolved-plan /app/output/evidence_map.resolved.json \
  --build-report /app/output/build_report.json
```

The builder chooses a layout by semantic role and placeholder compatibility, and writes the actual
binding into the resolved plan. Read that file: every slide must point at a real layout, and titles,
bodies and figures must land in real placeholders. If a slide fell back to a blank layout or a
hand-placed box, that is a defect to fix in the plan, not to explain in the report.

Design decisions follow [references/slide-design-system.md](references/slide-design-system.md):
margins, type scale, density targets, figure contain-fit, caption with a source locator, and the
per-page QA gate. Read it before the first build; retrofitting a grid after twelve slides is wasted
work.

## 5. Render, inspect every page, then gate

```bash
python /skills/weekly-skill/scripts/render_deck.py --pptx /app/output/presentation.pptx \
  --pdf /app/output/presentation.pdf --preview-dir /app/output/previews \
  --record /app/output/export_record.json --dpi 150
python /skills/weekly-skill/scripts/quality_gate.py --plan /app/output/evidence_map.resolved.json \
  --pptx /app/output/presentation.pptx --preview-dir /app/output/previews \
  --build-report /app/output/build_report.json --report /app/output/quality_report.json
python /skills/weekly-skill/scripts/evidence_matrix.py --plan /app/output/evidence_map.resolved.json \
  --pptx /app/output/presentation.pptx --output /app/output/evidence_audit.json \
  --csv /app/output/evidence_matrix.csv
```

Then open the PNGs and the PDF and fix what you see. Automated gates catch geometry, aspect ratio,
missing notes and missing evidence; they cannot see a claim that the figure does not support, or a
caption that cites the wrong panel.

Final audit against the contract:

```bash
python /skills/weekly-skill/scripts/audit_presentation.py --case /input/case.json --result /app/output/result.json \
  --pptx /app/output/presentation.pptx --template /input/template.pptx \
  --plan /app/output/evidence_map.resolved.json --pdf /app/output/presentation.pdf \
  --preview-dir /app/output/previews --font-record /app/output/font_record.json \
  --export-record /app/output/export_record.json \
  --change-record /app/output/change_record.json \
  --version-record /app/output/versions.json --expected-slides 12 \
  --report /app/output/final_audit.json
```

## 6. Deliver

`presentation.pptx` (editable, built from the real template), `presentation.pdf`,
`previews/slide-001.png …`, `evidence_map.json` + `.resolved.json`, `evidence_audit.json`,
`evidence_matrix.csv`, `build_report.json`, `quality_report.json`, `export_record.json`,
`font_record.json`, `export_record.json`, `versions.json`, `change_record.json`, and an updated
`result.json` whose every contract field is preserved and whose paths all exist.

## Failure handling

| Situation | Do |
|---|---|
| Figure cannot be extracted from the PDF | Describe it in one bullet with the page locator; never redraw it from memory |
| Figure is a raster with no data | Keep the image faithful, disclose limited editability |
| Formula is an image | Place the image, cite the page; do not retype it as text |
| PDF encrypted or unreadable | Report the exact error, deliver the partial deck from the readable parts |
| Template has too few layouts | Reuse the closest real layout, record the substitution; never paste a background image |
| Page count vs content conflict | Cut content to the fixed count; never add slides to fit words |
| Export fails | Keep the PPTX and the render log; ship no placeholder PDF |
| Font missing | Record requested vs actual, reflow within the type floor |

## Bundled example and self-test

[examples/minimal-invocation.md](examples/minimal-invocation.md) shows a three-slide synthetic
invocation. `python /skills/weekly-skill/scripts/test_synthetic.py` exercises plan validation, layout binding, contain-fit,
notes and failure paths on invented data in a temporary directory. A passing self-test is software
evidence, not a case result.
