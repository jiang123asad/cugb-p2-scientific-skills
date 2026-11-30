import ast
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
skills = sorted(p for p in ROOT.iterdir() if p.is_dir() and re.match(r"^0[1-9]-", p.name))
report = {"status": "pass", "skills": [], "errors": []}
for skill in skills:
    files = sorted(p for p in skill.rglob("*") if p.is_file())
    errors = []
    if len(files) > 50:
        errors.append(f"file_count={len(files)}")
    total = 0
    for path in files:
        size = path.stat().st_size
        total += size
        if size > 500 * 1024:
            errors.append(f"oversize:{path.relative_to(skill)}")
        if path.is_symlink():
            errors.append(f"symlink:{path.relative_to(skill)}")
        if path.suffix == ".pyc" or "__pycache__" in path.parts:
            errors.append(f"cache:{path.relative_to(skill)}")
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            errors.append(f"non_utf8:{path.relative_to(skill)}")
            continue
        if path.suffix == ".py":
            try:
                ast.parse(text, filename=str(path))
            except SyntaxError as exc:
                errors.append(f"python:{path.relative_to(skill)}:{exc}")
        if path.suffix == ".json":
            try:
                json.loads(text)
            except json.JSONDecodeError as exc:
                errors.append(f"json:{path.relative_to(skill)}:{exc}")
        if path.suffix == ".md":
            for target in re.findall(r"\[[^\]]*\]\(([^)]+)\)", text):
                if "://" in target or target.startswith("#") or target.startswith("mailto:"):
                    continue
                clean = target.split("#")[0]
                if clean and not (path.parent / clean).resolve().exists():
                    errors.append(f"broken_link:{path.relative_to(skill)}:{target}")
        if re.search(r"asp_[A-Za-z0-9_-]{6,}|eyJ[A-Za-z0-9_-]{20,}\.", text):
            errors.append(f"possible_credential:{path.relative_to(skill)}")
    if total > 2 * 1024 * 1024:
        errors.append(f"total_bytes={total}")
    skill_md = skill / "SKILL.md"
    if not skill_md.exists():
        errors.append("SKILL.md_missing")
    else:
        text = skill_md.read_text(encoding="utf-8")
        match = re.match(r"^---\n(.*?)\n---\n", text, re.S)
        if not match:
            errors.append("frontmatter_missing")
        else:
            keys = re.findall(r"^([A-Za-z_][A-Za-z0-9_-]*):", match.group(1), re.M)
            if set(keys) != {"name", "description"} or len(keys) != 2:
                errors.append(f"frontmatter_keys={keys}")
    report["skills"].append({"name": skill.name, "files": len(files), "bytes": total, "errors": errors})
    report["errors"].extend(f"{skill.name}: {e}" for e in errors)
if len(skills) != 9:
    report["errors"].append(f"skill_count={len(skills)}")
if report["errors"]:
    report["status"] = "fail"
output = ROOT / "validation_report.json"
output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(json.dumps({"status": report["status"], "skills": len(skills), "files": sum(s["files"] for s in report["skills"]), "errors": report["errors"]}, ensure_ascii=False))
raise SystemExit(0 if report["status"] == "pass" else 1)
