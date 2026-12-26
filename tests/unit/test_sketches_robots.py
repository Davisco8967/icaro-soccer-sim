"""Unit tests for scripts/sketches.py (new sketch, its controller) and scripts/robots.py (robot
configurations written into a world). No Webots needed."""

import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import robots  # noqa: E402
import sketches  # noqa: E402
from sketches import UserError  # noqa: E402


class TempRoot(unittest.TestCase):
    """A project root in a temporary folder with the example sketch in it."""

    def setUp(self):
        self.root = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.root, "sketches", "esempio"))
        with open(os.path.join(self.root, "sketches", "esempio", "esempio.ino"), "w", encoding="utf-8") as f:
            f.write('// esempio: test\nvoid setup() { Serial.println("esempio"); }\nvoid loop() {}\n')
        with open(os.path.join(self.root, "sketches", "esempio", "helper.h"), "w", encoding="utf-8") as f:
            f.write("// helper\n")
        os.makedirs(os.path.join(self.root, "controllers", "referee"))

    def tearDown(self):
        shutil.rmtree(self.root)

    def read(self, *parts):
        with open(os.path.join(self.root, *parts), encoding="utf-8") as f:
            return f.read()


class NameTest(unittest.TestCase):
    def test_valid_and_invalid(self):
        for good in ("a", "mio_sketch", "attaccante2", "x" * 31):
            self.assertEqual(sketches.check_name(good), good)
        for bad in ("", "Mio", "2a", "a-b", "a b", "../x", "x" * 32, None, "à"):
            with self.assertRaises(UserError):
                sketches.check_name(bad)


class CreateTest(TempRoot):
    def test_from_base_template(self):
        # The base template is a PlatformIO project: platformio.ini, src/main.cpp, include/, lib/.
        path = sketches.create_sketch("nuovo", root=self.root)
        self.assertEqual(path, os.path.join(self.root, "sketches", "nuovo", "src", "main.cpp"))
        text = self.read("sketches", "nuovo", "src", "main.cpp")
        self.assertNotIn("SKETCH_NAME", text)
        self.assertIn("#include <Arduino.h>", text)
        self.assertIn('Serial.println("nuovo: ready")', text)
        self.assertIn("nuovo:", self.read("sketches", "nuovo", "platformio.ini"))
        for d in ("include", "lib"):
            self.assertTrue(os.path.isdir(os.path.join(self.root, "sketches", "nuovo", d)), d)
        self.assertTrue(sketches.is_platformio("nuovo", self.root))
        self.assertEqual(self.read("controllers", "nuovo", "Makefile"),
                         "SKETCH = nuovo\nPROJECT = platformio\ninclude ../../libraries/arduino_sim/sketch.mk\n")
        self.assertEqual(os.listdir(os.path.join(self.root, "controllers", "nuovo")), ["Makefile"])
        self.assertEqual(sketches.list_sketches(self.root), ["esempio", "nuovo"])

    def test_copy_of_a_platformio_project(self):
        sketches.create_sketch("nuovo", root=self.root)
        write(os.path.join(self.root, "sketches", "nuovo", "include", "pins.h"), "// pins\n")
        write(os.path.join(self.root, "sketches", "nuovo", ".pio", "build", "x.o"), "x")
        sketches.create_sketch("altro", "nuovo", root=self.root)
        self.assertIn('Serial.println("altro: ready")', self.read("sketches", "altro", "src", "main.cpp"))
        self.assertEqual(self.read("sketches", "altro", "include", "pins.h"), "// pins\n")
        self.assertFalse(os.path.exists(os.path.join(self.root, "sketches", "altro", ".pio")))

    def test_copy_of_a_sketch(self):
        sketches.create_sketch("copia", "esempio", root=self.root)
        self.assertEqual(self.read("sketches", "copia", "copia.ino"),
                         '// copia: test\nvoid setup() { Serial.println("copia"); }\nvoid loop() {}\n')
        self.assertEqual(self.read("sketches", "copia", "helper.h"), "// helper\n")

    def test_refused(self):
        sketches.create_sketch("nuovo", root=self.root)
        for name, template in (("nuovo", "base"), ("esempio", "base"), ("referee", "base"), ("altro", "nessuno"),
                               ("Bad", "base")):
            with self.assertRaises(UserError):
                sketches.create_sketch(name, template, root=self.root)
        self.assertFalse(os.path.exists(os.path.join(self.root, "sketches", "altro")))

    def test_sync_writes_only_missing_controllers(self):
        self.assertEqual(sketches.sync(self.root), ["esempio"])
        self.assertEqual(sketches.sync(self.root), [])
        self.assertTrue(sketches.is_sketch_controller("esempio", self.root))
        self.assertFalse(sketches.is_sketch_controller("referee", self.root))


class RealProjectTest(unittest.TestCase):
    def test_existing_controllers_match_the_generated_ones(self):
        # The generator writes exactly what the hand-made controllers contain.
        for name in sketches.list_sketches():
            for file_name, text in sketches.controller_files(name).items():
                with open(os.path.join(ROOT, "controllers", name, file_name), encoding="utf-8") as f:
                    self.assertEqual(f.read(), text, "controllers/%s/%s" % (name, file_name))

    def test_every_sketch_has_a_controller(self):
        for name in sketches.list_sketches():
            self.assertTrue(sketches.is_sketch_controller(name), name)

    def test_base_template_builds_for_the_microcontroller(self):
        # Same check as `make unit` does for the sketches: no Webots, warnings are errors.
        cxx = shutil.which(os.environ.get("CXX", "g++")) or shutil.which("c++")
        if not cxx:
            self.skipTest("no C++ compiler")
        folder = tempfile.mkdtemp()
        try:
            with open(sketches.TEMPLATE, encoding="utf-8") as f:
                text = f.read().replace("SKETCH_NAME", "prova")
            path = os.path.join(folder, "main.cpp")
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
            inc = ["-I" + os.path.join(ROOT, "libraries", d) for d in ("", "arduino_sim", "icaro_hal", "icaro_common")]
            out = subprocess.run([cxx, "-std=c++17", "-Wall", "-Wextra", "-Werror", "-fsyntax-only"] + inc +
                                 ["-x", "c++", path], capture_output=True, text=True)
            self.assertEqual(out.returncode, 0, out.stderr)
        finally:
            shutil.rmtree(folder)


WORLD = """#VRML_SIM R2027a utf8
DEF Y1 IcaroRobot {
  translation 0 0 0
  mass 1.2
  ledColors [
    1 0 0
  ]
  controller "a"
}
DEF Y2 IcaroRobot {
  controller "a"
}
IcaroRobot {
  controller "b"
}
"""


