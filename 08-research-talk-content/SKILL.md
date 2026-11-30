---
name: 08-research-talk-content
description: >-
  Organize actual papers and supplied research materials into an audience-, time-, goal-, and fixed-slide-count-driven academic talk, with page-level claim/evidence/strength mapping, speaker notes, source-bound Q&A and backup-slide plans, editable delivery, and render/version evidence. Trigger for research talks, group meetings, defenses, journal clubs, or review presentations whose central problem is what to say, in what order, and what to omit. Do not trigger for a generic paper summary, manuscript writing, literature search by itself, de novo research or figure creation, or a purely visual/template-restyling request with no narrative or Q&A work.
---

# Research talk content

Build a talk that a named audience can understand and challenge within the supplied time. The paper's section order is source material, not a narrative plan. Scientific claims come only from the actual supplied sources.

## Quick start

1. Read `/input/task.md`, `/input/case.json`, sources, and `environment/resources.yaml`.
2. Run `scripts/audit_talk.py init-result`, then build the evidence ledger and fixed-time/page plan.
3. Add notes, `qa.json`, and backup specs before drafting slides.
4. Build with `scripts/build_talk.py build`, export with `scripts/render_talk.py`, and inspect every page.
5. Run `scripts/audit_talk.py audit` and finalize honestly.

## Non-negotiables

