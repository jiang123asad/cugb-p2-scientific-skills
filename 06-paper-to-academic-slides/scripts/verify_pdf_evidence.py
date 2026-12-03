#!/usr/bin/env python3
"""Independently verify that each evidence quotation occurs on its cited PDF page."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import unicodedata


def normalized(text):
    text = unicodedata.normalize("NFKC", text).replace("\u00ad", "")
    text = re.sub(r"(?<=\w)-[ \t]*\n[ \t]*(?=\w)", "", text)
    return " ".join(text.split())


def check(plan):
    import pymupdf

    sources = {item["source_id"]: item for item in plan["sources"]}
    pages, unavailable, rows = {}, {}, []
    for slide in plan["slides"]:
        for item in slide["evidence"]:
            sid = item["source_id"]
            index = item["pdf_page"]
            quote = normalized(item["verbatim"])
            if sid not in pages and sid not in unavailable:
                src = sources[sid]
                path = Path(src["path"])
                try:
                    data = path.read_bytes()
                    if hashlib.sha256(data).hexdigest() != src["sha256"] or len(data) != src["bytes"]:
                        raise ValueError("source hash or length differs from plan")
                    if not data.startswith(b"%PDF-"):
                        raise ValueError("source is not a PDF; cite and verify it independently")
                    with pymupdf.open(stream=data, filetype="pdf") as pdf:
                        pages[sid] = [tuple(normalized(p.get_text(sort=s)) for s in (False, True)) for p in pdf]
                except (OSError, RuntimeError, ValueError) as exc:
                    unavailable[sid] = str(exc)
            doc = pages.get(sid, [])
            if sid in unavailable:
                result = "source_unverified"
            elif type(index) is not int or not 1 <= index <= len(doc):
                result = "page_out_of_range"
            elif not any(doc[index - 1]):
                result = "page_has_no_text_layer"
            elif len(quote) < 8:
                result = "quote_too_short"
            elif any(quote in text for text in doc[index - 1]):
                result = "quote_found"
            else:
                result = "quote_not_found"
            rows.append({"slide": slide["slide_number"], "source_id": sid, "pdf_page": index,
                         "object": item["object"], "status": result,
                         "alternative_extraction_pages": [
                             i for i, texts in enumerate(doc, 1)
                             if result == "quote_not_found" and any(quote in text for text in texts)]})
    counts = {status: sum(r["status"] == status for r in rows)
              for status in sorted({r["status"] for r in rows})}
    return {"status": "pass" if rows and counts.get("quote_found") == len(rows) else "review_needed",
            "checks": rows, "counts": counts, "source_errors": unavailable,
            "limit": "Matching proves PDF text location only; review claim support, table context and graphical evidence separately."}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--plan", type=Path, required=True)
    p.add_argument("--report", type=Path, required=True)
    p.add_argument("--strict", action="store_true")
    a = p.parse_args()
    if a.report.resolve() == a.plan.resolve():
        p.error("report must not replace the plan")
    try:
        report = check(json.loads(a.plan.read_text(encoding="utf-8")))
    except (ImportError, RuntimeError, ValueError, KeyError, OSError) as exc:
        report = {"status": "unavailable", "reason": str(exc)}
    a.report.parent.mkdir(parents=True, exist_ok=True)
    a.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return int(a.strict and report["status"] != "pass")


if __name__ == "__main__":
    raise SystemExit(main())
