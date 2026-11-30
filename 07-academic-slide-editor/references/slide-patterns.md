# Slide archetypes and scoped-edit decisions

Use the template's real layouts and placeholders. The archetype determines the page's job; it does not authorize invented content.

## Page archetypes
- **Title/scope:** paper title, one-line contribution, venue/date.
- **Question/gap:** the unresolved problem, one sourced justification.
- **Method:** 2–4 stage pipeline; label inputs, operations, outputs.
- **Result:** one action-title claim, one exhibit, one comparator/condition.
- **Comparison:** same-scale prior-work comparison, explicit metric.
- **Limitation:** boundary of the claim, not a generic disclaimer.
- **Conclusion:** evidence-bounded takeaway and implication.
- **Backup/Q&A:** one anticipated challenge, one evidence-backed answer.

Each slide gets one primary claim, an audience takeaway, a visual source, a source locator, and additive notes. Keep body text to about 5–7 lines, body ≥18 pt, captions ≥12 pt, one figure/table focus.

## Edit decision matrix
| Request | Allowed operation | Must preserve |
|---|---|---|
| Reword title/body | replace text runs in target slide | numbers, units, citations, figure numbers |
| Change emphasis | restyle target run/shape | theme tokens, other objects |
| Move/resize | target shape only | layout bounds, reading order |
| Replace figure | target image relationship | source locator, caption, aspect ratio |
| Add speaker note | notes part of target slide | existing note text |
| Insert/delete slide | only when fixed count permits | masters, layouts, notes, media, ordering |

Ambiguous target → stop and ask/record ambiguity; do not global replace. Never rebuild the whole deck to change one text run.

## Version evidence
For each candidate: parent hash, candidate hash, intended operations, actual changed parts/text/notes, reason, source, and verification. Keep failed candidates; never erase history. Reject out-of-scope changes even if they look better.

## Final check
1. The requested slide/shape scope is exact and unchanged slides are byte/semantic intact.
2. Scientific tokens are protected and source locators still resolve.
3. Template inheritance, theme, footer, notes, and media survive.
4. Every candidate was rendered and inspected; final PDF/PNG comes from the final PPTX.
5. Change/version records let a reviewer reproduce or reject the edit.
