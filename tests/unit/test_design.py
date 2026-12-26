"""Unit tests for scripts/design.py (the design bench of the Costruttore): sums done by hand and
the runs measured in Webots by the worlds test_electrics and test_drive. No Webots needed."""

import math
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import design  # noqa: E402
import robots  # noqa: E402

FIELDS = robots.proto_fields()
DEFAULTS = {f["name"]: f["default"] for f in FIELDS}


def bot(**changes):
    return design.Robot(dict(DEFAULTS, **changes), design.wheel_grip())


def warnings(config):
    return " | ".join(a["testo"] for a in design.report(config, FIELDS)["avvisi"])


class WebotsTest(unittest.TestCase):
    """The numbers printed by worlds/test_electrics.wbt and test_drive.wbt (SPEC §4.1)."""

    def near(self, value, measured, part):
        self.assertLess(abs(value - measured), part * measured, "%.3f, measured %.3f" % (value, measured))

    def test_sprint(self):
        self.near(bot().move(0, 0.8, seconds=1.2)["x"], 2.122, 0.05)
        weak = bot(batteryResistance=0.2).move(0, 0.8, seconds=1.2)
        self.near(weak["x"], 2.059, 0.05)
        self.near(weak["volts"], 9.93, 0.01)

    def test_brake(self):
        self.near(bot().move(0, -1, speed=2.165, until_still=True)["x"], 0.346, 0.05)

    def test_top_speeds(self):
        three = bot(wheelAngles=[60, 180, 300])
        self.near(bot().top_speed(0) / 2, 1.35, 0.02)  # half duty, no friction: half the speed
        self.near(three.top_speed(0) / 2, 1.10, 0.02)
        self.near(three.top_speed(math.pi / 2) / 2, 0.95, 0.02)
        self.near(bot().top_spin() / 2, 11.2, 0.02)


class ModelTest(unittest.TestCase):
    def test_by_hand(self):
        b = bot(motorFrictionTorque=0.0196)  # a tenth of the stall torque: a tenth less speed
        self.assertAlmostEqual(b.top_spin(), 0.9 * 76.4 * 0.025 / 0.085, places=3)
        self.assertAlmostEqual(b.torque(0, 1, 0, 12)[0], 0.9 * 0.196)
        self.assertAlmostEqual(b.torque(0, 1, 0, 12)[1], 4.9)
        # Square of wheels at 8.5 cm: side at 8.5 cos 45 = 6 cm; centre of mass at 3.5 cm.
        self.assertAlmostEqual(b.tipping_accel(), 9.81 * 0.085 * math.cos(math.pi / 4) / 0.035, places=6)

    def test_line_room(self):
        # Sensors on the ring at 6.5 cm, body 10.85 cm, wall 14 cm past the inner edge of the line.
        room, _ = design.line_room(DEFAULTS)
        self.assertAlmostEqual(room, 0.14 - 0.1085 + 0.065 * math.cos(math.radians(11)), places=3)

    def test_ir_view(self):
        self.assertEqual(design.ir_view(DEFAULTS)["ciechi"], [])
        front = design.ir_view(dict(DEFAULTS, irSensorAngles=[0]))
        self.assertEqual(front["ciechi"], [(90, 270)])
        self.assertEqual(design.ir_view(dict(DEFAULTS, irSensorAngles=[]))["ciechi"], [(0, 359)])

    def test_arcs(self):
        self.assertEqual(design._arcs([True, False, False, True]), [(3, 0)])
        self.assertEqual(design._arcs([False] * 4), [])


class ReportTest(unittest.TestCase):
    def test_every_row_has_a_value(self):
        r = design.report({"batteryCapacity": 1.3}, FIELDS)
        for key, *_ in design.ROWS:
            self.assertTrue(math.isfinite(r[key]), key)
        self.assertAlmostEqual(r["corrente_media"], 7.8)
        self.assertEqual(len(r["rosa"]), 72)

    def test_warnings(self):
        self.assertIn("regolamento ne ammette 1500", warnings({"mass": 1.6}))
        self.assertIn("ruote sporgono", warnings({"wheelDistance": 0.11}))
        self.assertIn("driver taglia", warnings({"motorMaxTorque": 0.1}))
        self.assertIn("ruote slittano", warnings({}))
        self.assertNotIn("ruote slittano", warnings({"motorMaxTorque": 0.05}))
        self.assertIn("batteria scende", warnings({"batteryResistance": 0.2}))
        self.assertIn("si ribalta", warnings({"centerOfMassHeight": 0.14}))
        self.assertIn("non si muove", warnings({"wheelAngles": [0, 0, 180]}))
        self.assertIn("cieco", warnings({"irSensorAngles": [0, 180]}))
        self.assertIn("non vede la palla", warnings({"irSensorAngles": []}))
        self.assertIn("non si accorge", warnings({"lineSensorAngles": []}))

    def test_safe_speed_near_the_line(self):
        r, b = design.report({}, FIELDS), bot()
        x = lambda v: b.move(0, -1, speed=v, until_still=True)["x"]  # noqa: E731
        self.assertLess(x(r["velocita_linea"] - 0.03), r["margine_linea"])
        self.assertGreater(x(r["velocita_linea"] + 0.03), r["margine_linea"])

    def test_impossible_robot(self):
        self.assertIn("mass", design.report({"mass": 50}, FIELDS)["errori"][0])

    def test_odd_robots_give_numbers_not_errors(self):
        for config in ({"motorStallTorque": 0.001}, {"motorMaxTorque": 0.001}, {"motorFrictionTorque": 10},
                       {"motorGains": [0, 0, 0, 0]}, {"motorGains": [1, 0, 1, 0]}, {"batteryResistance": 5},
                       {"centerOfMassX": 0.09}, {"centerOfMassHeight": 0}, {"wheelAngles": [0, 0, 0]},
                       {"wheelAngles": list(range(0, 360, 30)), "mass": 2}, {"batteryVoltage": 1}, {"electronicsCurrent": 20},
                       {"motorNoLoadSpeed": 1000}):
            with self.subTest(config=config):
                r = design.report(config, FIELDS)
                self.assertNotIn("errori", r)
                self.assertTrue(all(math.isfinite(v) for v in r["rosa"]))


if __name__ == "__main__":
    unittest.main()
