#!/usr/bin/env python3
"""Discover real renderers and export PPTX -> PDF -> one PNG per slide.

No renderer is bundled or installed. Resource declarations and PATH are inspected;
all commands, versions, failures, input/output hashes, and count checks are recorded.
Exit 0: complete verified export; 1: discovery/export/verification failure; 2: bad input.
"""
import argparse
import datetime
import hashlib
import importlib
import importlib.util
import json
import os
import re
import shlex
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
import xml.etree.ElementTree as ET

NS = {
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "pr": "http://schemas.openxmlformats.org/package/2006/relationships",
}
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


class RenderError(Exception):
    def __init__(self, message, attempts=None):
        super().__init__(message)
        self.attempts = attempts or []


def utc_now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z")


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def atomic_json(path, value):
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=destination.name + ".", suffix=".tmp",
                                     dir=str(destination.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(value, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, str(destination))
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def strip_yaml_scalar(value):
    value = value.strip()
    if not value or value in ("{}", "[]"):
        return None
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        return value[1:-1]
    # Inline comments are supported only when whitespace introduces them.
    value = re.split(r"\s+#", value, maxsplit=1)[0].strip()
    return value or None


def minimal_yaml_scalars(text):
    """Flatten ordinary YAML mappings/lists without pretending to parse all YAML.

    This fallback intentionally handles scalar path/command declarations only. If a
    file uses anchors, multiline values, or complex inline objects, install/declare a
    YAML parser or use JSON; unsupported values remain undiscovered and are reported.
    """
    root = {}
    stack = [(-1, root)]
    for raw in text.splitlines():
        if not raw.strip() or raw.lstrip().startswith("#") or raw.strip() == "---":
            continue
        if "\t" in raw[:len(raw) - len(raw.lstrip())]:
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        line = raw.strip()
        if line.startswith("- "):
            line = line[2:].strip()
        match = re.match(r"^([A-Za-z0-9_.-]+)\s*:\s*(.*)$", line)
        if not match:
            continue
        key, raw_value = match.groups()
        while stack and stack[-1][0] >= indent:
            stack.pop()
        parent = stack[-1][1]
        if not isinstance(parent, dict):
            continue
        value = strip_yaml_scalar(raw_value)
        if value is None:
            child = {}
            parent[key] = child
            stack.append((indent, child))
        else:
            parent[key] = value
    return root


def load_resources(path):
    if not path:
        return {}, {"path": None, "parser": "none", "limitations": []}
    resource = Path(path)
    if not resource.is_file():
        raise RenderError("declared resources file does not exist: %s" % resource)
    try:
        text = resource.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError) as exc:
        raise RenderError("cannot read resources %s: %s" % (resource, exc))
    limitations = []
    try:
        value = json.loads(text)
        parser = "json"
    except json.JSONDecodeError:
        try:
            yaml = importlib.import_module("yaml")
            value = yaml.safe_load(text)
            parser = "PyYAML"
        except (ImportError, ModuleNotFoundError):
            value = minimal_yaml_scalars(text)
            parser = "standard-library scalar YAML fallback"
            limitations.append("Complex YAML constructs require JSON or an actually importable YAML parser.")
        except Exception as exc:
            raise RenderError("cannot parse declared resources %s: %s" % (resource, exc))
    if value is None:
        value = {}
    if not isinstance(value, (dict, list)):
        raise RenderError("resources root must be a mapping or list")
    return value, {"path": str(resource.resolve()), "parser": parser, "limitations": limitations,
                   "sha256": sha256_file(resource)}


def flatten_scalars(value, trail=()):
    answer = []
    if isinstance(value, dict):
        for key in sorted(value, key=str):
            answer.extend(flatten_scalars(value[key], trail + (str(key),)))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            answer.extend(flatten_scalars(item, trail + (str(index),)))
    elif isinstance(value, (str, int, float)) and not isinstance(value, bool):
        answer.append((".".join(trail), str(value)))
    return answer


def split_command(value):
    try:
        return shlex.split(str(value), posix=(os.name != "nt"))
    except ValueError as exc:
        raise RenderError("invalid renderer command %r: %s" % (value, exc))


def executable_path(program):
    if not program:
        return None
    expanded = os.path.expandvars(os.path.expanduser(program))
    if os.path.isabs(expanded) or os.path.dirname(expanded):
        candidate = Path(expanded)
        return str(candidate.resolve()) if candidate.is_file() else None
    return shutil.which(expanded)


