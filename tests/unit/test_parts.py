"""Unit tests for scripts/parts.py (docs/ROADMAP.md fase 37): mass, centre of mass and inertia from
the parts list, against sums done by hand, and the list inside a robot configuration."""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import design  # noqa: E402
import parts  # noqa: E402
import robots  # noqa: E402

FIELDS = robots.proto_fields()
DEFAULTS = {f["name"]: f["default"] for f in FIELDS}
MOVING = sum(n * kg for _, n, kg in parts.moving(DEFAULTS))
CUBE = parts.POINT_SIZE ** 2 / 6  # inertia of a kilogram of the default cube


def part(mass=0.1, **more):
    return dict({"nome": "x", "massa": mass}, **more)


class SumTest(unittest.TestCase):
    def test_two_parts(self):
        f = parts.fields_of([part(0.3, x=0.02, z=0.01), part(0.1, x=-0.02, z=0.05)], DEFAULTS)
        self.assertAlmostEqual(f["mass"], 0.4 + MOVING)
        self.assertAlmostEqual(f["centerOfMassX"], 0.01)
        self.assertAlmostEqual(f["centerOfMassHeight"], 0.02)
        ixx, iyy, izz, ixy, ixz, iyz = f["bodyInertia"]
        # From the centre: 1 cm and 3 cm along x, 1 cm and 3 cm along z.
        square = 0.3 * 0.01 ** 2 + 0.1 * 0.03 ** 2
        self.assertAlmostEqual(ixx, 0.4 * CUBE + square)
        self.assertAlmostEqual(iyy, 0.4 * CUBE + 2 * square)
        self.assertAlmostEqual(izz, 0.4 * CUBE + square)
        self.assertAlmostEqual(ixz, square)  # opposite signs of x and z
        self.assertEqual((ixy, iyz), (0, 0))

    def test_a_box_and_its_quantity(self):
        f = parts.fields_of([part(0.1, quantita=3, dimensioni=[0.1, 0.05, 0.02])], DEFAULTS)
        self.assertAlmostEqual(f["bodyInertia"][2], 0.3 * (0.1 ** 2 + 0.05 ** 2) / 12)
        self.assertAlmostEqual(f["mass"], 0.3 + MOVING)

    def test_one_for_each_wheel(self):
        for angles in ([45, 135, 225, 315], [60, 180, 300]):
            f = parts.fields_of([part(0.082, x=0.05, ruote=True, dimensioni=[0.06, 0.028, 0.028])],
                                dict(DEFAULTS, wheelAngles=angles))
            n = len(angles)
            self.assertAlmostEqual(f["centerOfMassX"], 0)
            self.assertAlmostEqual(f["centerOfMassY"], 0)
            self.assertAlmostEqual(f["bodyInertia"][2], n * 0.082 * (0.05 ** 2 + (0.06 ** 2 + 0.028 ** 2) / 12))
            self.assertAlmostEqual(f["bodyInertia"][0], f["bodyInertia"][1])  # the same in every direction
            self.assertAlmostEqual(f["bodyInertia"][3], 0)

    def test_empty_and_wrong_lists(self):
        self.assertEqual(parts.fields_of([], DEFAULTS), {})
        self.assertEqual(parts.fields_of([part(quantita=0)], DEFAULTS), {})
        for wrong in (3, [3], [{}], [part(nome="")], [part("1")], [part(-1)], [part(float("nan"))], [part(x=1)],
                      [part(dimensioni=[1, 1])], [part(quantita=1.5)], [part(ruote=1)], [part(link="javascript:x")],
                      [part(peso=1)], [part()] * 201):
            with self.assertRaises(parts.PartsError, msg=repr(wrong)[:80]):
                parts.check(wrong)

    def test_summary(self):
        s = parts.summary([part(0.1, costo=10, quantita=2), part(0.05, costo=20, ruote=True)], DEFAULTS)
        self.assertAlmostEqual(s["corpo"], 0.4)
        self.assertAlmostEqual(s["costo"], 100)
        self.assertEqual(s["da_soli"][0], {"nome": "Ruote", "quantita": 4, "massa": DEFAULTS["wheelMass"]})


class RobotTest(unittest.TestCase):
    PARTS = [part(0.5, x=0.01, z=0.03), part(0.3, y=0.02, z=0.06)]

    def test_configuration(self):
        config = robots.check_config({"pezzi": self.PARTS}, FIELDS)
        given = robots.expand(config)
        self.assertNotIn("pezzi", given)
        self.assertAlmostEqual(given["mass"], 0.8 + MOVING)
        self.assertEqual(robots.only_changes(dict(config), FIELDS), config)
        self.assertEqual(robots.check_config({"pezzi": []}, FIELDS), {})
        world = robots.set_fields("IcaroRobot {\n  mass 1\n}", config, FIELDS)
        self.assertIn("bodyInertia [", world.replace("bodyInertia  [", "bodyInertia ["))
        self.assertNotIn("mass 1\n", world)
        self.assertAlmostEqual(design.report(config, FIELDS)["massa"], 0.8 + MOVING)

    def test_refused(self):
        for config, why in (({"pezzi": self.PARTS, "mass": 1.2}, "si calcola da solo"),
                            ({"pezzi": [part(5.0), part(5.0)]}, "fuori dai limiti"),
                            ({"pezzi": [part(0.5, x=0.15)]}, "fuori dal corpo"),
                            ({"bodyInertia": [1, 1, 1]}, "6 numeri"), ({"bodyInertia": [1, 1, 1, 2, 0, 0]}, "6 numeri")):
            with self.assertRaisesRegex(robots.UserError, why):
                robots.check_config(config, FIELDS)


if __name__ == "__main__":
    unittest.main()
