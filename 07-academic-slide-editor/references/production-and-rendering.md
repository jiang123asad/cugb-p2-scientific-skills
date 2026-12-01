# Template production, rendering, and review

## Genuine editable inheritance

For generation, copy the supplied `.pptx`/`.potx` template into the version workspace and build from that copy. Inventory actual slide size, master/layout/theme relationships, layout names, placeholder types and `idx`, footer behavior, and theme fonts/colors. Add slides through the actual layout objects and bind content to their placeholders. A new default master with copied colors, a background screenshot, or flattened slide images does not inherit the template.

For direct OOXML creation, clone valid template slides/layout relationships; update presentation slide IDs, relationships, and content types with unique values; and retain actual master/layout/theme parts. Resolve relationship targets as relative package paths. Avoid whole-package serialization that drops unknown extensions or embedded objects. In local edit mode, the starting deck’s existing layout bindings are the baseline and must remain unchanged for untouched slides.

Use native editable text, tables, and shapes. Source figures may be inserted as faithful images/crops with original numbering and caption context. Preserve axes, legends, units, scale bars, uncertainty indicators, and conditions. Redraw only from legitimate machine-readable source data, mark “redrawn from …”, and disclose any omitted rows/columns or digitization estimates. Never generate plausible replacement data. Image-only formulas remain labeled non-editable unless a fully legible transcription is verified.

## Actual export and previews

Use an available Office-compatible renderer to export the exact final PPTX to PDF, then a real PDF rasterizer to make one PNG per page. Direct PPTX-to-PNG is acceptable only when it renders the exact final deck and every slide. Do not reuse template thumbnails, paper page images, or blank placeholders as previews. Name final images `slide-001.png`, etc., and use a legible fixed resolution.

Record actual tool/version/arguments and PPTX input hash in `export_record.json`. Inspect every rendered page for clipping, overflow, tiny autofit text, contrast, placeholder/master collisions, font substitution, missing CJK/math/Greek glyphs, image distortion/cropping, figure/table numbering, and visible evidence citations. Inspect notes in the PPTX separately. Regenerate PDF/PNGs and hashes after every accepted final change.

## Executable helpers and review boundary

`build_deck.py` validates source hashes/sizes, exact slide count and timing, real layout/placeholder selection, native tables/text/callouts, sourced-image aspect ratio, and actual notes. Placeholder body text inherits the template/layout font-size hierarchy rather than receiving a blanket run-level override; only standalone fallback textboxes receive the helper default. Use a draft plan in work and write the resolved plan to output. Optional `visual.table` contains exact `headers`/`rows`; source crop coordinates are integer pixels; callout geometry is slide-relative. The build report records template/output hashes, layout/shape targets, notes hashes, restored template parts, and any notes-supporting parts added by python-pptx.

`render_deck.py` discovers declared resources and PATH tools, supports LibreOffice/PowerPoint export and Poppler/MuPDF/Ghostscript/ImageMagick/declared PyMuPDF rasterization, and records commands/logs/versions/hashes/counts. It refuses zero-exit/no-output and slide/PDF/PNG count mismatches. PDF/PNGs are generated and counted in temporary staging paths, then published with per-file atomic replacement only after the complete pipeline verifies. A pre-publication failure preserves previous artifacts for rollback, marks `status: failed`, binds the record to the new input hash, and lists preserved paths as `artifacts_not_verified_for_input`; they are not a successful render of the new deck. Publication across several files is not a single filesystem transaction, so any publication error requires inspection and rollback. `quality_gate.py` writes one checklist per page and requires explicit reviewer evidence for visual and narrative acceptance; automated font/density/token checks are not a visual or scientific judgment.

For every page inspect and record: full-page inspection, text clipping/overflow, placeholder/footer collisions, fonts/glyphs, exhibit labels/units, image aspect/crop, citation legibility, and additive notes. Narrative review separately passes or fails action title, one primary claim, evidence fit, audience relevance, readable exhibit, additive notes, and limitations. `review_required`, missing PNGs, or any failed check is not acceptance and produces no score.

Run `test_synthetic.py` for the real minimal-template success/failure/determinism suite. Its JSON summary identifies dependency skips; a skipped Office export is not a render success.

## Mechanical audits and their boundary

`audit_presentation.py` checks readable ZIP/XML, slide order/count, slide→layout→master lineage against template, declared placeholders, plan/source/evidence completeness, timing, notes presence/nonduplication, exact result `case_id` and contract field presence, version/diff paths, protected baseline parts in edit mode, PDF signatures/page markers, PNG signatures/dimensions, and required record files. It also requires `export_record.json` to be `complete` and verifies the recorded final PPTX input hash/path, PDF hash/path/page count, and every final PNG path/hash/count against the delivered bytes, preventing stale structural previews from being accepted as the current export. It exits `0` with no errors, `1` with audit errors (or warnings under `--warnings-as-errors`), and `2` for setup/input failures.

`pptx_diff.py` compares package parts and visible slide/notes text; `--enforce-scope` rejects out-of-scope local changes. Neither helper compares every numeric token to the paper, understands causality, judges design, detects every renderer defect, or guarantees PowerPoint compatibility. Human/agent source review and full-slide visual review remain mandatory and must be recorded separately.

Missing tools, fonts, layouts, source figures, or valid export are disclosed limitations. Do not convert scientific review uncertainty into a mechanical “pass,” and do not convert a mechanical pass into a scientific certification.