def classify_office(key, argv):
    joined = (key + " " + " ".join(argv)).casefold()
    if "soffice" in joined or "libreoffice" in joined:
        return "libreoffice"
    if "powerpnt" in joined or "powerpoint" in joined or re.search(r"(?:^|[.\s])office(?:$|[.\s])", joined):
        return "powerpoint"
    return None


def classify_pdf(key, argv):
    joined = (key + " " + " ".join(argv)).casefold()
    for name in ("pdftoppm", "pdftocairo", "mutool", "magick", "gswin64c", "gswin32c"):
        if name in joined:
            return "ghostscript" if name.startswith("gswin") else name
    if re.search(r"(?:^|[.\s/\\])gs(?:$|[.\s/\\])", joined):
        return "ghostscript"
    if ("pymupdf" in joined or "fitz" in joined) and any(token in key.casefold() for token in ("pdf", "render", "module")):
        return "pymupdf"
    return None


def make_tool(kind, value, origin, forced_kind=None):
    if kind == "pymupdf" or forced_kind == "pymupdf":
        return {"kind": "pymupdf", "name": "pymupdf", "argv": [], "origin": origin}
    argv = split_command(value) if isinstance(value, str) else list(value)
    if not argv:
        return None
    resolved = executable_path(argv[0])
    if not resolved:
        return None
    argv[0] = resolved
    return {"kind": forced_kind or kind, "name": Path(resolved).name,
            "argv": argv, "executable": resolved, "origin": origin}


def discover_tools(resources=None, office_override=None, pdf_override=None,
                   office_kind=None, pdf_kind=None, path_search=True):
    resources = resources or {}
    scalars = flatten_scalars(resources)
    offices, pdfs, rejected = [], [], []
    for key, value in scalars:
        for role, classifier, destination, forced in (
                ("office", classify_office, offices, office_kind),
                ("pdf", classify_pdf, pdfs, pdf_kind)):
            kind = classifier(key, [value])
            relevant = role == "office" and any(token in key.casefold() for token in ("office", "libre", "soffice", "powerpnt"))
            relevant = relevant or (role == "pdf" and any(token in key.casefold() for token in ("pdf", "render", "raster", "poppler", "mupdf", "ghostscript")))
            if not relevant:
                continue
            if not kind and not forced:
                rejected.append({"declaration": key, "value": value, "reason": "unrecognized %s renderer" % role})
                continue
            tool = make_tool(kind, value, "resources:" + key, forced)
            if tool:
                destination.append(tool)
            else:
                rejected.append({"declaration": key, "value": value, "reason": "executable not found"})
    if office_override:
        argv = split_command(office_override)
        kind = office_kind or classify_office("override", argv)
        if not kind:
            raise RenderError("--office-kind is required for an unrecognized Office override")
        tool = make_tool(kind, argv, "explicit --office", office_kind)
        if not tool:
            raise RenderError("explicit Office executable is not available: %s" % office_override)
        offices.insert(0, tool)
    if pdf_override:
        argv = split_command(pdf_override)
        kind = pdf_kind or classify_pdf("override", argv)
        if not kind:
            raise RenderError("--pdf-renderer-kind is required for an unrecognized PDF override")
        tool = make_tool(kind, argv, "explicit --pdf-renderer", pdf_kind)
        if not tool:
            raise RenderError("explicit PDF renderer is not available: %s" % pdf_override)
        pdfs.insert(0, tool)
    if path_search:
        for name in ("soffice", "libreoffice"):
            found = shutil.which(name)
            if found:
                offices.append(make_tool("libreoffice", [found], "PATH"))
        found = shutil.which("POWERPNT.EXE" if os.name == "nt" else "powerpoint")
        if found:
            offices.append(make_tool("powerpoint", [found], "PATH"))
        for name, kind in (("pdftoppm", "pdftoppm"), ("pdftocairo", "pdftocairo"),
                           ("mutool", "mutool"), ("magick", "magick"),
                           ("gswin64c", "ghostscript"), ("gswin32c", "ghostscript"), ("gs", "ghostscript")):
            found = shutil.which(name)
            if found:
                pdfs.append(make_tool(kind, [found], "PATH"))
        try:
            if importlib.util.find_spec("pymupdf") is not None:
                pdfs.append(make_tool("pymupdf", "pymupdf", "importable Python module"))
        except (ImportError, ModuleNotFoundError, ValueError):
            pass
    def unique(tools):
        answer, seen = [], set()
        for tool in tools:
            if not tool:
                continue
            identity = (tool["kind"], tool.get("executable", tool["name"]), tuple(tool["argv"]))
            if identity not in seen:
                seen.add(identity)
                answer.append(tool)
        return answer
    return {"office": unique(offices), "pdf": unique(pdfs), "rejected_declarations": rejected}


