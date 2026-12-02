#!/usr/bin/env python3
"""Point every skill's GITHUB_URL.txt at the commit that actually contains it.

The rubric awards the GitHub link only if a reviewer can open the link and find
*this* submission. A link pinned to an older commit still resolves, still shows a
skill, and still scores zero for the current version — so this is a silent,
expensive mistake. Run it once after pushing the release commit:

    python tools/update_github_urls.py --commit <40-hex-sha>
    python tools/update_github_urls.py --branch main          # stable alternative

The command rewrites only the first line, keeps the optional relative file path on
the second line, and refuses to write a malformed SHA.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Optional, Sequence

ROOT = Path(__file__).resolve().parent.parent
SHA_RE = re.compile(r"^[0-9a-f]{40}$")
REPO = "https://github.com/jiang123asad/cugb-p2-scientific-skills"


def skill_dirs() -> list[Path]:
    return sorted(path for path in ROOT.iterdir()
                  if path.is_dir() and path.name[:2].isdigit() and path.name[2] == "-")


def rewrite(path: Path, ref: str, dry_run: bool) -> Optional[str]:
    lines = path.read_text(encoding="utf-8").splitlines()
    if not lines:
        return f"{path}: empty file, skipped"
    tail = [line for line in lines[1:] if line.strip()]
    url = f"{REPO}/tree/{ref}/{path.parent.name}"
    new = "\n".join([url] + tail) + "\n"
    if new == "\n".join(lines) + "\n":
        return None
    if not dry_run:
        path.write_text(new, encoding="utf-8")
    return f"{path.parent.name}: {url}"


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--commit", help="40-character commit SHA that contains this release")
    group.add_argument("--branch", help="branch name to link instead of a pinned commit")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    if args.commit is not None:
        if not SHA_RE.match(args.commit.strip().lower()):
            print(f"ERROR: --commit must be a 40-character hex SHA, got {args.commit!r}",
                  file=sys.stderr)
            return 2
        ref = args.commit.strip().lower()
    else:
        if not re.match(r"^[A-Za-z0-9._/-]+$", args.branch):
            print(f"ERROR: invalid branch name {args.branch!r}", file=sys.stderr)
            return 2
        ref = args.branch

    changed = 0
    for directory in skill_dirs():
        target = directory / "GITHUB_URL.txt"
        if not target.exists():
            print(f"WARNING: {directory.name} has no GITHUB_URL.txt", file=sys.stderr)
            continue
        message = rewrite(target, ref, args.dry_run)
        if message:
            changed += 1
            print(("would update " if args.dry_run else "updated ") + message)
    print(f"{changed} file(s) {'checked' if args.dry_run else 'updated'} against ref {ref}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
