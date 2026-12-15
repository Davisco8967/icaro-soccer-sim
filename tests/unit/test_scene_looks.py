"""Looks of the robot and the hall (docs/ROADMAP.md fase 21), no Webots needed.

- The drawn textures (robot numbers, hall floor) are what scripts/gen_textures.py renders.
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

import gen_textures as tex  # noqa: E402
import pngio  # noqa: E402

PROTO = os.path.join(ROOT, "protos", "IcaroRobot.proto")
FIELD = os.path.join(ROOT, "protos", "RCJInfraredField.proto")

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
                             "robot_number_%d.png is stale: run python3 scripts/gen_textures.py" % number)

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


class HallFloorTest(unittest.TestCase):
    def test_committed_png_matches_generator(self):
        width, height, rows = pngio.read_rgb(tex.floor_path())
        self.assertEqual((width, height), (tex.FLOOR_SIZE, tex.FLOOR_SIZE))
        self.assertEqual(rows, tex.render_floor(), "hall_floor.png is stale: run python3 scripts/gen_textures.py")

    def test_tiles_without_seams(self):
        # The last column and row of pixels match the first ones as the next plank or joint would:
        # no band of a different colour where the texture repeats.
        _, _, rows = pngio.read_rgb(tex.floor_path())
        mean = lambda px: sum(px) / len(px)  # noqa: E731
        for j in range(0, tex.FLOOR_SIZE, 7):
            if j % (tex.FLOOR_SIZE // tex.PLANKS) == 0:
                continue  # joint row
            first, last = rows[j][0:3], rows[j][-3:]
            self.assertLess(abs(mean(first) - mean(last)) / mean(last), 0.35, j)

    def test_field_proto_below_the_carpet(self):
        with open(FIELD, encoding="utf-8") as f:
            text = f.read()
        self.assertIn('"textures/hall_floor.png"', text)
        self.assertIn("field SFBool     hallFloor       TRUE", text)
        # Below the base board (its bottom is at -0.0205 m): the carpet and the board stay on top.
        floor = text[text.index("if (fields.hallFloor.value)"):]
        z = float(re.search(r"translation 0 0 (-[0-9.]+)", floor).group(1))
        self.assertLess(z, -0.0205)
        # No physics: the robots and the ball never touch it.
        self.assertNotIn("boundingObject", floor[:floor.index("%< } >%")])


class RobotChildrenTest(unittest.TestCase):
    def test_only_few_kinds_of_direct_children(self):
        children = robot_children()
        self.assertTrue(children)
        for name, line in children:
            self.assertNotIn(name, NO_SHAPE, "IcaroRobot.proto:%d: put %s in the Pose of the devices" % (line, name))
            self.assertIn(name, ALLOWED, "IcaroRobot.proto:%d: %s directly in the Robot" % (line, name))

    def test_body_is_two_meshes(self):
        shapes = [line for name, line in robot_children() if name == "Shape"]
        with open(PROTO, encoding="utf-8") as f:
            lines = f.read().split("\n")
        # The prism in two meshes, or the shape imported from Fusion (bodyMeshes, docs/FUSION.md).
        prism = [line for line in shapes if "geometry IndexedFaceSet {" in "\n".join(lines[line:line + 10])]
        imported = [line for line in shapes if "geometry Mesh {" in "\n".join(lines[line:line + 10])]
        self.assertEqual(len(prism), 2)
        self.assertEqual(len(imported), 1)
        self.assertEqual(len(shapes), 3)

    def test_devices_inside_poses(self):
        with open(PROTO, encoding="utf-8") as f:
            text = f.read()
        for name in ('"line %<= i >%"', '"ultrasonic %<= i >%"', '"mouth"', '"ir receiver"', '"imu"',
                     '"led %<= i >%"'):
            self.assertRegex(text, r"\n {12}name " + re.escape(name), name)


if __name__ == "__main__":
    unittest.main()
