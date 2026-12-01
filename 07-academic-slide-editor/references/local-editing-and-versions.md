# Source-preserving local edits and version diffs

## Immutable baseline and target map

For edit/adapt mode, hash and copy the supplied starting deck before opening it with any library. The baseline is never overwritten. Record its slide order from `ppt/presentation.xml`, slide relationship IDs, layout/master targets, shape IDs/names, placeholder types/indexes, text fingerprints, notes, media hashes, embedded objects, custom XML, macros if any, and unknown parts.

Resolve each edit to a target tuple such as:

```json
{
  "slide_number": 3,
  "slide_part": "ppt/slides/slide3.xml",
  "shape_id": 17,
  "shape_name": "Result text",
  "placeholder": {"type": "body", "idx": 1},
  "text_fingerprint": "sha256 of normalized pre-edit shape text",
  "operation": "replace_text"
}
```

Slide number alone is insufficient after insert/delete/reorder. Shape name alone is not unique. If any identity component disagrees, stop as ambiguous rather than choosing the nearest match. The example tuple illustrates structure only.

## Scoped package edit

1. Copy every member of the parent PPTX ZIP to a new candidate, preserving bytes and member metadata where practical.
2. Replace only authorized slide/notes parts and explicitly required dependent relationships, media, or `[Content_Types].xml` entries. Do not drop unknown parts because the current library cannot interpret them.
3. For text edits, modify the specific shape’s text runs while retaining run/paragraph properties unless restyling is authorized. Do not reconstruct all runs and lose hyperlinks, math, language tags, or formatting. For notes, target the notes slide related to that specific slide, not a global notes part.
4. For sourced image replacement, add/relate the actual new asset only on the target slide; preserve original numbering/caption and record its source. Do not replace a same-named media part used by other slides without checking relationship usage.
5. Do not touch slide masters, layouts, theme, presentation slide size, or other slides during a local edit. Insert/delete/reorder or master changes are structural operations requiring explicit task authorization and expanded review.
6. Preserve macros and signatures only if the runtime can legitimately do so. Editing a signed package may invalidate signatures; disclose this rather than claiming intact signing. This Skill’s helpers audit `.pptx` ZIP/XML, not macro execution.

If a library round-trip changes unrelated parts, use a package-level edit or reject the candidate. “Visually unchanged” is not proof that embedded data or unknown parts survived.

## Version index

`versions/index.json` records a linear or explicitly branched history, never an overwritten ambiguous “final-final” file:

```json
{
  "schema_version": "1.0",
  "case_id": "exact case identifier",
  "baseline": {"path": "actual starting deck or empty for generation", "sha256": "actual hash"},
  "versions": [{
    "version_id": "v001",
    "parent": "baseline or v000",
    "candidate_path": "actual work path",
    "candidate_sha256": "actual hash",
    "instruction": "actual requested operation",
    "reason": "task/scientific/layout reason",
    "targets": ["actual scoped targets"],
    "diff_path": "versions/v001/diff.json or empty before comparison",
    "status": "candidate|accepted|rejected|final",
    "verification": "actual package/scientific/render checks and limitations",
    "timestamp_utc": "actual UTC timestamp"
  }],
  "final_version": "v001 or empty"
}
```

Generation starts from the template and still records versions/diffs between candidates; edit mode starts from the immutable starting deck. Keep candidate binaries in `/app/work`; deliver JSON diffs/index and the actual final binary in `/app/output`. Do not label a version accepted before reviewing its diff and render.

## Executable scoped editor

Resolve the installed Skill directory from its actual runtime location, then run:

```bash
: "${SKILL_DIR:?Set to the installed 07-academic-slide-editor directory}"
python "$SKILL_DIR/scripts/scoped_edit.py" \
  --baseline /input/starting_deck.pptx --operations /app/work/v001.operations.json \
  --work-root /app/work/editor --output-root /app/output
# A later version names the actual previous candidate:
python "$SKILL_DIR/scripts/scoped_edit.py" \
  --baseline /input/starting_deck.pptx --parent /app/work/editor/versions/v001/candidate.pptx \
  --operations /app/work/v002.operations.json --work-root /app/work/editor --output-root /app/output
```

An operations file is explicit and versioned:

