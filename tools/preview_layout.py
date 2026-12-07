"""Render a decoded .ms14 XML to a PNG so the layout can be judged without the GUI.

Green dashed boxes are symbol bodies (from the pin span), red lines are wires,
orange diamonds are probes.  This is the fast loop for tuning
``layout_tables.py``: change a coordinate, re-run, look.  Only after the sketch
looks right is it worth spending 45 seconds opening the real project.

    python preview_layout.py <decoded.xml> <out.png>
"""

from __future__ import annotations

import os
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import msxml  # noqa: E402
from drawing_graph import Drawing, SYMBOL_TAGS, junction_center, wire_points  # noqa: E402


def main(path, out):
    root = msxml.parse_path(path)
    drawing = Drawing(root)
    objects = drawing.objects

    fig, ax = plt.subplots(figsize=(18, 14))
    for item in objects.findall("Item"):
        if not len(item):
            continue
        obj = item[0]
        tag = obj.tag
        if tag == "CIITLinkComp":
            pts = wire_points(obj)
            if len(pts) >= 2:
                ax.plot([p[0] for p in pts], [p[1] for p in pts],
                        color="#c62828", lw=1.6, zorder=3)
        elif tag == "CODPinComp":
            x, y = junction_center(obj)
            ax.plot([x], [y], marker="o", ms=3, color="#c62828", zorder=4)
        elif tag in SYMBOL_TAGS:
            pins = []
            for p in obj.findall(".//CIITPinSymbolComp"):
                con = p.find(".//CIITPinConnectorComp")
                if con is not None:
                    pins.append(msxml.pin_abs(con, stop=obj.tag))
            if not pins:
                continue
            xs = [p[0] for p in pins]
            ys = [p[1] for p in pins]
            cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
            w = max(max(xs) - min(xs), 24)
            h = max(max(ys) - min(ys), 24)
            ax.add_patch(plt.Rectangle((cx - w / 2 - 6, cy - h / 2 - 6),
                                       w + 12, h + 12, fill=False,
                                       ec="#2e7d32", lw=1.0, ls="--", zorder=2))
            ax.text(cx, cy, drawing.refdes(obj), fontsize=9, color="#1a237e",
                    ha="center", va="center", zorder=5,
                    bbox=dict(boxstyle="round,pad=0.15", fc="white",
                              ec="none", alpha=0.75))
        elif tag == "CIITProbeExtComponent":
            h_ = float(obj.get("Transformer-M20", 0))
            k_ = float(obj.get("Transformer-M21", 0))
            label = (obj.get("InfoBoxText") or obj.get("Text") or "")
            ax.plot([h_], [k_], marker="D", ms=6, color="#ef6c00", zorder=6)
            ax.text(h_, k_ - 8, label.replace("&ASC", "")[:22], fontsize=7,
                    color="#ef6c00", ha="center", zorder=6)

    ax.set_aspect("equal")
    ax.invert_yaxis()          # Multisim Y grows downward
    ax.grid(alpha=0.2)
    ax.set_title(os.path.basename(path))
    fig.tight_layout()
    fig.savefig(out, dpi=130)
    print("saved", out)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    main(sys.argv[1], sys.argv[2])
