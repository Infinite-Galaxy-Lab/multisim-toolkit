"""List what a decoded .ms14 contains: symbols, their pins, and the net names.

This is the tool you run first when writing a ``layout_tables.py`` for a new
circuit.  It answers the three questions the table needs:

    * what refdes exist, and what is each symbol's pin called
    * where does each pin actually sit right now, in absolute units
    * what are the CiNode LocalName values the wires must name

    python inspect_project.py base.xml            # symbols, nets, probes
    python inspect_project.py base.xml --nets     # net names only
    python inspect_project.py base.xml --pins Q1  # one symbol, verbosely

Pin coordinates are what an anchor in LAYOUT has to land on.  Because relayout.py
only *translates*, the offset between two pins of one symbol is fixed: pick
whichever pin makes the table readable and the rest follows.
"""

from __future__ import annotations

import argparse
from collections import Counter
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import msxml  # noqa: E402

from drawing_graph import Drawing, object_id


def symbols(root):
    drawing = Drawing(root)
    names = Counter(drawing.refdes(obj) for obj in drawing.symbols)
    out = {}
    for obj in drawing.symbols:
        name = drawing.refdes(obj)
        if not name or names[name] > 1:
            name = "@" + object_id(obj)
        out[name] = [(msxml.text(pin.get("PinName")), msxml.pin_abs(con, stop=obj.tag))
                     for owner, pin, con in drawing.connectors.values() if owner is obj]
    return out


def nets(root):
    out = []
    for item in root.iter("Item"):
        if len(item) and item[0].tag == "CiNode":
            out.append(((item[0].get("LocalName") or "").replace("&ASC", ""),
                        item.get("CiID")))
    return out


def probes(root):
    out = []
    drawing = Drawing(root)
    for obj in root.iter("CIITProbeExtComponent"):
        ci = drawing.ci.get(obj.get("CiProbeExtComp"))
        out.append((
            obj.get("UniqueID"),
            msxml.text(ci.get("LocalName")) if ci is not None else "",
            (round(float(obj.get("Transformer-M20", 0)), 2),
             round(float(obj.get("Transformer-M21", 0)), 2)),
        ))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("xml")
    ap.add_argument("--nets", action="store_true", help="net names only")
    ap.add_argument("--pins", metavar="REF", help="detail for one symbol")
    args = ap.parse_args()

    root = msxml.parse_path(args.xml)

    if args.nets:
        for name, cid in nets(root):
            print(f"{name}\t{cid}")
        return

    syms = symbols(root)
    if args.pins:
        if args.pins not in syms:
            raise SystemExit(
                f"no symbol {args.pins!r}; have {', '.join(sorted(syms))}")
        print(f"{args.pins}:")
        for name, pos in syms[args.pins]:
            print(f"  {name:10s} {pos}")
        return

    print(f"{len(syms)} symbols")
    for ref in sorted(syms):
        pins = syms[ref]
        shown = ", ".join(f"{n}@{p}" for n, p in pins[:6])
        more = "" if len(pins) <= 6 else f" (+{len(pins) - 6})"
        print(f"  {ref:8s} {len(pins):2d} pins  {shown}{more}")

    print(f"\n{len(nets(root))} nets")
    for name, _ in nets(root):
        print(f"  {name}")

    pr = probes(root)
    if pr:
        print(f"\n{len(pr)} probes  (saved name and position)")
        for uid, text, pos in pr:
            print(f"  #{uid:>3s} {text!r:24s} at {pos}")


if __name__ == "__main__":
    main()
