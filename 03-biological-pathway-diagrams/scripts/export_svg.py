#!/usr/bin/env python3
"""Export one final SVG to real PNG and PDF using a discovered renderer."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple


class ExportError(Exception):
    """An export failure; placeholder artifacts are never acceptable."""


BROWSER_EXECUTABLES = (
    "chromium",
    "chromium-browser",
    "google-chrome",
    "google-chrome-stable",
    "microsoft-edge",
    "msedge",
)


@dataclass(frozen=True)
class Renderer:
    kind: str
    path: str
    command_prefix: Tuple[str, ...]
    version_command: Tuple[str, ...]


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def discover_browser() -> Optional[Renderer]:
    """Find an installed Chromium-family browser; never substitute a mock."""
    for executable in BROWSER_EXECUTABLES:
        discovered = shutil.which(executable)
        if discovered:
            return Renderer(
                kind="browser",
                path=discovered,
                command_prefix=(discovered,),
                version_command=(discovered, "--version"),
            )

    if os.name == "nt":
        relative_paths = (
            ("Google", "Chrome", "Application", "chrome.exe"),
            ("Microsoft", "Edge", "Application", "msedge.exe"),
        )
        checked = set()
        for variable in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432"):
            root = os.environ.get(variable)
            if not root:
                continue
            for relative in relative_paths:
                candidate = Path(root).joinpath(*relative)
                key = str(candidate).lower()
                if key not in checked and candidate.is_file():
                    return Renderer(
                        kind="browser",
                        path=str(candidate),
                        command_prefix=(str(candidate),),
                        version_command=(str(candidate), "--version"),
                    )
                checked.add(key)
    return None


def discover_renderer() -> Renderer:
    """Discover a real executable/module without installing or synthesizing one."""
    inkscape = shutil.which("inkscape")
    if inkscape:
        return Renderer(
            kind="inkscape",
            path=inkscape,
            command_prefix=(inkscape,),
            version_command=(inkscape, "--version"),
        )
    rsvg = shutil.which("rsvg-convert")
    if rsvg:
        return Renderer(
            kind="rsvg-convert",
            path=rsvg,
            command_prefix=(rsvg,),
            version_command=(rsvg, "--version"),
        )
    try:
        cairosvg_found = importlib.util.find_spec("cairosvg") is not None
    except (ImportError, ValueError):
        cairosvg_found = False
    if cairosvg_found:
        return Renderer(
            kind="cairosvg",
            path=f"{sys.executable} (CairoSVG module)",
            command_prefix=(sys.executable, "-m", "cairosvg"),
            version_command=(
                sys.executable,
                "-c",
                "import cairosvg; print(cairosvg.__version__)",
            ),
        )
    browser = discover_browser()
    if browser is not None:
        return browser
    raise ExportError(
        "no actual Inkscape, rsvg-convert, CairoSVG, or Chromium/Chrome/Edge "
        "renderer was discovered"
    )


_SVG_LENGTH = re.compile(
    r"^([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*"
    r"(px|in|cm|mm|pt|pc)?$"
)


def svg_length_px(value: Optional[str]) -> Optional[float]:
    """Convert a positive absolute SVG length to CSS pixels."""
    if value is None:
        return None
    match = _SVG_LENGTH.fullmatch(value.strip())
    if match is None:
        return None
    number = float(match.group(1))
    unit = match.group(2) or "px"
    factors = {
        "px": 1.0,
        "in": 96.0,
        "cm": 96.0 / 2.54,
        "mm": 96.0 / 25.4,
        "pt": 96.0 / 72.0,
        "pc": 16.0,
    }
    pixels = number * factors[unit]
    return pixels if math.isfinite(pixels) and pixels > 0 else None


def browser_window_size(source: Path, dpi: int) -> Tuple[int, int]:
    """Derive a bounded screenshot viewport from the final SVG and requested DPI."""
    try:
        root = ET.fromstring(source.read_bytes())
    except (OSError, ET.ParseError, UnicodeError) as exc:
        raise ExportError(f"cannot determine browser window size from {source}: {exc}") from exc

    viewbox_size: Optional[Tuple[float, float]] = None
    viewbox = root.get("viewBox")
    if viewbox:
        try:
            values = [float(item) for item in re.split(r"[\s,]+", viewbox.strip()) if item]
            if len(values) == 4 and values[2] > 0 and values[3] > 0:
                if all(math.isfinite(item) for item in values):
                    viewbox_size = (values[2], values[3])
        except ValueError:
            pass

    width = svg_length_px(root.get("width"))
    height = svg_length_px(root.get("height"))
    if width is None and height is None and viewbox_size is not None:
        width, height = viewbox_size
    elif width is None and height is not None and viewbox_size is not None:
        width = height * viewbox_size[0] / viewbox_size[1]
    elif height is None and width is not None and viewbox_size is not None:
        height = width * viewbox_size[1] / viewbox_size[0]

    # SVG's replaced-element default is 300 by 150 CSS pixels.
    width = width if width is not None else 300.0
    height = height if height is not None else 150.0
    scale = dpi / 96.0
    dimensions = (width * scale, height * scale)
    if not all(math.isfinite(item) and item > 0 for item in dimensions):
        raise ExportError("browser window size must be finite and positive")
    if max(dimensions) > 16384:
        raise ExportError("browser window size exceeds the 16384-pixel safety limit")
    return tuple(max(1, int(round(item))) for item in dimensions)  # type: ignore[return-value]


def browser_common_arguments(renderer: Renderer) -> List[str]:
    arguments = [*renderer.command_prefix, "--headless", "--disable-gpu"]
    if sys.platform.startswith("linux"):
        arguments.append("--no-sandbox")
    return arguments


def render_command(renderer: Renderer, source: Path, output: Path, fmt: str, dpi: int) -> List[str]:
    if renderer.kind == "inkscape":
        return [
            *renderer.command_prefix,
            str(source),
            f"--export-type={fmt}",
            f"--export-filename={output}",
            f"--export-dpi={dpi}",
        ]
    if renderer.kind == "rsvg-convert":
        return [
            *renderer.command_prefix,
            "--format",
            fmt,
            "--dpi-x",
            str(dpi),
            "--dpi-y",
            str(dpi),
            "--output",
            str(output),
            str(source),
        ]
    if renderer.kind == "cairosvg":
        return [
            *renderer.command_prefix,
            str(source),
            "--format",
            fmt,
            "--dpi",
            str(dpi),
            "--output",
            str(output),
        ]
    if renderer.kind == "browser":
        uri = source.resolve().as_uri()
        command = browser_common_arguments(renderer)
        if fmt == "png":
            width, height = browser_window_size(source, dpi)
            return [
                *command,
                f"--window-size={width},{height}",
                f"--screenshot={output.resolve()}",
                uri,
            ]
        if fmt == "pdf":
            return [
                *command,
                "--no-pdf-header-footer",
                f"--print-to-pdf={output.resolve()}",
                uri,
            ]
    raise ExportError(f"unsupported renderer kind {renderer.kind!r}")


def json_bytes(value: Dict[str, Any]) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def atomic_write(path: Path, data: bytes) -> None:
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    temp_path = Path(temporary)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(str(temp_path), str(path))
    finally:
        temp_path.unlink(missing_ok=True)


def write_log(path: Path, content: str) -> str:
    atomic_write(path, content.encode("utf-8"))
    return str(path.resolve())


def run_process(command: Sequence[str], stdout_path: Path, stderr_path: Path) -> Dict[str, Any]:
    result: Dict[str, Any] = {
        "command": list(command),
        "exit_code": None,
        "stdout_file": str(stdout_path.resolve()),
        "stderr_file": str(stderr_path.resolve()),
    }
    try:
        completed = subprocess.run(
            list(command),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
            check=False,
        )
        stdout = completed.stdout
        stderr = completed.stderr
        result["exit_code"] = completed.returncode
    except subprocess.TimeoutExpired as exc:
        stdout = exc.stdout or ""
        stderr = exc.stderr or ""
        if isinstance(stdout, bytes):
            stdout = stdout.decode("utf-8", errors="replace")
        if isinstance(stderr, bytes):
            stderr = stderr.decode("utf-8", errors="replace")
        result["error"] = "process exceeded 120 second timeout"
    except OSError as exc:
        stdout = ""
        stderr = str(exc)
        result["error"] = str(exc)
    write_log(stdout_path, stdout)
    write_log(stderr_path, stderr)
    result["stdout"] = stdout
    result["stderr"] = stderr
    return result


def public_process_result(result: Dict[str, Any]) -> Dict[str, Any]:
    return {
        key: value
        for key, value in result.items()
        if key in {"command", "exit_code", "stdout_file", "stderr_file", "error"}
    }


def validate_source(source: Path) -> bytes:
    try:
        raw = source.read_bytes()
    except OSError as exc:
        raise ExportError(f"cannot read final SVG {source}: {exc}") from exc
    if not raw.strip():
        raise ExportError("final SVG is empty")
    upper = raw.upper()
    if b"<!DOCTYPE" in upper or b"<!ENTITY" in upper:
        raise ExportError("final SVG must not contain DOCTYPE or ENTITY declarations")
    try:
        root = ET.fromstring(raw)
    except (ET.ParseError, UnicodeError) as exc:
        raise ExportError(f"final SVG XML parse failed: {exc}") from exc
    if not isinstance(root.tag, str) or root.tag.rsplit("}", 1)[-1] != "svg":
        raise ExportError("input root element must be SVG")
    return raw


def check_png(path: Path, warnings: List[str], limitations: List[str]) -> Dict[str, Any]:
    try:
        from PIL import Image
    except ImportError:
        message = "Pillow unavailable: PNG verify/reopen/load and dimensions were not checked"
        warnings.append(message)
        limitations.append(message)
        return {"available": False, "verified": False, "dimensions": None}

    with Image.open(str(path)) as image:
        if image.format != "PNG":
            raise ExportError(f"renderer output {path} is not recognized as PNG")
        dimensions = list(image.size)
        image.verify()
    # verify() invalidates the image; a distinct open/load is required.
    with Image.open(str(path)) as reopened:
        reopened.load()
        if list(reopened.size) != dimensions:
            raise ExportError("PNG dimensions changed between verification and reload")
    if dimensions[0] <= 0 or dimensions[1] <= 0:
        raise ExportError("PNG dimensions must be positive")
    return {
        "available": True,
        "verified": True,
        "reopened_and_loaded": True,
        "dimensions": dimensions,
        "width": dimensions[0],
        "height": dimensions[1],
    }


def check_pdf(path: Path, warnings: List[str], limitations: List[str]) -> Dict[str, Any]:
    try:
        from pypdf import PdfReader
    except ImportError:
        message = "pypdf unavailable: PDF page count and MediaBox were not checked"
        warnings.append(message)
        limitations.append(message)
        return {"available": False, "page_count": None, "mediabox": None}

    try:
        reader = PdfReader(str(path), strict=True)
        page_count = len(reader.pages)
        if page_count != 1:
            raise ExportError(f"PDF must contain exactly one page, found {page_count}")
        page = reader.pages[0]
        box = page.mediabox
        coordinates = [float(box.left), float(box.bottom), float(box.right), float(box.top)]
        if not all(math.isfinite(number) for number in coordinates):
            raise ExportError("PDF MediaBox contains nonfinite coordinates")
        width = float(box.width)
        height = float(box.height)
        if width <= 0 or height <= 0:
            raise ExportError("PDF MediaBox must have positive width and height")
    except ExportError:
        raise
    except Exception as exc:
        raise ExportError(f"pypdf could not validate PDF: {exc}") from exc
    return {
        "available": True,
        "page_count": page_count,
        "mediabox": coordinates,
        "width": width,
        "height": height,
    }


def temporary_output(directory: Path, stem: str, fmt: str) -> Path:
    descriptor, name = tempfile.mkstemp(prefix=f".{stem}.", suffix=f".{fmt}", dir=str(directory))
    os.close(descriptor)
    return Path(name)


def install_exports(entries: Sequence[Tuple[Path, Path]]) -> None:
    """Install staged exports together, restoring prior files on failure."""
    backups: Dict[Path, Path] = {}
    installed: List[Path] = []
    try:
        for staged, destination in entries:
            if destination.exists():
                descriptor, name = tempfile.mkstemp(
                    prefix=f".{destination.name}.backup.", dir=str(destination.parent)
                )
                os.close(descriptor)
                backup = Path(name)
                os.replace(str(destination), str(backup))
                backups[destination] = backup
        for staged, destination in entries:
            os.replace(str(staged), str(destination))
            installed.append(destination)
    except Exception:
        for destination in reversed(installed):
            destination.unlink(missing_ok=True)
        for destination, backup in backups.items():
            if backup.exists():
                os.replace(str(backup), str(destination))
        raise
    finally:
        for backup in backups.values():
            backup.unlink(missing_ok=True)


def export_figure(
    source: Path,
    output: Path,
    stem: str,
    dpi: int,
    renderer: Optional[Renderer] = None,
) -> int:
    """Run export and write export_checks.json; return a process exit status."""
    warnings: List[str] = []
    limitations: List[str] = []
    attempts: List[Dict[str, Any]] = []
    report: Dict[str, Any] = {
        "schema_version": "1.0",
        "status": "failed",
        "source_svg": str(source.resolve()),
        "source_sha256": None,
        "stem": stem,
        "dpi": dpi,
        "renderer": None,
        "version": None,
        "attempts": attempts,
        "outputs": {},
        "warnings": warnings,
        "limitations": limitations,
        "errors": [],
    }
    output.mkdir(parents=True, exist_ok=True)
    staged: List[Path] = []
    try:
        raw = validate_source(source)
        report["source_sha256"] = sha256_bytes(raw)
        selected = renderer if renderer is not None else discover_renderer()
        report["renderer"] = {
            "kind": selected.kind,
            "path": selected.path,
            "command_prefix": list(selected.command_prefix),
        }
        version = run_process(
            selected.version_command,
            output / f"{stem}.renderer-version.stdout.txt",
            output / f"{stem}.renderer-version.stderr.txt",
        )
        report["version"] = public_process_result(version)
        report["version"]["value"] = version["stdout"].strip()
        if version["exit_code"] != 0:
            raise ExportError(
                f"renderer version command failed with exit code {version['exit_code']}"
            )

        staged_png = temporary_output(output, stem, "png")
        staged_pdf = temporary_output(output, stem, "pdf")
        staged.extend((staged_png, staged_pdf))
        final_png = output / f"{stem}.png"
        final_pdf = output / f"{stem}.pdf"
        for fmt, temporary in (("png", staged_png), ("pdf", staged_pdf)):
            command = render_command(selected, source.resolve(), temporary, fmt, dpi)
            attempt = run_process(
                command,
                output / f"{stem}.{fmt}.stdout.txt",
                output / f"{stem}.{fmt}.stderr.txt",
            )
            attempts.append(public_process_result(attempt))
            if attempt["exit_code"] != 0:
                raise ExportError(
                    f"{fmt.upper()} renderer failed with exit code {attempt['exit_code']}"
                )
            if not temporary.is_file() or temporary.stat().st_size == 0:
                raise ExportError(f"{fmt.upper()} renderer created no nonempty output")

        report["outputs"] = {
            "png": {
                "path": str(final_png.resolve()),
                "sha256": sha256_file(staged_png),
                "bytes": staged_png.stat().st_size,
                "checks": check_png(staged_png, warnings, limitations),
            },
            "pdf": {
                "path": str(final_pdf.resolve()),
                "sha256": sha256_file(staged_pdf),
                "bytes": staged_pdf.stat().st_size,
                "checks": check_pdf(staged_pdf, warnings, limitations),
            },
        }
        install_exports(((staged_png, final_png), (staged_pdf, final_pdf)))
        report["status"] = "success"
        atomic_write(output / "export_checks.json", json_bytes(report))
        print(f"OK: exported {final_png} and {final_pdf} from {source}")
        return 0
    except (ExportError, OSError) as exc:
        report["errors"].append(str(exc))
        report["status"] = "failed"
        # Valid exports from this invocation are committed only after both
        # formats and all available validators succeed.
        for key, artifact in list(report["outputs"].items()):
            artifact["committed"] = False
        atomic_write(output / "export_checks.json", json_bytes(report))
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    finally:
        for path in staged:
            path.unlink(missing_ok=True)


def positive_dpi(value: str) -> int:
    try:
        dpi = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("DPI must be a positive integer") from exc
    if dpi <= 0:
        raise argparse.ArgumentTypeError("DPI must be a positive integer")
    return dpi


def safe_stem(value: str) -> str:
    if (
        not value
        or value in {".", ".."}
        or "/" in value
        or "\\" in value
        or "\x00" in value
        or Path(value).name != value
    ):
        raise argparse.ArgumentTypeError("stem must be a single filename stem, not a path")
    return value


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("figure", type=Path, help="Final source SVG")
    parser.add_argument("--output", type=Path, required=True, help="Output directory")
    parser.add_argument("--stem", type=safe_stem, default="figure", help="Output filename stem")
    parser.add_argument("--dpi", type=positive_dpi, default=96, help="PNG export DPI")
    args = parser.parse_args(argv)
    try:
        return export_figure(args.figure, args.output, args.stem, args.dpi)
    except OSError as exc:
        print(f"ERROR: cannot prepare export output: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
