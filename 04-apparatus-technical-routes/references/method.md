# Source-bound apparatus and route method

This reference defines the working representation and review procedure. It contains no official-case facts.

## Evidence and source locators

Use a stable source record for every actual input:

```json
{"source_id":"S1","path":"/input/actual.pdf","kind":"pdf","sha256":"ACTUAL_HASH"}
```

Compute hashes from actual bytes. A `source_locators` entry is `{"source_id":"S1","locator":"page 4, figure 2, pump outlet"}`. Use line ranges for text, sheet/row/column for tables, and image coordinates or a named region for raster evidence. A locator identifies evidence; it is not permission to infer beyond it. If extraction and visual inspection disagree, preserve both observations and record uncertainty.

Keep three states separate in notes/result records:

- **asserted:** directly supported and drawn as fact;
- **unresolved:** missing, ambiguous, conflicting, or awaiting confirmation;
- **not_applicable:** deliberately outside the workorder, with reason.

Do not use an `inferred` visual style to turn a guess into an asserted connection. An explicitly task-requested hypothesis may be drawn only with its source, qualification, and an appropriate label.

## Entity-port-connection-step-flow IR

The root is an object with `schema_version`, exact `case_id`, `sources`, `entities`, `connections`, `flows`, `steps`, `visual_mappings`, and `uncertainties`. IDs matching `[A-Za-z_][A-Za-z0-9_.-]*` are stable across JSON and SVG.

### Entities and ports

```json
{
  "id":"E1","label":"evidenced label","kind":"pump",
  "source_locators":[{"source_id":"S1","locator":"page 2, paragraph 1"}],
  "ports":[{"id":"P1","label":"outlet","direction":"out","cardinality":"one","required":true,"source_locators":[{"source_id":"S1","locator":"page 2, paragraph 1"}]}]
}
```

`direction` is `in`, `out`, `bidirectional`, or `unknown`. An unknown-direction port cannot carry an asserted directed flow. `cardinality` is `one` or `many`; `many` is required for split/merge incidence greater than one. `required:true` makes an unused port a topology error. Use explicit junction/splitter/combiner entities where the evidence describes them; never create one solely to improve layout.

### Connections and flows

A connection has exactly two endpoints:

```json
{"id":"C1","kind":"pipe","flow_required":true,
 "endpoints":[{"entity_id":"E1","port_id":"P1"},{"entity_id":"E2","port_id":"P2"}],
 "source_locators":[{"source_id":"S1","locator":"page 2, assembly description"}]}
```

A flow supplies direction and medium independently:

```json
{"id":"F1","connection_id":"C1","medium":"material","role":"main",
 "from":{"entity_id":"E1","port_id":"P1"},
 "to":{"entity_id":"E2","port_id":"P2"},
 "source_locators":[{"source_id":"S1","locator":"page 2, sentence 3"}]}
```

`medium` is `material`, `energy`, `information`, or `other`; `role` is `main`, `recycle`, `waste`, `bypass`, or `other`. Flow endpoints must be the two declared connection endpoints. The outgoing port must be `out`/`bidirectional`, and the incoming port `in`/`bidirectional`. Use multiple evidenced flows on one connection for counterflow or multiple media. Set `flow_required:false` only for a structural/mechanical connection that legitimately carries no flow.

### Steps and numbering

```json
{"id":"ST1","number":1,"label":"evidenced operation","numbering":"source",
 "entity_ids":["E1","E2"],"flow_ids":["F1"],"depends_on":[],
 "source_locators":[{"source_id":"S1","locator":"page 3, step 1"}]}
```

`numbering` is `source` or `generated`. Generated numbers must be disclosed as layout metadata, not quoted as source wording. Numbers are unique positive integers. Dependencies must exist and point to an earlier number; do not encode recycle as a backward step dependency—use a recycle flow. Parallel steps can share prerequisites but not the same number. Preserve noncontiguous source numbers; if generating numbers, use a deterministic main-sequence order and explain branch numbering.

### Data/visual channels and uncertainty

Each mapping names the depicted IR element and its evidence:

```json
{"element_id":"F1","channel":"arrow_direction","value":"E1.P1 to E2.P2",
 "scale":"categorical","unit":"not_applicable","legend_label":"material flow",
 "source_locators":[{"source_id":"S1","locator":"page 2, sentence 3"}]}
```

