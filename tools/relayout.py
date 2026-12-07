"""Translate symbols or rebuild routes without changing the electrical model.

Run in the directory containing layout_tables.py. XML goes from stdin to stdout.
LAYOUT maps refdes to (pin name, sheet coordinate). With no NET_WIRES, existing
native wires and their references are kept. NET_WIRES maps unambiguous CiNode
names to orthogonal polylines and replaces the complete visible wiring.
REUSE_TRUNKS permits shared collinear spans in a net's route declarations.
"""

import argparse
from collections import Counter, defaultdict
from copy import deepcopy
import importlib
import importlib.util
from itertools import count
from math import isclose, isfinite
from pathlib import Path
import sys
from uuid import uuid4

from lxml import etree

sys.path.insert(0, str(Path(__file__).resolve().parent))
import msxml
from drawing_graph import CONNECTOR, LABEL, PIN, WIRE, Drawing, links, object_id, point, wire_points


def set_center(obj, xy):
    obj.set("CenterX", str(xy[0]))
    obj.set("CenterY", str(xy[1]))


def set_origin(obj, xy):
    obj.set("Transformer-M20", str(xy[0]))
    obj.set("Transformer-M21", str(xy[1]))


def set_points(wire, points):
    for attr in list(wire.attrib):
        if attr.startswith("Transformer-M"):
            del wire.attrib[attr]
    group = wire.find("Points")
    group.clear()
    for x, y in points:
        etree.SubElement(group, "Item", X=str(x), Y=str(y))


def pairwise(points):
    return zip(points, points[1:])


def on_segment(xy, a, b):
    return ((a[0] == xy[0] == b[0] and min(a[1], b[1]) <= xy[1] <= max(a[1], b[1])) or
            (a[1] == xy[1] == b[1] and min(a[0], b[0]) <= xy[0] <= max(a[0], b[0])))


def check_grid(xy, grid, label):
    if any(not isclose(v, round(v / grid) * grid, rel_tol=0, abs_tol=0.001) for v in xy):
        raise ValueError(f"{label} at {xy} is off the {grid:g}-unit wiring grid")


def translate(drawing, tables):
    symbols = defaultdict(list)
    for symbol in drawing.symbols:
        symbols[drawing.refdes(symbol)].append(symbol)
        symbols["@" + object_id(symbol)].append(symbol)
    scale = float(getattr(tables, "SYMBOL_SCALE_FACTOR", 1))
    if not isfinite(scale) or scale <= 0:
        raise ValueError("SYMBOL_SCALE_FACTOR must be finite and positive")
    if scale != 1:
        if not getattr(tables, "NET_WIRES", None):
            raise ValueError("SYMBOL_SCALE_FACTOR requires a full reroute")
        for symbol in drawing.symbols:
            for attr, value in zip(("00", "01", "10", "11"), msxml.matrix(symbol)):
                symbol.set("Transformer-M" + attr, str(round(value * scale, 7)))
    if hasattr(tables, "SCOPE_ORIGIN"):
        if len(symbols["XSC1"]) != 1:
            raise ValueError("SCOPE_ORIGIN requires a unique XSC1")
        set_origin(symbols["XSC1"][0], point(*tables.SCOPE_ORIGIN))
    for name, (anchor, target) in getattr(tables, "LAYOUT", {}).items():
        if len(symbols[name]) != 1:
            raise ValueError(f"LAYOUT needs a unique symbol {name!r}, found {len(symbols[name])}")
        symbol = symbols[name][0]
        pins = [(msxml.text(pin.get("PinName")), con)
                for owner, pin, con in drawing.connectors.values() if owner is symbol]
        matches = [con for pin_name, con in pins if pin_name == anchor]
        if len(matches) != 1:
            raise ValueError(f"{name}: expected a unique pin {anchor!r}; have {[p for p, _ in pins]}")
        old = msxml.pin_abs(matches[0], stop=symbol.tag)
        matrix = msxml.matrix(symbol)
        x, y = point(*target)
        set_origin(symbol, (matrix[4] + x - old[0], matrix[5] + y - old[1]))
    return {key: msxml.pin_abs(con, stop=sym.tag)
            for key, (sym, _, con) in drawing.connectors.items()}


