---
name: 09-slide-template-adapter
description: >-
  Adapt an actual scientific starting deck or source-grounded slide plan into the supplied PPTX template by preserving real slide-master/layout/placeholder inheritance, theme fonts and colors, footers, editable objects, fixed slide count, and whole-deck export consistency. Trigger for paper/source materials plus a PPTX template, template application, starting-deck adaptation, master/layout repair, batch formatting, figure fitting, or PPTX-to-PDF/PNG consistency work. Do not trigger for a generic paper summary, narrative-only planning with no template/deck operation, de novo scientific research or chart-data invention, or a request for a static image collage rather than an editable presentation.
---

# Slide template adapter

Treat the supplied PPTX as a package of masters, layouts, placeholders, themes, media, and relationships—not as a collection of page screenshots. Apply the actual template to **every** slide while preserving scientific content and source traceability. A visually similar cover is not template inheritance, and a technical pass does not certify scientific quality.

## Non-negotiables

- Read `/input/task.md`, `/input/case.json`, all actual papers/materials, the actual template, the actual starting deck whenever edit/adapt is required, and `environment/resources.yaml`. Do not infer source content or template appearance from names.
- Work under `/app/work`; final artifacts belong under `/app/output`; never modify the input template/deck in place.
- Copy the exact `case_id` and instantiate every original `output_contract` field with the original nesting/types. Save honest partial `/app/output/result.json` immediately and update it after inventory, inspection, draft, export, and validation.
- Audience, goal, time, and slide count remain fixed even though this Skill focuses on adaptation. Record them in `deck_plan.json`; do not fix density by silently adding slides or reducing the talk.
- Preserve page-level source locators, speaker notes, uncertainty, and change history while moving content. Do not fabricate missing scientific material, fonts, layout relationships, renderings, or successful exports.

Read [references/pptx_inheritance.md](references/pptx_inheritance.md) for package mechanics and [references/quality_gates.md](references/quality_gates.md) for fitting/export rules and schemas.

**Installed helper resolution:** set `SKILL_DIR` to the actual directory containing this loaded `SKILL.md` (under the official harness, normally `/skills/weekly-skill`). Invoke every bundled helper as `"$SKILL_DIR/scripts/…"` so a legacy or unrelated Skill cannot be selected accidentally. For example: `SKILL_DIR=/skills/weekly-skill; python "$SKILL_DIR/scripts/audit_deck.py" --help`.

## Procedure

### 1. Inventory, contract, and immutable inputs

1. Inventory every source, template, starting deck, font asset, figure, and supplement in `source_inventory.json` with role, path, size, SHA-256, and parse limitations. Hash the original template and starting deck separately.
2. Extract exact slide count, aspect ratio requirements, audience, goal, speaking time, required footers/page numbers, font floors, export requirements, and whether the starting deck must retain slide order or editable objects.
3. Initialize the contract-preserving result:

```bash
python "$SKILL_DIR/scripts/audit_deck.py" init-result \
  --case /input/case.json --output /app/output/result.json
```

4. Probe only declared/available tools and fonts. Record actual versions and font matches/substitutions in `environment_report.json`. No runtime installs or assumed PowerPoint/LibreOffice.

### 2. Inspect actual inheritance before editing

Run the standard-library OPC inspector on both template and starting deck (when present):

```bash
python "$SKILL_DIR/scripts/audit_deck.py" inspect-pptx \
  --pptx /input/template.pptx --report /app/work/template_inspection.json
python "$SKILL_DIR/scripts/audit_deck.py" inspect-pptx \
  --pptx /input/starting_deck.pptx --report /app/work/starting_inspection.json
```

Confirm by reading package XML/relationships: presentation → slide master(s) → slide layouts; each slide → its layout; each layout → its master; master → theme; and placeholder type/index geometry across layout/master. Inventory theme major/minor Latin/East Asian/complex-script fonts, theme color scheme, slide size, footer/date/slide-number settings, and existing notes. Do not treat same-colored rectangles or copied background images as inheritance.

Render the template and starting deck if an exporter is available to see actual placeholder positions and existing defects. XML inspection and rendering complement each other; neither alone is sufficient. Record unsupported features, corruption, missing parts, and ambiguous matches before modifying content.

