# Visual rules for biological mechanism and pathway figures

These rules guide manual SVG construction after the strict IR is complete. They do not create biological assertions and must not override the task's canvas, source figure, or edit constraints. For source-preserving edits, retain the original visual system and geometry except where the evidence-backed change requires otherwise.

## 1. Choose the reading structure before drawing

### Linear mechanism without compartment detail

Use a single left-to-right reading axis. Start with 48–64 px outer margins, 120–180 px node widths, 44–56 px node heights, and 72–120 px clear gaps between adjacent nodes; adjust to the actual canvas and measured labels. Keep the main path on one horizontal centerline. Put branches above/below that line, not on top of it.

### Receptor–cytosol–nucleus mechanism

Prefer a top-to-bottom spatial hierarchy when it matches the evidence: extracellular region above, membrane as a horizontal boundary, cytosol below, and nucleus as a separate lower region only when the source establishes it. Place the main cascade near the vertical center. Put parallel branches to the left/right and route feedback along an outer lane. Do not create a nucleus, organelle, membrane, or extra domain merely to make the figure look complete.

An integral receptor crosses the membrane boundary; a membrane-associated receptor sits on the evidenced side; an intracellular receptor remains inside its evidenced compartment. These are three different geometries and must not be collapsed into one receptor icon.

### Branched or cyclic pathway

Give every outgoing branch a separate port and lane. Keep sibling branch labels at comparable levels when their biology is parallel. Route a feedback edge around the forward path with enough clearance that its return direction is unambiguous. A curved or orthogonal loop is acceptable; a feedback arrow hidden behind a node is not.

### Dense or multi-compartment pathway

First remove visual redundancy, not scientific content: merge repeated legends, align repeated entity styles, and use grouping/panels. If the required content cannot remain legible at the requested canvas, disclose the limitation and produce an honest partial result; do not silently drop branches, shrink text below legibility, or crop the figure.

## 2. Entity grammar

Use one consistent visual grammar throughout the figure. The following are reusable defaults, not mandatory biological classifications.

| Evidenced entity kind | Preferred primitive | Typical fill/stroke |
|---|---|---|
| gene | rectangle | `#FEF3C7` / `#92400E` |
| transcript | dashed rectangle | `#FFFBEB` / `#92400E` |
| protein | rounded rectangle | `#DBEAFE` / `#1D4ED8` |
| protein family | rounded container with a family label | `#E0E7FF` / `#4338CA` |
| protein complex | hexagon or grouped subunits only if evidenced | `#EDE9FE` / `#6D28D9` |
| receptor | rounded rectangle positioned by location | `#FCE7F3` / `#9D174D` |
| small molecule | ellipse | `#D1FAE5` / `#047857` |
| metabolite | hexagon | `#ECFCCB` / `#4D7C0F` |
| ion | circle | `#CFFAFE` / `#0E7490` |
| compartment | labeled panel/band | `#F8FAFC` / `#94A3B8` |
| membrane | explicit bar/bilayer | `#CBD5E1` / `#475569` |

Do not use shape or color to resolve an ambiguous gene/protein/family/complex identity. The IR must resolve it first, or retain an uncertainty instead of asserting a node.

## 3. Edge grammar

| IR kind | Terminal and line | Default color | Required distinction |
|---|---|---|---|
| activation | filled arrow, solid | `#047857` | Arrow plus legend; never color alone. |
| inhibition | perpendicular bar, solid | `#B91C1C` | Bar plus legend; never an activation arrow. |
| binding | no invented arrow, solid | `#475569` | Preserve undirected geometry unless evidence says otherwise. |
| modification | arrow plus editable modification label | `#1D4ED8` | Type is mandatory; site only when evidenced. |
| transport | clear directional arrow crossing the evidenced route | `#0F766E` | From/to locations must agree with IR. |
| conversion | directional arrow | `#6D28D9` | Molecular conversion, not generic activation. |
| recruitment | directional arrow, optionally dashed | `#C2410C` | Distinct from activation and binding. |
| complex formation | evidenced directionality and terminal | `#4D7C0F` | Do not relabel it as activation. |

Use a consistent stroke width (normally 2–3 px at the final viewBox scale), round joins, and endpoints on node boundaries. Avoid lines through unrelated nodes or labels. Every marker reference must resolve to a marker whose shape matches the mechanism.

## 4. Typography and spacing

1. Discover fonts from the actual environment. Prefer an available sans-serif family with the required scripts; record substitutions rather than claiming a missing font was used.
2. At the final display size, keep ordinary labels approximately 12–16 px, panel headings 15–20 px, and the title 24–32 px. Smaller text requires a concrete legibility check; never use scaling to hide overflow.
3. Measure text using the actual renderer when possible. Allow at least 12–16 px horizontal padding inside a node and 8–12 px between adjacent labels. Wrap at semantic boundaries; do not split gene/protein symbols arbitrarily.
4. Keep superscripts/subscripts, Greek letters, charge, modification sites, and units editable and legible. Do not replace them with unverified plain-text approximations.
5. Reserve legend and footnote space before placing nodes. A figure that fills the canvas but has no readable legend is incomplete.

## 5. Legend and data mapping

- Every mechanism category used in the figure has a sample and editable label in the legend.
- Every mapped entity/edge exposes its `data-encoding-ids`; every legend item exposes `data-mapping-id` and source IDs.
- The sample must match the actual marker, dash, color, width, fill, shape, or size used by its targets.
- Numeric legends show actual source values and units. Categorical data remain categorical; do not manufacture numeric scores or significance.
- For color-encoded mechanisms, retain marker/shape redundancy for monochrome printing and color-vision accessibility.

## 6. Rendered inspection record

Open the actual PNG and a rendered PDF page, not only the SVG XML. Record concrete observations in `visual_inspection.json`:

```json
{
  "status": "passed",
  "inspector": "agent",
  "artifacts": ["/app/output/pathway.svg", "/app/output/pathway.png", "/app/output/pathway.pdf"],
  "observations": {
    "text_fit": {"status": "pass", "note": "All labels fit at the delivered size."},
    "overlap": {"status": "pass", "note": "No node/label overlap observed."},
    "direction": {"status": "pass", "note": "Main path and feedback directions follow the IR."},
    "compartments": {"status": "pass", "note": "Receptor and membrane placement match the evidence."},
    "markers": {"status": "pass", "note": "Activation arrows and inhibition bars are distinct."},
    "legend": {"status": "pass", "note": "Legend samples and units match the figure."},
    "exports": {"status": "pass", "note": "PNG and rendered PDF are nonblank and uncropped."}
  },
  "limitations": []
}
```

Use `not_applicable` only with a concrete reason. Use `limited`, `partial`, or `failed` when a defect remains. The example above is a schema illustration, not a claim that any case was inspected.

## 7. Final narrative check

Read the delivered figure as mechanism sentences in the IR's main-path, branch, and feedback order. Each sentence must reproduce the evidenced subject, relation, object, location, modification/data qualifier, and direction. If the visual reading changes the mechanism—for example, an arrow appears to point upstream or a protein appears inside the wrong compartment—correct the SVG before delivery even if structural validation already passes.