def stretch_wires(drawing, previous, current):
    moved = {key: xy for key, xy in current.items() if previous[key] != xy}
    for wire in drawing.wires:
        ends = [drawing.by_id[wire.get(k)] for k in ("Connect1", "Connect2")]
        targets = [moved.get(links(end)[0]) for end in ends]
        if not any(target is not None for target in targets):
            continue
        points = wire_points(wire)
        touching = len(points) == 1
        if touching:
            old, = points
            a, b = (target if target is not None else old for target in targets)
            points = simplify([a, (b[0], a[1]), b])
        elif all(target is not None for target in targets) and (
            (targets[0][0] - points[0][0], targets[0][1] - points[0][1]) ==
            (targets[1][0] - points[-1][0], targets[1][1] - points[-1][1])
        ):
            dx, dy = targets[0][0] - points[0][0], targets[0][1] - points[0][1]
            points = [point(x + dx, y + dy) for x, y in points]
        else:
            # Extend each end without moving the rest of the route or its junction.
            # Preserve the direction of the short lead at the component pin.
            for reverse, target in enumerate(targets):
                if target is None:
                    continue
                if reverse:
                    points.reverse()
                a, b = points[:2]
                bend = (target[0], a[1]) if a[0] == b[0] else (a[0], target[1])
                points[:1] = [target, bend, a]
                if reverse:
                    points.reverse()
            points = simplify(points)
        if not touching and (len(points) < 2 or points[0] == points[-1]):
            raise ValueError(f"move collapses wire {object_id(wire)}; choose a different anchor")
        set_points(wire, points)
        for end, xy in zip(ends, (points[0], points[-1])):
            set_center(end, xy)


def simplify(points):
    result = []
    for xy in points:
        while len(result) >= 2 and any(result[-2][i] == result[-1][i] == xy[i] for i in (0, 1)):
            result.pop()
        if not result or xy != result[-1]:
            result.append(xy)
    return result


def routes(name, polylines, terminals, *, reuse_trunks=False):
    """Split at declared vertices, optionally share spans, then fold bends into wires."""
    segments = []
    for line in polylines:
        vertices = [point(*xy) for xy in line]
        if len(vertices) < 2:
            raise ValueError(f"{name}: wire needs at least two points")
        for a, b in pairwise(vertices):
            if a == b or (a[0] != b[0] and a[1] != b[1]):
                raise ValueError(f"{name}: expected a nonzero horizontal/vertical segment, got {a} to {b}")
            segments.append((a, b))
    vertices = {xy for seg in segments for xy in seg}
    edges = set()
    adj = defaultdict(list)
    for a, b in segments:
        split = sorted(xy for xy in vertices if on_segment(xy, a, b))
        for u, v in pairwise(split):
            if (u, v) in edges:
                if reuse_trunks:
                    continue
                raise ValueError(f"{name}: overlapping segments at {u} to {v}")
            edges.add((u, v))
            adj[u].append(v)
            adj[v].append(u)
    for xy in terminals:
        if len(adj.get(xy, ())) != 1:
            raise ValueError(f"{name}: {terminals[xy][1]} at {xy} needs exactly one wire lead; place tees away from the pin")
    for xy, neighbors in adj.items():
        if len(neighbors) == 1 and xy not in terminals:
            raise ValueError(f"{name}: dangling wire end at {xy}; no matching pin on this net")
    if reuse_trunks and len(edges) >= len(adj):
        raise ValueError(f"{name}: route contains a redundant loop; branch from a shared trunk instead")
    boundaries = {xy for xy, peers in adj.items() if len(peers) != 2}
    result = []
    for start in sorted(boundaries):
        for peer in sorted(adj[start]):
            edge = tuple(sorted((start, peer)))
            if edge not in edges:
                continue
            edges.remove(edge)
            path = [start, peer]
            while path[-1] not in boundaries:
                last = path[-1]
                neighbor = next(xy for xy in adj[last] if xy != path[-2])
                edges.remove(tuple(sorted((last, neighbor))))
                path.append(neighbor)
            if path[0] == path[-1]:
                raise ValueError(f"{name}: wire loops back to the same junction at {start}")
            result.append(simplify(path))
    if edges:
        raise ValueError(f"{name}: isolated wire loop")
    if not result:
        raise ValueError(f"{name}: no wires")
    # A single CiNode identifier describes one connected route in this mode.
    visited = set()
    pending = [result[0][0]]
    while pending:
        xy = pending.pop()
        if xy not in visited:
            visited.add(xy)
            pending.extend(adj[xy])
    if len(visited) != len(adj):
        raise ValueError(f"{name}: routes form disconnected groups")
    return result