class ProtoTest(unittest.TestCase):
    def test_real_proto(self):
        fields = {f["name"]: f for f in robots.proto_fields()}
        self.assertEqual(fields["mass"]["type"], "SFFloat")
        self.assertTrue(fields["mass"]["knob"])
        self.assertIsInstance(fields["mass"]["default"], float)
        self.assertEqual(len(fields["wheelAngles"]["default"]), 4)
        self.assertEqual(fields["ledColors"]["type"], "MFColor")
        self.assertEqual(len(fields["ledColors"]["default"][0]), 3)
        self.assertIs(fields["telemetry"]["default"], False)
        self.assertNotIn("[knob]", fields["mass"]["comment"])
        allowed = robots.configurable(robots.proto_fields())
        for name in ("mass", "wheelAngles", "kickerForce", "irSensorAngles", "camera"):
            self.assertIn(name, allowed)
        for name in ("translation", "name", "controller", "teamColor", "telemetry", "extensionSlot", "supervisor",
                     "robotNumber"):  # the match sets which robot of the team it is (fase 16)
            self.assertNotIn(name, allowed)
        self.assertEqual((fields["robotNumber"]["type"], fields["robotNumber"]["default"]), ("SFInt32", 1))


class FormatTest(unittest.TestCase):
    def test_types(self):
        self.assertEqual(robots.format_value("SFFloat", 1.45), "1.45")
        self.assertEqual(robots.format_value("SFFloat", 5e-5), "5e-05")
        self.assertEqual(robots.format_value("SFInt32", 460), "460")
        self.assertEqual(robots.format_value("SFBool", True), "TRUE")
        self.assertEqual(robots.format_value("SFColor", [1, 0.5, 0]), "1 0.5 0")
        self.assertEqual(robots.format_value("MFFloat", [60, 180, 300]), "[60 180 300]")
        self.assertEqual(robots.format_value("MFColor", [[1, 0, 0], [0, 1, 0]]), "[1 0 0, 0 1 0]")

    def test_bad_values(self):
        for kind, value in (("SFFloat", "1"), ("SFFloat", float("nan")), ("SFFloat", True), ("SFInt32", 1.5),
                            ("SFBool", 1), ("SFColor", [1, 2, 0]), ("SFColor", [1, 0]), ("MFFloat", 3),
                            ("MFFloat", ['1" } Robot {']), ("MFColor", [[1, 0]]), ("SFString", 'a" } Robot {'),
                            ("SFString", 3), ("SFString", "a\nb")):
            with self.assertRaises(UserError, msg="%s %r" % (kind, value)):
                robots.format_value(kind, value)

    def test_choices(self):
        self.assertEqual(robots.format_value("SFString", "cono", ["cono", "iperbole"]), '"cono"')
        self.assertEqual(robots.format_value("SFString", "icaro_base"), '"icaro_base"')
        with self.assertRaises(UserError):
            robots.format_value("SFString", "piramide", ["cono", "iperbole"])


class ChoiceFieldTest(unittest.TestCase):
    PROTO = """#VRML_SIM R2027a utf8
PROTO X [
  field SFString{"cono", "iperbole", "profilo"} shape "cono"  # mirror shape
  field SFString   name   "x"
  field SFFloat    mass   1.5  # [knob] kg
]
{ Robot { } }
"""

    def test_parse_and_configurable(self):
        folder = tempfile.mkdtemp()
        try:
            path = os.path.join(folder, "X.proto")
            with open(path, "w", encoding="utf-8") as f:
                f.write(self.PROTO)
            fields = robots.proto_fields(path)
        finally:
            shutil.rmtree(folder)
        by_name = {f["name"]: f for f in fields}
        self.assertEqual(by_name["shape"]["choices"], ["cono", "iperbole", "profilo"])
        self.assertEqual(by_name["shape"]["default"], "cono")
        self.assertEqual(by_name["shape"]["comment"], "mirror shape")
        allowed = robots.configurable(fields)
        self.assertIn("shape", allowed)
        self.assertNotIn("name", allowed)  # a free string is never configurable
        robots.check_config({"shape": "profilo"}, fields)
        with self.assertRaises(UserError):
            robots.check_config({"shape": "piramide"}, fields)


class SetFieldsTest(unittest.TestCase):
    def setUp(self):
        self.fields = robots.proto_fields()

    def node(self, world, start):
        block = world[world.index(start):]
        return block[:block.index("\n}")]

    def test_one_robot_and_replaced_lines(self):
        world = robots.set_fields(WORLD, {"mass": 1.3, "ledColors": [[0, 0, 1]], "wheelAngles": [60, 180, 300]},
                                  self.fields, "Y1")
        y1 = self.node(world, "DEF Y1")
        self.assertEqual(y1.count("mass"), 1)
        self.assertIn("  mass 1.3", y1)
        self.assertIn("  ledColors [0 0 1]", y1)
        self.assertNotIn("1 0 0", y1)
        self.assertIn("  wheelAngles [60 180 300]", y1)
        self.assertIn('  controller "a"', y1)
        self.assertIn("  translation 0 0 0", y1)
        self.assertNotIn("wheelAngles", self.node(world, "DEF Y2"))

    def test_every_robot(self):
        world = robots.set_fields(WORLD, {"telemetry": True}, self.fields)
        self.assertEqual(world.count("  telemetry TRUE"), 3)

    def test_refused(self):
        with self.assertRaises(UserError):
            robots.set_fields(WORLD, {"mass": 1.0}, self.fields, "B9")
        with self.assertRaises(UserError):
            robots.set_fields(WORLD, {"name": "x"}, self.fields)
        with self.assertRaises(UserError):
            robots.set_fields(WORLD, {"nope": 1.0}, self.fields)

    def test_other_node_with_a_comment(self):
        # Fields of another PROTO (the hall of scripts/match.py); a comment after the brace.
        hall = robots.proto_fields(os.path.join(ROOT, "protos", "RCJHall.proto"))
        world = "RCJHall {  # lights\n  flicker 0.02\n  mainsHz 60\n}\nDEF Y1 IcaroRobot {\n  flicker 1\n}\n"
        new = robots.set_fields(world, {"flicker": 0.25, "light": "forte"}, hall, node="RCJHall")
        self.assertEqual(new, 'RCJHall {  # lights\n  flicker 0.25\n  light "forte"\n  mainsHz 60\n}\n'
                              'DEF Y1 IcaroRobot {\n  flicker 1\n}\n')
        with self.assertRaises(UserError):
            robots.set_fields(world, {"light": "buio"}, hall, node="RCJHall")
        with self.assertRaises(UserError):
            robots.set_fields("Background {\n}\n", {"flicker": 0.1}, hall, node="RCJHall")


class ConfigTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.fields = robots.proto_fields()

    def tearDown(self):
        shutil.rmtree(self.folder)

    def test_save_keeps_only_changes(self):
        defaults = {f["name"]: f["default"] for f in self.fields}
        saved = robots.save_config("tre_ruote", {"wheelAngles": [60, 180, 300], "mass": defaults["mass"]},
                                   self.fields, self.folder)
        self.assertEqual(saved, {"wheelAngles": [60, 180, 300]})
        self.assertEqual(robots.load_config("tre_ruote", self.fields, self.folder), saved)
        self.assertEqual(robots.list_configs(self.folder), ["standard", "tre_ruote"])
        robots.delete_config("tre_ruote", self.folder)
        self.assertEqual(robots.list_configs(self.folder), ["standard"])

    def test_standard_and_refused(self):
        self.assertEqual(robots.load_config("standard", self.fields, self.folder), {})
        for bad in ({"name": "x"}, {"mass": "heavy"}, ["mass"]):
            with self.assertRaises(UserError):
                robots.save_config("x", bad, self.fields, self.folder)
        for name in ("../x", "Mio", "missing"):
            with self.assertRaises(UserError):
                robots.load_config(name, self.fields, self.folder)
        with self.assertRaises(UserError):
            robots.delete_config("standard", self.folder)
        with open(os.path.join(self.folder, "rotto.json"), "w", encoding="utf-8") as f:
            f.write("{")
        with self.assertRaises(UserError):
            robots.load_config("rotto", self.fields, self.folder)


if __name__ == "__main__":
    unittest.main()


# ---- Boards of the virtual core and wiring (docs/TEENSY_VIRTUALE.md §3.1-3.2) -------------
import boards  # noqa: E402

WIRING_CASES = os.path.join(ROOT, "tests", "unit", "data", "wiring_cases.txt")


def wiring_cases():
    """[(ok, [lines])] of tests/unit/data/wiring_cases.txt, shared with tests/unit/test_pins.cpp."""
    out = []
    with open(WIRING_CASES, encoding="utf-8") as f:
        for raw in f:
            if raw.startswith("#") or not raw.strip():
                continue
            want, text = raw.rstrip("\n").split("\t", 1)
            out.append((want == "ok", [line.strip() for line in text.split("|")]))
    return out


class LimitsTest(unittest.TestCase):
    """The PROTO silently replaces a value it does not accept: a configuration must be refused first."""

    def setUp(self):
        self.fields = robots.proto_fields()

    def problems(self, config):
        return robots.limit_problems(config, self.fields)

    def test_every_check_of_the_proto_is_read(self):
        with open(robots.PROTO, encoding="utf-8") as f:
            names = set(re.findall(r"\b(?:checked|mmOf)\(fields\.(\w+)", f.read()))
        limits = robots.proto_limits()[0]
        self.assertEqual(names, set(limits))
        self.assertGreater(len(limits), 90)
        for lo, hi in limits.values():
            self.assertLess(robots._limit_value(lo, 0.15, 0.02), robots._limit_value(hi, 0.15, 0.02))

    def test_limit_expressions(self):
        self.assertEqual(robots._limit_value("-60", 0.15, 0.02), -60)
        self.assertAlmostEqual(robots._limit_value("H - 0.02", 0.15, 0.02), 0.13)
        self.assertAlmostEqual(robots._limit_value("2 * BALL_R + 0.004", 0.15, 0.02), 0.044)
        self.assertEqual(robots._limit_value("1e6", 0.15, 0.02), 1e6)

    def test_standard_robot_and_saved_ones_are_fine(self):
        self.assertEqual(self.problems({}), [])
        for name in robots.list_configs():
            robots.load_config(name, self.fields)

    def test_impossible_robots(self):
        for config, word in (({"mass": 50}, "fuori dai limiti"), ({"mass": 0.3}, "non bastano"),
                             ({"wheelRadius": 0}, "wheelRadius"), ({"wheelAngles": [0, 180]}, "almeno 3 ruote"),
                             ({"irSensorAngles": [400]}, "gradi"), ({"irResponseAngles": [0]}, "liste"),
                             ({"ledColors": [[1, 0, 0]] * 9}, "8 LED"), ({"motorGains": [1, 3, 1, 1]}, "motorGains"),
                             ({"motorGains": [1] * 5}, "ruote"), ({"bodyHeight": 0.05}, "mouthHeight"),
                             ({"batteryVoltage": 9, "batteryEmptyVoltage": 10}, "scarica")):
            with self.subTest(config=config):
                self.assertTrue(any(word in e for e in self.problems(config)), self.problems(config))
                with self.assertRaises(UserError):
                    robots.check_config(config, self.fields)