def run_logged(argv, log_path, cwd=None, timeout=300):
    log_path = Path(log_path)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    started = utc_now()
    with log_path.open("wb") as log:
        try:
            process = subprocess.run(argv, cwd=str(cwd) if cwd else None, stdout=log,
                                     stderr=subprocess.STDOUT, timeout=timeout, check=False)
            code = process.returncode
            error = None
        except (OSError, subprocess.SubprocessError) as exc:
            code = None
            error = str(exc)
            log.write(("runner error: %s\n" % exc).encode("utf-8", "replace"))
    return {"argv": [str(item) for item in argv], "cwd": str(cwd) if cwd else None,
            "started_utc": started, "ended_utc": utc_now(), "exit_code": code,
            "log_path": str(log_path.resolve()), "error": error}


def query_version(tool, log_dir):
    if tool["kind"] == "pymupdf":
        try:
            module = importlib.import_module("pymupdf")
            return getattr(module, "VersionBind", getattr(module, "__version__", "unknown")), None
        except (ImportError, ModuleNotFoundError) as exc:
            return None, "pymupdf is declared but not importable: %s" % exc
    if tool["kind"] == "powerpoint":
        # The actual export script obtains the live COM version; do not infer it from EXE metadata.
        return None, None
    flags = {"libreoffice": ["--version"], "pdftoppm": ["-v"], "pdftocairo": ["-v"],
             "mutool": ["-v"], "magick": ["-version"], "ghostscript": ["--version"]}
    argv = tool["argv"] + flags.get(tool["kind"], ["--version"])
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", tool["name"])
    attempt = run_logged(argv, Path(log_dir) / (safe + "-version.log"), timeout=60)
    text = ""
    try:
        text = Path(attempt["log_path"]).read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        pass
    version = text.splitlines()[0] if text and attempt["exit_code"] == 0 else None
    return version, attempt


def pptx_slide_count(path):
    try:
        with zipfile.ZipFile(str(path), "r") as archive:
            presentation = ET.fromstring(archive.read("ppt/presentation.xml"))
            rel_root = ET.fromstring(archive.read("ppt/_rels/presentation.xml.rels"))
            rels = {item.get("Id"): item for item in rel_root.findall("pr:Relationship", NS)}
            count = 0
            for item in presentation.findall("p:sldIdLst/p:sldId", NS):
                rid = item.get("{%s}id" % NS["r"])
                if rid not in rels or not rels[rid].get("Type", "").endswith("/slide"):
                    raise RenderError("PPTX has unresolved slide relationship %s" % rid)
                count += 1
            if count < 1:
                raise RenderError("PPTX contains no slides")
            return count
    except (OSError, zipfile.BadZipFile, KeyError, ET.ParseError) as exc:
        raise RenderError("cannot inspect PPTX slide count: %s" % exc)


def pdf_page_count(path):
    data = Path(path).read_bytes()
    if not data.lstrip()[:1024].startswith(b"%PDF-") or b"%%EOF" not in data[-4096:]:
        raise RenderError("PDF lacks a real header/trailing EOF: %s" % path)
    errors = []
    for module_name in ("pypdf", "pymupdf"):
        try:
            if importlib.util.find_spec(module_name) is None:
                continue
            module = importlib.import_module(module_name)
            if module_name == "pypdf":
                reader = module.PdfReader(str(path))
                if reader.is_encrypted:
                    raise RenderError("exported PDF is encrypted")
                return len(reader.pages), "pypdf"
            document = module.open(str(path))
            count = document.page_count
            document.close()
            return count, "pymupdf"
        except RenderError:
            raise
        except Exception as exc:
            errors.append("%s: %s" % (module_name, exc))
    marker_count = len(re.findall(rb"/Type\s*/Page(?!s)\b", data))
    if marker_count:
        return marker_count, "standard-library /Type /Page markers"
    detail = "; ".join(errors) if errors else "no compatible PDF parser and no visible /Type /Page markers"
    return None, "unavailable: " + detail


