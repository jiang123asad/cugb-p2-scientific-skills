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

## 6. Implemented tool CLIs, inputs, artifacts, and limits

All paths below resolve tools through `$SKILL_DIR`; do not substitute a hardcoded installation path. The CLI forms are the implemented argparse interfaces. Run `--help` on the actual script if a diagnostic requires confirmation.

### 6.1 Source-data charts: `chart_tool.py`

```bash
python "$SKILL_DIR/scripts/chart_tool.py" SPEC.json \
  --source SOURCE.csv --output NEW_OR_EMPTY_DIRECTORY
```

`SPEC.json` is one object. Required nonempty string fields are `kind` (`line`, `scatter`, or `bar`), `x`, `y`, `title`, `x_label`, `y_label`, and `source_locator`. `x` and `y` are **explicit CSV column names**, as are optional `group` and `error`; the tool never guesses a mapping or parses labels as data. Optional fields are `error_label`, two increasing finite `y_limits`, `missing: "skip"`, `x_unit`, `y_unit`, `error_unit`, and boolean `synthetic`. Unknown metadata is retained in the source map but does not create a data mapping.

The CSV is the sole source of plotted values. X/Y are numeric for line/scatter; bar X values are categorical. Missing cells fail unless `missing: "skip"` is explicit, in which case original row numbers/reasons are recorded. NaN/infinity, duplicate X within a group, and negative errors fail; replicates are not silently averaged or overwritten. `error` is only a source-provided, nonnegative, symmetric Y-error column and is never estimated. Bar category order follows first appearance among included rows and its Y axis includes zero; line X values are sorted numerically within each group.

On success the new or empty output directory contains exactly `chart.svg`, `chart.png`, `chart.pdf`, `chart_source_map.json`, and `chart_build.json`, with source/input hashes, per-row locators/raw cells/parsed values, inclusion/skip status, units, series, versions, checks, warnings, and artifact hashes. Matplotlib with a usable Agg backend is required and must already be available. Pillow and pypdf, when available, add PNG reload/dimension and PDF page/MediaBox checks; absence is reported as unavailable/warning, not passed. The tool performs no statistical analysis, mechanism inference, or causal interpretation. Inspect actual chart exports visually; structural checks do not establish scientific correctness.

### 6.2 Controlled local edits: `edit_svg.py`

```bash
python "$SKILL_DIR/scripts/edit_svg.py" PLAN.json \
  --source ORIGINAL_EDITABLE.svg --output EDIT_DIRECTORY
```

`PLAN.json` is an object with an `operations` array. Every operation requires nonempty `id`, `field`, and `reason`, plus `expected` (current string value or `null` for absent) and string `value`. `field: "text"` edits a direct DOM text node only; structured text with child elements is refused rather than discarded. Other fields must be in the script’s presentation-attribute allowlist or match its controlled lowercase `data-*` pattern. Event handlers, `href`/`:href`, active-content values, and external `url(...)` references are rejected; only internal `url(#id)` references are accepted. Geometry, document structure, topology, and scientific identity are not inferred or generally editable through this interface.

Every `expected` value is checked against the current source, making stale plans fail. Success writes `edited.svg` and `edit_report.json` with original/edited SHA-256, before/after operation records, touched IDs, and serialization limits. Failure writes a `status: "failed"` report and removes a stale `edited.svg` from that dedicated output directory. The original is not overwritten. ElementTree reserializes the complete XML document: requested DOM values and unrelated nodes are preserved structurally, but whitespace, namespace prefixes, attribute order, and empty-element spelling need not be byte-identical. Do not call this byte-preserving editing.

After an evidenced mechanism edit, synchronize the IR/evidence/change log, rerun both validators where applicable, and pass the resulting `edited.svg`—not the original or an intermediate—to `export_svg.py`. Compare unaffected content and inspect the real revised render. Raster-only sources remain outside source-preserving vector editing.