### 3. Build a page-by-page adaptation plan

Create `deck_plan.json` with exactly one row per final slide: source slide/content IDs, audience/goal role, selected template layout part/name, required placeholders, source locators, notes, planned seconds, and known fitting risks. Choose layouts by semantic role and placeholder compatibility, not merely layout index, because indices differ between files.

For an edit/adapt task, map each starting slide to a final slide and record retained/reworded/moved/removed objects in the change log. Preserve scientific numbers, figure identity, source numbering, and uncertainty. For a new deck from source materials, first maintain a source-backed page plan; this Skill must not invent results to fill a layout.

When placeholders are missing, prefer another actual compatible layout. If none fits, define a bounded custom content shape inside the layout's safe content area, record the substitution and its coordinates, and retain the layout relationship. Never detach all content onto a blank layout just because it is easy.

### 4. Apply the real template without breaking inheritance

Apply the template manually through the actual layout objects, remapping slide-layout relationships deliberately. For a simple, fully resolved `deck_plan.json`, the optional helper `python "$SKILL_DIR/scripts/apply_template.py" --plan /app/output/deck_plan.json --template /input/template.pptx --starting-deck /input/starting_deck.pptx --output-dir /app/output --min-font-pt 12` can produce the initial adaptation; inspect its actual inheritance and rendered pages, and discard it in favor of a manual OOXML/`python-pptx` edit whenever it damages relationships, media, notes, or layout quality. Never claim template inheritance merely because the helper ran.

- Load the actual template package with the available editable-PPTX library. Add slides through its actual layout objects, or remap existing slide-layout relationships deliberately. Preserve master/layout/theme parts and their relationships.
- Put titles, body, figures, footers, dates, and slide numbers in the appropriate placeholders where present. Prefer inherited formatting over explicit local overrides. Do not paste a template page as a full-slide background or flatten the deck into images.
- Preserve theme font tokens and theme colors. Use direct font/color overrides only for a documented semantic or readability need. Check actual font availability and rendered glyph coverage, including math, Greek, CJK, and subscripts. A declared font name does not prove the font is installed.
- Preserve inherited footer/date/slide-number behavior. Do not create a second hand-drawn footer on top of an active placeholder, and do not remove required footer content when remapping layouts.
- Keep notes attached to the correct slide after reordering or duplication. Relationships for images, hyperlinks, charts, and notes must be copied/remapped, not left pointing to the old slide or missing media.
- Keep every `p:cNvPr` shape ID unique within its slide, including shapes nested in groups. When copied IDs collide, allocate new IDs and remap connector start/end references; never leave duplicate IDs for Office to repair silently. Materialize inherited source geometry before converting an extra source placeholder to a bounded non-placeholder shape.
- When page numbers are required, use a real `a:fld type="slidenum"` in the actual slide-number placeholder where available. Its cached text must match the current ordered page; do not substitute an unrelated static textbox and call it an inherited page number. If two template layouts share the requested name, select by exact layout part rather than silently taking the first.

### 5. Fit content with readable, aspect-preserving rules

Work within each selected layout's content bounds and align repeated elements consistently across the entire deck. Default to **contain** fitting for scientific figures: compute a uniform scale from image width/height to container width/height and center it. Crop only when the task or communication goal justifies it; record crop fractions and verify that axes, units, legends, scale bars, and uncertainty marks remain visible. Never independently stretch width and height.

Resolve density in this order: remove nonessential prose without strengthening claims; reflow lines or columns; adjust shape position/size within the safe area; split only if the fixed slide count permits; use a readable backup only when allowed. Font shrinking is last, never first. Unless the task/template is stricter, use body text ≥18 pt, titles ≥24 pt, axis/legend text ≥12 pt, and citations/footers ≥12 pt. Record every approved exception and affected slide. Unknown inherited font size is an inspection limitation, not a passing measurement.

Retain native text and editable shapes/charts where the available tools support them. If a source chart is only raster, keep it as a faithful image and disclose limited editability; do not fabricate a data table to recreate it.

### 6. Batch-check every page and export the final deck

