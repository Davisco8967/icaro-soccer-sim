"""docs/KNOBS.md must list every [knob] of the sources (scripts/knobs.py) and be up to date."""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import knobs  # noqa: E402


class KnobsTest(unittest.TestCase):
    def test_document_is_up_to_date(self):
        with open(knobs.OUTPUT, encoding="utf-8") as f:
            self.assertEqual(f.read(), knobs.render(), "run: python3 scripts/knobs.py")

    def test_every_marked_line_is_collected(self):
        for path, *_ in knobs.SOURCES:
            with open(os.path.join(ROOT, path), encoding="utf-8") as f:
                marked = [line for line in f if "[knob]" in line]
            self.assertEqual(len(knobs.read_knobs(path)), len(marked), path)

    def test_parsers(self):
        self.assertEqual(knobs.PROTO_FIELD.match('  field SFFloat  irRange  3.0  # [knob] m: range.').groups(),
                         ("irRange", "3.0", "m: range."))
        self.assertEqual(knobs.PROTO_FIELD.match('  field MFFloat  a  [0 90]  # [knob]').group(2), "[0 90]")
        self.assertEqual(knobs.section("ballRollingFriction"), "Palla")
        self.assertEqual(knobs.section("ballDribblerFriction"), "Dribbler")
        self.assertEqual(knobs.section("motorStallTorque"), "Trazione")


if __name__ == "__main__":
    unittest.main()