### 6.3 Real exports: `export_svg.py`

```bash
python "$SKILL_DIR/scripts/export_svg.py" FINAL.svg \
  --output EXPORT_DIRECTORY [--stem SINGLE_FILENAME_STEM] [--dpi POSITIVE_INTEGER]
```

Defaults are `--stem figure` and `--dpi 96`; a stem is one filename stem, not a path. The positional `figure` must be the **same final SVG** used for both PNG and PDF, whether newly drawn or produced by `edit_svg.py`. The tool parses the source, rejects empty/non-SVG input and DOCTYPE/ENTITY declarations, and discovers an actual renderer in this order: Inkscape, `rsvg-convert`, the CairoSVG Python module, then a real headless Chromium-family browser. Browser fallback is considered only when all three dedicated renderers are unavailable. It discovers `chromium`, `chromium-browser`, `google-chrome`, `google-chrome-stable`, `microsoft-edge`, or `msedge` on `PATH`; on Windows it also checks the standard `ProgramFiles` Google Chrome and Microsoft Edge application paths. It does not install a renderer or fabricate a browser result.

For the browser fallback, each render command loads the final SVG by `file:` URI with `--headless` and `--disable-gpu`, plus `--no-sandbox` on Linux. PNG uses `--screenshot` and a window size derived from the SVG dimensions/viewBox and requested DPI; PDF uses `--print-to-pdf` with `--no-pdf-header-footer`. The browser must actually create both outputs from that same SVG. Success commits `<stem>.png` and `<stem>.pdf` together and writes `export_checks.json` plus renderer-version/PNG/PDF stdout and stderr logs. The report records the final source path/hash, renderer and real version command/value, exact render commands/exits, stdout/stderr log paths, output paths/real SHA-256 hashes/sizes, warnings, limitations, and status. Pillow and pypdf provide additional checks only when available. Any renderer failure or failed available PNG/PDF check returns nonzero, records `status: "failed"`, and does not commit placeholder or partial previews as success.

The export tests’ mock renderers, including the mock browser, verify subprocess plumbing, failure handling, command flags, file-URI source selection, and genuine test containers only; they never require a locally installed browser. **A mock browser test is not a real browser render, just as a mock renderer test is not validation by real Inkscape/rsvg-convert/CairoSVG.** Runtime export still requires discovered-renderer execution and visual inspection of actual PNG and rendered PDF pages; browser fallback does not remove that requirement.

### 6.4 IR and SVG validators

```bash
python "$SKILL_DIR/scripts/validate_ir.py" IR.json --strict
python "$SKILL_DIR/scripts/validate_svg.py" FIGURE.svg --ir IR.json \
  [--png FIGURE.png] [--pdf FIGURE.pdf] \
  [--expect-width LITERAL] [--expect-height LITERAL] \
  [--png-size WIDTHxHEIGHT] [--require-group ID]
```

`--require-group` is repeatable. `--png-size` requires `--png`. Both scripts print errors to stderr and return nonzero on invalid input, malformed JSON/XML, failed checks, or unreadable/missing files. Success returns 0. `--strict` enables mechanism-legend and ambiguity/uncertainty cross-checks in the IR validator. SVG validation always validates the supplied IR strictly.

The validators do not access a network, install software, render files, establish biological truth, verify locators against source content, assess aesthetic quality, or perform visual inspection. Run SVG validation before export for structure and again with actual exports when containers/dimensions must be checked; export and inspect after any subsequent edit.

## 7. Related work and provenance boundary

The public project [bohrium-bio-diagram at commit `14b53977415244c39a6a03d0cbe7e256cfe60237`](https://github.com/wxrunofficial-bit/bohrium-bio-diagram/tree/14b53977415244c39a6a03d0cbe7e256cfe60237) may be cited as related work. The referenced project declares no license in that reference; no code was copied from it. Its existence is not evidence for any runtime biological statement, and no repository content substitutes for actual case sources.
