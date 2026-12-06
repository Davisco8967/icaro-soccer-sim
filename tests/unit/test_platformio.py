"""Unit tests of the PlatformIO side of the virtual Teensy (tools/platformio/icaro_sim.py and
the "Collega PlatformIO" route of app/flash_app.py), without PlatformIO: the CI job
`platformio` builds and uploads with the real one."""

import os
import re
import shutil
import sys
import tempfile
import threading
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "app"))
sys.path.insert(0, os.path.join(ROOT, "tools", "platformio"))

import icaro_app as app  # noqa: E402  (puts scripts/ on the path)
import flash  # noqa: E402
import flash_app  # noqa: E402
import icaro_sim  # noqa: E402

TEENSY_PROJECT = """; the robot of the team
[platformio]
default_envs = teensy40

[env:teensy40]
platform = teensy
board = teensy40
framework = arduino
lib_deps = adafruit/Adafruit BNO055
"""


class HelpersTest(unittest.TestCase):
    def test_core_sources_are_those_of_sketch_mk(self):
        sources = icaro_sim.core_sources(ROOT)
        names = [os.path.relpath(s, os.path.join(ROOT, "libraries")).replace("\\", "/") for s in sources]
        self.assertIn("arduino_sim/arduino_main.cpp", names)
        self.assertIn("icaro_hal/hal_webots.cpp", names)
        self.assertTrue(all(os.path.isfile(s) for s in sources), sources)
        # The core the Makefile checks for the microcontroller is part of it.
        with open(os.path.join(ROOT, "Makefile"), encoding="utf-8") as f:
            m = re.search(r"CORE_SOURCES := \$\(addprefix libraries/arduino_sim/,([^)]*)\)", f.read())
        for name in m.group(1).replace("\\", " ").split():
            self.assertIn("arduino_sim/" + name, names)

    def test_webots_paths(self):
        # The paths of the platform asked for, also from another computer.
        inc, lib, rpath = icaro_sim.webots_paths("/Applications/Webots.app", platform="darwin")
        self.assertEqual(lib, "/Applications/Webots.app/Contents/lib/controller")
        self.assertEqual(inc[1], "/Applications/Webots.app/Contents/include/controller/cpp")
        self.assertEqual(rpath, ["/Applications/Webots.app", lib])  # @rpath/Contents/lib/controller/...
        inc, lib, rpath = icaro_sim.webots_paths("/usr/local/webots", platform="linux")
        self.assertEqual((lib, rpath), ("/usr/local/webots/lib/controller", [lib]))
        self.assertEqual(lib, flash.controller_lib("/usr/local/webots", platform="linux"))
        inc, lib, rpath = icaro_sim.webots_paths("C:\\Program Files\\Webots", platform="win32")
        self.assertEqual(lib, "C:\\Program Files\\Webots\\lib\\controller")
        self.assertEqual(lib, flash.controller_lib("C:\\Program Files\\Webots", platform="win32"))

    def test_toolchain_on_windows_only(self):
        self.assertEqual(icaro_sim.toolchain_path("/usr/local/webots", platform="linux"), [])
        path = icaro_sim.toolchain_path("C:\\Webots", platform="win32")
        self.assertTrue(path[0].endswith("cpp") and "mingw64" in path[1])  # as make.cmd

    def test_upload_command(self):
        cmd = icaro_sim.upload_command("/sim", 'robot "2026"$x', python="/usr/bin/python3")
        self.assertEqual(cmd, '"/usr/bin/python3" "%s" --robot "$UPLOAD_PORT" --label "robot 2026x" "$SOURCE"'
                         % os.path.join("/sim", "tools", "icaro_upload.py"))

    def test_env_section(self):
        text = icaro_sim.platformio_env("C:\\sim", "C:\\Program Files\\Webots", "blu1", 8653, "TEENSY40")
        lines = text.splitlines()
        self.assertEqual(lines[0], "[env:sim]")
        for line in ("platform = native@1.2.1", "lib_compat_mode = off",
                     "extra_scripts = pre:C:/sim/tools/platformio/icaro_sim.py", "custom_icaro_sim = C:/sim",
                     "custom_icaro_webots = C:/Program Files/Webots", "custom_icaro_board = TEENSY40",
                     "upload_port = blu1", "monitor_port = socket://localhost:8653"):
            self.assertIn(line, lines)
        with self.assertRaises(ValueError):
            icaro_sim.platformio_env("/sim", "/w", "rosso1", 1)
        self.assertEqual(icaro_sim.ROBOTS, flash.ROBOTS)

    def test_set_env_adds_then_replaces(self):
        first = icaro_sim.platformio_env("/sim", "/w", "giallo1", 8651)
        text = icaro_sim.set_env(TEENSY_PROJECT, first)
        self.assertTrue(text.startswith(TEENSY_PROJECT))
        self.assertTrue(text.endswith("\n\n" + first))
        second = icaro_sim.platformio_env("/sim", "/w", "giallo2", 8652)
        again = icaro_sim.set_env(text + "\n[env:altro]\nplatform = native\n", second)
        self.assertEqual(again.count("[env:sim]"), 1)
        self.assertIn("upload_port = giallo2", again)
        self.assertNotIn("upload_port = giallo1", again)
        self.assertTrue(again.endswith("[env:altro]\nplatform = native\n"))
        self.assertEqual(icaro_sim.set_env(again, second), again)  # idempotent
        self.assertEqual(icaro_sim.set_env("", first), first)

    def test_board_of_the_project(self):
        self.assertEqual(flash_app.ini_board(TEENSY_PROJECT), "TEENSY40")
        self.assertEqual(flash_app.ini_board("[env:x]\nboard = uno\n"), "TEENSY41")
        self.assertEqual(flash_app.ini_board(""), "TEENSY41")


class RouteTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.project = os.path.join(self.folder, "robot_2026")
        os.makedirs(self.project)
        self.app = app.App(root=ROOT)
        self.app.webots = lambda: "/usr/local/webots/webots"
        self.server = app.serve(self.app, port=0)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.client = app.Client(self.server, self.app)

    def ini(self):
        with open(os.path.join(self.project, "platformio.ini"), encoding="utf-8") as f:
            return f.read()

    def test_link_platformio(self):
        code, res = self.client.call("POST", "/api/campo/platformio", {"folder": self.project, "robot": "giallo1"})
        self.assertEqual(code, 400)
        self.assertIn("non c'è platformio.ini", res["error"])
        with open(os.path.join(self.project, "platformio.ini"), "w", encoding="utf-8") as f:
            f.write(TEENSY_PROJECT)
        code, res = self.client.call("POST", "/api/campo/platformio", {"folder": self.project, "robot": "blu2"})
        self.assertEqual(code, 200, res)
        text = self.ini()
        self.assertTrue(text.startswith(TEENSY_PROJECT))
        for line in ("upload_port = blu2", "monitor_port = socket://localhost:8654", "custom_icaro_board = TEENSY40",
                     # WEBOTS_HOME first, as make.cmd sets it on Windows
                     "custom_icaro_webots = " + flash.webots_home("/usr/local/webots/webots").replace("\\", "/"),
                     "custom_icaro_sim = " + ROOT.replace("\\", "/")):
            self.assertIn(line + "\n", text)
        self.assertIn("[env:sim]", res["env"])
        with open(os.path.join(self.project, "platformio.ini" + flash_app.PIO_BACKUP), encoding="utf-8") as f:
            self.assertEqual(f.read(), TEENSY_PROJECT)  # the file as it was
        self.client.call("POST", "/api/campo/platformio", {"folder": self.project, "robot": "giallo2"})
        text = self.ini()
        self.assertEqual(text.count("[env:sim]"), 1)
        self.assertIn("upload_port = giallo2\n", text)
        with open(os.path.join(self.project, "platformio.ini" + flash_app.PIO_BACKUP), encoding="utf-8") as f:
            self.assertEqual(f.read(), TEENSY_PROJECT)  # still the first one
        for body in ({"folder": "", "robot": "giallo1"}, {"folder": self.project, "robot": "rosso"}):
            self.assertEqual(self.client.call("POST", "/api/campo/platformio", body)[0], 400)


if __name__ == "__main__":
    unittest.main()
