"""Unit tests for scripts/fusion_import.py: a robot exported from Fusion (docs/FUSION.md)
becomes a robot configuration with its shape, sensors and electronic components. A synthetic
export is built here, Z up or Y up, so no Fusion is needed."""

import io
import json
import math
import os
import shutil
import sys
import tempfile
import unittest
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import components  # noqa: E402
import fusion_import  # noqa: E402
import robots  # noqa: E402
from fusion_import import FusionError  # noqa: E402


def box(cx, cy, cz, sx, sy, sz):
    """(vertices, triangles) of an axis-aligned box."""
    v = [(cx + dx * sx / 2, cy + dy * sy / 2, cz + dz * sz / 2) for dx in (-1, 1) for dy in (-1, 1) for dz in (-1, 1)]
    quads = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    return v, [t for a, b, c, d in quads for t in ((a, b, c), (a, c, d))]


def prism(r, z0, z1, sides=12):
    v = [(r * math.cos(2 * math.pi * i / sides), r * math.sin(2 * math.pi * i / sides), z)
         for z in (z0, z1) for i in range(sides)]
    t = [(i, (i + 1) % sides, sides + (i + 1) % sides) for i in range(sides)]
    t += [(i, sides + (i + 1) % sides, sides + i) for i in range(sides)]
    t += [(0, i + 1, i) for i in range(1, sides - 1)] + [(sides, sides + i, sides + i + 1) for i in range(1, sides - 1)]
    return v, t


def robot_parts(front_deg=90.0):
    """[(path, codes, descriptions, colour, mass, (vertices, triangles))] of a robot with Z up,
    centred at (0.3, -0.2), its kicker at front_deg from +X."""
    ox, oy = 0.3, -0.2
    f = math.radians(front_deg)

    def at(deg, r):  # a point `deg` degrees counter-clockwise from the front
        a = f + math.radians(deg)
        return ox + r * math.cos(a), oy + r * math.sin(a)

    parts = []
    body = prism(0.1, 0.008, 0.14)
    parts.append((["Robot:1", "Scocca:1"], ["", ""], ["", ""], [0.2, 0.2, 0.25], 0.8,
                  ([(x + ox, y + oy, z) for x, y, z in body[0]], body[1])))
    for i, deg in enumerate((45, 135, 225, 315)):
        x, y = at(deg, 0.085)
        # The wheel: 2 cm wide along its axle, which points away from the centre.
        a = f + math.radians(deg)
        v, t = box(0, 0, 0.025, 0.02, 0.05, 0.05)
        v = [(x + px * math.cos(a) - py * math.sin(a), y + px * math.sin(a) + py * math.cos(a), pz) for px, py, pz in v]
        parts.append((["Robot:1", "Ruota %d:1" % (i + 1), "Rullo:1"], ["", "", ""], ["", "", ""], [0.1, 0.1, 0.1],
                      0.04, (v, t)))
    for i in range(8):
        x, y = at(45 * i, 0.09)
        parts.append((["Robot:1", "TSSP58038:%d" % (i + 1)], ["", ""], ["", ""], [0.0, 0.0, 0.0], 0.001,
                      box(x, y, 0.03, 0.005, 0.005, 0.006)))
    x, y = at(0, 0.07)
    parts.append((["Robot:1", "Kicker:1"], ["", "SOL-12"], ["", "icaro tipo=solenoide forza=95 corsa=0.03"],
                  [0.7, 0.7, 0.7], 0.12, box(x, y, 0.03, 0.03, 0.03, 0.03)))
    parts.append((["Robot:1", "Scheda driver:1"], ["", "DRV8833"], ["", ""], [0.1, 0.5, 0.1], 0.01,
                  box(ox, oy, 0.06, 0.03, 0.02, 0.005)))
    return parts


def export_zip(parts, up="z", total_mass=1.0):
    """Bytes of a .icaro.zip (format 1) of `parts`, with Z up or Y up."""
    def conv(p):  # Z up -> Fusion Y up: (x, y, z) -> (x, z, -y)
        return (p[0], p[2], -p[1]) if up == "y" else p
    out = io.BytesIO()
    entries = []
    with zipfile.ZipFile(out, "w") as z:
        for k, (path, codes, descs, colour, mass, (verts, tris)) in enumerate(parts):
            vs = [conv(p) for p in verts]
            text = "".join("v %.6f %.6f %.6f\n" % p for p in vs) + "".join("f %d %d %d\n" % (a + 1, b + 1, c + 1)
                                                                          for a, b, c in tris)
            z.writestr("mesh/%d.obj" % k, text)
            lo = [min(p[i] for p in vs) for i in range(3)]
            hi = [max(p[i] for p in vs) for i in range(3)]
            entries.append({"corpo": "Body1", "percorso": path, "codici": codes, "descrizioni": descs,
                            "mesh": "mesh/%d.obj" % k, "colore": colour, "massa": mass,
                            "baricentro": [(a + b) / 2 for a, b in zip(lo, hi)], "min": lo, "max": hi,
                            "triangoli": len(tris)})
        doc = {"formato": 1, "generatore": "test", "documento": "Prova", "alto": None, "massa": total_mass,
               "baricentro": list(conv((0.3, -0.2, 0.04))), "parti": entries}
        z.writestr("robot.json", json.dumps(doc))
    return out.getvalue()


class FusionImportTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.robots = os.path.join(self.tmp, "robots")
        self.components = os.path.join(self.tmp, "componenti")
        shutil.copytree(os.path.join(ROOT, "componenti"), self.components)

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def analyze(self, data, name="r.icaro.zip", **options):
        return fusion_import.analyze(fusion_import.read_export(data, name), options, self.components)

    def check_robot(self, r):
        roles = sorted(g["ruolo"] for g in r["gruppi"])
        self.assertEqual(roles.count("ruota"), 4)
        self.assertEqual(roles.count("ir"), 8)
        f = r["campi"]
        self.assertEqual(f["wheelAngles"], [45, 135, 225, 315])
        self.assertAlmostEqual(f["wheelDistance"], 0.085, places=3)
        self.assertAlmostEqual(f["wheelRadius"], 0.025, places=3)
        self.assertAlmostEqual(f["wheelWidth"], 0.02, places=3)
        self.assertEqual(f["irSensorAngles"], [0, 45, 90, 135, 180, 225, 270, 315])
        self.assertAlmostEqual(f["irRingRadius"], 0.09, places=3)
        self.assertAlmostEqual(f["irRingHeight"], 0.03, places=3)
        self.assertAlmostEqual(f["bodyHeight"], 0.14, places=3)
        self.assertAlmostEqual(f["groundClearance"], 0.008, places=3)
        self.assertAlmostEqual(f["bodyRadius"], 0.1, places=3)
        self.assertAlmostEqual(f["mass"], 1.0)
        self.assertAlmostEqual(f["centerOfMassHeight"], 0.04, places=3)
        self.assertAlmostEqual(f["wheelMass"], 0.04)
        self.assertEqual(r["componenti"]["driver_motori"], "drv8833")
        self.assertEqual(r["componenti"]["kicker"], "sol12")
        self.assertEqual([c["id"] for c in r["nuovi_componenti"]], ["sol12"])

    def test_z_up_kicker_is_the_front(self):
        r = self.analyze(export_zip(robot_parts(front_deg=90)))
        self.assertEqual(r["alto"], "z")
        self.check_robot(r)
        # The rollers inside a wheel belong to the wheel, not to a dribbler.
        self.assertNotIn("dribbler", [g["ruolo"] for g in r["gruppi"]])
        json.dumps(fusion_import.public(r))  # the app sends it as JSON

    def test_y_up_found_from_the_wheels(self):
        r = self.analyze(export_zip(robot_parts(front_deg=-30), up="y"))
        self.assertEqual(r["alto"], "y")
        self.check_robot(r)

    def test_turn_and_role_override(self):
        r = self.analyze(export_zip(robot_parts()), rotazione=90)
        self.assertEqual(r["campi"]["wheelAngles"], [45, 135, 225, 315])
        self.assertEqual(r["campi"]["irSensorAngles"][0], 0)
        ir = [g["indice"] for g in r["gruppi"] if g["ruolo"] == "ir"]
        r = self.analyze(export_zip(robot_parts()), ruoli={str(ir[0]): "ignora", str(ir[1]): "ignora"})
        self.assertEqual(len(r["campi"]["irSensorAngles"]), 6)
        # Six IR sensors: the default wiring keeps the pins of the first six.
        self.assertIn("ir 0-5 = 24 25 26 27 28 29", r["campi"]["wiring"])
        self.assertFalse([g for g in r["gruppi"] if g["indice"] == ir[0]][0]["automatico"])
        with self.assertRaises(FusionError):
            self.analyze(export_zip(robot_parts()), ruoli={"999": "ir"})
        with self.assertRaises(FusionError):
            self.analyze(export_zip(robot_parts()), rotazione=45)

    def test_import_writes_robot_shape_and_components(self):
        out = fusion_import.import_robot(export_zip(robot_parts()), "r.icaro.zip", "da_fusion", {},
                                         self.robots, self.components)
        self.assertEqual(out["nuovi_componenti"], ["sol12"])
        self.assertEqual(components.load("sol12", self.components)["parametri"], {"forza": 95, "corsa": 0.03})
        with open(os.path.join(self.robots, "da_fusion.json"), encoding="utf-8") as f:
            config = json.load(f)
        self.assertEqual(config["componenti"], {"driver_motori": "drv8833", "kicker": "sol12"})
        # One mesh per colour, wheels left out (the PROTO draws them).
        self.assertEqual(len(config["bodyMeshes"]), 4)
        self.assertEqual(config["bodyMeshes"][0], "../robots/da_fusion/mesh_0.obj")
        for path in config["bodyMeshes"]:
            self.assertTrue(robots.MESH_PATH.match(path))
            self.assertTrue(os.path.isfile(os.path.join(self.robots, path[len("../robots/"):])))
        self.assertEqual(len(config["bodyMeshColors"]), 4)
        # It loads as any configuration and goes into a world.
        saved = robots.COMPONENTS[0]
        robots.COMPONENTS[0] = self.components
        try:
            fields = robots.proto_fields()
            loaded = robots.load_config("da_fusion", fields, self.robots)
            world = robots.set_fields("DEF Y1 IcaroRobot {\n}\n", loaded, fields)
            self.assertIn('bodyMeshes ["../robots/da_fusion/mesh_0.obj"', world)
            robots.delete_config("da_fusion", self.robots)
            self.assertFalse(os.path.exists(os.path.join(self.robots, "da_fusion")))
        finally:
            robots.COMPONENTS[0] = saved

    def test_plain_obj_and_stl(self):
        v, t = box(0, 0, 60, 200, 200, 120)  # millimetres
        text = "o Scocca\n" + "".join("v %g %g %g\n" % p for p in v) + "".join("f %d %d %d\n" % (a + 1, b + 1, c + 1)
                                                                              for a, b, c in t)
        r = self.analyze(text.encode("utf-8"), "robot.obj")
        self.assertAlmostEqual(r["campi"]["bodyHeight"], 0.12, places=4)
        self.assertAlmostEqual(r["campi"]["bodyRadius"], math.hypot(0.1, 0.1), places=3)
        self.assertNotIn("mass", r["campi"])
        self.assertTrue(any("mm" in w for w in r["avvisi"]))
        stl = "solid robot\n" + "".join("facet normal 0 0 0\nouter loop\n" + "".join(
            "vertex %g %g %g\n" % v[i] for i in tri) + "endloop\nendfacet\n" for tri in t) + "endsolid robot\n"
        r = self.analyze(stl.encode("utf-8"), "robot.stl")
        self.assertAlmostEqual(r["campi"]["bodyHeight"], 0.12, places=4)

    def test_bad_files(self):
        for data, name in ((b"", "a.icaro.zip"), (b"PK not a zip", "a.icaro.zip"), (b"f 1 2 3\n", "a.obj")):
            with self.assertRaises(FusionError):
                fusion_import.read_export(data, name)
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as z:
            z.writestr("robot.json", json.dumps({"formato": 2, "parti": []}))
        with self.assertRaises(FusionError):
            fusion_import.read_export(out.getvalue(), "a.icaro.zip")
        with self.assertRaises(FusionError):
            fusion_import.import_robot(export_zip(robot_parts()), "a.icaro.zip", "standard", {}, self.robots,
                                       self.components)

    def test_names(self):
        self.assertEqual(fusion_import.role_of_name("Ruota omni:2"), "ruota")
        self.assertEqual(fusion_import.role_of_name("TSSP58038:3"), "ir")
        self.assertEqual(fusion_import.role_of_name("HC-SR04 davanti"), "ultrasuoni")
        self.assertEqual(fusion_import.role_of_name("OpenMV H7"), "camera")
        self.assertEqual(fusion_import.role_of_name("Bus dati"), None)
        self.assertEqual(fusion_import.parse_directive("icaro tipo=motore coppia_stallo=0.3 nome=\"JGB37\""),
                         {"tipo": "motore", "coppia_stallo": 0.3, "nome": "JGB37"})
        self.assertIsNone(fusion_import.parse_directive("Solenoide 12 V"))

    def test_shape_in_proto(self):
        """The PROTO draws bodyMeshes instead of the prism and has the centre of mass fields."""
        fields = {f["name"]: f for f in robots.proto_fields()}
        for name in ("bodyMeshes", "bodyMeshColors", "centerOfMassX", "centerOfMassY"):
            self.assertIn(name, robots.configurable(list(fields.values())))
        self.assertEqual(robots.mesh_problems(["../robots/a/mesh_0.obj"], {}, []), [])
        self.assertTrue(robots.mesh_problems(["/etc/passwd"], {}, []))
        self.assertTrue(robots.mesh_problems(["../robots/a/../../x.obj"], {}, []))


if __name__ == "__main__":
    unittest.main()
