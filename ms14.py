"""Decode, validate, and re-encode a Multisim project without overwriting files."""

import argparse
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parent
TOOLS = ROOT / "tools"
DECODER = ROOT / "node_modules" / "electronics-workbench-decoder" / "dist"


def run_codec(name, *args):
    script = DECODER / f"{name}.js"
    if not script.is_file():
        raise ValueError("codec missing; run `npm ci --ignore-scripts` in the toolkit directory")
    subprocess.run(["node", str(script), *map(str, args)], check=True)


def validate(source):
    subprocess.run([sys.executable, "-I", str(TOOLS / "validate_project.py"), str(source)], check=True)


def convert(action, source, output):
    if output.exists():
        raise FileExistsError(f"output already exists: {output}")
    with TemporaryDirectory(prefix="multisim-toolkit-") as tmp:
        work = Path(tmp)
        if action == "decode":
            copied = work / "project.ms14"
            shutil.copyfile(source, copied)
            run_codec("ewd", copied)
            result = work / "project.ms14.xml"
        else:
            # Validate the same bytes that will be passed to the encoder.
            copied = work / "project.xml"
            shutil.copyfile(source, copied)
            validate(copied)
            result = work / "project.ms14"
            run_codec("ewe", copied, "-o", result, "-f", "multisim")
        with result.open("rb") as product, output.open("xb") as target:
            shutil.copyfileobj(product, target)
    print(f"Wrote {output}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for name, help_text in (
        ("decode", "read .ms14 and write XML"),
        ("encode", "validate XML and write .ms14"),
        ("validate", "check a decoded project's drawing and references"),
    ):
        command = commands.add_parser(name, help=help_text)
        command.add_argument("input", type=Path)
        if name != "validate":
            command.add_argument("output", type=Path, help="new file in an existing directory")
    args = parser.parse_args()
    try:
        if args.action == "validate":
            validate(args.input)
        else:
            convert(args.action, args.input, args.output)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"ms14: {exc}\n")


if __name__ == "__main__":
    main()