Channels include position, arrow direction, line style, color, label, length, area, or angle. Do not map a schematic arrow to a quantitative scale. Quantitative length/area/color mappings must retain actual values, units, scale, and legend entries. Uncertainty records have `id`, `element_ids`, `issue`, `impact`, `status` (`open`/`resolved`), and optionally `resolution`; cite evidence where relevant.

## Optional deterministic renderer and design QA

This is an optional fallback for simple, strictly validated IRs; manual SVG composition remains the default. `scripts/render_ir.py` consumes the IR above and an optional canvas such as `{"width":"1200","height":"760","viewBox":"0 0 1200 760"}`. It uses longest-path entity ranks with evidenced recycle flows excluded only for rank calculation; recycle edges remain in the graph and are routed around a lower bus to close the visual cycle. Port positions derive from each owner boundary and declared direction. Connections and flows remain separate groups, and multiple flows retain independent direction/medium semantics.

The builder writes stable `entity-*`, `port-*`, `connection-*`, `flow-*`, and `step-*` groups, real text, resolved arrow markers, `data-source-ids`, mapping IDs, and named layers. Medium semantics always combine color with line pattern, arrow, and visible text; no schematic route length is a measured quantity. Generated step numbers are visibly disclosed as generated. Visual mappings receive deterministic `mapping-000` IDs and matching legend items.

`scripts/design_qa.py` independently rejects illegible estimated final-size text, collisions/clipping, off-boundary ports, route/endpoint mismatches, ambiguous crossings, split/merge cardinality errors, disconnected recycle roles, step-label mismatches, and legend/data mismatches. Text measurement is a conservative estimate and does not replace actual font rendering or visual inspection. `render_ir.py` builds twice for deterministic bytes and blocks export if QA fails. Use `scripts/test_renderer.py` to exercise the bundled synthetic example and a comprehensive temporary synthetic split/merge/closed-recycle graph plus malformed cases.

Real export is limited to actually imported CairoSVG or discovered Inkscape/`rsvg-convert`; a resources file mention alone is not availability. Missing or failed export is recorded as partial and never replaced by a placeholder. The renderer does not own `result.json`; the runtime must write it early and update it atomically under the exact original contract.

## Topology review

The supplied validator checks:

1. duplicate IDs, missing references, malformed locators, and missing required collections;
2. connection arity and flow/connection endpoint agreement;
3. unused required ports, missing required flows, and port direction;
4. split/merge incidence versus `cardinality`;
5. directed cycles that contain no flow explicitly marked `recycle`;
6. unique positive step numbers, valid dependencies, and dependency order;
7. visual mappings to existing elements and source IDs.

These checks are necessary, not sufficient. Also compare the graph against every relevant source passage. Check two-way and recycle flows visually, ensure no arrow terminates in empty canvas, and ensure labels and step numbers match the IR. A topologically valid but unsupported graph is still a failure.

## Source-preserving edits and version records

Never modify `/input`. Hash and copy the source, then preserve existing groups, IDs, text, styles, viewBox, metadata, and embedded resources unless a requested change requires otherwise. Record runtime `versions.json` entries with actual `version`, `parent`, `file`, `sha256`, and `source_case_id`. Record runtime `change_log.json` entries with `element_id`, `operation`, `before`, `after`, `source_locators`, and `confirmation` (`not_required` or `required`). Do not fabricate timestamps, author names, human approval, or tool versions.

For imported PDF/raster material, retain the original as evidence and distinguish visible observation from editable reconstruction. Do not claim recovery of layers that were never supplied.

## Export and final review

Render the actual final SVG with an available renderer. Confirm:

- exact requested physical/pixel canvas and aspect ratio;
- real PNG dimensions/DPI where applicable and a real paginated PDF;
- editable text, named groups, and source IDs in SVG;
- fonts available/embedded or substitutions disclosed;
- colors/line styles distinguishable in the actual preview, including grayscale when requested;
- no clipping, overflow, unintended rasterization, or missing external resource;
- source and preview hashes correspond to the same final version.

The validator's PNG/PDF checks detect malformed or placeholder-like containers only. Human/agent visual inspection and source comparison remain mandatory. Save honest partial outputs early and update `result.json` after every material improvement.