class BoardsTest(unittest.TestCase):
    def test_boards_from_the_header(self):
        found = {b["id"]: b for b in boards.boards() if not b.get("component")}
        self.assertEqual(sorted(found), ["teensy40", "teensy41"])
        t41, t40 = found["teensy41"], found["teensy40"]
        self.assertEqual((t41["macro"], t41["title"], t41["digital_pins"]), ("TEENSY41", "Teensy 4.1", 55))
        self.assertEqual((t41["analog_pins"][0], t41["analog_pins"][14], len(t41["analog_pins"])), (14, 38, 18))
        self.assertEqual((t40["digital_pins"], len(t40["analog_pins"])), (40, 14))
        # I2C pins (WireIMXRT.cpp): Wire1 has alternative pins, different on the two boards.
        pairs = lambda b: [(p["wire"], p["sda"], p["scl"]) for p in b["i2c"]]
        self.assertEqual(pairs(t41), [(0, 18, 19), (1, 17, 16), (1, 44, 45), (2, 25, 24)])
        self.assertEqual(pairs(t40), [(0, 18, 19), (1, 17, 16), (1, 36, 37), (2, 25, 24)])

    def test_macros_for_make_unit(self):
        out = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "boards.py"), "--macros"],
                             capture_output=True, text=True, check=True).stdout.split()
        self.assertEqual(out, [b["macro"] for b in boards.boards()])

    def test_fqbn(self):
        for fqbn, board_id in (("teensy:avr:teensy41", "teensy41"), ("icaro:sim:teensy40:usb=serial", "teensy40"),
                               ("teensy41", "teensy41"), ("arduino:avr:uno", None), ("", None), (None, None)):
            self.assertEqual(boards.board_of_fqbn(fqbn), board_id, fqbn)

    def test_shared_cases_agree_with_the_cpp_parser(self):
        cases = wiring_cases()
        self.assertGreaterEqual(sum(1 for ok, _ in cases if not ok), 20)
        for ok, lines in cases:
            errors = boards.check_wiring(lines)
            self.assertEqual(not errors, ok, "%s: %s" % (lines, errors))

    def test_messages_and_board(self):
        self.assertEqual(boards.check_wiring(["kicker = 60"]), ["riga 1 (kicker = 60): il pin 60 non esiste sulla Teensy 4.1"])
        self.assertIn("già usato da led 0", boards.check_wiring(["led 0 = 13", "kicker = 13"])[0])
        self.assertEqual(boards.check_wiring(["kicker = 45"]), [])
        self.assertTrue(boards.check_wiring(["kicker = 45"], "teensy40"))
        self.assertTrue(boards.check_wiring(["ball = A15"], "teensy40"))
        self.assertEqual(boards.check_wiring([]), [])
        self.assertEqual(boards.check_wiring(["kicker = 3"], "uno"), ["scheda sconosciuta: uno"])
        self.assertTrue(boards.check_wiring(['kicker = 3"']))  # a quote would break the world file

    def test_pin_usage(self):
        # The pin map of the app: the same parser as check_wiring, one use per pin.
        lines = ["ir 0-1 = 24 A11", "line 0-7 = mux s0=20 s1=21 s2=22 sig=A0", "motor 0 = pwm=2 dir=6",
                 "encoder 0 = a=45 b=46", "ultrasonic 0 = 10", "ultrasonic 1 = trig=11 echo=12", "kicker = 17",
                 "battery = A1 ratio=0.2", "imu = bno055 i2c=0x28", "# comment", ""]
        self.assertEqual(boards.check_wiring(lines), [])
        self.assertEqual(boards.pin_usage(lines), {
            24: "ir 0", 25: "ir 1", 14: "mux 0 sig (line)", 20: "mux 0 s0", 21: "mux 0 s1", 22: "mux 0 s2",
            2: "motor 0 pwm", 6: "motor 0 dir", 45: "encoder 0 a", 46: "encoder 0 b", 10: "ultrasonic 0 trig/echo",
            11: "ultrasonic 1 trig", 12: "ultrasonic 1 echo", 17: "kicker", 15: "battery", 18: "Wire SDA",
            19: "Wire SCL"})
        # A wrong line claims nothing; the first owner of a pin keeps it.
        self.assertEqual(boards.pin_usage(["kicker = 99", "led 0 = 13", "buzzer = 13"]), {13: "led 0"})
        self.assertEqual(boards.pin_usage(["imu = bno055 i2c=0x28 sda=17 scl=16"]), {17: "Wire1 SDA", 16: "Wire1 SCL"})
        self.assertEqual(boards.pin_usage(["kicker = 3"], "uno"), {})
        # Every line of the shared cases: pin_usage never fails where check_wiring does not.
        for ok, case in wiring_cases():
            self.assertIsInstance(boards.pin_usage(case), dict)

    def test_pwm_pins_from_the_header(self):
        found = {b["id"]: b for b in boards.boards()}
        self.assertEqual(found["teensy41"]["pwm_pins"][:3], [0, 1, 2])
        self.assertIn(54, found["teensy41"]["pwm_pins"])
        self.assertNotIn(16, found["teensy41"]["pwm_pins"])
        self.assertIn(39, found["teensy40"]["pwm_pins"])
        self.assertEqual(found["nano"]["pwm_pins"], [3, 5, 6, 9, 10, 11])


class SketchBoardTest(TempRoot):
    def test_generic_without_sketch_yaml(self):
        sketches.sync(self.root)
        self.assertIsNone(sketches.sketch_board("esempio", self.root))
        self.assertEqual(sketches.board_flags("esempio", self.root), "")
        self.assertNotIn("BOARD", self.read("controllers", "esempio", "Makefile"))

    def test_set_board_writes_sketch_yaml_and_rebuilds(self):
        sketches.sync(self.root)
        stale = os.path.join(self.root, "controllers", "esempio", "build", "release", "esempio.o")
        os.makedirs(os.path.dirname(stale))
        open(stale, "wb").close()
        self.assertEqual(sketches.set_board("esempio", "teensy41", self.root), "teensy41")
        self.assertIn("default_fqbn: teensy:avr:teensy41\n", self.read("sketches", "esempio", "sketch.yaml"))
        self.assertEqual(sketches.sketch_board("esempio", self.root), "teensy41")
        self.assertEqual(sketches.board_flags("esempio", self.root), "-DARDUINO_SIM_BOARD_TEENSY41")
        self.assertEqual(self.read("controllers", "esempio", "Makefile"),
                         "SKETCH = esempio\nBOARD = TEENSY41\ninclude ../../libraries/arduino_sim/sketch.mk\n")
        self.assertFalse(os.path.exists(stale), "objects of the other board must be rebuilt")
        self.assertFalse(sketches.ensure_controller("esempio", self.root))  # same board: nothing to do
        self.assertEqual(sketches.set_board("esempio", "teensy40", self.root), "teensy40")
        self.assertIn("BOARD = TEENSY40", self.read("controllers", "esempio", "Makefile"))

    def test_copy_keeps_the_board(self):
        # A sketch made from esempio_teensy in the app must stay on the Teensy.
        sketches.set_board("esempio", "teensy41", self.root)
        sketches.create_sketch("copia", "esempio", root=self.root)
        self.assertEqual(sketches.sketch_board("copia", self.root), "teensy41")
        self.assertIn("BOARD = TEENSY41", self.read("controllers", "copia", "Makefile"))

    def test_back_to_generic_keeps_other_lines(self):
        path = os.path.join(self.root, "sketches", "esempio", "sketch.yaml")
        with open(path, "w", encoding="utf-8") as f:
            f.write("profiles:\n  sim:\n    fqbn: teensy:avr:teensy41\n")
        sketches.set_board("esempio", "teensy41", self.root)
        self.assertIn("profiles:", self.read("sketches", "esempio", "sketch.yaml"))
        self.assertEqual(sketches.set_board("esempio", "generic", self.root), "generic")
        self.assertNotIn("default_fqbn", self.read("sketches", "esempio", "sketch.yaml"))
        self.assertIn("profiles:", self.read("sketches", "esempio", "sketch.yaml"))
        os.remove(path)
        sketches.set_board("esempio", "teensy41", self.root)
        sketches.set_board("esempio", None, self.root)
        self.assertFalse(os.path.exists(path), "a sketch.yaml with only the board goes away with it")

    def test_refused(self):
        with self.assertRaises(UserError):
            sketches.set_board("nessuno", "teensy41", self.root)
        with self.assertRaises(UserError):
            sketches.set_board("esempio", "uno", self.root)

    def test_flags_from_the_command_line(self):
        # make unit: scripts/sketches.py --flags <a source of the sketch>, for every sketch.
        for name in sketches.list_sketches():
            out = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "sketches.py"), "--flags",
                                  os.path.relpath(sketches.sketch_path(name), ROOT)], capture_output=True, text=True,
                                 check=True,
                                 cwd=ROOT)
            self.assertEqual(out.stdout.strip(), sketches.sketch_flags(name, base=ROOT), name)
            self.assertTrue(out.stdout.startswith(sketches.board_flags(name)), name)


