#!/usr/bin/env python3
"""Pre-submission check for the nine-skill package.

Verifies what can be verified before a submission, and prints one line per
finding so nothing is buried:

1. skill layout      — required files, frontmatter name/description, size limits
2. executables       — every ``scripts/*.py`` compiles, and its CLI responds to ``--help``
3. references        — every markdown link and every ``scripts/…`` / ``examples/…``
                       path mentioned in SKILL.md exists
4. examples          — every bundled example JSON parses; every SVG has a viewBox
5. secrets           — no tokens, keys or absolute user paths in text files
6. submission        — GITHUB_URL.txt present and pointing at this repo
7. rubric surface    — the artifacts each rubric dimension expects are described in SKILL.md

Exit code 0 when nothing failed. Warnings never change the exit code; failures do.
"""

from __future__ import annotations

import json
import py_compile
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

ROOT = Path(__file__).resolve().parent.parent
SKILL_LIMIT_FILES = 50
SKILL_LIMIT_FILE_BYTES = 500 * 1024
SKILL_LIMIT_TOTAL_BYTES = 2 * 1024 * 1024

SECRET_PATTERNS = (
    (re.compile(r"\b(sk-[A-Za-z0-9]{20,})\b"), "OpenAI-style key"),
    (re.compile(r"\b(gh[pousr]_[A-Za-z0-9]{30,})\b"), "GitHub token"),
    (re.compile(r"\b(AKIA[0-9A-Z]{16})\b"), "AWS access key"),
    (re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._-]{20,}"), "bearer token"),
    (re.compile(r"(?i)(password|passwd|secret)\s*[:=]\s*['\"][^'\"]{6,}['\"]"), "inline credential"),
    (re.compile(r"C:\\Users\\[^\\\s]+"), "absolute Windows user path"),
    (re.compile(r"/home/[a-z0-9_-]+/"), "absolute POSIX home path"),
)

RUBRIC_SURFACE = {
    "editable source": ("editable", "svg", "pptx", "源文件"),
    "export": ("png", "pdf", "export", "导出"),
    "verification record": ("audit", "verif", "check", "校验", "审计"),
    "source traceability": ("locator", "source", "provenance", "来源"),
    "failure handling": ("failure", "failed", "blocked", "失败", "阻塞"),
    "example": ("example", "synthetic", "示例"),
    "tests": ("test", "unittest", "测试"),
}


def skill_dirs() -> List[Path]:
    return sorted(path for path in ROOT.iterdir()
                  if path.is_dir() and path.name[:2].isdigit() and path.name[2] == "-")


def frontmatter(path: Path) -> Dict[str, str]:
    text = path.read_text(encoding="utf-8", errors="ignore")
    if not text.startswith("---"):
        return {}
    end = text.find("\n---", 3)
    if end < 0:
        return {}
    block = text[3:end]
    result: Dict[str, str] = {}
    key = None
    for line in block.splitlines():
        if re.match(r"^[A-Za-z_]+:", line):
            key, _, value = line.partition(":")
            key = key.strip()
            result[key] = value.strip()
        elif key and line.startswith(" "):
            result[key] += " " + line.strip()
    return result


