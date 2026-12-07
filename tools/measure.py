"""Read a Multisim transient CSV and describe the operating point and shape.

Meant to be both a command and a library: a report builder can ``import
measure`` and call ``load`` / ``settled`` / ``classify`` directly, which is how
the numbers in the sample report stay tied to the CSVs instead of being retyped.

    python measure.py cases/*.csv
    python measure.py cases/normal.csv --vce "V(PR_VC)-V(PR_VE)" --label 正常放大

Two properties of the raw data this handles:

  * The last row is the termination sample Multisim appends when the run stops;
    every channel reads zero there, so a rail check would call it a hit.
  * The first part of the record still carries the coupling-capacitor transient
    (C2 = 122 uF with 1.2 kOhm is a 146 ms time constant against a 0.25 s run),
    so only the settled tail is measured.

Clipping is judged by SLOPE, not by a voltage threshold.  A clipped peak is
flat: the slope stays near zero for a large part of the cycle, while a clean
sine only pauses at its turning point.  A rail test would miss this circuit's
cut-off plateau entirely -- see docs/04-踩坑清单.md.
"""

from __future__ import annotations

import argparse
import csv
import sys


def load(path: str, vce: str | None = None):
    """Load a transient CSV into column lists.

    ``vce`` names the output to treat as the collector-emitter voltage.  It may
    be a plain column name (``V(PR_VCE)`` if you probe across the device) or a
    difference such as ``V(PR_VC)-V(PR_VE)``; the latter is what this circuit
    needs, since both probes are single-ended to ground.
    """
    with open(path, encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    if not rows:
        raise SystemExit(f"{path}: empty")

    chan = [k for k in rows[0] if k != "time_s"]
    rows = [r for r in rows if any(abs(float(r[k])) > 1e-12 for k in chan)]

    data = {k: [float(r[k]) for r in rows] for k in chan}
    data["time_s"] = [float(r["time_s"]) for r in rows]
    data["_path"] = path
    data["_channels"] = chan

    if vce is None:
        data["vce"] = data[chan[0]]
    elif "-" in vce and vce not in data:
        a, b = vce.split("-", 1)
        a, b = a.strip(), b.strip()
        for nm in (a, b):
            if nm not in data:
                raise SystemExit(
                    f"{path}: no column {nm!r}; have {', '.join(chan)}")
        data["vce"] = [x - y for x, y in zip(data[a], data[b])]
    elif vce in data:
        data["vce"] = data[vce]
    else:
        raise SystemExit(f"{path}: no column {vce!r}; have {', '.join(chan)}")
    return data


def settled(d, frac=0.55):
    """Indices of the settled tail of the record."""
    return list(range(int(len(d["time_s"]) * frac), len(d["time_s"])))


def classify(d, idx, flat_ratio=0.06, min_share=0.05):
    """Describe the output shape from the flat parts of the waveform.

    Returns ``(label, top_flat, bottom_flat)``.
    """
    vals = [d["vce"][i] for i in idx]
    n = len(vals)
    if n < 4:
        return "数据不足", False, False

    slope = [abs(vals[i + 1] - vals[i]) for i in range(n - 1)]
    normalizer = sum(slope) / len(slope)
    if normalizer <= 0:
        return "无变化", False, False

    lo, hi = min(vals), max(vals)
    mid = (lo + hi) / 2
    flat = [s <= normalizer * flat_ratio for s in slope]

    top_share = sum(1 for i, f in enumerate(flat)
                    if f and vals[i] > mid) / len(slope)
    bot_share = sum(1 for i, f in enumerate(flat)
                    if f and vals[i] < mid) / len(slope)

    top, bot = top_share > min_share, bot_share > min_share
    if top and bot:
        return "顶部与底部同时削平", top, bot
    if top:
        return "顶部削平（进入截止）", top, bot
    if bot:
        return "底部削平（进入饱和）", top, bot
    return "完整正弦，无削顶", top, bot


def summary(path: str, vce: str | None = None, frac: float = 0.55):
    """One dict with everything a table row needs."""
    d = load(path, vce)
    idx = settled(d, frac)
    mean = lambda a: sum(a[i] for i in idx) / len(idx)
    shape, top, bot = classify(d, idx)
    out = dict(
        path=path,
        n=len(d["time_s"]),
        vceq=mean(d["vce"]),
        vce_lo=min(d["vce"][i] for i in idx),
        vce_hi=max(d["vce"][i] for i in idx),
        shape=shape, top=top, bot=bot,
        channels={c: (mean(d[c]), max(abs(d[c][i]) for i in idx)) for c in d["_channels"]},
    )
    # A per-channel mean/max lets a report pull VEQ, Vi and Vo without knowing
    # the column names in advance.
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("csv", nargs="+")
    ap.add_argument("--vce", default=None,
                    help='column or "A-B" difference for v_CE')
    ap.add_argument("--label", default=None, help="name printed on the row")
    ap.add_argument("--settle", type=float, default=0.55,
                    help="fraction of the record to skip (default 0.55)")
    args = ap.parse_args()

    print(f"{'file':28s} {'n':>6s} {'VCEQ':>7s} {'VCE_lo':>7s} {'VCE_hi':>7s}  shape")
    for path in args.csv:
        s = summary(path, args.vce, args.settle)
        name = args.label or path.rsplit("/", 1)[-1]
        print(f"{name:28s} {s['n']:6d} {s['vceq']:7.3f} {s['vce_lo']:7.3f} "
              f"{s['vce_hi']:7.3f}  {s['shape']}")
        for c, (mean, peak) in s["channels"].items():
            print(f"    {c:14s} mean={mean:8.3f} V   |peak|={peak:7.3f} V")


if __name__ == "__main__":
    main()
