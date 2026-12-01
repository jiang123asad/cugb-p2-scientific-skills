"""Synthetic in-memory/temporary tests for the pathway IR and SVG validators.

No fixture is biological evidence or an official result.  Reverse-serialized
 directed edges remain supported when their marker agrees with the IR; these
 tests intentionally do not impose an additional blanket marker-start ban.
"""

from __future__ import annotations

import html
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET


sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import validate_ir  # noqa: E402
import validate_svg  # noqa: E402


SOURCE_ID = "src-synthetic"


def evidence(statement: str = "S1: synthetic interface statement") -> list[dict]:
    return [{"source_id": SOURCE_ID, "locator": "SYNTHETIC " + statement}]


def protein(entity_id: str) -> dict:
    label = "SYNTHETIC_" + entity_id.upper().replace("-", "_")
    return {
        "id": entity_id,
        "label": label,
        "kind": "protein",
        "names": [{
            "value": label,
            "name_type": "preferred",
            "evidence": evidence("N-" + entity_id + ": fictional preferred name"),
        }],
        "species": [{
            "name": "Synthetic species — not a real taxon",
            "taxon_id": None,
            "evidence": evidence("SP-" + entity_id + ": fictional species scope"),
        }],
        "identifiers": [],
        "evidence": evidence("E-" + entity_id + ": fictional entity"),
    }


def compartment(entity_id: str) -> dict:
    return {
        "id": entity_id,
        "label": "SYNTHETIC " + entity_id,
        "kind": "compartment",
        "evidence": evidence("C-" + entity_id + ": fictional compartment"),
    }


def location(relation_id: str, entity_id: str, location_id: str) -> dict:
    return {
        "id": relation_id,
        "entity_id": entity_id,
        "location_id": location_id,
        "relation": "within",
        "evidence": evidence("L-" + location_id + ": fictional location relation"),
    }


def edge(
    edge_id: str,
    kind: str,
    source: str,
    target: str,
    *,
    directed: bool = True,
    direction: str = "source_to_target",
    transport: dict | None = None,
) -> dict:
    result = {
        "id": edge_id,
        "kind": kind,
        "source": source,
        "target": target,
        "directed": directed,
        "direction": direction,
        "evidence": evidence(
            "X-" + edge_id + ": fictional " + kind + " with declared serialization " + direction
        ),
    }
    if transport is not None:
        result["transport"] = transport
    return result


def make_ir(
    edges: list[dict],
    *,
    extra_entities: list[dict] | None = None,
    locations: list[dict] | None = None,
    branches: list[dict] | None = None,
    feedback_loops: list[dict] | None = None,
) -> dict:
    """Build a strict, fully mapped synthetic IR around the supplied edges."""
    entities = list(extra_entities or [])
    known = {item["id"] for item in entities}
    for item in edges:
        for entity_id in (item["source"], item["target"]):
            if entity_id not in known:
                entities.append(protein(entity_id))
                known.add(entity_id)
    kinds = list(dict.fromkeys(item["kind"] for item in edges))
    mapping = {
        "id": "map-mechanism",
        "target_type": "edge",
        "target_ids": [item["id"] for item in edges],
        "channel": "marker",
        "legend_title": "SYNTHETIC mechanism semantics",
        "legend_items": [{
            "id": "legend-" + kind,
            "value": kind,
            "label": "SYNTHETIC " + kind,
            "visual": {"marker": kind, "stroke": "#222222"},
        } for kind in kinds],
        "data": [{
            "target_id": item["id"],
            "value": item["kind"],
            "unit": None,
            "evidence": evidence("D-" + item["id"] + ": categorical mechanism datum"),
        } for item in edges],
        "scale": {
            "type": "categorical",
            "domain": kinds,
            "range": ["marker-" + kind for kind in kinds],
            "unit": None,
        },
        "evidence": evidence("M1: fictional mechanism-to-marker mapping"),
    }
    return {
        "schema_version": "1.0",
        "case_id": "SYNTHETIC-VALIDATOR-TEST-NOT-A-CASE",
        "synthetic": True,
        "canvas": {"width": "800", "height": "500", "viewBox": "0 0 800 500"},
        "sources": [{
            "id": SOURCE_ID,
            "path": "in-memory://synthetic-validator-fixture",
            "kind": "synthetic_text",
            "version": "synthetic-test-v1",
        }],
        "entities": entities,
        "locations": list(locations or []),
        "edges": edges,
        "topology": {
            "main_path": [item["id"] for item in edges],
            "branches": list(branches or []),
            "feedback_loops": list(feedback_loops or []),
        },
        "visual_mappings": [mapping],
        "uncertainties": [],
    }


