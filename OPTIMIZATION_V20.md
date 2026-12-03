# v20: editable output and verified package boundaries

- **01:** Render the actual native SVG with a discoverable PyMuPDF fallback when the usual SVG renderers are absent. Verify the resulting PDF and raster against the SVG.
- **03:** Adjust label sizes independently of canvas dimensions. Layout validation still checks the enlarged labels, legend, and routes. Use only benign and non-operational synthetic examples.
- **04:** Cross-check source IDs in the final SVG against each indexed device, connection, flow, and step. Expose SVG direction markers for review.
- **06:** Bind a slide visual directly to a page and source rectangle in the supplied PDF. Crop at export time and keep short comparison tables compact.
- **07:** Compare the rendered change rectangle to an allowed region as well as to the allowed slide list.
- **09:** Rebind retained body columns to their corresponding native target placeholders when the layout has matching slots.

The ARM ZIP contains UTF-8 Skill files only in the three mirrored resource trees. PDF, PNG, and PPTX examples belong in the outer handoff, outside the ARM ZIP. Official scoring requires a new submission.

## Submission record (2026-12-03)

All six ARM bundles passed both the local ARM checker and the Worker resource-shape checker. Their SHA-256 values match `v20_submission_plan.json`; the six fixed GitHub directories and raw `SKILL.md` files returned HTTP 200 without credentials. Repository validation passed with 0 preflight failures/warnings, 0 audit errors across 139 Skill files, and 9/9 synthetic tests.

| Skill | Attempt | Worker job | State | Score | Decision |
|---|---:|---:|---|---:|---|
| 03 | 138431 | 109385 | final | 58.0000 | Retain best 125635 (66.3333); v20 regressed by 8.3333 |
| 06 | 138549 | 109503 | queued | — | Await `scoreIsFinal=true` |
| 01 | 138550 | 109504 | queued | — | Await `scoreIsFinal=true` |
| 04 | 138551 | 109505 | queued | — | Await `scoreIsFinal=true` |
| 07 | 138552 | 109506 | queued | — | Await `scoreIsFinal=true` |
| 09 | 138553 | 109507 | queued | — | Await `scoreIsFinal=true` |

Skills 02, 05 and 08 were not modified in v20 and were not resubmitted. See `RESULTS_V20.json` for bundle hashes and retained baselines.
