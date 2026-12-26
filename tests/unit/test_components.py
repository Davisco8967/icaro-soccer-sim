"""Unit tests for scripts/components.py: the electronic components of the robot builder, their
slots in a robot configuration (scripts/robots.py) and the microcontrollers as boards of the
simulated core (boards_custom.h). No Webots needed; the header test needs g++."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import boards  # noqa: E402
import components  # noqa: E402
import robots  # noqa: E402
from components import ComponentError  # noqa: E402
from sketches import UserError  # noqa: E402

SOLENOID = {"tipo": "solenoide", "nome": "Prova", "parametri": {"forza": 90, "corsa": 0.03, "ricarica": 1.5}}
MOTOR = {"tipo": "motore", "parametri": {"coppia_stallo": 0.3, "velocita_vuoto": 50, "corrente_stallo": 3.0,
                                         "impulsi_giro": 1200}}
DRIVER = {"tipo": "driver_motori", "parametri": {"interfaccia": "in1_in2", "corrente_max": 1.5}}
MUX8 = {"tipo": "multiplexer", "parametri": {"canali": 8}}
BOARD = {"tipo": "microcontrollore", "nome": "Scheda di prova", "parametri": {
    "pin_digitali": 30, "pin_analogici": [20, 21, 22], "pin_pwm": [2, 3, 29], "i2c": [{"wire": 0, "sda": 4, "scl": 5}],
    "risoluzione_adc": 12, "risoluzione_pwm": 10, "vref": 3.3, "eeprom": 512, "f_cpu": 48000000,
    "led_builtin": 7, "macro": ["ARDUINO_PROVA"], "fqbn": "vendor:arch:prova", "platformio": "prova_pio"}}


class Folder(unittest.TestCase):
    """A componenti/ folder in a temporary directory, used by robots.py too."""

    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.saved_folder = robots.COMPONENTS[0]
        robots.COMPONENTS[0] = self.folder
        for cid, data in (("sol", SOLENOID), ("mot", MOTOR), ("drv", DRIVER), ("mux8", MUX8)):
            components.save(cid, data, self.folder)
        self.fields = robots.proto_fields()

    def tearDown(self):
        robots.COMPONENTS[0] = self.saved_folder
        shutil.rmtree(self.folder)


class ShippedTest(unittest.TestCase):
    def test_every_file_of_componenti_is_right(self):
        found = components.list_all()
        self.assertTrue(found)
        self.assertEqual([c for c in found if "errore" in c], [])
        self.assertIn("nano", [b["id"] for b in components.boards()])


class FormatTest(Folder):
    def bad(self, data, cid="x", text=None):
        with self.assertRaises(ComponentError) as cm:
            components.check_component(data, cid)
        if text:
            self.assertIn(text, str(cm.exception))

    def test_errors_in_italian(self):
        self.bad({"tipo": "razzo"}, text="tipo sconosciuto")
        self.bad({"tipo": "solenoide", "parametri": {"potenza": 1}}, text="parametri sconosciuti")
        self.bad({"tipo": "solenoide", "parametri": {"forza": -1}}, text="maggiore di zero")
        self.bad({"tipo": "multiplexer", "parametri": {}}, text="manca il parametro canali")
        self.bad({"tipo": "multiplexer", "parametri": {"canali": 12}}, text="una tra")
        self.bad(dict(SOLENOID, formato=2), text="formato")
        self.bad(dict(SOLENOID, colore="rosso"), text="chiavi sconosciute")
        board = json.loads(json.dumps(BOARD))
        board["parametri"]["pin_pwm"] = [2, 31]
        self.bad(board, "prova", text="il pin 31 non esiste")
        self.bad(BOARD, "teensy41", text="già una scheda")
        board = json.loads(json.dumps(BOARD))
        board["parametri"]["pin_digitali"] = 65
        self.bad(board, "prova", text="da 1 a 64")
        with self.assertRaises(ComponentError):
            components.check_id("Nome Brutto")

    def test_import(self):
        cid, data = components.parse_import(json.dumps(SOLENOID), "Mio-Solenoide.JSON")
        self.assertEqual(cid, "mio_solenoide")
        components.save(cid, data, self.folder)
        self.assertEqual(components.load("mio_solenoide", self.folder)["parametri"]["forza"], 90)
        with self.assertRaises(ComponentError):  # same name again
            components.save(cid, data, self.folder)
        components.save(cid, dict(data, nome="Nuovo"), self.folder, replace=True)
        self.assertEqual(components.load(cid, self.folder)["nome"], "Nuovo")
        self.assertEqual(components.parse_import(json.dumps(dict(SOLENOID, id="altro")))[0], "altro")
        with self.assertRaises(ComponentError):
            components.parse_import("{non json", "a.json")
        components.delete(cid, self.folder)
        self.assertNotIn(cid, [c["id"] for c in components.list_all(self.folder)])

    def test_a_wrong_file_is_listed_with_its_error(self):
        with open(os.path.join(self.folder, "rotto.json"), "w", encoding="utf-8") as f:
            f.write('{"tipo": "solenoide", "parametri": {"forza": "tanta"}}')
        rotto = [c for c in components.list_all(self.folder) if c["id"] == "rotto"][0]
        self.assertIn("forza", rotto["errore"])


class SlotsTest(Folder):
    def test_fields_of_the_slots(self):
        fields = components.fields_of({"kicker": "sol", "motori": "mot", "driver_motori": "drv"}, self.folder)
        self.assertEqual((fields["kickerForce"], fields["kickerStroke"], fields["kickerRecharge"]), (90, 0.03, 1.5))
        self.assertEqual((fields["motorStallTorque"], fields["encoderCountsPerTurn"]), (0.3, 1200))
        # Driver limit 1.5 A, stall 3 A: half the stall torque.
        self.assertAlmostEqual(fields["motorMaxTorque"], 0.15)
        self.assertNotIn("kickerMass", fields)  # not in the datasheet: the PROTO default stays
        dribbler = components.fields_of({"dribbler": "mot"}, self.folder)
        self.assertEqual(sorted(dribbler), ["dribblerNoLoadSpeed", "dribblerStallCurrent", "dribblerStallTorque"])

    def test_a_field_by_hand_wins(self):
        values = robots.expand({"componenti": {"kicker": "sol"}, "kickerForce": 120, "mass": 1.3})
        self.assertEqual((values["kickerForce"], values["kickerStroke"], values["mass"]), (120, 0.03, 1.3))
        self.assertNotIn("componenti", values)

    def test_wrong_slots(self):
        with self.assertRaises(ComponentError) as cm:
            components.check_slots({"kicker": "mot"}, self.folder)
        self.assertIn("kicker vuole un solenoide", str(cm.exception))
        for slots in ({"razzo": "sol"}, {"kicker": "manca"}, {"kicker": 3}, ["sol"]):
            with self.assertRaises(ComponentError):
                components.check_slots(slots, self.folder)

    def test_wiring_against_driver_and_multiplexer(self):
        config = {"componenti": {"driver_motori": "drv", "multiplexer": "mux8"}}
        lines = ["motor 0 = in1=2 in2=3", "motor 1 = pwm=4 dir=5", "line 0-7 = mux s0=20 s1=21 s2=22 sig=A0",
                 "line 8-15 = mux s0=23 s1=24 s2=25 s3=26 sig=A1"]
        errors = components.check_wiring_components(lines, config, self.folder)
        self.assertEqual(len(errors), 2)
        self.assertTrue(errors[0].startswith("riga 2 (motor 1 = pwm=4 dir=5): il driver drv vuole in1= in2="))
        self.assertTrue(errors[1].startswith("riga 4 ") and "ha 8 canali" in errors[1])

    def test_configuration_with_components(self):
        config = {"componenti": {"kicker": "sol"}}
        self.assertEqual(robots.check_config(config, self.fields), config)
        with self.assertRaises(UserError):  # the default wiring has pwm= dir= motors
            robots.check_config({"componenti": {"driver_motori": "drv"}}, self.fields)
        # A value by hand equal to the PROTO default, different from the component: it stays.
        default_force = {f["name"]: f["default"] for f in self.fields}["kickerForce"]
        kept = robots.only_changes({"componenti": {"kicker": "sol"}, "kickerForce": default_force}, self.fields)
        self.assertEqual(kept["kickerForce"], default_force)
        self.assertEqual(robots.only_changes({"componenti": {}}, self.fields), {})

    def test_world_gets_the_fields(self):
        world = "#VRML_SIM R2027a utf8\nDEF Y1 IcaroRobot {\n  name \"y1\"\n}\n"
        out = robots.set_fields(world, {"componenti": {"kicker": "sol"}, "mass": 1.3}, self.fields, "Y1")
        self.assertIn("  kickerForce 90\n", out)
        self.assertIn("  mass 1.3\n", out)
        self.assertNotIn("componenti", out)


class BoardTest(Folder):
    def setUp(self):
        super().setUp()
        components.save("prova", BOARD, self.folder)

    def test_listed_with_the_boards_of_the_header(self):
        found = {b["id"]: b for b in boards.boards(folder=self.folder)}
        self.assertEqual(sorted(found), ["prova", "teensy40", "teensy41"])
        self.assertEqual((found["prova"]["macro"], found["prova"]["digital_pins"]), ("PROVA", 30))

    def test_fqbn_and_platformio_names(self):
        self.assertEqual(boards.board_of_fqbn("arduino:avr:nano"), "nano")
        self.assertEqual(boards.board_of_fqbn("nanoatmega328"), "nano")
        self.assertEqual(boards.board_of_fqbn("nano"), "nano")
        self.assertIsNone(boards.board_of_fqbn("arduino:avr:mega"))

    def test_wiring_on_the_board_of_the_robot(self):
        self.assertEqual(robots.wiring_board({}), "teensy41")
        self.assertEqual(robots.wiring_board({"componenti": {"microcontrollore": "nano"}}), "nano")
        self.assertEqual(boards.check_wiring(["ball = A7", "kicker = 2"], "nano"), [])
        self.assertIn("il pin 24 non esiste sulla Arduino Nano", boards.check_wiring(["led 0 = 24"], "nano")[0])
        self.assertIn("A8 non esiste", boards.check_wiring(["ball = A8"], "nano")[0])

    @unittest.skipUnless(shutil.which("g++"), "g++ not found")
    def test_header_builds_and_gives_the_board(self):
        timed = json.loads(json.dumps(BOARD))
        timed["parametri"]["tempi"] = {k: 1000 + i for i, k in enumerate(components.COSTS)}
        components.save("lenta", timed, self.folder)
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        # boards.h and core_macros.h next to the header, so __has_include finds this one.
        for name in ("boards.h", "core_macros.h"):
            shutil.copy(os.path.join(ROOT, "libraries", "arduino_sim", name), tmp)
        components.write_header(self.folder, os.path.join(tmp, "boards_custom.h"))
        self.assertFalse(components.write_header(self.folder, os.path.join(tmp, "boards_custom.h")))  # unchanged
        src = os.path.join(tmp, "main.cpp")
        with open(src, "w", encoding="utf-8") as f:
            f.write('#include "boards.h"\n#include <cstdio>\n'
                    "int main() {\n"
                    "#ifndef ARDUINO_PROVA\n  return 3;\n#endif\n"
                    "  const auto &b = arduinosim::board();\n"
                    '  std::printf("%s %d %d %d %d %d %d %.1f %d %lu %d %u\\n", b.id, b.digitalPins, b.analogCount,'
                    " int(A2), LED_BUILTIN, int(digitalPinHasPWM(29)), int(digitalPinHasPWM(4)), b.vref,"
                    " b.real ? 1 : 0, (unsigned long)F_CPU, b.i2c[0].sda, b.costs.analogReadNs);\n"
                    "  return 0;\n}\n")
        for macro, want in (("PROVA", "prova 30 3 22 7 1 0 3.3 0 48000000 4 0"),
                            ("LENTA", "lenta 30 3 22 7 1 0 3.3 1 48000000 4 1004")):
            exe = os.path.join(tmp, "main_" + macro)
            subprocess.run(["g++", "-std=c++17", "-Wall", "-Wextra", "-Werror", "-DARDUINO_SIM_BOARD_" + macro,
                            "-o", exe, src], check=True)
            out = subprocess.run([exe], check=True, stdout=subprocess.PIPE, universal_newlines=True).stdout
            self.assertEqual(out.strip(), want)


CHIP = {"tipo": "dispositivo_i2c", "parametri": {"indirizzo": "0x60", "registri": [
    {"registro": "0x02", "grandezza": "direzione_oraria", "formato": "u16be", "scala": 10},
    {"registro": 30, "nome": "calibrazione", "valore": 255, "scrivibile": True}]}}


class I2cDeviceTest(Folder):
    """Chips described by their registers (fase 39): the file, the line of the field i2cDevices,
    the "sensor" lines of the wiring."""

    def setUp(self):
        super().setUp()
        components.save("bussola", CHIP, self.folder)

    def test_the_line_for_the_robot(self):
        self.assertEqual(components.device_lines(["bussola", "bussola"], self.folder), [
            "bussola width=1 bit7=0 period=0.0 boot=0.0 0x02=direzione_oraria:u16be:10.0:0.0:0 0x1e=255.0:u8:1.0:0.0:0:rw"])

    def test_wrong_tables(self):
        def check(registers=None, **params):
            data = json.loads(json.dumps(CHIP))
            data["parametri"].update(params)
            if registers is not None:
                data["parametri"]["registri"] = registers
            components.check_component(data, "x")

        check()
        good = {"registro": "0x02", "grandezza": "palla"}
        for registers, text in (
                ([], "lista"), ("0x02", "lista"), ([3], "oggetto"), ([{}], "manca"), ([dict(good, colore=1)], "colore"),
                ([dict(good, registro="due")], "indirizzo"), ([dict(good, registro=256)], "0xff"), ([dict(good, registro=True)], "indirizzo"),
                ([{"registro": 1}], "grandezza"), ([dict(good, valore=1)], "grandezza"), ([dict(good, grandezza="nord")], "sconosciuta"),
                ([dict(good, formato="u9")], "formato"), ([dict(good, scala=float("nan"))], "numero"), ([dict(good, sposta=8)], "sposta"),
                ([dict(good, scrivibile=True)], "scrivibile"), ([dict(good, numero=1)], "numero"), ([{"registro": 1, "valore": "x"}], "numero"),
                ([dict(good, formato="u16be"), {"registro": 3, "valore": 0}], "sovrappongono"),
                ([dict(good, registro=255, formato="u16be")], "ultimo registro"), ([good] * 65, "64")):
            with self.assertRaises(ComponentError, msg=registers) as cm:
                check(registers)
            self.assertIn(text, str(cm.exception), registers)
        for address in ("0x07", "0x78", "", None, 3.5, True):
            with self.assertRaises(ComponentError, msg=address):
                check(indirizzo=address)
        with self.assertRaises(ComponentError):  # 8 bits in registers of 16
            check(byte_per_registro=2, registri=[dict(good, formato="u8")])
        check(byte_per_registro=2, registri=[good, dict(good, registro=3)])

    def test_formats_and_quantities_are_those_of_the_model(self):
        with open(os.path.join(ROOT, "libraries", "sim_models", "i2c_table.h"), encoding="utf-8") as f:
            model = f.read()
        import re
        found = {n: many == "true" for n, many in re.findall(r'\{"(\w+)", (true|false)\}', model)}
        self.assertEqual(found, {n: bool(q[2]) for n, q in components.QUANTITIES.items()})

    def test_wiring_and_robot(self):
        config = {"wiring": ["sensor = bussola i2c=0x60", "sensor = Bussola i2c=0x61"]}
        self.assertEqual(robots.wiring_problems(config["wiring"], config, self.fields), [])
        world = 'DEF R IcaroRobot {\n  name "a"\n}\n'
        out = robots.set_fields(world, config, self.fields)
        self.assertEqual(out.count('i2cDevices ["bussola width=1'), 1)
        self.assertNotIn("i2cDevices", robots.set_fields(world, {"mass": 1.3}, self.fields))
        for line, text in (("sensor = manca i2c=0x60", "manca"), ("sensor = sol i2c=0x60", "non un dispositivo")):
            errors = robots.wiring_problems([line], {}, self.fields)
            self.assertTrue(errors and text in errors[0], errors)
        # A measure of a sensor that the robot does not have.
        data = json.loads(json.dumps(CHIP))
        data["parametri"]["registri"] = [{"registro": 0, "grandezza": "distanza", "numero": 9}]
        components.save("sonar", data, self.folder)
        errors = robots.wiring_problems(["sensor = sonar i2c=0x70"], {}, self.fields)
        self.assertTrue(errors and "ultrasonic 9" in errors[0], errors)

    def test_many_registers_fit_in_a_robot(self):
        # The line of a chip with every register it may have: longer than a line typed by hand.
        data = json.loads(json.dumps(CHIP))
        data["parametri"]["registri"] = [{"registro": k, "grandezza": "direzione_oraria", "scala": 0.7083333} for k in range(64)]
        components.save("lungo", data, self.folder)
        out = robots.set_fields('DEF R IcaroRobot {\n}\n', {"wiring": ["sensor = lungo i2c=0x10"]}, self.fields)
        self.assertIn("0x3f=direzione_oraria", out)
        self.assertNotIn("i2cDevices", robots.configurable(self.fields))  # not a field of the form

    def test_a_chip_in_use_is_seen(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder)
        robots.save_config("rob", {"wiring": ["sensor = bussola i2c=0x60"]}, self.fields, folder)
        self.assertEqual(robots.configs_using_component("bussola", folder), ["rob"])
        self.assertEqual(robots.configs_using_component("sol", folder), [])

    def test_world_of_the_test_has_the_shipped_files(self):
        with open(os.path.join(ROOT, "worlds", "test_devices.wbt"), encoding="utf-8") as f:
            world = f.read()
        for line in components.device_lines(["cmps12", "ina219"]):
            self.assertIn('"%s"' % line, world, "worlds/test_devices.wbt: i2cDevices is not what componenti/ gives")

    def test_warnings_for_pins_that_cannot(self):
        warn = boards.wiring_warnings(["pot 0 = 2", "pot 1 = A3", "motor 0 = pwm=30 dir=6", "motor 1 = pwm=3 dir=7"])
        self.assertEqual(len(warn), 2)
        self.assertIn("pin 2", warn[0])
        self.assertIn("pin 30", warn[1])
        default = {f["name"]: f["default"] for f in self.fields}["wiring"]
        self.assertEqual(boards.wiring_warnings(default), [])


class FormTest(unittest.TestCase):
    """What the app's component editor reads: inputs, the fields a type sets, Italian errors."""

    def test_inputs(self):
        self.assertEqual(components.input_of("multiplexer", "canali"), {"kind": "choice", "choices": [8, 16]})
        self.assertEqual(components.input_of("microcontrollore", "pin_digitali")["kind"], "int")
        self.assertEqual(components.input_of("solenoide", "forza")["kind"], "number")
        self.assertEqual(components.input_of("microcontrollore", "i2c")["kind"], "i2c")
        for kind in components.PARAMS:
            for p in components.param_list(kind):
                self.assertIn(p["input"]["kind"], ("number", "int", "choice", "pins", "i2c", "names", "text", "costs", "registers"), p)

    def test_used_fields(self):
        self.assertEqual(components.used_fields("solenoide")["forza"], ["kickerForce"])
        self.assertEqual(components.used_fields("motore")["coppia_stallo"], ["motorStallTorque", "dribblerStallTorque"])
        self.assertIn("motorMaxTorque", components.used_fields("driver_motori")["corrente_max"])

    def test_every_slot_field_is_a_number_of_the_proto(self):
        import robots
        types = {f["name"]: f["type"] for f in robots.proto_fields()}
        for slot, (_, kind, fields) in components.SLOTS.items():
            self.assertIn(kind, components.PARAMS, slot)
            self.assertIn(kind, components.TYPE_LABELS, slot)
            for param, field in fields.items():
                self.assertIn(param, components.PARAMS[kind], slot)
                self.assertEqual(types.get(field), "SFFloat", field)

    def test_bad_json_in_italian(self):
        with self.assertRaises(components.ComponentError) as e:
            components.parse_import('{"tipo": "solenoide",}', "x.json")
        self.assertIn("riga 1", str(e.exception))
        self.assertNotIn("Expecting", str(e.exception))


if __name__ == "__main__":
    unittest.main()