def write(path, text=""):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


class PlatformioProjectTest(TempRoot):
    """A sketch that is a PlatformIO project (the team's way: VS Code, .cpp and .h)."""

    INI = """; robot
[platformio]
default_envs = robot

[env]
build_flags = -DCOMUNE=1

[env:prova]
platform = teensy
board = teensy40

[env:robot]
platform = teensy
board = teensy41   ; the real robot
framework = arduino
build_flags =
  ${env.build_flags}
  -DVELOCITA=3 -O2
  -D PORTIERE
  -DNOME=\\"ikaro\\"
lib_deps = adafruit/Adafruit BNO055

[env:sim]
platform = native@1.2.1
"""

    def setUp(self):
        super().setUp()
        self.dir = os.path.join(self.root, "sketches", "robot")
        write(os.path.join(self.dir, "platformio.ini"), self.INI)
        write(os.path.join(self.dir, "src", "main.cpp"), '#include <Arduino.h>\n#include "pins.h"\n#include <Motori.h>\n'
              '#include <Adafruit_BNO055.h>\nvoid setup() {}\nvoid loop() {}\n')
        write(os.path.join(self.dir, "src", "strategia", "attacco.cpp"), "void attacca() {}\n")
        write(os.path.join(self.dir, "include", "pins.h"), "// pins\n")
        write(os.path.join(self.dir, "lib", "Motori", "src", "Motori.h"), "// motori\n")
        write(os.path.join(self.dir, "lib", "Motori", "src", "Motori.cpp"), '#include "Motori.h"\n')
        write(os.path.join(self.dir, "lib", "Motori", "examples", "uso.cpp"), "")
        libdeps = os.path.join(self.dir, ".pio", "libdeps", "robot", "Adafruit BNO055")
        write(os.path.join(libdeps, "library.properties"), "name=Adafruit BNO055\n")
        write(os.path.join(libdeps, "Adafruit_BNO055.h"), "// bno\n")
        write(os.path.join(libdeps, "Adafruit_BNO055.cpp"), '#include "Adafruit_BNO055.h"\n')
        write(os.path.join(self.dir, ".pio", "build", "robot", "src", "main.cpp.o"), "")
        write(os.path.join(self.dir, "test", "test_main.cpp"), "int main() {}\n")

    def test_a_sketch(self):
        self.assertTrue(sketches.is_platformio("robot", self.root))
        self.assertFalse(sketches.is_platformio("esempio", self.root))
        self.assertEqual(sketches.list_sketches(self.root), ["esempio", "robot"])
        self.assertEqual(sketches.sketch_path("robot", self.root), os.path.join(self.dir, "src", "main.cpp"))
        self.assertEqual(sketches.project_sources("robot", self.root),
                         [os.path.join(self.dir, "src", "main.cpp"), os.path.join(self.dir, "src", "strategia", "attacco.cpp")])
        self.assertEqual(sketches.project_include_dirs("robot", self.root),
                         [os.path.join(self.dir, "include"), os.path.join(self.dir, "src")])
        os.makedirs(os.path.join(self.root, "sketches", "vuoto", "src"))  # no source: not a sketch
        write(os.path.join(self.root, "sketches", "vuoto", "platformio.ini"), "[platformio]\n")
        self.assertEqual(sketches.list_sketches(self.root), ["esempio", "robot"])

    def test_board_and_defines_of_the_robot_environment(self):
        self.assertEqual(sketches.platformio_env("robot", self.root)[0], "robot")
        self.assertEqual(sketches.sketch_board("robot", self.root), "teensy41")
        notes = []
        self.assertEqual(sketches.platformio_defines("robot", self.root, notes),
                         ["-DCOMUNE=1", "-DVELOCITA=3", "-DPORTIERE"])
        self.assertEqual(len(notes), 1)
        self.assertIn("NOME", notes[0])
        # Without default_envs: the first environment with a board, never [env:sim].
        write(os.path.join(self.dir, "platformio.ini"), "[env:sim]\nboard = teensy40\n[env:a]\nplatform = x\n"
              "[env:b]\nboard = teensy40\n")
        self.assertEqual(sketches.platformio_env("robot", self.root)[0], "b")
        self.assertEqual(sketches.sketch_board("robot", self.root), "teensy40")
        write(os.path.join(self.dir, "platformio.ini"), "[platformio]\n")
        self.assertIsNone(sketches.sketch_board("robot", self.root))  # the generic core
        write(os.path.join(self.dir, "platformio.ini"), "[env:x\nboard\n")
        with self.assertRaises(UserError):
            sketches.sketch_board("robot", self.root)

    def test_board_only_in_platformio_ini(self):
        with self.assertRaises(UserError):
            sketches.set_board("robot", "teensy40", self.root)

    def test_libraries_of_lib_and_libdeps(self):
        libs = sketches.sketch_libraries("robot", self.root, env={})
        self.assertEqual([lib.name for lib in libs], ["Motori", "Adafruit BNO055"])
        self.assertEqual(libs[0].sources, [os.path.join(self.dir, "lib", "Motori", "src", "Motori.cpp")])
        base = os.path.join(self.root, "controllers", "robot")
        own, includes, sources, defines = sketches.project_build("robot", self.root, env={}, base=base)
        self.assertEqual(own, ["../../sketches/robot/include", "../../sketches/robot/src"])
        self.assertIn("../../sketches/robot/lib/Motori/src", includes)
        self.assertEqual(sources[:2], ["../../sketches/robot/src/main.cpp", "../../sketches/robot/src/strategia/attacco.cpp"])
        self.assertIn("../../sketches/robot/lib/Motori/src/Motori.cpp", sources)
        self.assertFalse([s for s in sources if "/test/" in s or "/.pio/build/" in s or "examples" in s])
        self.assertEqual(defines, ["-DCOMUNE=1", "-DVELOCITA=3", "-DPORTIERE"])

    def test_library_with_a_space_in_its_folder(self):
        # PlatformIO names the folders of lib_deps after the library ("Adafruit BNO055"): make
        # cannot take that path, so the build uses a copy in build/librerie/ of the controller.
        base = os.path.join(self.root, "controllers", "robot")
        _, includes, sources, _ = sketches.project_build("robot", self.root, env={}, base=base)
        self.assertIn("build/librerie/Adafruit_BNO055", includes)
        self.assertIn("build/librerie/Adafruit_BNO055/Adafruit_BNO055.cpp", sources)
        self.assertTrue(os.path.isfile(os.path.join(base, "build", "librerie", "Adafruit_BNO055", "Adafruit_BNO055.h")))

    def test_sources_with_the_same_name(self):
        # src/motori/pins.cpp (the core has pins.cpp) and two movement.cpp: Webots builds every
        # object into one folder by file name, so the others are built through a wrapper.
        os.makedirs(os.path.join(self.root, "libraries", "arduino_sim"))
        shutil.copy(os.path.join(ROOT, "libraries", "arduino_sim", "sketch.mk"),
                    os.path.join(self.root, "libraries", "arduino_sim"))
        self.assertIn("pins", sketches.core_source_names(self.root))
        write(os.path.join(self.dir, "src", "motori", "pins.cpp"), '#include "pins_motori.h"\n')
        write(os.path.join(self.dir, "src", "a", "movement.cpp"), "")
        write(os.path.join(self.dir, "src", "b", "movement.cpp"), "")
        base = os.path.join(self.root, "controllers", "robot")
        os.makedirs(base)
        _, _, sources, _ = sketches.project_build("robot", self.root, env={}, base=base)
        names = [os.path.basename(x) for x in sources]
        self.assertEqual(len(names), len(set(names)), names)
        self.assertIn("../../sketches/robot/src/a/movement.cpp", sources)
        self.assertIn("build/sorgenti/src_b_movement.cpp", sources)
        self.assertIn("build/sorgenti/src_motori_pins.cpp", sources)
        with open(os.path.join(base, "build", "sorgenti", "src_motori_pins.cpp"), encoding="utf-8") as f:
            self.assertIn('#include "../../../../sketches/robot/src/motori/pins.cpp"', f.read())
        mtime = os.path.getmtime(os.path.join(base, "build", "sorgenti", "src_motori_pins.cpp"))
        os.utime(os.path.join(base, "build", "sorgenti", "src_motori_pins.cpp"), (mtime - 100, mtime - 100))
        sketches.project_build("robot", self.root, env={}, base=base)  # unchanged: not rewritten
        self.assertEqual(os.path.getmtime(os.path.join(base, "build", "sorgenti", "src_motori_pins.cpp")), mtime - 100)

    def test_import_camera_scripts(self):
        # openmv/ of the robot's project: its main.py runs on the simulated camera.
        project = os.path.join(self.root, "fuori", "Robot1")
        shutil.copytree(self.dir, project)
        write(os.path.join(project, "openmv", "main.py"), "# camera\n")
        write(os.path.join(project, "openmv", "Prove", "main.py"), "# prova\n")
        write(os.path.join(project, "openmv", "foto.jpg"), "x")
        write(os.path.join(project, ".claude", "x.md"), "x")
        sketches.import_project("robot1", project, self.root)
        self.assertEqual(self.read("openmv", "robot1", "main.py"), "# camera\n")
        self.assertEqual(self.read("openmv", "robot1_prove", "main.py"), "# prova\n")
        self.assertFalse(os.path.exists(os.path.join(self.root, "openmv", "robot1", "foto.jpg")))
        self.assertFalse(os.path.exists(os.path.join(self.root, "sketches", "robot1", ".claude")))
        self.assertFalse(os.path.exists(os.path.join(self.root, "sketches", "robot1", "openmv")))
        write(os.path.join(project, "openmv", "main.py"), "# camera 2\n")
        sketches.import_project("robot1", project, self.root, replace=True)
        self.assertEqual(self.read("openmv", "robot1", "main.py"), "# camera 2\n")
        # A script of the simulator with that name is never overwritten.
        write(os.path.join(self.root, "openmv", "minimo", "main.py"), "# del simulatore\n")
        with self.assertRaises(UserError):
            sketches.import_project("minimo", project, self.root)
        self.assertEqual(self.read("openmv", "minimo", "main.py"), "# del simulatore\n")
        self.assertFalse(os.path.exists(os.path.join(self.root, "sketches", "minimo")))

    def test_controller(self):
        sketches.ensure_controller("robot", self.root)
        folder = os.path.join(self.root, "controllers", "robot")
        self.assertEqual(self.read("controllers", "robot", "Makefile"),
                         "SKETCH = robot\nPROJECT = platformio\nBOARD = TEENSY41\ninclude ../../libraries/arduino_sim/sketch.mk\n")
        self.assertEqual(os.listdir(folder), ["Makefile"])

    def test_an_ino_that_becomes_a_project(self):
        # The .cpp written for the .ino goes away with it; a .cpp of the team stays.
        sketches.ensure_controller("esempio", self.root)
        folder = os.path.join(self.root, "controllers", "esempio")
        self.assertTrue(os.path.isfile(os.path.join(folder, "esempio.cpp")))
        os.remove(os.path.join(self.root, "sketches", "esempio", "esempio.ino"))
        write(os.path.join(self.root, "sketches", "esempio", "platformio.ini"), "[platformio]\n")
        write(os.path.join(self.root, "sketches", "esempio", "src", "main.cpp"), "#include <Arduino.h>\n")
        self.assertTrue(sketches.ensure_controller("esempio", self.root))
        self.assertEqual(os.listdir(folder), ["Makefile"])

    def test_flags(self):
        flags = sketches.sketch_flags("robot", self.root, env={}, base=self.root).split()
        self.assertEqual(flags[:4], ["-DARDUINO_SIM_BOARD_TEENSY41", "-DCOMUNE=1", "-DVELOCITA=3", "-DPORTIERE"])
        self.assertIn("-Isketches/robot/include", flags)
        for path in ("sketches/robot/src/main.cpp", "sketches/robot/src/strategia/attacco.cpp", "sketches\\robot\\src\\main.cpp"):
            self.assertEqual(sketches.sketch_of_path(path), "robot", path)
        self.assertEqual(sketches.sketch_of_path("sketches/esempio/esempio.ino"), "esempio")
        self.assertEqual(sketches.sketch_of_path("esempio"), "esempio")

    def test_import(self):
        project = os.path.join(self.root, "fuori", "robot_vero")
        shutil.copytree(self.dir, project)
        shutil.rmtree(os.path.join(project, ".pio", "libdeps"))
        path = sketches.import_project("vero", project, self.root)
        copy = os.path.join(self.root, "sketches", "vero")
        self.assertEqual(path, os.path.join(copy, "src", "main.cpp"))
        self.assertTrue(os.path.isfile(os.path.join(copy, "lib", "Motori", "src", "Motori.cpp")))
        for gone in (".pio", "test"):
            self.assertFalse(os.path.exists(os.path.join(copy, gone)), gone)
        self.assertTrue(sketches.is_sketch_controller("vero", self.root))
        with self.assertRaises(UserError):
            sketches.import_project("vero", project, self.root)  # it exists: only with replace
        os.remove(os.path.join(project, "src", "strategia", "attacco.cpp"))
        sketches.import_project("vero", project, self.root, replace=True)
        self.assertFalse(os.path.exists(os.path.join(copy, "src", "strategia", "attacco.cpp")))
        for bad in (os.path.join(self.root, "fuori"), os.path.join(self.root, "nessuna")):
            with self.assertRaises(UserError):
                sketches.import_project("altro", bad, self.root)
        with self.assertRaises(UserError):
            sketches.import_project("esempio", project, self.root, replace=True)  # an .ino sketch
        # A failed update leaves the sketch as it was (it used to delete it).
        empty = os.path.join(self.root, "fuori", "vuoto")
        os.makedirs(os.path.join(empty, "src"))
        shutil.copy2(os.path.join(project, "platformio.ini"), empty)
        write(os.path.join(empty, "src", "note.txt"), "x")
        with self.assertRaises(UserError):
            sketches.import_project("vero", empty, self.root, replace=True)
        self.assertTrue(os.path.isfile(os.path.join(copy, "src", "main.cpp")))
        self.assertIn("vero", sketches.list_sketches(self.root))
        with self.assertRaises(UserError):
            sketches.import_project(None, project, self.root)  # no name: a clear error, not a TypeError