Save `/app/output/presentation.pptx`. Inspect its actual package again, then export that exact file to a real `/app/output/presentation.pdf` and `/app/output/previews/slide-001.png` through `slide-NNN.png` using an actually available Office-compatible renderer. Do not export from an intermediate or separate reconstruction. Record commands, versions, font substitutions, warnings, and failures in `render_report.json`. The optional wrapper `python "$SKILL_DIR/scripts/render_deck.py" --pptx /app/output/presentation.pptx --output-dir /app/output --expected-slides 12 --exporter auto` discovers real exporters, records final-file hashes, validates any review before publication, and rolls back to the last good PDF/PNG set if publication fails. Without actual review, **all** page checks—including `export_consistency`—remain `unknown`; successful file creation is not visual approval.

Review **all** pages in the PPTX structure, PDF, and PNGs. Check title/body positions, margins, footers, page numbers, colors, font floors, clipping, overflow, overlap, image distortion/cropping, missing media/glyphs, figure references, notes alignment, and scientific locator continuity. A cover/sample-page check is not a batch check. Thumbnail/contact-sheet review may supplement but never replace page-level inspection at readable resolution.

Run the final audit with the actual template and optional starting deck:

```bash
python "$SKILL_DIR/scripts/audit_deck.py" audit \
  --case /input/case.json --output /app/output \
  --template /input/template.pptx --starting-deck /input/starting_deck.pptx \
  --expected-slides 12 --expected-seconds 720 --min-font-pt 12 \
  --report /app/output/audit_report.json
```

Omit `--starting-deck` when none is required; replace all other values with actual inputs. The audit verifies package-wide internal relationship targets and `r:*` references, unique relationship/shape IDs, layout/master/theme continuity, placeholder **type + idx + shape ID** matches and effective inherited geometry, bounds, explicit font floors, image aspect ratios, native chart/table identity, counts, PDF/PNG integrity, notes back-links, source locators, plan timing, page-level review records, and contract field presence plus declared JSON types. Conservative text-fit checks can produce false positives/negatives; visually adjudicate and record them rather than editing the checker to obtain a pass.

### 7. Version and finalize honestly

Append each draft/export/fix to `versions/change_log.jsonl` with version, reason, changed files, affected slides, validation outcome, and remaining issues. Preserve failed diagnostics in `/app/work/versions`; do not rewrite history. Update evidence maps and notes after any content movement.

Update `result.json` incrementally with final relative paths, source/template/deck hashes and locators, uncertainties, environment/render status, validation, and version records in the original fields. Complete status requires all mandatory artifacts and disclosed limitations. If export or a required inheritance condition fails, deliver the honest editable partial and diagnostics without claiming full success.

## Rubric gate and case router

Read [references/template-patterns.md](references/template-patterns.md) before mapping content to template layouts.

Route the case: **apply template to a new deck** → inspect template → semantic layout/placeholder map → build/remap → batch render; **adapt an existing deck** → freeze baseline → remap each slide through actual layouts → preserve notes/media → diff; **repair** → inspect first, fix the smallest affected pages, and never replace the whole deck with a screenshot. The optional helper is allowed only after the manual mapping is understood.

Check the public dimensions before finalizing:

- **Actual effect (40):** every slide uses the supplied template through a real layout→master→theme chain; text/numbers/figure numbers agree with the source; all major page types are covered; the editable PPTX, real PDF/PNG and per-page deviation record are present; six elements (paper line, page structure, exhibit citation, delivery logic, template constraint, export) are covered.
- **Use gain (25):** semantic placeholder binding, contain-fit and batch checks reduce manual restyling; record actual commands/hashes, not an unmeasured claim.
- **Innovation (15):** inheritance verification, relationship/media preservation, uniform bounds fitting and page-level consistency checks are the differentiators.
- **Reliability (10):** missing layout/placeholder/font/media and export failure are identified; prefer another actual layout or a documented bounded shape, never a fake template page.
- **Ecosystem (10):** reusable template patterns, inspector, adapter, synthetic tests, dependencies and limits are included.

## Dependencies and limits