```json
{
  "case_id": "exact actual case id",
  "version_id": "v001",
  "instruction": "actual local instruction",
  "reason": "actual presentation/scientific reason",
  "author": "actual operator or tool identity",
  "operations": [{
    "operation": "replace_text",
    "target": {
      "slide_number": 3,
      "slide_part": "ppt/slides/slide3.xml",
      "shape_id": 17,
      "shape_name": "Result text",
      "placeholder": {"type": "body", "idx": 1},
      "text_fingerprint": "SHA-256 of normalized pre-edit shape text"
    },
    "old": "exact wording occurring once in this shape",
    "new": "bounded wording with every protected scientific token unchanged"
  }]
}
```

Supported operations:

- `replace_text`: requires the parent shape text fingerprint; edits only the matching run range and preserves unrelated runs/properties. `whole_shape: true` requires the exact full old text and retains existing runs rather than constructing a new shape.
- `edit_notes`: targets the notes part related to the selected slide and requires `target.notes_fingerprint`. Supply `notes.transition`, `notes.emphasis`, and `notes.backup`; recognized evidence/limitation suffix sections are preserved. Complete `text` is also accepted after token checks. A missing notes part is rejected honestly rather than triggering a destructive package round-trip.
- `move_shape`: uses integer EMU `dx`/`dy` or absolute `left`/`top`, with optional `width`/`height`; rejects negative/out-of-slide bounds and group transforms.
- `replace_sourced_image`: targets a picture with stable identity, requires evidence (`source_id`, one-based `pdf_page`, `verbatim`), verifies optional asset hash, adds a unique media part/relationship, contain-fits within the original picture box, and leaves shared/original media intact. PNG/JPEG are supported without imaging dependencies. An omitted `crop` deliberately removes the old asset's `srcRect` and shows the full replacement; an explicit integer-pixel `crop: [left, top, right, bottom]` (or equivalent edge-key object) is converted to `srcRect` and aspect fitting uses the cropped pixels. Existing media names with different bytes are never reused.

Numbers/units, figure/table/equation numbers, bracket citations, and DOIs are protected. If a correction changes them, set `authorized_scientific_change: true` and provide evidence on that operation; the record still says independent source review is required. This is an authorization gate, not automated scientific verification.

The editor copies every parent ZIP member and metadata, replaces only authorized XML parts/additions, invokes the sibling `pptx_diff.py` with enforced slide scope, and appends `versions/index.json` plus `change_record.json`. Rejections preserve an unchanged candidate, real diff, version record, and error. Success means `status: candidate`; rendering, scientific review, acceptance, and final selection are separate.

## Deterministic diff helper

```bash
python "$SKILL_DIR/scripts/pptx_diff.py" --before parent.pptx --after candidate.pptx \
  --output diff.json --expect-slide 3 --allow-part docProps/core.xml --enforce-scope
```

The helper compares every ZIP member by SHA-256; parses presentation slide order; emits per-slide and per-notes visible text diffs; classifies added/removed/changed XML, relationships, media, embedded objects, and metadata; and checks master/layout/theme preservation. It inventories broken internal relationship targets, duplicate relationship/shape IDs, connector endpoint references, and chart external-data/workbook links. `--enforce-scope` rejects only newly introduced integrity regressions (pre-existing damage remains disclosed in `before_integrity`/`after_integrity`), even if the damaged part was named by `--allow-part`. Repeated `--expect-slide N` declares the only slides allowed to differ under `--enforce-scope`. Repeated `--allow-part NAME` permits explicit non-slide exceptions such as a real modified timestamp; it does not permit masters/layouts/themes or unrelated scientific media without separate manual review.

Exit `0` means the requested mechanical scope rule passed, not that the edit is desirable or scientifically correct. Exit `1` identifies out-of-scope changes or package violations. Exit `2` means invalid invocation/input. Without `--enforce-scope`, the command only reports and never approves scope.

## Review and rollback

For each candidate compare intended operations with actual diff, inspect source fidelity and protected literals, then render and inspect both changed and unaffected slides. Reject candidates with collateral changes, unreadable rendering, or scientific drift. Roll back by selecting a prior intact candidate and creating a new version that names the rejection; do not erase the rejected version’s record.

A local edit can alter shared media, notes masters, core properties, or app statistics indirectly. Review all changes and explain acceptable metadata differences. Final PDF/PNG renders must come from the exact hash of the delivered PPTX.
