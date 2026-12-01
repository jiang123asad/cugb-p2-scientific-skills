#!/usr/bin/env python3
"""Render a line, scatter, or bar chart from explicitly mapped CSV columns.

The source CSV is the only source of plotted values.  The JSON specification maps
columns and labels; labels are never parsed as data.  Optional error values are
source-provided, symmetric y errors and are never estimated by this program.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.metadata
import json
import math
import os
import platform
import shutil
import sys
import tempfile
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple


SCHEMA_VERSION = "1.0"
FIXED_HASH_SALT = "source-data-chart-v1"
FIXED_PDF_DATE = datetime(2000, 1, 1, tzinfo=timezone.utc)
ARTIFACT_NAMES = (
    "chart.svg",
    "chart.png",
    "chart.pdf",
    "chart_source_map.json",
    "chart_build.json",
)
COLORS = ("#2563eb", "#dc2626", "#059669", "#7c3aed", "#d97706", "#0891b2")
REQUIRED_SPEC_FIELDS = (
    "kind", "x", "y", "title", "x_label", "y_label", "source_locator"
)


class ChartError(Exception):
    """An input, source-data, or generated-artifact validation error."""


class DependencyError(Exception):
    """A required rendering dependency is unavailable or unusable."""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def write_json(path: Path, value: Any) -> None:
    text = json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
    path.write_text(text + "\n", encoding="utf-8", newline="\n")


def nonempty_string(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def finite_number(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def load_spec(path: Path) -> Dict[str, Any]:
    def reject_constant(value: str) -> None:
        raise ValueError("non-finite JSON number %s is not allowed" % value)

    with path.open("r", encoding="utf-8-sig") as handle:
        spec = json.load(handle, parse_constant=reject_constant)
    if not isinstance(spec, dict):
        raise ChartError("spec root must be a JSON object")
    for field in REQUIRED_SPEC_FIELDS:
        if field not in spec:
            raise ChartError("spec is missing required field %r" % field)
        if not nonempty_string(spec[field]):
            raise ChartError("spec.%s must be a nonempty string" % field)
    if spec["kind"] not in ("line", "scatter", "bar"):
        raise ChartError("spec.kind must be line, scatter, or bar")

    for field in ("group", "error"):
        if field in spec and spec[field] is not None and not nonempty_string(spec[field]):
            raise ChartError("spec.%s must be a nonempty column name when present" % field)
    if "error_label" in spec and not nonempty_string(spec["error_label"]):
        raise ChartError("spec.error_label must be a nonempty string when present")
    if "missing" in spec and spec["missing"] != "skip":
        raise ChartError("spec.missing, when present, must be exactly 'skip'")
    if "synthetic" in spec and not isinstance(spec["synthetic"], bool):
        raise ChartError("spec.synthetic must be boolean when present")

    limits = spec.get("y_limits")
    if limits is not None:
        if (
            not isinstance(limits, list)
            or len(limits) != 2
            or not all(finite_number(value) for value in limits)
            or not limits[0] < limits[1]
        ):
            raise ChartError("spec.y_limits must be two increasing finite numbers")
        if spec["kind"] == "bar" and not (limits[0] <= 0 <= limits[1]):
            raise ChartError("bar y_limits must include the zero baseline")
    for field in ("x_unit", "y_unit", "error_unit"):
        if field in spec and spec[field] is not None and not nonempty_string(spec[field]):
            raise ChartError("spec.%s must be nonempty or null when present" % field)
    return spec


def raw_cell(row: List[str], index: int) -> Optional[str]:
    return row[index] if index < len(row) else None


def is_missing(value: Optional[str]) -> bool:
    return value is None or value.strip() == ""


def parse_finite(raw: Optional[str], field: str, row_number: int) -> float:
    # Missing cells are handled before this function.  NaN/inf are not missing.
    assert raw is not None
    try:
        value = float(raw.strip())
    except ValueError:
        raise ChartError(
            "source row %d: %s cell %r is not numeric" % (row_number, field, raw)
        )
    if not math.isfinite(value):
        raise ChartError(
            "source row %d: %s cell %r is non-finite" % (row_number, field, raw)
        )
    return value


def read_source(
    source_path: Path, spec: Dict[str, Any]
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    source_sha256 = sha256_file(source_path)
    columns = {"x": spec["x"], "y": spec["y"]}
    for field in ("group", "error"):
        if spec.get(field) is not None:
            columns[field] = spec[field]

    records: List[Dict[str, Any]] = []
    seen_x: Dict[Tuple[str, Any], int] = {}
    missing_enabled = spec.get("missing") == "skip"
    limits = spec.get("y_limits")
    units = {
        "x": spec.get("x_unit"),
        "y": spec.get("y_unit"),
        "error": spec.get("error_unit") if "error" in columns else None,
    }

    with source_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle)
        try:
            header = next(reader)
        except StopIteration:
            raise ChartError("source CSV is empty")
        if not header or any(not name.strip() for name in header):
            raise ChartError("source CSV header contains an empty column name")
        if len(set(header)) != len(header):
            raise ChartError("source CSV header contains duplicate column names")
        indices = {name: index for index, name in enumerate(header)}
        for semantic_name, column_name in columns.items():
            if column_name not in indices:
                raise ChartError(
                    "source CSV lacks explicitly mapped %s column %r"
                    % (semantic_name, column_name)
                )

        for row in reader:
            row_number = reader.line_num
            if len(row) > len(header):
                raise ChartError(
                    "source row %d has %d cells; header has %d"
                    % (row_number, len(row), len(header))
                )
            raw = {
                semantic_name: raw_cell(row, indices[column_name])
                for semantic_name, column_name in columns.items()
            }
            missing_fields = [
                field for field in ("x", "y", "group", "error")
                if field in raw and is_missing(raw[field])
            ]
            base_record = {
                "row_number": row_number,
                "source_row": row_number,
                "source_locator": "%s; CSV row %d" % (spec["source_locator"], row_number),
                "raw_cells": raw,
                "units": dict(units),
            }
            if missing_fields:
                if not missing_enabled:
                    raise ChartError(
                        "source row %d has missing required cell(s): %s; "
                        "set missing='skip' only to skip such rows explicitly"
                        % (row_number, ", ".join(missing_fields))
                    )
                base_record.update({
                    "status": "skipped",
                    "skip_reason": "missing required cell(s): " + ", ".join(missing_fields),
                    "parsed_values": {"x": None, "y": None, "group": None, "error": None},
                    "group": None,
                    "error": None,
                })
                records.append(base_record)
                continue

            if spec["kind"] == "bar":
                x_value: Any = raw["x"].strip()
            else:
                x_value = parse_finite(raw["x"], "x", row_number)
            y_value = parse_finite(raw["y"], "y", row_number)
            group_value = raw["group"].strip() if "group" in raw else None
            error_value = (
                parse_finite(raw["error"], "error", row_number)
                if "error" in raw else None
            )
            if error_value is not None and error_value < 0:
                raise ChartError(
                    "source row %d: symmetric error must be nonnegative" % row_number
                )
            if limits is not None:
                lower = y_value - (error_value or 0.0)
                upper = y_value + (error_value or 0.0)
                if y_value < limits[0] or y_value > limits[1]:
                    raise ChartError(
                        "source row %d: y value %r is outside y_limits %r"
                        % (row_number, y_value, limits)
                    )
                if lower < limits[0] or upper > limits[1]:
                    raise ChartError(
                        "source row %d: symmetric error interval [%r, %r] is outside y_limits %r"
                        % (row_number, lower, upper, limits)
                    )

            # Replicates/duplicate categories are not silently averaged or overwritten.
            duplicate_key = (group_value if group_value is not None else "", x_value)
            if duplicate_key in seen_x:
                raise ChartError(
                    "source row %d duplicates x %r for group %r (first source row %d)"
                    % (row_number, x_value, group_value, seen_x[duplicate_key])
                )
            seen_x[duplicate_key] = row_number
            parsed = {
                "x": x_value,
                "y": y_value,
                "group": group_value,
                "error": error_value,
            }
            base_record.update({
                "status": "included",
                "parsed_values": parsed,
                "group": group_value,
                "error": error_value,
            })
            records.append(base_record)

    included = [record for record in records if record["status"] == "included"]
    if not included:
        raise ChartError("source CSV has no plottable rows")
    source_info = {
        "path": str(source_path.resolve()),
        "sha256": source_sha256,
        "encoding": "UTF-8 (optional BOM)",
        "header_row": 1,
        "columns": columns,
        "units": units,
        "source_locator": spec["source_locator"],
    }
    return records, source_info


def included_records(records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [record for record in records if record["status"] == "included"]


def group_order(records: List[Dict[str, Any]]) -> List[Optional[str]]:
    result: List[Optional[str]] = []
    seen = set()
    for record in records:
        group = record["parsed_values"]["group"]
        marker = ("null", "") if group is None else ("string", group)
        if marker not in seen:
            seen.add(marker)
            result.append(group)
    return result


def build_series(
    records: List[Dict[str, Any]], spec: Dict[str, Any]
) -> Tuple[List[Dict[str, Any]], List[str]]:
    groups = group_order(records)
    series: List[Dict[str, Any]] = []
    categories: List[str] = []
    seen_categories = set()
    for record in records:
        x_value = record["parsed_values"]["x"]
        if spec["kind"] == "bar" and x_value not in seen_categories:
            seen_categories.add(x_value)
            categories.append(x_value)
    for group in groups:
        members = [
            record for record in records
            if record["parsed_values"]["group"] == group
        ]
        if spec["kind"] == "line":
            members.sort(key=lambda record: record["parsed_values"]["x"])
        series.append({
            "group": group,
            "row_numbers": [record["row_number"] for record in members],
            "records": members,
        })
    return series, categories


def render_chart(
    plt: Any,
    Line2D: Any,
    output_dir: Path,
    records: List[Dict[str, Any]],
    spec: Dict[str, Any],
) -> Dict[str, Any]:
    included = included_records(records)
    series, categories = build_series(included, spec)
    fig = plt.figure(figsize=(8.0, 5.0), dpi=160, constrained_layout=True)
    try:
        ax = fig.add_subplot(1, 1, 1)
        has_error = spec.get("error") is not None
        error_label = spec.get("error_label", "Source-provided symmetric error")

        if spec["kind"] == "bar":
            count = max(1, len(series))
            width = 0.8 / count
            for group_index, group_series in enumerate(series):
                positions: List[float] = []
                heights: List[float] = []
                errors: List[float] = []
                for record in group_series["records"]:
                    parsed = record["parsed_values"]
                    positions.append(categories.index(parsed["x"]) + (group_index - (count - 1) / 2) * width)
                    heights.append(parsed["y"])
                    if has_error:
                        errors.append(parsed["error"])
                ax.bar(
                    positions,
                    heights,
                    width=width,
                    yerr=errors if has_error else None,
                    label=group_series["group"] if spec.get("group") else None,
                    color=COLORS[group_index % len(COLORS)],
                    error_kw={"capsize": 3, "elinewidth": 1.0},
                )
            ax.set_xticks(list(range(len(categories))))
            ax.set_xticklabels(categories)
            ax.axhline(0, color="#444444", linewidth=0.8, zorder=0)
            if spec.get("y_limits") is not None:
                ax.set_ylim(spec["y_limits"])
            else:
                bottom, top = ax.get_ylim()
                ax.set_ylim(min(0.0, bottom), max(0.0, top))
        else:
            for group_index, group_series in enumerate(series):
                xs = [record["parsed_values"]["x"] for record in group_series["records"]]
                ys = [record["parsed_values"]["y"] for record in group_series["records"]]
                errors = (
                    [record["parsed_values"]["error"] for record in group_series["records"]]
                    if has_error else None
                )
                common = {
                    "x": xs,
                    "y": ys,
                    "yerr": errors,
                    "label": group_series["group"] if spec.get("group") else None,
                    "color": COLORS[group_index % len(COLORS)],
                    "capsize": 3,
                    "elinewidth": 1.0,
                }
                if spec["kind"] == "line":
                    ax.errorbar(fmt="-o", linewidth=1.5, markersize=4, **common)
                else:
                    ax.errorbar(fmt="o", linestyle="none", markersize=5, **common)
            if spec.get("y_limits") is not None:
                ax.set_ylim(spec["y_limits"])

        ax.set_title(spec["title"])
        ax.set_xlabel(spec["x_label"])
        ax.set_ylabel(spec["y_label"])
        ax.grid(True, axis="y", color="#dddddd", linewidth=0.6, alpha=0.8)
        ax.set_axisbelow(True)
        handles, labels = ax.get_legend_handles_labels()
        if has_error:
            handles.append(Line2D([0], [0], color="#444444", marker="|", linestyle="none"))
            labels.append(error_label)
        if any(label and not label.startswith("_") for label in labels):
            ax.legend(handles, labels, frameon=False)

        common_metadata = {
            "Title": spec["title"],
            "Creator": "scripts/chart_tool.py (source-data chart)",
        }
        provenance = "Chart rendered only from explicitly mapped source CSV cells."
        fig.savefig(
            output_dir / "chart.svg",
            format="svg",
            metadata={"Date": None, "Description": provenance, **common_metadata},
        )
        fig.savefig(
            output_dir / "chart.png",
            format="png",
            dpi=160,
            metadata={"Software": "Matplotlib via scripts/chart_tool.py"},
        )
        fig.savefig(
            output_dir / "chart.pdf",
            format="pdf",
            metadata={
                **common_metadata,
                "Subject": provenance,
                "CreationDate": FIXED_PDF_DATE,
                "ModDate": FIXED_PDF_DATE,
            },
        )
    finally:
        plt.close(fig)

    public_series = [
        {"group": item["group"], "row_numbers": item["row_numbers"]}
        for item in series
    ]
    return {
        "kind": spec["kind"],
        "series": public_series,
        "bar_categories": categories if spec["kind"] == "bar" else None,
        "bar_category_order": "first appearance among included source rows" if spec["kind"] == "bar" else None,
        "line_x_order": "numeric ascending within each group" if spec["kind"] == "line" else None,
        "bar_y_axis_includes_zero": True if spec["kind"] == "bar" else None,
        "error_semantics": "source-provided symmetric y error; never inferred" if has_error else None,
    }


def check_svg(path: Path) -> Dict[str, Any]:
    try:
        root = ET.parse(path).getroot()
    except (ET.ParseError, OSError) as exc:
        raise ChartError("generated SVG is not readable XML: %s" % exc)
    text_nodes = [node for node in root.iter() if node.tag.rsplit("}", 1)[-1] == "text"]
    if not text_nodes:
        raise ChartError("generated SVG contains no editable text elements")
    return {"status": "passed", "editable_text_elements": len(text_nodes), "svg_fonttype": "none"}


def distribution_version(distribution: str) -> Optional[str]:
    try:
        return importlib.metadata.version(distribution)
    except importlib.metadata.PackageNotFoundError:
        return None


def check_png(path: Path, warnings: List[str]) -> Tuple[Dict[str, Any], Optional[str]]:
    try:
        from PIL import Image
    except ImportError:
        message = "Pillow unavailable; PNG verify/reopen/load check was not run."
        warnings.append(message)
        return {"status": "unavailable", "warning": message}, None
    version = getattr(Image, "__version__", None) or distribution_version("Pillow")
    try:
        with Image.open(str(path)) as image:
            image.verify()
        with Image.open(str(path)) as image:
            image.load()
            size = list(image.size)
            mode = image.mode
            image_format = image.format
    except Exception as exc:
        raise ChartError("generated PNG failed Pillow verification/reopen/load: %s" % exc)
    return {
        "status": "passed",
        "verify_then_reopen_load": True,
        "size_pixels": size,
        "mode": mode,
        "format": image_format,
    }, version


def check_pdf(path: Path, warnings: List[str]) -> Tuple[Dict[str, Any], Optional[str]]:
    try:
        import pypdf
        from pypdf import PdfReader
    except ImportError:
        message = "pypdf unavailable; PDF page-count/MediaBox check was not run."
        warnings.append(message)
        return {"status": "unavailable", "warning": message}, None
    version = getattr(pypdf, "__version__", None) or distribution_version("pypdf")
    try:
        reader = PdfReader(str(path))
        page_count = len(reader.pages)
        if page_count != 1:
            raise ChartError("generated PDF must contain exactly one page; found %d" % page_count)
        media_box = [float(value) for value in reader.pages[0].mediabox]
        metadata = {
            str(key): str(value)
            for key, value in (reader.metadata or {}).items()
        }
    except ChartError:
        raise
    except Exception as exc:
        raise ChartError("generated PDF failed pypdf validation: %s" % exc)
    return {
        "status": "passed",
        "page_count": page_count,
        "MediaBox": media_box,
        "metadata": metadata,
    }, version


def configure_matplotlib() -> Tuple[Any, Any, Any]:
    try:
        import matplotlib
        matplotlib.use("Agg", force=True)
        # Fixed process inputs prevent date/hash-dependent SVG and PDF output.
        os.environ["SOURCE_DATE_EPOCH"] = "946684800"
        matplotlib.rcParams.update({
            "svg.hashsalt": FIXED_HASH_SALT,
            "svg.fonttype": "none",
            "pdf.fonttype": 42,
            "ps.fonttype": 42,
            "font.family": "DejaVu Sans",
            "path.simplify": False,
        })
        import matplotlib.pyplot as plt
        from matplotlib.lines import Line2D
    except (ImportError, ModuleNotFoundError) as exc:
        raise DependencyError("Matplotlib is required and could not be imported: %s" % exc)
    except Exception as exc:
        raise DependencyError("Matplotlib backend initialization failed: %s" % exc)
    return matplotlib, plt, Line2D


def ensure_output_available(output: Path) -> None:
    if output.exists():
        if not output.is_dir():
            raise ChartError("--output exists and is not a directory: %s" % output)
        if any(output.iterdir()):
            raise ChartError("--output directory must be empty: %s" % output)


def commit_outputs(staging: Path, output: Path) -> None:
    if output.exists():
        for name in ARTIFACT_NAMES:
            os.replace(str(staging / name), str(output / name))
    else:
        os.replace(str(staging), str(output))


def run(spec_path: Path, source_path: Path, output: Path) -> None:
    spec = load_spec(spec_path)
    records, source_info = read_source(source_path, spec)
    ensure_output_available(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".%s.tmp-" % output.name, dir=str(output.parent)))
    try:
        matplotlib, plt, Line2D = configure_matplotlib()
        plot_info = render_chart(plt, Line2D, staging, records, spec)
        included_count = len(included_records(records))
        source_map = {
            "schema_version": SCHEMA_VERSION,
            "synthetic": spec.get("synthetic", False),
            "source_sha256": source_info["sha256"],
            "source": source_info,
            "spec": spec,
            "records": records,
            "included_count": included_count,
            "skipped_count": len(records) - included_count,
            "plot": plot_info,
        }
        write_json(staging / "chart_source_map.json", source_map)

        warnings: List[str] = []
        svg_check = check_svg(staging / "chart.svg")
        png_check, pillow_version = check_png(staging / "chart.png", warnings)
        pdf_check, pypdf_version = check_pdf(staging / "chart.pdf", warnings)
        files = {}
        for name in ARTIFACT_NAMES[:-1]:
            artifact = staging / name
            files[name] = {"sha256": sha256_file(artifact), "size_bytes": artifact.stat().st_size}
        build = {
            "schema_version": SCHEMA_VERSION,
            "status": "success",
            "synthetic": spec.get("synthetic", False),
            "tool": "scripts/chart_tool.py",
            "versions": {
                "python": platform.python_version(),
                "matplotlib": matplotlib.__version__,
                "matplotlib_backend": str(matplotlib.get_backend()),
                "Pillow": pillow_version,
                "pypdf": pypdf_version,
            },
            "determinism": {
                "svg_hashsalt": FIXED_HASH_SALT,
                "svg_fonttype": "none",
                "source_date_epoch": "946684800",
                "pdf_creation_date": "2000-01-01T00:00:00+00:00",
                "pdf_modification_date": "2000-01-01T00:00:00+00:00",
            },
            "inputs": {
                "spec": {"path": str(spec_path.resolve()), "sha256": sha256_file(spec_path)},
                "source": {"path": str(source_path.resolve()), "sha256": source_info["sha256"]},
            },
            "rows": {
                "source_records": len(records),
                "included": included_count,
                "skipped": len(records) - included_count,
                "missing_policy": spec.get("missing", "error"),
            },
            "checks": {"svg": svg_check, "png": png_check, "pdf": pdf_check},
            "warnings": warnings,
            "limitations": list(warnings),
            "files": files,
            "hash_scope": "SHA-256 covers chart.svg, chart.png, chart.pdf, and chart_source_map.json; chart_build.json excludes itself.",
        }
        write_json(staging / "chart_build.json", build)
        for name in ARTIFACT_NAMES:
            path = staging / name
            if not path.is_file() or path.stat().st_size == 0:
                raise ChartError("required artifact was not created or is empty: %s" % name)
        commit_outputs(staging, output)
    finally:
        if staging.exists():
            shutil.rmtree(str(staging))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("spec", type=Path, help="Explicit chart mapping specification JSON")
    parser.add_argument("--source", type=Path, required=True, help="Source table CSV")
    parser.add_argument("--output", type=Path, required=True, help="New or empty output directory")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    # Check the required renderer before creating an output directory or any file.
    try:
        configure_matplotlib()
    except DependencyError as exc:
        print("ERROR: %s" % exc, file=sys.stderr)
        return 2
    try:
        run(args.spec, args.source, args.output)
    except DependencyError as exc:
        print("ERROR: %s" % exc, file=sys.stderr)
        return 2
    except (ChartError, OSError, UnicodeError, csv.Error, json.JSONDecodeError, ValueError) as exc:
        print("ERROR: %s" % exc, file=sys.stderr)
        return 1
    except Exception as exc:
        print("ERROR: chart rendering/export failed: %s" % exc, file=sys.stderr)
        return 2
    print("OK: wrote %s" % ", ".join(ARTIFACT_NAMES))
    return 0


if __name__ == "__main__":
    sys.exit(main())
