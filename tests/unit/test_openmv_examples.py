"""The example scripts in openmv/, run offline (libraries/openmv_sim/runner.py) on a photo of
the simulated omni camera: what each one finds must match where things are on the field.

data/omni_fixture.bmp.gz: the frame of worlds/omni_preview.wbt (default robot) with
controllerArgs ["<out>" "1.2" "-0.35" "0.2" "30" "0.2" "0.45"]: robot at (-0.35, 0.2) facing
30 degrees, ball at (0.2, 0.45), the other robot of the world at (0.3, -0.45). Make it again
the same way when the optics or the image sensor change on purpose."""
import gzip
import json
import math
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RUNNER = os.path.join(ROOT, "libraries", "openmv_sim", "runner.py")
FIXTURE = os.path.join(ROOT, "tests", "unit", "data", "omni_fixture.bmp.gz")
ENV = dict(os.environ, PYTHONHASHSEED="0")

ROBOT = (-0.35, 0.2, 30.0)  # x, y (m), heading (deg)
BALL = (0.2, 0.45)
OTHER = (0.3, -0.45)
GOAL_BACK = 1.149           # m, |x| of the inner back wall of the goals (SPEC §2)


def seen_from_robot(x, y):
    """Angle (deg, robot frame, CCW from the front) and distance (cm) of a field point."""
    dx, dy = x - ROBOT[0], y - ROBOT[1]
    a = math.degrees(math.atan2(dy, dx)) - ROBOT[2]
    return (a + 180) % 360 - 180, math.hypot(dx, dy) * 100


def angle_error(a, b):
    return abs((a - b + 180) % 360 - 180)


class ExamplesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()
        cls.photo = os.path.join(cls.dir, "omni.bmp")
        with gzip.open(FIXTURE, "rb") as src, open(cls.photo, "wb") as dst:
            shutil.copyfileobj(src, dst)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def run_example(self, name, frames=100):
        script = os.path.join(ROOT, "openmv", name, "main.py")
        r = subprocess.run([sys.executable, RUNNER, "--offline", self.photo, "--script", script,
                            "--frames", str(frames)], capture_output=True, text=True, timeout=120, env=ENV)
        lines = [json.loads(line) for line in r.stdout.splitlines() if line.strip()]
        errors = [m["text"] for m in lines if m["kind"] == "error"]
        self.assertEqual(errors, [], name)
        self.assertEqual(r.returncode, 0, r.stderr)
        return lines

    def last_packet(self, lines):
        """The last icaro_base packet on the UART: {target: (seen, angle, distance cm)}."""
        data = b"".join(bytes.fromhex(m["hex"]) for m in lines if m["kind"] == "uart")
        start = data.rfind(b"\xa5\x5a", 0, len(data) - 20)
        p = data[start:start + 21]
        self.assertEqual(len(p), 21)
        self.assertEqual(sum(p[2:20]) & 255, p[20], "checksum")
        seq, flags, *v = struct.unpack("<BBhHhHhHhH", p[2:20])
        names = ("ball", "yellow", "blue", "obstacle")
        return {n: (bool(flags >> i & 1), v[2 * i] / 10, v[2 * i + 1] / 10) for i, n in enumerate(names)}

    def check_packet(self, got, goal_distances):
        for name, (x, y), angle_tol, dist_tol in (("ball", BALL, 3, 0.1),
                                                   ("yellow", (-GOAL_BACK, 0), 5, None),
                                                   ("blue", (GOAL_BACK, 0), 5, None),
                                                   ("obstacle", OTHER, 8, None)):
            seen, angle, dist = got[name]
            true_angle, true_dist = seen_from_robot(x, y)
            self.assertTrue(seen, name)
            self.assertLess(angle_error(angle, true_angle), angle_tol, "%s at %.1f, true %.1f" % (name, angle, true_angle))
            if dist_tol:
                self.assertLess(abs(dist - true_dist), dist_tol * true_dist, "%s %.0f cm, true %.0f" % (name, dist, true_dist))
            if goal_distances and name in ("yellow", "blue"):  # the foot of the back wall
                self.assertLess(abs(dist - true_dist), 0.15 * true_dist, "%s %.0f cm, true %.0f" % (name, dist, true_dist))

    def test_icaro_base(self):
        lines = self.run_example("icaro_base")
        self.assertIn("icaro_base: packets on UART(3) at 115200", [m["text"] for m in lines if m["kind"] == "print"])
        self.check_packet(self.last_packet(lines), goal_distances=False)

    def test_polare_same_packet(self):
        self.check_packet(self.last_packet(self.run_example("polare")), goal_distances=True)

    def test_linee_posizione(self):
        lines = self.run_example("linee_posizione")
        text = "".join(bytes.fromhex(m["hex"]).decode("ascii") for m in lines if m["kind"] == "uart")
        last = text.strip().split("\n")[-1].split()
        self.assertEqual(last[0], "P")
        x, y, heading, line_angle, line_cm = map(int, last[1:])
        self.assertLess(math.hypot(x - ROBOT[0] * 100, y - ROBOT[1] * 100), 10, "position %d, %d cm" % (x, y))
        self.assertLess(angle_error(heading, ROBOT[2]), 5, "heading %d" % heading)
        # Nearest line: the penalty area behind (outer edge at x = -82.5 cm, 2 cm wide).
        self.assertLess(angle_error(line_angle, 180 - ROBOT[2]), 16, "line at %d deg" % line_angle)
        self.assertLess(abs(line_cm - (82.5 - 1 + ROBOT[0] * 100)), 8, "line %d cm away" % line_cm)

    def test_minimo(self):
        lines = self.run_example("minimo", frames=170)
        prints = [m["text"] for m in lines if m["kind"] == "print"]
        self.assertTrue(prints and prints[-1].startswith("ball "), prints)
        angle = float(prints[-1].split()[1])
        self.assertLess(angle_error(angle, seen_from_robot(*BALL)[0]), 3, prints[-1])

    def test_taratura_distanze(self):
        lines = self.run_example("taratura_distanze", frames=140)
        prints = [m["text"] for m in lines if m["kind"] == "print"]
        self.assertTrue(prints and prints[-1].startswith("ball: radius "), prints)
        radius = float(prints[-1].split()[2])
        self.assertTrue(70 < radius < 82, prints[-1])  # 60 cm away: 74-78 px in icaro_base's TABLE


if __name__ == "__main__":
    unittest.main()
