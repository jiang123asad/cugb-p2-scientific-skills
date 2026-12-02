# Narrative and evidence method

## Evidence ledger

Create one record per source in `sources` and one record per candidate assertion in a work ledger. Do not treat an abstract sentence as sufficient evidence for a detailed result when the body qualifies it.

A source record contains:

- `source_id`: stable local identifier, not a fabricated DOI.
- `path`: actual supplied path; `sha256` and `bytes` for the file read.
- `kind`: paper, supplement, table, image, notes, or other observed type.
- `title`/`version`: only when actually present.
- `access`: `readable`, `encrypted`, `scanned`, `partial`, or `unreadable`.
- `extraction`: tool/version actually used and any OCR/page-label caveats.

An assertion record contains the exact source span, one-based PDF page, printed page if different, section heading, original object number and caption, plus `panel`, `table_cell`, and `paragraph` locators whenever those narrower mappings apply. Keep unknown or parser-limited locators explicitly unresolved rather than guessing. Record attribution (`this_work`, `prior_work`, or `unclear`), evidence kind, strength and qualifiers, conditions, limitations, and extraction provenance. Preserve signs, decimal precision, ranges, intervals, units, and mathematical relations as literal strings before any layout rewriting.

Evidence labels describe the source, not the auditor’s belief:

- `direct`: the source explicitly states or displays the assertion.
- `bounded_synthesis`: multiple cited source spans jointly support a narrow synthesis; list all of them.
- `inference`: a clearly labeled interpretation, never written as an author finding.
- `context`: background or navigation, still sourced.
- `unsupported`: cannot appear as a scientific claim; retain only in unresolved issues.

Schematics and graphical abstracts are not experimental evidence. Prior-work figures remain attributed to prior work. A table/figure number is an original identifier, never renumbered to match slide order.

## Planning table before production

Before opening the template, maintain `/app/work/narrative_plan.json` and a reviewable planning table (Markdown/CSV is acceptable in work) with one row per fixed slide:

| Slide | Narrative role | Action title = one primary claim | Exact evidence/source locators | Exhibit and provenance | Audience takeaway | Seconds | Limitation/uncertainty | Intended real layout/placeholders |
|---|---|---|---|---|---|---:|---|---|

Use the table to detect duplicate claims, unsupported transitions, evidence-poor exhibits, timing overflow, and missing limitations before building. Convert each row faithfully into the JSON schema below. Title and closing rows also need metadata or bounded synthesis evidence; do not use them as evidence-free filler.

## Plan schema

`evidence_map.json` must be UTF-8 JSON with this minimum shape (additional truthful metadata is allowed):

```json
{
  "schema_version": "1.0",
  "case_id": "exact case identifier",
  "constraints": {
    "audience": "from task",
    "duration_minutes": 12,
    "slide_count": 8,
    "slide_count_rule": "exact",
    "language": "from task",
    "template_path": "actual input path"
  },
  "sources": [
    {
      "source_id": "S1",
      "path": "actual path",
      "sha256": "64 lowercase hex characters",
      "bytes": 12345,
      "kind": "paper",
      "access": "readable"
    }
  ],
  "slides": [
    {
      "slide_number": 1,
      "slide_id": "s01",
      "role": "title|question|method|evidence|interpretation|limitations|closing|other",
      "claim": "one bounded primary claim",
      "audience_takeaway": "what this audience should retain",
      "time_seconds": 60,
      "evidence": [
        {
          "source_id": "S1",
          "support": "direct|bounded_synthesis|inference|context",
          "pdf_page": 3,
          "printed_page": "optional distinct printed label",
          "section": "actual heading",
          "object": "Fig. 2 / Table 1 / Eq. 4 / section locator",
          "panel": "optional original panel label, such as b",
          "table_cell": "optional original cell or range, such as B2:B4",
          "paragraph": "optional body paragraph identifier or exact text locator",
          "verbatim": "short exact source excerpt supporting the claim",
          "evidence_kind": "experiment|observation|simulation|derivation|review|schematic|prior_work|author_interpretation|metadata",
          "strength": "source qualifiers, scope, and uncertainty",
          "numeric_literals": ["exact values and units carried to the slide"],
          "limitations": "conditions needed to avoid overstatement"
        }
      ],
      "visual": {
        "kind": "source_figure|source_crop|editable_table|editable_text|source_formula_image|none",
        "source_id": "S1",
        "object": "original identifier or none",
        "asset_path": "actual extracted asset or empty",
        "asset_sha256": "actual extracted asset hash for identity binding",
        "crop": "actual crop coordinates or empty",
        "editable": false,
        "limitation": "explicit non-editable or extraction limitation"
      },
      "layout_part": "ppt/slideLayouts/slideLayout1.xml",
      "placeholders": [{"idx": 0, "purpose": "title"}],
      "notes": {
        "transition": "how the previous slide leads here",
        "emphasis": "spoken emphasis beyond the bullets",
        "backup": "qualified detail for questions, without new unsupported claims"
      },
      "uncertainty": "empty only if no known uncertainty",
      "status": "planned|built|rendered|blocked"
    }
  ],
  "unresolved_issues": []
}
```

