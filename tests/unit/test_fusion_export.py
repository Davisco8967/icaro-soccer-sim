"""Unit tests for the Fusion script tools/fusion/ICARO Sim Export: the pure part (OBJ text,
robot.json, names, triangle budget, zip layout of docs/FUSION.md) runs without Fusion."""

import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
FOLDER = os.path.join(ROOT, "tools", "fusion", "ICARO Sim Export")
SCRIPT = os.path.join(FOLDER, "ICARO Sim Export.py")
MANIFEST = os.path.join(FOLDER, "ICARO Sim Export.manifest")


def load_script():
    spec = importlib.util.spec_from_file_location("icaro_sim_export", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ex = load_script()

# A 2 cm cube corner: 4 nodes, 2 triangles (coordinates in cm, as Fusion gives them).
COORDS = [0.0, 0.0, 0.0, 2.0, 0.0, 0.0, 2.0, 2.0, 0.0, 0.0, 2.0, 5.0]
INDICES = [0, 1, 2, 0, 2, 3]


def wheel_part(index=0):
    return ex.part_entry("Body1", ["Robot v3:1", "Ruota:1"], ["", "GM-OMNI-50"], [None, ""], index,
                         [0.1, 0.1, 0.1], 0.035, [6.0, 6.0, 2.5], [5.0, 5.0, 0.0], [7.0, 7.0, 5.0], 812)


class ScriptFiles(unittest.TestCase):
    def test_no_fusion_needed(self):
        self.assertNotIn("adsk", sys.modules)

    def test_manifest(self):
        with open(MANIFEST, encoding="utf-8") as f:
            manifest = json.load(f)
        self.assertEqual(manifest["type"], "script")
        self.assertIn(manifest["autodeskProduct"], ("Fusion", "Fusion360"))
        self.assertEqual(manifest["supportedOS"], "windows|mac")
        self.assertTrue(manifest["editEnabled"])

    def test_entry_point(self):
        self.assertTrue(callable(ex.run))


class Obj(unittest.TestCase):
    def test_vertices_in_metres_and_faces_from_one(self):
        lines = ex.obj_text(COORDS, INDICES).splitlines()
        self.assertEqual(lines, ["v 0 0 0", "v 0.02 0 0", "v 0.02 0.02 0", "v 0 0.02 0.05",
                                 "f 1 2 3", "f 1 3 4"])

    def test_only_v_and_f_lines(self):
        for line in ex.obj_text(COORDS, INDICES).splitlines():
            self.assertIn(line.split()[0], ("v", "f"))
            self.assertEqual(len(line.split()), 4)

    def test_precision_and_sign(self):
        self.assertEqual(ex.number_text(-0.0000001), "0")
        self.assertEqual(ex.number_text(0.1234567), "0.123457")
        self.assertEqual(ex.number_text(-1.5), "-1.5")

    def test_bad_arrays(self):
        with self.assertRaises(ValueError):
            ex.obj_text([0.0, 1.0], [])
        with self.assertRaises(ValueError):
            ex.obj_text(COORDS, [0, 1, 4])


class Units(unittest.TestCase):
    def test_cm_to_m(self):
        self.assertEqual(ex.metres(3.4), 0.034)
        self.assertEqual(ex.metres(-0.0), 0.0)
        self.assertEqual(ex.point_m([0.1, -0.2, 3.4]), [0.001, -0.002, 0.034])
        self.assertIsNone(ex.point_m(None))

    def test_part_entry_converts_lengths(self):
        part = wheel_part()
        self.assertEqual(part["baricentro"], [0.06, 0.06, 0.025])
        self.assertEqual(part["min"], [0.05, 0.05, 0.0])
        self.assertEqual(part["max"], [0.07, 0.07, 0.05])
        self.assertEqual(part["massa"], 0.035)  # kg, unchanged

    def test_bounds_check(self):
        lo, hi = ex.mesh_bounds_cm(COORDS)
        self.assertEqual((lo, hi), ([0.0, 0.0, 0.0], [2.0, 2.0, 5.0]))
        self.assertTrue(ex.boxes_match(lo, hi, [0.0, 0.0, 0.0], [2.0, 2.0, 5.1]))
        self.assertFalse(ex.boxes_match(lo, hi, [10.0, 0.0, 0.0], [12.0, 2.0, 5.0]))


class RobotJson(unittest.TestCase):
    def test_fields_of_docs_fusion(self):
        robot = ex.robot_document("Robot attaccante v3", "z", 1.43, [0.1, -0.2, 3.4], [wheel_part()])
        self.assertEqual(robot, {
            "formato": 1, "generatore": "ICARO Sim Export 1.0", "documento": "Robot attaccante v3",
            "alto": "z", "massa": 1.43, "baricentro": [0.001, -0.002, 0.034],
            "parti": [{"corpo": "Body1", "percorso": ["Robot v3:1", "Ruota:1"],
                       "codici": ["", "GM-OMNI-50"], "descrizioni": ["", ""], "mesh": "mesh/0.obj",
                       "colore": [0.1, 0.1, 0.1], "massa": 0.035, "baricentro": [0.06, 0.06, 0.025],
                       "min": [0.05, 0.05, 0.0], "max": [0.07, 0.07, 0.05], "triangoli": 812}]})

    def test_unknowns_are_null(self):
        robot = ex.robot_document("", "x", None, None, [])
        self.assertIsNone(robot["alto"])
        self.assertIsNone(robot["massa"])
        self.assertIsNone(robot["baricentro"])
        part = ex.part_entry("B", [], [], [], 3, None, None, None, None, None, 1)
        self.assertEqual(part["percorso"], [])
        self.assertEqual(part["mesh"], "mesh/3.obj")
        self.assertIsNone(part["colore"])

    def test_orientation_and_colour(self):
        self.assertEqual(ex.alto_from_orientation(0), "y")
        self.assertEqual(ex.alto_from_orientation(1), "z")
        self.assertIsNone(ex.alto_from_orientation(None))
        self.assertIsNone(ex.alto_from_orientation(7))
        self.assertEqual(ex.colour_from_rgb(255, 0, 51), [1.0, 0.0, 0.2])
        self.assertIsNone(ex.colour_from_rgb(None, 0, 0))
        self.assertIsNone(ex.colour_from_rgb(300, 0, 0))

    def test_mass_warnings(self):
        light = ex.part_entry("Vite", ["Telaio:1"], [""], [""], 1, None, None, None, None, None, 4)
        warnings = ex.mass_warnings([wheel_part(), light])
        self.assertEqual(len(warnings), 1)
        self.assertIn("Telaio:1 / Vite", warnings[0])


class Budget(unittest.TestCase):
    def fake(self, counts):
        """A tessellator giving one mesh per level with counts[level index] triangles."""
        calls = []

        def tessellate(level):
            calls.append(level)
            n = counts[len(calls) - 1]
            return [([0.0] * 9, [0, 1, 2] * n)]
        return tessellate, calls

    def test_first_level_that_fits(self):
        tessellate, calls = self.fake([300000, 150000, 1000])
        level, meshes, fits = ex.choose_level(tessellate)
        self.assertTrue(fits)
        self.assertEqual(level, ex.MESH_LEVELS[1])
        self.assertEqual(len(calls), 2)
        self.assertEqual(ex.triangle_count(meshes[0][1]), 150000)

    def test_exact_budget_fits(self):
        tessellate, calls = self.fake([ex.MAX_TRIANGLES])
        self.assertTrue(ex.choose_level(tessellate)[2])
        self.assertEqual(len(calls), 1)

    def test_nothing_fits(self):
        tessellate, calls = self.fake([10 ** 6] * len(ex.MESH_LEVELS))
        level, _, fits = ex.choose_level(tessellate)
        self.assertFalse(fits)
        self.assertEqual(level, ex.MESH_LEVELS[-1])
        self.assertEqual(len(calls), len(ex.MESH_LEVELS))

    def test_levels_get_coarser(self):
        self.assertEqual(ex.MESH_LEVELS[0], {"qualita": "NormalQualityTriangleMesh"})
        tolerances = [lv["tolleranza"] for lv in ex.MESH_LEVELS if "tolleranza" in lv]
        self.assertEqual(tolerances, sorted(tolerances))


class Names(unittest.TestCase):
    def test_save_name(self):
        self.assertEqual(ex.save_name("Robot attaccante v3"), "Robot attaccante v3.icaro.zip")
        self.assertEqual(ex.save_name('a/b:c*?"'), "a_b_c___.icaro.zip")
        self.assertEqual(ex.save_name(""), "robot.icaro.zip")

    def test_extension(self):
        self.assertEqual(ex.with_extension("/x/r.icaro.zip"), "/x/r.icaro.zip")
        self.assertEqual(ex.with_extension("/x/r.ICARO.ZIP"), "/x/r.ICARO.ZIP")
        self.assertEqual(ex.with_extension("/x/r.zip"), "/x/r.icaro.zip")
        self.assertEqual(ex.with_extension("/x/r"), "/x/r.icaro.zip")


class Zip(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.folder)

    def test_layout(self):
        parts = [wheel_part(0), wheel_part(1)]
        robot = ex.robot_document("R", "z", 1.0, [0.0, 0.0, 3.0], parts)
        objs = [ex.obj_text(COORDS, INDICES), ex.obj_text(COORDS, INDICES[:3])]
        path = os.path.join(self.folder, "R.icaro.zip")
        ex.write_export(path, robot, objs)
        self.assertEqual(os.listdir(self.folder), ["R.icaro.zip"])  # no temporary left
        with zipfile.ZipFile(path) as archive:
            self.assertEqual(archive.namelist(), ["robot.json", "mesh/0.obj", "mesh/1.obj"])
            self.assertEqual(json.loads(archive.read("robot.json").decode("utf-8")), robot)
            self.assertEqual(archive.read("mesh/1.obj").decode("utf-8"), objs[1])

    def test_one_obj_per_part(self):
        robot = ex.robot_document("R", None, None, None, [wheel_part()])
        with self.assertRaises(ValueError):
            ex.export_bytes(robot, [])

    def test_utf8_names(self):
        robot = ex.robot_document("Robòt è", None, None, None, [])
        with zipfile.ZipFile(io.BytesIO(ex.export_bytes(robot, []))) as archive:
            self.assertEqual(json.loads(archive.read("robot.json").decode("utf-8"))["documento"], "Robòt è")

    def test_summary(self):
        robot = ex.robot_document("R", None, 1.4321, None, [wheel_part()])
        text = ex.summary_text(robot, "/x/R.icaro.zip", ["attenzione"])
        self.assertIn("Corpi: 1", text)
        self.assertIn("Triangoli: 812", text)
        self.assertIn("1.432 kg", text)
        self.assertIn("- attenzione", text)


if __name__ == "__main__":
    unittest.main()
