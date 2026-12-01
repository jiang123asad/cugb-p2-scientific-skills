# IR and audit contract

This is the normative schema consumed by `scripts/schematic_tool.py`. JSON is UTF-8. Unknown keys are preserved by edits but rejected only when they violate a stated requirement. IDs match `[A-Za-z][A-Za-z0-9_.-]*` and are globally unique across entities, attributes, and relations.

## Top level

```json
{
  "schema_version": "1.0",
  "case_id": "synthetic-demo",
  "ir_version": "1",
  "canvas": {"width": 960, "height": 540, "background": "#ffffff"},
  "sources": [],
  "entities": [],
  "attributes": [],
  "relations": [],
  "uncertainties": []
}
```

`case_id` must exactly equal the input case. Canvas dimensions are integer pixels/points in `[64,4096]`; color is six-digit hex. `ir_version` is an author-controlled string, not a fabricated source version.

## Sources and exact locators

Source record:

```json
{
  "id": "S1",
  "path": "/input/source.txt",
  "sha256": "64 lowercase hex characters",
  "media_type": "text/plain",
  "source_version": null
}
```

Use `source_version:null` when no explicit version exists. Each element has `source_refs`, a nonempty list. A UTF-8 text reference is:

```json
{
  "source_id": "S1",
  "locator": {
    "kind": "text_bytes",
    "start": 0,
    "end": 12,
    "quote": "exact quote",
    "line_start": 1,
    "line_end": 1
  }
}
```

Offsets are zero-based UTF-8 **byte** offsets with an exclusive end. The decoded slice must exactly equal `quote`; lines are one-based and inclusive and are checked. Quotes need not contain a whole line. Do not point to `/app/work` for a text source when the actual source is in `/input`.

For PDF page text, use this only after real extraction:

```json
{
  "source_id": "S2",
  "locator": {
    "kind": "pdf_page_text",
    "page": 3,
    "start": 42,
    "end": 58,
    "quote": "exact page text",
    "extraction_path": "/app/work/S2.pages.json",
    "extraction_sha256": "64 lowercase hex characters",
    "extractor": "actual tool and version",
    "command": "actual extraction command"
  }
}
```

The sidecar is UTF-8 JSON `{"source_path":"/input/source.pdf","source_sha256":"...","pages":["page one text", "..."]}`. Page indexes and string offsets are zero-based inside the sidecar, while `page` is one-based; offsets count Unicode code points in the decoded page string. The validator checks the original PDF hash, sidecar hash and identity, page, interval, and quote. It does not certify extractor correctness; visual page verification and extraction limitations remain uncertainties. Other source types are not silently accepted: convert verifiable text to this representation or leave a `missing_source` uncertainty.

For visual source geometry, labels, or connections, add a region reference instead of pretending a text quote proves the pixels:

```json
{
  "source_id": "S2",
  "locator": {
    "kind": "pdf_page_region",
    "page": 3,
    "bbox": [72, 120, 420, 510],
    "coordinate_origin": "top_left",
    "extraction_path": "/app/work/S2.pages.json",
    "extraction_sha256": "64 lowercase hex characters",
    "extractor": "actual tool and version",
    "command": "actual page-geometry inspection command"
  }
}
```

The same hashed sidecar must include `page_sizes`, one entry per page, such as `{"width":612,"height":792,"unit":"pt"}`. `bbox` is `[x0,y0,x1,y1]` in those PDF points, with positive area and inside the declared page; `coordinate_origin` is `top_left` or `bottom_left`. The check binds the original bytes, sidecar, page and bounds. It does **not** certify that the region contains the claimed feature: inspect the actual rendered region and retain ambiguity/missing-source uncertainty where appropriate. Combine region and exact text locators when both support the element.


## Elements

Entity:

```json
{
  "id": "E_A",
  "label": "A",
  "kind": "source-defined-kind",
  "source_refs": [],
  "version": "1",
  "change_record": [{"version":"1","change":"created","evidence":"initial extraction"}],
  "layout": null
}
```

Optional `layout` is `{"x":10,"y":20,"width":180,"height":80}` in canvas units. Automatic layout is used when null. `kind` is descriptive only; do not invent a biological classification when the source gives none—use `"unspecified"`.

Attribute:

```json
{
  "id": "AT_A_1",
  "entity_id": "E_A",
  "key": "state",
  "value": "active",
  "unit": null,
  "source_refs": [],
  "version": "1",
  "change_record": [{"version":"1","change":"created","evidence":"initial extraction"}]
}
```

`value` may be a sourced string or number. `unit` must be null unless explicitly sourced. Attributes render inside their entity and never become independent facts.

Relations use exactly one of these shapes (plus common `id`, `label`, `source_refs`, `version`, `change_record`):

```json
{"id":"R_C","type":"containment","parent":"E_COMPLEX","children":["E_A","E_B"]}
{"id":"R_P","type":"parallel","members":["E_A","E_B"]}
{"id":"R_U","type":"upstream","from":"E_A","to":"E_B"}
{"id":"R_X","type":"causal","from":"E_A","to":"E_B","polarity":"positive"}
{"id":"R_T","type":"temporal","from":"E_A","to":"E_B"}
```

