# Biological pathway IR and drawing method

This reference defines the implemented IR accepted by `scripts/validate_ir.py` and the corresponding SVG contract. It is a schema and workflow, not biological content. Runtime assertions must come only from the actual supplied case sources.

## 1. Evidence first, then graph

1. Inventory every real input and record source ID, exact path, media kind, available version/publication identifier, and read status. For PDFs, inspect the relevant body, figures, captions, and tables rather than text extraction alone. For images, record the inspected region; for data, record sheet/row/column and units.
2. Extract a candidate ledger of entity mentions, aliases, species, locations, interactions, modifications, transport endpoints, branches, feedback, conditions, times, and visual/data requirements. Preserve qualifiers and conflicting statements.
3. Resolve identity only with source evidence. A mention of “X” does not by itself establish whether X is a gene, protein, family, complex, or species-specific isoform. A family or complex remains a collective entity unless the source identifies a member/subunit. Keep aliases as aliases, not extra nodes.
4. Build graph statements only after identity and direction are supported. Layout cannot repair an uncertain scientific graph. If a statement remains unresolved, put it in `uncertainties`, not in asserted edges.
5. Map each asserted graph object and datum to visual semantics, then generate SVG. Render and inspect actual exports. Validation is iterative: IR before layout, SVG/IR after layout, and rendered visual inspection after export.

## 2. IR top-level object

`ir.json` is one JSON object with these required properties:

| Property | Type | Meaning |
|---|---|---|
| `schema_version` | string | IR schema version, currently `1.0`. |
| `case_id` | nonempty string | Exact copy of the runtime case identifier. |
| `synthetic` | boolean, optional | Must be `true` in the bundled example; omit or use `false` for real runs. |
| `canvas` | object, optional | `width`, `height`, and `viewBox` strings copied from requirements/chosen supported canvas. |
| `sources` | array | Actual source registry; each source has a unique `id`, `path`, and `kind`; `version` is optional when genuinely known. |
| `entities` | array | Disambiguated biological and structural objects. |
| `locations` | array | Entity-to-compartment/membrane relations. May be empty only when no location is asserted; unresolved locations remain uncertainties. |
| `edges` | array | Directed or undirected mechanism statements. |
| `topology` | object | `main_path` (array of edge IDs), `branches` (array), and `feedback_loops` (array), all required. |
| `visual_mappings` | array | Legend/scale/data bindings. Every asserted edge must participate in at least one mapping. |
| `uncertainties` | array | Explicit unresolved items and human-confirmation needs; empty only when none exist. |

Unknown additional metadata may be retained, but do not hide required evidence in free-form notes. IDs are nonempty strings unique within their object class and contain no whitespace. Use stable IDs that do not encode a guessed biological name.

### 2.1 Evidence references

Wherever `evidence` is required, it is a nonempty array of objects:

```json
{"source_id": "src-1", "locator": "PDF p. 4, Fig. 2A, receptor-to-substrate arrow"}
```

`source_id` must exist in `sources`; `locator` must be nonempty and sufficiently specific to revisit. Use page plus panel/figure/table/section, heading plus lines, sheet plus row/column, or image region/coordinates. A bare filename, DOI, or “from the paper” is not a locator. Do not cite a source that was not actually read. Names, species, identifiers, modifications, transport endpoints, data values, and mapping semantics can have their own evidence in addition to the parent object evidence.

### 2.2 Entities and disambiguation

Each entity requires:

- `id`: stable unique ID.
- `label`: exact display label chosen from supported naming, without silently expanding an abbreviation.
- `kind`: one of `gene`, `transcript`, `protein`, `protein_family`, `protein_complex`, `receptor`, `small_molecule`, `metabolite`, `ion`, `lipid`, `carbohydrate`, `cell_type`, `cellular_structure`, `compartment`, `membrane`, or `other`.
- `evidence`: evidence references for the entity’s existence and role.
- `names`: required for `gene`, `transcript`, `protein`, `protein_family`, `protein_complex`, and `receptor`. It is an array with exactly one `name_type: "preferred"` entry; other entries may be `synonym`, `previous`, or `accession`. Each entry has `value`, `name_type`, and `evidence`; `authority` is optional and must be real if supplied.
- `species`: required for those same biological macromolecule kinds. It is a nonempty array of objects with `name` and `evidence`; `taxon_id` may be a string or `null` only when not established. Multiple species are allowed only for a genuinely supported cross-species/family/complex statement.
- `identifiers`: optional array of `{system, value, evidence}`. Never derive an accession from a name.
- `ambiguous`: optional boolean. If `true`, at least one open uncertainty must reference the entity.

Do not use a species name as an entity ID unless it is genuinely part of the source-backed identifier. Do not infer gene versus protein from typography. Preserve source capitalization in labels unless a supported nomenclature record justifies a change; record any such change in `change_log.json`.

Structural entities (`compartment`, `membrane`, `cell_type`, `cellular_structure`) also need evidence. “Extracellular,” “cytosol,” and “nucleus” are not interchangeable generic decorations.

### 2.3 Locations, membranes, and receptors

Each location object requires:

- `id`, `entity_id`, `location_id`, and `evidence`.
- `relation`: `within`, `integral_membrane`, `membrane_associated`, `extracellular_side`, `cytosolic_side`, or `nuclear_side`.

`entity_id` and `location_id` must resolve. The location target must be a `compartment`, `membrane`, `cell_type`, or `cellular_structure`. `integral_membrane` and `membrane_associated` require a membrane target; the side relations require a compartment target. A receptor must have at least one evidenced location, but it need not be transmembrane: intracellular receptors remain valid when the source says so.

Use `within` for containment/residence, not for a transmembrane claim. Use `integral_membrane` only for a membrane-spanning/localized integral entity supported by evidence. An extracellular domain or cytosolic tail can be represented by a separate evidenced entity/state and a side relation when the task needs that detail. Do not infer membrane orientation merely from receptor naming.

Transport endpoints refer to location entity IDs. Ensure the drawn route agrees with both the location relations and transport evidence; proximity on the canvas is not evidence.

### 2.4 Edges and direction

Each edge requires `id`, `kind`, `source`, `target`, `directed`, `direction`, and `evidence`.

Allowed kinds and semantics:

| Kind | Required direction and additional fields |
|---|---|
| `activation` | Directed `source_to_target`; terminal arrow in SVG. |
| `inhibition` | Directed `source_to_target`; terminal bar in SVG, not an activation arrow. |
| `binding` | Normally `directed: false`, `direction: "undirected"`; a directed binding claim is accepted only when explicitly supported. |
| `modification` | Directed `source_to_target`; `modification: {type, site, evidence}`. `site` is a string only when evidenced, otherwise `null`; do not guess a residue. |
| `transport` | Directed `source_to_target`; `transport: {from_location, to_location, evidence}`. Endpoints must be distinct declared compartment/membrane/cell/structure entities. |
| `conversion` | Directed `source_to_target`; use for molecular conversion, not as a generic activation substitute. |
| `recruitment` | Directed `source_to_target`; the target is the recruited entity/state as supported. |
| `complex_formation` | Directed or undirected according to evidence; do not equate it automatically with activation. |

`source` and `target` must be different existing entity IDs. `direction: "target_to_source"` is accepted only for a genuinely directed reverse serialization and must be visually consistent; prefer reordering source/target to `source_to_target`. Undirected edges require `directed: false` and `direction: "undirected"`; directed edges require `directed: true` and a non-undirected direction. Missing direction is not `undirected`: record uncertainty and omit the asserted arrow until resolved.

Represent molecular states as distinct evidenced entities only when needed for transport or modification. Link state identity in metadata/change records rather than silently duplicating a protein under two inconsistent names.

### 2.5 Main path, branches, and feedback