class LibrariesTest(TempRoot):
    """Libraries of librerie/ and ICARO_LIBRERIE found from the #include lines of a sketch."""

    def setUp(self):
        super().setUp()
        lib = os.path.join(self.root, "librerie")
        # 1.5 layout: headers in src/, every source under it; examples are never built.
        write(os.path.join(lib, "Foo", "library.properties"), "name=Foo\n")
        write(os.path.join(lib, "Foo", "src", "Foo.h"), '#include <Bar.h>\n#include "Foo.h"\n')
        write(os.path.join(lib, "Foo", "src", "Foo.cpp"), '#include "Foo.h"\n#include <Only.h>\n')  # sources count
        write(os.path.join(lib, "Only", "Only.h"))
        write(os.path.join(lib, "Foo", "src", "deep", "more.c"), "")
        write(os.path.join(lib, "Foo", "examples", "uso", "uso.cpp"), "#include <Unused.h>\n")
        # 1.0 layout: the folder and utility/; extras are never built.
        write(os.path.join(lib, "Bar", "Bar.h"), '#include "utility/inner.h"\n')
        write(os.path.join(lib, "Bar", "Bar.cpp"), "#include <Bar.h>\n")
        write(os.path.join(lib, "Bar", "utility", "inner.h"), "#include <Deep.h>\n")
        write(os.path.join(lib, "Bar", "utility", "inner.cpp"), "")
        write(os.path.join(lib, "Bar", "extras", "tool.cpp"), "")
        write(os.path.join(lib, "Deep", "Deep.h"))
        write(os.path.join(lib, "Unused", "Unused.h"))
        write(os.path.join(lib, "Unused", "Unused.cpp"))
        # A header in two libraries: the one named like it wins.
        write(os.path.join(lib, "Alt", "Foo.h"))
        # A core header in a library: the core's is used.
        write(os.path.join(lib, "Wire", "Wire.h"))
        write(os.path.join(lib, "Wire", "Wire.cpp"))
        write(os.path.join(self.root, "libraries", "arduino_sim", "Wire.h"))
        self.extra = os.path.join(self.root, "altre")
        write(os.path.join(self.extra, "Extra", "Extra.h"))
        write(os.path.join(self.extra, "Extra", "Extra.cpp"))
        self.sketch('#include <Wire.h>\n#include "Foo.h"\n// #include <Unused.h>\n/*\n#include <Unused.h>\n */\n'
                    'const char *s = "/*";\n#include <math.h>\n')

    def sketch(self, text):
        write(os.path.join(self.root, "sketches", "esempio", "esempio.ino"), text)

    def names(self, env=None, notes=None):
        return [lib.name for lib in sketches.sketch_libraries("esempio", self.root, env or {}, notes)]

    def test_found_from_the_includes(self):
        notes = []
        self.assertEqual(self.names(notes=notes), ["Foo", "Only", "Bar", "Deep"])
        self.assertEqual(len(notes), 1)
        self.assertIn("Foo.h", notes[0])

    def test_build_paths_from_the_controller(self):
        base = os.path.join(self.root, "controllers", "esempio")
        includes, sources = sketches.library_build("esempio", self.root, {}, base)
        self.assertEqual(includes, ["../../librerie/Foo/src", "../../librerie/Only", "../../librerie/Bar",
                                    "../../librerie/Deep"])
        self.assertEqual(sources, ["../../librerie/Foo/src/Foo.cpp", "../../librerie/Foo/src/deep/more.c",
                                   "../../librerie/Bar/Bar.cpp", "../../librerie/Bar/utility/inner.cpp"])

    def test_more_folders_from_the_environment(self):
        self.sketch("#include <Extra.h>\n")
        self.assertEqual(self.names(), [])
        env = {sketches.LIBRARIES_ENV: os.pathsep.join(["", self.extra])}
        self.assertEqual(self.names(env), ["Extra"])
        # librerie/ comes first.
        write(os.path.join(self.root, "librerie", "Extra", "Extra.h"))
        libs = sketches.sketch_libraries("esempio", self.root, env)
        self.assertEqual(libs[0].folder, os.path.join(self.root, "librerie", "Extra"))

    def test_sketch_headers_win(self):
        write(os.path.join(self.root, "sketches", "esempio", "Foo.h"))
        self.sketch('#include "Foo.h"\n')
        self.assertEqual(self.names(), [])

    def test_path_make_cannot_take(self):
        spaced = os.path.join(self.root, "con spazi")
        write(os.path.join(spaced, "Extra", "Extra.h"))
        self.sketch("#include <Extra.h>\n")
        # A library in a folder make cannot take is built from a copy (build/librerie/)...
        includes, _ = sketches.library_build("esempio", self.root, {sketches.LIBRARIES_ENV: spaced}, self.root)
        self.assertEqual(includes, ["build/librerie/Extra"])
        # ...a file name it cannot take inside the library stays an error.
        write(os.path.join(spaced, "Extra", "due parole.cpp"))
        with self.assertRaises(UserError):
            sketches.library_build("esempio", self.root, {sketches.LIBRARIES_ENV: spaced}, self.root)
        with self.assertRaises(UserError):
            sketches.library_build("nessuno", self.root, {}, self.root)

    def test_flags_for_make_unit(self):
        write(os.path.join(self.root, "sketches", "esempio", "sketch.yaml"), "default_fqbn: teensy:avr:teensy41\n")
        self.assertEqual(sketches.sketch_flags("esempio", self.root, {}, self.root),
                         "-DARDUINO_SIM_BOARD_TEENSY41 -isystem librerie/Foo/src -isystem librerie/Only "
                         "-isystem librerie/Bar -isystem librerie/Deep")
        self.sketch("void setup() {}\n")
        self.assertEqual(sketches.sketch_flags("esempio", self.root, {}, self.root), "-DARDUINO_SIM_BOARD_TEENSY41")

    def test_command_line_for_sketch_mk(self):
        script = os.path.join(ROOT, "scripts", "sketches.py")
        env = dict(os.environ)
        env.pop(sketches.LIBRARIES_ENV, None)
        out = subprocess.run([sys.executable, script, "--libraries", "prova_bno055"], capture_output=True, text=True,
                             cwd=os.path.join(ROOT, "controllers", "prova_bno055"), env=env)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout.split()[0], sketches.LIBRARY_OUTPUT)
        out = subprocess.run([sys.executable, script, "--libraries", "nessuno"], capture_output=True, text=True,
                             env=env)
        self.assertEqual((out.returncode, out.stdout.strip()), (1, sketches.LIBRARY_ERROR))
        self.assertIn("nessuno", out.stderr)