def inspect_png(path):
    with Path(path).open("rb") as handle:
        header = handle.read(24)
    if len(header) < 24 or header[:8] != PNG_SIGNATURE or header[12:16] != b"IHDR":
        raise RenderError("renderer output is not a structurally valid PNG: %s" % path)
    width, height = struct.unpack(">II", header[16:24])
    if width < 2 or height < 2:
        raise RenderError("PNG has unusable dimensions %dx%d: %s" % (width, height, path))
    return [width, height]


def rasterize_pdf(tool, pdf, preview_dir, dpi, log_dir, timeout=300):
    pdf = Path(pdf).resolve()
    preview_dir = Path(preview_dir).resolve()
    preview_dir.mkdir(parents=True, exist_ok=True)
    for old in preview_dir.glob("slide-*.png"):
        old.unlink()
    page_count, count_method = pdf_page_count(pdf)
    attempts = []
    if tool["kind"] == "pymupdf":
        started = utc_now()
        try:
            module = importlib.import_module("pymupdf")
            document = module.open(str(pdf))
            scale = dpi / 72.0
            for index, page in enumerate(document, 1):
                pixmap = page.get_pixmap(matrix=module.Matrix(scale, scale), alpha=False)
                pixmap.save(str(preview_dir / ("slide-%03d.png" % index)))
            document.close()
            attempts.append({"argv": ["python", "-c", "pymupdf rasterization"],
                             "kind": "pymupdf", "exit_code": 0, "started_utc": started, "ended_utc": utc_now()})
        except Exception as exc:
            attempts.append({"argv": ["python", "-c", "pymupdf rasterization"],
                             "kind": "pymupdf", "exit_code": None, "started_utc": started,
                             "ended_utc": utc_now(), "error": str(exc)})
            raise RenderError("PyMuPDF rasterization failed: %s" % exc, attempts)
    else:
        if tool["kind"] in ("pdftoppm", "pdftocairo"):
            prefix = preview_dir / "page"
            argv = tool["argv"] + ["-png", "-r", str(dpi), str(pdf), str(prefix)]
        elif tool["kind"] == "mutool":
            argv = tool["argv"] + ["draw", "-r", str(dpi), "-o",
                                   str(preview_dir / "slide-%03d.png"), str(pdf)]
        elif tool["kind"] == "ghostscript":
            argv = tool["argv"] + ["-dSAFER", "-dBATCH", "-dNOPAUSE", "-sDEVICE=png16m",
                                   "-r" + str(dpi), "-o", str(preview_dir / "slide-%03d.png"), str(pdf)]
        elif tool["kind"] == "magick":
            argv = tool["argv"] + ["-density", str(dpi), str(pdf), "-background", "white",
                                   "-alpha", "remove", str(preview_dir / "slide-%03d.png")]
        else:
            raise RenderError("unsupported PDF renderer kind: %s" % tool["kind"])
        attempt = run_logged(argv, Path(log_dir) / "pdf-to-png.log", timeout=timeout)
        attempts.append(attempt)
        if attempt["exit_code"] != 0:
            raise RenderError("PDF renderer exited nonzero; see %s" % attempt["log_path"], attempts)
        if tool["kind"] in ("pdftoppm", "pdftocairo"):
            generated = []
            for path in preview_dir.glob("page-*.png"):
                match = re.search(r"-(\d+)\.png$", path.name)
                if match:
                    generated.append((int(match.group(1)), path))
            for number, path in sorted(generated):
                target = preview_dir / ("slide-%03d.png" % number)
                os.replace(str(path), str(target))
    images = sorted(preview_dir.glob("slide-*.png"))
    warnings = []
    if page_count is not None and len(images) != page_count:
        raise RenderError("PNG count %d differs from verified PDF page count %d" % (len(images), page_count), attempts)
    if page_count is None:
        if not images:
            raise RenderError("PDF renderer produced no PNG pages while the PDF page count is unknown", attempts)
        warnings.append("PDF page count is unavailable (%s); contiguous rendered PNG count is used only as a cross-check." % count_method)
    expected_names = ["slide-%03d.png" % index for index in range(1, len(images) + 1)]
    if [path.name for path in images] != expected_names:
        raise RenderError("PNG names are not contiguous canonical slide numbers")
    records = []
    for path in images:
        records.append({"path": str(path), "sha256": sha256_file(path), "bytes": path.stat().st_size,
                        "dimensions": inspect_png(path)})
    return {"page_count": page_count, "page_count_method": count_method,
            "rendered_page_count": len(records), "page_count_verified": page_count is not None,
            "png_count": len(records), "images": records, "attempts": attempts, "warnings": warnings}


