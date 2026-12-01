# Editorial method

## Evidence model

Use stable IDs (`E1`, `E2`, …) that never depend on slide order. An evidence item supports one proposition at a bounded strength:

| Strength | Meaning | Allowed wording |
|---|---|---|
| `direct` | The source explicitly reports the proposition under stated conditions. | “The study reports/observes…” with conditions. |
| `supported` | Multiple source items support a narrow synthesis without adding a new fact. | “Together, these results support…” and name the boundary. |
| `inferred` | The presenter draws an interpretation; the source does not state it directly. | “One interpretation is…” plus alternatives/uncertainty. |
| `speculative` | A hypothesis or future direction, not a result. | “We hypothesize…”; never use as a demonstrated conclusion. |
| `not_applicable` | Title/agenda/administrative page with no scientific claim. | No scientific claim is permitted on that page. |

Every substantive claim needs at least one evidence item even when its strength is inferred or speculative. A citation to an entire paper is not a sufficient locator. Keep PDF file page index, printed page, section, figure/table/panel, and source quotation where available. For supplied slides or spreadsheets, use slide number or sheet/cell range. For images without embedded text, identify the file and region/caption source. A slide visual must bind to the same ledger item and exact locator used by that page; do not let a nearby figure lend false support to an unrelated headline.

For each decisive quantitative statement, transcribe a `key_numbers` item with exact `display`, finite numeric `value`, `unit`, denominator/conditions, and the most specific locator available. Preserve the display string verbatim in visible slide text and check it against the source. Mark only values that must survive editorial compression; this is not a requirement to copy every statistic. If a key number is omitted, the check names its ID and slide rather than issuing a generic “quality” failure.

## Narrative design

1. **Audience test:** list what can be assumed, what must be defined, and which misconception is most costly.
2. **Goal test:** state the desired understanding, decision, or evaluation in observable terms. “Introduce the paper” is too vague; “enable reviewers to judge whether the controls support the mechanism” is actionable.
3. **Evidence test:** select the minimum decisive evidence for the goal, including contradictory and limiting evidence. Never omit a limitation that changes the headline.
4. **Sequence test:** for each adjacent pair, explain why the second must follow the first. Move background later when it answers an audience question raised by a result; move methods earlier when the audience cannot interpret the result without them.
5. **Compression test:** retain conditions and uncertainty while removing repetition. Do not compress a nuanced result into a stronger claim.

Useful narrative moves include problem → failed assumption → new approach → decisive evidence → boundary; observed anomaly → competing explanations → discriminating result → residual ambiguity; or current progress → evidence → risk → next decision. Select one because it fits the inputs, not because it is a universal template.

## Page contract

A page plan contains:

```json
{
  "slide": 4,
  "kind": "evidence",
  "story_role": "result",
  "claim": "One source-bounded sentence",
  "audience_reason": "Why this audience needs it here",
  "evidence_ids": ["E7"],
  "evidence_strength": "direct",
  "visual": {"source_id": "paper", "locator": "PDF p. 8, Fig. 3b", "use": "crop panel without altering data"},
  "planned_seconds": 75,
  "transition": "The next limitation qualifies this result",
  "notes": "Delivery, caveat, and pointer guidance"
}
```

Administrative pages use `kind: "administrative"`, `claim: null`, `evidence_ids: []`, and `evidence_strength: "not_applicable"`. All other pages must have one primary claim and a `story_role`. Read the role-labelled headlines in order as problem → gap → method → result → limitation → conclusion; this is an evidence-chain diagnostic, not a requirement to mimic paper sections. Use `story_gaps` to explain a genuinely unavailable/inapplicable role, especially for nonexperimental reviews. The helper reports seconds by role so the fixed time budget can be checked against narrative priorities.

Secondary facts belong in the evidence map and notes; if they introduce a separate conclusion, revise the page or the plan. `evidence_matrix.json` exposes the forward page→source bindings and reverse source→main-page/Q&A/backup/editorial disposition. Every used source item needs an inclusion decision; every unused item needs an exclusion. An item used only in Q&A is still used and must not be marked excluded.

## Inclusion/exclusion review

Record candidate content before deleting it from the working outline. For each decision include candidate, source/evidence IDs, decision, audience/goal rationale, time effect, and disposition. Disposition can be main page, speaker note, Q&A, backup, or omitted. Excluding a result from a page does not permit deleting its inconvenient caveat from the talk.

## Q&A stress test

Cover at least the challenges suggested by the actual evidence: causal/mechanistic alternatives, dataset and preprocessing, controls/baselines, statistical uncertainty and sample size, robustness/generalization, reproducibility, and limitations. Do not generate irrelevant generic questions merely to fill categories. Each answer distinguishes:

- **Answerable:** concise source-bound response and locator.
- **Partially answerable:** what is known, what inference is permitted, and residual uncertainty.
- **Not answerable:** explicit absence in the supplied material and what additional evidence would be needed, without claiming that evidence exists.

A backup slide is a targeted evidence view, not a dumping ground. Give it a question-linked title, a single claim, a legible source visual or table, a locator, and notes that use the same answer wording as Q&A.

## Human review after automation

Read each slide headline in sequence without the paper: it should form the intended argument. Then read each note while timing aloud. Finally challenge every quantitative statement and every verb implying causality, superiority, significance, or generality against its evidence item. Record corrections as a new version and rerun rendering and audit.