@unittest.skipIf(os.name == "nt" or not shutil.which("make"), "make of a Unix shell (the logic is the same everywhere)")
class SketchMkLibrariesTest(unittest.TestCase):
    """sketch.mk looks for libraries only for a controller that runs a sketch of sketches/:
    teensy_vuoto (its own .cpp, no sketch) must build with libraries in librerie/, and with
    librerie/README.md alone (the make 3.81 of macOS matched it with librerie/*/)."""

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        write(os.path.join(self.root, "libraries", "arduino_sim", "sketch.mk"),
              open(os.path.join(ROOT, "libraries", "arduino_sim", "sketch.mk"), encoding="utf-8").read())
        # Webots' Makefile.include, reduced to printing what sketch.mk gives it.
        write(os.path.join(self.root, "webots", "resources", "Makefile.include"),
              "all:\n\t@echo INCLUDE=$(INCLUDE)\n")
        write(os.path.join(self.root, "librerie", "README.md"), "librerie\n")
        write(os.path.join(self.root, "librerie", "Foo", "Foo.h"))

    def make(self, controller, sketch):
        write(os.path.join(self.root, "controllers", controller, "Makefile"),
              "SKETCH = %s\ninclude ../../libraries/arduino_sim/sketch.mk\n" % sketch)
        # A fake Python for scripts/sketches.py --libraries: the answer of a sketch with Foo.
        return subprocess.run(["make", "--no-print-directory", "-C", os.path.join(self.root, "controllers", controller),
                               "WEBOTS_HOME_PATH=" + os.path.join(self.root, "webots"),
                               "PYTHON=echo ICARO_LIBRARIES -Ifake/Foo"],
                              capture_output=True, text=True)

    def test_controller_without_a_sketch(self):
        out = self.make("teensy_vuoto", "teensy_vuoto")
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertNotIn("-Ifake/Foo", out.stdout)

    def test_sketch_gets_its_libraries(self):
        write(os.path.join(self.root, "sketches", "esempio", "esempio.ino"), "#include <Foo.h>\n")
        out = self.make("esempio", "esempio")
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertIn("-Ifake/Foo", out.stdout)


