#!/usr/bin/env python3
"""Advisory semantic-layout audit for pathway, apparatus and abstract SVGs.

Checks that declared semantics have plausible geometry: integral-membrane
entities span a membrane, contained entities sit inside their compartment,
edge/flow endpoints land on the declared entities, flows keep their direction,
panels follow a spatial reading order, the result panel is dominant, and units
are visible. Errors flag likely geometry mistakes; warnings cover unverifiable
geometry or judgement calls. This audit does not certify scientific truth.

Exit 0: no errors (warnings allowed unless --strict); 1: errors (or warnings
with --strict); 2: input/usage error.

Example:
  python audit_layout.py --svg /app/output/pathway.svg --ir /app/work/ir.json \
    --report /app/output/layout_audit.json
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

SHAPE_TAGS = {"rect", "circle", "ellipse", "line", "polyline", "polygon", "path"}
NUMBER_RE = re.compile(r"[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?")
TRANSFORM_RE = re.compile(r"([A-Za-z]+)\s*\(([^)]*)\)")


class AuditError(Exception):
    pass


def local(tag):
    return tag.rsplit("}", 1)[-1]


def numbers(text):
    return [float(item) for item in NUMBER_RE.findall(text or "")]


def parse_transform(text):
    """Return an affine matrix (a,b,c,d,e,f) for a transform attribute."""
    matrix = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
    for name, raw in TRANSFORM_RE.findall(text or ""):
        values = numbers(raw)
        if name == "matrix" and len(values) >= 6:
            item = tuple(values[:6])
        elif name == "translate" and values:
            item = (1.0, 0.0, 0.0, 1.0, values[0], values[1] if len(values) > 1 else 0.0)
        elif name == "scale" and values:
            sx = values[0]
            sy = values[1] if len(values) > 1 else sx
            item = (sx, 0.0, 0.0, sy, 0.0, 0.0)
        elif name == "rotate" and values:
            angle = math.radians(values[0])
            cos, sin = math.cos(angle), math.sin(angle)
            item = (cos, sin, -sin, cos, 0.0, 0.0)
            if len(values) >= 3:
                cx, cy = values[1], values[2]
                to_origin = (1.0, 0.0, 0.0, 1.0, -cx, -cy)
                back = (1.0, 0.0, 0.0, 1.0, cx, cy)
                item = multiply(multiply(back, item), to_origin)
        elif name == "skewX" and values:
            item = (1.0, 0.0, math.tan(math.radians(values[0])), 1.0, 0.0, 0.0)
        elif name == "skewY" and values:
            item = (1.0, math.tan(math.radians(values[0])), 0.0, 1.0, 0.0, 0.0)
        else:
            continue
        matrix = multiply(matrix, item)
    return matrix


def multiply(left, right):
    a1, b1, c1, d1, e1, f1 = left
    a2, b2, c2, d2, e2, f2 = right
    return (
        a1 * a2 + c1 * b2,
        b1 * a2 + d1 * b2,
        a1 * c2 + c1 * d2,
        b1 * c2 + d1 * d2,
        a1 * e2 + c1 * f2 + e1,
        b1 * e2 + d1 * f2 + f1,
    )


def apply(matrix, x, y):
    a, b, c, d, e, f = matrix
    return (a * x + c * y + e, b * x + d * y + f)


def bbox_of(points):
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return (min(xs), min(ys), max(xs), max(ys))


def union(*boxes):
    boxes = [box for box in boxes if box]
    if not boxes:
        return None
    return (min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes))


def inside(inner, outer, tol=0.0):
    return (inner[0] >= outer[0] - tol and inner[1] >= outer[1] - tol
            and inner[2] <= outer[2] + tol and inner[3] <= outer[3] + tol)


def intersects(box_a, box_b, tol=0.0):
    return not (box_a[2] < box_b[0] - tol or box_a[0] > box_b[2] + tol
                or box_a[3] < box_b[1] - tol or box_a[1] > box_b[3] + tol)


def distance_to_box(point, box):
    dx = max(box[0] - point[0], 0.0, point[0] - box[2])
    dy = max(box[1] - point[1], 0.0, point[1] - box[3])
    return math.hypot(dx, dy)


def area(box):
    return max(0.0, box[2] - box[0]) * max(0.0, box[3] - box[1])


def overlap_area(a, b):
    width = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    height = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    return width * height


def point_distance(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def distance_to_boundary(point, box):
    if point[0] < box[0] or point[0] > box[2] or point[1] < box[1] or point[1] > box[3]:
        return distance_to_box(point, box)
    return min(abs(point[0] - box[0]), abs(point[0] - box[2]),
               abs(point[1] - box[1]), abs(point[1] - box[3]))


def orientation(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def on_segment(a, b, point, tol=1e-7):
    return (abs(orientation(a, b, point)) <= tol
            and min(a[0], b[0]) - tol <= point[0] <= max(a[0], b[0]) + tol
            and min(a[1], b[1]) - tol <= point[1] <= max(a[1], b[1]) + tol)


def segments_intersect(a, b, c, d):
    o1, o2 = orientation(a, b, c), orientation(a, b, d)
    o3, o4 = orientation(c, d, a), orientation(c, d, b)
    if ((o1 > 0 and o2 < 0) or (o1 < 0 and o2 > 0)) and ((o3 > 0 and o4 < 0) or (o3 < 0 and o4 > 0)):
        return True
    return (on_segment(a, b, c) or on_segment(a, b, d)
            or on_segment(c, d, a) or on_segment(c, d, b))


def segment_intersects_box(a, b, box):
    if all(box[0] < point[0] < box[2] and box[1] < point[1] < box[3] for point in (a, b)):
        return True
    corners = [(box[0], box[1]), (box[2], box[1]), (box[2], box[3]), (box[0], box[3])]
    if any(on_segment(a, b, point) for point in corners):
        return True
    return any(segments_intersect(a, b, corners[index], corners[(index + 1) % 4])
               for index in range(4))


def polyline_intersects_box(points, box):
    return any(segment_intersects_box(points[index], points[index + 1], box)
               for index in range(len(points) - 1))


def polylines_intersect(first, second):
    return any(segments_intersect(first[i], first[i + 1], second[j], second[j + 1])
               for i in range(len(first) - 1) for j in range(len(second) - 1))


def shape_points(element):
    tag = local(element.tag)
    value = lambda name, default=0.0: float(element.get(name, default) or default)
    if tag == "rect":
        x, y, w, h = value("x"), value("y"), value("width"), value("height")
        return [(x, y), (x + w, y), (x, y + h), (x + w, y + h)]
    if tag == "circle":
        cx, cy, r = value("cx"), value("cy"), value("r")
        return [(cx - r, cy - r), (cx + r, cy + r)]
    if tag == "ellipse":
        cx, cy, rx, ry = value("cx"), value("cy"), value("rx"), value("ry")
        return [(cx - rx, cy - ry), (cx + rx, cy + ry)]
    if tag == "line":
        return [(value("x1"), value("y1")), (value("x2"), value("y2"))]
    if tag in ("polyline", "polygon"):
        values = numbers(element.get("points", ""))
        return list(zip(values[0::2], values[1::2]))
    if tag == "path":
        values = numbers(element.get("d", ""))
        return list(zip(values[0::2], values[1::2]))
    return []


PATH_TOKEN_RE = re.compile(r"[A-Za-z]|" + NUMBER_RE.pattern)


def simple_path_points(element, warnings=None):
    """Read move/line paths into points; never infer geometry for curves/arcs."""
    data = element.get("d", "")

    def warn(message):
        if warnings is not None and message not in warnings:
            warnings.append(message)

    tokens = list(PATH_TOKEN_RE.finditer(data))
    if not tokens:
        warn(f"path on {element.get('id')!r} has no supported endpoint syntax; endpoint assertions skipped")
        return None
    end = 0
    for token in tokens:
        if data[end:token.start()].strip(" \t\r\n,"):
            warn(f"path on {element.get('id')!r} has malformed syntax; endpoint assertions skipped")
            return None
        end = token.end()
    if data[end:].strip(" \t\r\n,"):
        warn(f"path on {element.get('id')!r} has malformed syntax; endpoint assertions skipped")
        return None
    unsupported = sorted({token.group(0) for token in tokens
                          if token.group(0).isalpha() and token.group(0) not in "MmLlHhVvZz"})
    if unsupported:
        warn(f"unsupported path command(s) {', '.join(unsupported)} on {element.get('id')!r}; endpoint assertions skipped")
        return None

    index = 0
    command = None
    start = None
    current = None
    points = []

    def take(count):
        nonlocal index
        if index + count > len(tokens):
            return None
        raw = tokens[index:index + count]
        if any(item.group(0).isalpha() for item in raw):
            return None
        index += count
        return [float(item.group(0)) for item in raw]

    while index < len(tokens):
        token = tokens[index].group(0)
        if token.isalpha():
            command = token
            index += 1
        elif command is None:
            warn(f"path on {element.get('id')!r} lacks an initial command; endpoint assertions skipped")
            return None
        if command in "Zz":
            if current is None:
                warn(f"path on {element.get('id')!r} closes before moveto; endpoint assertions skipped")
                return None
            current = start
            points.append(current)
            command = None
            continue
        if command in "Mm":
            values = take(2)
            if values is None:
                warn(f"path on {element.get('id')!r} has an incomplete moveto; endpoint assertions skipped")
                return None
            if start is not None:
                warn(f"multiple path subpaths on {element.get('id')!r} are unsupported; endpoint assertions skipped")
                return None
            x, y = values
            if command == "m" and current is not None:
                x, y = current[0] + x, current[1] + y
            current = (x, y)
            start = current
            points.append(current)
            command = "L" if command == "M" else "l"
            continue
        if command in "Ll":
            values = take(2)
            if values is None or current is None:
                warn(f"path on {element.get('id')!r} has an incomplete lineto; endpoint assertions skipped")
                return None
            x, y = values
            current = (current[0] + x, current[1] + y) if command == "l" else (x, y)
            points.append(current)
            continue
        if command in "HhVv":
            values = take(1)
            if values is None or current is None:
                warn(f"path on {element.get('id')!r} has an incomplete horizontal/vertical lineto; endpoint assertions skipped")
                return None
            value = values[0]
            if command in "Hh":
                current = (current[0] + value if command == "h" else value, current[1])
            else:
                current = (current[0], current[1] + value if command == "v" else value)
            points.append(current)
            continue
        warn(f"path on {element.get('id')!r} has unsupported endpoint syntax; endpoint assertions skipped")
        return None
    if start is None or current is None:
        warn(f"path on {element.get('id')!r} has no endpoints; endpoint assertions skipped")
        return None
    return points


def path_endpoints(element, warnings=None):
    points = simple_path_points(element, warnings)
    return (points[0], points[-1]) if points else None


class SvgGeometry:
    def __init__(self, root):
        self.root = root
        self.matrices = {}
        self.groups = {}
        self.parents = {}
        self.warnings = []
        self._walk(root, (1.0, 0.0, 0.0, 1.0, 0.0, 0.0))

    def _walk(self, element, parent_matrix):
        matrix = multiply(parent_matrix, parse_transform(element.get("transform")))
        self.matrices[element] = matrix
        element_id = element.get("id")
        if element_id is not None and local(element.tag) == "g":
            self.groups[element_id] = element
        for child in element:
            self.parents[child] = element
            self._walk(child, matrix)

    def bbox(self, element, exclude_ports=False):
        declared_box = None
        declared = element.get("data-bbox")
        if declared:
            values = numbers(declared)
            if len(values) == 4:
                declared_box = (values[0], values[1], values[0] + values[2], values[1] + values[3])
            else:
                self.warnings.append(f"invalid data-bbox on {element.get('id')!r}")
        box = None
        for child in element.iter():
            if exclude_ports and self.inside_port(child):
                continue
            tag = local(child.tag)
            if tag not in SHAPE_TAGS:
                continue
            points = [apply(self.matrices[child], x, y) for x, y in shape_points(child)]
            if points:
                box = union(box, bbox_of(points))
        # Metadata cannot mask a bad visible shape: conservatively include both.
        # A declared box uses the group's local coordinates, so transform it too.
        if declared_box is not None:
            x0, y0, x1, y1 = declared_box
            declared_box = bbox_of([
                apply(self.matrices[element], x, y)
                for x, y in ((x0, y0), (x1, y0), (x0, y1), (x1, y1))
            ])
        return union(declared_box, box)

    def inside_port(self, element):
        current = element
        while current is not None and current is not self.root:
            if local(current.tag) == "g" and (current.get("id") or "").startswith("port-"):
                return True
            current = self.parents.get(current)
        return False

    def port_anchor(self, group):
        raw_x, raw_y = group.get("data-anchor-x"), group.get("data-anchor-y")
        if raw_x is not None and raw_y is not None:
            try:
                return apply(self.matrices[group], float(raw_x), float(raw_y))
            except ValueError:
                self.warnings.append(f"invalid port data-anchor on {group.get('id')!r}")
                return None
        for child in group.iter():
            tag = local(child.tag)
            if tag == "circle":
                try:
                    return apply(self.matrices[child], float(child.get("cx", 0) or 0),
                                 float(child.get("cy", 0) or 0))
                except ValueError:
                    return None
            if tag in {"rect", "ellipse"}:
                points = [apply(self.matrices[child], x, y) for x, y in shape_points(child)]
                if points:
                    box = bbox_of(points)
                    return ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)
        return None

    def connector_details(self, group):
        for child in group.iter():
            tag = local(child.tag)
            if tag == "line":
                start = (float(child.get("x1", 0) or 0), float(child.get("y1", 0) or 0))
                end = (float(child.get("x2", 0) or 0), float(child.get("y2", 0) or 0))
                matrix = self.matrices[child]
                return apply(matrix, *start), apply(matrix, *end), child
            if tag == "path":
                ends = path_endpoints(child, self.warnings)
                if ends:
                    matrix = self.matrices[child]
                    return apply(matrix, *ends[0]), apply(matrix, *ends[1]), child
        return None

    def connector(self, group):
        details = self.connector_details(group)
        return details[:2] if details is not None else None

    def connector_polyline(self, group):
        for child in group.iter():
            tag = local(child.tag)
            matrix = self.matrices[child]
            if tag == "line":
                return [apply(matrix, float(child.get("x1", 0) or 0), float(child.get("y1", 0) or 0)),
                        apply(matrix, float(child.get("x2", 0) or 0), float(child.get("y2", 0) or 0))]
            if tag in {"polyline", "path"}:
                if tag == "polyline":
                    values = numbers(child.get("points", ""))
                    points = list(zip(values[0::2], values[1::2]))
                else:
                    points = simple_path_points(child, self.warnings)
                if points and len(points) >= 2:
                    return [apply(matrix, *point) for point in points]
        return None


def load_json(path, label):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except OSError as exc:
        raise AuditError(f"cannot read {label}: {exc}")
    except json.JSONDecodeError as exc:
        raise AuditError(f"{label} is not valid JSON: {exc}")


def infer_kind(ir):
    if isinstance(ir.get("panels"), list):
        return "abstract"
    if isinstance(ir.get("connections"), list) or isinstance(ir.get("flows"), list):
        return "apparatus"
    return "pathway"


class Audit:
    def __init__(self, kind, canvas):
        self.kind = kind
        self.canvas = canvas
        self.issues = []

    def add(self, severity, code, target, message):
        self.issues.append({"severity": severity, "code": code, "target": target, "message": message})

    def error(self, code, target, message):
        self.add("error", code, target, message)

    def warning(self, code, target, message):
        self.add("warning", code, target, message)

    def summary(self):
        errors = sum(1 for issue in self.issues if issue["severity"] == "error")
        warnings = sum(1 for issue in self.issues if issue["severity"] == "warning")
        status = "fail" if errors else ("pass_with_warnings" if warnings else "pass")
        return errors, warnings, status


def canvas_box(root):
    view_box = root.get("viewBox")
    if view_box:
        values = numbers(view_box)
        if len(values) == 4 and values[2] > 0 and values[3] > 0:
            return (values[0], values[1], values[0] + values[2], values[1] + values[3])
    width = numbers(root.get("width", ""))
    height = numbers(root.get("height", ""))
    if width and height and width[0] > 0 and height[0] > 0:
        return (0.0, 0.0, width[0], height[0])
    raise AuditError("SVG has no usable viewBox or width/height")


def check_pathway(audit, geometry, ir, tol):
    entities = {item.get("id"): item for item in ir.get("entities", []) if isinstance(item, dict)}
    boxes = {}
    for entity_id in entities:
        group = geometry.groups.get(f"entity-{entity_id}")
        boxes[entity_id] = geometry.bbox(group) if group is not None else None
        if group is None:
            audit.warning("entity_group_missing", entity_id, "entity group is missing")
        elif boxes[entity_id] is None:
            audit.warning("entity_geometry_missing", entity_id, "entity has no auditable shape geometry")
    for location in ir.get("locations", []):
        if not isinstance(location, dict):
            continue
        entity_id = location.get("entity_id")
        location_id = location.get("location_id")
        relation = location.get("relation")
        entity_box = boxes.get(entity_id)
        location_box = boxes.get(location_id)
        target = f"{entity_id}@{location_id}"
        if entity_box is None or location_box is None:
            audit.warning("location_geometry_unverifiable", target, "entity or location geometry is unavailable")
            continue
        if relation == "integral_membrane":
            horizontal = intersects((entity_box[0], location_box[1], entity_box[2], location_box[3]),
                                    location_box, tol)
            spans = entity_box[1] <= location_box[1] + tol and entity_box[3] >= location_box[3] - tol
            if not (horizontal and spans):
                audit.error("integral_membrane_not_spanning", target,
                            "integral-membrane entity does not span the declared membrane")
        elif relation in ("within", "inside", "contained_in"):
            if not inside(entity_box, location_box, tol):
                audit.error("entity_outside_location", target,
                            "entity is not inside its declared compartment")
        elif relation in ("membrane_associated", "associated_with", "on", "at"):
            if not intersects(entity_box, location_box, tol):
                audit.error("location_not_intersecting", target,
                            "entity does not intersect its declared location")
        elif relation:
            audit.warning("unknown_location_relation", target, f"relation {relation!r} is not audited")
    for edge in ir.get("edges", []):
        if not isinstance(edge, dict):
            continue
        edge_id = edge.get("id")
        source, target_id = edge.get("source"), edge.get("target")
        group = geometry.groups.get(f"edge-{edge_id}")
        if group is None:
            audit.warning("edge_group_missing", edge_id, "edge group is missing")
            continue
        ends = geometry.connector(group)
        if ends is None:
            audit.warning("edge_geometry_missing", edge_id, "edge has no line/path geometry")
            continue
        source_box, target_box = boxes.get(source), boxes.get(target_id)
        if source_box is None or target_box is None:
            audit.warning("edge_geometry_unverifiable", edge_id, "endpoint entity geometry is unavailable")
            continue
        start, end = ends
        near_source = distance_to_box(start, source_box) <= tol
        near_target = distance_to_box(end, target_box) <= tol
        reverse = distance_to_box(start, target_box) <= tol and distance_to_box(end, source_box) <= tol
        directed = edge.get("directed", True)
        if near_source and near_target:
            continue
        if not directed and reverse:
            continue
        if directed and reverse:
            audit.error("edge_direction_reversed", edge_id, "edge runs from the target to the source")
        else:
            audit.error("edge_endpoint_far", edge_id,
                        "edge endpoint is not attached to its declared source/target")
    for entity_id, box in boxes.items():
        if box and not inside(box, audit.canvas, tol):
            audit.warning("entity_outside_canvas", entity_id, "entity geometry extends outside the canvas")


def check_apparatus(audit, geometry, ir, tol):
    entities = {item.get("id"): item for item in ir.get("entities", []) if isinstance(item, dict)}
    boxes = {}
    anchors = {}
    port_records = {}
    # Port attachment needs a much tighter tolerance than general box overlap.
    port_tol = max(0.5, min(2.0, tol * 0.05))
    for entity_id, entity in entities.items():
        group = geometry.groups.get(f"entity-{entity_id}")
        boxes[entity_id] = geometry.bbox(group, exclude_ports=True) if group is not None else None
        if group is None:
            audit.warning("entity_group_missing", entity_id, "entity group is missing")
        elif boxes[entity_id] is None:
            audit.warning("entity_geometry_missing", entity_id, "entity has no auditable body geometry")
        for port in entity.get("ports", []):
            if not isinstance(port, dict):
                continue
            port_id = port.get("id")
            key = (entity_id, port_id)
            port_records[key] = port
            port_group = geometry.groups.get(f"port-{port_id}")
            if port_group is None:
                audit.error("port_group_missing", str(port_id), "named boundary port group is missing")
                continue
            if group is not None:
                current = port_group
                nested = False
                while current is not None:
                    if current is group:
                        nested = True
                        break
                    current = geometry.parents.get(current)
                if not nested:
                    audit.error("port_wrong_owner", str(port_id), "port group is not nested in its declaring entity")
            anchor = geometry.port_anchor(port_group)
            anchors[key] = anchor
            if anchor is None:
                audit.error("port_anchor_missing", str(port_id), "port needs data-anchor-x/y or a circle/rect/ellipse anchor")
                continue
            if boxes[entity_id] is not None and distance_to_boundary(anchor, boxes[entity_id]) > port_tol:
                audit.error("port_not_on_boundary", str(port_id), "port anchor is not on the owning entity boundary")
            position = port.get("position")
            if isinstance(position, list) and len(position) == 2:
                try:
                    if point_distance(anchor, (float(position[0]), float(position[1]))) > max(0.5, port_tol * 0.1):
                        audit.error("port_coordinate_mismatch", str(port_id),
                                    "SVG port anchor differs from IR position in SVG viewBox coordinates")
                except (TypeError, ValueError):
                    audit.error("port_position_invalid", str(port_id), "IR port position is not numeric")

    connection_paths = {}
    for connection in ir.get("connections", []):
        if not isinstance(connection, dict):
            continue
        connection_id = connection.get("id")
        endpoints = connection.get("endpoints", [])
        group = geometry.groups.get(f"connection-{connection_id}")
        if group is None:
            audit.warning("connection_group_missing", connection_id, "connection group is missing")
            continue
        details = geometry.connector_details(group)
        if details is None:
            audit.warning("connection_geometry_missing", connection_id, "connection has no line/path geometry")
            continue
        start, end, _ = details
        points = geometry.connector_polyline(group)
        if points is not None:
            connection_paths[connection_id] = (connection, points)
        if len(endpoints) < 2:
            audit.warning("connection_endpoints_unknown", connection_id, "connection has fewer than two endpoints")
            continue
        first = (endpoints[0].get("entity_id"), endpoints[0].get("port_id"))
        second = (endpoints[1].get("entity_id"), endpoints[1].get("port_id"))
        if anchors.get(first) is not None and anchors.get(second) is not None:
            direct = point_distance(start, anchors[first]) <= port_tol and point_distance(end, anchors[second]) <= port_tol
            reverse = point_distance(start, anchors[second]) <= port_tol and point_distance(end, anchors[first]) <= port_tol
            if not (direct or reverse):
                audit.error("connection_port_mismatch", connection_id,
                            "connection endpoints do not coincide with their named source/target ports")
        else:
            audit.error("connection_ports_unverifiable", connection_id, "named port anchors are required for endpoint verification")
        if points is not None:
            endpoint_entities = {ref[0] for ref in (first, second)}
            for entity_id, box in boxes.items():
                if entity_id not in endpoint_entities and box is not None and polyline_intersects_box(points, box):
                    audit.error("connection_crosses_unrelated_entity", connection_id,
                                f"route crosses unrelated entity {entity_id}; use explicit source-bound waypoints")

    channels = []
    for flow in ir.get("flows", []):
        if not isinstance(flow, dict):
            continue
        flow_id = flow.get("id")
        from_ref = ((flow.get("from") or {}).get("entity_id"), (flow.get("from") or {}).get("port_id"))
        to_ref = ((flow.get("to") or {}).get("entity_id"), (flow.get("to") or {}).get("port_id"))
        channel = {
            "flow_id": flow_id,
            "connection_id": flow.get("connection_id"),
            "forward": f"{from_ref[0]}.{from_ref[1]} -> {to_ref[0]}.{to_ref[1]}",
            "reverse_readback": f"{to_ref[0]}.{to_ref[1]} <- {from_ref[0]}.{from_ref[1]}",
            "medium": flow.get("medium"), "channel": flow.get("channel", "unspecified"),
            "role": flow.get("role"), "condition": flow.get("condition"),
            "geometry_status": "unverified", "marker_status": "unverified",
        }
        channels.append(channel)
        group = geometry.groups.get(f"flow-{flow_id}")
        if group is None:
            audit.warning("flow_group_missing", flow_id, "flow group is missing")
            continue
        details = geometry.connector_details(group)
        if details is None:
            audit.warning("flow_geometry_missing", flow_id, "flow has no line/path geometry")
            continue
        start, end, connector = details
        flow_points = geometry.connector_polyline(group)
        marker_end = connector.get("marker-end", "").strip()
        marker_start = connector.get("marker-start", "").strip()
        if marker_start:
            channel["marker_status"] = "fail"
            audit.error("flow_marker_start_unexpected", flow_id,
                        "a directed from/to path must not use marker-start; put exactly one arrowhead at marker-end")
        match = re.fullmatch(r"url\(\s*['\"]?#([A-Za-z_][A-Za-z0-9_.-]*)['\"]?\s*\)", marker_end)
        if not match:
            channel["marker_status"] = "fail"
            audit.error("flow_marker_end_missing", flow_id, "directed flow needs one local marker-end arrowhead")
        else:
            marker = next((element for element in geometry.root.iter()
                           if local(element.tag) == "marker" and element.get("id") == match.group(1)), None)
            if marker is None:
                channel["marker_status"] = "fail"
                audit.error("flow_marker_unresolved", flow_id, "marker-end references a missing local marker")
            else:
                orient = marker.get("orient", "0").strip()
                if orient not in {"auto", "auto-start-reverse"}:
                    try:
                        segment_start, segment_end = start, end
                        if flow_points:
                            for index in range(len(flow_points) - 2, -1, -1):
                                if point_distance(flow_points[index], flow_points[index + 1]) > 1e-9:
                                    segment_start, segment_end = flow_points[index], flow_points[index + 1]
                                    break
                        expected = math.degrees(math.atan2(segment_end[1] - segment_start[1],
                                                          segment_end[0] - segment_start[0]))
                        actual = float(orient)
                        difference = (actual - expected + 180) % 360 - 180
                        if abs(difference) > 1.0:
                            audit.error("flow_marker_orientation_mismatch", flow_id,
                                        "fixed marker orient does not match the final path direction")
                            channel["marker_status"] = "fail"
                    except ValueError:
                        audit.error("flow_marker_orientation_invalid", flow_id, "marker orient is not auto or numeric")
                        channel["marker_status"] = "fail"
                if channel["marker_status"] == "unverified":
                    channel["marker_status"] = "pass"
        if anchors.get(from_ref) is not None and anchors.get(to_ref) is not None:
            direct = point_distance(start, anchors[from_ref]) <= port_tol and point_distance(end, anchors[to_ref]) <= port_tol
            reverse = point_distance(start, anchors[to_ref]) <= port_tol and point_distance(end, anchors[from_ref]) <= port_tol
            if direct:
                channel["geometry_status"] = "pass"
            elif reverse:
                audit.error("flow_direction_reversed", flow_id, "flow path runs opposite to its declared from/to ports")
                channel["geometry_status"] = "fail"
            else:
                audit.error("flow_port_mismatch", flow_id, "flow endpoints do not coincide with declared from/to ports")
                channel["geometry_status"] = "fail"
        else:
            audit.error("flow_ports_unverifiable", flow_id, "named port anchors are required for direction verification")
            channel["geometry_status"] = "fail"
        points = flow_points
        if points is not None:
            for entity_id, box in boxes.items():
                if entity_id not in {from_ref[0], to_ref[0]} and box is not None and polyline_intersects_box(points, box):
                    audit.error("flow_crosses_unrelated_entity", flow_id,
                                f"route crosses unrelated entity {entity_id}; use explicit source-bound waypoints")

    crossings = []
    path_items = sorted(connection_paths.items())
    for index, (first_id, (first, first_points)) in enumerate(path_items):
        first_endpoints = {(item.get("entity_id"), item.get("port_id"))
                           for item in first.get("endpoints", []) if isinstance(item, dict)}
        for second_id, (second, second_points) in path_items[index + 1:]:
            second_endpoints = {(item.get("entity_id"), item.get("port_id"))
                                for item in second.get("endpoints", []) if isinstance(item, dict)}
            if first_endpoints & second_endpoints:
                continue  # An explicit shared named port is a real junction.
            if polylines_intersect(first_points, second_points):
                crossings.append({"connections": [first_id, second_id], "connected": False,
                                  "reason": "no shared IR entity/port endpoint"})
                audit.warning("nonjunction_crossing", f"{first_id},{second_id}",
                              "crossing remains non-connected in IR; verify no junction dot implies a branch")

    for step in ir.get("steps", []):
        if not isinstance(step, dict):
            continue
        step_id = step.get("id")
        group = geometry.groups.get(f"step-{step_id}")
        if group is None:
            audit.warning("step_group_missing", step_id, "step group is missing")
            continue
        text = " ".join("".join(group.itertext()).split())
        number = step.get("number")
        if number is not None and not re.search(r"(?<![0-9])" + re.escape(str(number)) + r"(?![0-9])", text):
            audit.warning("step_number_not_visible", step_id, f"exact step number {number!r} is not visible in the step group")
        condition = step.get("condition")
        if condition and condition not in text:
            audit.error("step_condition_not_visible", step_id, "decision/conditional step text omits its exact IR condition")
        for target in step.get("on_failure", []):
            if target not in text:
                audit.warning("failure_target_not_visible", step_id,
                              f"failure route target {target!r} is not named in the step group; inspect its route")
    for entity_id, box in boxes.items():
        if box and not inside(box, audit.canvas, tol):
            audit.warning("entity_outside_canvas", entity_id, "entity geometry extends outside the canvas")
    return {"channels": channels, "crossings": crossings, "port_tolerance": round(port_tol, 3)}


def check_abstract(audit, geometry, ir, tol, root):
    visible_text = "\n".join(
        "".join(element.itertext()) for element in root.iter()
        if local(element.tag) in {"text", "tspan"}
    )
    panels = {item.get("id"): item for item in ir.get("panels", []) if isinstance(item, dict)}
    boxes = {}
    for panel_id, panel in panels.items():
        group = geometry.groups.get(f"panel-{panel_id}")
        if group is None:
            audit.warning("panel_group_missing", panel_id, "panel group is missing")
            continue
        box = geometry.bbox(group)
        boxes[panel_id] = box
        text = " ".join("".join(group.itertext()).split())
        if not text:
            audit.warning("panel_text_missing", panel_id, "panel group has no visible text")
        if box is None:
            audit.warning("panel_geometry_missing", panel_id, "panel has no auditable frame geometry")
        elif not inside(box, audit.canvas, tol):
            audit.warning("panel_outside_canvas", panel_id, "panel extends outside the canvas")
    known = [panel_id for panel_id in boxes if boxes[panel_id] is not None]
    reading_order = [panel_id for panel_id in ir.get("reading_order", []) if panel_id in known]
    if len(reading_order) >= 2:
        spatial = sorted(known, key=lambda panel_id: (round(boxes[panel_id][1] / max(tol, 1.0)),
                                                     round(boxes[panel_id][0] / max(tol, 1.0))))
        if spatial != reading_order:
            audit.warning("reading_order_not_spatial", ",".join(reading_order),
                          "declared reading order does not match a top-to-bottom, left-to-right scan")
    result_ids = [panel_id for panel_id, panel in panels.items() if panel.get("role") == "result" and panel_id in boxes]
    if result_ids:
        result_box = max((boxes[panel_id] for panel_id in result_ids if boxes[panel_id]), key=area, default=None)
        other_areas = [area(box) for panel_id, box in boxes.items()
                       if panel_id not in result_ids and box is not None]
        if result_box and other_areas and area(result_box) < max(other_areas):
            audit.warning("result_panel_not_dominant", result_ids[0],
                          "core-result panel is smaller than another panel")
    for index, first in enumerate(known):
        for second in known[index + 1:]:
            box_a, box_b = boxes[first], boxes[second]
            if box_a and box_b and overlap_area(box_a, box_b) > tol * tol:
                audit.warning("panel_overlap", f"{first},{second}", "panel frames overlap")
    for mapping in ir.get("data_mappings", []):
        if not isinstance(mapping, dict):
            continue
        unit = mapping.get("unit")
        if isinstance(unit, str) and unit.strip().lower() not in ("", "unitless", "not_applicable", "n/a", "none"):
            if unit not in visible_text:
                audit.warning("unit_not_visible", str(mapping.get("element_id")),
                              f"declared unit {unit!r} is not visible in the SVG text")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--svg", type=Path, required=True)
    parser.add_argument("--ir", type=Path, required=True)
    parser.add_argument("--kind", choices=("pathway", "apparatus", "abstract"), default=None)
    parser.add_argument("--report", type=Path, default=None)
    parser.add_argument("--strict", action="store_true", help="fail on warnings too")
    args = parser.parse_args(argv)

    try:
        svg_text = args.svg.read_text(encoding="utf-8")
        root = ET.fromstring(svg_text)
        ir = load_json(args.ir, "IR file")
        kind = args.kind or infer_kind(ir)
        canvas = canvas_box(root)
        tol = max(4.0, 0.02 * math.hypot(canvas[2] - canvas[0], canvas[3] - canvas[1]))
        geometry = SvgGeometry(root)
        audit = Audit(kind, canvas)
        apparatus_readback = None
        if kind == "pathway":
            check_pathway(audit, geometry, ir, tol)
        elif kind == "apparatus":
            apparatus_readback = check_apparatus(audit, geometry, ir, tol)
        else:
            check_abstract(audit, geometry, ir, tol, root)
        for warning in dict.fromkeys(geometry.warnings):
            audit.warning("geometry_unverifiable", "svg", warning)
        errors, warnings, status = audit.summary()
        report = {
            "schema_version": "1.1",
            "kind": kind,
            "svg": str(args.svg),
            "ir": str(args.ir),
            "canvas": {"x": canvas[0], "y": canvas[1], "width": canvas[2] - canvas[0], "height": canvas[3] - canvas[1]},
            "tolerance": round(tol, 3),
            "status": status,
            "issue_counts": {"error": errors, "warning": warnings},
            "issues": audit.issues,
            "scope": "advisory geometry and channel-readback checks only; scientific correctness still requires human/agent review",
        }
        if apparatus_readback is not None:
            report.update(apparatus_readback)
        if args.report:
            args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        for issue in audit.issues:
            print(f"{issue['severity'].upper()}: {issue['code']} [{issue['target']}] {issue['message']}", file=sys.stderr)
        print(f"layout audit {status}: {errors} error(s), {warnings} warning(s)")
        return 1 if errors or (args.strict and warnings) else 0
    except AuditError as exc:
        print(f"INPUT ERROR: {exc}", file=sys.stderr)
        return 2
    except (OSError, ET.ParseError, ValueError) as exc:
        print(f"INPUT ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