def overlapping_span(a, b, c, d):
    for axis in (0, 1):
        other = 1 - axis
        if a[other] == b[other] == c[other] == d[other]:
            lo = max(min(a[axis], b[axis]), min(c[axis], d[axis]))
            hi = min(max(a[axis], b[axis]), max(c[axis], d[axis]))
            return lo < hi
    return False


def rebuild(drawing, specs, coordinates, *, reuse_trunks=False):
    node_ids = defaultdict(list)
    for key in drawing.ci:
        name = drawing.node_name(key)
        if name is not None:
            node_ids[name].append(key)
    chosen = {}
    for name in specs:
        if len(node_ids[name]) != 1:
            raise ValueError(f"NET_WIRES net {name!r} matches {len(node_ids[name])} CiNodes; use move-only mode for duplicate names")
        chosen[node_ids[name][0]] = name
    old_nodes = {wire.get("Node") for wire in drawing.wires}
    if not old_nodes <= chosen.keys():
        missing = sorted(drawing.node_name(key) or str(key) for key in old_nodes - chosen.keys())
        raise ValueError(f"NET_WIRES must cover all drawn nets; missing {', '.join(missing)}")
    if not drawing.wires:
        raise ValueError("rerouting needs wires in the base project to copy their attributes")

    terminal_points = defaultdict(dict)
    occupied = {}
    for cid, (symbol, pin, _) in drawing.connectors.items():
        port = drawing.ci.get(pin.get("PortID"))
        net_ids = [item.get("CiID") for item in port.findall("Nodes/Item")] if port is not None else []
        relevant = [nid for nid in net_ids if nid in chosen]
        xy = coordinates[cid]
        label = f"{drawing.refdes(symbol)}.{msxml.text(pin.get('PinName'))}"
        occupied[xy] = label
        if len(relevant) > 1:
            raise ValueError(f"{label}: multiple target nets for one pin")
        if relevant:
            terminal_points[relevant[0]][xy] = cid, label

    plans = {}
    for nid, name in chosen.items():
        plans[nid] = routes(name, specs[name], terminal_points[nid], reuse_trunks=reuse_trunks)
        # A bare segment may cross another wire. It must not pass through a
        # different pin, since that looks connected but has no endpoint ID.
        for path in plans[nid]:
            for a, b in pairwise(path):
                for xy, label in occupied.items():
                    if on_segment(xy, a, b) and xy not in terminal_points[nid]:
                        raise ValueError(f"{name}: route runs through unrelated pin {label} at {xy}")
    if reuse_trunks:
        segments = [(nid, a, b) for nid, paths in plans.items()
                    for path in paths for a, b in pairwise(path)]
        for index, (nid, a, b) in enumerate(segments):
            for other, c, d in segments[:index]:
                if nid != other and overlapping_span(a, b, c, d):
                    raise ValueError(f"{chosen[nid]} and {chosen[other]} overlap on the same track")

    joints_by_point = {}
    for nid, paths in plans.items():
        for xy, degree in Counter(p for path in paths for p in (path[0], path[-1])).items():
            if degree < 3:
                continue
            if any(other != nid and on_segment(xy, a, b)
                   for other, paths2 in plans.items() for path2 in paths2 for a, b in pairwise(path2)):
                raise ValueError(f"{chosen[nid]}: junction at {xy} lies on another net")
            joints_by_point[nid, xy] = degree

    templates = {wire.get("Node"): deepcopy(wire) for wire in reversed(drawing.wires)}
    label_template = drawing.objects.find(f"Item/{LABEL}")
    label_template = deepcopy(label_template) if label_template is not None else None
    obsolete = {object_id(obj) for obj in drawing.by_id.values()
                if obj.tag in (WIRE, PIN, LABEL) and obj.getparent().getparent() in (drawing.objects, drawing.refs)}
    allocated = {item.get("ID") for item in drawing.diagram.iter("Item") if item.get("ID")}
    sequence = count(900000001)

    def create(container, obj):
        key = str(next(sequence))
        while key in allocated:
            key = str(next(sequence))
        etree.SubElement(container, "Item", ID=key, Class=obj.tag).append(obj)
        return key

    for container in (drawing.objects, drawing.refs):
        for item in list(container):
            if item.get("ID") in obsolete or (container is drawing.refs and not len(item) and item.get("Class") == CONNECTOR):
                container.remove(item)
    for _, _, connector in drawing.connectors.values():
        group = connector.find("ConnectList")
        if group is None:
            etree.SubElement(connector, "ConnectList")
        else:
            group.clear()

    def register(key, tag):
        etree.SubElement(drawing.refs, "Item", ID=key, Class=tag)

    def pin_object(xy, junction=False):
        obj = etree.Element(PIN, Class=PIN, instID="0", Stretchable="1", Moveable="1",
                            LabelSelectable="1", Selectable="1", LockedPenColor="0",
                            LockedBrushColor="0", Layer="511", Text="", Internal="0",
                            Mobility="0" if junction else "1", Hidden="0")
        for attr, value in {"Pen-Style": "0" if junction else "5", "Pen-Width": "1",
                            "PenColor": "255" if junction else "0",
                            "Pen-Color": "255" if junction else "0"}.items():
            obj.set(attr, value)
        set_center(obj, xy)
        etree.SubElement(etree.SubElement(obj, "ElectricalObject", HiddenName="0"), "ModifierInfo")
        etree.SubElement(obj, "ConnectList")
        return obj

    junctions = {}
    for nid, xy in joints_by_point:
        junction = pin_object(xy, junction=True)
        jid = create(drawing.objects, junction)
        register(jid, PIN)
        junctions[nid, xy] = jid, junction

    def endpoint(nid, xy):
        obj = pin_object(xy)
        eid = create(drawing.refs, obj)
        if (nid, xy) in junctions:
            pid, peer = junctions[nid, xy]
        else:
            pid, _ = terminal_points[nid][xy]
            peer = drawing.connectors[pid][2]
            register(pid, CONNECTOR)
        etree.SubElement(obj.find("ConnectList"), "Item", ID=pid, Class=peer.tag)
        etree.SubElement(peer.find("ConnectList"), "Item", ID=eid, Class=PIN)
        return eid

    for nid, paths in plans.items():
        if nid not in templates:
            raise ValueError(f"{chosen[nid]} has no source wire to preserve its electrical modifiers")
        template = templates[nid]
        label = deepcopy(label_template) if label_template is not None else etree.Element(
            LABEL, Class=LABEL, instID="0", Stretchable="0", Moveable="1", LabelSelectable="1",
            Selectable="1", Layer="511", Output="", PenColor="255", FgColor="0", BgColor="16777215",
            Hidden="0", HorizontalAlign="0", VerticalAlign="0", KeepCurrentFont="0",
            **{"Font-Height": "-13", "Font-Weight": "700", "Font-FaceName": "&ASCArial"})
        group = label.find("Links")
        if group is None:
            group = etree.SubElement(label, "Links")
        group.clear()
        label.set("Output", "")
        set_origin(label, (paths[0][0][0] + 3, paths[0][0][1] - 8))
        lid = create(drawing.objects, label)
        register(lid, LABEL)
        for path in paths:
            wire = deepcopy(template)
            wire.set("NodeText", lid)
            set_points(wire, path)
            wire.set("Connect1", endpoint(nid, path[0]))
            wire.set("Connect2", endpoint(nid, path[-1]))
            for item in wire.findall(".//ModifierInfo/Element/Item[@Guid]"):
                item.set("Guid", "{" + str(uuid4()).upper() + "}")
            wid = create(drawing.objects, wire)
            register(wid, WIRE)
            etree.SubElement(group, "Item", ID=wid, Class=WIRE)


