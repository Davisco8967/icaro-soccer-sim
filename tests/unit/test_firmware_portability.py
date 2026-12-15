"""The robot code must build for the microcontroller (CLAUDE.md, docs/SPEC.md §5):
sketches/, icaro_hal.h, icaro_common and the simulated Arduino core never include Webots.
The virtual Teensy (docs/TEENSY_VIRTUALE.md §3.2) reaches the robot only through RobotIo
and libraries/icaro_hal/hal_sim.h, so every file of libraries/arduino_sim/ is checked too.
`make unit` also builds every sketch and the core without Webots on the include path."""

import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
WEBOTS_INCLUDE = re.compile(r'^\s*#\s*include\s*[<"](webots/|.*hal_webots\.h)', re.MULTILINE)
SOURCE = (".ino", ".h", ".hpp", ".c", ".cpp")


def firmware_files():
    files = [os.path.join(ROOT, "libraries", "icaro_hal", "icaro_hal.h"),
             os.path.join(ROOT, "libraries", "icaro_hal", "hal_sim.h"),
             os.path.join(ROOT, "libraries", "sim_models", "pin_wiring.h")]
    for top in ("sketches", os.path.join("libraries", "icaro_common"), os.path.join("libraries", "arduino_sim")):
        for folder, _, names in os.walk(os.path.join(ROOT, top)):
            files += [os.path.join(folder, n) for n in names if n.endswith(SOURCE)]
    return files


def webots_includes(text):
    return WEBOTS_INCLUDE.findall(text)


class FirmwarePortabilityTest(unittest.TestCase):
    def test_no_webots_headers(self):
        files = firmware_files()
        self.assertTrue(any(f.replace(os.sep, "/").endswith("/src/main.cpp") for f in files), "no sketch found")
        for path in files:
            with open(path, encoding="utf-8") as f:
                found = webots_includes(f.read())
            self.assertEqual(found, [], "%s includes Webots" % os.path.relpath(path, ROOT))

    def test_the_whole_core_is_checked(self):
        names = {os.path.relpath(f, ROOT).replace(os.sep, "/") for f in firmware_files()}
        for must in ("libraries/arduino_sim/Arduino.h", "libraries/arduino_sim/pins.cpp",
                     "libraries/arduino_sim/wired_robot.cpp", "libraries/arduino_sim/hal_robot_io.h",
                     "libraries/arduino_sim/arduino_main.cpp", "libraries/icaro_hal/hal_sim.h"):
            self.assertIn(must, names)

    def test_detector(self):
        self.assertTrue(webots_includes("#include <webots/Robot.hpp>\n"))
        self.assertTrue(webots_includes('  #include "icaro_hal/hal_webots.h"\n'))
        self.assertFalse(webots_includes("#include <icaro_hal.h>\n// webots/ in a comment is fine\n"))


if __name__ == "__main__":
    unittest.main()
