#!/usr/bin/env python3
"""Deterministic source-bound schematic validation and dependency-free export."""
from __future__ import annotations

import argparse
import binascii
import hashlib
import importlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib
from xml.etree import ElementTree as ET
from xml.parsers import expat
from xml.sax.saxutils import escape, quoteattr

TOOL_VERSION = "1.2.0"
ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]*$")
HEX_RE = re.compile(r"^[0-9a-f]{64}$")
COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
STATUS = {"partial", "complete", "failed"}


class ToolError(Exception):
    pass


def no_duplicates(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError(f"duplicate JSON key: {key}")
        out[key] = value
    return out


def load_json(path: Path):
    def reject_constant(value):
        raise ValueError(f"non-finite JSON number: {value}")
    try:
        with path.open("r", encoding="utf-8") as handle:
            return json.load(handle, object_pairs_hook=no_duplicates, parse_constant=reject_constant)
    except (OSError, UnicodeError, ValueError) as exc:
        raise ToolError(f"cannot read JSON {path}: {exc}") from exc


def canonical_bytes(value) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")


def atomic_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = canonical_bytes(value)
    try:
        fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except OSError as exc:
        raise ToolError(f"cannot write {path}: {exc}") from exc


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    try:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for block in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(block)
        return digest.hexdigest()
    except OSError as exc:
        raise ToolError(f"cannot hash {path}: {exc}") from exc


def require(condition, message):
    if not condition:
        raise ToolError(message)


def check_id(value, where):
    require(isinstance(value, str) and bool(ID_RE.fullmatch(value)), f"{where}: invalid id {value!r}")


def check_xml_text(value, where):
    """Reject characters that XML 1.0 cannot represent before writing an artifact."""
    require(isinstance(value, str), f"{where}: text must be a string")
    for char in value:
        point = ord(char)
        valid = point in {0x9, 0xA, 0xD} or 0x20 <= point <= 0xD7FF or 0xE000 <= point <= 0xFFFD or 0x10000 <= point <= 0x10FFFF
        require(valid, f"{where}: character U+{point:04X} is not valid in XML 1.0")


def finite_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def contract_fields(contract):
    require(isinstance(contract, dict), "case.json.output_contract must be an object")
    if contract.get("type") == "object" and isinstance(contract.get("properties"), dict):
        return contract["properties"]
    return contract


def schema_empty(value):
    """Make a non-assertive empty value from a contract value or JSON-schema descriptor."""
    if isinstance(value, dict):
        kind = value.get("type")
        if isinstance(kind, str) and kind in {"string", "array", "object", "number", "integer", "boolean", "null"}:
            if kind == "string":
                return ""
            if kind == "array":
                return []
            if kind == "object":
                return {key: schema_empty(item) for key, item in value.get("properties", {}).items()}
            return None
        return {key: schema_empty(item) for key, item in value.items()}
    if isinstance(value, list):
        return []
    if isinstance(value, str):
        return ""
    return None


def init_result(case_path: Path, output: Path):
    case = load_json(case_path)
    require(isinstance(case, dict), "case.json must be an object")
    require("case_id" in case and isinstance(case["case_id"], (str, int)) and not isinstance(case["case_id"], bool), "case.json lacks scalar case_id")
    contract = contract_fields(case.get("output_contract"))
    result = {key: schema_empty(value) for key, value in contract.items()}
    result["case_id"] = case["case_id"]
    result["status"] = "partial"
    result["uncertainties"] = [{"kind": "missing_source", "message": "Initialization only; sources and IR are not yet validated.", "element_ids": []}]
    result["failures"] = []
    result["provenance"] = {"tool_version": TOOL_VERSION, "state": "initialized_before_extraction", "case_path": str(case_path)}
    atomic_json(output, result)
    print(f"initialized partial result: {output}")


def resolve_path(raw: str, base: Path) -> Path:
    path = Path(raw)
    return path if path.is_absolute() else (base / path).resolve()


def validate_ref(ref, sources, ir_dir, where):
    require(isinstance(ref, dict), f"{where}: source ref must be object")
    sid = ref.get("source_id")
    require(sid in sources, f"{where}: unknown source_id {sid!r}")
    loc = ref.get("locator")
    require(isinstance(loc, dict), f"{where}: locator missing")
    source = sources[sid]
    source_path = resolve_path(source["path"], ir_dir)
    kind = loc.get("kind")
    if kind == "text_bytes":
        start, end = loc.get("start"), loc.get("end")
        require(isinstance(start, int) and not isinstance(start, bool) and start >= 0, f"{where}: invalid start")
        require(isinstance(end, int) and not isinstance(end, bool) and end >= start, f"{where}: invalid end")
        try:
            data = source_path.read_bytes()
            quote = data[start:end].decode("utf-8")
        except (OSError, UnicodeError) as exc:
            raise ToolError(f"{where}: cannot slice UTF-8 source: {exc}") from exc
        require(quote == loc.get("quote"), f"{where}: quote does not match UTF-8 byte interval")
        require(end > start, f"{where}: empty source interval")
        if "line_start" in loc or "line_end" in loc:
            actual_start = data[:start].count(b"\n") + 1
            actual_end = data[:end].count(b"\n") + 1
            require(loc.get("line_start") == actual_start, f"{where}: line_start mismatch; expected {actual_start}")
            require(loc.get("line_end") == actual_end, f"{where}: line_end mismatch; expected {actual_end}")
    elif kind in {"pdf_page_text", "pdf_page_region"}:
        require(isinstance(loc.get("page"), int) and not isinstance(loc.get("page"), bool) and loc["page"] >= 1, f"{where}: invalid PDF page")
        for field in ("extraction_path", "extraction_sha256", "extractor", "command"):
            require(isinstance(loc.get(field), str) and loc[field], f"{where}: {field} required")
        require(HEX_RE.fullmatch(loc["extraction_sha256"]), f"{where}: invalid extraction hash")
        extraction_path = resolve_path(loc["extraction_path"], ir_dir)
        require(sha256_file(extraction_path) == loc["extraction_sha256"], f"{where}: extraction sidecar hash mismatch")
        extraction = load_json(extraction_path)
        require(extraction.get("source_path") == source["path"], f"{where}: sidecar source_path mismatch")
        require(extraction.get("source_sha256") == source["sha256"], f"{where}: sidecar source hash mismatch")
        if kind == "pdf_page_text":
            require(isinstance(loc.get("start"), int) and not isinstance(loc.get("start"), bool) and loc["start"] >= 0, f"{where}: invalid start")
            require(isinstance(loc.get("end"), int) and not isinstance(loc.get("end"), bool) and loc["end"] > loc["start"], f"{where}: invalid end")
            pages = extraction.get("pages")
            require(isinstance(pages, list) and all(isinstance(page, str) for page in pages), f"{where}: sidecar pages invalid")
            require(loc["page"] <= len(pages), f"{where}: PDF page absent from extraction")
            text = pages[loc["page"] - 1]
            require(text[loc["start"]:loc["end"]] == loc.get("quote"), f"{where}: PDF page quote mismatch")
        else:
            bbox = loc.get("bbox")
            require(isinstance(bbox, list) and len(bbox) == 4 and all(finite_number(value) for value in bbox), f"{where}: bbox must contain four finite numbers")
            x0, y0, x1, y1 = (float(value) for value in bbox)
            require(0 <= x0 < x1 and 0 <= y0 < y1, f"{where}: bbox must have positive area inside page coordinates")
            require(loc.get("coordinate_origin") in {"top_left", "bottom_left"}, f"{where}: coordinate_origin must be top_left or bottom_left")
            sizes = extraction.get("page_sizes")
            require(isinstance(sizes, list) and loc["page"] <= len(sizes), f"{where}: PDF page size absent from extraction")
            size = sizes[loc["page"] - 1]
            require(isinstance(size, dict) and finite_number(size.get("width")) and finite_number(size.get("height")) and size["width"] > 0 and size["height"] > 0 and size.get("unit") == "pt", f"{where}: page size must be positive PDF points")
            require(x1 <= size["width"] and y1 <= size["height"], f"{where}: bbox exceeds the declared PDF page")
    else:
        raise ToolError(f"{where}: unsupported locator kind {kind!r}")


def validate_ir(ir, ir_dir: Path):
    require(isinstance(ir, dict), "IR must be object")
    require(ir.get("schema_version") == "1.0", "schema_version must be '1.0'")
    require(isinstance(ir.get("case_id"), (str, int)) and not isinstance(ir.get("case_id"), bool), "IR case_id missing")
    if isinstance(ir["case_id"], str): check_xml_text(ir["case_id"], "case_id")
    require(isinstance(ir.get("ir_version"), str) and ir["ir_version"], "ir_version required")
    canvas = ir.get("canvas")
    require(isinstance(canvas, dict), "canvas missing")
    for key in ("width", "height"):
        require(isinstance(canvas.get(key), int) and not isinstance(canvas[key], bool) and 64 <= canvas[key] <= 4096, f"canvas.{key} invalid")
    require(isinstance(canvas.get("background"), str) and COLOR_RE.fullmatch(canvas["background"]), "canvas.background invalid")

    raw_sources = ir.get("sources")
    require(isinstance(raw_sources, list) and raw_sources, "sources must be nonempty")
    sources = {}
    for index, source in enumerate(raw_sources):
        where = f"sources[{index}]"
        require(isinstance(source, dict), f"{where}: not object")
        check_id(source.get("id"), where)
        require(source["id"] not in sources, f"{where}: duplicate source id")
        require(isinstance(source.get("path"), str) and source["path"], f"{where}: path required")
        require(isinstance(source.get("sha256"), str) and HEX_RE.fullmatch(source["sha256"]), f"{where}: invalid sha256")
        path = resolve_path(source["path"], ir_dir)
        require(path.is_file(), f"{where}: source not found: {path}")
        require(sha256_file(path) == source["sha256"], f"{where}: source hash mismatch")
        require("source_version" in source, f"{where}: source_version key required (null allowed)")
        sources[source["id"]] = source

    entities = {}
    for index, entity in enumerate(ir.get("entities", [])):
        where = f"entities[{index}]"
        require(isinstance(entity, dict), f"{where}: not object")
        check_id(entity.get("id"), where)
        require(entity["id"] not in entities, f"{where}: duplicate entity id")
        require(isinstance(entity.get("label"), str) and entity["label"], f"{where}: label required")
        check_xml_text(entity["label"], f"{where}.label")
        require(isinstance(entity.get("kind"), str) and entity["kind"], f"{where}: kind required")
        entities[entity["id"]] = entity
    require(entities, "at least one entity required")

    attributes = {}
    for index, attr in enumerate(ir.get("attributes", [])):
        where = f"attributes[{index}]"
        require(isinstance(attr, dict), f"{where}: not object")
        check_id(attr.get("id"), where)
        require(attr["id"] not in attributes, f"{where}: duplicate attribute id")
        require(attr.get("entity_id") in entities, f"{where}: unknown entity_id")
        require(isinstance(attr.get("key"), str) and attr["key"], f"{where}: key required")
        require(isinstance(attr.get("value"), (str, int, float)) and not isinstance(attr.get("value"), bool), f"{where}: value must be scalar")
        if isinstance(attr["value"], float): require(math.isfinite(attr["value"]), f"{where}: value must be finite")
        check_xml_text(attr["key"], f"{where}.key")
        check_xml_text(str(attr["value"]), f"{where}.value")
        if isinstance(attr.get("unit"), str): check_xml_text(attr["unit"], f"{where}.unit")
        require("unit" in attr and (attr["unit"] is None or isinstance(attr["unit"], str)), f"{where}: unit must be string or null")
        attributes[attr["id"]] = attr

    relations = {}
    allowed = {"containment", "parallel", "upstream", "causal", "temporal"}
    for index, rel in enumerate(ir.get("relations", [])):
        where = f"relations[{index}]"
        require(isinstance(rel, dict), f"{where}: not object")
        check_id(rel.get("id"), where)
        require(rel["id"] not in relations, f"{where}: duplicate relation id")
        require(rel.get("type") in allowed, f"{where}: unsupported relation type")
        require("label" in rel and (rel["label"] is None or isinstance(rel["label"], str)), f"{where}: label must be string or null")
        if isinstance(rel["label"], str): check_xml_text(rel["label"], f"{where}.label")
        typ = rel["type"]
        if typ == "containment":
            require(rel.get("parent") in entities, f"{where}: unknown parent")
            children = rel.get("children")
            require(isinstance(children, list) and len(children) >= 1, f"{where}: children required")
            require(all(child in entities for child in children), f"{where}: unknown child")
            require(len(set(children)) == len(children), f"{where}: duplicate child")
            require(rel["parent"] not in children, f"{where}: self containment")
        elif typ == "parallel":
            members = rel.get("members")
            require(isinstance(members, list) and len(members) >= 2, f"{where}: at least two members required")
            require(all(member in entities for member in members), f"{where}: unknown member")
            require(len(set(members)) == len(members), f"{where}: duplicate member")
        else:
            require(rel.get("from") in entities and rel.get("to") in entities, f"{where}: unknown endpoint")
            require(rel["from"] != rel["to"], f"{where}: self loops unsupported")
            if typ == "causal":
                require(rel.get("polarity") in {"positive", "negative", "unspecified"}, f"{where}: invalid causal polarity")
        relations[rel["id"]] = rel

    all_elements = list(entities.values()) + list(attributes.values()) + list(relations.values())
    all_ids = [element["id"] for element in all_elements]
    require(len(set(all_ids)) == len(all_ids), "element IDs must be globally unique")
    for element in all_elements:
        where = f"element {element['id']}"
        refs = element.get("source_refs")
        require(isinstance(refs, list) and refs, f"{where}: source_refs must be nonempty")
        for ref in refs:
            validate_ref(ref, sources, ir_dir, where)
        require(isinstance(element.get("version"), str) and element["version"], f"{where}: version required")
        changes = element.get("change_record")
        require(isinstance(changes, list) and changes, f"{where}: change_record required")
        for change in changes:
            require(isinstance(change, dict) and change.get("version") and change.get("change"), f"{where}: incomplete change record")
        if "layout" in element and element["layout"] is not None:
            box = element["layout"]
            require(isinstance(box, dict), f"{where}: layout must be object or null")
            for key in ("x", "y", "width", "height"):
                require(isinstance(box.get(key), (int, float)) and not isinstance(box[key], bool), f"{where}: layout.{key} invalid")
            require(box["width"] >= 40 and box["height"] >= 30 and box["x"] >= 0 and box["y"] >= 0, f"{where}: layout bounds invalid")

    parent_of = {}
    children_of = {}
    for rel in relations.values():
        if rel["type"] == "containment":
            require(rel["parent"] not in children_of, f"{rel['parent']}: multiple containment relations; combine children into one relation")
            for child in rel["children"]:
                require(child not in parent_of, f"{child}: multiple containment parents")
                parent_of[child] = rel["parent"]
            children_of.setdefault(rel["parent"], []).extend(rel["children"])

    def visit_containment(node, stack):
        require(node not in stack, f"containment cycle at {node}")
        for child in children_of.get(node, []):
            visit_containment(child, stack | {node})
    for node in entities:
        if node not in parent_of:
            visit_containment(node, set())

    graph = {node: [] for node in entities}
    for rel in relations.values():
        if rel["type"] in {"upstream", "causal", "temporal"}:
            graph[rel["from"]].append(rel["to"])
    state = {node: 0 for node in entities}
    ranks = {}
    def visit_flow(node):
        require(state[node] != 1, f"directed cycle at {node}; deterministic baseline does not support feedback")
        if state[node] == 2:
            return
        state[node] = 1
        for target in graph[node]:
            visit_flow(target)
        state[node] = 2
        ranks[node] = 1 + max((ranks[target] for target in graph[node]), default=-1)
    for node in sorted(entities):
        visit_flow(node)

    uncertainties = ir.get("uncertainties", [])
    require(isinstance(uncertainties, list), "uncertainties must be list")
    allowed_uncertainty = {"missing_source", "contradiction", "ambiguity", "rendering_limitation", "runtime_failure"}
    uncertainty_ids = set()
    for index, item in enumerate(uncertainties):
        where = f"uncertainties[{index}]"
        require(isinstance(item, dict), f"{where}: not object")
        check_id(item.get("id"), where)
        require(item["id"] not in uncertainty_ids, f"{where}: duplicate uncertainty id")
        uncertainty_ids.add(item["id"])
        require(item.get("kind") in allowed_uncertainty, f"{where}: invalid kind")
        require(isinstance(item.get("message"), str) and item["message"], f"{where}: message required")
        ids = item.get("element_ids")
        require(isinstance(ids, list) and all(eid in all_ids for eid in ids), f"{where}: unknown element_ids")
        refs = item.get("source_refs", [])
        require(isinstance(refs, list), f"{where}: source_refs must be list")
        if item["kind"] == "contradiction":
            require(len(refs) >= 2, f"{where}: contradiction needs both source refs")
        for ref in refs:
            validate_ref(ref, sources, ir_dir, where)
    for rel in relations.values():
        if rel["type"] == "causal" and rel.get("polarity") == "unspecified":
            require(any(rel["id"] in item["element_ids"] for item in uncertainties), f"{rel['id']}: unspecified causal polarity needs an attached uncertainty")
    return {"entities": entities, "attributes": attributes, "relations": relations, "children_of": children_of, "parent_of": parent_of, "ranks": ranks}


def visual_len(text: str) -> int:
    return sum(2 if ord(char) > 0xFFFF or 0x2E80 <= ord(char) <= 0x9FFF else 1 for char in text)


def directed_gap(left,right,model,default=18):
    related=any(rel["type"] in {"upstream","causal","temporal"} and {rel["from"],rel["to"]}=={left,right} for rel in model["relations"].values())
    return 132 if related else default


def measure_entity(eid, model, attributes_by_entity, memo):
    if eid in memo:
        return memo[eid]
    entity = model["entities"][eid]
    if entity.get("layout"):
        box = entity["layout"]
        own = (float(box["width"]), float(box["height"]))
    else:
        lines = entity["label"].split("\n")
        width = max(120, max(visual_len(line) for line in lines) * 8 + 28)
        attr_count = len(attributes_by_entity.get(eid, []))
        own = (float(width), float(48 + 18 * len(lines) + 18 * attr_count))
    children = sorted(model["children_of"].get(eid, []), key=lambda child: (-model["ranks"][child], child))
    if children:
        sizes = [measure_entity(child, model, attributes_by_entity, memo) for child in children]
        gaps=[directed_gap(left,right,model) for left,right in zip(children,children[1:])]
        own = (max(own[0], sum(size[0] for size in sizes) + sum(gaps) + 36), max(own[1], max(size[1] for size in sizes) + 62))
    memo[eid] = own
    return own


def compute_layout(ir, model):
    attributes_by_entity = {}
    for attr in sorted(model["attributes"].values(), key=lambda item: item["id"]):
        attributes_by_entity.setdefault(attr["entity_id"], []).append(attr)
    memo = {}
    for eid in model["entities"]:
        measure_entity(eid, model, attributes_by_entity, memo)
    roots = [eid for eid in model["entities"] if eid not in model["parent_of"]]
    roots.sort(key=lambda eid: (-model["ranks"][eid], eid))
    boxes = {}
    owners = {}
    x = 30.0
    previous_rank = None
    previous_root = None
    for root in roots:
        rank = model["ranks"][root]
        if previous_root is not None:
            x += directed_gap(previous_root,root,model,42 if rank != previous_rank else 24)
        def place(eid, left, top):
            entity = model["entities"][eid]
            if entity.get("layout"):
                raw = entity["layout"]
                left, top = float(raw["x"]), float(raw["y"])
            width, height = memo[eid]
            boxes[eid] = {"x": left, "y": top, "width": width, "height": height}
            children = sorted(model["children_of"].get(eid, []), key=lambda child: (-model["ranks"][child], child))
            child_x = left + 18
            for child_index,child in enumerate(children):
                child_width = memo[child][0]
                place(child, child_x, top + 44)
                owners[child] = eid
                if child_index+1<len(children):
                    child_x += child_width + directed_gap(child,children[child_index+1],model)
        place(root, x, 82.0)
        x += memo[root][0]
        previous_root = root
        previous_rank = rank
    require(boxes, "layout produced no entities")
    for eid, box in boxes.items():
        require(box["x"] >= 0 and box["y"] >= 0 and box["x"] + box["width"] <= ir["canvas"]["width"] and box["y"] + box["height"] <= ir["canvas"]["height"] - 24, f"layout exceeds canvas for {eid}; enlarge canvas or provide explicit compact layout")
    for parent, children in model["children_of"].items():
        outer = boxes[parent]
        for child in children:
            inner = boxes[child]
            require(inner["x"] >= outer["x"] and inner["y"] >= outer["y"] and inner["x"] + inner["width"] <= outer["x"] + outer["width"] and inner["y"] + inner["height"] <= outer["y"] + outer["height"], f"containment boundary {parent} does not enclose {child}")
    return boxes, attributes_by_entity


def text_value(attr):
    value = str(attr["value"])
    return f"{attr['key']}: {value}" + (f" {attr['unit']}" if attr["unit"] is not None else "")


def source_metadata(element):
    return ",".join(sorted({ref["source_id"] for ref in element["source_refs"]}))


def boundary(box, toward, origin=None):
    cx, cy = origin if origin is not None else (box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    dx, dy = toward[0] - cx, toward[1] - cy
    if abs(dx) < 1e-9 and abs(dy) < 1e-9:
        return cx, cy
    candidates=[]
    if abs(dx)>1e-9:
        for x in (box["x"],box["x"]+box["width"]):
            scale=(x-cx)/dx; y=cy+scale*dy
            if scale>=-1e-9 and box["y"]-1e-9<=y<=box["y"]+box["height"]+1e-9: candidates.append(max(0.0,scale))
    if abs(dy)>1e-9:
        for y in (box["y"],box["y"]+box["height"]):
            scale=(y-cy)/dy; x=cx+scale*dx
            if scale>=-1e-9 and box["x"]-1e-9<=x<=box["x"]+box["width"]+1e-9: candidates.append(max(0.0,scale))
    require(candidates,"connector line does not intersect its entity boundary")
    scale=min(candidates)
    return cx + dx * scale, cy + dy * scale


def directed_offset(rel, model):
    peers = sorted((item for item in model["relations"].values() if item["type"] in {"upstream", "causal", "temporal"} and item["from"] == rel["from"] and item["to"] == rel["to"]), key=lambda item: item["id"])
    return (peers.index(rel) - (len(peers) - 1) / 2) * 18


def relation_geometry(rel, boxes, offset=0):
    a, b = boxes[rel["from"]], boxes[rel["to"]]
    ac = (a["x"] + a["width"] / 2, a["y"] + a["height"] / 2)
    bc = (b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)
    if offset:
        # Keep the shifted origin inside both boxes on compact/diagonal layouts.
        limit=0.8*min(a["width"]/2,a["height"]/2,b["width"]/2,b["height"]/2)
        offset=max(-limit,min(limit,offset))
        center_dx, center_dy = bc[0] - ac[0], bc[1] - ac[1]
        center_length = math.hypot(center_dx, center_dy)
        require(center_length > 8, f"relation {rel['id']} has coincident entity centers")
        shift = (-center_dy / center_length * offset, center_dx / center_length * offset)
        ac = (ac[0] + shift[0], ac[1] + shift[1])
        bc = (bc[0] + shift[0], bc[1] + shift[1])
    # Intersect the (possibly shifted) center line with each rectangle. Shifting
    # already-computed endpoints would detach diagonal parallel edges from ports.
    start = boundary(a, bc, ac)
    end = boundary(b, ac, bc)
    dx, dy = end[0] - start[0], end[1] - start[1]
    length = math.hypot(dx, dy)
    require(length > 8, f"relation {rel['id']} has coincident endpoints")
    unit = (dx / length, dy / length)
    return start, end, unit


def relation_label(rel):
    return rel.get("label") or ("precedes" if rel["type"] == "temporal" else "causes ?" if rel.get("polarity") == "unspecified" else None)


def legend_label(typ, relations):
    if typ == "causal":
        polarities = {rel.get("polarity") for rel in relations}
        names = []
        if "positive" in polarities: names.append("filled arrow = causal positive")
        if "negative" in polarities: names.append("terminal bar = causal negative")
        if "unspecified" in polarities: names.append("dashed arrow = causal polarity unspecified")
        return "; ".join(names)
    return {"containment": "boundary = contains", "parallel": "dotted guide = parallel (no order)", "upstream": "open arrow = upstream", "temporal": "dashed arrow = temporal"}[typ]


def legend_layout(ir, model):
    """One legend geometry/text mapping shared by SVG, PNG and PDF."""
    headers = [{"x": 30, "y": 24, "text": "Relation grammar"}]
    items = []
    legend_x, legend_y = 142, 24
    for typ in sorted({rel["type"] for rel in model["relations"].values()}):
        relations = [rel for rel in model["relations"].values() if rel["type"] == typ]
        label = legend_label(typ, relations)
        item_width = visual_len(label) * 6 + 20
        if legend_x + item_width > ir["canvas"]["width"] - 20:
            legend_y += 17
            headers.append({"x": 30, "y": legend_y, "text": "Grammar (continued)"})
            legend_x = 170
        relation_sources = sorted({ref["source_id"] for rel in relations for ref in rel["source_refs"]})
        items.append({"id": f"_legend-{typ}", "type": typ, "x": legend_x, "y": legend_y, "text": label, "source_ids": relation_sources})
        legend_x += item_width
    return headers, items


def annotation_text(ir):
    return f"Uncertainties: {len(ir['uncertainties'])}; see IR/result.json" if ir.get("uncertainties") else None


def svg_render(ir, model, boxes, attributes_by_entity):
    width, height = ir["canvas"]["width"], ir["canvas"]["height"]
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" data-schema-version="1.0" data-tool-version="{TOOL_VERSION}">',
           f'<title>{escape(str(ir["case_id"]))} source-bound relationship schematic</title>',
           '<desc>Editable source-bound schematic. Scientific facts are identified by stable element IDs and source references.</desc>',
           '<defs><marker id="_arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M 0 0 L 10 5 L 0 10 z" fill="#263238"/></marker><marker id="_arrow-open" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M 0 0 L 10 5 L 0 10" fill="none" stroke="#263238" stroke-width="1.5"/></marker></defs>',
           f'<g id="_layer-background" data-layer="background"><rect x="0" y="0" width="{width}" height="{height}" fill="{ir["canvas"]["background"]}"/></g>',
           '<g id="_layer-containment" data-layer="containment">']
    containment_relations = sorted((rel for rel in model["relations"].values() if rel["type"] == "containment"), key=lambda item: item["id"])
    for rel in containment_relations:
        eid = rel["parent"]
        entity = model["entities"][eid]
        box = boxes[eid]
        out.append(f'<g id={quoteattr(rel["id"])} data-element-id={quoteattr(rel["id"])} data-relation-type="containment" data-source-ids={quoteattr(source_metadata(rel))} data-version={quoteattr(rel["version"])}><rect x="{box["x"]:g}" y="{box["y"]:g}" width="{box["width"]:g}" height="{box["height"]:g}" rx="8" fill="#eef4f8" stroke="#546e7a" stroke-width="1.4"/></g>')
        out.append(f'<g id={quoteattr(eid)} data-element-id={quoteattr(eid)} data-source-ids={quoteattr(source_metadata(entity))} data-version={quoteattr(entity["version"])}>')
        for line_no, line in enumerate(entity["label"].split("\n")):
            out.append(f'<text x="{box["x"]+12:g}" y="{box["y"]+23+17*line_no:g}" font-family="Arial,Helvetica,sans-serif" font-size="15" font-weight="bold" fill="#263238">{escape(line)}</text>')
        out.append('</g>')
    out.extend(['</g>', '<g id="_layer-parallel-guides" data-layer="parallel-guides">'])
    for rel in sorted(model["relations"].values(), key=lambda item: item["id"]):
        if rel["type"] != "parallel":
            continue
        out.append(f'<g id={quoteattr(rel["id"])} data-element-id={quoteattr(rel["id"])} data-relation-type="parallel" data-source-ids={quoteattr(source_metadata(rel))} data-version={quoteattr(rel["version"])}>')
        members = sorted(rel["members"])
        for left, right in zip(members, members[1:]):
            a, b = boxes[left], boxes[right]
            x1, y1 = a["x"] + a["width"] / 2, a["y"] + a["height"] / 2
            x2, y2 = b["x"] + b["width"] / 2, b["y"] + b["height"] / 2
            out.append(f'<line x1="{x1:g}" y1="{y1:g}" x2="{x2:g}" y2="{y2:g}" stroke="#607d8b" stroke-width="1" stroke-dasharray="2 5"/>')
        out.append('</g>')
    out.extend(['</g>', '<g id="_layer-relations" data-layer="relations">'])
    for rel in sorted(model["relations"].values(), key=lambda item: item["id"]):
        if rel["type"] not in {"upstream", "causal", "temporal"}:
            continue
        start, end, unit = relation_geometry(rel, boxes, directed_offset(rel, model))
        dash = ' stroke-dasharray="7 5"' if rel["type"] == "temporal" or rel.get("polarity") == "unspecified" else ""
        marker = ' marker-end="url(#_arrow-open)"' if rel["type"] == "upstream" else (' marker-end="url(#_arrow)"' if rel.get("polarity") != "negative" else "")
        out.append(f'<g id={quoteattr(rel["id"])} data-element-id={quoteattr(rel["id"])} data-relation-type={quoteattr(rel["type"])} data-polarity={quoteattr(str(rel.get("polarity", "")))} data-source-ids={quoteattr(source_metadata(rel))} data-version={quoteattr(rel["version"])}><line x1="{start[0]:g}" y1="{start[1]:g}" x2="{end[0]:g}" y2="{end[1]:g}" stroke="#263238" stroke-width="1.8"{dash}{marker}/>')
        if rel.get("polarity") == "negative":
            px, py = -unit[1] * 8, unit[0] * 8
            out.append(f'<line x1="{end[0]-px:g}" y1="{end[1]-py:g}" x2="{end[0]+px:g}" y2="{end[1]+py:g}" stroke="#263238" stroke-width="2.5"/>')
        label = relation_label(rel)
        if label:
            mx, my = (start[0] + end[0]) / 2, (start[1] + end[1]) / 2 - 7
            out.append(f'<text x="{mx:g}" y="{my:g}" text-anchor="middle" font-family="Arial,Helvetica,sans-serif" font-size="12" fill="#37474f">{escape(label)}</text>')
        out.append('</g>')
    out.extend(['</g>', '<g id="_layer-entities" data-layer="entities">'])
    for eid in sorted(boxes):
        if eid in model["children_of"]:
            continue
        entity = model["entities"][eid]
        box = boxes[eid]
        out.append(f'<g id={quoteattr(eid)} data-element-id={quoteattr(eid)} data-source-ids={quoteattr(source_metadata(entity))} data-version={quoteattr(entity["version"])}><rect x="{box["x"]:g}" y="{box["y"]:g}" width="{box["width"]:g}" height="{box["height"]:g}" rx="7" fill="#ffffff" stroke="#1565c0" stroke-width="1.6"/>')
        for line_no, line in enumerate(entity["label"].split("\n")):
            out.append(f'<text x="{box["x"]+12:g}" y="{box["y"]+23+17*line_no:g}" font-family="Arial,Helvetica,sans-serif" font-size="14" font-weight="bold" fill="#102a43">{escape(line)}</text>')
        out.append('</g>')
    out.extend(['</g>', '<g id="_layer-attributes" data-layer="attributes">'])
    for attr in sorted(model["attributes"].values(), key=lambda item: item["id"]):
        box = boxes[attr["entity_id"]]
        siblings = attributes_by_entity[attr["entity_id"]]
        index = siblings.index(attr)
        y = box["y"] + 42 + 17 * (len(model["entities"][attr["entity_id"]]["label"].split("\n")) - 1) + 18 * index
        out.append(f'<text id={quoteattr(attr["id"])} data-element-id={quoteattr(attr["id"])} data-source-ids={quoteattr(source_metadata(attr))} data-version={quoteattr(attr["version"])} x="{box["x"]+12:g}" y="{y:g}" font-family="Arial,Helvetica,sans-serif" font-size="12" fill="#37474f">{escape(text_value(attr))}</text>')
    out.extend(['</g>', '<g id="_layer-labels" data-layer="labels"></g>', '<g id="_layer-legend" data-layer="legend">'])
    headers, legend_items = legend_layout(ir, model)
    for header in headers:
        out.append(f'<text x="{header["x"]}" y="{header["y"]}" font-family="Arial,Helvetica,sans-serif" font-size="12" font-weight="bold" fill="#37474f">{escape(header["text"])}</text>')
    for item in legend_items:
        out.append(f'<g id={quoteattr(item["id"])} data-relation-type={quoteattr(item["type"])} data-source-ids={quoteattr(",".join(item["source_ids"]))}>')
        out.append(f'<text x="{item["x"]}" y="{item["y"]}" font-family="Arial,Helvetica,sans-serif" font-size="11" fill="#37474f">{escape(item["text"])}</text>')
        out.append('</g>')
    out.extend(['</g>', '<g id="_layer-annotations" data-layer="annotations">'])
    annotation = annotation_text(ir)
    if annotation:
        out.append(f'<text x="30" y="{height-8}" font-family="Arial,Helvetica,sans-serif" font-size="10" fill="#8d4004">{escape(annotation)}</text>')
    out.extend(['</g>', '</svg>'])
    return ("\n".join(out) + "\n").encode("utf-8")


# Tiny deterministic 5x7 fallback glyphs; used only by the preview rasterizer.
FONT = {
"A":["01110","10001","10001","11111","10001","10001","10001"],"B":["11110","10001","10001","11110","10001","10001","11110"],"C":["01111","10000","10000","10000","10000","10000","01111"],"D":["11110","10001","10001","10001","10001","10001","11110"],"E":["11111","10000","10000","11110","10000","10000","11111"],"F":["11111","10000","10000","11110","10000","10000","10000"],"G":["01111","10000","10000","10111","10001","10001","01111"],"H":["10001","10001","10001","11111","10001","10001","10001"],"I":["11111","00100","00100","00100","00100","00100","11111"],"J":["00111","00010","00010","00010","10010","10010","01100"],"K":["10001","10010","10100","11000","10100","10010","10001"],"L":["10000","10000","10000","10000","10000","10000","11111"],"M":["10001","11011","10101","10101","10001","10001","10001"],"N":["10001","11001","10101","10011","10001","10001","10001"],"O":["01110","10001","10001","10001","10001","10001","01110"],"P":["11110","10001","10001","11110","10000","10000","10000"],"Q":["01110","10001","10001","10001","10101","10010","01101"],"R":["11110","10001","10001","11110","10100","10010","10001"],"S":["01111","10000","10000","01110","00001","00001","11110"],"T":["11111","00100","00100","00100","00100","00100","00100"],"U":["10001","10001","10001","10001","10001","10001","01110"],"V":["10001","10001","10001","10001","10001","01010","00100"],"W":["10001","10001","10001","10101","10101","10101","01010"],"X":["10001","10001","01010","00100","01010","10001","10001"],"Y":["10001","10001","01010","00100","00100","00100","00100"],"Z":["11111","00001","00010","00100","01000","10000","11111"],
"0":["01110","10001","10011","10101","11001","10001","01110"],"1":["00100","01100","00100","00100","00100","00100","01110"],"2":["01110","10001","00001","00010","00100","01000","11111"],"3":["11110","00001","00001","01110","00001","00001","11110"],"4":["00010","00110","01010","10010","11111","00010","00010"],"5":["11111","10000","10000","11110","00001","00001","11110"],"6":["01110","10000","10000","11110","10001","10001","01110"],"7":["11111","00001","00010","00100","01000","01000","01000"],"8":["01110","10001","10001","01110","10001","10001","01110"],"9":["01110","10001","10001","01111","00001","00001","01110"],
" ":["00000"]*7,"-":["00000","00000","00000","11111","00000","00000","00000"],"_":["00000","00000","00000","00000","00000","00000","11111"],".":["00000","00000","00000","00000","00000","00110","00110"],",":["00000","00000","00000","00000","00110","00110","00100"],":":["00000","00110","00110","00000","00110","00110","00000"],";":["00000","00110","00110","00000","00110","00110","00100"],"?":["01110","10001","00001","00010","00100","00000","00100"],"/":["00001","00010","00010","00100","01000","01000","10000"],"+":["00000","00100","00100","11111","00100","00100","00000"],"=":["00000","00000","11111","00000","11111","00000","00000"],"(":["00010","00100","01000","01000","01000","00100","00010"],")":["01000","00100","00010","00010","00010","00100","01000"]
}


def rgb(hex_color):
    return tuple(int(hex_color[index:index+2], 16) for index in (1, 3, 5))


class Raster:
    def __init__(self, width, height, background):
        self.width, self.height = width, height
        self.data = bytearray(background * (width * height))
        self.non_ascii = False
    def pixel(self, x, y, color):
        x, y = int(x), int(y)
        if 0 <= x < self.width and 0 <= y < self.height:
            offset = (y * self.width + x) * 3
            self.data[offset:offset+3] = bytes(color)
    def rect(self, box, color, thickness=1, fill=None):
        x0, y0 = int(box["x"]), int(box["y"])
        x1, y1 = int(box["x"] + box["width"]), int(box["y"] + box["height"])
        if fill:
            for y in range(max(0,y0), min(self.height,y1+1)):
                start = (y*self.width+max(0,x0))*3
                end = (y*self.width+min(self.width,x1+1))*3
                self.data[start:end] = bytes(fill) * max(0, (end-start)//3)
        for offset in range(thickness):
            for x in range(x0, x1+1):
                self.pixel(x,y0+offset,color); self.pixel(x,y1-offset,color)
            for y in range(y0,y1+1):
                self.pixel(x0+offset,y,color); self.pixel(x1-offset,y,color)
    def line(self, start, end, color, thickness=1, dashed=False):
        x0,y0 = int(round(start[0])),int(round(start[1])); x1,y1 = int(round(end[0])),int(round(end[1]))
        dx,dy = abs(x1-x0),-abs(y1-y0); sx = 1 if x0<x1 else -1; sy = 1 if y0<y1 else -1; err=dx+dy; step=0
        while True:
            if not dashed or (step//7)%2 == 0:
                for ox in range(-(thickness//2), thickness//2+1):
                    for oy in range(-(thickness//2), thickness//2+1): self.pixel(x0+ox,y0+oy,color)
            if x0==x1 and y0==y1: break
            e2=2*err
            if e2>=dy: err+=dy; x0+=sx
            if e2<=dx: err+=dx; y0+=sy
            step+=1
    def triangle(self, points, color):
        def sign(p, a, b): return (p[0]-b[0])*(a[1]-b[1])-(a[0]-b[0])*(p[1]-b[1])
        a,b,c=points
        for y in range(max(0,int(min(p[1] for p in points))),min(self.height-1,int(max(p[1] for p in points)))+1):
            for x in range(max(0,int(min(p[0] for p in points))),min(self.width-1,int(max(p[0] for p in points)))+1):
                p=(x+0.5,y+0.5); values=(sign(p,a,b),sign(p,b,c),sign(p,c,a))
                if not (any(value<0 for value in values) and any(value>0 for value in values)): self.pixel(x,y,color)
    def text(self, x, y, text, color, scale=1):
        cursor=int(x)
        for char in text:
            glyph=FONT.get(char.upper())
            if glyph is None:
                self.non_ascii=True
                glyph=FONT["?"]
            for row,bits in enumerate(glyph):
                for col,bit in enumerate(bits):
                    if bit=="1":
                        for oy in range(scale):
                            for ox in range(scale): self.pixel(cursor+col*scale+ox,int(y)+row*scale+oy,color)
            cursor += 6*scale
    def png(self):
        raw=b"".join(b"\x00"+bytes(self.data[y*self.width*3:(y+1)*self.width*3]) for y in range(self.height))
        def chunk(kind,data): return struct.pack(">I",len(data))+kind+data+struct.pack(">I",binascii.crc32(kind+data)&0xffffffff)
        return b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",self.width,self.height,8,2,0,0,0))+chunk(b"IDAT",zlib.compress(raw,9))+chunk(b"IEND",b"")


def raster_render(ir, model, boxes, attributes_by_entity):
    canvas=ir["canvas"]; raster=Raster(canvas["width"],canvas["height"],rgb(canvas["background"]))
    dark=(38,50,56); blue=(21,101,192)
    for eid,box in boxes.items():
        if eid in model["children_of"]:
            raster.rect(box,(84,110,122),1,(238,244,248))
            for line_no,value in enumerate(model["entities"][eid]["label"].split("\n")):
                raster.text(box["x"]+8,box["y"]+8+17*line_no,value,dark,1)
    for rel in model["relations"].values():
        if rel["type"]=="parallel":
            members=sorted(rel["members"])
            for left,right in zip(members,members[1:]):
                a,b=boxes[left],boxes[right]
                raster.line((a["x"]+a["width"]/2,a["y"]+a["height"]/2),(b["x"]+b["width"]/2,b["y"]+b["height"]/2),(96,125,139),1,True)
        elif rel["type"] in {"upstream","causal","temporal"}:
            start,end,unit=relation_geometry(rel,boxes,directed_offset(rel,model))
            dashed=rel["type"]=="temporal" or rel.get("polarity")=="unspecified"
            raster.line(start,end,dark,1,dashed)
            if rel.get("polarity")=="negative":
                perp=(-unit[1]*8,unit[0]*8); raster.line((end[0]-perp[0],end[1]-perp[1]),(end[0]+perp[0],end[1]+perp[1]),dark,2)
            else:
                back=(end[0]-unit[0]*10,end[1]-unit[1]*10); perp=(-unit[1]*5,unit[0]*5)
                if rel["type"]=="upstream":
                    raster.line(end,(back[0]+perp[0],back[1]+perp[1]),dark,1); raster.line(end,(back[0]-perp[0],back[1]-perp[1]),dark,1)
                else:
                    raster.triangle((end,(back[0]+perp[0],back[1]+perp[1]),(back[0]-perp[0],back[1]-perp[1])),dark)
            label=relation_label(rel)
            if label:
                mx,my=(start[0]+end[0])/2,(start[1]+end[1])/2-14
                raster.text(mx-visual_len(label)*3,my,label,dark,1)
    for eid,box in boxes.items():
        if eid not in model["children_of"]:
            raster.rect(box,blue,1,(255,255,255))
            for line_no,value in enumerate(model["entities"][eid]["label"].split("\n")):
                raster.text(box["x"]+8,box["y"]+8+17*line_no,value,dark,1)
    for attr in model["attributes"].values():
        box=boxes[attr["entity_id"]]; siblings=attributes_by_entity[attr["entity_id"]]; index=siblings.index(attr)
        line_count=len(model["entities"][attr["entity_id"]]["label"].split("\n"))
        y=box["y"]+35+17*(line_count-1)+18*index; raster.text(box["x"]+12,y,text_value(attr),dark,1)
    headers,items=legend_layout(ir,model)
    for header in headers: raster.text(header["x"],header["y"]-7,header["text"],dark,1)
    for item in items: raster.text(item["x"],item["y"]-7,item["text"],dark,1)
    annotation=annotation_text(ir)
    if annotation: raster.text(30,canvas["height"]-15,annotation,(141,64,4),1)
    return raster.png(), raster.non_ascii


def pdf_escape(text):
    encoded=text.encode("latin-1","replace").decode("latin-1")
    escaped=encoded.replace("\\","\\\\").replace("(","\\(").replace(")","\\)")
    return escaped.replace("\r","\\r").replace("\n","\\n").replace("\t","\\t").replace("\b","\\b").replace("\f","\\f")


def pdf_render(ir, model, boxes, attributes_by_entity):
    width,height=ir["canvas"]["width"],ir["canvas"]["height"]
    background=tuple(channel/255 for channel in rgb(ir["canvas"]["background"]))
    commands=[" ".join(f"{channel:.6g}" for channel in background)+" rg",f"0 0 {width} {height} re f"]
    visible_text=[]
    def ypdf(y): return height-y
    def rect(box,stroke,fill):
        commands.append(f"[] 0 d {stroke[0]} {stroke[1]} {stroke[2]} RG {fill[0]} {fill[1]} {fill[2]} rg 1.2 w {box['x']:g} {height-box['y']-box['height']:g} {box['width']:g} {box['height']:g} re B")
    def line(start,end,dash=False,width_line=1.5):
        commands.append((" [5 4] 0 d" if dash else " [] 0 d")+f" 0.15 0.20 0.22 RG {width_line:g} w {start[0]:g} {ypdf(start[1]):g} m {end[0]:g} {ypdf(end[1]):g} l S")
    def arrowhead(end,unit,filled):
        back=(end[0]-unit[0]*10,end[1]-unit[1]*10); perp=(-unit[1]*5,unit[0]*5)
        left=(back[0]+perp[0],back[1]+perp[1]); right=(back[0]-perp[0],back[1]-perp[1])
        if filled:
            commands.append(f"0.15 0.20 0.22 rg {end[0]:g} {ypdf(end[1]):g} m {left[0]:g} {ypdf(left[1]):g} l {right[0]:g} {ypdf(right[1]):g} l h f")
        else:
            line(end,left); line(end,right)
    def text(x,y,value,size=11,color="0.10 0.16 0.20"):
        visible_text.append(value)
        commands.append(f"BT /F1 {size} Tf {color} rg {x:g} {ypdf(y):g} Td ({pdf_escape(value)}) Tj ET")
    for eid,box in boxes.items():
        if eid in model["children_of"]:
            rect(box,(0.33,0.43,0.48),(0.93,0.96,0.97))
            for line_no,value in enumerate(model["entities"][eid]["label"].split("\n")): text(box["x"]+12,box["y"]+23+17*line_no,value,15)
    for rel in model["relations"].values():
        if rel["type"]=="parallel":
            members=sorted(rel["members"])
            for left,right in zip(members,members[1:]):
                a,b=boxes[left],boxes[right]; line((a["x"]+a["width"]/2,a["y"]+a["height"]/2),(b["x"]+b["width"]/2,b["y"]+b["height"]/2),True,0.7)
        elif rel["type"] in {"upstream","causal","temporal"}:
            start,end,unit=relation_geometry(rel,boxes,directed_offset(rel,model)); line(start,end,rel["type"]=="temporal" or rel.get("polarity")=="unspecified")
            if rel.get("polarity")=="negative":
                perp=(-unit[1]*8,unit[0]*8); line((end[0]-perp[0],end[1]-perp[1]),(end[0]+perp[0],end[1]+perp[1]),False,2.2)
            else: arrowhead(end,unit,rel["type"]!="upstream")
            label=relation_label(rel)
            if label:
                mx,my=(start[0]+end[0])/2,(start[1]+end[1])/2-7
                text(mx-visual_len(label)*3,my,label,12)
    for eid,box in boxes.items():
        if eid not in model["children_of"]:
            rect(box,(0.08,0.40,0.76),(1,1,1))
            for line_no,value in enumerate(model["entities"][eid]["label"].split("\n")): text(box["x"]+12,box["y"]+23+17*line_no,value,14)
    for attr in model["attributes"].values():
        box=boxes[attr["entity_id"]]; siblings=attributes_by_entity[attr["entity_id"]]; index=siblings.index(attr)
        line_count=len(model["entities"][attr["entity_id"]]["label"].split("\n"))
        text(box["x"]+12,box["y"]+42+17*(line_count-1)+18*index,text_value(attr),12)
    headers,items=legend_layout(ir,model)
    for header in headers: text(header["x"],header["y"],header["text"],12)
    for item in items: text(item["x"],item["y"],item["text"],11)
    annotation=annotation_text(ir)
    if annotation: text(30,height-8,annotation,10,"0.55 0.25 0.02")
    commands.append("[] 0 d")
    stream="\n".join(commands).encode("latin-1")
    objects=[b"<< /Type /Catalog /Pages 2 0 R >>",b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {width} {height}] /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>".encode(),b"<< /Length "+str(len(stream)).encode()+b" >>\nstream\n"+stream+b"\nendstream",b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"]
    output=bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"); offsets=[0]
    for index,obj in enumerate(objects,1):
        offsets.append(len(output)); output.extend(f"{index} 0 obj\n".encode()+obj+b"\nendobj\n")
    xref=len(output); output.extend(f"xref\n0 {len(objects)+1}\n".encode()+b"0000000000 65535 f \n")
    for offset in offsets[1:]: output.extend(f"{offset:010d} 00000 n \n".encode())
    output.extend(f"trailer\n<< /Size {len(objects)+1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return bytes(output), any(ord(char)>255 for value in visible_text for char in value)


def audit_svg(data, width, height, expected_ids=()):
    try:
        root=ET.fromstring(data)
    except (ET.ParseError,UnicodeError) as exc:
        raise ToolError(f"generated SVG is not XML: {exc}") from exc
    require(root.tag.endswith("svg"),"SVG root missing")
    require(root.get("viewBox")==f"0 0 {width} {height}","SVG viewBox mismatch")
    require(root.get("width")==str(width) and root.get("height")==str(height),"SVG width/height do not match viewBox")
    nodes=list(root.iter()); by_id={}; duplicates=set()
    for node in nodes:
        node_id=node.get("id")
        if node_id:
            if node_id in by_id: duplicates.add(node_id)
            by_id[node_id]=node
    require(not duplicates,f"SVG contains duplicate IDs: {sorted(duplicates)}")
    layers=[node.get("data-layer") for node in root.iter() if node.get("data-layer")]
    expected=["background","containment","parallel-guides","relations","entities","attributes","labels","legend","annotations"]
    require(layers==expected,f"SVG layers mismatch: {layers}")
    for node in nodes:
        layer=node.get("data-layer")
        if layer: require(node.get("id")==f"_layer-{layer}",f"SVG layer ID mismatch for {layer}")
        element_id=node.get("data-element-id")
        if element_id: require(node.get("id")==element_id,f"SVG scientific ID/data-element-id mismatch for {element_id}")
        for attribute,value in node.attrib.items():
            if attribute.split("}")[-1] in {"marker","marker-start","marker-mid","marker-end"} and value:
                match=re.fullmatch(r"url\(#([^)]+)\)",value)
                require(match is not None and match.group(1) in by_id and by_id[match.group(1)].tag.endswith("marker"),f"unresolved SVG marker reference {value!r}")
    element_ids={node.get("data-element-id") for node in root.iter() if node.get("data-element-id")}
    require(set(expected_ids).issubset(element_ids),f"SVG missing element IDs: {sorted(set(expected_ids)-element_ids)}")
    return {"xml_parse":"pass","viewBox":root.get("viewBox"),"width":width,"height":height,"layers":layers,"unique_ids":"pass","marker_references":"pass","text_elements":sum(1 for node in root.iter() if node.tag.endswith("text")),"element_ids":"pass"}


def audit_png(data,width,height):
    require(data.startswith(b"\x89PNG\r\n\x1a\n"),"PNG signature missing")
    require(data[12:16]==b"IHDR","PNG IHDR missing")
    actual=struct.unpack(">II",data[16:24]); require(actual==(width,height),f"PNG dimensions mismatch: {actual}")
    bit_depth,color_type=data[24],data[25]
    require(bit_depth==8 and color_type in {2,6},"PNG must be 8-bit RGB or RGBA")
    channels={2:3,6:4}[color_type]
    pos=8; compressed=[]; ended=False
    while pos < len(data):
        require(pos+12 <= len(data),"PNG truncated chunk")
        size=struct.unpack(">I",data[pos:pos+4])[0]
        require(pos+12+size <= len(data),"PNG truncated payload")
        kind=data[pos+4:pos+8]; payload=data[pos+8:pos+8+size]
        crc=struct.unpack(">I",data[pos+8+size:pos+12+size])[0]
        require((binascii.crc32(kind+payload)&0xffffffff)==crc,f"PNG CRC mismatch in {kind!r}")
        if kind==b"IDAT": compressed.append(payload)
        if kind==b"IEND":
            require(size==0 and pos+12==len(data),"PNG IEND invalid or trailing bytes")
            ended=True
        pos += size+12
    require(ended and compressed,"PNG IEND/IDAT missing")
    try:
        raw=zlib.decompress(b"".join(compressed))
    except zlib.error as exc:
        raise ToolError(f"PNG zlib stream invalid: {exc}") from exc
    stride=1+width*channels
    require(len(raw)==height*stride,"PNG decompressed scanline size mismatch")
    require(all(raw[row*stride] in {0,1,2,3,4} for row in range(height)),"PNG uses an invalid scanline filter")
    return {"signature":"pass","width":width,"height":height,"bit_depth":bit_depth,"color_type":"RGB" if color_type==2 else "RGBA","chunks_crc":"pass","zlib":"pass"}


def audit_pdf(data,width,height,fallback=False):
    header=re.match(rb"%PDF-(\d\.\d)",data)
    require(header is not None,"PDF header missing")
    require(b"%%EOF" in data[-2048:],"PDF EOF missing")
    matches=list(re.finditer(rb"startxref\s+(\d+)\s+%%EOF\s*$",data))
    require(matches,"PDF startxref missing")
    offset=int(matches[-1].group(1)); require(0 <= offset < len(data),"PDF startxref offset outside file")
    require(data[offset:offset+4]==b"xref" or re.match(rb"\d+\s+\d+\s+obj",data[offset:]),"PDF xref/xref-stream offset invalid")
    media=re.search(rb"/MediaBox\s*\[\s*0\s+0\s+([0-9.]+)\s+([0-9.]+)\s*\]",data)
    if fallback:
        require(media is not None,"fallback PDF MediaBox missing")
        require(abs(float(media.group(1))-width)<0.01 and abs(float(media.group(2))-height)<0.01,"PDF MediaBox mismatch")
    return {"header":"PDF-"+header.group(1).decode(),"xref":"pass","eof":"pass","page_width":float(media.group(1)) if media else None,"page_height":float(media.group(2)) if media else None,"font":"Helvetica base font" if fallback else "not established by container audit","font_embedded":False if fallback else None}


def _number(node,name,default=0.0):
    try:
        value=float(node.get(name,default))
        return value if math.isfinite(value) else default
    except (TypeError,ValueError):
        return default


def _hex_color(value,default="#ffffff"):
    return value if isinstance(value,str) and COLOR_RE.fullmatch(value) else default


def _luminance(color):
    values=[]
    for channel in rgb(_hex_color(color)):
        srgb=channel/255
        values.append(srgb/12.92 if srgb<=0.04045 else ((srgb+0.055)/1.055)**2.4)
    return 0.2126*values[0]+0.7152*values[1]+0.0722*values[2]


def contrast_ratio(first,second):
    a,b=sorted((_luminance(first),_luminance(second)),reverse=True)
    return (a+0.05)/(b+0.05)


def _text_box(node):
    size=max(0.1,_number(node,"font-size",12))
    text="".join(node.itertext())
    width=0.0
    for char in text:
        if char.isspace(): factor=0.34
        elif 0x2E80<=ord(char)<=0x9FFF or ord(char)>0xFFFF: factor=1.0
        elif char in "iljItf.,:;'|!": factor=0.32
        elif char in "mwMW@#%": factor=0.88
        else: factor=0.60
        width+=factor*size
    x=_number(node,"x"); y=_number(node,"y")
    anchor=node.get("text-anchor","start")
    if anchor=="middle": x-=width/2
    elif anchor=="end": x-=width
    return {"x":x,"y":y-size,"width":width,"height":size*1.25}


def _intersection(a,b):
    x0=max(a["x"],b["x"]); y0=max(a["y"],b["y"])
    x1=min(a["x"]+a["width"],b["x"]+b["width"]); y1=min(a["y"]+a["height"],b["y"]+b["height"])
    return max(0.0,x1-x0)*max(0.0,y1-y0)


def _inside(inner,outer,tolerance=0.1):
    return inner["x"]>=outer["x"]-tolerance and inner["y"]>=outer["y"]-tolerance and inner["x"]+inner["width"]<=outer["x"]+outer["width"]+tolerance and inner["y"]+inner["height"]<=outer["y"]+outer["height"]+tolerance


def _segment_intersection(a,b,c,d):
    def orient(p,q,r): return (q[0]-p[0])*(r[1]-p[1])-(q[1]-p[1])*(r[0]-p[0])
    o1,o2,o3,o4=orient(a,b,c),orient(a,b,d),orient(c,d,a),orient(c,d,b)
    if o1*o2<0 and o3*o4<0:
        denominator=(a[0]-b[0])*(c[1]-d[1])-(a[1]-b[1])*(c[0]-d[0])
        if abs(denominator)<1e-9: return None
        px=((a[0]*b[1]-a[1]*b[0])*(c[0]-d[0])-(a[0]-b[0])*(c[0]*d[1]-c[1]*d[0]))/denominator
        py=((a[0]*b[1]-a[1]*b[0])*(c[1]-d[1])-(a[1]-b[1])*(c[0]*d[1]-c[1]*d[0]))/denominator
        return px,py
    return None


def _line_crosses_box(start,end,box):
    # Liang-Barsky clipping; touching only at a declared endpoint is handled by caller.
    dx,dy=end[0]-start[0],end[1]-start[1]
    t0,t1=0.0,1.0
    for p,q in ((-dx,start[0]-box["x"]),(dx,box["x"]+box["width"]-start[0]),(-dy,start[1]-box["y"]),(dy,box["y"]+box["height"]-start[1])):
        if abs(p)<1e-12:
            if q<0: return False
            continue
        ratio=q/p
        if p<0:
            if ratio>t1: return False
            t0=max(t0,ratio)
        else:
            if ratio<t0: return False
            t1=min(t1,ratio)
    return t1-t0>1e-6


def design_audit(ir_path:Path,svg_path:Path,output:Path|None=None,final_scale=1.0,min_font=7.0,min_stroke=0.5,strict=False):
    """Audit final-size legibility, collisions, connectors, palette and provenance."""
    require(isinstance(final_scale,(int,float)) and math.isfinite(final_scale) and final_scale>0,"--final-scale must be positive")
    ir=load_json(ir_path); model=validate_ir(ir,ir_path.parent)
    boxes,attributes_by_entity=compute_layout(ir,model)
    try:
        tree=ET.parse(svg_path); root=tree.getroot()
    except (OSError,ET.ParseError) as exc:
        raise ToolError(f"cannot parse SVG for design audit: {exc}") from exc
    nodes=list(root.iter()); by_id={}; duplicates=set()
    for node in nodes:
        node_id=node.get("id")
        if node_id:
            if node_id in by_id: duplicates.add(node_id)
            by_id[node_id]=node
    issues=[]
    def issue(severity,code,message,element_id=None):
        record={"severity":severity,"code":code,"message":message}
        if element_id: record["element_id"]=element_id
        issues.append(record)
    for node_id in sorted(duplicates): issue("error","duplicate_svg_id",f"duplicate SVG id {node_id}",node_id)
    canvas={"x":0.0,"y":0.0,"width":float(ir["canvas"]["width"]),"height":float(ir["canvas"]["height"])}
    parent_map={child:parent for parent in nodes for child in list(parent)}
    text_records=[]
    for node in nodes:
        if not node.tag.endswith("text"): continue
        box=_text_box(node); text="".join(node.itertext())
        text_records.append((node,box))
        font_size=_number(node,"font-size",12)
        if font_size*final_scale+1e-9<min_font:
            issue("error","minimum_font",f"font {font_size:g} at final scale is {font_size*final_scale:g}; minimum is {min_font:g}",node.get("id"))
        if not _inside(box,canvas,0.5): issue("error","text_canvas_overflow",f"text {text!r} exceeds the canvas",node.get("id"))
        owner=None; ancestor=parent_map.get(node)
        while ancestor is not None:
            candidate=ancestor.get("data-element-id")
            if candidate in model["entities"]: owner=candidate; break
            ancestor=parent_map.get(ancestor)
        element_id=node.get("data-element-id")
        if owner is None and element_id in model["attributes"]: owner=model["attributes"][element_id]["entity_id"]
        if owner:
            if not _inside(box,boxes[owner],1.0): issue("error","text_box_overflow",f"text {text!r} overflows entity {owner}",owner)
            background="#eef4f8" if owner in model["children_of"] else "#ffffff"
        else: background=ir["canvas"]["background"]
        ratio=contrast_ratio(node.get("fill","#000000"),background)
        if ratio<4.5: issue("error","text_contrast",f"estimated contrast {ratio:.2f}:1 is below 4.5:1 for {text!r}",owner or node.get("id"))
    for index,(left,abox) in enumerate(text_records):
        for right,bbox in text_records[index+1:]:
            if left is right: continue
            if _intersection(abox,bbox)>1.0:
                issue("error","text_collision",f"text labels collide: {''.join(left.itertext())!r} and {''.join(right.itertext())!r}",left.get("id"))
    def is_ancestor(ancestor,node):
        while node in model["parent_of"]:
            node=model["parent_of"][node]
            if node==ancestor: return True
        return False
    for i,left in enumerate(sorted(boxes)):
        box=boxes[left]
        stroke_width=1.4 if left in model["children_of"] else 1.6
        if box["x"]-stroke_width/2<0 or box["y"]-stroke_width/2<0 or box["x"]+box["width"]+stroke_width/2>canvas["width"] or box["y"]+box["height"]+stroke_width/2>canvas["height"]:
            issue("error","entity_stroke_clipped",f"entity {left} stroke extends beyond the canvas",left)
        for right in sorted(boxes)[i+1:]:
            if _intersection(boxes[left],boxes[right])>1 and not is_ancestor(left,right) and not is_ancestor(right,left):
                issue("error","entity_collision",f"entity boxes {left} and {right} overlap",left)
    for node in nodes:
        stroke=node.get("stroke")
        if not stroke or stroke=="none": continue
        width=_number(node,"stroke-width",1.0)
        if width*final_scale+1e-9<min_stroke: issue("error","minimum_stroke",f"stroke {width:g} at final scale is below {min_stroke:g}",node.get("id"))
        if COLOR_RE.fullmatch(stroke) and contrast_ratio(stroke,ir["canvas"]["background"])<3.0:
            issue("warning","stroke_contrast",f"stroke {stroke} has low contrast against the canvas; retain a non-color cue",node.get("id"))
    directed=[]
    for rel in sorted(model["relations"].values(),key=lambda item:item["id"]):
        group=by_id.get(rel["id"])
        if group is None:
            issue("error","missing_element",f"missing SVG group for {rel['id']}",rel["id"]); continue
        expected_sources=source_metadata(rel)
        if group.get("data-source-ids")!=expected_sources or group.get("data-version")!=rel["version"]:
            issue("error","source_mapping",f"source/version metadata mismatch for {rel['id']}",rel["id"])
        if rel["type"] not in {"upstream","causal","temporal"}: continue
        lines=[node for node in list(group) if node.tag.endswith("line")]
        if not lines:
            issue("error","missing_connector",f"directed relation {rel['id']} has no line",rel["id"]); continue
        start,end,unit=relation_geometry(rel,boxes,directed_offset(rel,model)); line=lines[0]
        actual_start=(_number(line,"x1"),_number(line,"y1")); actual_end=(_number(line,"x2"),_number(line,"y2"))
        if math.dist(start,actual_start)>0.05 or math.dist(end,actual_end)>0.05:
            issue("error","ambiguous_endpoint",f"connector endpoints differ from declared source/target boundary geometry for {rel['id']}",rel["id"])
        expected_marker="url(#_arrow-open)" if rel["type"]=="upstream" else ("url(#_arrow)" if rel.get("polarity")!="negative" else None)
        if line.get("marker-end")!=expected_marker: issue("error","relation_grammar",f"marker does not encode relation semantics for {rel['id']}",rel["id"])
        if (rel["type"]=="temporal" or rel.get("polarity")=="unspecified") and not line.get("stroke-dasharray"):
            issue("error","noncolor_cue",f"dashed non-color cue missing for {rel['id']}",rel["id"])
        if rel.get("polarity")=="negative" and len(lines)<2: issue("error","noncolor_cue",f"inhibition bar missing for {rel['id']}",rel["id"])
        for eid,box in boxes.items():
            if eid in {rel["from"],rel["to"]} or is_ancestor(eid,rel["from"]) or is_ancestor(eid,rel["to"]): continue
            if _line_crosses_box(start,end,box): issue("error","connector_through_node",f"connector {rel['id']} crosses unrelated entity {eid}",rel["id"])
        directed.append((rel["id"],start,end,rel["from"],rel["to"]))
    for index,(rid,a,b,af,at) in enumerate(directed):
        for other,c,d,bf,bt in directed[index+1:]:
            if {af,at}=={bf,bt}: continue
            point=_segment_intersection(a,b,c,d)
            if point is not None: issue("error","connector_crossing",f"connectors {rid} and {other} cross at ({point[0]:.2f},{point[1]:.2f})",rid)
    for element in list(model["entities"].values())+list(model["attributes"].values()):
        node=by_id.get(element["id"])
        if node is None: issue("error","missing_element",f"missing SVG element {element['id']}",element["id"])
        else:
            if node.get("data-source-ids")!=source_metadata(element) or node.get("data-version")!=element["version"]:
                issue("error","source_mapping",f"source/version metadata mismatch for {element['id']}",element["id"])
            actual_text=["".join(text.itertext()) for text in node.iter() if text.tag.endswith("text")]
            expected_text=element["label"].split("\n") if element["id"] in model["entities"] else [text_value(element)]
            if actual_text!=expected_text: issue("error","editable_text_mapping",f"editable SVG text does not match IR for {element['id']}",element["id"])
    for rel in model["relations"].values():
        expected=relation_label(rel)
        if rel["type"] in {"upstream","causal","temporal"} and expected:
            node=by_id.get(rel["id"])
            actual=[] if node is None else ["".join(text.itertext()) for text in node.iter() if text.tag.endswith("text")]
            if actual!=[expected]: issue("error","editable_text_mapping",f"relation label text does not match IR for {rel['id']}",rel["id"])
    present=sorted({rel["type"] for rel in model["relations"].values()})
    for typ in present:
        legend=by_id.get(f"_legend-{typ}")
        if legend is None: issue("error","legend_mapping",f"relation type {typ} lacks a mapped legend entry")
        else:
            expected=sorted({ref["source_id"] for rel in model["relations"].values() if rel["type"]==typ for ref in rel["source_refs"]})
            actual=sorted(filter(None,(legend.get("data-source-ids") or "").split(",")))
            if actual!=expected: issue("error","legend_mapping",f"legend {typ} does not map all contributing sources")
    # Prove byte determinism independently of filesystem paths and export metadata.
    expected_svg=svg_render(ir,model,boxes,attributes_by_entity)
    actual_svg=svg_path.read_bytes()
    deterministic=actual_svg==expected_svg
    if not deterministic: issue("error","deterministic_rerender","SVG differs from a deterministic rerender of the same normalized IR/tool")
    report={"schema_version":"1.0","tool_version":TOOL_VERSION,"ir_sha256":sha256_bytes(canonical_bytes(ir)),"svg_sha256":sha256_bytes(actual_svg),"final_scale":final_scale,"min_font_size":min_font,"min_stroke":min_stroke,"deterministic_rerender":deterministic,"source_preserving_edit":"use audit-edit for IR revisions or local-edit for one native SVG text/version patch","status":"fail" if any(item["severity"]=="error" for item in issues) or (strict and issues) else "pass_with_warnings" if issues else "pass","issue_counts":{"error":sum(item["severity"]=="error" for item in issues),"warning":sum(item["severity"]=="warning" for item in issues)},"issues":issues,"limits":"Geometry and color checks are conservative estimates; inspect the actual final-size PNG/PDF for font substitution and visual fidelity."}
    if output: atomic_json(output,report)
    return report


def verify_rerender(ir_path:Path,svg_path:Path,output:Path|None=None):
    ir=load_json(ir_path); model=validate_ir(ir,ir_path.parent); boxes,attrs=compute_layout(ir,model)
    expected=svg_render(ir,model,boxes,attrs); actual=svg_path.read_bytes()
    report={"status":"pass" if actual==expected else "fail","tool_version":TOOL_VERSION,"ir_sha256":sha256_bytes(canonical_bytes(ir)),"expected_svg_sha256":sha256_bytes(expected),"actual_svg_sha256":sha256_bytes(actual),"byte_identical":actual==expected}
    if output: atomic_json(output,report)
    require(actual==expected,"deterministic rerender mismatch")
    return report


def _element_core(element):
    return {key:value for key,value in element.items() if key not in {"version","change_record"}}


def audit_edit(before_ir_path:Path,after_ir_path:Path,before_svg:Path,after_svg:Path,output:Path):
    before=load_json(before_ir_path); after=load_json(after_ir_path)
    before_model=validate_ir(before,before_ir_path.parent); after_model=validate_ir(after,after_ir_path.parent)
    require(before["case_id"]==after["case_id"],"edit changed case_id")
    before_sources={item["id"]:(item["path"],item["sha256"]) for item in before["sources"]}
    after_sources={item["id"]:(item["path"],item["sha256"]) for item in after["sources"]}
    require(before_sources==after_sources,"source-preserving edit changed source paths or hashes; refresh evidence only through a new reviewed source version")
    changes=[]; errors=[]
    for kind in ("entities","attributes","relations"):
        old=before_model[kind]; new=after_model[kind]
        for element_id in sorted(set(old)|set(new)):
            if element_id not in old: changes.append({"id":element_id,"operation":"add"}); continue
            if element_id not in new:
                changes.append({"id":element_id,"operation":"remove"})
                edit_record=after.get("edit_record",[])
                if not isinstance(edit_record,list) or not any(isinstance(item,dict) and item.get("element_id")==element_id and item.get("operation")=="remove" and item.get("rationale") and item.get("source_refs") for item in edit_record):
                    errors.append(f"removed element {element_id} lacks an edit_record rationale and source_refs")
                continue
            if _element_core(old[element_id])==_element_core(new[element_id]):
                if old[element_id].get("version")!=new[element_id].get("version") or old[element_id].get("change_record")!=new[element_id].get("change_record"):
                    errors.append(f"unchanged element {element_id} has version/change-record drift")
                continue
            if old[element_id].get("version")==new[element_id].get("version"): errors.append(f"changed element {element_id} did not change version")
            old_changes=old[element_id].get("change_record",[]); new_changes=new[element_id].get("change_record",[])
            if new_changes[:len(old_changes)]!=old_changes or len(new_changes)<=len(old_changes): errors.append(f"changed element {element_id} must append to its prior change record")
            changes.append({"id":element_id,"operation":"update","before_version":old[element_id].get("version"),"after_version":new[element_id].get("version")})
    def xml_ids(path):
        root=ET.parse(path).getroot(); result={}
        for node in root.iter():
            if node.get("id"):
                require(node.get("id") not in result,f"duplicate SVG id in edit artifact: {node.get('id')}")
                result[node.get("id")]=node
        return result
    old_nodes=xml_ids(before_svg); new_nodes=xml_ids(after_svg)
    changed_ids={item["id"] for item in changes}
    def canonical(node):
        return (node.tag,tuple(sorted(node.attrib.items())),(node.text or "").strip(),tuple(canonical(child) for child in list(node)))
    scientific_ids=set(before_model["entities"])|set(before_model["attributes"])|set(before_model["relations"])
    for element_id in sorted((set(old_nodes)&set(new_nodes)&scientific_ids)-changed_ids):
        if canonical(old_nodes[element_id])!=canonical(new_nodes[element_id]): errors.append(f"unchanged SVG element {element_id} differs")
    for element_id in sorted(set(old_nodes)-set(new_nodes)):
        if element_id not in changed_ids and element_id in set(before_model["entities"])|set(before_model["attributes"])|set(before_model["relations"]): errors.append(f"scientific SVG element {element_id} removed without an IR change")
    report={"schema_version":"1.0","tool_version":TOOL_VERSION,"before_ir_sha256":sha256_bytes(canonical_bytes(before)),"after_ir_sha256":sha256_bytes(canonical_bytes(after)),"before_svg_sha256":sha256_file(before_svg),"after_svg_sha256":sha256_file(after_svg),"source_hashes_preserved":before_sources==after_sources,"changes":changes,"errors":errors,"status":"pass" if not errors else "fail"}
    atomic_json(output,report)
    require(not errors,"source-preserving edit audit failed; see "+str(output)+": "+"; ".join(errors))
    return report


def _tag_end(data,start):
    quote=None
    for index in range(start,len(data)):
        char=chr(data[index])
        if quote:
            if char==quote: quote=None
        elif char in {'\"',"'"}: quote=char
        elif char==">": return index
    raise ToolError("unterminated XML start tag")


def local_edit(input_svg:Path,output_svg:Path,element_id:str,expected_old:str,new_text:str,expected_version:str,new_version:str,rationale:str,evidence:str,audit_path:Path):
    """Patch exactly one simple SVG text node and its element version in place.

    The input is never overwritten. All bytes outside the matched text and
    data-version value are retained, including unrelated native SVG features.
    """
    check_id(element_id,"local-edit element_id")
    for value,where in ((expected_old,"expected_old"),(new_text,"new_text"),(expected_version,"expected_version"),(new_version,"new_version")):
        check_xml_text(value,where)
    require(expected_old!=new_text,"local-edit new_text must differ from expected_old")
    require(expected_version!=new_version,"local-edit new_version must differ from expected_version")
    require(isinstance(rationale,str) and rationale and isinstance(evidence,str) and evidence,"local-edit rationale and evidence are required")
    input_svg=input_svg.resolve(); output_svg=output_svg.resolve(); audit_path=audit_path.resolve()
    require(input_svg!=output_svg,"local-edit refuses to overwrite the input source SVG")
    require(audit_path not in {input_svg,output_svg},"local-edit audit path must be separate")
    try: data=input_svg.read_bytes()
    except OSError as exc: raise ToolError(f"cannot read source SVG: {exc}") from exc
    parser=expat.ParserCreate()
    stack=[]; ids=[]; targets=[]; texts=[]
    def start(name,attrs):
        start_index=parser.CurrentByteIndex
        node_id=attrs.get("id")
        if node_id: ids.append(node_id)
        inside=node_id==element_id or any(item.get("id")==element_id for item in stack)
        if node_id==element_id: targets.append({"start":start_index,"attrs":attrs})
        info={"name":name,"id":node_id}
        if name=="text" and inside: info["text_start"]=start_index
        stack.append(info)
    def end(name):
        info=stack.pop()
        if "text_start" in info:
            texts.append({"start":info["text_start"],"end_tag":parser.CurrentByteIndex})
    parser.StartElementHandler=start; parser.EndElementHandler=end
    try: parser.Parse(data,True)
    except (expat.ExpatError,UnicodeError) as exc: raise ToolError(f"source SVG is not XML: {exc}") from exc
    require(ids.count(element_id)==1,f"local-edit target must have exactly one id {element_id!r}")
    require(len(targets)==1,f"local-edit target {element_id!r} not found")
    matches=[]
    for item in texts:
        content_start=_tag_end(data,item["start"])+1
        raw=data[content_start:item["end_tag"]]
        if b"<" in raw: continue
        try:
            decoded=ET.fromstring(b"<t>"+raw+b"</t>").text or ""
        except ET.ParseError as exc: raise ToolError(f"cannot decode target SVG text: {exc}") from exc
        if decoded==expected_old: matches.append((content_start,item["end_tag"]))
    require(len(matches)==1,f"local-edit expected_old must match exactly one simple text node under {element_id}; matched {len(matches)}")
    target=targets[0]; tag_finish=_tag_end(data,target["start"]); raw_tag=data[target["start"]:tag_finish+1]
    versions=list(re.finditer(rb"data-version\s*=\s*([\"'])(.*?)\1",raw_tag,re.DOTALL))
    require(len(versions)==1,f"local-edit target {element_id} needs exactly one data-version")
    require(target["attrs"].get("data-version")==expected_version,f"local-edit expected_version mismatch for {element_id}")
    version_match=versions[0]
    replacements=[(matches[0][0],matches[0][1],escape(new_text).encode("utf-8")),(target["start"]+version_match.start(2),target["start"]+version_match.end(2),escape(new_version,{"\"":"&quot;","'":"&apos;"}).encode("utf-8"))]
    revised=data
    for start_offset,end_offset,replacement in sorted(replacements,reverse=True): revised=revised[:start_offset]+replacement+revised[end_offset:]
    try:
        revised_root=ET.fromstring(revised)
    except ET.ParseError as exc: raise ToolError(f"local edit would create invalid XML: {exc}") from exc
    revised_target=[node for node in revised_root.iter() if node.get("id")==element_id]
    require(len(revised_target)==1 and revised_target[0].get("data-version")==new_version,"local-edit version verification failed")
    revised_text=["".join(node.itertext()) for node in revised_target[0].iter() if node.tag.endswith("text")]
    require(revised_text.count(new_text)==1,"local-edit new text verification failed")
    report={"schema_version":"1.0","tool_version":TOOL_VERSION,"status":"pass","operation":"local_text_edit","element_id":element_id,"input_svg":str(input_svg),"output_svg":str(output_svg),"input_sha256":sha256_bytes(data),"output_sha256":sha256_bytes(revised),"source_ids":(target["attrs"].get("data-source-ids") or "").split(","),"expected_old":expected_old,"new_text":new_text,"before_version":expected_version,"after_version":new_version,"rationale":rationale,"evidence":evidence,"changed_ranges":[{"start":start,"end":end} for start,end,_ in replacements],"all_other_bytes_preserved":True,"input_unchanged":True}
    output_svg.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(prefix=output_svg.name+".",suffix=".tmp",dir=output_svg.parent)
    try:
        with os.fdopen(fd,"wb") as handle:
            handle.write(revised); handle.flush(); os.fsync(handle.fileno())
        os.replace(tmp,output_svg)
    except OSError as exc:
        try: os.unlink(tmp)
        except OSError: pass
        raise ToolError(f"cannot write locally edited SVG: {exc}") from exc
    atomic_json(audit_path,report)
    return report


def write_bytes(path,data):
    try:
        path.write_bytes(data)
    except OSError as exc:
        raise ToolError(f"cannot write {path}: {exc}") from exc


def _program_version(command):
    try:
        completed=subprocess.run(command,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=20,check=False)
        return completed.stdout.strip().splitlines()[0] if completed.stdout.strip() else "version unavailable"
    except (OSError,subprocess.SubprocessError):
        return "version unavailable"


def discover_renderer(requested="auto"):
    """Return an actually importable/executable renderer; never assume installation."""
    names=("cairosvg","rsvg-convert","inkscape","vl-convert","pymupdf") if requested=="auto" else (requested,)
    attempted=[]
    for name in names:
        if name in ("cairosvg", "pymupdf"):
            try:
                module=importlib.import_module(name)
                version=getattr(module,"VersionBind","unknown") if name=="pymupdf" else getattr(module,"__version__","unknown")
                return {"name":name,"version":version,"module":module}
            except (ImportError,OSError) as exc: attempted.append(f"{name}: {exc}")
            continue
        executable=shutil.which(name)
        if executable:
            return {"name":name,"version":_program_version([executable,"--version"]),"executable":executable}
        attempted.append(f"{name}: executable not found")
    if requested=="fallback": return {"name":"fallback","version":TOOL_VERSION}
    return {"name":None,"attempted":attempted}


def external_export(backend,svg_path,png_path,pdf_path,width,height):
    name=backend["name"]
    if name=="pymupdf":
        module=backend["module"]
        with module.open(str(svg_path)) as svg:
            pdf=svg.convert_to_pdf()
        with module.open(stream=pdf,filetype="pdf") as doc:
            page=doc[0]
            pix=page.get_pixmap(matrix=module.Matrix(width/page.rect.width,height/page.rect.height),alpha=False)
            pix.save(str(png_path))
        pdf_path.write_bytes(pdf)
        return ["PyMuPDF SVG to PDF", "PyMuPDF PDF rasterization; visually verify marker and font fidelity"]
    if name=="cairosvg":
        module=backend["module"]
        module.svg2png(url=str(svg_path),write_to=str(png_path),output_width=width,output_height=height)
        module.svg2pdf(url=str(svg_path),write_to=str(pdf_path))
        return ["cairosvg.svg2png(url=SVG, output_width=%d, output_height=%d)"%(width,height),"cairosvg.svg2pdf(url=SVG)"]
    executable=backend["executable"]
    if name=="rsvg-convert":
        commands=[[executable,"-f","png","-w",str(width),"-h",str(height),"-o",str(png_path),str(svg_path)],[executable,"-f","pdf","-o",str(pdf_path),str(svg_path)]]
    elif name=="inkscape":
        commands=[[executable,str(svg_path),"--export-type=png",f"--export-filename={png_path}",f"--export-width={width}",f"--export-height={height}"],[executable,str(svg_path),"--export-type=pdf",f"--export-filename={pdf_path}"]]
    elif name=="vl-convert":
        commands=[[executable,"svg2png","--input",str(svg_path),"--output",str(png_path)],[executable,"svg2pdf","--input",str(svg_path),"--output",str(pdf_path)]]
    else: raise ToolError(f"unsupported external renderer {name}")
    for command in commands:
        completed=subprocess.run(command,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,timeout=120,check=False)
        if completed.returncode!=0: raise ToolError(f"renderer command failed ({completed.returncode}): {command!r}: {completed.stderr.strip() or completed.stdout.strip()}")
    return commands


def _render_unstaged(ir_path,out_dir,stem,renderer="auto",strict_design=False,final_scale=1.0,min_font=7.0,min_stroke=0.5):
    require(re.fullmatch(r"[A-Za-z][A-Za-z0-9_.-]*",stem) is not None,"invalid --stem")
    ir=load_json(ir_path); model=validate_ir(ir,ir_path.parent)
    boxes,attributes_by_entity=compute_layout(ir,model)
    out_dir.mkdir(parents=True,exist_ok=True)
    svg_path=out_dir/(stem+".svg"); png_path=out_dir/(stem+".png"); pdf_path=out_dir/(stem+".pdf"); audit_path=out_dir/"export_audit.json"; design_path=out_dir/"design_audit.json"
    artifacts={}; errors=[]; warnings=[]
    try:
        svg=svg_render(ir,model,boxes,attributes_by_entity); write_bytes(svg_path,svg)
        artifacts["svg"]={"path":str(svg_path),"sha256":sha256_bytes(svg),"bytes":len(svg),"audit":audit_svg(svg,ir["canvas"]["width"],ir["canvas"]["height"],[item["id"] for item in list(model["entities"].values())+list(model["attributes"].values())+list(model["relations"].values())])}
    except Exception as exc:
        errors.append({"artifact":"svg","kind":"runtime_failure","message":str(exc)})
    backend=discover_renderer(renderer)
    renderer_record={key:value for key,value in backend.items() if key!="module"}
    if backend.get("name") and backend["name"]!="fallback" and "svg" in artifacts:
        try:
            commands=external_export(backend,svg_path,png_path,pdf_path,ir["canvas"]["width"],ir["canvas"]["height"])
            renderer_record["commands"]=commands
            for fmt,path in (("png",png_path),("pdf",pdf_path)):
                data=path.read_bytes()
                checked=audit_png(data,ir["canvas"]["width"],ir["canvas"]["height"]) if fmt=="png" else audit_pdf(data,ir["canvas"]["width"],ir["canvas"]["height"],False)
                artifacts[fmt]={"path":str(path),"sha256":sha256_bytes(data),"bytes":len(data),"audit":checked}
            warnings.append("External export container checks passed; font embedding and visual fidelity remain unconfirmed until rendered-page inspection.")
        except Exception as exc:
            errors.append({"artifact":"external_exports","kind":"runtime_failure","message":str(exc),"renderer":renderer_record})
    elif renderer!="auto" and renderer!="fallback" and not backend.get("name"):
        errors.append({"artifact":"png_pdf","kind":"runtime_failure","message":"requested renderer unavailable: "+"; ".join(backend["attempted"]),"renderer":renderer_record})
    else:
        backend={"name":"fallback","version":TOOL_VERSION}; renderer_record=backend.copy()
        if renderer=="auto": warnings.append("No high-fidelity SVG renderer was discovered; using the declared dependency-free preview fallback.")
        try:
            png,non_ascii=raster_render(ir,model,boxes,attributes_by_entity); write_bytes(png_path,png)
            artifacts["png"]={"path":str(png_path),"sha256":sha256_bytes(png),"bytes":len(png),"audit":audit_png(png,ir["canvas"]["width"],ir["canvas"]["height"])}
            warnings.append("Dependency-free PNG uses a 5x7 ASCII fallback font; it is a structural preview, not publication typography.")
            if non_ascii: warnings.append("PNG preview replaced non-ASCII or unsupported characters with fallback glyphs; labels need a high-fidelity renderer.")
        except Exception as exc:
            errors.append({"artifact":"png","kind":"runtime_failure","message":str(exc)})
        try:
            pdf,non_latin=pdf_render(ir,model,boxes,attributes_by_entity); write_bytes(pdf_path,pdf)
            artifacts["pdf"]={"path":str(pdf_path),"sha256":sha256_bytes(pdf),"bytes":len(pdf),"audit":audit_pdf(pdf,ir["canvas"]["width"],ir["canvas"]["height"],True)}
            warnings.append("PDF uses non-embedded Helvetica base font; font embedding and journal compliance are not certified.")
            if non_latin: warnings.append("PDF fallback replaced characters outside Latin-1; use a Unicode-capable renderer for final labels.")
        except Exception as exc:
            errors.append({"artifact":"pdf","kind":"runtime_failure","message":str(exc)})
    design={"status":"fail","issues":[{"severity":"error","code":"missing_svg","message":"SVG was not written"}]}
    if "svg" in artifacts:
        try:
            design=design_audit(ir_path,svg_path,design_path,final_scale,min_font,min_stroke,strict_design)
            if design["status"]!="pass": warnings.append(f"Design audit status: {design['status']}; inspect design_audit.json and final-size exports.")
            if strict_design and design["status"]=="fail": errors.append({"artifact":"design_audit","kind":"rendering_limitation","message":"strict design audit failed; see design_audit.json"})
        except Exception as exc:
            errors.append({"artifact":"design_audit","kind":"runtime_failure","message":str(exc)})
    element_records=[]
    for element in list(model["entities"].values())+list(model["attributes"].values())+list(model["relations"].values()):
        element_records.append({"id":element["id"],"source_refs":element["source_refs"],"version":element["version"],"change_record":element["change_record"],"export":{"svg_id":element["id"] if "svg" in artifacts else None,"svg_emitted":"svg" in artifacts,"png_emitted":"png" in artifacts,"pdf_emitted":"pdf" in artifacts,"status":"emitted" if len(artifacts)==3 else "partial"}})
    audit={"schema_version":"1.0","tool_version":TOOL_VERSION,"ir_sha256":sha256_bytes(canonical_bytes(ir)),"case_id":ir["case_id"],"deterministic":design.get("deterministic_rerender",False),"status":"failed" if not artifacts else ("partial" if errors else "pass_with_limits"),"renderer":renderer_record,"design_audit":{"path":str(design_path),"status":design.get("status"),"issue_counts":design.get("issue_counts")},"artifacts":artifacts,"elements":element_records,"warnings":warnings,"errors":errors,"scientific_validation":"source locators and declared semantics checked; scientific correctness still requires review","journal_compliance":"not certified"}
    atomic_json(audit_path,audit)
    if errors: raise ToolError("one or more exports/audits failed; see export_audit.json")


def render(ir_path,out_dir,stem,renderer="auto",strict_design=False,final_scale=1.0,min_font=7.0,min_stroke=0.5):
    """Render in staging and publish a self-consistent bundle only on success."""
    out_dir=out_dir.resolve(); out_dir.mkdir(parents=True,exist_ok=True)
    names=(stem+".svg",stem+".png",stem+".pdf","export_audit.json","design_audit.json")
    preserved={name:sha256_file(out_dir/name) for name in names if (out_dir/name).is_file()}
    staging=Path(tempfile.mkdtemp(prefix=f".{stem}.render-",dir=out_dir))
    try:
        _render_unstaged(ir_path,staging,stem,renderer,strict_design,final_scale,min_font,min_stroke)
        audit=load_json(staging/"export_audit.json")
        for fmt,record in audit.get("artifacts",{}).items(): record["path"]=str(out_dir/(stem+"."+fmt))
        audit["design_audit"]["path"]=str(out_dir/"design_audit.json")
        audit["publication"]="atomic staged bundle; renderer commands record their actual temporary staging paths"
        atomic_json(staging/"export_audit.json",audit)
        # The audit is published last so it never describes not-yet-published files.
        published=[]; backups={}
        try:
            for name in (stem+".svg",stem+".png",stem+".pdf","design_audit.json","export_audit.json"):
                target=out_dir/name; backup=staging/(name+".previous")
                if target.exists(): os.replace(target,backup); backups[name]=backup
                os.replace(staging/name,target); published.append(name)
        except Exception:
            for name in reversed(published):
                try: (out_dir/name).unlink()
                except OSError: pass
            for name,backup in backups.items():
                if backup.exists(): os.replace(backup,out_dir/name)
            raise
        failure_path=out_dir/(stem+".render_failure.json")
        if failure_path.exists(): failure_path.unlink()
    except Exception as exc:
        staged_audit=None
        try:
            if (staging/"export_audit.json").is_file(): staged_audit=load_json(staging/"export_audit.json")
        except ToolError: staged_audit=None
        failure={"schema_version":"1.0","tool_version":TOOL_VERSION,"status":"failed","kind":"runtime_failure","message":str(exc),"case_id":staged_audit.get("case_id") if staged_audit else None,"renderer":staged_audit.get("renderer") if staged_audit else {"requested":renderer},"errors":staged_audit.get("errors",[]) if staged_audit else [],"preserved_existing":preserved,"published_new_artifacts":False}
        atomic_json(out_dir/(stem+".render_failure.json"),failure)
        if isinstance(exc,ToolError): raise
        raise ToolError(f"render failed; previous bundle preserved: {exc}") from exc
    finally:
        shutil.rmtree(staging,ignore_errors=True)
    print(f"rendered {out_dir/(stem+'.svg')}, {out_dir/(stem+'.png')}, {out_dir/(stem+'.pdf')}; renderer {audit['renderer'].get('name')}; audits {out_dir/'export_audit.json'}, {out_dir/'design_audit.json'}")


def expected_contract_keys(value):
    if isinstance(value,dict):
        kind=value.get("type")
        if isinstance(kind,str) and kind in {"string","array","object","number","integer","boolean","null"}:
            return expected_contract_keys(value.get("properties",{})) if kind=="object" else None
        return {key:expected_contract_keys(item) for key,item in value.items()}
    return None


def audit_result(case_path,result_path,artifact_dir):
    case=load_json(case_path); result=load_json(result_path)
    artifact_root=artifact_dir.resolve()
    def require_final_artifact(path):
        resolved=path.resolve()
        try: resolved.relative_to(artifact_root)
        except ValueError: raise ToolError(f"final artifact is outside artifact directory: {resolved}")
        require(resolved.is_file(),f"referenced final artifact missing: {resolved}")
    require(isinstance(result,dict),"result must be object")
    require(result.get("case_id")==case.get("case_id"),"result case_id does not exactly match case")
    require(result.get("status") in STATUS,"result status must be complete, partial, or failed")
    contract=contract_fields(case.get("output_contract"))
    def check_keys(template,actual,path="output_contract"):
        require(isinstance(actual,dict),f"{path}: result value must be object")
        for key,subtemplate in template.items():
            require(key in actual,f"{path}: missing result field {key}")
            if subtemplate is not None: check_keys(subtemplate,actual[key],f"{path}.{key}")
    check_keys({key:expected_contract_keys(value) for key,value in contract.items()},result)
    def check_contract_paths(template,actual):
        if not isinstance(template,dict): return
        for key,subtemplate in template.items():
            value=actual[key]
            if isinstance(subtemplate,dict) and isinstance(value,dict): check_contract_paths(subtemplate,value)
            elif isinstance(value,str) and value:
                path=Path(value)
                if path.is_absolute(): require_final_artifact(path)
                elif path.suffix.lower() in {".svg",".png",".pdf",".json"}: require_final_artifact(artifact_root/path)
    check_contract_paths({key:expected_contract_keys(value) for key,value in contract.items()},result)
    for field in ("uncertainties","failures"):
        require(isinstance(result.get(field),list),f"result.{field} must be list")
    def check_paths(value):
        if isinstance(value,dict):
            for item in value.values(): check_paths(item)
        elif isinstance(value,list):
            for item in value: check_paths(item)
        elif isinstance(value,str) and value.startswith("/app/output/"):
            require_final_artifact(Path(value))
    check_paths(result)
    export_audit=artifact_dir/"export_audit.json"
    if result["status"]=="complete":
        require(export_audit.is_file(),"complete status requires export_audit.json")
        audit=load_json(export_audit)
        require(audit.get("case_id")==case.get("case_id"),"export audit case_id mismatch")
        require(audit.get("status")=="pass_with_limits","complete result requires all three exports; unresolved export errors found")
        require(audit.get("deterministic") is True,"complete result requires a byte-identical deterministic SVG rerender")
        design_path=artifact_dir/"design_audit.json"
        require(design_path.is_file(),"complete status requires design_audit.json")
        design=load_json(design_path)
        require(design.get("status") in {"pass","pass_with_warnings"},"complete result has unresolved design-audit errors")
        require(design.get("svg_sha256")==audit.get("artifacts",{}).get("svg",{}).get("sha256"),"design audit does not match final SVG")
        require(audit.get("elements"),"export audit lacks per-element records")
        for record in audit["elements"]:
            require(isinstance(record,dict) and record.get("id"),"malformed per-element export record")
            require(record.get("source_refs") and record.get("version") and record.get("change_record"),f"incomplete provenance for {record.get('id')}")
            exported=record.get("export",{})
            require(all(exported.get(f"{fmt}_emitted") is True for fmt in ("svg","png","pdf")),f"incomplete exports for {record['id']}")
            require(exported.get("svg_id")==record["id"],f"SVG ID mismatch for {record['id']}")
        for fmt in ("svg","png","pdf"):
            require(fmt in audit.get("artifacts",{}),f"complete result missing {fmt} audit")
            artifact=Path(audit["artifacts"][fmt]["path"])
            require_final_artifact(artifact)
            require(sha256_file(artifact)==audit["artifacts"][fmt]["sha256"],f"audited artifact hash changed: {artifact}")
    print(f"result audit passed: {result_path}")


def build_parser():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version",action="version",version=TOOL_VERSION)
    sub=parser.add_subparsers(dest="command",required=True)
    p=sub.add_parser("init-result",help="write an early partial result with the full output contract")
    p.add_argument("--case",type=Path,required=True); p.add_argument("--output",type=Path,required=True)
    p=sub.add_parser("validate-ir",help="validate schema, semantics, source hashes, and exact locators")
    p.add_argument("--ir",type=Path,required=True)
    p=sub.add_parser("render",help="validate and render layered SVG, real PNG/PDF, design and export audits")
    p.add_argument("--ir",type=Path,required=True); p.add_argument("--out-dir",type=Path,required=True); p.add_argument("--stem",default="schematic")
    p.add_argument("--renderer",choices=("auto","cairosvg","rsvg-convert","inkscape","vl-convert","pymupdf","fallback"),default="auto",help="discovered final renderer; auto falls back with explicit warnings")
    p.add_argument("--strict-design",action="store_true",help="fail rendering when design warnings or errors remain")
    p.add_argument("--final-scale",type=float,default=1.0,help="final SVG-unit multiplier; use target_width_pt/canvas_width for publication-size checks")
    p.add_argument("--min-font-size",type=float,default=7.0); p.add_argument("--min-stroke",type=float,default=0.5)
    p=sub.add_parser("audit-design",help="audit overflow, collisions, connectors, contrast, legend/source maps and rerender")
    p.add_argument("--ir",type=Path,required=True); p.add_argument("--svg",type=Path,required=True); p.add_argument("--output",type=Path)
    p.add_argument("--final-scale",type=float,default=1.0); p.add_argument("--min-font-size",type=float,default=7.0); p.add_argument("--min-stroke",type=float,default=0.5); p.add_argument("--strict",action="store_true")
    p=sub.add_parser("verify-rerender",help="require byte-identical SVG from unchanged IR")
    p.add_argument("--ir",type=Path,required=True); p.add_argument("--svg",type=Path,required=True); p.add_argument("--output",type=Path)
    p=sub.add_parser("audit-edit",help="verify a targeted source-preserving before/after edit")
    p.add_argument("--before-ir",type=Path,required=True); p.add_argument("--after-ir",type=Path,required=True); p.add_argument("--before-svg",type=Path,required=True); p.add_argument("--after-svg",type=Path,required=True); p.add_argument("--output",type=Path,required=True)
    p=sub.add_parser("local-edit",help="patch one native SVG text with expected old text/version and an audit")
    p.add_argument("--input",type=Path,required=True); p.add_argument("--output",type=Path,required=True); p.add_argument("--element-id",required=True)
    p.add_argument("--expected-old",required=True); p.add_argument("--new-text",required=True); p.add_argument("--expected-version",required=True); p.add_argument("--new-version",required=True)
    p.add_argument("--rationale",required=True); p.add_argument("--evidence",required=True); p.add_argument("--audit",type=Path,required=True)
    p=sub.add_parser("audit-result",help="audit exact case ID, contract keys, paths, and export records")
    p.add_argument("--case",type=Path,required=True); p.add_argument("--result",type=Path,required=True); p.add_argument("--artifact-dir",type=Path,required=True)
    return parser


def main(argv=None):
    args=build_parser().parse_args(argv)
    try:
        if args.command=="init-result": init_result(args.case,args.output)
        elif args.command=="validate-ir":
            ir=load_json(args.ir); model=validate_ir(ir,args.ir.parent)
            print(f"IR valid: {len(model['entities'])} entities, {len(model['attributes'])} attributes, {len(model['relations'])} relations")
        elif args.command=="render": render(args.ir,args.out_dir,args.stem,args.renderer,args.strict_design,args.final_scale,args.min_font_size,args.min_stroke)
        elif args.command=="audit-design":
            report=design_audit(args.ir,args.svg,args.output,args.final_scale,args.min_font_size,args.min_stroke,args.strict)
            print(f"design audit {report['status']}: {report['issue_counts']['error']} errors, {report['issue_counts']['warning']} warnings")
            if report["status"]=="fail": return 1
        elif args.command=="verify-rerender":
            report=verify_rerender(args.ir,args.svg,args.output); print(f"deterministic rerender passed: {report['actual_svg_sha256']}")
        elif args.command=="audit-edit":
            report=audit_edit(args.before_ir,args.after_ir,args.before_svg,args.after_svg,args.output); print(f"source-preserving edit audit passed: {len(report['changes'])} changed elements")
        elif args.command=="local-edit":
            report=local_edit(args.input,args.output,args.element_id,args.expected_old,args.new_text,args.expected_version,args.new_version,args.rationale,args.evidence,args.audit); print(f"local SVG edit passed: {args.element_id} {args.expected_version} -> {args.new_version}")
        elif args.command=="audit-result": audit_result(args.case,args.result,args.artifact_dir)
        return 0
    except ToolError as exc:
        print(f"ERROR: {exc}",file=sys.stderr); return 2
    except Exception as exc:
        print(f"RUNTIME FAILURE: {type(exc).__name__}: {exc}",file=sys.stderr); return 3


if __name__=="__main__":
    sys.exit(main())
