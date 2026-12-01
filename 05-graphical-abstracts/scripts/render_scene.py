#!/usr/bin/env python3
"""Author an editable SVG from a small source-linked primitive/data scene.

The input is the normal IR plus a `primitives` array. Data bars reference an IR
mapping value instead of duplicating a plotted number. This optional helper does
not redraw source figures and does not replace scientific or visual review.

  python render_scene.py examples/synthetic_minimal.json /app/work/draft.svg

Primitive types: rect, text, line, arrow, circle, bar, image. Image hrefs must be
embedded data URIs. All non-decorative primitives require real source IDs.
"""
import argparse
import json
import math
import os
import re
import sys
import tempfile
import xml.etree.ElementTree as ET

from validate_ir import ID_RE, load_json, validate

SVG_NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG_NS)


def number(value):
    if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value):
        raise ValueError("geometry values must be finite numbers")
    return ("%.12g" % value)


def sources_for(item):
    return " ".join(item.get("source_ids", []))


def set_common(element, primitive, source_ids, claim_ids):
    primitive_id = primitive.get("id")
    if not isinstance(primitive_id, str) or not ID_RE.match(primitive_id):
        raise ValueError("every primitive requires an id matching " + ID_RE.pattern)
    element.set("id", primitive_id)
    primitive_sources = primitive.get("source_ids", [])
    if not isinstance(primitive_sources, list) or not all(isinstance(item, str) for item in primitive_sources):
        raise ValueError(primitive_id + ": source_ids must be a string array")
    if not primitive.get("decorative", False) and not primitive_sources:
        raise ValueError(primitive_id + ": non-decorative primitive requires source_ids")
    unknown = set(primitive_sources) - source_ids
    if unknown:
        raise ValueError(primitive_id + ": unknown source IDs " + ", ".join(sorted(unknown)))
    if primitive_sources:
        element.set("data-source-ids", " ".join(primitive_sources))
    primitive_claims = primitive.get("claim_ids", [])
    if not isinstance(primitive_claims, list) or not all(isinstance(item, str) for item in primitive_claims):
        raise ValueError(primitive_id + ": claim_ids must be a string array")
    unknown = set(primitive_claims) - claim_ids
    if unknown:
        raise ValueError(primitive_id + ": unknown claim IDs " + ", ".join(sorted(unknown)))
    if primitive_claims:
        element.set("data-claim-ids", " ".join(primitive_claims))


def set_geometry(element, primitive, fields):
    for field in fields:
        if field not in primitive:
            raise ValueError(primitive.get("id", "primitive") + ": missing " + field)
        element.set(field.replace("_", "-"), number(primitive[field]))


def set_paint(element, primitive):
    for field in ("fill", "stroke"):
        if field in primitive:
            element.set(field, str(primitive[field]))
    for field in ("stroke_width", "opacity"):
        if field in primitive:
            element.set(field.replace("_", "-"), number(primitive[field]))
    if "dash" in primitive:
        element.set("stroke-dasharray", str(primitive["dash"]))


def format_value(value):
    return ("%.12g" % value)


