# Runtime contract, dependencies, and incremental records

## Inputs and dependency reality

Read actual `/input/task.md`, `/input/case.json`, source PDFs/materials, template, required starting deck, and `environment/resources.yaml` before choosing a path. Case paths and actual file types override examples. Inputs are read-only. Work in `/app/work`; deliver in `/app/output`.

The bootstrap, diff, scoped package editor, renderer discovery/count checks, and quality gate use Python 3.8+ standard library. `build_deck.py` imports `python-pptx`/Pillow lazily and exits with a clear dependency error when unavailable. Office export and PDF rasterization require actual discovered executables or an explicitly declared/importable PDF module; no dependency is silently installed. Verify versions and real operation. If no capable tool exists, return partial plan/result and real blockers rather than counterfeit Office/PDF/PNG files.

## Early result and schema preservation

```bash
python "$SKILL_DIR/scripts/result_bootstrap.py" --case /input/case.json --output /app/output/result.json
# Resume without discarding existing values:
python "$SKILL_DIR/scripts/result_bootstrap.py" --case /input/case.json --output /app/output/result.json --merge
```

The helper requires a nonempty exact `case_id` and an actual `output_contract`. It recognizes common JSON-Schema `properties`, `fields` maps/lists, and direct field maps. It preserves all discovered fields, uses neutral values rather than scientific defaults, initializes `partial` status, and reports ambiguous constructs. It exits `0` on success and `2` on errors, refusing overwrite without `--merge`.

Always inspect the actual contract after bootstrap. Preserve original nesting and types; missing fields are not the same as null. If additional properties are forbidden, use declared fields for operational details rather than forcing the helper’s generic operational keys. Never drop a field because an artifact is unavailable.

Initialize generic operational fields only when compatible:

```json
{
  "case_id": "exact input identifier",
  "status": "partial",
  "sources": [],
  "uncertainties": ["Initialized before source processing; no scientific validation has been performed."],
  "artifacts": {},
  "errors": [],
  "change_records": []
}
```

## Incremental atomic updates

Write a temporary file in `/app/output`, flush, then replace `/app/output/result.json` after each stage: bootstrap; source access/extraction; plan; baseline freeze; every candidate edit and diff; PPTX acceptance; every export attempt; font inventory; scientific/visual review; finalization. On resume, parse existing JSON and merge only missing fields, preserving prior errors and accepted history.

Each artifact reference must name an actual output-relative path only after the artifact exists. Include hashes where useful and ensure the final export record names the exact PPTX hash rendered. Before rendering a different PPTX hash, atomically mark `result.json` `partial` and mark prior PDF/PNG references as previous/rollback artifacts rather than current exports. After a failed pre-publication render, preserved files remain unverified for that new input; after success, update result references only after the complete export record and final hash audit are written. Update `uncertainties` by resolving named items rather than deleting history silently. Keep unsupported edits and missing inputs distinct from renderer failures.

Statuses:

- `partial`: useful evidence/plan/PPTX/diffs exist but one or more required stages/artifacts/reviews are incomplete; enumerate blockers.
- `failed`: no usable requested deliverable; retain exact case/contract and real errors.
- `complete`: all required artifacts and fixed constraints are satisfied, final renders were inspected, edit scope was reviewed, and no undisclosed blocker remains. Scientific limitations can remain explicitly disclosed.

## Required records

- `change_record.json`: append actual timestamped generation/edit operations, target, reason, source evidence, operator/tool, parent/candidate hashes, verification, acceptance/rejection, and rollback linkage.
- `versions/index.json`: baseline, ordered/branched versions, per-version diff paths, candidate/final hashes, status, and final version. Refer only to actual diff files once produced.
- `export_record.json`: actual executable/version/arguments, start/end, exit state, logs, input PPTX hash, PDF/PNG paths/hashes/counts, failed attempts, and renderer limitations. Zero exit without files is failure.
- `font_record.json`: theme/run-requested fonts, embedded fonts, fonts visible to renderer, reported/observed substitutions, glyph/layout issues, and review limitations. No warning does not prove fidelity.

A package/diff/render audit is mechanical. It cannot certify claim correctness, scientific reproducibility, narrative effectiveness, accessibility, or cross-machine visual fidelity. Record those reviews and their limits independently in the result.
