# IR authoring: from mechanism sentences to a drawable, reviewable graph

The IR is the figure's argument written down. If a statement is not in the IR with an evidence
locator, it must not appear on the canvas. Work through the five passes below in order; each pass
has a failure mode that the validator will catch, and a meaning error it cannot.

## Pass 1 — entities: decide what each name *is*

For every named thing in the material, record: display label, `kind`, preferred name,
aliases/old names, species, identifiers (only when evidenced), and the evidence locator.

| `kind` | Drawn as | Common mistake |
|---|---|---|
| `gene` | rounded box, italic label | writing a gene symbol for a measured protein |
| `transcript` | rounded box, italic label | treating an mRNA isoform as the protein |
| `protein` | ellipse | using a family name for one member |
| `protein_family` | capsule | collapsing paralogues into one node without saying so |
| `protein_complex` | double-outlined box | drawing one subunit as if it were the complex |
| `receptor` | membrane-spanning glyph | drawing a soluble receptor across the membrane |
| `small_molecule` / `ion` / `lipid` | small circle, label outside | giving a metabolite a protein-sized box |
| `compartment` / `cell_type` | horizontal band | nesting a nucleus as a free-floating node |
| `membrane` | bilayer band | drawing the membrane as an arrow or a line |

Identity rules that matter more than they look:

- **Case is not evidence.** `TP53` vs `Trp53` is a species difference, not a typo. If the source
  does not state the species, leave `species` empty and add an uncertainty.
- **Families and complexes are not interchangeable.** `PI3K` as a family, `PI3Kα` as a member and
  the p110/p85 heterodimer are three different nodes. Pick the one the source supports.
- **A gene and its protein are different nodes** when the figure shows both (transcription then
  translation); one node when the source treats them as one step — and say which in `change_log`.
- **Aliases belong in `names`**, not in the label, so a reviewer can see the mapping instead of
  guessing why the label differs from the text.

## Pass 2 — locations: build the compartment spine

`locations` connects a non-location entity to a location entity and states the relation:

| relation | meaning | drawing consequence |
|---|---|---|
| `within` | inside the compartment | node centred in the band |
| `integral_membrane` | spans the bilayer | receptor glyph crosses the membrane band |
| `membrane_associated` | attached to one face | node sits on the band edge, not through it |
| `extracellular_side` / `cytosolic_side` / `nuclear_side` | on one face | node is drawn on that side |

The band order is inferred from the location labels (`extracellular` → `membrane` → `cytosol` →
`organelle` → `nucleus`). When the inference is wrong — an unusual organelle, a two-membrane
system, an apical/basal polarity figure — pin it explicitly:

```json
"layout": {"bands": ["lumen", "inner-membrane", "periplasm", "outer-membrane", "medium"]}
```

A receptor without a location is rejected in strict mode. That is deliberate: a receptor floating
in the wrong compartment is the single most damaging error in this figure type.

## Pass 3 — edges: one verb, one terminal

| `kind` | terminal | directed | extra required |
|---|---|---|---|
| `activation` | filled arrow | yes | — |
| `inhibition` | bar | yes | — |
| `binding` | none | **no** | — |
| `modification` | open diamond | yes | `modification.type`, optional `site` |
| `transport` | arrow | yes | `transport.from_location` / `to_location` |
| `conversion` | arrow | yes | — |
| `recruitment` | arrow | yes | — |
| `complex_formation` | none | **no** | — |

- **Read the sentence's direction, not its word order.** "A is phosphorylated by B" is
  `B --modification--> A`. "A recruits B" is `A --> B`. "A and B interact" is undirected binding.
- **One edge, one verb.** "A activates B and phosphorylates it" is two edges with two locators.
- **Modification carries its type** (`phosphorylation`, `ubiquitination`, `acetylation`,
  `methylation`, `cleavage`) because the type is the claim; the renderer prints it on the line.
- **Transport needs both endpoints as locations**, and both must be evidenced. An arrow that
  crosses a membrane without a `from`/`to` pair is a guess.
- **Do not upgrade correlation to causation.** "A correlates with B" is not activation; leave the
  edge out and record the gap in `uncertainties`.

## Pass 4 — topology: keep the shape of the argument

`topology.main_path` is the reading order the figure must support — the chain a reviewer follows
from stimulus to output. `branches` records a node with two or more parallel outputs.
`feedback_loops` records a closed directed cycle and its `sense` (`positive`, `negative`,
`undetermined`).

The layout uses this: main-path edges never run backwards, parallel branches get separate rows,
and declared loops are routed around the outside so the return path reads as a return path.
A loop whose sign the source does not state uses `"sense": "undetermined"` — never guess
positive/negative from the arrow shapes.

## Pass 5 — visual mappings: make the encoding auditable

Every edge needs a mapping whose `data[].value` equals its `kind` (strict mode enforces this), so
the legend can be generated from the same table that drives the drawing.

- `channel` is `marker`, `stroke`, `dash`, `stroke_width`, `fill`, `node_size`, `shape` or
  `opacity`. Choose the channel that carries the meaning you actually have.
- Categorical encodings need one `legend_items` entry per domain value, and the domain must match
  the data values exactly.
- Numeric encodings (expression, significance, confidence, time) need a real `scale` with `unit`,
  two increasing domain endpoints and a legend. Never invent a value to make a legend look full.
- **Never encode a distinction in colour alone.** Activation/inhibition keep distinct terminals;
  compartment identity keeps its caption; uncertainty keeps its own style.

## Worked example: five sentences to a figure

Source sentences (synthetic):

> S1 Ligand L binds receptor R, which spans the plasma membrane.
> S2 R activates adaptor A in the cytosol.
> S3 A activates kinase K; K also phosphorylates A.
> S4 K activates transcription factor T in the nucleus; T activates gene G.
> S5 T activates repressor I, which inhibits K.

Reading it into the IR:

| Sentence | Entities | Edges | Note |
|---|---|---|---|
| S1 | `L` (small_molecule), `R` (receptor, `integral_membrane`) | `L—R` binding, undirected | the pair shares one column |
| S2 | `A` (protein, cytosol) | `R→A` activation | membrane → cytosol crossing |
| S3 | `K` (protein, cytosol) | `A→K` activation, `K→A` modification(phosphorylation) | a cycle, broken at the back edge for ranking |
| S4 | `T` (protein, nucleus), `G` (gene) | `K→T` activation, `T→G` activation | cytosol → nucleus crossing |
| S5 | `I` (protein, cytosol) | `T→I` activation, `I⊣K` inhibition | closed loop, `sense: negative` |

That is `examples/synthetic_minimal.json`. Render it, then check four things a validator cannot:
does the loop read as a loop, does the branch stay visually separate, does every arrow point at the
thing the sentence says it affects, and would a biologist object to any node's compartment.

## When the material is thin

A short abstract often gives you entities and a direction but no compartments and no mechanism
type. In that case:

1. draw only what is stated, with the edges you can defend;
2. use `uncertainties` for every missing location, direction or sign, with `impact` describing what
   the figure would look like if the other reading were true;
3. state in `result.json` that the figure is partial because the source is partial — a smaller
   correct figure scores better than a larger invented one.