def build_svg(spec):
    errors, warnings = validate(spec)
    for warning in warnings:
        print("WARNING: " + warning, file=sys.stderr)
    if errors:
        raise ValueError("IR validation failed: " + "; ".join(errors))
    canvas = spec["canvas"]
    width = canvas["width"]
    height = canvas["height"]
    unit = canvas["unit"]
    suffix = "" if unit == "px" else unit
    root = ET.Element("svg", {
        "xmlns": SVG_NS,
        "width": number(width) + suffix, "height": number(height) + suffix,
        "viewBox": "0 0 %s %s" % (number(width), number(height)),
        "version": "1.1", "role": "img",
    })
    takeaway = spec.get("takeaway", {})
    title = ET.SubElement(root, "title", {"id": "ga-title"})
    title.text = takeaway.get("text", "Source-bound graphical abstract")
    description = ET.SubElement(root, "desc", {"id": "ga-alt-description"})
    description.text = spec.get("alt_text", "No alt description supplied; complete this before delivery.")
    root.set("aria-labelledby", "ga-title ga-alt-description")
    metadata = ET.SubElement(root, "metadata", {"id": "ga-source-metadata"})
    metadata.text = json.dumps({
        "case_id": spec["case_id"], "sources": spec["sources"],
        "visual_grammar": spec.get("visual_grammar"),
        "limitations": spec.get("limitations", []),
    }, ensure_ascii=False)

    layers = {}
    for layer_id in ("layer-panels", "layer-arrows", "layer-labels", "layer-legend"):
        layers[layer_id] = ET.SubElement(root, "g", {"id": layer_id})
    groups = dict(layers)
    source_ids = {item["source_id"] for item in spec["sources"]}
    claim_ids = {item["id"] for item in spec["claims"]}
    for panel in spec["panels"]:
        locators = panel.get("source_locators", [])
        sources = sorted({item["source_id"] for item in locators})
        group = ET.SubElement(layers["layer-panels"], "g", {
            "id": "panel-" + panel["id"], "data-source-ids": " ".join(sources),
            "data-claim-role": panel["role"], "data-reading-order": str(panel["order"]),
        })
        groups[group.get("id")] = group
    for visual in spec["visual_elements"]:
        parent = groups["panel-" + visual["panel_id"]]
        locators = visual.get("source_locators", [])
        sources = sorted({item["source_id"] for item in locators})
        group = ET.SubElement(parent, "g", {
            "id": "visual-" + visual["id"], "data-source-ids": " ".join(sources),
            "data-encoding": visual["encoding"], "data-visual-channel": visual["visual_channel"],
        })
        groups[group.get("id")] = group

    mappings = {item["id"]: item for item in spec.get("data_mappings", []) if "id" in item}
    points = {}
    for mapping_id, mapping in mappings.items():
        for point in mapping.get("values", []):
            points[(mapping_id, point["id"])] = point

    primitives = spec.get("primitives", [])
    if not isinstance(primitives, list) or not primitives:
        raise ValueError("primitives must be a nonempty array for the scene renderer")
    used_primitive_ids = set()
    for primitive in primitives:
        if not isinstance(primitive, dict):
            raise ValueError("each primitive must be an object")
        primitive_id = primitive.get("id", "primitive")
        if primitive_id in used_primitive_ids:
            raise ValueError("duplicate primitive id " + primitive_id)
        used_primitive_ids.add(primitive_id)
        group_id = primitive.get("group")
        if group_id not in groups:
            raise ValueError(primitive_id + ": unknown primitive group " + repr(group_id))
        parent = groups[group_id]
        kind = primitive.get("type")
        if kind == "rect":
            element = ET.SubElement(parent, "rect")
            set_common(element, primitive, source_ids, claim_ids)
            set_geometry(element, primitive, ("x", "y", "width", "height"))
            if primitive["width"] <= 0 or primitive["height"] <= 0:
                raise ValueError(primitive_id + ": rectangle dimensions must be positive")
            if "rx" in primitive:
                element.set("rx", number(primitive["rx"]))
            set_paint(element, primitive)
        elif kind == "circle":
            element = ET.SubElement(parent, "circle")
            set_common(element, primitive, source_ids, claim_ids)
            set_geometry(element, primitive, ("cx", "cy", "r"))
            if primitive["r"] <= 0:
                raise ValueError(primitive_id + ": radius must be positive")
            set_paint(element, primitive)
        elif kind in {"line", "arrow"}:
            if kind == "line":
                element = ET.SubElement(parent, "line")
                set_common(element, primitive, source_ids, claim_ids)
                set_geometry(element, primitive, ("x1", "y1", "x2", "y2"))
                set_paint(element, primitive)
            else:
                # Use an explicit vector head rather than relying on renderer-
                # specific SVG marker support; direction survives PDF export.
                element = ET.SubElement(parent, "g")
                set_common(element, primitive, source_ids, claim_ids)
                x1, y1 = primitive["x1"], primitive["y1"]
                x2, y2 = primitive["x2"], primitive["y2"]
                dx, dy = x2 - x1, y2 - y1
                length = math.hypot(dx, dy)
                if length <= 0:
                    raise ValueError(primitive_id + ": arrow endpoints must differ")
                ux, uy = dx / length, dy / length
                head_length = min(12.0, length * 0.4)
                half_width = head_length * 0.38
                bx, by = x2 - ux * head_length, y2 - uy * head_length
                px, py = -uy * half_width, ux * half_width
                line = ET.SubElement(element, "line")
                set_geometry(line, primitive, ("x1", "y1", "x2", "y2"))
                set_paint(line, primitive)
                color = str(primitive.get("stroke", "#17202a"))
                ET.SubElement(element, "path", {
                    "d": "M %s %s L %s %s L %s %s Z" % (
                        number(x2), number(y2), number(bx + px), number(by + py),
                        number(bx - px), number(by - py)),
                    "fill": color, "stroke": "none",
                })
        elif kind == "text":
            element = ET.SubElement(parent, "text")
            set_common(element, primitive, source_ids, claim_ids)
            set_geometry(element, primitive, ("x", "y"))
            element.set("font-family", str(primitive.get("font_family", "Arial, sans-serif")))
            element.set("font-size", number(primitive.get("font_size", 18)))
            element.set("fill", str(primitive.get("fill", "#17202a")))
            if "font_weight" in primitive:
                element.set("font-weight", str(primitive["font_weight"]))
            if "anchor" in primitive:
                element.set("text-anchor", str(primitive["anchor"]))
            if "value_id" in primitive:
                mapping_id = primitive.get("mapping_id")
                point = points.get((mapping_id, primitive["value_id"]))
                mapping = mappings.get(mapping_id)
                if point is None or mapping is None:
                    raise ValueError(primitive_id + ": unknown mapping/value reference")
                template = primitive.get("template")
                if not isinstance(template, str):
                    raise ValueError(primitive_id + ": value labels require a template")
                element.text = template.format(
                    value=format_value(point["value"]), unit=mapping["unit"],
                    label=point.get("label", point["id"]),
                )
                element.set("data-evidence-id", point.get("evidence_id", mapping["evidence_id"]))
                element.set("data-value", format_value(point["value"]))
                element.set("data-unit", mapping["unit"])
            else:
                if not isinstance(primitive.get("text"), str) or not primitive["text"].strip():
                    raise ValueError(primitive_id + ": text must be nonempty")
                element.text = primitive["text"]
        elif kind == "bar":
            mapping_id = primitive.get("mapping_id")
            mapping = mappings.get(mapping_id)
            point = points.get((mapping_id, primitive.get("value_id")))
            if mapping is None or point is None:
                raise ValueError(primitive_id + ": bar requires valid mapping_id and value_id")
            if mapping.get("scale") != "linear" or mapping.get("channel") != "length" or mapping.get("transform"):
                raise ValueError(primitive_id + ": bar supports only direct linear length mappings")
            domain = mapping["domain"]
            value_range = mapping["range"]
            expected = value_range[0] + (point["value"] - domain[0]) * (
                value_range[1] - value_range[0]) / (domain[1] - domain[0])
            if not math.isclose(expected, point["encoded_value"], rel_tol=1e-9, abs_tol=1e-9):
                raise ValueError(primitive_id + ": encoded_value does not match linear map")
            element = ET.SubElement(parent, "rect")
            set_common(element, primitive, source_ids, claim_ids)
            set_geometry(element, primitive, ("x", "y", "height"))
            if primitive["height"] <= 0:
                raise ValueError(primitive_id + ": bar height must be positive")
            element.set("width", number(abs(expected)))
            if expected < 0:
                element.set("x", number(primitive["x"] + expected))
            element.set("data-value", format_value(point["value"]))
            element.set("data-encoded-value", number(expected))
            element.set("data-unit", mapping["unit"])
            element.set("data-evidence-id", point.get("evidence_id", mapping["evidence_id"]))
            set_paint(element, primitive)
        elif kind == "image":
            href = primitive.get("href", "")
            if not isinstance(href, str) or not href.startswith("data:image/"):
                raise ValueError(primitive_id + ": image href must be an embedded data:image URI")
            if primitive["width"] <= 0 or primitive["height"] <= 0:
                raise ValueError(primitive_id + ": image dimensions must be positive")
            aspect = primitive.get("preserveAspectRatio", "xMidYMid meet")
            if aspect == "none":
                raise ValueError(primitive_id + ": source-image stretching is not allowed")
            crop = primitive.get("crop")
            if crop is not None:
                natural_width = primitive.get("natural_width")
                natural_height = primitive.get("natural_height")
                if (not isinstance(crop, list) or len(crop) != 4
                        or not all(isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) for value in crop)
                        or not all(isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value > 0
                                   for value in (natural_width, natural_height))):
                    raise ValueError(primitive_id + ": crop requires finite natural dimensions and four finite coordinates")
                crop_x, crop_y, crop_width, crop_height = crop
                if (crop_x < 0 or crop_y < 0 or crop_width <= 0 or crop_height <= 0
                        or crop_x + crop_width > natural_width or crop_y + crop_height > natural_height):
                    raise ValueError(primitive_id + ": crop rectangle is outside the natural image bounds")
                element = ET.SubElement(parent, "svg")
                set_common(element, primitive, source_ids, claim_ids)
                set_geometry(element, primitive, ("x", "y", "width", "height"))
                element.set("viewBox", " ".join(number(value) for value in crop))
                element.set("preserveAspectRatio", aspect)
                image = ET.SubElement(element, "image", {
                    "id": primitive_id + "_SOURCE", "x": "0", "y": "0",
                    "width": number(natural_width), "height": number(natural_height),
                    "href": href, "preserveAspectRatio": "xMidYMid meet",
                    "data-source-ids": sources_for(primitive),
                    "data-natural-width": number(natural_width),
                    "data-natural-height": number(natural_height),
                    "data-crop": " ".join(number(value) for value in crop),
                })
            else:
                element = ET.SubElement(parent, "image")
                set_common(element, primitive, source_ids, claim_ids)
                set_geometry(element, primitive, ("x", "y", "width", "height"))
                element.set("href", href)
                element.set("preserveAspectRatio", aspect)
                for field in ("natural_width", "natural_height"):
                    if field in primitive:
                        value = primitive[field]
                        if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value) or value <= 0:
                            raise ValueError(primitive_id + ": " + field + " must be finite and positive")
                        element.set("data-" + field.replace("_", "-"), number(value))
        else:
            raise ValueError(primitive_id + ": unsupported primitive type " + repr(kind))
        # Panel/background decoration must never hide evidence marks that live in
        # visual groups created before primitive layout is applied.
        if primitive.get("decorative", False):
            parent.remove(element)
            parent.insert(0, element)
    ET.indent(root, space="  ")
    return ET.ElementTree(root)


def atomic_write_tree(tree, output):
    destination = os.path.abspath(output)
    parent = os.path.dirname(destination)
    os.makedirs(parent, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile("wb", dir=parent, prefix=".scene-", suffix=".svg", delete=False) as handle:
            temporary = handle.name
            tree.write(handle, encoding="utf-8", xml_declaration=True)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, destination)
        temporary = None
    finally:
        if temporary and os.path.exists(temporary):
            os.unlink(temporary)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scene", help="IR JSON with source-linked primitives")
    parser.add_argument("output", help="Editable SVG destination")
    args = parser.parse_args(argv)
    try:
        spec = load_json(args.scene)
        tree = build_svg(spec)
        atomic_write_tree(tree, args.output)
    except (OSError, ValueError, KeyError, ET.ParseError) as exc:
        print("SCENE ERROR: %s" % exc, file=sys.stderr)
        return 2
    print("PASS: editable source-linked SVG scene written; render and visual/scientific review still required")
    return 0


if __name__ == "__main__":
    sys.exit(main())