`topology.main_path` contains existing unique edge IDs. It may be empty when the source does not define a main path.

Each branch requires `id`, `origin_entity_id`, `edge_ids` (at least two unique existing edges), and `evidence`. The origin must have at least two outgoing directed edges within the branch set. This captures the actual divergence; downstream edges may converge elsewhere. Do not infer a branch just because nodes are visually adjacent.

Each feedback loop requires `id`, `edge_ids` (at least two unique existing directed edges), `sense`, and `evidence`. In listed order, each edge target must equal the next edge source, and the final target must equal the first source. `sense` is `positive`, `negative`, or `undetermined`; do not calculate or assert a sign from unrelated edges. A visually closed loop without a corresponding IR loop is incomplete. Conversely, never invent a loop to make a pathway look regulatory.

### 2.6 Visual mappings, data, scales, and legends

Each visual mapping requires:

- `id`, `target_type` (`entity` or `edge`), and nonempty unique `target_ids` resolving to that class.
- `channel`: `marker`, `stroke`, `stroke_width`, `fill`, `node_size`, `shape`, `dash`, or `opacity`.
- `legend_title` and nonempty `legend_items`. Each item has globally unique `id`, `value`, `label`, and a nonempty `visual` object (for example `{"marker_end":"bar","stroke":"#222222"}`). Labels appear as editable SVG text.
- `data`: nonempty array of `{target_id, value, unit, evidence}`. Every target must have data. Optional `condition` is a string; optional `time` is `{value, unit, evidence}` with numeric value and explicit unit. Never add a time or condition to make datasets look complete.
- `scale`: `{type, domain, range, unit}`. `type` is `categorical`, `linear`, or `log`. `unit` is `null` for categorical mappings, or the exact source unit/`unitless` for numeric mappings. Every datum unit must equal the scale unit.
- `evidence`: references for the mapping semantics, separate from individual datum evidence.

For categorical scales, domain/range lengths match; all data values and legend values belong to the domain, and every domain value has a legend item. Mechanism mappings normally use the edge kind as the categorical datum value and `unit: null`. For linear/log scales, the domain contains two increasing numbers and the range contains two endpoint values. Numeric visual channels (`stroke_width`, `node_size`, `opacity`) require numeric range endpoints; color and other visual channels may use nonempty strings such as actual color codes. Data values and legend values are numeric and within domain. Log domains and values must be positive. The validator checks structural consistency, not whether a chosen palette is scientifically appropriate.

Use redundant encodings: for example, inhibition has both a bar terminal and a legend label, not color alone. Do not map significance, expression, concentration, confidence, or time without actual values and source units. If data are qualitative, use a categorical scale and do not manufacture numeric ranks.

### 2.7 Uncertainty

Each uncertainty requires `id`, `subject_type`, `subject_id`, `description`, `status`, `impact`, and `human_confirmation_required` (boolean). Subject types are `case`, `source`, `entity`, `location`, `edge`, `mapping`, or `export`. Use `subject_type: "case"`, `subject_id: <case_id>` for global issues. Other subject IDs must resolve to the corresponding object (mapping refers to `visual_mappings`; export records may use the requested export filename).

`status` is `open` or `resolved`. Open items need a concrete impact; resolved items also need `resolution`. Add `evidence` when sources document the ambiguity or resolution. An open uncertainty does not license a guessed assertion. If it changes scientific meaning, final status remains partial until a human resolves it.

## 3. SVG implementation contract

The final editable SVG must satisfy all of the following:

1. XML parses safely; no DOCTYPE/ENTITY, duplicate IDs, missing `viewBox`, or external linked dependencies. Embedded data assets are allowed only when part of a genuinely editable source, not as a substitute for vector mechanism content.
2. Root `width`/`height` match requested literals when supplied to the validator. `viewBox` has four finite numbers and positive width/height.
3. Groups `layer-compartments`, `layer-membranes`, `layer-entities`, `layer-edges`, `layer-labels`, and `layer-legend` exist. Additional task-specific groups can be required by CLI.
4. Every IR entity has one `<g id="entity-ID" data-kind="KIND" data-label="LABEL" data-source-ids="SOURCE_IDS">` containing a nonempty editable `<text>` label. Every evidence source ID appears in `data-source-ids` (space-separated).
5. Every IR edge has `<g id="edge-ID" data-kind="KIND" data-source-ids="SOURCE_IDS">` with a line/path/polyline. Directed `source_to_target` edges use `marker-end`; reverse serialized edges use `marker-start`. References use `url(#marker-id)` and resolve to a `<marker>`. Activation markers declare `data-marker-shape="arrow"`; inhibition markers declare `data-marker-shape="bar"`. Undirected binding has no invented arrow. Modification edge groups contain editable text naming the modification type. Transport edge groups declare `data-from-location` and `data-to-location` exactly matching the IR.
6. Every legend item has `<g id="legend-item-ID" data-mapping-id="MAPPING_ID" data-source-ids="SOURCE_IDS">` and editable text containing its label. Every mapped target lists the mapping ID in `data-encoding-ids`. Keep visual attributes in the target/legend consistent with `visual` and scale; the validator cannot judge all computed CSS or perceptual differences.
7. Text remains `<text>`/`<tspan>`, not outlined glyphs. Use stable IDs and groups so a reviewer can change one label and re-export. Do not base editability on a full-canvas `<image>`.

A minimal group pattern is:

```xml
<g id="entity-protein-a" data-kind="protein" data-label="Protein A"
   data-source-ids="src-1" data-encoding-ids="map-expression">
  <rect x="10" y="10" width="120" height="40"/>
  <text x="20" y="35">Protein A</text>
</g>
<g id="edge-activate-a-b" data-kind="activation" data-source-ids="src-1"
   data-encoding-ids="map-mechanism">
  <path d="M 130 30 L 220 30" marker-end="url(#marker-activation)"/>
</g>
```

This pattern is structural documentation only; it is not case content.

## 4. Source-preserving edits

1. Hash and copy the actual original editable source into `/app/work`; never overwrite the input. Record its path, hash, format, root canvas, IDs, groups, fonts, and linked/embedded assets.
2. Parse requested changes against the evidence ledger. For each changed object record parent version, stable object/element ID, operation, before value, after value, evidence, and timestamp if actually available. Do not falsify times.
3. Retain original IDs and unaffected geometry/styles/text. Add new layers/groups rather than flattening. Keep original namespace and compatible SVG features. Reuse markers where semantics match; add distinct markers where they do not.
4. Compare original and revised source structurally and visually. Explain every removed ID and every changed label, edge route, location, or mapping. Re-render from the revised source, not from the original screenshot.
5. If only a raster is supplied, say that original vector layers cannot be recovered. Do not claim a source-preserving vector edit; provide only requested, evidence-backed overlays/additions and their limitations.

`versions.json` should include version ID, parent version, input/source hashes, output hashes, and actual tool/runtime versions known. `change_log.json` should contain per-element operations, before/after values, evidence, and human confirmation. Do not invent version numbers for external tools or sources.

## 5. Export, inspection, and result updates

Use only an available renderer. Record its exact invocation, version, exit code, stdout/stderr log paths, dimensions, DPI if requested/available, font handling/fallback, color mode if known, and SHA-256. Inspect both PNG and PDF renders visually, including the PDF rendered to an image when necessary. Check:

- all requested entities/edges/branches/feedback loops and their direction;
- compartment boundaries, membrane crossings, receptor placement, and transport origin/destination;
- activation arrow versus inhibition bar, binding directionality, modification labels/sites, and line styles;
- legend labels, values, units, scales, colors/markers/widths/sizes versus data and figure;
- text clipping/overlap, fonts/tofu, canvas/DPI, and source-edit fidelity.

