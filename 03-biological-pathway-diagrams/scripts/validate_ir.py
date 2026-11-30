#!/usr/bin/env python3
"""Validate the source-bound biological pathway IR using only Python stdlib."""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

ID_RE = re.compile(r"^\S+$")
ENTITY_KINDS = {
    "gene", "transcript", "protein", "protein_family", "protein_complex",
    "receptor", "small_molecule", "metabolite", "ion", "lipid",
    "carbohydrate", "cell_type", "cellular_structure", "compartment",
    "membrane", "other",
}
NAMED_MACROMOLECULES = {
    "gene", "transcript", "protein", "protein_family", "protein_complex", "receptor"
}
LOCATION_KINDS = {"compartment", "membrane", "cell_type", "cellular_structure"}
LOCATION_RELATIONS = {
    "within", "integral_membrane", "membrane_associated", "extracellular_side",
    "cytosolic_side", "nuclear_side",
}
EDGE_KINDS = {
    "activation", "inhibition", "binding", "modification", "transport",
    "conversion", "recruitment", "complex_formation",
}
DIRECTED_ALWAYS = {"activation", "inhibition", "modification", "transport", "conversion", "recruitment"}
CHANNELS = {"marker", "stroke", "stroke_width", "fill", "node_size", "shape", "dash", "opacity"}
SUBJECT_TYPES = {"case", "source", "entity", "location", "edge", "mapping", "export"}


