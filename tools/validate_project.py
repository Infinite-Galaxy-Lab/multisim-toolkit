"""Validate native Multisim drawing structure before encoding a decoded project."""
import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import msxml
from drawing_graph import Drawing


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("xml", help="decoded .ms14 XML")
    args = parser.parse_args()
    try:
        diagram = Drawing(msxml.parse_path(args.xml))
        diagram.require_valid()
    except (OSError, ValueError, TypeError) as exc:
        parser.exit(1, f"{args.xml}: {exc}\n")
    print(f"OK: {len(diagram.symbols)} symbols, {len(diagram.wires)} wires")


if __name__ == "__main__":
    main()
