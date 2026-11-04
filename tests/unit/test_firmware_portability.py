"""The robot code must build for the microcontroller (CLAUDE.md, docs/SPEC.md §5):
sketches/, icaro_hal.h, icaro_common and the Arduino shim never include Webots.
`make unit` also builds every sketch without Webots on the include path."""

import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
WEBOTS_INCLUDE = re.compile(r'^\s*#\s*include\s*[<"](webots/|.*hal_webots\.h)', re.MULTILINE)
SOURCE = (".ino", ".h", ".hpp", ".c", ".cpp")


def firmware_files():
    files = [os.path.join(ROOT, "libraries", "icaro_hal", "icaro_hal.h"),
             os.path.join(ROOT, "libraries", "arduino_sim", "Arduino.h")]
    for top in ("sketches", os.path.join("libraries", "icaro_common")):
        for folder, _, names in os.walk(os.path.join(ROOT, top)):
            files += [os.path.join(folder, n) for n in names if n.endswith(SOURCE)]
    return files


def webots_includes(text):
    return WEBOTS_INCLUDE.findall(text)


class FirmwarePortabilityTest(unittest.TestCase):
    def test_no_webots_headers(self):
        files = firmware_files()
        self.assertTrue(any(f.endswith(".ino") for f in files), "no sketch found")
        for path in files:
            with open(path, encoding="utf-8") as f:
                found = webots_includes(f.read())
            self.assertEqual(found, [], "%s includes Webots" % os.path.relpath(path, ROOT))

    def test_detector(self):
        self.assertTrue(webots_includes("#include <webots/Robot.hpp>\n"))
        self.assertTrue(webots_includes('  #include "icaro_hal/hal_webots.h"\n'))
        self.assertFalse(webots_includes("#include <icaro_hal.h>\n// webots/ in a comment is fine\n"))


if __name__ == "__main__":
    unittest.main()