def build(root, tables):
    drawing = Drawing(root)
    if getattr(tables, "DROP_SYMBOLS", ()):
        raise ValueError("DROP_SYMBOLS is unsafe for electrical references; delete components in Multisim first")
    specs = getattr(tables, "NET_WIRES", None)
    probes = drawing.objects.findall("Item/CIITProbeExtComponent")
    old_routes = [(wire.get("Node"), wire_points(wire)) for wire in drawing.wires] if probes else []
    if not specs:
        drawing.require_valid()
    previous = {key: msxml.pin_abs(con, stop=sym.tag)
                for key, (sym, _, con) in drawing.connectors.items()}
    current = translate(drawing, tables)
    grid = float(getattr(tables, "WIRING_GRID", 9))
    if not isfinite(grid) or grid <= 0:
        raise ValueError("WIRING_GRID must be finite and positive")
    pins_at = defaultdict(list)
    for key, xy in current.items():
        pins_at[xy].append(key)
    for key, xy in current.items():
        if specs or previous[key] != xy:
            symbol, pin, _ = drawing.connectors[key]
            label = f"{drawing.refdes(symbol)}.{msxml.text(pin.get('PinName'))}"
            check_grid(xy, grid, label)
            if len(pins_at[xy]) > 1:
                raise ValueError(f"{label} at {xy} coincides with another pin")
    if specs:
        for name, polylines in specs.items():
            for line in polylines:
                for xy in line:
                    check_grid(point(*xy), grid, f"{name} wire vertex")
        rebuild(drawing, specs, current, reuse_trunks=getattr(tables, "REUSE_TRUNKS", False))
    else:
        stretch_wires(drawing, previous, current)
    positions = getattr(tables, "PROBE_POS", {})
    used_positions = set()
    if probes:
        new_routes = [(wire.get("Node"), wire_points(wire))
                      for wire in drawing.objects.findall(f"Item/{WIRE}")]

        def nets_at(xy, paths):
            return {nid for nid, points in paths for a, b in pairwise(points) if on_segment(xy, a, b)}

        for probe in probes:
            ci = drawing.ci.get(probe.get("CiProbeExtComp"))
            name = msxml.text(ci.get("LocalName")) if ci is not None else ""
            order = getattr(tables, "PROBE_ORDER", ())
            idx = int(probe.get("UniqueID", "0")) - 1
            if name not in positions and 0 <= idx < len(order):
                name = order[idx]
            old = point(*msxml.matrix(probe)[4:])
            xy = point(*positions[name]) if name in positions else old
            old_nodes, new_nodes = nets_at(old, old_routes), nets_at(xy, new_routes)
            if name in positions or old_nodes:
                if not new_nodes or (old_nodes and new_nodes != old_nodes):
                    raise ValueError(f"probe {name} at {xy} must stay on its original net; check PROBE_POS")
            if name in positions:
                set_origin(probe, xy)
                used_positions.add(name)
    if positions.keys() - used_positions:
        raise ValueError(f"unknown PROBE_POS names: {', '.join(sorted(positions.keys() - used_positions))}")
    Drawing(root).require_valid()
    return root


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--layout", type=Path, help="path to a trusted Python layout table")
    parser.add_argument("--input", type=Path, help="decoded XML; defaults to stdin")
    parser.add_argument("--output", type=Path, help="new XML file; defaults to stdout")
    args = parser.parse_args()
    try:
        if args.layout is None:
            sys.path.insert(0, str(Path.cwd()))
            tables = importlib.import_module("layout_tables")
        else:
            spec = importlib.util.spec_from_file_location("layout_tables", args.layout)
            if spec is None or spec.loader is None:
                raise ValueError("--layout must point to a Python file")
            tables = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(tables)
        raw = args.input.read_bytes() if args.input is not None else sys.stdin.buffer.read()
        root = build(msxml.parse_bytes(raw), tables)
    except (OSError, ValueError, TypeError, ImportError) as exc:
        raise SystemExit(f"relayout: {exc}") from None
    out = etree.tostring(root, xml_declaration=True, encoding="ASCII", pretty_print=True)
    payload = out.replace(b"&#10;", b"\r\n").replace(b"&#13;", b"\r")
    if args.output is None:
        sys.stdout.buffer.write(payload)
    else:
        try:
            with args.output.open("xb") as target:
                target.write(payload)
        except OSError as exc:
            parser.exit(1, f"relayout: {exc}\n")
    print(f"validated and wrote {len(out)} bytes", file=sys.stderr)


if __name__ == "__main__":
    main()