- Read `/input/task.md`, `/input/case.json`, every actual supplied paper/material, and `environment/resources.yaml` before planning. If edit/adapt is requested, also read the actual template and starting deck. Never infer scientific content from a filename or domain label.
- Work under `/app/work`; put final deliverables under `/app/output`. Do not overwrite inputs.
- Copy the exact `case_id` and instantiate **every** field in the original `output_contract`, preserving its nesting and value types. Do not replace an unfamiliar contract with the example schema below.
- Save an honest `/app/output/result.json` immediately after contract discovery, with `status: "partial"` (or the contract's equivalent), known limitations, and empty/null unfinished values. Update it after each meaningful stage; never wait until export to create it.
- Audience, communication goal, speaking time, and main-deck slide count are fixed constraints. Resolve conflicts explicitly rather than silently adding slides, shortening time, or changing the audience.
- Keep claims, evidence, uncertainty, notes, and locators synchronized after every edit. Technical validation does not certify scientific correctness or presentation quality.
- Budget is **900 seconds and 64 model calls**. Save an honest partial result and usable artifacts early; target a validated deck with real exports by ~600 seconds, then finish page review and audits. When time is short, prioritize required artifacts and disclosed limitations over extra polish.

Read [references/method.md](references/method.md) for the editorial procedure and [references/delivery.md](references/delivery.md) for artifact schemas and verification.

**Installed helper resolution:** resolve the Skill root as the directory containing this loaded `SKILL.md`; run the commands below with that actual directory as the working directory. Thus `scripts/build_talk.py` means the installed Skill's own helper, not a global or legacy Skill location. If invoking from elsewhere, prefix the same relative paths with that resolved Skill root.

## Procedure

### 1. Establish the contract and checkpoint

1. Inventory the input tree, including supplementary material, data tables, figure files, template, and starting deck. Record source path, role, byte size, SHA-256, and any parse failure in `source_inventory.json`.
2. Read the complete task and case JSON. Extract audience, prior knowledge, goal/decision desired, total seconds, exact slide count, language, citation rules, and whether backup slides count toward the limit. Copy these values into `talk_plan.json`; do not invent missing values.
3. Initialize the result using the bundled standard-library helper:

```bash
python scripts/audit_talk.py init-result \
  --case /input/case.json --output /app/output/result.json
```

The command merges missing contract fields without overwriting existing values. If the contract is malformed, record the precise error and preserve a best-effort partial result rather than fabricating fields.
4. Record available PPTX editing, PDF parsing/rendering, image, font, and export tools exactly as found in `resources.yaml`; probe versions where possible. Do not install packages or claim an unavailable exporter.

### 2. Build an evidence ledger before slide prose

Read all relevant source sections, captions, tables, and supplements. Create `evidence_ledger.json` with stable evidence IDs. Each entry contains:

- `source_id` and a precise locator: PDF page index **and** printed page when different, section, figure/table, panel, row/column, or material filename plus page/slide/cell;
- a short source-faithful quote or data transcription, the supported proposition, and whether it is a result, method, limitation, interpretation, or external/context statement;
- numeric values with units and denominator/conditions where applicable;
- source limitations and your uncertainty. Never turn correlation into causation, a null result into proof of absence, or an author speculation into a demonstrated result.

Distinguish direct evidence, bounded inference, and unresolved interpretation. If two sources conflict, preserve both locators and explain the conflict; do not choose silently.

### 3. Derive the narrative from audience, time, and goal

Write one sentence for each: what the audience already knows, what they must understand or decide, and what they are likely to challenge. Before ordering slides, record an internal `talk_brief` in `talk_plan.json`: the fixed audience and goal, **1–3 nonempty `key_messages`**, and `time_priorities` naming what must survive compression and what can move to notes/backup. The brief is an editorial aid, not a claim that the talk is effective. Choose a narrative pattern that serves those answers—for example, decision → evidence → caveats for reviewers, or problem → approach → progress → risks for a group meeting. Do not default to abstract/introduction/methods/results/discussion compression.

Create `talk_plan.json` with exactly the required main-deck sequence. For every slide define one primary claim or administrative purpose, the audience reason for its position, evidence IDs, visual source, planned seconds, and the verbal transition to the next slide. A figure is not evidence for an unrelated headline merely because it appears nearby in the paper.

For each candidate item, record an inclusion or exclusion decision in `editorial_decisions.md`. Valid reasons include relevance to the goal, audience prior knowledge, uniqueness of evidence, time cost, redundancy, uncertainty, and figure readability. “It appears in the paper” is not an inclusion rationale; “not enough space” without an alternative treatment is not a sufficient exclusion record.

Budget all main-deck seconds, including opening, transitions, and closing. Keep Q&A separate unless the task explicitly includes it in the timed slot. The per-slide values must sum exactly to the fixed total. A useful starting allocation is orientation/background ≤25%, core evidence ≥45%, limitations/conclusion ≥15%, then adjust for the stated goal; these are diagnostics, not permission to override the task.

### 4. Draft pages and speaker notes together

Each substantive page gets one defensible headline, only the evidence needed for that headline, and a visible locator or short citation. For result and discussion/interpretation pages (`role: "result"` or `"discussion"`), use a complete conclusion-sentence `action_title`, not a topic label such as “Results” or “Model performance”; support a result headline with a direct source visual identified in `visual` by an actual path/evidence and exact locator. Cover, agenda, section-divider, and other genuinely administrative pages may retain short titles. Preserve source figure/table numbering in references even if display numbering changes. Label a reconstructed visual as such and retain its source data locator.

Notes must add delivery value rather than repeat the page. On every key evidence/result/discussion page, include: **this page's conclusion**, **how to read the direct evidence** (what to point at, comparison/axis/denominator, and caveat), and **the transition to the next page**. Keep the spoken wording consistent with evidence strength. Record notes in the PPTX notes parts and in `speaker_notes.md` for review. Structured notes support rehearsal but cannot mechanically prove intelligibility, timing, or deliverability; rehearse aloud and inspect the actual pages.

### 5. Prepare source-bound Q&A and backups

Create `qa.json` and a readable `qa.md`. Prepare **at most 10 highest-probability questions**, prioritized from the stated audience, goal, key messages, and actual limitations rather than generic category filling. For each anticipated challenge, record the question, challenge type (mechanism, data, controls, statistics, generalization, limitations, or other), concise answer points, exact evidence locators, uncertainty, what cannot be answered from the sources, and a backup-slide ID. Do not invent rebuttals, extra experiments, or numbers. Keep lower-probability questions out of the primary set or explicitly separately parked; do not evade the ten-question focus with duplicates.

Create `backup_slides.md` specifications with a single claim, source visual/data, exact locators, and speaker notes. If the fixed count covers the entire file, include backups only within that count. If the task defines the count as the main talk and requests separate backups, put them in a separate editable backup deck with its own real PDF/PNGs. If backup slides were not requested as actual slides, retain the source-bound specifications and state that choice; never silently exceed the main count.

### 6. Produce, render, and reconcile

Run the deterministic production helpers after the plan, ledger, and Q&A are source-grounded (replace the example count and omit `--template` only when no template is supplied/required):

```bash
python scripts/build_talk.py editorial-check \
  --plan /app/output/talk_plan.json --ledger /app/output/evidence_ledger.json \
  --qa /app/output/qa.json --report /app/output/editorial_report.json
python scripts/build_talk.py build \
  --plan /app/output/talk_plan.json --ledger /app/output/evidence_ledger.json \
  --qa /app/output/qa.json --template /input/template.pptx --output-dir /app/output
python scripts/render_talk.py --pptx /app/output/presentation.pptx \
  --output-dir /app/output --expected-slides 12 --exporter auto
```

The builder selects actual template layouts, writes native text/picture objects, contain-fits supplied images, adds delivery/timing/caveat/transition material to real notes bodies, and derives the evidence map plus Q&A/backup review companions. It fixes ZIP timestamps/core metadata for repeatable fresh builds. Validation includes fixed count/time, action titles, audience/goal placement, evidence coverage and exclusions, non-section-order narrative, and Q&A answerability/backup locators. Missing `python-pptx` is an explicit build error; the helper never installs it.

The renderer discovers LibreOffice, explicit PowerPoint COM, PyMuPDF, and Poppler. `--exporter python` is a disclosed limited direct renderer, not Office-fidelity certification. Export success defaults every visual page check to `unknown`; after inspecting every PNG, supply `/app/work/page_review.json` and rerun with `--review /app/work/page_review.json`. Do not mark pages pass without actual observations.

Use the actual template and starting deck when supplied. Keep the primary deck editable: native text/shapes and editable embedded figures where feasible, not full-slide screenshots. Preserve required master/layout inheritance, theme, and footers. Fit images without distortion and do not solve overflow with unreadable text.

Export `/app/output/presentation.pptx`, a genuine `/app/output/presentation.pdf`, and `/app/output/previews/slide-001.png` through `slide-NNN.png`. Export from the final PPTX, not from a parallel mockup. Inspect **every** rendered slide for clipping, overlap, substitution, missing glyphs/images, illegible labels, and claims detached from their visuals. Record export commands/tool versions, font substitutions, known rendering differences, and residual uncertainty in `render_report.json`.

After revisions, rerun page mapping and all checks. Append each version's reason, changed files, validation outcome, and remaining issues to `versions/change_log.jsonl`; never erase a failed version to make the run look clean.

### 7. Audit and finalize

The helper checks file integrity, fixed counts/time, source mappings, notes, Q&A bindings, and contract fields. It also emits nonfatal Assertion–Evidence/UNH guidance warnings for missing or excessive key messages, short topic-style result/discussion titles, result pages without direct visual evidence, more than 10 Q&A items, and Q&A entries without evidence/backup pointers. These warnings do not break legacy structurally valid inputs. The helper does not judge scientific validity, aesthetic quality, whether a title is genuinely a complete assertion, or whether notes make the talk deliverable.

```bash
python scripts/audit_talk.py audit \
  --case /input/case.json --output /app/output \
  --expected-slides 12 --expected-seconds 720 \
  --report /app/output/audit_report.json
```

Replace `12` and `720` with the actual task values. A nonzero exit means the named checks failed; fix the artifact or honestly downgrade the result. Then independently inspect the PDF/PNGs and source mappings. Set final status to complete only if required artifacts exist and all material limitations are disclosed. Update `result.json` one last time with relative artifact paths, sources, uncertainties, versions/change records, and validation results in the original contract fields.

## Pre-flight

- Fixed audience, language, time and slide count were read from the task, not assumed; the internal brief names 1–3 key messages and explicit time priorities.
- Result/discussion headlines read as bounded conclusion sentences, result claims have direct visual evidence, and key-page notes state conclusion, evidence reading, and transition.
- Q&A is limited to the ten most likely challenges with exact evidence and backup pointers.
- Every requested artifact exists under `/app/output`; `result.json` references only real files and keeps the original contract.
- Every page was rendered and visually reviewed; notes are additive and source-bound.
- Unresolved issues are disclosed in `result.json`; a technical audit is not scientific approval.

## Rubric gate and case router

Read [references/talk-patterns.md](references/talk-patterns.md) before choosing a narrative pattern.

Route the case: **new talk** → audience/goal → evidence ledger → fixed page plan → notes/Q&A → real deck/export; **adapt for audience/time** → preserve evidence and rebuild only the narrative/pages affected; **repair** → inspect the current deck/plan, fix the smallest affected pages or claims, then re-audit. Never silently add pages beyond the fixed main count.

Check the public dimensions before finalizing:

- **Actual effect (40):** a stage-ready deck with the requested audience/time/count, clear narrative, page-level claims and source locators, real notes and Q&A/backup; numbers and figure citations agree with the source; the six elements (paper line, page structure, exhibit citation, delivery logic, template, export) are covered; the source→page→note/export chain is reviewable.
- **Use gain (25):** audience-driven narrative templates, editorial decisions and page budgets reduce rewriting and reordering; record actual commands/hashes, not an unmeasured gain.
- **Innovation (15):** audience/decision-first structure, claim/evidence strength mapping, additive notes and Q&A/backup binding are the differentiators.
- **Reliability (10):** missing source, conflicting constraints and render failure are distinguished; do not invent evidence or silently change the fixed count/time.
- **Ecosystem (10):** reusable talk patterns, plan/notes/Q&A schemas, synthetic example, dependencies and limits are included.

## Dependencies and limits

- The audit helper uses Python 3 standard library only. `build_talk.py` requires an already-installed `python-pptx` with Pillow and exits honestly without output if unavailable. Rendering discovers actual LibreOffice/PowerPoint/PyMuPDF/Poppler tools; their names, versions, commands, hashes, and fidelity limits must be logged.
- A valid ZIP/PPTX and page count do not prove editability of every object, correct master inheritance, or accurate visual rendering. PDF page counting is conservative for unusual compressed PDFs; failure is reported rather than bypassed.
- Source locators support audit, not automatic scientific verification. OCR text is uncertain until checked against the page image. Low-resolution images, inaccessible embedded data, and missing supplements remain limitations.
- No runtime network access, package installation, personal templates, hidden answers, or assumed commercial Office application is allowed.

## Failure handling

| Failure | Required action |
|---|---|
| Missing/unreadable paper or supplement | Identify the exact file/section, continue only with supported content, mark affected claims unanswered, and retain partial status if the main line cannot be supported. |
| Audience/time/count missing or contradictory | Quote the conflicting inputs, choose no silent relaxation, and report a blocked/partial plan. Ask through the task interface only if available. |
| Template/starting deck absent when required | Do not claim template compliance. Produce source-grounded plans and any explicitly permitted fallback deck, labeled noncompliant. |
| Missing font/layout or broken image | Record the affected pages and fallback; reflow or replace only from real sources. Never hide substitution or fabricate a missing figure. |
| PDF/PNG export fails or counts differ | Keep the editable file and notes/evidence artifacts, record the exact exporter error, provide no fake PDF/PNG, and leave export validation incomplete. |
| Overflow or illegible labels | First remove nonessential prose, then reflow/reposition; split only if the fixed count permits. Never shrink below the task's font floor or crop away evidence. |
| Time/page plan fails audit | Rebalance content and notes while preserving the fixed totals; record the version and rationale. |
| Contract or validation failure | Preserve all original fields and diagnostics, set an honest incomplete status, and list residual uncertainties. A green technical audit never upgrades weak evidence. |

## Executable synthetic tests

From the installed Skill root, run `python -m unittest discover -s tests -v`. The tests use temporary directories and invented data only. They cover deterministic byte-identical builds, real layout/master/theme chains, additive notes, fixed-count/editorial/Q&A failures, genuine PDF/PNG rendering, corrupt-input failure, nonfatal Assertion–Evidence/UNH guidance (including administrative-title exemptions), and the original audit CLI. Test passes are not official-case metrics.

## Clearly labeled synthetic minimal example

This is a **synthetic interface example only**, not an official case or prepared answer. Assume `/input/case.json` contains `case_id: "synthetic-talk-001"`, a four-field `output_contract`, and points to a two-page invented note. The task fixes “methods collaborators,” 120 seconds, and two main slides.

```bash
python scripts/audit_talk.py init-result \
  --case /input/case.json --output /app/output/result.json
# After creating the two-slide synthetic deck and required companion files:
python scripts/audit_talk.py audit \
  --case /input/case.json --output /app/output \
  --expected-slides 2 --expected-seconds 120 \
  --report /app/output/audit_report.json
```

A minimal first-slide plan entry is `{"slide": 1, "claim": "The invented note defines a comparison", "evidence_ids": ["E1"], "planned_seconds": 60}`. The second slide uses E2 for the causal boundary and receives the other 60 seconds. Each evidence entry points to the invented note's actual page/paragraph. See [examples/synthetic_minimal.md](examples/synthetic_minimal.md) for the complete input/output shape; all names and findings there are deliberately fictitious.
