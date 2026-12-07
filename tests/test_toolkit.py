"""Offline regression tests without course projects or NI component data."""

from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import relayout


# Enough structure for codec and validator smoke tests. This is not a Multisim
# simulation sample and contains no model or library data.
FIXTURE = b'''<?xml version="1.0"?>
<CIITDiagram>
  <Components><CODComposite><Objects/><ReferencedComponents/></CODComposite></Components>
  <Elements/>
</CIITDiagram>
'''


class ToolkitTests(unittest.TestCase):
    def cli(self, program, *args):
        return subprocess.run([sys.executable, str(ROOT / program), *map(str, args)],
                              capture_output=True, text=True)

    def test_explicit_layout_output_does_not_overwrite(self):
        with TemporaryDirectory() as tmp:
            source = Path(tmp) / "original.xml"
            target = Path(tmp) / "new.xml"
            source.write_bytes(FIXTURE)
            args = ("--layout", ROOT / "examples/layout_tables.py", "--input", source,
                    "--output", target)
            done = self.cli("tools/relayout.py", *args)
            self.assertEqual(done.returncode, 0, done.stderr)
            result = target.read_bytes()
            again = self.cli("tools/relayout.py", *args)
            self.assertNotEqual(again.returncode, 0)
            self.assertEqual(target.read_bytes(), result)
            self.assertEqual(source.read_bytes(), FIXTURE)

    def test_repeated_trunk_yields_one_four_way_junction(self):
        terminals = {xy: (str(i), str(i)) for i, xy in enumerate(
            ((0, 9), (36, 9), (9, 0), (9, 18)))}
        paths = relayout.routes("SIG", [[(0, 9), (36, 9)], [(9, 0), (9, 9), (27, 9)],
                                       [(9, 18), (9, 9)]], terminals, reuse_trunks=True)
        self.assertEqual(len(paths), 4)
        self.assertTrue(all((9, 9) in (path[0], path[-1]) for path in paths))

    def test_codec_roundtrip_and_output_protection(self):
        with TemporaryDirectory() as tmp:
            source = Path(tmp) / "original drawing.xml"
            project = Path(tmp) / "round trip.ms14"
            decoded = Path(tmp) / "decoded.xml"
            source.write_bytes(FIXTURE)
            done = self.cli("ms14.py", "encode", source, project)
            self.assertEqual(done.returncode, 0, done.stderr)
            again = self.cli("ms14.py", "encode", source, project)
            self.assertNotEqual(again.returncode, 0)
            done = self.cli("ms14.py", "decode", project, decoded)
            self.assertEqual(done.returncode, 0, done.stderr)
            done = self.cli("ms14.py", "validate", decoded)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(source.read_bytes(), FIXTURE)


if __name__ == "__main__":
    unittest.main()
