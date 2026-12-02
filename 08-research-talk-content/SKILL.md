---
name: research-talk-content
description: >-
  Organise a research talk: audience and duration drive the selection, each slide carries one
  evidence-backed claim with an action title, notes say what the slide cannot, and the Q&A pack
  answers the questions the audience will actually ask. Produces a plan, an evidence ledger, an
  editable deck with notes, and an editorial audit of coverage and timing. Use when a task asks for
  talk content, a seminar or conference narrative, slide-by-slide planning, speaker notes or a Q&A
  pack from supplied research material. Do not use for silent reading documents or for inventing
  results the material does not contain.
---

# Research talk content

A talk is a sequence of claims under a time budget, delivered to a specific audience. Everything in
this Skill follows from three numbers you must fix before writing a single slide: **who is in the
room**, **how long you have**, and **what they should be able to say afterwards**.

## 1. Contract, audience, budget

```bash
mkdir -p /app/work /app/output
python /skills/weekly-skill/scripts/audit_talk.py init-result --case /input/case.json --output /app/output/result.json
```

Read `/input/task.md`, `/input/case.json`, `environment/resources.yaml` and the material. Write
`brief.json` first:

```json
{"audience": "computational biologists who know the assay, not the field",
 "goal": "they leave believing the effect is causal, not correlational",
 "duration_minutes": 12, "slide_count": 12,
 "setting": "conference, 16:9, no internet",
 "constraints": ["fixed slide count", "no animations", "template supplied"]}
```

Then do the arithmetic that most talks get wrong:

```
usable_seconds = duration_minutes × 60 − 60   (Q&A buffer and changeover)
seconds_per_slide = usable_seconds / slide_count
```

Twelve minutes and twelve slides is 55 s per slide, not 60. A slide planned at 8 s has no job; a
slide planned at 150 s is two slides that were never split.

## 2. Evidence ledger before narrative

`ledger.json` — one row per claim you intend to make:

```json
{"claims": [
  {"claim_id": "c1", "text": "Knockdown reduces colony number by 62%",
   "source": {"source_id": "paper", "page": 7, "object": "Fig. 3b"},
   "verbatim": "colony number was reduced by 62% (n = 3)",
   "numbers": [{"value": 62, "unit": "%"}], "strength": "primary",
   "limitations": "one cell line, n = 3", "use": "result"}]}
```

The ledger is what makes the talk defensible: every slide's claim resolves to a row, and every row
carries its page, its quote, its numbers and its limitation. A claim without a row does not go on a
slide.

## 3. Plan the narrative

`plan.json` — one entry per slide:

```json
{"schema_version": "1.0",
 "constraints": {"slide_count": 12, "duration_minutes": 12, "audience": "...", "goal": "..."},
 "slides": [
   {"slide_number": 1, "role": "title", "action_title": "A full-sentence claim",
    "bullets": ["<= 12 words each"], "claim_ids": ["c1"],
    "visual": {"kind": "source_figure", "locator": "paper p.7 Fig. 3b"},
    "notes": {"transition": "leads into the next slide", "emphasis": "said, not shown",
              "backup": "answer to the likely objection"},
    "time_seconds": 55}
 ]}
```

Narrative rules:

1. **Action titles.** Every content slide's title is a sentence with the finding in it. `Methods`,
   `Results`, `Background` are banned as titles — the editorial check flags them.
2. **Roles, not paper sections.** Use `question`, `gap`, `approach`, `method`, `result`, `mechanism`,
   `comparison`, `limitation`, `conclusion`. A talk is not the paper's section list.
3. **Forward and reverse coverage.** Every claim in the ledger is used by some slide, and every slide
   cites at least one claim. Orphans on either side are planning errors.
4. **Key numbers appear once, correctly.** Each `numbers` entry in the ledger shows up on the slide
   that owns it, with its unit, and nowhere else with a different value.
5. **The limitation slide is not optional.** It is where credibility is won; it costs 40 s and buys
   the conclusion.
6. **Times sum exactly.** The editorial check compares the sum with `duration_minutes × 60`.

## 4. Notes and Q&A

- `notes.transition` — the sentence that links this slide to the next. Without it, the talk is a list.
- `notes.emphasis` — what you say that is not on the slide: the caveat, the anecdote, the reason the
  control matters.
- `notes.backup` — the answer to the question this slide invites. If you cannot write it, the slide
  is making a claim you cannot defend.
- The Q&A pack (`qa.json`) collects 5–8 questions with answers that cite a ledger row. Include the
  two hostile ones: the confound and the generalisation.

## 5. Build, check, render

```bash
python /skills/weekly-skill/scripts/build_talk.py build --plan /app/work/plan.json --ledger /app/work/ledger.json \
  --qa /app/work/qa.json --template /input/template.pptx --output-dir /app/output
python /skills/weekly-skill/scripts/build_talk.py editorial-check --plan /app/work/plan.json \
  --ledger /app/work/ledger.json --qa /app/work/qa.json --report /app/output/editorial_check.json
python /skills/weekly-skill/scripts/render_talk.py --pptx /app/output/presentation.pptx \
  --output-dir /app/output --expected-slides 12 --exporter auto \
  --report /app/output/render_report.json
```

`editorial-check` verifies fixed count and timing, action titles, audience/goal fit, evidence
coverage, visual locator binding, key-number coverage, forward/reverse coverage and Q&A
answerability. It cannot judge whether the argument is persuasive — that is your job, on the page.

Slide design follows the same discipline as any academic deck: one claim per slide, body ≥ 18 pt,
title one line, figure ≥ 55% of the body area, caption with a locator, ≤ 6 bullets of ≤ 12 words.
Read the deck at thumbnail size: if a page is unreadable as a thumbnail, it is unreadable from row 20.

## 6. Audit and deliver

```bash
python /skills/weekly-skill/scripts/audit_talk.py audit --case /input/case.json --output /app/output/result.json \
  --expected-slides 12 --expected-seconds 720 --report /app/output/audit_report.json
```

Deliver `presentation.pptx` with real notes, `plan.json`, `ledger.json`, `qa.json`,
`editorial_check.json`, `render_report.json`, the PDF/PNG previews, and `result.json` with every
contract field preserved.

## Failure handling

| Situation | Do |
|---|---|
| Material cannot support the requested duration | Say so and propose the honest duration; do not pad with generic background |
| Claim has no page locator | Move it to the Q&A pack or drop it |
| Numbers conflict between sources | Keep both, state the conflict, use the primary source |
| Slide count fixed but content overflows | Cut claims, not words from every slide; the result slides are the last to shrink |
| Template missing | Build a plain but correct deck and label it noncompliant with the template requirement |
| Export fails | Keep the PPTX and the plan; ship no placeholder PDF |

## Bundled example and tests

`examples/synthetic_minimal.md` is a **synthetic interface example, not a case**.
`python -m unittest discover -s /skills/weekly-skill/tests -v` covers planning validation, editorial checks, notes and
timing on invented data in temporary directories.
