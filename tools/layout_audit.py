"""Compare physical wire lengths, spans and shared junctions in decoded .ms14 files."""

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import msxml
from drawing_graph import Drawing, PIN, links, wire_points


def extent(points):
    if not points:
        return 0, 0
    xs, ys = zip(*points)
    return max(xs) - min(xs), max(ys) - min(ys)


def route_length(points):
    return sum(abs(x2 - x1) + abs(y2 - y1)
               for (x1, y1), (x2, y2) in zip(points, points[1:]))


def bend_count(points):
    return sum((a[0] == b[0]) != (b[0] == c[0])
               for a, b, c in zip(points, points[1:], points[2:])
               if a != b and b != c)


def measure(drawing):
    nets = defaultdict(list)
    net_ids = defaultdict(set)
    junction_nets = defaultdict(set)
    symbol_points = [msxml.pin_abs(connector, stop=symbol.tag)
                     for symbol, _, connector in drawing.connectors.values()]
    for wire in drawing.wires:
        nid = wire.get("Node")
        # Display same-named CiNodes in one row, while keeping geometry and IDs intact.
        name = drawing.node_name(nid) or f"@{nid}"
        nets[name].append(wire_points(wire))
        net_ids[name].add(nid)
        for attr in ("Connect1", "Connect2"):
            endpoint = drawing.by_id.get(wire.get(attr))
            for peer_id in links(endpoint) if endpoint is not None else ():
                junction_nets[peer_id].add(name)

    degrees = Counter()
    net_degrees = defaultdict(Counter)
    for peer_id, names in junction_nets.items():
        peer = drawing.by_id.get(peer_id)
        if peer is not None and peer.tag == PIN and peer.getparent().getparent() is drawing.objects:
            degree = len(links(peer))
            degrees[degree] += 1
            for name in names:
                net_degrees[name][degree] += 1

    by_net = {}
    for name, paths in nets.items():
        by_net[name] = {
            "length": sum(map(route_length, paths)),
            "span": extent([xy for path in paths for xy in path]),
            "bends": sum(map(bend_count, paths)),
            "wires": len(paths),
            "nodes": len(net_ids[name]),
            "degrees": net_degrees[name],
        }
    points = symbol_points + [xy for paths in nets.values() for path in paths for xy in path]
    return {
        "length": sum(stats["length"] for stats in by_net.values()),
        "span": extent(points),
        "bends": sum(stats["bends"] for stats in by_net.values()),
        "wires": len(drawing.wires),
        "degrees": degrees,
        "nets": by_net,
    }


def span_text(size):
    return " x ".join(f"{side:g}" for side in size)


def degree_text(degrees):
    return ", ".join(f"{degree}-way x {count}" for degree, count in sorted(degrees.items())) or "-"


def print_report(result, names):
    print(f"  Pin/wire span: {span_text(result['span'])} | Wire length: {result['length']:g}"
          f" | Bends: {result['bends']} | Wire objects: {result['wires']}")
    print(f"  Junctions: {degree_text(result['degrees'])}")
    print(f"  {'Net':<14} {'Length':>8} {'Span':>17} {'Bends':>5} {'Wires':>5} {'CiNodes':>7}  Junctions")
    for name in names:
        stats = result["nets"].get(name)
        if stats is None:
            print(f"  {name:<14} (no drawn wires)")
            continue
        print(f"  {name:<14} {stats['length']:>8g} {span_text(stats['span']):>17}"
              f" {stats['bends']:>5} {stats['wires']:>5} {stats['nodes']:>7}  {degree_text(stats['degrees'])}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", help="decoded project XML")
    parser.add_argument("after", nargs="?", help="optional second XML to compare")
    parser.add_argument("--nets", nargs="+", metavar="NET", help="report only these net names")
    args = parser.parse_args()
    results = []
    for path in (args.input, args.after):
        if path is None:
            continue
        drawing = Drawing(msxml.parse_path(path))
        drawing.require_valid()
        result = measure(drawing)
        names = args.nets or sorted(result["nets"], key=lambda name: (-result["nets"][name]["length"], name))
        print(f"{path} (drawing units)")
        print_report(result, names)
        results.append(result)
    if len(results) == 2:
        before, after = results
        change = after["length"] - before["length"]
        percent = f" ({100 * change / before['length']:+.1f}%)" if before["length"] else ""
        print(f"  Total wire length change: {change:+g}{percent}")


if __name__ == "__main__":
    try:
        main()
    except ValueError as exc:
        raise SystemExit(f"layout_audit: {exc}") from None
