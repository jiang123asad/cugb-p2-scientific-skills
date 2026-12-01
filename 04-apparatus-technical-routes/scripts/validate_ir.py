#!/usr/bin/env python3
"""Validate the source-bound apparatus entity-port-connection-step-flow IR.

Usage: python validate_ir.py IR.json [--strict]
Exit 0: valid; 1: validation errors (or warnings with --strict); 2: I/O/JSON error.
Only Python's standard library is required.
"""
import argparse
import json
import math
import re
import sys

ID_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.-]*$")
DIRECTIONS = {"in", "out", "bidirectional", "unknown"}
MEDIA = {"material", "energy", "information", "other"}
ROLES = {"main", "recycle", "waste", "bypass", "other"}
OBJECT_ROLES = {"instrument", "sample", "environment", "control", "junction",
                "process", "route_stage", "decision", "failure", "terminator", "other"}
CHANNELS = {"bulk", "pressure", "signal", "beam", "mechanical", "temporal", "other"}
STEP_KINDS = {"operation", "decision", "branch", "merge", "terminal", "failure"}
NON_PHYSICAL_ROLES = {"process", "route_stage", "decision", "failure", "terminator"}


def no_duplicate_keys(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("duplicate JSON key: %s" % key)
        out[key] = value
    return out


def load_json(path):
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle, object_pairs_hook=no_duplicate_keys)


def require_id(item, path, errors, field="id"):
    value = item.get(field) if isinstance(item, dict) else None
    if not isinstance(value, str) or not ID_RE.match(value):
        errors.append(path + ": " + field + " must match " + ID_RE.pattern)
        return None
    return value


def index_items(items, path, errors, id_field="id"):
    result = {}
    if not isinstance(items, list):
        errors.append(path + ": required array is missing or not an array")
        return result
    for pos, item in enumerate(items):
        where = "%s[%d]" % (path, pos)
        if not isinstance(item, dict):
            errors.append(where + ": must be an object")
            continue
        item_id = require_id(item, where, errors, id_field)
        if item_id is None:
            continue
        if item_id in result:
            errors.append(where + ": duplicate " + id_field + " " + item_id)
        else:
            result[item_id] = item
    return result


def check_locators(item, path, source_ids, errors):
    locators = item.get("source_locators")
    if not isinstance(locators, list) or not locators:
        errors.append(path + ": source_locators must be a nonempty array")
        return
    for pos, locator in enumerate(locators):
        where = "%s.source_locators[%d]" % (path, pos)
        if not isinstance(locator, dict):
            errors.append(where + ": must be an object")
            continue
        source_id = locator.get("source_id")
        if source_id not in source_ids:
            errors.append(where + ": unknown source_id " + repr(source_id))
        if not isinstance(locator.get("locator"), str) or not locator["locator"].strip():
            errors.append(where + ": locator must be a nonempty string")


def endpoint_ref(value, path, ports, errors):
    if not isinstance(value, dict):
        errors.append(path + ": endpoint must be an object")
        return None
    entity_id = value.get("entity_id")
    port_id = value.get("port_id")
    key = (entity_id, port_id)
    if key not in ports:
        errors.append(path + ": unknown entity/port endpoint %s/%s" % (entity_id, port_id))
        return None
    return key


def check_optional_text(item, field, path, errors):
    if field in item and (not isinstance(item[field], str) or not item[field].strip()):
        errors.append("%s: %s must be a nonempty string when supplied" % (path, field))


def check_position(port, path, errors):
    if "position" not in port:
        return
    position = port["position"]
    if (not isinstance(position, list) or len(position) != 2
            or any(not isinstance(value, (int, float)) or isinstance(value, bool)
                   or not math.isfinite(value) for value in position)):
        errors.append(path + ": position must be [x, y] with finite SVG viewBox coordinates")