def powerpoint_script(work_dir):
    script = Path(work_dir) / "powerpoint_export.ps1"
    script.write_text(r"""$ErrorActionPreference = 'Stop'
$inputPath = $args[0]
$outputPath = $args[1]
$application = $null
$presentation = $null
try {
  $application = New-Object -ComObject PowerPoint.Application
  Write-Output ("POWERPOINT_VERSION=" + $application.Version)
  $presentation = $application.Presentations.Open($inputPath, $true, $false, $false)
  $presentation.SaveAs($outputPath, 32)
  $presentation.Close()
  $presentation = $null
  $application.Quit()
  $application = $null
} finally {
  if ($presentation -ne $null) { $presentation.Close() }
  if ($application -ne $null) { $application.Quit() }
}
""", encoding="utf-8")
    return script


def export_pdf(tool, pptx, pdf, work_dir, log_dir, timeout=300):
    pptx, pdf = Path(pptx).resolve(), Path(pdf).resolve()
    work_dir, log_dir = Path(work_dir), Path(log_dir)
    if pdf.exists():
        pdf.unlink()
    pdf.parent.mkdir(parents=True, exist_ok=True)
    attempts = []
    version = None
    version_attempt = None
    if tool["kind"] == "libreoffice":
        version, version_attempt = query_version(tool, log_dir)
        if version_attempt:
            attempts.append({"purpose": "version_query", **version_attempt})
        if not version:
            raise RenderError("LibreOffice version could not be queried; export was not attempted", attempts)
        out_dir = work_dir / "libreoffice-output"
        profile = work_dir / "libreoffice-profile"
        out_dir.mkdir(parents=True, exist_ok=True)
        profile.mkdir(parents=True, exist_ok=True)
        profile_uri = profile.resolve().as_uri()
        argv = tool["argv"] + ["--headless", "-env:UserInstallation=" + profile_uri,
                               "--convert-to", "pdf", "--outdir", str(out_dir), str(pptx)]
        attempt = run_logged(argv, log_dir / "pptx-to-pdf.log", timeout=timeout)
        attempts.append(attempt)
        generated = out_dir / (pptx.stem + ".pdf")
        if attempt["exit_code"] != 0 or not generated.is_file():
            raise RenderError("LibreOffice did not produce a PDF (exit %r): %s" %
                              (attempt["exit_code"], attempt["log_path"]), attempts)
        os.replace(str(generated), str(pdf))
    elif tool["kind"] == "powerpoint":
        shell = shutil.which("pwsh") or shutil.which("powershell")
        if not shell:
            raise RenderError("PowerPoint was found but no PowerShell host is available for COM export")
        script = powerpoint_script(work_dir)
        argv = [shell, "-NoProfile", "-NonInteractive", "-File", str(script), str(pptx), str(pdf)]
        attempt = run_logged(argv, log_dir / "pptx-to-pdf.log", timeout=timeout)
        attempts.append(attempt)
        try:
            log_text = Path(attempt["log_path"]).read_text(encoding="utf-8", errors="replace")
            match = re.search(r"POWERPOINT_VERSION=([^\r\n]+)", log_text)
            version = match.group(1).strip() if match else None
        except OSError:
            pass
        if attempt["exit_code"] != 0 or not pdf.is_file():
            raise RenderError("PowerPoint COM export failed (exit %r): %s" %
                              (attempt["exit_code"], attempt["log_path"]), attempts)
    else:
        raise RenderError("unsupported Office renderer kind: %s" % tool["kind"])
    if not version:
        raise RenderError("renderer version could not be queried; export is not recorded as verified", attempts)
    count, method = pdf_page_count(pdf)
    return {"path": str(pdf), "sha256": sha256_file(pdf), "bytes": pdf.stat().st_size,
            "page_count": count, "page_count_method": method, "page_count_verified": count is not None,
            "renderer_version": version, "attempts": attempts}


def discard_stale_render_outputs(pdf, preview_dir):
    pdf_path = Path(pdf)
    if pdf_path.exists():
        pdf_path.unlink()
    preview_path = Path(preview_dir)
    if preview_path.is_dir():
        for stale in preview_path.glob("slide-*.png"):
            stale.unlink()


