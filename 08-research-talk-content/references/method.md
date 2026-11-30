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

Every substantive claim needs at least one evidence item even when its strength is inferred or speculative. A citation to an entire paper is not a sufficient locator. Keep PDF file page index, printed page, section, figure/table/panel, and source quotation where available. For supplied slides or spreadsheets, use slide number or sheet/cell range. For images without embedded text, identify the file and region/caption source.

## Narrative design

1. **Audience test:** list what can be assumed, what must be defined, and which misconception is most costly.
2. **Goal test:** state the desired understanding, decision, or evaluation in observable terms. “Introduce the paper” is too vague; “enable reviewers to judge whether the controls support the mechanism” is actionable.
3. **Evidence test:** select the minimum decisive evidence for the goal, including contradictory and limiting evidence. Never omit a limitation that changes the headline.
4. **Sequence test:** for each adjacent pair, explain why the second must follow the first. Move background later when it answers an audience question raised by a result; move methods earlier when the audience cannot interpret the result without them.
5. **Compression test:** retain conditions and uncertainty while removing repetition. Do not compress a nuanced result into a stronger claim.

Useful narrative moves include problem → failed assumption → new approach → decisive evidence → boundary; observed anomaly → competing explanations → discriminating result → residual ambiguity; or current progress → evidence → risk → next decision. Select one because it fits the inputs, not because it is a universal template.

## Internal talk brief and Assertion–Evidence practice

Before page prose, add this internal editorial brief to `talk_plan.json` (the existing `constraints` remain authoritative for fixed values):

```json
{
  "talk_brief": {
    "audience": "Named audience, prior knowledge, interests, and likely challenges",
    "goal": "Observable understanding, decision, or evaluation after the talk",
    "key_messages": ["One to three source-bounded take-home messages"],
    "time_priorities": [
      "Must retain: decisive evidence and limitation",
      "Can compress: background",
      "Can move to backup: secondary analysis"
    ]
  }
}
```

The `key_messages` array must contain 1–3 distinct, nonempty messages. Time priorities should identify what receives the fixed seconds first, what can be compressed, and what moves to notes/Q&A/backup; they never authorize exceeding the fixed count/time. Repeat key messages in the opening, evidence chain, and conclusion only where repetition improves orientation rather than adding filler.

Follow the [Assertion–Evidence approach](https://assertion-evidence.com): use a succinct sentence headline that communicates the page's assertion and support it with visual evidence rather than a topic phrase plus an unrelated bullet list. On result and discussion/interpretation pages, the `action_title` is a complete, source-bounded conclusion sentence. A direct visual is the actual source figure/table/data reconstruction that supports that conclusion, with a precise `visual.locator`; decorative imagery, a citation without a visual, and a nearby unrelated chart do not qualify. Covers, agendas, and administrative dividers are exempt from the long-title guidance.

The [UNH oral presentation guide](https://unh.edu/undergrad-research/sites/default/files/media/2022-07/oral-presentation-guide.pdf) independently emphasizes purpose, audience, one to three key points, prioritizing topics and allocating time, transitions, explicit conclusions, and preparation for the ten most likely questions. These are editorial checks, not proof that a deck will communicate successfully.

## Page contract

A page plan contains:

```json
{
  "slide": 4,
  "kind": "evidence",
  "role": "result",
  "action_title": "The treatment reduced loss under the tested conditions",
  "claim": "One source-bounded sentence",
  "audience_reason": "Why this audience needs it here",
  "evidence_ids": ["E7"],
  "evidence_strength": "direct",
  "visual": {"path": "/input/figure3b.png", "source_id": "paper", "locator": "PDF p. 8, Fig. 3b", "use": "crop panel without altering data"},
  "planned_seconds": 75,
  "transition": "The next limitation qualifies this result",
  "notes": "Conclusion: restate the bounded takeaway. Evidence reading: identify the compared traces, axes, denominator, and caveat while pointing to them. Transition: connect this result to the next question."
}
```

Administrative pages use `kind: "administrative"`, `claim: null`, `evidence_ids: []`, and `evidence_strength: "not_applicable"`. All other pages must have one primary claim. Secondary facts belong in the evidence map and notes; if they introduce a separate conclusion, revise the page or the plan.

## Inclusion/exclusion review

Record candidate content before deleting it from the working outline. For each decision include candidate, source/evidence IDs, decision, audience/goal rationale, time effect, and disposition. Disposition can be main page, speaker note, Q&A, backup, or omitted. Excluding a result from a page does not permit deleting its inconvenient caveat from the talk.

## Q&A stress test

Cover at least the challenges suggested by the actual evidence: causal/mechanistic alternatives, dataset and preprocessing, controls/baselines, statistical uncertainty and sample size, robustness/generalization, reproducibility, and limitations. Select at most the ten most likely questions for this audience and goal; do not generate irrelevant generic questions merely to fill categories or pad the list. Each answer distinguishes:

- **Answerable:** concise source-bound response and locator.
- **Partially answerable:** what is known, what inference is permitted, and residual uncertainty.
- **Not answerable:** explicit absence in the supplied material and what additional evidence would be needed, without claiming that evidence exists.

A backup slide is a targeted evidence view, not a dumping ground. Give it a question-linked title, a single claim, a legible source visual or table, a locator, and notes that use the same answer wording as Q&A.

## Human review after automation

Read each slide headline in sequence without the paper: it should form the intended argument. Then read each note while timing aloud. On key pages verify that the notes explicitly cover the page conclusion, how to read/point to the evidence, and the transition; their presence alone is not evidence of a successful delivery. Finally challenge every quantitative statement and every verb implying causality, superiority, significance, or generality against its evidence item. Record corrections as a new version and rerun rendering and audit.
