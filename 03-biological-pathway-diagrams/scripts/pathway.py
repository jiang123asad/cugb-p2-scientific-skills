#!/usr/bin/env python3
"""Command line entry point for the pathway figure engine.

Subcommands
-----------
init     Write a contract-preserving /app/output/result.json before any drawing.
render   IR -> layered editable SVG + layout_report.json (geometry, measured).
check    Re-validate IR, SVG structure and measured geometry; nonzero on failure.
export   Real PNG/PDF from the final SVG using an actually installed renderer.
all      render + export + check in one call.

Everything here is Python 3 standard library; rendering is delegated to a
renderer that is discovered at runtime and never installed by this Skill.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import engine  # noqa: E402  (local module, path prepared above)

try:  # optional, only used to cross-check the emitted SVG
    import validate_svg as svg_validator  # type: ignore
    import validate_ir as ir_validator  # type: ignore
except Exception:  # pragma: no cover - validators are shipped with the Skill
    svg_validator = None
    ir_validator = None


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------

def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_write(path: Path, data: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False, dir=str(path.parent))
    try:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    finally:
        handle.close()
    os.replace(handle.name, path)


def atomic_json(path: Path, value: Any) -> None:
    atomic_write(path, json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def png_size(path: Path) -> Optional[Tuple[int, int]]:
    try:
        data = path.read_bytes()
    except OSError:
        return None
    if not data.startswith(b"\x89PNG\r\n\x1a\n") or len(data) < 33:
        return None
    if data[12:16] != b"IHDR":
        return None
    width, height = struct.unpack(">II", data[16:24])
    return int(width), int(height)


def pdf_pages(path: Path) -> Optional[int]:
    try:
        data = path.read_bytes()
    except OSError:
        return None
    if not data.startswith(b"%PDF") or b"%%EOF" not in data[-2048:]:
        return None
    hits = len(re.findall(rb"/Type\s*/Page\b", data))
    if hits:
        return hits
    # Many PDF writers keep page dictionaries in Flate-compressed object streams.
    for match in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", data, re.S):
        try:
            decoded = zlib.decompress(match.group(1))
        except zlib.error:
            continue
        hits += len(re.findall(rb"/Type\s*/Page\b", decoded))
    if hits:
        return hits
    counts = [int(value) for value in re.findall(
        rb"/Type\s*/Pages\b.{0,2000}?/Count\s+(\d+)", data, re.S
    )]
    return max(counts) if counts else 0


# --------------------------------------------------------------------------
# renderer discovery
# --------------------------------------------------------------------------

class Renderer:
    def __init__(self, name: str, version: str, kind: str, command: List[str]) -> None:
        self.name = name
        self.version = version
        self.kind = kind
        self.command = command

    def to_dict(self) -> Dict[str, Any]:
        return {"name": self.name, "version": self.version, "kind": self.kind,
                "command": " ".join(self.command)}


def _version_of(command: List[str]) -> str:
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=25)
        text = (result.stdout or result.stderr or "").strip().splitlines()
        return text[0][:160] if text else "unknown"
    except Exception:
        return "unknown"


def discover_renderer(prefer: str = "auto") -> Optional[Renderer]:
    candidates: List[Renderer] = []
    try:
        import cairosvg  # type: ignore
        candidates.append(Renderer("cairosvg", getattr(cairosvg, "__version__", "installed"),
                                   "python", ["python", "-m", "cairosvg"]))
    except Exception:
        pass
    for name, kind in (("rsvg-convert", "cli"), ("inkscape", "cli"), ("resvg", "cli")):
        path = shutil.which(name)
        if path:
            candidates.append(Renderer(name, _version_of([path, "--version"]), kind, [path]))
    for name in ("chromium", "chromium-browser", "google-chrome", "chrome"):
        path = shutil.which(name)
        if path:
            candidates.append(Renderer(name, _version_of([path, "--version"]), "chrome", [path]))
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if soffice:
        candidates.append(Renderer(Path(soffice).stem, _version_of([soffice, "--version"]), "soffice", [soffice]))
    if not candidates:
        return None
    if prefer != "auto":
        for candidate in candidates:
            if candidate.name == prefer:
                return candidate
    order = {"cairosvg": 0, "rsvg-convert": 1, "resvg": 2, "inkscape": 3, "chromium": 4,
             "chromium-browser": 4, "google-chrome": 4, "chrome": 4}
    candidates.sort(key=lambda c: order.get(c.name, 5))
    return candidates[0]


def run_export(renderer: Renderer, svg_path: Path, png_path: Optional[Path],
               pdf_path: Optional[Path], scale: float = 1.0) -> Dict[str, Any]:
    record: Dict[str, Any] = {"renderer": renderer.to_dict(), "steps": []}
    if renderer.kind == "python":
        try:
            import cairosvg  # type: ignore
            if pdf_path:
                cairosvg.svg2pdf(url=str(svg_path), write_to=str(pdf_path))
                record["steps"].append({"target": "pdf", "path": str(pdf_path), "ok": True})
            if png_path:
                cairosvg.svg2png(url=str(svg_path), write_to=str(png_path), scale=scale)
                record["steps"].append({"target": "png", "path": str(png_path), "ok": True})
        except Exception as exc:
            record["steps"].append({"target": "all", "ok": False, "error": repr(exc)})
        return record

    if renderer.kind == "cli":
        if png_path:
            command = [renderer.command[0]]
            if renderer.name == "inkscape":
                command += [str(svg_path), "--export-type=png", f"--export-filename={png_path}",
                            f"--export-dpi={96 * scale:.1f}"]
            elif renderer.name == "resvg":
                command += [str(svg_path), str(png_path), "--zoom", f"{scale}"]
            else:
                command += [f"--zoom={scale}", str(svg_path), "-o", str(png_path)]
            record["steps"].append(_run(command, "png", png_path))
        if pdf_path:
            command = [renderer.command[0]]
            if renderer.name == "inkscape":
                command += [str(svg_path), "--export-type=pdf", f"--export-filename={pdf_path}"]
            elif renderer.name == "resvg":
                command = []
            else:
                command += ["-f", "pdf", str(svg_path), "-o", str(pdf_path)]
            if command:
                record["steps"].append(_run(command, "pdf", pdf_path))
            else:
                record["steps"].append({"target": "pdf", "ok": False,
                                        "error": "resvg cannot emit PDF; use another renderer"})
        return record

    if renderer.kind == "chrome":
        if png_path:
            command = [renderer.command[0], "--headless", "--disable-gpu", "--no-sandbox",
                       "--hide-scrollbars", f"--window-size={_svg_window(svg_path)}",
                       f"--screenshot={png_path}", svg_path.as_uri()]
            record["steps"].append(_run(command, "png", png_path))
        if pdf_path:
            command = [renderer.command[0], "--headless", "--disable-gpu", "--no-sandbox",
                       "--no-pdf-header-footer", f"--print-to-pdf={pdf_path}", svg_path.as_uri()]
            record["steps"].append(_run(command, "pdf", pdf_path))
        return record

    if renderer.kind == "soffice":
        with tempfile.TemporaryDirectory() as work:
            workdir = Path(work)
            staged = workdir / svg_path.name
            shutil.copy2(svg_path, staged)
            for target, destination in (("png", png_path), ("pdf", pdf_path)):
                if destination is None:
                    continue
                produced = workdir / (staged.stem + "." + target)
                command = [renderer.command[0], "--headless", "--norestore",
                           "--convert-to", target, "--outdir", str(workdir), str(staged)]
                step = _run(command, target, produced)
                if step.get("ok") and produced.exists():
                    shutil.copy2(produced, destination)
                    step["path"] = str(destination)
                record["steps"].append(step)
        return record

    record["steps"].append({"ok": False, "error": "unsupported renderer kind"})
    return record


def _svg_window(svg_path: Path) -> str:
    text = svg_path.read_text(encoding="utf-8", errors="ignore")[:2000]
    import re
    match = re.search(r'viewBox="0 0 ([\d.]+) ([\d.]+)"', text)
    if match:
        return f"{int(float(match.group(1)))},{int(float(match.group(2)))}"
    return "1200,820"


def _run(command: List[str], target: str, expected: Path) -> Dict[str, Any]:
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=180)
    except Exception as exc:
        return {"target": target, "ok": False, "command": " ".join(command), "error": repr(exc)}
    step = {
        "target": target,
        "command": " ".join(command),
        "returncode": result.returncode,
        "ok": result.returncode == 0 and expected.exists(),
        "path": str(expected),
        "stdout": (result.stdout or "")[-600:],
        "stderr": (result.stderr or "")[-600:],
    }
    return step


# --------------------------------------------------------------------------
# commands
# --------------------------------------------------------------------------

def cmd_init(args: argparse.Namespace) -> int:
    from result_bootstrap import main as bootstrap_main  # type: ignore
    argv = ["--case", str(args.case), "--output", str(args.output)]
    if args.merge:
        argv.append("--merge")
    return int(bootstrap_main(argv))


def cmd_render(args: argparse.Namespace) -> int:
    ir_path = Path(args.ir)
    options = {
        "title": args.title,
        "subtitle": args.subtitle,
        "legend": args.legend,
        "edge_labels": args.edge_labels,
    }
    svg, report = engine.build(str(ir_path), options)
    svg_path = Path(args.svg)
    atomic_write(svg_path, svg)
    if args.report:
        report["ir"] = str(ir_path)
        report["svg"] = str(svg_path)
        report["svg_sha256"] = sha256_file(svg_path)
        report["svg_bytes"] = svg_path.stat().st_size
        atomic_json(Path(args.report), report)
    counts = report["violation_counts"]
    summary = ", ".join(f"{k}={v}" for k, v in sorted(counts.items())) or "no geometry violations"
    print(f"OK: wrote {svg_path} ({report['canvas']['width']}x{report['canvas']['height']} user units; {summary})")
    for note in report.get("notes", [])[:6]:
        print(f"  note: {note}")
    if args.strict and counts:
        print("FAILED: --strict and the layout reports violations", file=sys.stderr)
        return 1
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    ir_path = Path(args.ir)
    svg_path = Path(args.svg)
    errors: List[str] = []
    warnings: List[str] = []

    if not ir_path.exists():
        errors.append(f"missing IR {ir_path}")
    if not svg_path.exists():
        errors.append(f"missing SVG {svg_path}")
    if errors:
        _print_errors(errors)
        return 1

    ir = engine.load_ir(str(ir_path))
    canvas = ir.get("canvas", {}) if isinstance(ir.get("canvas"), dict) else {}
    expect_width = args.expect_width or str(canvas.get("width") or "1200")
    expect_height = args.expect_height or str(canvas.get("height") or "820")
    if ir_validator is None:
        errors.append("bundled IR validator could not be imported")
    else:
        for message in ir_validator.validate_document(ir, strict=args.strict_ir):
            errors.append(f"IR: {message}")
    if svg_validator is None:
        errors.append("bundled SVG validator could not be imported")
    else:
        import xml.etree.ElementTree as ET
        try:
            root = ET.parse(str(svg_path)).getroot()
        except (ET.ParseError, OSError) as exc:
            errors.append(f"cannot parse SVG: {exc}")
        else:
            svg_errors: List[str] = []
            svg_validator.validate_svg_document(
                root, ir, (), expect_width, expect_height, svg_errors
            )
            errors.extend(f"SVG: {message}" for message in svg_errors)

    layout = engine.PathwayLayout(ir, {"title": args.title, "subtitle": args.subtitle,
                                       "legend": args.legend, "edge_labels": args.edge_labels})
    report = layout.report()
    for violation in report["violations"]:
        errors.append(
            f"geometry: {violation['code']} {violation['subjects']}: {violation['detail']}"
        )

    # Artifact-level checks that the document validators cannot make.
    for path, kind in ((args.png, "png"), (args.pdf, "pdf")):
        if not path:
            continue
        candidate = Path(path)
        if not candidate.exists():
            errors.append(f"missing {kind} {candidate}")
            continue
        if kind == "png":
            size = png_size(candidate)
            if size is None:
                errors.append(f"{candidate} is not a readable PNG")
            elif args.png_size:
                try:
                    expected = tuple(int(part) for part in args.png_size.lower().split("x"))
                    if len(expected) != 2:
                        raise ValueError
                except ValueError:
                    errors.append(f"invalid --png-size {args.png_size!r}; expected WIDTHxHEIGHT")
                else:
                    if size != expected:
                        errors.append(
                            f"PNG is {size[0]}x{size[1]}, expected {expected[0]}x{expected[1]}"
                        )
        else:
            pages = pdf_pages(candidate)
            if pages is None:
                errors.append(f"{candidate} is not a readable PDF")
            elif pages < 1:
                errors.append(f"{candidate} has no page object")

    summary = {
        "ir": str(ir_path),
        "svg": str(svg_path),
        "ir_sha256": sha256_file(ir_path),
        "svg_sha256": sha256_file(svg_path),
        "status": "passed" if not errors else "failed",
        "errors": errors,
        "warnings": warnings,
        "geometry": report["violation_counts"],
        "counts": {
            "entities": len(ir.get("entities", [])),
            "edges": len(ir.get("edges", [])),
            "rendered_nodes": len(report["nodes"]),
            "rendered_edges": len(report["edges"]),
        },
        "notes": report["notes"],
    }
    if args.output:
        atomic_json(Path(args.output), summary)
    if errors:
        _print_errors(errors)
        if warnings:
            for warning in warnings[:12]:
                print(f"WARN: {warning}", file=sys.stderr)
        return 1
    for warning in warnings[:12]:
        print(f"WARN: {warning}")
    print(f"OK: {svg_path} matches the IR; {len(report['nodes'])} entities and "
          f"{len(report['edges'])} edges rendered, geometry violations {report['violation_counts'] or 0}")
    return 0


def _print_errors(errors: Sequence[str]) -> None:
    for error in errors:
        print(f"ERROR: {error}", file=sys.stderr)
    print(f"FAILED: {len(errors)} error(s)", file=sys.stderr)


def cmd_export(args: argparse.Namespace) -> int:
    svg_path = Path(args.svg)
    if not svg_path.exists():
        print(f"ERROR: missing SVG {svg_path}", file=sys.stderr)
        return 1
    if not args.png and not args.pdf:
        print("ERROR: request at least one of --png or --pdf", file=sys.stderr)
        return 1
    renderer = discover_renderer(args.renderer)
    if renderer is None:
        print("ERROR: no SVG renderer found (cairosvg, rsvg-convert, resvg, inkscape, "
              "chromium, or LibreOffice). Keep the editable SVG and report the missing export.",
              file=sys.stderr)
        return 2
    record = run_export(renderer, svg_path, Path(args.png) if args.png else None,
                        Path(args.pdf) if args.pdf else None, args.scale)
    record["svg"] = str(svg_path)
    record["svg_sha256"] = sha256_file(svg_path)
    ok = all(step.get("ok") for step in record["steps"]) if record["steps"] else False
    for step in record["steps"]:
        target = step.get("path") or step.get("target")
        if step.get("ok"):
            extra = ""
            if str(target).lower().endswith(".png"):
                size = png_size(Path(target))
                extra = f" ({size[0]}x{size[1]})" if size else ""
            elif str(target).lower().endswith(".pdf"):
                pages = pdf_pages(Path(target))
                extra = f" ({pages} page object(s))" if pages else ""
            print(f"OK: {target}{extra}")
        else:
            print(f"FAILED: {target}: {step.get('error') or step.get('stderr', '')[:300]}", file=sys.stderr)
    if args.report:
        atomic_json(Path(args.report), record)
    return 0 if ok else 1


def cmd_all(args: argparse.Namespace) -> int:
    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    stem = args.stem
    render_args = argparse.Namespace(
        ir=args.ir, svg=str(outdir / f"{stem}.svg"), report=str(outdir / "layout_report.json"),
        title=args.title, subtitle=args.subtitle, legend=args.legend,
        edge_labels=args.edge_labels, strict=True,
    )
    code = cmd_render(render_args)
    if code:
        return code
    png = outdir / f"{stem}.png"
    pdf = outdir / f"{stem}.pdf"
    export_args = argparse.Namespace(
        svg=str(outdir / f"{stem}.svg"), png=str(png), pdf=str(pdf),
        renderer=args.renderer, scale=args.scale, report=str(outdir / "export_checks.json"),
    )
    export_code = cmd_export(export_args)
    check_args = argparse.Namespace(
        ir=args.ir, svg=str(outdir / f"{stem}.svg"),
        png=str(png), pdf=str(pdf),
        png_size=args.png_size, expect_width=args.expect_width,
        expect_height=args.expect_height, strict_ir=True,
        output=str(outdir / "verification_report.json"),
        title=args.title, subtitle=args.subtitle, legend=args.legend,
        edge_labels=args.edge_labels,
    )
    check_code = cmd_check(check_args)
    if export_code:
        print("NOTE: one or more requested exports are missing; the editable SVG may still be "
              "valid, but the result must be reported as partial.", file=sys.stderr)
        return export_code if check_code == 0 else check_code
    return check_code


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="write a contract-preserving result.json")
    p_init.add_argument("--case", required=True)
    p_init.add_argument("--output", required=True)
    p_init.add_argument("--merge", action="store_true")
    p_init.set_defaults(func=cmd_init)

    def add_layout_options(target: argparse.ArgumentParser) -> None:
        target.add_argument("--title", default=None, help="figure title (default: none)")
        target.add_argument("--subtitle", default=None)
        target.add_argument("--legend", default="bottom", choices=["bottom", "right", "none"])
        target.add_argument("--edge-labels", dest="edge_labels", default="auto",
                            choices=["auto", "all", "none"])

    p_render = sub.add_parser("render", help="IR -> layered editable SVG")
    p_render.add_argument("--ir", required=True)
    p_render.add_argument("--svg", required=True)
    p_render.add_argument("--report", default=None)
    p_render.add_argument("--strict", action="store_true")
    add_layout_options(p_render)
    p_render.set_defaults(func=cmd_render)

    p_check = sub.add_parser("check", help="validate IR, SVG and measured geometry")
    p_check.add_argument("--ir", required=True)
    p_check.add_argument("--svg", required=True)
    p_check.add_argument("--png", default=None)
    p_check.add_argument("--pdf", default=None)
    p_check.add_argument("--png-size", dest="png_size", default=None, help="WIDTHxHEIGHT")
    p_check.add_argument("--expect-width", dest="expect_width", default=None)
    p_check.add_argument("--expect-height", dest="expect_height", default=None)
    p_check.add_argument("--strict-ir", dest="strict_ir", action="store_true")
    p_check.add_argument("--output", default=None)
    add_layout_options(p_check)
    p_check.set_defaults(func=cmd_check)

    p_export = sub.add_parser("export", help="real PNG/PDF from the final SVG")
    p_export.add_argument("--svg", required=True)
    p_export.add_argument("--png", default=None)
    p_export.add_argument("--pdf", default=None)
    p_export.add_argument("--renderer", default="auto")
    p_export.add_argument("--scale", type=float, default=1.0)
    p_export.add_argument("--report", default=None)
    p_export.set_defaults(func=cmd_export)

    p_all = sub.add_parser("all", help="render + export + check")
    p_all.add_argument("--ir", required=True)
    p_all.add_argument("--outdir", required=True)
    p_all.add_argument("--stem", default="pathway")
    p_all.add_argument("--renderer", default="auto")
    p_all.add_argument("--scale", type=float, default=1.0)
    p_all.add_argument("--png-size", dest="png_size", default=None)
    p_all.add_argument("--expect-width", dest="expect_width", default=None)
    p_all.add_argument("--expect-height", dest="expect_height", default=None)
    add_layout_options(p_all)
    p_all.set_defaults(func=cmd_all)
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except engine.LayoutError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    except FileNotFoundError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