`label` may be null or sourced text. Causal polarity is `positive`, `negative`, or `unspecified`; `unspecified` requires an attached uncertainty. Self loops, duplicate members, unknown endpoints, multiple containment parents, multiple containment relations for one parent, and containment cycles are errors. Directed cycles are errors for the deterministic baseline; represent feedback only after choosing an explicit-layout extension, which this tool does not claim to support.

Uncertainty:

```json
{
  "id": "U1",
  "kind": "missing_source",
  "element_ids": ["R_X"],
  "message": "Directness is not reported.",
  "source_refs": []
}
```

Kinds are `missing_source`, `contradiction`, `ambiguity`, `rendering_limitation`, and `runtime_failure`. A contradiction includes source refs for both claims. Runtime failures belong in the result even when the IR itself cannot be completed.

## Layer and export records

Renderer layer order is fixed: `background`, `containment`, `parallel-guides`, `relations`, `entities`, `attributes`, `labels`, `legend`, `annotations`. Their native group IDs are `_layer-<name>`; markers and legend groups likewise use a leading `_`, so they cannot collide with scientific IDs (which must start with a letter). Every visible scientific element has a stable SVG `id` equal to `data-element-id`; text remains text. XML character validity, duplicate IDs, dimensions, and resolved marker references are checked. A later targeted edit must not renumber unchanged elements.

`render` writes `export_audit.json` containing tool/schema versions, input IR SHA-256, selected renderer/version/commands, artifact hashes/sizes, SVG dimensions/layers/text count, PNG dimensions/color type, PDF page/font evidence when available, warnings, and `elements`. Each element export record includes its source refs, version, full change record, SVG ID, and whether SVG/PNG/PDF emission occurred. “Emitted” is not equivalent to “scientifically correct” or “journal compliant.” External-renderer font embedding is `null`/unknown unless separately established; the fallback explicitly reports non-embedded Helvetica. SVG, fallback PNG, and fallback PDF share entity/attribute/relation labels, legend text/layout, uncertainty annotation, relation markers, and canvas background; fallback typography remains limited.

Rendering occurs in a temporary staging directory under the requested output. On success, final paths replace staging paths in the audit and the five-file bundle is published with rollback of replaced files on publish failure. On render/export/strict-audit failure, the previous bundle is retained and `<stem>.render_failure.json` records the actual error plus preserved hashes; staged files are removed. The failure sidecar never asserts that the attempted IR was published. Renderer command arrays may contain actual temporary paths because they are execution evidence, not a rerunnable final-path command.

`design_audit.json` checks conservative text bounds and exact editable-text/IR mapping, entity/text collisions, entity-stroke clipping, connector endpoint geometry and crossings, final-scale font/stroke minima, WCAG-style color contrast, semantic non-color cues, complete legend/source/version mappings, and a byte-identical SVG rerender. Parallel diagonal connectors are intersected with the actual source/target rectangle boundaries rather than shifting already-computed endpoints. Set `--final-scale` to `target_width_pt / canvas.width` when canvas units are points; otherwise state the actual unit conversion used. Text width and contrast checks are heuristic and do not replace rendered-page inspection at reference and full size. `--strict` also rejects warnings.

`verify-rerender` compares the final SVG bytes with a fresh in-memory render from the same normalized IR and tool. `audit-edit` compares before/after IR and SVG: original source paths/hashes must be unchanged; unchanged scientific elements retain XML, versions, and change records; each changed element gets a new version and an appended change record. For a removed element, the revised IR must include a top-level `edit_record` entry such as `{"element_id":"R_OLD","operation":"remove","rationale":"source no longer supports it","source_refs":[...]}`. This audit proves preservation mechanics, not the scientific justification for the edit.

`local-edit` is the optional native-SVG route for a single wording change. It requires `--input`, a separate `--output`, `--element-id`, exact `--expected-old`, `--new-text`, `--expected-version`, a different `--new-version`, `--rationale`, `--evidence`, and `--audit`. It uses XML parsing plus byte spans, requires one unambiguous simple `<text>` match and one target version, patches only those spans, refuses duplicate IDs/input overwrite, and records input/output hashes. Wrong old values leave both input and any existing output unchanged. It cannot edit nested text markup, geometry, connectors, or arbitrary Office/native formats; use the IR route or native editor for those. After local editing, regenerate PNG/PDF from that SVG with a real available renderer and do not run the IR byte-rerender gate as though the old IR had changed.

## result.json rules

`init-result` copies every key in `case.json.output_contract` into the top-level result with a type-compatible empty value. If the contract itself is a JSON Schema object with `type:"object"` and `properties`, those properties are the output fields; otherwise the contract mapping's own keys are the fields. It retains `case_id`, adds `status:"partial"`, an explicit initialization uncertainty, empty `failures`, and `provenance`, and records that initialization occurred. The author/agent then fills fields according to the actual contract rather than assuming fixed English field names.

When updating, preserve exact `case_id`, all original keys and nested schema keys, completed values, and original sources. Point contract path fields only to existing final files under `/app/output`. Keep intermediate extraction and IR under `/app/work` unless the contract explicitly requests IR as a final editable source. `audit-result` verifies required contract keys recursively, case identity, allowed status, absolute or recognizable relative contract artifact paths, and containment of referenced/audited artifacts under the command's `--artifact-dir` (normally `/app/output`). It also checks the export audit's per-element records when present. It cannot infer undisclosed platform-specific value constraints.
