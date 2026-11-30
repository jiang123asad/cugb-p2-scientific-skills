#!/usr/bin/env python3
"""Inline referenced <symbol> definitions from a symbol library into an SVG.

The delivered SVG must stay self-contained: external hrefs are rejected, and
only symbols actually referenced by <use> elements are copied. Existing symbol
definitions are preserved (customized symbols are never overwritten). The input
SVG is not modified unless --output points to it.

Exit 0: success; 1: missing symbols or external references; 2: input/usage error.

Example:
  python inline_symbols.py --svg /app/output/pathway.svg \
    --library assets/symbols.svg --output /app/output/pathway.svg
"""

from __future__ import annotations

import argparse
import copy
import os
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"


def local(tag):
    return tag.rsplit("}", 1)[-1]


def href_of(element):
    for key, value in element.attrib.items():
        if local(key) == "href":
            return value
    return None


def load_tree(path, label):
    try:
        return ET.parse(path)
    except OSError as exc:
        raise ValueError(f"cannot read {label}: {exc}")
    except ET.ParseError as exc:
        raise ValueError(f"{label} is not valid XML: {exc}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--svg", type=Path, required=True, help="target SVG")
    parser.add_argument("--library", type=Path, required=True, help="symbol library SVG")
    parser.add_argument("--output", type=Path, default=None, help="output SVG path")
    parser.add_argument("--check-only", action="store_true", help="validate references without writing")
    args = parser.parse_args(argv)

    if not args.check_only and args.output is None:
        print("INPUT ERROR: --output is required unless --check-only is used", file=sys.stderr)
        return 2
    try:
        ET.register_namespace("", SVG_NS)
        ET.register_namespace("xlink", XLINK_NS)
        library_root = load_tree(args.library, "symbol library").getroot()
        symbols = {
            element.get("id"): element
            for element in library_root.iter()
            if local(element.tag) == "symbol" and element.get("id")
        }
        if not symbols:
            raise ValueError("symbol library contains no <symbol> definitions")
        tree = load_tree(args.svg, "target SVG")
        root = tree.getroot()
        existing = {
            element.get("id")
            for element in root.iter()
            if local(element.tag) == "symbol" and element.get("id")
        }
        errors = []
        needed = []
        for element in root.iter():
            for key, value in element.attrib.items():
                if local(key) == "href" and value and not value.startswith(("#", "data:")):
                    errors.append(f"external/nonembedded href is not allowed: {value}")
        uses = [element for element in root.iter() if local(element.tag) == "use"]
        for use in uses:
            reference = href_of(use)
            if reference is None:
                errors.append("a <use> element has no href")
                continue
            if not reference.startswith("#"):
                errors.append(f"external <use> href is not allowed: {reference}")
                continue
            symbol_id = reference[1:]
            if symbol_id in existing:
                continue
            if symbol_id not in symbols:
                errors.append(f"symbol {symbol_id!r} is not defined in the library")
                continue
            if symbol_id not in needed:
                needed.append(symbol_id)
        if errors:
            for message in errors:
                print("ERROR: " + message, file=sys.stderr)
            return 1
        if args.check_only:
            print(f"symbol references resolvable: {len(uses)} use(s), {len(needed)} definition(s) would be inlined")
            return 0
        if needed:
            defs = next((child for child in root if local(child.tag) == "defs"), None)
            if defs is None:
                defs = ET.Element(f"{{{SVG_NS}}}defs")
                insert_at = 0
                for index, child in enumerate(list(root)):
                    if local(child.tag) in ("title", "desc", "metadata"):
                        insert_at = index + 1
                root.insert(insert_at, defs)
            for symbol_id in needed:
                defs.append(copy.deepcopy(symbols[symbol_id]))
        serialized = ET.tostring(root, encoding="unicode") + "\n"
        args.output.parent.mkdir(parents=True, exist_ok=True)
        fd, temporary = tempfile.mkstemp(
            prefix=args.output.name + ".", suffix=".tmp", dir=args.output.parent
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(serialized)
                handle.flush()
                os.fsync(handle.fileno())
            # Validate the complete replacement before touching the destination.
            ET.parse(temporary)
            os.replace(temporary, args.output)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
        print(f"inlined {len(needed)} symbol(s) into {args.output}; {len(uses)} use(s) checked")
        return 0
    except (ValueError, OSError) as exc:
        print(f"INPUT ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