Container checks cannot replace this inspection. If export or inspection fails, retain logs, update uncertainty/limitations and status, and reference only artifacts that actually exist. Save `result.json` incrementally after IR validation, SVG creation, each export, validation, and final inspection. Preserve the exact original contract at every update.

## 6. Validator CLI and limits

```bash
python /skills/weekly-skill/scripts/validate_ir.py IR.json --strict
python /skills/weekly-skill/scripts/validate_svg.py FIGURE.svg --ir IR.json \
  [--png FIGURE.png] [--pdf FIGURE.pdf] \
  [--expect-width LITERAL] [--expect-height LITERAL] \
  [--png-size WIDTHxHEIGHT] [--require-group ID]
```

Both scripts print errors to stderr and return nonzero on invalid input, malformed JSON/XML, failed checks, or unreadable/missing files. Success returns 0. `--strict` enables ambiguity/uncertainty cross-checks in the IR validator. SVG validation always validates the supplied IR strictly. The scripts do not access a network, install software, render files, establish biological truth, verify locators against source content, assess aesthetic quality, or perform visual inspection.

## 7. Optional auxiliary tool routes

These routes do not alter the default mechanism workflow: original evidence-bound IR, strict validation, manual layered SVG, SVG validation, real exports, and visual inspection remain mandatory for mechanism/pathway figures.

### 7.1 Explicit CSV-column source-data charts

```bash
python "$SKILL_DIR/scripts/chart_tool.py" SPEC.json \
  --source SOURCE.csv --output NEW_OR_EMPTY_DIRECTORY
```

Use only for a requested chart. `SPEC.json` requires nonempty `kind` (`line`, `scatter`, or `bar`), `x`, `y`, `title`, `x_label`, `y_label`, and `source_locator`. The `x`/`y` and optional `group`/`error` values are explicit CSV column names. The CSV alone supplies plotted values; optional `error` is a source-provided nonnegative symmetric Y-error column, never an estimate. Missing cells fail unless `missing: "skip"` is explicit; skipped rows retain source row numbers/reasons. Duplicate X within a group, non-finite values, and out-of-range values/errors fail rather than being silently repaired.

An already available Matplotlib Agg backend is required. Success creates exactly `chart.svg`, `chart.png`, `chart.pdf`, `chart_source_map.json`, and `chart_build.json` in a new or empty directory, with per-row raw/parsed values, units, source/input hashes, versions, checks, and warnings. Pillow/pypdf checks are reported unavailable when those readers are absent. Inspect the real exports; this route neither creates a mechanism IR nor performs biological/statistical inference. Unit tests generate their own synthetic fixtures.

### 7.2 Expected-value-checked local SVG edits

```bash
python "$SKILL_DIR/scripts/edit_svg.py" PLAN.json \
  --source ORIGINAL_EDITABLE.svg --output EDIT_DIRECTORY
```

`PLAN.json` contains an `operations` array; every operation requires `id`, `field`, `expected`, `value`, and `reason`. `field: "text"` changes only a direct DOM text node and refuses structured text with children. Other fields are restricted to the presentation-attribute allowlist or controlled lowercase `data-*` names. Event handlers, `href`/`:href`, active content, and external `url(...)` values are rejected. Each `expected` string (or `null` for an absent attribute) must match current state, so stale plans fail without a successful SVG.

Success writes `edited.svg` and `edit_report.json` with original/edited SHA-256, before/after records, and touched IDs. Failure writes a failed report and removes stale `edited.svg` from the dedicated output directory. The original is untouched. ElementTree reserializes the whole XML document, so unrelated nodes remain structurally but whitespace, prefixes, attribute order, and empty-element spelling are not guaranteed byte-identical. Synchronize affected IR/evidence/change records, rerun both validators where applicable, and use the resulting final `edited.svg` for the existing real export and visual-inspection workflow. Unit tests use independent synthetic SVG/plan fixtures.
