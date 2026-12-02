# Apparatus drawing contract

`scripts/audit_layout.py --kind apparatus` checks the rules on this page. They exist because
apparatus figures fail in a small number of predictable ways: lines that touch a box instead of a
port, flows that cross without acknowledgement, labels that sit on top of the thing they describe,
and type that disappears when the figure is printed at 85 mm.

All values are in SVG user units on the declared canvas. With a 1200 × 800 canvas the numbers below
are literal; on another canvas scale them by `sqrt(W×H) / sqrt(1200×800)`.

## 1. Canvas and zones

| Zone | Rectangle | Contents |
|---|---|---|
| Title strip | `y = 24 … 62` | figure title, 17–18 u, bold, left-aligned at `x = 32` |
| Stage rail | `y = 74 … 104` | stage names for a route figure, or empty for a rig |
| Apparatus field | `y = 112 … H-96` | components, flows, annotations |
| Legend strip | `y = H-84 … H-24` | legend, max two rows |
| Margins | 32 u left/right, 24 u top/bottom | nothing crosses them |

Column grid inside the apparatus field: 6 columns of equal width with 24 u gutters. Components snap
to column centres. Rows are 96 u tall with 32 u gutters, so a five-stage route occupies five columns
on one row and a two-row rig stacks cleanly.

## 2. Component geometry

| Kind | Shape | Default size | Label |
|---|---|---|---|
| `instrument` | rounded rect, r = 6 | 150 × 84 | centred inside, 12 u, up to 2 lines |
| `vessel` | rounded rect, r = 4, light fill | 96 × 96 | inside, 11 u |
| `sensor` | small rect 44 × 28 with a 3 u stem | 44 × 28 | outside, right, 10 u |
| `pump` / `valve` | circle r = 18 with a directional glyph | 36 × 36 | outside, below, 10 u |
| `computer` | rect 120 × 72 with a screen line | 120 × 72 | inside, 11 u |
| `sample` / `waste` | trapezoid or flask silhouette | 56 × 56 | outside, below, 10 u |
| `stage` | no shape; a text label on the rail | — | 11 u, letterspaced |
| `annotation` | no shape; bracket or note | — | 10 u, italic |

Minimum size for anything with a label inside: `text_width + 24` by `2 × line_height + 16`. If the
label does not fit, shorten the label — never drop below 10 u.

## 3. Ports

A port is a 8 × 8 square (or a 6 u circle) centred **on** the component edge, filled with the
component stroke colour, and it must appear in the IR's port list.

- Sides: `top`, `right`, `bottom`, `left`. At most 3 ports per side.
- Port spacing: evenly distributed, at least 16 u apart, at least 10 u from a corner.
- A connection line starts at the port centre and ends at the port centre. It must not start or end
  on a component edge without a port, and must not cross a component box.
- Ports that exist in the IR but are unused stay drawn (they are part of the apparatus), and the
  legend or a note says what they are for.

## 4. Flow routing

- **Orthogonal only.** Horizontal and vertical segments, corners rounded with r = 8. A diagonal
  connector in an apparatus figure reads as an annotation, not a pipe.
- **Leave the port perpendicular**, travel at least 20 u before turning.
- **Crossings**: when two flows must cross, break the line that is *not* the subject with a 12 u gap
  (a hop), or route one of them around. A crossing without a hop is read as a junction.
- **Parallel flows** are separated by at least 12 u; bundle them only when the source bundles them.
- **Medium is encoded twice**: colour *and* line style (liquid solid, gas dashed 6-3, signal dash-dot,
  data dotted, power dash 2-4). Never colour alone.
- **Direction**: an arrowhead at the receiving port, 8 u long, filled. A flow that can reverse uses a
  double-headed arrow and says so in the label.

## 5. Labels on flows

- Place the label at the midpoint of the longest segment, offset 6 u perpendicular, on a white plate
  with 3 u padding.
- Include the unit: `2.0 mL/min`, `37 °C`, `5 V`, `λ = 488 nm`.
- A label that would collide with a component, another label or a port moves along its segment; if it
  cannot fit, shorten it and put the full value in the legend or the annotation.
- Never rotate a label more than 90°, and never set it upside down.

## 6. Legend

One legend, bottom strip, one row per encoding family:

```
[line sample]  liquid flow      [line sample]  gas flow
[line sample]  signal           [port glyph]   connection port
```

Legend text 10 u, swatch 26 u long, 16 u between items, 20 u between groups. The legend must cover
every medium, every port type and every component kind that is not self-evident.

## 7. Type floor

| Element | Minimum |
|---|---|
| Figure title | 16 u |
| Component label | 10 u |
| Port / flow label | 10 u |
| Stage label | 10 u |
| Legend | 10 u |
| Annotation | 9 u |

At a printed width of 85 mm (one journal column), 10 u on a 1200 u canvas is roughly 5.5 pt — the
floor for a printed apparatus figure. If the figure is destined for a slide, scale up rather than
down.

## 8. Audit checklist

`audit_layout.py --kind apparatus --strict` fails on any of:

1. a connection endpoint that is not a port of the named component;
2. a flow segment crossing a component box;
3. two labels whose boxes overlap, or a label overlapping a port;
4. text below the type floor;
5. text/fill contrast below 4.5:1;
6. a crossing without a hop;
7. a legend item with no matching drawn object, or a drawn encoding with no legend entry;
8. a component or label outside the margins;
9. an external symbol reference that was not inlined.

Warnings (crossing hop missing on an annotation, a port drawn but unused) must be adjudicated and
recorded, not silently ignored.