The example values above describe shape only; they are not scientific content to copy. Every slide needs at least one evidence item. If a slide genuinely has no evidence, do not build it until its claim is removed or supported. `layout_part` must name the actual template layout used. Placeholder `idx` values must be integers present on that slide/layout.

## Narrative construction

1. Write a one-sentence answer to: “What does this source actually contribute, for this audience?” If the evidence cannot support it, narrow it.
2. Select claims, not paragraphs. Each slide’s claim must be supported by its own evidence list. Order evidence by the audience’s inferential needs rather than PDF order.
3. Allocate fixed time before drafting bullets. A reasonable starting heuristic is 45–90 seconds for an evidence slide, but task constraints and actual density override heuristics. Record time for every slide and sum exactly to the requested duration unless the task allows margin.
4. Keep the primary claim visible and qualifications adjacent. Use short editable phrases; move spoken elaboration to notes. Do not hide a limitation that changes the conclusion.
5. For every numeric statement, perform a two-way check: source → ledger → slide and slide → ledger → exact source span. Check units and axis labels on images visually.
6. For every visual, record original object number, caption, asset/crop, whether it is schematic or data, and editability. Never use a figure because it is attractive if it does not support the slide claim.
7. Notes form spoken links: `transition` refers to the preceding logic, `emphasis` tells the speaker what matters, and `backup` gives a source-bounded detail or caveat. Repeating slide text in a different order is insufficient.

## Optional independent evidence matrix

When a resolved plan and PPTX already exist, the optional `scripts/evidence_matrix.py` invocation in `SKILL.md` writes JSON and an optional CSV with each slide's claim, timing, evidence support, PDF/printed page, section, original object, optional panel/cell/paragraph, exact verbatim span, numeric literal results, and source-text status. Visual rows record asset hashes, crop bounds, dimensions, and available builder aspect-ratio evidence. It is independent of build/render/export and does not add a global gate.

The helper checks source hashes and byte sizes, known PDF page bounds, exact literals on the slide and in evidence, visual crops, and fixed timing. Known out-of-range pages/crops, hash mismatches, and missing key slide/evidence numbers are errors. PDF parser absence, encryption, scanned pages, or unknown page counts yield warnings and `partial` unless an independent deterministic error exists; source-text mismatches also require inspection because extraction can alter spacing and symbols. Neither `pass` nor `partial` certifies scientific interpretation.

## Review that mechanics cannot automate

Read each slide together with its cited page/caption and ask whether the claim overstates causality, generality, significance, novelty, or certainty; whether conditions and comparisons are retained; and whether a source figure is being asked to show something it does not. Record these judgments separately from package/render checks. Technical success cannot answer them.

Perform a final **question → method → key results → limitations (问题—方法—关键结果—限制)** content review across the deck and on the relevant slides. Confirm that the question matches the source rather than a generic summary; the described method actually supports the inference; each key result retains its exact numbers, units, comparisons, conditions, and attribution; and limitations remain visible wherever omitting them would change the conclusion. Record unresolved judgments rather than converting them into a technical pass.
