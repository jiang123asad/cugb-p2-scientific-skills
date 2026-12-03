# v20: editable output and verified package boundaries

- **01:** Render the actual native SVG with a discoverable PyMuPDF fallback when the usual SVG renderers are absent. Verify the resulting PDF and raster against the SVG.
- **03:** Adjust label sizes independently of canvas dimensions. Layout validation still checks the enlarged labels, legend, and routes. Use only benign and non-operational synthetic examples.
- **04:** Cross-check source IDs in the final SVG against each indexed device, connection, flow, and step. Expose SVG direction markers for review.
- **06:** Bind a slide visual directly to a page and source rectangle in the supplied PDF. Crop at export time and keep short comparison tables compact.
- **07:** Compare the rendered change rectangle to an allowed region as well as to the allowed slide list.
- **09:** Rebind retained body columns to their corresponding native target placeholders when the layout has matching slots.

The ARM ZIP contains UTF-8 Skill files only in the three mirrored resource trees. PDF, PNG, and PPTX examples belong in the outer handoff, outside the ARM ZIP. Official scoring requires a new submission.
