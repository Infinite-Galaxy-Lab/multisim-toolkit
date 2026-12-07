"""Change a component parameter in a decoded Multisim XML.

Reads XML on stdin, writes XML on stdout.  Nothing else is touched.

    python set_params.py --list
    python set_params.py --peak 15
    python set_params.py --pot RW --percent 0
    python set_params.py --peak 4 --pot RW --percent 61.3

Why this is not a one-line find-and-replace
-------------------------------------------
Multisim stores a parameter several times over, for different consumers, and
they all have to agree or the drawing and the solver drift apart:

  * ``CiaParamList/doubles/Item[@Value]``    -- what the simulator reads
  * ``CiaParamList/parameters/Item[@Value]`` -- the text drawn on the schematic
  * an interactive control additionally keeps
      - a ``<pct>  VARIABLE  setting`` line inside a Forth template,
      - a second copy of that same template in the saved initial-condition
        block,
      - a ``0.000000;<pct>;`` slider value list,
      - a serialised Forth stack ``<pct*1000> <pct> 2 0`` that seeds the
        control when the project opens.

Miss any of the last four and the classic symptom appears: "the label says 40 %
but the resistance is still 90 kOhm".  ``--pot`` patches all of them and prints
how many substitutions it made, so a silent no-op is impossible.

Pass ``--list`` first on an unfamiliar project: it prints every parameter slot,
which is how you find the index that holds what you want to change.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import msxml  # noqa: E402


def symbol(root, ref):
    for obj in root.iter("CIITSymbolComp"):
        if msxml.refdes(obj) == ref:
            return obj
    raise SystemExit(f"missing symbol {ref!r}")


def component(root, ref):
    cid = symbol(root, ref).get("CiComponent")
    for wrapper in root.iter("Item"):
        if wrapper.get("CiID") == cid and len(wrapper):
            return wrapper[0]
    raise SystemExit(f"missing component data for {ref!r}")


def params(ci):
    return ci.find("Attributes/Item/CiaParamList")


def set_param(ci, index, value, text):
    """Set both the numeric slot and the displayed text of one parameter."""
    par = params(ci)
    doubles = par.findall("doubles/Item")
    shown = par.findall("parameters/Item")
    if index >= len(doubles):
        raise SystemExit(
            f"parameter slot {index} does not exist (0..{len(doubles)-1})")
    doubles[index].set("Value", f"{value:g}")
    if index < len(shown):
        shown[index].set("Value", "&ASC" + text)


def eng(value: float, unit: str = "") -> str:
    """Short engineering-notation label, e.g. 0.263 -> '263m'."""
    if value == 0:
        return "0" + unit
    for scale, suffix in ((1e3, "k"), (1, ""), (1e-3, "m"), (1e-6, "u")):
        if abs(value) >= scale * 0.999:
            return f"{value / scale:g}{suffix}{unit}"
    return f"{value:g}{unit}"


def list_params(root, refs):
    for ref in refs:
        ci = component(root, ref)
        par = params(ci)
        print(f"===== {ref} =====")
        if par is None:
            print("  no CiaParamList")
            continue
        doubles = par.findall("doubles/Item")
        shown = par.findall("parameters/Item")
        for i in range(max(len(doubles), len(shown))):
            d = doubles[i].get("Value") if i < len(doubles) else "-"
            p = shown[i].get("Value") if i < len(shown) else "-"
            print(f"  [{i:2d}] double={d!r:28s} text={p!r}")
        for attr in ci.findall("Attributes"):
            for child in attr:
                if child.tag == "CiaCString" and child.get("String"):
                    s = child.get("String")
                    if len(s) < 160 and ("VARIABLE" in s or "%" in s):
                        print(f"  str = {s!r}")


def patch_pot(root, ref, pct):
    """Move an interactive potentiometer to ``pct`` percent, in every place."""
    ci = component(root, ref)
    scaled = pct * 1000.0
    hits = [0]

    def patch(text: str) -> str:
        text, k = re.subn(r"[0-9.]+\s+VARIABLE\s+setting",
                          f"{pct:g}            VARIABLE  setting", text)
        hits[0] += k
        text, k = re.subn(r"(0\.000000;)[0-9.]+(;)",
                          rf"\g<1>{pct:.6f}\g<2>", text)
        hits[0] += k
        text, k = re.subn(r"[0-9.]+\s+[0-9.]+\s+2\s+0\s*$",
                          f"{scaled:g} {pct:g} 2 0", text)
        hits[0] += k
        return text

    for node in ci.iter():
        for key, val in list(node.attrib.items()):
            node.set(key, patch(val))
        if node.text and node.text.strip():
            node.text = patch(node.text)
        for child in node:
            if child.tail and child.tail.strip():
                child.tail = patch(child.tail)
            if child.tag == "Item" and child.get("Value"):
                child.set("Value", patch(child.get("Value")))

    if not hits[0]:
        raise SystemExit(
            f"{ref} does not look like an interactive potentiometer "
            "(no VARIABLE-setting string found)")

    # Total resistance stays as the part defines it; the percent is a position.
    par = params(ci)
    if par is not None and len(par.findall("doubles/Item")) >= 6:
        total = float(par.findall("doubles/Item")[5].get("Value") or 1e5)
        set_param(ci, 5, total, eng(total))

    # the drawn badge: "61.3 %" and the part name
    sym = symbol(root, ref)
    for text in sym.findall("Objects/Item/CIITVariableSymText"):
        text.set("Output", f"&ASC{pct:g} %")
    for value in sym.findall("Objects/Item/CIITSymTextCompValue"):
        value.set("Output", "&UNI100k_uc103a9 Key=B")

    series = (1.0 - pct / 100.0) * 100e3
    print(f"{ref}: {pct:g} %  ->  series {series:.0f} ohm   patches={hits[0]}",
          file=sys.stderr)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--list", action="store_true",
                    help="print parameter tables instead of changing anything")
    ap.add_argument("--refs", default="VS,RW",
                    help="refdes list for --list (default VS,RW)")
    ap.add_argument("--source", default="VS",
                    help="refdes of the sine source (default VS)")
    ap.add_argument("--peak", type=float,
                    help="sine source peak amplitude, volts")
    ap.add_argument("--peak-slot", type=int, default=1,
                    help="which parameter slot holds the peak (default 1)")
    ap.add_argument("--pot", help="refdes of the interactive potentiometer")
    ap.add_argument("--percent", type=float,
                    help="potentiometer position, 0..100")
    ap.add_argument("--input", type=Path, help="decoded XML; defaults to stdin")
    ap.add_argument("--output", type=Path, help="new XML file; defaults to stdout")
    args = ap.parse_args()
    if args.list and args.output is not None:
        ap.error("--list cannot be combined with --output")

    raw = args.input.read_bytes() if args.input is not None else sys.stdin.buffer.read()
    root = msxml.parse_bytes(raw)

    if args.list:
        list_params(root, [r for r in args.refs.split(",") if r])
        return

    if args.peak is None and args.pot is None:
        raise SystemExit("nothing to do: pass --list, --peak and/or --pot")

    if args.peak is not None:
        set_param(component(root, args.source), args.peak_slot,
                  args.peak, eng(args.peak))
        print(f"{args.source}: peak {args.peak:g} V", file=sys.stderr)

    if args.pot is not None:
        if args.percent is None:
            raise SystemExit("--pot needs --percent")
        if not 0.0 <= args.percent <= 100.0:
            raise SystemExit("--percent must be within 0..100")
        patch_pot(root, args.pot, args.percent)

    from lxml import etree

    out = etree.tostring(root, xml_declaration=True, encoding="ASCII",
                         pretty_print=True)
    out = out.replace(b"&#10;", b"\r\n").replace(b"&#13;", b"\r")
    if args.output is None:
        sys.stdout.buffer.write(out)
    else:
        try:
            with args.output.open("xb") as target:
                target.write(out)
        except OSError as exc:
            ap.exit(1, f"set_params: {exc}\n")


if __name__ == "__main__":
    main()
