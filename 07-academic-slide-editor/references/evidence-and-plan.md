# Evidence ledger and slide plan

Both generation and editing use the same scientific provenance. Editing changes the presentation of supported claims, not their truth status.

## Source and evidence records

Hash each actual input and record its path, bytes, observed kind, access state, and extraction tool/version. For every claim retain a verbatim source span, one-based PDF page (and distinct printed page if applicable), section, original figure/table/equation identifier, caption context, attribution, evidence kind, qualifiers/strength, conditions, and limitations.

Use `direct` only for explicit source support; `bounded_synthesis` for a narrow combination with all sources listed; `inference` only when explicitly labeled as interpretation; and `context` for sourced navigation/background. `unsupported` assertions remain unresolved and cannot appear as findings. Do not upgrade “associated with” to “causes,” a simulation to an experiment, or a schematic to measured evidence.

Numeric values and units are protected literals. Preserve decimal precision, ranges, intervals, sample sizes, signs, and conditions. Original figure/table/equation numbers never become slide-relative numbers. A translated slide retains the original protected tokens and a citation to the same evidence.

## `evidence_map.json` minimum schema

```json
{
  "schema_version": "1.0",
  "case_id": "exact case identifier",
  "mode": "generate|edit",
  "constraints": {
    "audience": "actual task audience",
    "duration_minutes": 10,
    "slide_count": 6,
    "slide_count_rule": "exact",
    "language": "actual task language",
    "template_path": "actual template path",
    "starting_deck_path": "actual path in edit mode, otherwise empty"
  },
  "sources": [{
    "source_id": "S1",
    "path": "actual source path",
    "sha256": "64 lowercase hex characters",
    "bytes": 1234,
    "kind": "paper",
    "access": "readable"
  }],
  "slides": [{
    "slide_number": 1,
    "slide_id": "stable plan id, not inferred scientific id",
    "role": "title|question|method|evidence|interpretation|limitations|closing|other",
    "claim": "one source-bounded primary claim",
    "audience_takeaway": "specific audience takeaway",
    "time_seconds": 60,
    "evidence": [{
      "source_id": "S1",
      "support": "direct|bounded_synthesis|inference|context",
      "pdf_page": 1,
      "printed_page": "optional",
      "section": "actual section heading",
      "object": "Fig. 1 / Table 2 / Eq. 3 / section locator",
      "verbatim": "short exact supporting source span",
      "evidence_kind": "experiment|observation|simulation|derivation|review|schematic|prior_work|author_interpretation|metadata",
      "strength": "actual qualifiers and scope",
      "numeric_literals": ["exact literals carried into slide"],
      "limitations": "conditions necessary to avoid overstatement"
    }],
    "visual": {
      "kind": "source_figure|source_crop|editable_table|editable_text|source_formula_image|none",
      "source_id": "S1",
      "object": "original object identifier or none",
      "asset_path": "actual path or empty",
      "crop": "actual crop coordinates or empty",
      "editable": false,
      "limitation": "honest extraction/editability limitation"
    },
    "layout_part": "ppt/slideLayouts/slideLayout1.xml",
    "placeholders": [{"idx": 0, "purpose": "title"}],
    "notes": {
      "transition": "spoken connection from prior slide",
      "emphasis": "what to stress beyond visible bullets",
      "backup": "source-bounded detail for questions"
    },
    "uncertainty": "known uncertainty or empty",
    "status": "planned|built|rendered|blocked",
    "revision": "version id supporting this final plan"
  }],
  "unresolved_issues": []
}
```

Values above illustrate types only and must not be copied as research content. Every slide, including title/closing, has at least one evidence record. All slide times sum to the fixed duration unless the task explicitly defines separate margin/Q&A. `layout_part` and placeholders describe actual final PPTX bindings, not aspirational ones.

Before production, review a one-row-per-slide planning table: fixed slide number, narrative role, action title/one primary claim, exact evidence locators, exhibit provenance, audience takeaway, seconds, limitation, and intended actual layout/placeholders. Use it to remove duplicate claims and unsupported transitions before building; preserve the same mappings in JSON.

## Generation narrative

Select and order claims according to the audience’s reasoning needs: problem/gap, approach, decisive evidence, bounded interpretation, limitations, and conclusion as appropriate to the actual source. Reviews/theory papers need their own evidence roles; never fabricate an experimental methods slide. One slide has one primary claim. Keep necessary qualifications visible; notes add transition, emphasis, and source-bounded backup rather than repeating visible text.

## Editing evidence rules

Before changing text, bind the targeted claim to the existing plan/source. Classify the operation:

- **presentation-only:** formatting, placement, line breaks, or notes; scientific tokens unchanged.
- **paraphrase/translation/compression:** same claim, scope, attribution, strength, and protected literals; update plan text and record rationale.
- **evidence-backed correction:** explicit user authorization plus actual source span; retain old/new values, reason, and evidence in version record.
- **unsupported scientific change:** reject and disclose; never “make the story stronger” by altering evidence.

After editing, rerun both directions of claim/source review and compare protected tokens between parent and candidate. Package/text diffs locate changes; they cannot establish whether new wording remains scientifically faithful.