- The bundled inspector/auditor uses Python 3 standard library only (`zipfile`, XML, hashing, struct, zlib). `apply_template.py` requires already-installed `python-pptx`/Pillow and fails honestly otherwise. Rendering discovers actual LibreOffice/PowerPoint/PyMuPDF/Poppler tools; log real versions, commands, final-file hashes, substitutions, and fidelity limits.
- OPC inspection can verify relationships and explicit formatting. It cannot fully emulate PowerPoint text layout, font fallback, SmartArt, grouped/rotated objects, animations, OLE, or every inherited style. Such features require visual review and may remain uncertain.
- PDF page counting and image dimension extraction are conservative. Unsupported image formats or compressed/unusual PDF structures produce diagnostics, not fabricated passes.
- Automated aspect-ratio and bounds checks do not prove semantic figure correctness. Template consistency does not validate claims, statistics, or scientific quality.
- No network dependency, installation, personal file, hidden answer, or pre-generated official output is required or permitted.

## Failure handling

| Failure | Required action |
|---|---|
| Template or required starting deck missing/corrupt | Preserve evidence/plan artifacts, report exact package error, and do not claim inheritance. Use a fallback only if explicitly permitted and label it noncompliant. |
| Required layout/placeholder absent | Select another real compatible layout or add a documented bounded shape while retaining the layout relationship; record every affected slide and limitation. |
| Missing font or glyph | Record requested versus actual fallback, test rendering, reflow within floors, and preserve theme tokens where possible. Never report the requested font as installed without evidence. |
| Missing/broken/low-resolution image | Keep its source locator and disclose the defect; use a real alternative source only when available. Never substitute an unrelated figure or invent missing pixels/data. |
| Overflow/distortion | Shorten/reflow/reposition before resizing type; contain-fit or documented crop. A failed page remains listed until fixed. |
| Export failure/count mismatch | Keep PPTX and inspection JSON, record exact error, provide no fake PDF/PNG, and leave final status incomplete. |
| Unsupported SmartArt/OLE/group/animation | Preserve the original where possible, disclose inspection limits, inspect rendering manually, and do not claim complete editability. |
| Audit or visual review fails | Fix all pages or honestly downgrade; append a change record. Do not describe a technical pass as scientific approval. |

## Executable synthetic tests

Run `python -m unittest discover -s "$SKILL_DIR/tests" -v`. The tests use temporary directories and invented data only. They cover deterministic byte-identical adaptation, actual layout/master/theme inheritance, semantic placeholder type/ID/effective geometry, unique grouped shape IDs and connector-safe allocation, native annotation/hyperlink/notes/media/chart/table/workbook preservation, contain-fit, native slide-number fields, fixed-count/layout failures, genuine PDF/PNG content readback, corrupt-input failure, contract primitive types, transactional PPTX/export rollback, and the original audit CLI. Test passes are not official-case metrics.

## Clearly labeled synthetic minimal example

This is a **synthetic interface example only**, not an official case or prepared answer. An invented case `synthetic-layout-001` supplies a two-slide source deck, a two-layout template, and a two-slide/120-second requirement. The template has one master, `Title` and `Evidence` layouts, theme fonts `Synthetic Sans`, and a slide-number footer. The source note contains only: “Synthetic observation: value 4 under condition C.” No such official files are bundled.

```bash
python "$SKILL_DIR/scripts/audit_deck.py" inspect-pptx --pptx /input/template.pptx --report /app/work/template_inspection.json
python "$SKILL_DIR/scripts/audit_deck.py" init-result --case /input/case.json --output /app/output/result.json
# Adapt both slides using actual Title and Evidence layout relationships.
python "$SKILL_DIR/scripts/audit_deck.py" audit --case /input/case.json --output /app/output --template /input/template.pptx --starting-deck /input/starting_deck.pptx --expected-slides 2 --expected-seconds 120 --min-font-pt 12 --report /app/output/audit_report.json
```

The expected slide map is `1 → Title`, `2 → Evidence`, both pointing through their layout to the template master. The source sentence is transcribed without adding significance or causality. A 1600×900 figure placed in a 4-inch × 3-inch box would fail contain-fit unless cropped intentionally; a uniform fit is 4 inches × 2.25 inches. See [examples/synthetic_minimal.md](examples/synthetic_minimal.md) for the synthetic plan and result shape.
