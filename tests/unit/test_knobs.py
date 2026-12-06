"""docs/KNOBS.md must list every [knob] of the sources (scripts/knobs.py) and be up to date."""

import os
import re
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

    def test_hall_defaults_match_the_camera(self):
        """The omni camera reads RCJHall from the world file: its defaults (sim_models/hall.h)
        are those of the PROTO."""
        with open(os.path.join(ROOT, "protos", "RCJHall.proto"), encoding="utf-8") as f:
            proto = dict(re.findall(r"^\s*field\s+SFFloat\s+(\w+)\s+([-\d.]+)", f.read(), re.M))
        with open(os.path.join(ROOT, "libraries", "sim_models", "hall.h"), encoding="utf-8") as f:
            header = dict(re.findall(r"constexpr double kHall(\w+) = ([-\d.]+);", f.read()))
        self.assertEqual(float(proto["flicker"]), float(header["Flicker"]))
        self.assertEqual(float(proto["mainsHz"]), float(header["MainsHz"]))

    def test_sections_exist_in_taratura(self):
        """The last column of docs/KNOBS.md names a section of docs/TARATURA.md."""
        with open(os.path.join(ROOT, "docs", "TARATURA.md"), encoding="utf-8") as f:
            headings = set(re.findall(r"^## (.+?)\s*$", f.read(), re.M))
        used = {title for _, title in knobs.SECTIONS} | {"Misure del robot"}
        used |= {fixed[0] for _, _, *fixed in knobs.SOURCES if fixed}
        self.assertEqual(used - headings, set(), "sections missing in docs/TARATURA.md")

    def test_cpp_knobs(self):
        found = dict((name, default) for name, default, _ in knobs.read_knobs("libraries/arduino_sim/boards.h"))
        self.assertEqual(found["imxrt1062::analogReadNs"], "5000")
        self.assertTrue(all(name.startswith("imxrt1062::") for name in found))
        found = dict((name, default) for name, default, _ in knobs.read_knobs("libraries/arduino_sim/wired_robot.h"))
        self.assertEqual(found["kSonarEchoDelayUs"], "450")
        m = knobs.CPP_CONSTEXPR.match("constexpr double kX = 1.5e-3;   // [knob] a note.")
        self.assertEqual(m.groups(), ("kX", "1.5e-3", "a note."))
        self.assertEqual(knobs.section("kSonarEchoDelayUs"), "Ultrasuoni")

    def test_parsers(self):
        self.assertEqual(knobs.PROTO_FIELD.match('  field SFFloat  irRange  3.0  # [knob] m: range.').groups(),
                         ("irRange", "3.0", "m: range."))
        self.assertEqual(knobs.PROTO_FIELD.match('  field MFFloat  a  [0 90]  # [knob]').group(2), "[0 90]")
        self.assertEqual(knobs.section("ballRollingFriction"), "Palla")
        self.assertEqual(knobs.section("ballDribblerFriction"), "Dribbler")
        self.assertEqual(knobs.section("motorStallTorque"), "Trazione")


if __name__ == "__main__":
    unittest.main()