def _attr(value: object) -> str:
    return html.escape(str(value), quote=True)


def synthetic_svg(ir: dict, marker_kinds: dict[str, str] | None = None) -> str:
    """Serialize a small editable test fixture, not a production renderer."""
    marker_kinds = dict(marker_kinds or {})
    encodings: dict[tuple[str, str], list[str]] = {}
    for mapping in ir["visual_mappings"]:
        for target_id in mapping["target_ids"]:
            key = (mapping["target_type"], target_id)
            encodings.setdefault(key, []).append(mapping["id"])

    entity_parts: list[str] = []
    for index, item in enumerate(ir["entities"]):
        x = 30 + (index % 4) * 180
        y = 40 + (index // 4) * 150
        encoding = " ".join(encodings.get(("entity", item["id"]), []))
        encoding_attr = f' data-encoding-ids="{_attr(encoding)}"' if encoding else ""
        entity_parts.append(
            f'<g id="entity-{_attr(item["id"])}" data-kind="{_attr(item["kind"])}" '
            f'data-label="{_attr(item["label"])}" data-source-ids="{SOURCE_ID}"{encoding_attr}>'
            f'<rect x="{x}" y="{y}" width="120" height="50" fill="#dbeafe"/>'
            f'<text x="{x + 5}" y="{y + 30}">{_attr(item["label"])}</text></g>'
        )

    edge_parts: list[str] = []
    for index, item in enumerate(ir["edges"]):
        marker_name = marker_kinds.get(item["kind"], {
            "activation": "arrow", "inhibition": "bar",
        }.get(item["kind"], "generic"))
        marker_attribute = ""
        if item["directed"]:
            attribute = "marker-end" if item["direction"] == "source_to_target" else "marker-start"
            marker_attribute = f' {attribute}="url(#marker-{marker_name})"'
        transport_attributes = ""
        if item["kind"] == "transport":
            transport_attributes = (
                f' data-from-location="{_attr(item["transport"]["from_location"])}"'
                f' data-to-location="{_attr(item["transport"]["to_location"])}"'
            )
        encoding = " ".join(encodings.get(("edge", item["id"]), []))
        encoding_attr = f' data-encoding-ids="{_attr(encoding)}"' if encoding else ""
        y = 350 + index * 20
        modification_text = ""
        if item["kind"] == "modification":
            modification_text = (
                f'<text x="100" y="{y - 5}">{_attr(item["modification"]["type"])}</text>'
            )
        edge_parts.append(
            f'<g id="edge-{_attr(item["id"])}" data-kind="{_attr(item["kind"])}" '
            f'data-source-ids="{SOURCE_ID}"{transport_attributes}{encoding_attr}>'
            f'<path d="M 80 {y} L 600 {y}" fill="none" stroke="#222222"{marker_attribute}/>'
            f'{modification_text}</g>'
        )

    legend_parts: list[str] = []
    legend_y = 430
    for mapping in ir["visual_mappings"]:
        for item in mapping["legend_items"]:
            legend_parts.append(
                f'<g id="legend-item-{_attr(item["id"])}" '
                f'data-mapping-id="{_attr(mapping["id"])}" data-source-ids="{SOURCE_ID}">'
                f'<rect x="30" y="{legend_y - 12}" width="20" height="12" fill="#dbeafe"/>'
                f'<text x="60" y="{legend_y}">{_attr(item["label"])}</text></g>'
            )
            legend_y += 18

    return """<?xml version="1.0" encoding="UTF-8"?>
<!-- SYNTHETIC VALIDATOR FIXTURE ONLY; NOT BIOLOGICAL EVIDENCE OR A RESULT. -->
<svg xmlns="http://www.w3.org/2000/svg" width="800" height="500" viewBox="0 0 800 500">
  <defs>
    <marker id="marker-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto" data-marker-shape="arrow"><path d="M 0 0 L 10 5 L 0 10 z"/></marker>
    <marker id="marker-bar" viewBox="0 0 10 10" refX="5" refY="5" markerWidth="8" markerHeight="8" orient="auto" data-marker-shape="bar"><path d="M 5 0 L 5 10" stroke="#222222"/></marker>
    <marker id="marker-generic" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto"><circle cx="5" cy="5" r="3"/></marker>
  </defs>
  <g id="layer-compartments"/><g id="layer-membranes"/>
  <g id="layer-entities">""" + "".join(entity_parts) + """</g>
  <g id="layer-edges">""" + "".join(edge_parts) + """</g>
  <g id="layer-labels"/>
  <g id="layer-legend">""" + "".join(legend_parts) + """</g>
</svg>
"""


def svg_errors(ir: dict, raw_svg: str) -> list[str]:
    errors: list[str] = []
    validate_svg.validate_svg_document(
        ET.fromstring(raw_svg), ir, [], "800", "500", errors,
    )
    return errors


class PathwayIRTests(unittest.TestCase):
    def test_minimal_positive_ir_and_svg_temporary_cli(self) -> None:
        ir = make_ir([edge("e1", "activation", "a", "b")])
        self.assertEqual(validate_ir.validate_document(ir, strict=True), [])
        with tempfile.TemporaryDirectory(prefix="synthetic-pathway-validators-") as temporary:
            directory = Path(temporary)
            ir_path = directory / "synthetic.json"
            svg_path = directory / "synthetic.svg"
            ir_path.write_text(json.dumps(ir), encoding="utf-8")
            svg_path.write_text(synthetic_svg(ir), encoding="utf-8")
            ir_run = subprocess.run(
                [sys.executable, str(SCRIPTS / "validate_ir.py"), str(ir_path), "--strict"],
                cwd=ROOT, capture_output=True, text=True, check=False,
            )
            self.assertEqual(ir_run.returncode, 0, ir_run.stderr)
            svg_run = subprocess.run(
                [
                    sys.executable, str(SCRIPTS / "validate_svg.py"), str(svg_path),
                    "--ir", str(ir_path), "--expect-width", "800", "--expect-height", "500",
                ],
                cwd=ROOT, capture_output=True, text=True, check=False,
            )
            self.assertEqual(svg_run.returncode, 0, svg_run.stderr)

    def test_parallel_branch_positive(self) -> None:
        ir = make_ir(
            [
                edge("e1", "activation", "a", "b"),
                edge("e2", "inhibition", "a", "c"),
                edge("e3", "activation", "b", "d"),
            ],
            branches=[{
                "id": "branch-1", "origin_entity_id": "a", "edge_ids": ["e1", "e2"],
                "evidence": evidence("B1: fictional two-way divergence at a"),
            }],
        )
        self.assertEqual(validate_ir.validate_document(ir, strict=True), [])

    def test_branch_without_two_outgoing_edges_is_rejected(self) -> None:
        ir = make_ir(
            [edge("e1", "activation", "a", "b"), edge("e2", "activation", "b", "c")],
            branches=[{
                "id": "bad-branch", "origin_entity_id": "b", "edge_ids": ["e1", "e2"],
                "evidence": evidence("B2: intentionally invalid branch fixture"),
            }],
        )
        errors = validate_ir.validate_document(ir, strict=True)
        self.assertTrue(any("at least two outgoing directed edges" in item for item in errors), errors)

    def test_closed_feedback_loop_positive(self) -> None:
        ir = make_ir(
            [
                edge("e1", "activation", "a", "b"),
                edge("e2", "inhibition", "b", "c"),
                edge("e3", "activation", "c", "a"),
            ],
            feedback_loops=[{
                "id": "loop-1", "edge_ids": ["e1", "e2", "e3"], "sense": "undetermined",
                "evidence": evidence("F1: fictional closed directed cycle; sign not inferred"),
            }],
        )
        self.assertEqual(validate_ir.validate_document(ir, strict=True), [])

    def test_bad_closed_loop_is_rejected(self) -> None:
        ir = make_ir(
            [edge("e1", "activation", "a", "b"), edge("e2", "inhibition", "c", "a")],
            feedback_loops=[{
                "id": "bad-loop", "edge_ids": ["e1", "e2"], "sense": "undetermined",
                "evidence": evidence("F2: intentionally disconnected loop fixture"),
            }],
        )
        errors = validate_ir.validate_document(ir, strict=True)
        self.assertTrue(any("closed directed cycle" in item for item in errors), errors)

    def test_transport_positive_in_ir_and_svg(self) -> None:
        transport = {
            "from_location": "outside", "to_location": "cytosol",
            "evidence": evidence("T1: fictional outside-to-cytosol transport endpoints"),
        }
        ir = make_ir(
            [edge("transport-1", "transport", "state-out", "state-in", transport=transport)],
            extra_entities=[compartment("outside"), compartment("cytosol")],
            locations=[
                location("loc-out", "state-out", "outside"),
                location("loc-in", "state-in", "cytosol"),
            ],
        )
        self.assertEqual(validate_ir.validate_document(ir, strict=True), [])
        raw = synthetic_svg(ir)
        self.assertEqual(svg_errors(ir, raw), [])
        root = ET.fromstring(raw)
        group = next(item for item in root.iter() if item.get("id") == "edge-transport-1")
        self.assertEqual(group.get("data-from-location"), "outside")
        self.assertEqual(group.get("data-to-location"), "cytosol")

    def test_transport_without_target_location_is_rejected(self) -> None:
        transport = {
            "from_location": "outside", "to_location": "cytosol",
            "evidence": evidence("T2: intentionally unmatched target endpoint"),
        }
        ir = make_ir(
            [edge("transport-bad", "transport", "state-out", "state-in", transport=transport)],
            extra_entities=[compartment("outside"), compartment("cytosol")],
            locations=[location("loc-out", "state-out", "outside")],
        )
        errors = validate_ir.validate_document(ir, strict=True)
        self.assertTrue(any("target lacks a location relation" in item for item in errors), errors)

    def test_missing_evidence_and_vague_locator_are_rejected(self) -> None:
        ir = make_ir([edge("e1", "activation", "a", "b")])
        ir["entities"][0]["evidence"] = []
        ir["edges"][0]["evidence"][0]["locator"] = "from the paper"
        errors = validate_ir.validate_document(ir, strict=True)
        self.assertTrue(any("must be a nonempty evidence array" in item for item in errors), errors)
        self.assertTrue(any("locator is too vague" in item for item in errors), errors)

    def test_strict_mode_requires_mechanism_mapping(self) -> None:
        ir = make_ir([edge("e1", "activation", "a", "b")])
        ir["visual_mappings"][0]["channel"] = "fill"
        errors = validate_ir.validate_document(ir, strict=True)
        self.assertTrue(any("lacks a marker/dash/stroke mapping" in item for item in errors), errors)


class PathwaySVGTests(unittest.TestCase):
    def test_activation_arrow_and_inhibition_bar_markers_positive(self) -> None:
        ir = make_ir([
            edge("activate", "activation", "a", "b"),
            edge("inhibit", "inhibition", "b", "c"),
        ])
        raw = synthetic_svg(ir)
        self.assertEqual(svg_errors(ir, raw), [])
        root = ET.fromstring(raw)
        by_id = {item.get("id"): item for item in root.iter()}
        self.assertEqual(by_id["marker-arrow"].get("data-marker-shape"), "arrow")
        self.assertEqual(by_id["marker-bar"].get("data-marker-shape"), "bar")
        activation_path = next(item for item in by_id["edge-activate"] if item.tag.endswith("path"))
        inhibition_path = next(item for item in by_id["edge-inhibit"] if item.tag.endswith("path"))
        self.assertEqual(activation_path.get("marker-end"), "url(#marker-arrow)")
        self.assertEqual(inhibition_path.get("marker-end"), "url(#marker-bar)")

    def test_inhibition_with_activation_marker_is_rejected(self) -> None:
        ir = make_ir([edge("inhibit", "inhibition", "a", "b")])
        errors = svg_errors(ir, synthetic_svg(ir, {"inhibition": "arrow"}))
        self.assertTrue(any("data-marker-shape='bar'" in item for item in errors), errors)

    def test_unresolved_activation_marker_is_rejected(self) -> None:
        ir = make_ir([edge("activate", "activation", "a", "b")])
        raw = synthetic_svg(ir).replace('id="marker-arrow"', 'id="marker-renamed"', 1)
        errors = svg_errors(ir, raw)
        self.assertTrue(any("missing/non-marker" in item for item in errors), errors)

    def test_reverse_serialized_directed_binding_marker_start_is_supported(self) -> None:
        # Guard against an additional v9-style blanket reverse-marker prohibition.
        ir = make_ir([edge(
            "binding-reverse", "binding", "a", "b",
            directed=True, direction="target_to_source",
        )])
        self.assertEqual(validate_ir.validate_document(ir, strict=True), [])
        raw = synthetic_svg(ir)
        self.assertEqual(svg_errors(ir, raw), [])
        root = ET.fromstring(raw)
        group = next(item for item in root.iter() if item.get("id") == "edge-binding-reverse")
        path = next(item for item in group if item.tag.endswith("path"))
        self.assertEqual(path.get("marker-start"), "url(#marker-generic)")
        self.assertIsNone(path.get("marker-end"))


if __name__ == "__main__":
    unittest.main()
