"""Shared XML reading and geometry for Multisim dumps.

Every tool in this package needs the same two things, and they are subtle enough
that four copies would drift apart:

  * a parser that survives Multisim's habit of putting literal CR/LF inside
    quoted attributes (a conforming parser folds them to spaces and corrupts the
    SPICE / Forth templates), while refusing DTDs and entity expansion outright;
  * the affine-transform walk that turns a pin's local coordinates into absolute
    schematic coordinates.

Importing this module also makes the package importable under ``python -I``,
where the script's own directory is dropped from ``sys.path``.
"""

from __future__ import annotations

import os
import re
import sys
import warnings

# The tools are run with -I, so sys.path has no script directory.  Add it, so
# `import msxml` / `import measure` work regardless of the current directory.
_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

with warnings.catch_warnings():
    # defusedxml.lxml is deprecated upstream but is the only preconfigured
    # lxml wrapper that keeps lxml's API (iterancestors) with DTDs refused.
    warnings.simplefilter("ignore", DeprecationWarning)
    import defusedxml.lxml as _safe


def parse_bytes(raw: bytes):
    """Parse a decoded Multisim XML dump.  DTDs and entities are refused."""
    raw = raw.replace(b"\0", b"")
    raw = re.sub(rb'"[^"]*"',
                 lambda m: m.group(0).replace(b"\r\n", b"&#10;")
                 .replace(b"\n", b"&#10;").replace(b"\r", b"&#10;"),
                 raw)
    return _safe.fromstring(raw, forbid_dtd=True, forbid_entities=True)


def parse_path(path: str):
    """Read and parse a decoded dump from disk."""
    with open(path, "rb") as fh:
        return parse_bytes(fh.read())


def matrix(e):
    """The 2x3 affine transform attached to one element."""
    return [float(e.get("Transformer-M" + n, d))
            for n, d in [("00", "1"), ("01", "0"), ("10", "0"),
                         ("11", "1"), ("20", "0"), ("21", "0")]]


def apply(m, x, y):
    a, b, c, d, h, k = m
    return x * a + y * c + h, x * b + y * d + k


def pin_abs(e, stop="CIITSymbolComp"):
    """Absolute position of a connector, walking ancestors up to its symbol."""
    x = float(e.get("ptCenterX", 0))
    y = float(e.get("ptCenterY", 0))
    for node in [e] + list(e.iterancestors()):
        x, y = apply(matrix(node), x, y)
        if node.tag == stop:
            break
    return round(x, 3), round(y, 3)


def text(value):
    return (value or "").removeprefix("&ASC")


def refdes(e, component=None):
    """Find the refdes in the symbol or its electrical component."""
    label = e.find("Objects/Item/CIITSymTextCompName")
    return (text(e.get("InstanceRefDes")) or
            (text(label.get("Output")) if label is not None else "") or
            (text(component.get("LocalName")) if component is not None else ""))
