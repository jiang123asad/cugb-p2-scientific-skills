#!/usr/bin/env python3
"""Resolve exact source quotations by line or PDF page for the schematic IR."""
import argparse
import hashlib
import json
from pathlib import Path


def locate(source, raw_path, quote, page=None, sidecar=None, sidecar_ref=None):
    if not quote.strip():
        raise ValueError("quote must contain source text")
    data = source.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if page is None:
        needle = quote.encode("utf-8")
        data.decode("utf-8")  # Fail visibly on an unsupported text encoding.
        start = data.find(needle)
        if start < 0 or data.find(needle, start + 1) >= 0:
            raise ValueError("quote missing or ambiguous; include more exact context")
        end = start + len(needle)
        return {"kind": "text_bytes", "start": start, "end": end, "quote": quote,
                "line_start": data[:start].count(b"\n") + 1, "line_end": data[:end].count(b"\n") + 1}
    if not sidecar or not sidecar_ref or source.resolve() == sidecar.resolve():
        raise ValueError("provide separate sidecar and IR-relative sidecar path")
    import pymupdf

    with pymupdf.open(stream=data, filetype="pdf") as pdf:
        if page < 1 or page > len(pdf):
            raise ValueError("PDF page lies outside the document")
        pages = [p.get_text(sort=True) for p in pdf]
        sizes = [{"width": p.rect.width, "height": p.rect.height, "unit": "pt"} for p in pdf]
    text = pages[page - 1]
    start = text.find(quote)
    if start < 0 or text.find(quote, start + 1) >= 0:
        raise ValueError("quote missing or ambiguous on this PDF page; review extraction against the PDF")
    extraction = json.dumps({"source_path": raw_path, "source_sha256": digest,
                             "pages": pages, "page_sizes": sizes}, ensure_ascii=False).encode("utf-8")
    sidecar.parent.mkdir(parents=True, exist_ok=True)
    if sidecar.exists() and sidecar.read_bytes() != extraction:
        raise ValueError("sidecar exists with different source or extraction data")
    sidecar.write_bytes(extraction)
    return {"kind": "pdf_page_text", "page": page, "start": start, "end": start + len(quote),
            "quote": quote, "extraction_path": sidecar_ref,
            "extraction_sha256": hashlib.sha256(extraction).hexdigest(),
            "extractor": "PyMuPDF " + pymupdf.VersionBind,
            "command": "locate_evidence.py --page (get_text(sort=True))"}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", type=Path, required=True)
    p.add_argument("--source-ref", help="path exactly as stored in the source manifest")
    p.add_argument("--source-id", required=True)
    p.add_argument("--quote", required=True)
    p.add_argument("--page", type=int)
    p.add_argument("--sidecar", type=Path)
    p.add_argument("--sidecar-ref")
    a = p.parse_args()
    try:
        locator = locate(a.source, a.source_ref or str(a.source), a.quote,
                         a.page, a.sidecar, a.sidecar_ref)
    except (ImportError, ValueError, RuntimeError, OSError) as exc:
        p.exit(2, f"{exc}\n")
    print(json.dumps({"source_id": a.source_id, "locator": locator}, ensure_ascii=False))


if __name__ == "__main__":
    main()