def render(pptx, resources_path, pdf, preview_dir, record_path, dpi=150,
           office_override=None, pdf_override=None, office_kind=None, pdf_kind=None,
           timeout=300):
    pptx = Path(pptx).resolve()
    if not pptx.is_file():
        raise RenderError("input PPTX does not exist: %s" % pptx)
    expected_slides = pptx_slide_count(pptx)
    pdf_target = Path(pdf).resolve()
    preview_target = Path(preview_dir).resolve()
    record_target = Path(record_path).resolve()
    if record_target in (pptx, pdf_target):
        raise RenderError("export record must differ from input PPTX and output PDF")
    if pdf_target == pptx:
        raise RenderError("PDF destination must differ from input PPTX")
    discard_stale_render_outputs(pdf_target, preview_target)
    resources, resource_meta = load_resources(resources_path)
    discovery = discover_tools(resources, office_override, pdf_override, office_kind, pdf_kind)
    record = {
        "schema_version": "1.0", "status": "failed", "started_utc": utc_now(),
        "input_pptx": {"path": str(pptx), "sha256": sha256_file(pptx), "slide_count": expected_slides},
        "requested_pdf": str(Path(pdf).resolve()), "requested_preview_dir": str(Path(preview_dir).resolve()),
        "resources": resource_meta, "discovery": discovery, "attempts": [], "warnings": [],
        "limitations": ["One renderer does not establish cross-machine fidelity.",
                        "Structural PNG/PDF checks do not replace page-level visual inspection."]
    }
    log_dir = Path(record_path).resolve().parent / "render_logs"
    try:
        if not discovery["office"]:
            raise RenderError("no usable Office/LibreOffice exporter discovered in resources or PATH")
        if not discovery["pdf"]:
            raise RenderError("no usable PDF-to-PNG renderer discovered in resources or PATH")
        with tempfile.TemporaryDirectory(prefix="pptx-render-") as temporary:
            office = discovery["office"][0]
            raster = discovery["pdf"][0]
            record["selected_renderers"] = {"office": office, "pdf": raster}
            exported = export_pdf(office, pptx, pdf, temporary, log_dir, timeout)
            record["attempts"].extend(exported.pop("attempts"))
            record["pdf"] = exported
            if exported["page_count"] is not None and exported["page_count"] != expected_slides:
                raise RenderError("PDF page count %d differs from PPTX slide count %d" %
                                  (exported["page_count"], expected_slides))
            if exported["page_count"] is None:
                record["warnings"].append("PDF page count could not be parsed; export remains subject to rendered PNG/PPTX count cross-check and visual review.")
            raster["version"], version_attempt = query_version(raster, log_dir)
            if version_attempt:
                record["attempts"].append({"purpose": "version_query", **version_attempt})
            if not raster["version"]:
                raise RenderError("PDF renderer version could not be queried")
            images = rasterize_pdf(raster, pdf, preview_dir, dpi, log_dir, timeout)
            record["attempts"].extend(images.pop("attempts"))
            record["warnings"].extend(images.pop("warnings", []))
            record["previews"] = images
            if images["png_count"] != expected_slides:
                raise RenderError("PNG count %d differs from PPTX slide count %d" %
                                  (images["png_count"], expected_slides))
        record["status"] = "complete"
        record["ended_utc"] = utc_now()
        atomic_json(record_path, record)
        return record
    except Exception as exc:
        record["attempts"].extend(getattr(exc, "attempts", []))
        pdf_path = Path(pdf)
        if pdf_path.is_file() and "pdf" not in record:
            try:
                partial_count, partial_method = pdf_page_count(pdf_path)
                record["pdf"] = {"path": str(pdf_path.resolve()), "sha256": sha256_file(pdf_path),
                                 "bytes": pdf_path.stat().st_size, "page_count": partial_count,
                                 "page_count_method": partial_method,
                                 "verification": "real output exists, but pipeline failed; not accepted as complete"}
            except Exception as pdf_exc:
                record["pdf_inspection_error"] = str(pdf_exc)
        record["status"] = "failed"
        record["error"] = str(exc)
        record["ended_utc"] = utc_now()
        record["missing_artifacts"] = []
        if not Path(pdf).is_file():
            record["missing_artifacts"].append(str(Path(pdf).resolve()))
        expected_images = [Path(preview_dir) / ("slide-%03d.png" % index)
                           for index in range(1, expected_slides + 1)]
        record["missing_artifacts"].extend(str(path.resolve()) for path in expected_images if not path.is_file())
        atomic_json(record_path, record)
        if isinstance(exc, RenderError):
            raise
        raise RenderError("render pipeline failed: %s" % exc)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pptx", required=True)
    parser.add_argument("--resources", help="actual environment/resources.yaml or JSON")
    parser.add_argument("--pdf", required=True)
    parser.add_argument("--preview-dir", required=True)
    parser.add_argument("--record", required=True, help="export_record.json")
    parser.add_argument("--dpi", type=int, default=150)
    parser.add_argument("--timeout", type=int, default=300)
    parser.add_argument("--office", help="explicit executable/command override; still verified")
    parser.add_argument("--office-kind", choices=("libreoffice", "powerpoint"))
    parser.add_argument("--pdf-renderer", help="explicit executable/command override; still verified")
    parser.add_argument("--pdf-renderer-kind",
                        choices=("pdftoppm", "pdftocairo", "mutool", "ghostscript", "magick", "pymupdf"))
    args = parser.parse_args(argv)
    if not (72 <= args.dpi <= 600) or args.timeout < 1:
        parser.error("--dpi must be 72..600 and --timeout positive")
    record_target = Path(args.record).resolve()
    if record_target in (Path(args.pptx).resolve(), Path(args.pdf).resolve()):
        print("render_deck: ERROR: export record must differ from input PPTX and output PDF", file=sys.stderr)
        return 1
    record_hash_before = sha256_file(args.record) if Path(args.record).is_file() else None
    try:
        record = render(args.pptx, args.resources, args.pdf, args.preview_dir, args.record,
                        args.dpi, args.office, args.pdf_renderer, args.office_kind,
                        args.pdf_renderer_kind, args.timeout)
        print(json.dumps({"status": record["status"], "pdf": record["pdf"],
                          "png_count": record["previews"]["png_count"], "record": str(Path(args.record).resolve())},
                         ensure_ascii=True, indent=2))
        return 0
    except (RenderError, OSError, ValueError) as exc:
        # Even discovery/setup failures replace stale success records with an honest
        # failure tied to the requested input. Preserve richer internal failure records.
        destination = Path(args.record)
        keep = False
        if destination.is_file():
            try:
                existing = json.loads(destination.read_text(encoding="utf-8-sig"))
                keep = (sha256_file(destination) != record_hash_before and
                        existing.get("status") == "failed" and
                        existing.get("input_pptx", {}).get("path") == str(Path(args.pptx).resolve()) and
                        existing.get("error") == str(exc) and "discovery" in existing)
            except (OSError, UnicodeError, json.JSONDecodeError):
                keep = False
        cleanup_error = None
        error_message = str(exc)
        if not keep:
            # Early setup failures never reached render()'s stale-output cleanup.
            try:
                discard_stale_render_outputs(args.pdf, args.preview_dir)
            except OSError as cleanup_exc:
                cleanup_error = str(cleanup_exc)
            error_message += ("; stale-output cleanup failed: " + cleanup_error) if cleanup_error else ""
        if not keep:
            input_record = {"path": str(Path(args.pptx).resolve())}
            if Path(args.pptx).is_file():
                input_record["sha256"] = sha256_file(args.pptx)
            missing = []
            if not Path(args.pdf).is_file():
                missing.append(str(Path(args.pdf).resolve()))
            preview_path = Path(args.preview_dir)
            if not preview_path.is_dir() or not list(preview_path.glob("slide-*.png")):
                missing.append(str((preview_path / "slide-*.png").resolve()))
            atomic_json(destination, {"schema_version": "1.0", "status": "failed",
                                      "started_utc": utc_now(), "ended_utc": utc_now(),
                                      "input_pptx": input_record, "error": error_message,
                                      "requested_pdf": str(Path(args.pdf).resolve()),
                                      "requested_preview_dir": str(Path(args.preview_dir).resolve()),
                                      "missing_artifacts": missing,
                                      "stale_output_cleanup_error": cleanup_error,
                                      "limitations": ["No export/render success is claimed."]})
        print("render_deck: ERROR: %s" % str(exc).encode("ascii", "backslashreplace").decode("ascii"), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
