# Runtime paths, result contract, and incremental updates

## Discovery and immutability

Read `/input/task.md` and `/input/case.json` literally. Enumerate only the case-relevant input material and follow actual paths in the case. Read `environment/resources.yaml` before selecting dependencies. Input filenames and labels are hints for discovery, never evidence of paper content.

Use `/app/work` for extracted text, page images, ledgers, build copies, logs, and audit reports. Use `/app/output` for final or honestly partial deliverables. Hash inputs before work; never write into `/input` or overwrite the supplied template/starting deck.

## Contract-preserving bootstrap

`scripts/result_bootstrap.py` reads `case_id` and `output_contract`, creates missing contract fields without inventing values, and adds operational status/source/uncertainty/change fields. It supports common JSON-Schema-like `properties`, `fields` maps/lists, and direct field maps. Because organizers may use another valid contract representation, always inspect the actual case and reconcile ambiguous constructs manually.

```bash
python "$SKILL_DIR/scripts/result_bootstrap.py" --case /input/case.json --output /app/output/result.json
# Deliberate resume: fill missing fields and preserve existing work
python "$SKILL_DIR/scripts/result_bootstrap.py" --case /input/case.json --output /app/output/result.json --merge
```

The command exits `0` on success, `2` on invocation/input/contract errors, and refuses accidental overwrite without `--merge`. Deliberate resume refuses to change a different existing `case_id`, fills only missing fields, preserves an existing truthful status, and reports that actual status in its JSON summary. It never fills scientific claims, paths to nonexistent artifacts, or success states. If `case_id` or `output_contract` is absent, stop and report the malformed runtime input rather than inventing either.

The initial status is `partial`; initial uncertainty explicitly says no scientific validation has occurred. Keep the original field types and required nesting. If the contract forbids additional properties, put operational data only in its declared fields and record the adaptation in the work log; do not violate the schema merely to use the helper’s default operational fields.

## Incremental result updates

Update the same JSON atomically (write temporary file in `/app/output`, flush, then replace) at least after:

1. bootstrap, with missing inputs/tools already known;
2. source registry and extraction, with access limits;
3. evidence plan, with unresolved mappings;
4. PPTX build, with actual path/hash and template lineage;
5. each export/render attempt, whether successful or failed;
6. audit and human scientific/visual review, keeping those statuses distinct;
7. finalization, with all remaining uncertainties and change records.

On resume, read and validate existing JSON before merging. Do not erase earlier failures or uncertainties when a later stage succeeds; mark the specific resolved item and retain a change record. Use real relative paths under `/app/output`, not planned paths, once artifacts exist. An artifact path alone is not a success claim.

Recommended operational fields when compatible with the actual contract:

```json
{
  "case_id": "exact input value",
  "status": "partial",
  "sources": [],
  "uncertainties": ["Initialized before source processing; no scientific validation has been performed."],
  "artifacts": {},
  "errors": [],
  "change_records": []
}
```

These are operational placeholders, not an alternative schema. Every original `output_contract` field remains mandatory even when its honest value is null, empty, or an explanatory partial object as permitted by that field.

## Version, export, font, and change records

`version_record.json` should identify the exact template and starting-deck hashes (when applicable), source registry hash, ordered generation/render revisions, parent and candidate PPTX hashes, actual timestamps, final PPTX hash, and linked export/audit records. Keep candidate binaries in `/app/work`; do not label a candidate final before review. This is the generation version lineage, while `change_record.json` explains individual operations.

`export_record.json` should contain attempts, actual executable and version, command arguments, start/end times, exit state, log paths, input PPTX hash, output hashes/sizes, PDF page count, PNG count, and renderer limitations. Do not claim a renderer version without querying it.

`font_record.json` should distinguish fonts requested by theme/text runs, fonts embedded in the package, fonts actually available to the renderer, substitutions reported/observed, and glyphs or layouts requiring visual review. Absence of a substitution warning is not proof of fidelity.

`change_record.json` should append timestamped stages, changed artifact paths, reason, source/plan version, and verification performed. In this generation Skill it records generation/revision history; it is not a substitute for the dedicated local version diff workflow of the slide-editor Skill.

## Status meanings

- `complete`: all required contract artifacts exist, slide count/timing constraints are satisfied, real renders were inspected, and known blockers are resolved. Scientific caveats may remain and must be disclosed.
- `partial`: some useful artifacts exist but extraction, build, render, evidence, or review is incomplete. Name every missing item and why.
- `failed`: no usable requested deliverable could be produced; still preserve the result, source access information, and honest errors.

A package audit exit of zero is only a mechanical check. It neither upgrades a partial scientific extraction to complete nor certifies scientific correctness.