class WiringFieldTest(unittest.TestCase):
    def setUp(self):
        self.fields = robots.proto_fields()

    def test_configurable(self):
        allowed = robots.configurable(self.fields)
        self.assertEqual(allowed["wiring"]["type"], "MFString")
        self.assertNotIn("controllerArgs", allowed)
        default = allowed["wiring"]["default"]
        self.assertGreater(len(default), 10)
        self.assertTrue(all(isinstance(line, str) for line in default))
        self.assertEqual(robots.wiring_problems(default, {}, self.fields), [])

    def test_format(self):
        self.assertEqual(robots.format_value("MFString", ["kicker = 17", "led 0 = 13 # rosso"]),
                         '["kicker = 17" "led 0 = 13 # rosso"]')
        self.assertEqual(robots.format_value("MFString", []), "[]")
        for bad in ("kicker = 17", ["a\"b"], ["a;b"], ["a|b"], ["a\\b"], ["a\nb"], [3], ["x" * 201],
                    ["k"] * (robots.MAX_LIST + 1)):
            with self.assertRaises(UserError, msg=repr(bad)):
                robots.format_value("MFString", bad)

    def test_devices_the_robot_has(self):
        problems = robots.wiring_problems(["encoder 3 = a=50 b=51", "led 1 = 42", "ir 0-15 = " + " ".join(
            str(p) for p in range(24, 40))], {"wheelAngles": [0, 120, 240], "ledColors": [[1, 0, 0]]}, self.fields)
        self.assertEqual(problems, ["riga 1 (encoder 3 = a=50 b=51): il robot ha 3 encoder (da 0 a 2)",
                                    "riga 2 (led 1 = 42): il robot ha 1 LED (da 0 a 0)"])
        self.assertEqual(robots.wiring_problems(["led 0 = 13"], {"ledColors": []}, self.fields),
                         ["riga 1 (led 0 = 13): il robot non ha LED"])
        # Syntax errors come first, alone.
        self.assertEqual(len(robots.wiring_problems(["kicker = 99", "led 5 = 13"], {}, self.fields)), 1)

    def test_check_config(self):
        robots.check_config({"wiring": ["kicker = 33", "led 0 = 13"]}, self.fields)
        with self.assertRaises(UserError) as e:
            robots.check_config({"wiring": ["kicker = 99"]}, self.fields)
        self.assertIn("wiring: riga 1", str(e.exception))
        with self.assertRaises(UserError):
            robots.check_config({"wiring": ["led 0 = 13"], "ledColors": []}, self.fields)
        with self.assertRaises(UserError):
            robots.check_config({"controllerArgs": ["x"]}, self.fields)

    def test_written_into_a_world_and_read_back(self):
        lines = ["kicker = 33", "dribbler = servo=36 # ESC", "button = 12 start"]
        world = robots.set_fields(WORLD, {"wiring": lines}, self.fields, "Y1")
        self.assertIn('  wiring ["kicker = 33" "dribbler = servo=36 # ESC" "button = 12 start"]', world)
        line = [x for x in world.split("\n") if x.startswith("  wiring")][0]
        self.assertEqual(robots.parse_value("MFString", robots._split_comment(line.split(None, 1)[1])[0]), lines)
        # Set again: the old line is replaced, not repeated.
        again = robots.set_fields(world, {"wiring": ["kicker = 17"]}, self.fields, "Y1")
        self.assertEqual(again.count("  wiring"), 1)

    def test_comment_after_a_quoted_hash(self):
        self.assertEqual(robots._split_comment('["a # b" "c"]  # note'), ('["a # b" "c"]', "note"))
        self.assertEqual(robots._split_comment("1.5  # [knob] kg"), ("1.5", "[knob] kg"))
        self.assertEqual(robots._split_comment('"x"'), ('"x"', ""))
