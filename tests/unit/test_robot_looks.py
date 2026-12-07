"""Looks of IcaroRobot.proto (docs/ROADMAP.md fase 21), no Webots needed.

- The number textures are what scripts/gen_robot_textures.py renders.
- The direct children of the Robot node stay few: each ray of a line sensor tests every one
  of them that has a Shape inside (WbNodeUtilities::findIntersectingShape in Webots R2025a),
  64 rays every 4 ms in a match. Devices without a Shape sit in Pose nodes, the parts on the
  top plate in one Pose, and the body is two meshes instead of 12 boxes. Moving one of them
  back makes the simulation slower without any other sign: this test catches it.
"""

import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import gen_robot_textures as tex  # noqa: E402
import pngio  # noqa: E402

PROTO = os.path.join(ROOT, "protos", "IcaroRobot.proto")

# Nodes that may be direct children of the Robot: the visible parts and what has to stay
# there (joints, optional cameras), never a sensor or radio on its own.
ALLOWED = {"Shape", "Pose", "Group", "SliderJoint", "HingeJoint", "Camera", "Solid", "RangeFinder"}
NO_SHAPE = {"DistanceSensor", "Receiver", "Emitter", "InertialUnit", "Gyro", "Accelerometer", "LED",
            "TouchSensor", "Compass", "GPS"}


def robot_children():
    """Node names written directly in the children of the Robot node of the PROTO (their
    indentation is 6 spaces), with their line numbers."""
    with open(PROTO, encoding="utf-8") as f:
        lines = f.read().split("\n")
    start = lines.index("  Robot {")
    first = lines.index("    children [", start)
    end = lines.index("    ]", first)
    found = []
    for n, line in enumerate(lines[first + 1:end], first + 2):
        m = re.match(r"^      (?:DEF \S+ )?([A-Z][A-Za-z]*) \{", line)
        if m:
            found.append((m.group(1), n))
    return found


class NumberTextureTest(unittest.TestCase):
    def test_committed_pngs_match_generator(self):
        for number in (1, 2):
            width, height, rows = pngio.read_rgb(tex.png_path(number))
            self.assertEqual((width, height), (tex.SIZE, tex.SIZE))
            self.assertEqual(rows, tex.render(number),
                             "robot_number_%d.png is stale: run python3 scripts/gen_robot_textures.py" % number)

    def test_digit_in_the_middle_paper_around(self):
        for number in (1, 2):
            _, _, rows = pngio.read_rgb(tex.png_path(number))
            dark = [(i, j) for j, row in enumerate(rows) for i in range(tex.SIZE) if row[3 * i] < 128]
            self.assertTrue(dark)
            # The disc of the PROTO shows the circle inscribed in the texture: the digit fits in it.
            for i, j in dark:
                self.assertLess(((i + 0.5) / tex.SIZE - 0.5) ** 2 + ((j + 0.5) / tex.SIZE - 0.5) ** 2, 0.45 ** 2)
            self.assertEqual(rows[0][:3], bytes((tex.PAPER,) * 3))

    def test_proto_uses_both(self):
        with open(PROTO, encoding="utf-8") as f:
            text = f.read()
        self.assertIn("'textures/robot_number_' + (fields.robotNumber.value === 2 ? 2 : 1) + '.png'", text)


class RobotChildrenTest(unittest.TestCase):
    def test_only_few_kinds_of_direct_children(self):
        children = robot_children()
        self.assertTrue(children)
        for name, line in children:
            self.assertNotIn(name, NO_SHAPE, "IcaroRobot.proto:%d: put %s in the Pose of the devices" % (line, name))
            self.assertIn(name, ALLOWED, "IcaroRobot.proto:%d: %s directly in the Robot" % (line, name))

    def test_body_is_two_meshes(self):
        shapes = [line for name, line in robot_children() if name == "Shape"]
        self.assertEqual(len(shapes), 2)
        with open(PROTO, encoding="utf-8") as f:
            lines = f.read().split("\n")
        for line in shapes:
            self.assertIn("geometry IndexedFaceSet {", "\n".join(lines[line:line + 10]))

    def test_devices_inside_poses(self):
        with open(PROTO, encoding="utf-8") as f:
            text = f.read()
        for name in ('"line %<= i >%"', '"ultrasonic %<= i >%"', '"mouth"', '"ir receiver"', '"imu"',
                     '"led %<= i >%"'):
            self.assertRegex(text, r"\n {12}name " + re.escape(name), name)


if __name__ == "__main__":
    unittest.main()
