# PPTX production, rendering, and quality control

## Dependency selection

Use only tools actually listed/found in the runtime. Record executable and module versions. The audit, bootstrap, rendering-discovery/count checks, and narrative/visual gate use Python 3.8+ standard library. `build_deck.py` requires an actually importable `python-pptx` plus Pillow and otherwise exits `2` with a clear dependency error. `render_deck.py` additionally requires a real discovered Office/LibreOffice exporter and PDF renderer. No dependency is bundled or installed silently.

Useful capabilities, when present, are: PDF text and image extraction, page rasterization, `python-pptx` or another OOXML editor, LibreOffice/PowerPoint export, and PDF-to-PNG rendering. A tool being importable does not prove its renderer works; perform a real export and inspect outputs.

## Genuine template inheritance

An output PPTX inherits the supplied template only if its slides relate to actual slide layouts copied from that template, those layouts relate to the supplied slide master, and theme/master/layout parts are preserved. Matching colors or a pasted background image is insufficient.

Preferred procedure:

1. Copy the template into the work build directory and open that copy with a template-aware library.
2. Inspect layout names, placeholder types/indexes, dimensions, master/theme relationships, slide size, and existing footer behavior. Save this inventory before creating slides.
3. Choose actual layouts per narrative role. Create slides with those layout objects, then fill placeholders. Use placeholder type and `idx`, not only shape name, which may vary by language.
4. Add independent editable shapes only when no suitable placeholder exists. Keep them within slide safe areas and record why. Do not modify master/layout parts to repair one slide.
5. If cloning OOXML slides, clone relationships for notes, images, charts, and other dependent parts with new unique part names; update `[Content_Types].xml`, `ppt/presentation.xml`, and `ppt/_rels/presentation.xml.rels`. Resolve relative relationship targets rather than concatenating paths naively. Never duplicate presentation slide IDs or relationship IDs.
6. Keep theme fonts/colors and master-owned decorations. A deck generated from a default blank master and then styled like the template fails the inheritance requirement.

The audit compares used layout/master XML hashes with the supplied template and checks slide-to-layout-to-master relationships. Byte differences introduced by a legitimate Office save require investigation and an honest record; do not edit the audit to hide them.

## Scientific visuals and editability

- Prefer native PowerPoint text and tables. Do not rasterize an entire slide to make it look correct.
- Use original source figures or faithful page crops when exact figure pixels matter. Keep axis labels, units, legends, scale bars, and error bars visible; cite the original figure number on the slide.
- If redrawing from a supplied machine-readable table, retain exact values and mark the visual as redrawn with its source. If values must be digitized from pixels, label estimates and uncertainty or decline to redraw.
- A bitmap formula may be inserted as a cropped source image with a non-editability limitation. Do not run uncertain OCR and present the result as an exact equation.
- Charts with no underlying legitimate source data must not be replaced with plausible data. Use the original chart image or disclose unavailability.

## Real export and per-slide previews

A valid workflow normally exports PPTX → PDF and then rasterizes every PDF page. Direct PPTX → PNG is acceptable only if it renders the actual final deck and produces every slide; record the route. PDF/PNG outputs must be newly generated from the delivered PPTX, not template previews or paper pages.

Inspect PDF header/EOF, page count, PNG signatures/dimensions, and one-to-one slide numbering mechanically. Then inspect each rendered slide at usable resolution for:

- text overflow, clipping, autofit shrinkage, orphan lines, and contrast;
- placeholder/master collisions and footer or slide-number correctness;
- image aspect ratio, cropping, resolution, scientific labels, and figure numbering;
- font substitution, missing math/CJK glyphs, superscripts, Greek letters, and symbols;
- speaker notes presence and additive content;
- consistency of slide claim, evidence locator, and rendered content.

Record each attempted export even on failure. A zero exit with no output is a failure. After repair, regenerate all dependent artifacts and update their hashes. Do not report cross-machine fidelity from one renderer.

## Executable production contract

