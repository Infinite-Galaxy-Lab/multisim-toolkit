"""Plot the v_CE waveform of several simulated cases on one figure.

Reads the CSVs produced by run_transient.ps1 and writes a PNG.  Each panel shows
the last few cycles of the settled record, with the measured quiescent level and
the two rails drawn for reference.

    python plot_waveforms.py out.png --vce "V(PR_VC)-V(PR_VE)" \
        --case 正常放大:cases/normal.csv --case 截止失真:cases/cutoff.csv ...

The case order on the command line is the panel order.  Titles are composed from
the measurement itself, so they cannot drift away from the data.
"""

from __future__ import annotations

import argparse
import os
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

# Run with -I: the script directory is not on sys.path, so add this package's
# tools folder to import the measurement module sitting next to it.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import measure  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out")
    ap.add_argument("--case", action="append", required=True,
                    metavar="LABEL:CSV", help="repeatable, in panel order")
    ap.add_argument("--vce", default=None, help='column or "A-B" for v_CE')
    ap.add_argument("--freq", type=float, default=1000.0,
                    help="signal frequency in Hz (default 1000)")
    ap.add_argument("--vcc", type=float, default=12.0, help="upper rail (V)")
    ap.add_argument("--vsat", type=float, default=0.2,
                    help="saturation voltage drawn as the lower rail (V)")
    ap.add_argument("--cycles", type=float, default=3.0,
                    help="cycles shown per panel (default 3)")
    ap.add_argument("--title", default="v_CE 波形对比")
    ap.add_argument("--vceq-label", default="VCEQ")
    args = ap.parse_args()

    plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei",
                                       "Noto Sans CJK SC", "DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False

    cases = []
    for spec in args.case:
        label, _, path = spec.partition(":")
        if not path:
            raise SystemExit(f"--case wants LABEL:CSV, got {spec!r}")
        cases.append((label, path))

    n = len(cases)
    fig, axes = plt.subplots(n, 1, figsize=(11, 3.05 * n + 0.8), squeeze=False)
    axes = [a[0] for a in axes]

    for ax, (label, path) in zip(axes, cases):
        d = measure.load(path, args.vce)
        s = measure.summary(path, args.vce)

        idx = measure.settled(d)
        t_end = d["time_s"][idx[-1]]
        window = [i for i in idx
                  if d["time_s"][i] >= t_end - args.cycles / args.freq]
        t0 = d["time_s"][window[0]]
        ts = [(d["time_s"][i] - t0) * 1e3 for i in window]

        ax.plot(ts, [d["vce"][i] for i in window], color="#c62828", lw=2.2,
                label="v_CE", zorder=3)
        ax.axhline(s["vceq"], color="#2e7d32", lw=1.0, ls="-.", zorder=2,
                   label=f"{args.vceq_label} = {s['vceq']:.2f} V")
        ax.axhline(args.vcc, color="0.55", lw=1.0, ls=":", zorder=1,
                   label=f"VCC = {args.vcc:g} V")
        ax.axhline(args.vsat, color="0.55", lw=1.0, ls=":", zorder=1,
                   label=f"VCE(sat) ≈ {args.vsat:g} V")

        ax.set_title(
            f"{label}｜{args.vceq_label} = {s['vceq']:.2f} V  "
            f"VCE ∈ [{s['vce_lo']:.2f}, {s['vce_hi']:.2f}] V  →  {s['shape']}",
            fontsize=9.5)
        ax.set_ylabel("v_CE / V")
        lo = min(d["vce"][i] for i in window)
        hi = max(d["vce"][i] for i in window)
        pad = max((hi - lo) * 0.35, 0.25)
        ax.set_ylim(lo - pad, min(hi + pad, args.vcc + 0.4))
        ax.set_xlim(0, args.cycles)
        ax.grid(alpha=0.25)
        ax.legend(loc="upper right", fontsize=8, ncol=2, framealpha=0.9)

    axes[-1].set_xlabel("t / ms")
    fig.suptitle(args.title, fontsize=13)
    fig.tight_layout()
    fig.savefig(args.out, dpi=160)
    print("saved", args.out)


if __name__ == "__main__":
    main()