def is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def nonempty_string(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def value_key(value: Any) -> str:
    return type(value).__name__ + ":" + json.dumps(value, sort_keys=True, ensure_ascii=False)


def unique_ids(items: Any, label: str, errors: List[str]) -> Dict[str, Dict[str, Any]]:
    result: Dict[str, Dict[str, Any]] = {}
    if not isinstance(items, list):
        errors.append(f"{label} must be an array")
        return result
    for index, item in enumerate(items):
        path = f"{label}[{index}]"
        if not isinstance(item, dict):
            errors.append(f"{path} must be an object")
            continue
        ident = item.get("id")
        if not nonempty_string(ident) or not ID_RE.match(ident):
            errors.append(f"{path}.id must be a nonempty string without whitespace")
            continue
        if ident in result:
            errors.append(f"{label} contains duplicate id {ident!r}")
            continue
        result[ident] = item
    return result


def check_evidence(
    value: Any,
    path: str,
    source_ids: Set[str],
    errors: List[str],
    required: bool = True,
) -> Set[str]:
    found: Set[str] = set()
    if value is None and not required:
        return found
    if not isinstance(value, list) or (required and not value):
        errors.append(f"{path} must be a nonempty evidence array")
        return found
    for index, ref in enumerate(value):
        ref_path = f"{path}[{index}]"
        if not isinstance(ref, dict):
            errors.append(f"{ref_path} must be an object")
            continue
        source_id = ref.get("source_id")
        locator = ref.get("locator")
        if not nonempty_string(source_id) or source_id not in source_ids:
            errors.append(f"{ref_path}.source_id must reference a declared source")
        else:
            found.add(source_id)
        if not nonempty_string(locator):
            errors.append(f"{ref_path}.locator must be a nonempty revisit-able locator")
        elif locator.strip().lower() in {"from the paper", "source", "paper", "figure", "text"}:
            errors.append(f"{ref_path}.locator is too vague: {locator!r}")
    return found


def evidence_source_ids(item: Dict[str, Any]) -> Set[str]:
    refs = item.get("evidence", [])
    if not isinstance(refs, list):
        return set()
    return {
        ref.get("source_id") for ref in refs
        if isinstance(ref, dict) and nonempty_string(ref.get("source_id"))
    }


def directed_nodes(edge: Dict[str, Any]) -> Tuple[Optional[str], Optional[str]]:
    """Return semantic (from_node, to_node), or (None, None) if undirected/invalid."""
    source = edge.get("source")
    target = edge.get("target")
    direction = edge.get("direction")
    if direction == "source_to_target":
        return source, target
    if direction == "target_to_source":
        return target, source
    return None, None


def check_names_species(entity: Dict[str, Any], path: str, source_ids: Set[str], errors: List[str]) -> None:
    kind = entity.get("kind")
    if kind not in NAMED_MACROMOLECULES:
        return
    names = entity.get("names")
    if not isinstance(names, list) or not names:
        errors.append(f"{path}.names must be a nonempty array for kind {kind}")
    else:
        preferred = 0
        for index, name in enumerate(names):
            name_path = f"{path}.names[{index}]"
            if not isinstance(name, dict):
                errors.append(f"{name_path} must be an object")
                continue
            if not nonempty_string(name.get("value")):
                errors.append(f"{name_path}.value must be nonempty")
            name_type = name.get("name_type")
            if name_type not in {"preferred", "synonym", "previous", "accession"}:
                errors.append(f"{name_path}.name_type is invalid")
            preferred += int(name_type == "preferred")
            check_evidence(name.get("evidence"), f"{name_path}.evidence", source_ids, errors)
        if preferred != 1:
            errors.append(f"{path}.names must contain exactly one preferred name")
    species = entity.get("species")
    if not isinstance(species, list) or not species:
        errors.append(f"{path}.species must be a nonempty array for kind {kind}")
    else:
        for index, record in enumerate(species):
            species_path = f"{path}.species[{index}]"
            if not isinstance(record, dict):
                errors.append(f"{species_path} must be an object")
                continue
            if not nonempty_string(record.get("name")):
                errors.append(f"{species_path}.name must be nonempty")
            if "taxon_id" in record and record["taxon_id"] is not None and not nonempty_string(record["taxon_id"]):
                errors.append(f"{species_path}.taxon_id must be a nonempty string or null")
            check_evidence(record.get("evidence"), f"{species_path}.evidence", source_ids, errors)
    identifiers = entity.get("identifiers", [])
    if not isinstance(identifiers, list):
        errors.append(f"{path}.identifiers must be an array when present")
    else:
        seen: Set[Tuple[str, str]] = set()
        for index, record in enumerate(identifiers):
            id_path = f"{path}.identifiers[{index}]"
            if not isinstance(record, dict):
                errors.append(f"{id_path} must be an object")
                continue
            system, value = record.get("system"), record.get("value")
            if not nonempty_string(system) or not nonempty_string(value):
                errors.append(f"{id_path} requires nonempty system and value")
            else:
                key = (system, value)
                if key in seen:
                    errors.append(f"{id_path} duplicates identifier {system}:{value}")
                seen.add(key)
            check_evidence(record.get("evidence"), f"{id_path}.evidence", source_ids, errors)


def check_visual_mappings(
    mappings_raw: Any,
    entities: Dict[str, Dict[str, Any]],
    edges: Dict[str, Dict[str, Any]],
    source_ids: Set[str],
    errors: List[str],
) -> Tuple[Dict[str, Dict[str, Any]], Set[str]]:
    mappings = unique_ids(mappings_raw, "visual_mappings", errors)
    legend_owners: Dict[str, str] = {}
    mapped_edges: Set[str] = set()
    mechanism_mapped_edges: Set[str] = set()
    for mapping_id, mapping in mappings.items():
        path = f"visual_mappings[{mapping_id!r}]"
        target_type = mapping.get("target_type")
        if target_type not in {"entity", "edge"}:
            errors.append(f"{path}.target_type must be entity or edge")
            targets: Dict[str, Dict[str, Any]] = {}
        else:
            targets = entities if target_type == "entity" else edges
        target_ids = mapping.get("target_ids")
        if not isinstance(target_ids, list) or not target_ids:
            errors.append(f"{path}.target_ids must be a nonempty array")
            target_ids = []
        seen_targets: Set[str] = set()
        for target_id in target_ids:
            if not nonempty_string(target_id) or target_id not in targets:
                errors.append(f"{path} has unknown {target_type} target {target_id!r}")
                continue
            if target_id in seen_targets:
                errors.append(f"{path}.target_ids contains duplicate {target_id!r}")
            seen_targets.add(target_id)
            if target_type == "edge":
                mapped_edges.add(target_id)
        channel = mapping.get("channel")
        if channel not in CHANNELS:
            errors.append(f"{path}.channel is invalid")
        if not nonempty_string(mapping.get("legend_title")):
            errors.append(f"{path}.legend_title must be nonempty")
        check_evidence(mapping.get("evidence"), f"{path}.evidence", source_ids, errors)

        scale = mapping.get("scale")
        if not isinstance(scale, dict):
            errors.append(f"{path}.scale must be an object")
            scale = {}
        scale_type = scale.get("type")
        domain = scale.get("domain")
        scale_range = scale.get("range")
        scale_unit = scale.get("unit")
        if scale_type not in {"categorical", "linear", "log"}:
            errors.append(f"{path}.scale.type must be categorical, linear, or log")
        if not isinstance(domain, list) or not domain:
            errors.append(f"{path}.scale.domain must be a nonempty array")
            domain = []
        if not isinstance(scale_range, list) or not scale_range:
            errors.append(f"{path}.scale.range must be a nonempty array")
            scale_range = []
        if scale_type == "categorical":
            if scale_unit is not None:
                errors.append(f"{path}.scale.unit must be null for categorical data")
            if len(domain) != len(scale_range):
                errors.append(f"{path} categorical domain and range lengths differ")
            if len({value_key(v) for v in domain}) != len(domain):
                errors.append(f"{path} categorical domain contains duplicates")
        elif scale_type in {"linear", "log"}:
            if not nonempty_string(scale_unit):
                errors.append(f"{path}.scale.unit must be the source unit or 'unitless'")
            if len(domain) != 2 or not all(is_number(v) for v in domain) or not domain[0] < domain[1]:
                errors.append(f"{path} numeric scale domain must be two increasing finite numbers")
            if len(scale_range) != 2:
                errors.append(f"{path} numeric scale range must contain exactly two endpoint values")
            elif channel in {"stroke_width", "node_size", "opacity"} and not all(is_number(v) for v in scale_range):
                errors.append(f"{path} numeric visual channel {channel} requires two numeric range endpoints")
            elif not all(is_number(v) or nonempty_string(v) for v in scale_range):
                errors.append(f"{path} range endpoints must be finite numbers or nonempty strings")
            if scale_type == "log" and domain and (not all(is_number(v) and v > 0 for v in domain)):
                errors.append(f"{path} log domain values must be positive")

        legend_items = mapping.get("legend_items")
        if not isinstance(legend_items, list) or not legend_items:
            errors.append(f"{path}.legend_items must be a nonempty array")
            legend_items = []
        legend_values: List[Any] = []
        for index, item in enumerate(legend_items):
            item_path = f"{path}.legend_items[{index}]"
            if not isinstance(item, dict):
                errors.append(f"{item_path} must be an object")
                continue
            item_id = item.get("id")
            if not nonempty_string(item_id) or not ID_RE.match(item_id):
                errors.append(f"{item_path}.id must be nonempty without whitespace")
            elif item_id in legend_owners:
                errors.append(f"{item_path}.id {item_id!r} is already used by mapping {legend_owners[item_id]!r}")
            else:
                legend_owners[item_id] = mapping_id
            if "value" not in item:
                errors.append(f"{item_path}.value is required")
            else:
                legend_values.append(item["value"])
            if not nonempty_string(item.get("label")):
                errors.append(f"{item_path}.label must be nonempty")
            if not isinstance(item.get("visual"), dict) or not item.get("visual"):
                errors.append(f"{item_path}.visual must be a nonempty object")
        domain_keys = {value_key(v) for v in domain}
        for value in legend_values:
            if scale_type == "categorical" and value_key(value) not in domain_keys:
                errors.append(f"{path} legend value {value!r} is outside the categorical domain")
            if scale_type in {"linear", "log"}:
                if not is_number(value):
                    errors.append(f"{path} numeric legend value must be a finite number")
                elif len(domain) == 2 and all(is_number(v) for v in domain) and not domain[0] <= value <= domain[1]:
                    errors.append(f"{path} legend value {value!r} is outside the scale domain")
                elif scale_type == "log" and value <= 0:
                    errors.append(f"{path} log legend values must be positive")
        if scale_type == "categorical":
            legend_keys = {value_key(v) for v in legend_values}
            for value in domain:
                if value_key(value) not in legend_keys:
                    errors.append(f"{path} categorical domain value {value!r} lacks a legend item")

        data = mapping.get("data")
        if not isinstance(data, list) or not data:
            errors.append(f"{path}.data must be a nonempty array")
            data = []
        data_targets: Set[str] = set()
        for index, datum in enumerate(data):
            data_path = f"{path}.data[{index}]"
            if not isinstance(datum, dict):
                errors.append(f"{data_path} must be an object")
                continue
            target_id = datum.get("target_id")
            if not nonempty_string(target_id) or target_id not in seen_targets:
                errors.append(f"{data_path}.target_id must be listed in mapping target_ids")
            else:
                data_targets.add(target_id)
            if "value" not in datum:
                errors.append(f"{data_path}.value is required")
                continue
            value = datum["value"]
            if "unit" not in datum:
                errors.append(f"{data_path}.unit is required (use null for categorical)")
            elif datum.get("unit") != scale_unit:
                errors.append(f"{data_path}.unit must exactly match scale.unit")
            if scale_type == "categorical":
                if value_key(value) not in domain_keys:
                    errors.append(f"{data_path}.value {value!r} is outside the categorical domain")
                if datum.get("unit") is not None:
                    errors.append(f"{data_path}.unit must be null for categorical data")
            elif scale_type in {"linear", "log"}:
                if not is_number(value):
                    errors.append(f"{data_path}.value must be numeric for a numeric scale")
                else:
                    if len(domain) == 2 and all(is_number(v) for v in domain) and not domain[0] <= value <= domain[1]:
                        errors.append(f"{data_path}.value is outside the scale domain")
                    if scale_type == "log" and value <= 0:
                        errors.append(f"{data_path}.value must be positive for a log scale")
            check_evidence(datum.get("evidence"), f"{data_path}.evidence", source_ids, errors)
            if "condition" in datum and not nonempty_string(datum["condition"]):
                errors.append(f"{data_path}.condition must be nonempty when present")
            if "time" in datum:
                time = datum["time"]
                if not isinstance(time, dict) or not is_number(time.get("value")) or not nonempty_string(time.get("unit")):
                    errors.append(f"{data_path}.time requires numeric value and explicit unit")
                else:
                    check_evidence(time.get("evidence"), f"{data_path}.time.evidence", source_ids, errors)
            if target_type == "edge" and channel in {"marker", "dash", "stroke"}:
                edge = edges.get(target_id) if nonempty_string(target_id) else None
                if edge and value == edge.get("kind"):
                    mechanism_mapped_edges.add(target_id)
        for target_id in seen_targets:
            if target_id not in data_targets:
                errors.append(f"{path} target {target_id!r} has no data record")
    for edge_id in edges:
        if edge_id not in mapped_edges:
            errors.append(f"edge {edge_id!r} does not participate in any visual mapping")
    return mappings, mechanism_mapped_edges


def validate_document(doc: Any, strict: bool = False) -> List[str]:
    errors: List[str] = []
    if not isinstance(doc, dict):
        return ["IR root must be a JSON object"]
    required = [
        "schema_version", "case_id", "sources", "entities", "locations", "edges",
        "topology", "visual_mappings", "uncertainties",
    ]
    for key in required:
        if key not in doc:
            errors.append(f"missing top-level property {key!r}")
    if doc.get("schema_version") != "1.0":
        errors.append("schema_version must be '1.0'")
    case_id = doc.get("case_id")
    if not nonempty_string(case_id):
        errors.append("case_id must be a nonempty string")
    if "synthetic" in doc and not isinstance(doc["synthetic"], bool):
        errors.append("synthetic must be boolean")
    canvas = doc.get("canvas")
    if canvas is not None:
        if not isinstance(canvas, dict):
            errors.append("canvas must be an object")
        else:
            for key in ("width", "height", "viewBox"):
                if key in canvas and not nonempty_string(canvas[key]):
                    errors.append(f"canvas.{key} must be a nonempty string")

    sources = unique_ids(doc.get("sources"), "sources", errors)
    if not sources:
        errors.append("at least one actual source is required")
    for source_id, source in sources.items():
        path = f"sources[{source_id!r}]"
        if not nonempty_string(source.get("path")):
            errors.append(f"{path}.path must be the actual input path")
        if not nonempty_string(source.get("kind")):
            errors.append(f"{path}.kind must be nonempty")
        if "version" in source and source["version"] is not None and not nonempty_string(source["version"]):
            errors.append(f"{path}.version must be nonempty or null")
    source_ids = set(sources)

    entities = unique_ids(doc.get("entities"), "entities", errors)
    if not entities:
        errors.append("at least one entity is required")
    for entity_id, entity in entities.items():
        path = f"entities[{entity_id!r}]"
        if not nonempty_string(entity.get("label")):
            errors.append(f"{path}.label must be nonempty")
        if entity.get("kind") not in ENTITY_KINDS:
            errors.append(f"{path}.kind is invalid")
        check_evidence(entity.get("evidence"), f"{path}.evidence", source_ids, errors)
        check_names_species(entity, path, source_ids, errors)

    locations = unique_ids(doc.get("locations"), "locations", errors)
    locations_by_entity: Dict[str, List[Dict[str, Any]]] = {}
    for location_id, location in locations.items():
        path = f"locations[{location_id!r}]"
        entity_id, target_id = location.get("entity_id"), location.get("location_id")
        if not nonempty_string(entity_id) or entity_id not in entities:
            errors.append(f"{path}.entity_id references an unknown entity")
        else:
            locations_by_entity.setdefault(entity_id, []).append(location)
        target = entities.get(target_id) if nonempty_string(target_id) else None
        if target is None:
            errors.append(f"{path}.location_id references an unknown entity")
        relation = location.get("relation")
        if relation not in LOCATION_RELATIONS:
            errors.append(f"{path}.relation is invalid")
        if target is not None:
            target_kind = target.get("kind")
            if target_kind not in LOCATION_KINDS:
                errors.append(f"{path}.location_id must be a compartment, membrane, cell type, or cellular structure")
            if relation in {"integral_membrane", "membrane_associated"} and target_kind != "membrane":
                errors.append(f"{path}.{relation} requires a membrane target")
            if relation in {"extracellular_side", "cytosolic_side", "nuclear_side"} and target_kind != "compartment":
                errors.append(f"{path}.{relation} requires a compartment target")
        check_evidence(location.get("evidence"), f"{path}.evidence", source_ids, errors)
    for entity_id, entity in entities.items():
        if entity.get("kind") == "receptor" and not locations_by_entity.get(entity_id):
            errors.append(f"receptor entity {entity_id!r} requires at least one evidenced location")

    edges = unique_ids(doc.get("edges"), "edges", errors)
    for edge_id, edge in edges.items():
        path = f"edges[{edge_id!r}]"
        kind = edge.get("kind")
        if kind not in EDGE_KINDS:
            errors.append(f"{path}.kind is invalid")
        source, target = edge.get("source"), edge.get("target")
        if not nonempty_string(source) or not nonempty_string(target) or source not in entities or target not in entities:
            errors.append(f"{path}.source and target must reference existing entities")
        if source == target:
            errors.append(f"{path} self-edges are not supported; use distinct evidenced molecular states")
        directed = edge.get("directed")
        direction = edge.get("direction")
        if not isinstance(directed, bool):
            errors.append(f"{path}.directed must be boolean")
        if direction not in {"source_to_target", "target_to_source", "undirected"}:
            errors.append(f"{path}.direction is invalid")
        if directed is True and direction == "undirected":
            errors.append(f"{path} directed edge cannot be undirected")
        if directed is False and direction != "undirected":
            errors.append(f"{path} undirected edge must have direction 'undirected'")
        if kind in DIRECTED_ALWAYS and (directed is not True or direction != "source_to_target"):
            errors.append(f"{path}.{kind} must be directed source_to_target")
        check_evidence(edge.get("evidence"), f"{path}.evidence", source_ids, errors)
        if kind == "modification":
            modification = edge.get("modification")
            if not isinstance(modification, dict) or not nonempty_string(modification.get("type")):
                errors.append(f"{path}.modification requires an evidenced type")
            else:
                if "site" not in modification or (modification["site"] is not None and not nonempty_string(modification["site"])):
                    errors.append(f"{path}.modification.site must be present as a string or null")
                check_evidence(modification.get("evidence"), f"{path}.modification.evidence", source_ids, errors)
        if kind == "transport":
            transport = edge.get("transport")
            if not isinstance(transport, dict):
                errors.append(f"{path}.transport must be an object")
            else:
                from_location, to_location = transport.get("from_location"), transport.get("to_location")
                for field, location_entity in (("from_location", from_location), ("to_location", to_location)):
                    if not nonempty_string(location_entity) or location_entity not in entities:
                        errors.append(f"{path}.transport.{field} must reference an existing location entity")
                    elif entities[location_entity].get("kind") not in LOCATION_KINDS:
                        errors.append(f"{path}.transport.{field} must reference a compartment/membrane/cell/structure")
                if from_location == to_location:
                    errors.append(f"{path}.transport endpoints must differ")
                source_locations = {
                    loc.get("location_id") for loc in locations_by_entity.get(source, [])
                } if nonempty_string(source) else set()
                target_locations = {
                    loc.get("location_id") for loc in locations_by_entity.get(target, [])
                } if nonempty_string(target) else set()
                if nonempty_string(from_location) and from_location not in source_locations:
                    errors.append(f"{path}.transport source lacks a location relation to from_location")
                if nonempty_string(to_location) and to_location not in target_locations:
                    errors.append(f"{path}.transport target lacks a location relation to to_location")
                check_evidence(transport.get("evidence"), f"{path}.transport.evidence", source_ids, errors)

    topology = doc.get("topology")
    if not isinstance(topology, dict):
        errors.append("topology must be an object")
        topology = {}
    main_path = topology.get("main_path")
    if not isinstance(main_path, list):
        errors.append("topology.main_path must be an array")
        main_path = []
    if len({value_key(value) for value in main_path}) != len(main_path):
        errors.append("topology.main_path contains duplicate edge IDs")
    for edge_id in main_path:
        if not nonempty_string(edge_id) or edge_id not in edges:
            errors.append(f"topology.main_path references unknown edge {edge_id!r}")

    branches_raw = topology.get("branches")
    if not isinstance(branches_raw, list):
        errors.append("topology.branches must be an array")
        branches_raw = []
    branches = unique_ids(branches_raw, "topology.branches", errors)
    for branch_id, branch in branches.items():
        path = f"topology.branches[{branch_id!r}]"
        origin = branch.get("origin_entity_id")
        if not nonempty_string(origin) or origin not in entities:
            errors.append(f"{path}.origin_entity_id must reference an entity")
        edge_ids = branch.get("edge_ids")
        if not isinstance(edge_ids, list) or len(edge_ids) < 2:
            errors.append(f"{path}.edge_ids must contain at least two edges")
            edge_ids = []
        if len({value_key(value) for value in edge_ids}) != len(edge_ids):
            errors.append(f"{path}.edge_ids contains duplicates")
        outgoing = 0
        for edge_id in edge_ids:
            edge = edges.get(edge_id) if nonempty_string(edge_id) else None
            if edge is None:
                errors.append(f"{path} references unknown edge {edge_id!r}")
                continue
            from_node, _ = directed_nodes(edge)
            if from_node == origin:
                outgoing += 1
        if outgoing < 2:
            errors.append(f"{path} origin must have at least two outgoing directed edges in the branch")
        check_evidence(branch.get("evidence"), f"{path}.evidence", source_ids, errors)

    loops_raw = topology.get("feedback_loops")
    if not isinstance(loops_raw, list):
        errors.append("topology.feedback_loops must be an array")
        loops_raw = []
    loops = unique_ids(loops_raw, "topology.feedback_loops", errors)
    for loop_id, loop in loops.items():
        path = f"topology.feedback_loops[{loop_id!r}]"
        edge_ids = loop.get("edge_ids")
        if not isinstance(edge_ids, list) or len(edge_ids) < 2:
            errors.append(f"{path}.edge_ids must contain at least two edges")
            edge_ids = []
        if len({value_key(value) for value in edge_ids}) != len(edge_ids):
            errors.append(f"{path}.edge_ids contains duplicates")
        loop_edges: List[Dict[str, Any]] = []
        for edge_id in edge_ids:
            edge = edges.get(edge_id) if nonempty_string(edge_id) else None
            if edge is None:
                errors.append(f"{path} references unknown edge {edge_id!r}")
            elif not edge.get("directed"):
                errors.append(f"{path} edge {edge_id!r} is not directed")
            else:
                loop_edges.append(edge)
        if len(loop_edges) == len(edge_ids) and len(loop_edges) >= 2:
            for index, edge in enumerate(loop_edges):
                _, to_node = directed_nodes(edge)
                next_from, _ = directed_nodes(loop_edges[(index + 1) % len(loop_edges)])
                if to_node != next_from:
                    errors.append(f"{path} edges do not form a closed directed cycle at position {index}")
        if loop.get("sense") not in {"positive", "negative", "undetermined"}:
            errors.append(f"{path}.sense must be positive, negative, or undetermined")
        check_evidence(loop.get("evidence"), f"{path}.evidence", source_ids, errors)

    mappings, mechanism_mapped_edges = check_visual_mappings(
        doc.get("visual_mappings"), entities, edges, source_ids, errors
    )
    if strict:
        for edge_id in edges:
            if edge_id not in mechanism_mapped_edges:
                errors.append(
                    f"edge {edge_id!r} lacks a marker/dash/stroke mapping whose datum value equals its mechanism kind"
                )

    uncertainties_raw = doc.get("uncertainties")
    if not isinstance(uncertainties_raw, list):
        errors.append("uncertainties must be an array")
        uncertainties_raw = []
    uncertainties = unique_ids(uncertainties_raw, "uncertainties", errors)
    open_subjects: Set[Tuple[str, str]] = set()
    subject_registries = {
        "source": sources,
        "entity": entities,
        "location": locations,
        "edge": edges,
        "mapping": mappings,
    }
    for uncertainty_id, uncertainty in uncertainties.items():
        path = f"uncertainties[{uncertainty_id!r}]"
        subject_type, subject_id = uncertainty.get("subject_type"), uncertainty.get("subject_id")
        if subject_type not in SUBJECT_TYPES:
            errors.append(f"{path}.subject_type is invalid")
        if not nonempty_string(subject_id):
            errors.append(f"{path}.subject_id must be nonempty")
        elif subject_type in subject_registries and subject_id not in subject_registries[subject_type]:
            errors.append(f"{path} references unknown {subject_type} {subject_id!r}")
        elif subject_type == "case" and subject_id != case_id:
            errors.append(f"{path}.subject_id must equal case_id for a case uncertainty")
        if not nonempty_string(uncertainty.get("description")):
            errors.append(f"{path}.description must be nonempty")
        status = uncertainty.get("status")
        if status not in {"open", "resolved"}:
            errors.append(f"{path}.status must be open or resolved")
        if not nonempty_string(uncertainty.get("impact")):
            errors.append(f"{path}.impact must describe the consequence")
        if not isinstance(uncertainty.get("human_confirmation_required"), bool):
            errors.append(f"{path}.human_confirmation_required must be boolean")
        if status == "open" and nonempty_string(subject_id) and nonempty_string(subject_type):
            open_subjects.add((subject_type, subject_id))
        if strict and status == "resolved" and not nonempty_string(uncertainty.get("resolution")):
            errors.append(f"{path}.resolution is required for a resolved uncertainty")
        if "evidence" in uncertainty:
            check_evidence(uncertainty.get("evidence"), f"{path}.evidence", source_ids, errors)
    if strict:
        for entity_id, entity in entities.items():
            if entity.get("ambiguous") is True and ("entity", entity_id) not in open_subjects:
                errors.append(f"ambiguous entity {entity_id!r} requires an open entity uncertainty")
    return errors


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ir", type=Path, help="Path to biological pathway IR JSON")
    parser.add_argument("--strict", action="store_true", help="Enable mechanism-legend and ambiguity cross-checks")
    args = parser.parse_args(argv)
    try:
        doc = load_json(args.ir)
        errors = validate_document(doc, strict=args.strict)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        print(f"ERROR: cannot load {args.ir}: {exc}", file=sys.stderr)
        return 1
    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        print(f"FAILED: {len(errors)} error(s) in {args.ir}", file=sys.stderr)
        return 1
    entity_count = len(doc.get("entities", []))
    edge_count = len(doc.get("edges", []))
    print(f"OK: {args.ir} ({entity_count} entities, {edge_count} edges; strict={args.strict})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