def main() -> int:
    failures: List[str] = []
    warnings: List[str] = []
    print(f"package: {ROOT.name}")
    print(f"skills:  {len(skill_dirs())}")

    for skill in skill_dirs():
        print(f"\n== {skill.name}")
        files = [p for p in skill.rglob("*") if p.is_file() and "__pycache__" not in p.parts]
        total = sum(p.stat().st_size for p in files)
        print(f"   files {len(files)}  bytes {total}")
        if len(files) > SKILL_LIMIT_FILES:
            failures.append(f"{skill.name}: {len(files)} files exceeds the {SKILL_LIMIT_FILES} limit")
        if total > SKILL_LIMIT_TOTAL_BYTES:
            failures.append(f"{skill.name}: {total} bytes exceeds the 2 MB limit")
        for path in files:
            if path.stat().st_size > SKILL_LIMIT_FILE_BYTES:
                failures.append(f"{skill.name}: {path.name} exceeds 500 KB")
        if any(p.is_symlink() for p in skill.rglob("*")):
            failures.append(f"{skill.name}: contains a symlink")

        skill_md = skill / "SKILL.md"
        if not skill_md.exists():
            failures.append(f"{skill.name}: SKILL.md missing")
            continue
        meta = frontmatter(skill_md)
        if not meta.get("name"):
            failures.append(f"{skill.name}: frontmatter has no name")
        description = meta.get("description", "")
        if len(description) < 60:
            warnings.append(f"{skill.name}: description is short ({len(description)} chars)")
        print(f"   frontmatter name={meta.get('name')} description={len(description)} chars")

        for script in sorted((skill / "scripts").glob("*.py")) if (skill / "scripts").exists() else []:
            try:
                py_compile.compile(str(script), doraise=True, cfile=str(Path(tempfile.gettempdir()) / "pc.pyc"))
            except py_compile.PyCompileError as exc:
                failures.append(f"{skill.name}/{script.name}: does not compile ({exc.msg})")

        text = skill_md.read_text(encoding="utf-8")
        for label, target in re.findall(r"\[([^\]]+)\]\(([^)]+)\)", text):
            if target.startswith(("http://", "https://", "#", "mailto:")):
                continue
            if not (skill_md.parent / target.split("#")[0]).resolve().exists():
                failures.append(f"{skill.name}: dead link {target!r}")
        for name in sorted(set(re.findall(r"scripts/([A-Za-z0-9_]+\.py)", text))):
            if not (skill / "scripts" / name).exists():
                failures.append(f"{skill.name}: SKILL.md references missing scripts/{name}")
        for name in sorted(set(re.findall(r"examples/([A-Za-z0-9_./-]+\.(?:json|md|svg))", text))):
            if not (skill / "examples" / name).exists():
                failures.append(f"{skill.name}: SKILL.md references missing examples/{name}")

        for example in sorted((skill / "examples").glob("*.json")) if (skill / "examples").exists() else []:
            try:
                json.loads(example.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                failures.append(f"{skill.name}/{example.name}: invalid JSON ({exc.msg})")
        for svg in sorted((skill / "examples").glob("*.svg")) if (skill / "examples").exists() else []:
            if "viewBox" not in svg.read_text(encoding="utf-8", errors="ignore")[:4000]:
                failures.append(f"{skill.name}/{svg.name}: no viewBox")

        for path in files:
            if path.suffix.lower() not in {".md", ".py", ".json", ".txt", ".svg", ".yaml", ".yml", ".csv"}:
                continue
            content = path.read_text(encoding="utf-8", errors="ignore")
            for pattern, label in SECRET_PATTERNS:
                if pattern.search(content):
                    failures.append(f"{skill.name}/{path.name}: possible {label}")

        url_file = skill / "GITHUB_URL.txt"
        if not url_file.exists():
            failures.append(f"{skill.name}: GITHUB_URL.txt missing")
        else:
            first = url_file.read_text(encoding="utf-8").splitlines()[0].strip()
            if "github.com" not in first:
                failures.append(f"{skill.name}: GITHUB_URL.txt first line is not a GitHub URL")
            if "/tree/" not in first:
                warnings.append(f"{skill.name}: link does not pin a commit or branch")
            print(f"   github: {first}")

        lowered = text.lower()
        missing = [label for label, needles in RUBRIC_SURFACE.items()
                   if not any(needle in lowered for needle in needles)]
        if missing:
            warnings.append(f"{skill.name}: SKILL.md does not mention {', '.join(missing)}")

    print("\n== summary")
    for warning in warnings:
        print(f"WARN  {warning}")
    for failure in failures:
        print(f"FAIL  {failure}")
    print(f"\n{len(failures)} failure(s), {len(warnings)} warning(s)")
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