`build_deck.py` accepts the evidence-map schema plus optional `action_title`, `bullets`, `layout_name`, `callouts`, and `visual.table`. `visual.table` has `headers` and rectangular `rows`; every cell is plan-supplied text (not `None` or an implicit string conversion). Callouts use slide-fraction `x`, `y`, `w`, `h` and are native rounded rectangles. Source crops are integer pixel `[left, top, right, bottom]`; the derived image path/hash and original asset hash/size are recorded. Asset identity is checked before cropping. Image insertion uses one free dimension for contain-fit rather than stretching. Source citations retain PDF/printed page and applicable panel/cell/paragraph locators, use wrapped 12 pt text, and receive a bounded multi-line box rather than silently truncating citations. The resolved plan, not the draft, records actual `layout_part`, placeholder indices/types/purposes, asset hashes, and `status: built`.

The builder deliberately does not infer scientific bullets from an abstract, manufacture charts, or accept unknown visual kinds. A layout without enough placeholders receives ordinary editable slide shapes; masters/layouts are not repaired per slide. The build report includes a shape target inventory for subsequent review/editing. PPTX, resolved plan, and report are staged and committed with rollback; a failed overwrite preserves the last good trio. Python-pptx may add a notes master/supporting theme to a minimal template that lacks one; these additions are disclosed, while every supplied slide master/layout/theme part is restored byte-for-byte.

`render_deck.py` reads JSON or scalar YAML resource declarations, then PATH, and also discovers an actually importable PyMuPDF module. Explicit `--office`/`--pdf-renderer` overrides remain subject to executable, version, output, and count verification. Supported Office routes are LibreOffice headless and PowerPoint COM through PowerShell; PDF routes are Poppler, MuPDF, Ghostscript, ImageMagick, or PyMuPDF. Records contain actual argument vectors, logs, versions, timestamps, hashes, page/PNG counts, warnings, and missing artifacts. If PDF page count cannot be parsed, the wrapper records `page_count: null` and a warning, still rasterizes with a real renderer, and cross-checks contiguous PNG count against PPTX slides; it does not hard-fail solely because page count is unknown. Early failures remove stale exports/previews, while genuine partial outputs from an attempted export remain tied to a failed record. Complex YAML needs an actually importable YAML parser or JSON; the fallback parser does not pretend to support anchors/multiline objects.

## Page-level narrative and visual review record

`quality_gate.py` always creates one report entry per slide. Automated checks cover visible action title, one primary claim, evidence locators and exact numeric literals (including numeric substring boundaries), audience takeaway, fixed duration allocation, font/density and speech-pacing risks, native exhibit structure, additive notes, and limitations. Human/agent scientific and visual judgments remain separate. A review file has this shape:

```json
{
  "reviewer": "actual reviewer/agent identity",
  "reviewed_at": "actual UTC timestamp",
  "slides": [{
    "slide_number": 1,
    "visual": {
      "full_page_inspected": "pass",
      "no_text_overflow_or_clipping": "pass",
      "no_placeholder_footer_collision": "pass",
      "fonts_glyphs_legible": "pass",
      "exhibit_labels_units_legible": "pass",
      "image_aspect_crop_correct": "pass",
      "citation_legible": "pass",
      "notes_reviewed": "pass"
    },
    "narrative": {
      "action_title": "pass",
      "one_primary_claim": "pass",
      "evidence_fit": "pass",
      "audience_relevance": "pass",
      "readable_exhibit": "pass",
      "additive_notes": "pass",
      "limitations": "pass"
    },
    "comment": "actual page-specific observations, residual limitations, or reason for rejection"
  }]
}
```

Every slide must appear exactly once. Use `fail` rather than `pass` for any observed defect and repair/rerender before a new review. `review_required` is not acceptance; no numeric quality score is generated.

## Final mechanical audit

The standard-library helper reads OOXML ZIP/XML directly. It checks package integrity, duplicate ZIP members, slide count, unique presentation slide IDs, unique per-slide shape IDs, relationship ID/target/reference integrity, actual layout/master lineage against the template, plan/source/evidence completeness, placeholder declarations, notes, contract fields, real PDF/PNG structure, extra/missing previews, and required records. It emits a JSON report and exits `0` with no errors, `1` with audit errors (or warnings under `--warnings-as-errors`), and `2` for invocation/I/O/setup failures.

The audit does **not** extract scientific truth, compare every pixel, verify all numbers against the paper, measure narrative quality, or prove that a talk is understandable. Those remain explicit review steps with unresolved items disclosed in `result.json`.