def cyclic_components(nodes, edges):
    """Return nontrivial SCCs and self-loops; any returned component is cyclic."""
    adjacency = {node: set() for node in nodes}
    for source, target in edges:
        adjacency[source].add(target)
    index = 0
    indices = {}
    low = {}
    stack = []
    on_stack = set()
    components = []

    def visit(node):
        nonlocal index
        indices[node] = index
        low[node] = index
        index += 1
        stack.append(node)
        on_stack.add(node)
        for target in sorted(adjacency[node]):
            if target not in indices:
                visit(target)
                low[node] = min(low[node], low[target])
            elif target in on_stack:
                low[node] = min(low[node], indices[target])
        if low[node] == indices[node]:
            component = []
            while True:
                member = stack.pop()
                on_stack.remove(member)
                component.append(member)
                if member == node:
                    break
            if len(component) > 1 or any(node in adjacency[node] for node in component):
                components.append(sorted(component))

    for node in sorted(nodes):
        if node not in indices:
            visit(node)
    return components


def validate(data):
    errors = []
    warnings = []
    if not isinstance(data, dict):
        return ["root: must be an object"], warnings
    if not isinstance(data.get("case_id"), str) or not data["case_id"].strip():
        errors.append("root: case_id must be a nonempty string")
    if not isinstance(data.get("schema_version"), str):
        errors.append("root: schema_version must be a string")

    sources = index_items(data.get("sources"), "sources", errors, id_field="source_id")
    source_ids = set(sources)
    for source_id, source in sources.items():
        if not isinstance(source.get("path"), str) or not source["path"].strip():
            errors.append("sources." + source_id + ": path must be nonempty")
        if not isinstance(source.get("kind"), str) or not source["kind"].strip():
            errors.append("sources." + source_id + ": kind must be nonempty")

    entities = index_items(data.get("entities"), "entities", errors)
    ports = {}
    port_owner = {}
    for entity_id, entity in entities.items():
        path = "entities." + entity_id
        if not isinstance(entity.get("label"), str) or not entity["label"].strip():
            errors.append(path + ": label must be nonempty")
        if not isinstance(entity.get("kind"), str) or not entity["kind"].strip():
            errors.append(path + ": kind must be nonempty")
        check_locators(entity, path, source_ids, errors)
        check_optional_text(entity, "subsystem", path, errors)
        object_role = entity.get("object_role")
        if object_role is not None and object_role not in OBJECT_ROLES:
            errors.append(path + ": object_role must be one of " + ", ".join(sorted(OBJECT_ROLES)))
        local_ports = index_items(entity.get("ports"), path + ".ports", errors)
        if not local_ports and object_role not in NON_PHYSICAL_ROLES:
            errors.append(path + ": at least one valid port is required for a physical apparatus entity")
        for port_id, port in local_ports.items():
            key = (entity_id, port_id)
            if port_id in port_owner:
                errors.append(path + ".ports." + port_id + ": port id also used by " + port_owner[port_id])
            else:
                port_owner[port_id] = entity_id
            ports[key] = port
            ppath = path + ".ports." + port_id
            if not isinstance(port.get("label"), str) or not port["label"].strip():
                errors.append(ppath + ": label must be nonempty")
            check_position(port, ppath, errors)
            if port.get("direction") not in DIRECTIONS:
                errors.append(ppath + ": direction must be one of " + ", ".join(sorted(DIRECTIONS)))
            if port.get("cardinality", "one") not in {"one", "many"}:
                errors.append(ppath + ": cardinality must be one or many")
            if not isinstance(port.get("required", False), bool):
                errors.append(ppath + ": required must be boolean")
            check_locators(port, ppath, source_ids, errors)

    connections = index_items(data.get("connections"), "connections", errors)
    connection_endpoints = {}
    incidence = {key: 0 for key in ports}
    for connection_id, connection in connections.items():
        path = "connections." + connection_id
        check_locators(connection, path, source_ids, errors)
        check_optional_text(connection, "kind", path, errors)
        crosses = connection.get("crosses_subsystem", False)
        if not isinstance(crosses, bool):
            errors.append(path + ": crosses_subsystem must be boolean")
            crosses = False
        endpoints = connection.get("endpoints")
        if not isinstance(endpoints, list) or len(endpoints) != 2:
            errors.append(path + ": endpoints must contain exactly two endpoints")
            continue
        refs = [endpoint_ref(value, path + ".endpoints[%d]" % pos, ports, errors)
                for pos, value in enumerate(endpoints)]
        if refs[0] is not None and refs[0] == refs[1]:
            errors.append(path + ": the two endpoints must be distinct")
        connection_endpoints[connection_id] = set(ref for ref in refs if ref is not None)
        for ref in refs:
            if ref is not None:
                incidence[ref] += 1
        valid_refs = [ref for ref in refs if ref is not None]
        subsystems = {entities[ref[0]].get("subsystem") for ref in valid_refs}
        if len(subsystems) > 1 and not crosses:
            errors.append(path + ": cross-subsystem connection must set crosses_subsystem:true")
        if not isinstance(connection.get("flow_required", True), bool):
            errors.append(path + ": flow_required must be boolean")

    flows = index_items(data.get("flows"), "flows", errors)
    flows_by_connection = {connection_id: [] for connection_id in connections}
    flow_incidence = {key: set() for key in ports}
    directed_non_recycle = []
    for flow_id, flow in flows.items():
        path = "flows." + flow_id
        check_locators(flow, path, source_ids, errors)
        check_optional_text(flow, "label", path, errors)
        check_optional_text(flow, "condition", path, errors)
        channel = flow.get("channel")
        if channel is not None and channel not in CHANNELS:
            errors.append(path + ": channel must be one of " + ", ".join(sorted(CHANNELS)))
        bulk_transport = flow.get("bulk_transport", channel in {None, "bulk"})
        if not isinstance(bulk_transport, bool):
            errors.append(path + ": bulk_transport must be boolean")
        elif channel in {"pressure", "signal", "beam", "temporal"} and bulk_transport:
            errors.append(path + ": %s channel cannot assert bulk transport" % channel)
        if channel == "pressure" and flow.get("medium") == "material" and flow.get("role") == "main":
            errors.append(path + ": a pressure line alone is not evidence of main material/bulk flow")
        connection_id = flow.get("connection_id")
        if connection_id not in connections:
            errors.append(path + ": unknown connection_id " + repr(connection_id))
            continue
        flows_by_connection[connection_id].append(flow)
        source = endpoint_ref(flow.get("from"), path + ".from", ports, errors)
        target = endpoint_ref(flow.get("to"), path + ".to", ports, errors)
        if source is not None and target is not None:
            if source == target:
                errors.append(path + ": from and to must differ")
            if connection_id in connection_endpoints and {source, target} != connection_endpoints[connection_id]:
                errors.append(path + ": flow endpoints must match its connection endpoints")
            source_port = ports[source]
            target_port = ports[target]
            if source_port.get("direction") not in {"out", "bidirectional"}:
                errors.append(path + ": source port is not out/bidirectional (unresolved direction is not drawable)")
            if target_port.get("direction") not in {"in", "bidirectional"}:
                errors.append(path + ": target port is not in/bidirectional (unresolved direction is not drawable)")
            flow_incidence[source].add(connection_id)
            flow_incidence[target].add(connection_id)
            if flow.get("role") != "recycle":
                directed_non_recycle.append((source[0], target[0]))
        if flow.get("medium") not in MEDIA:
            errors.append(path + ": medium must be one of " + ", ".join(sorted(MEDIA)))
        if flow.get("role") not in ROLES:
            errors.append(path + ": role must be one of " + ", ".join(sorted(ROLES)))

    for key, port in ports.items():
        entity_id, port_id = key
        ppath = "entities.%s.ports.%s" % (entity_id, port_id)
        if port.get("required", False) and incidence.get(key, 0) == 0:
            errors.append(ppath + ": dangling required port has no connection")
        if len(flow_incidence.get(key, set())) > 1 and port.get("cardinality", "one") != "many":
            errors.append(ppath + ": split/merge uses multiple connections but cardinality=one")
    for connection_id, connection in connections.items():
        if connection.get("flow_required", True) and not flows_by_connection[connection_id]:
            errors.append("connections." + connection_id + ": required directed flow is missing")

    for component in cyclic_components(set(entities), directed_non_recycle):
        errors.append("topology: directed cycle without an explicit recycle flow: " + ", ".join(component))

    steps = index_items(data.get("steps"), "steps", errors)
    numbers = {}
    for step_id, step in steps.items():
        path = "steps." + step_id
        check_locators(step, path, source_ids, errors)
        number = step.get("number")
        if not isinstance(number, int) or isinstance(number, bool) or number < 1:
            errors.append(path + ": number must be a positive integer")
        elif number in numbers:
            errors.append(path + ": duplicate step number %s also used by %s" % (number, numbers[number]))
        else:
            numbers[number] = step_id
        if step.get("numbering") not in {"source", "generated"}:
            errors.append(path + ": numbering must be source or generated")
        if not isinstance(step.get("label"), str) or not step["label"].strip():
            errors.append(path + ": label must be nonempty")
        step_kind = step.get("kind", "operation")
        if step_kind not in STEP_KINDS:
            errors.append(path + ": kind must be one of " + ", ".join(sorted(STEP_KINDS)))
        check_optional_text(step, "condition", path, errors)
        if step_kind == "decision" and not isinstance(step.get("condition"), str):
            errors.append(path + ": decision step requires a source-bound condition")
        failure_next = step.get("on_failure", [])
        if not isinstance(failure_next, list) or not all(isinstance(item, str) for item in failure_next):
            errors.append(path + ": on_failure must be an array of step IDs")
        for entity_id in step.get("entity_ids", []):
            if entity_id not in entities:
                errors.append(path + ": unknown entity_id " + repr(entity_id))
        for flow_id in step.get("flow_ids", []):
            if flow_id not in flows:
                errors.append(path + ": unknown flow_id " + repr(flow_id))
        if not isinstance(step.get("depends_on"), list):
            errors.append(path + ": depends_on must be an array")
    for step_id, step in steps.items():
        for dependency in step.get("depends_on", []):
            if dependency not in steps:
                errors.append("steps." + step_id + ": unknown dependency " + repr(dependency))
            elif steps[dependency].get("number", 0) >= step.get("number", 0):
                errors.append("steps." + step_id + ": dependency " + dependency + " must have an earlier number")
        for target in step.get("on_failure", []):
            if target not in steps:
                errors.append("steps." + step_id + ": unknown on_failure step " + repr(target))

    known_elements = set(entities) | set(connections) | set(flows) | set(steps) | set(port_owner)
    mappings = data.get("visual_mappings")
    if not isinstance(mappings, list):
        errors.append("visual_mappings: required array is missing or not an array")
        mappings = []
    for pos, mapping in enumerate(mappings):
        path = "visual_mappings[%d]" % pos
        if not isinstance(mapping, dict):
            errors.append(path + ": must be an object")
            continue
        if mapping.get("element_id") not in known_elements:
            errors.append(path + ": unknown element_id " + repr(mapping.get("element_id")))
        for field in ("channel", "scale", "unit", "legend_label"):
            if not isinstance(mapping.get(field), str) or not mapping[field].strip():
                errors.append(path + ": " + field + " must be nonempty")
        if "value" not in mapping:
            errors.append(path + ": value is required")
        check_locators(mapping, path, source_ids, errors)

    uncertainties = data.get("uncertainties")
    if not isinstance(uncertainties, list):
        errors.append("uncertainties: required array is missing or not an array")
    else:
        for pos, item in enumerate(uncertainties):
            if not isinstance(item, dict):
                errors.append("uncertainties[%d]: must be an object" % pos)
                continue
            require_id(item, "uncertainties[%d]" % pos, errors)
            if item.get("status") not in {"open", "resolved"}:
                errors.append("uncertainties[%d]: status must be open or resolved" % pos)
    return errors, warnings


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ir", help="Path to apparatus IR JSON")
    parser.add_argument("--strict", action="store_true", help="Treat warnings as failures")
    args = parser.parse_args(argv)
    try:
        data = load_json(args.ir)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print("INPUT ERROR: %s" % exc, file=sys.stderr)
        return 2
    errors, warnings = validate(data)
    for warning in warnings:
        print("WARNING: " + warning)
    for error in errors:
        print("ERROR: " + error, file=sys.stderr)
    if errors or (args.strict and warnings):
        print("FAIL: %d error(s), %d warning(s)" % (len(errors), len(warnings)), file=sys.stderr)
        return 1
    print("PASS: apparatus IR; 0 errors, %d warnings" % len(warnings))
    return 0


if __name__ == "__main__":
    sys.exit(main())
