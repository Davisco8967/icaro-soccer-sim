"""Unit tests of the virtual Teensy in the Arduino IDE (tools/arduino/: the platform icaro:sim,
its installer, the pluggable discovery and the pluggable monitor), without Arduino CLI: the CI
job `arduino` builds, uploads and opens the monitor with the real one
(tests/arduino/check_arduino.py)."""

import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.parse
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "tools", "arduino"))
sys.path.insert(0, os.path.join(ROOT, "app"))
sys.path.insert(0, os.path.join(ROOT, "tests", "arduino"))

import get_arduino_cli  # noqa: E402
import icaro_app as app  # noqa: E402
import icaro_arduino as ia  # noqa: E402
import icaro_discovery  # noqa: E402
import icaro_monitor  # noqa: E402
import pluggable  # noqa: E402

# What Arduino CLI gives the recipes (Arduino platform specification): not in our files.
BUILTIN = {"build.path", "build.project_name", "includes", "source_file", "object_file", "archive_file_path",
           "object_files", "preprocessed_file_path", "upload.port.address"}


def properties(text):
    """{key: value} of a .properties file of the Arduino platform specification."""
    out = {}
    for line in text.splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v
    return out


class Lines:
    """A text stream that keeps the JSON messages written to it, from any thread."""

    def __init__(self):
        self.lock = threading.Lock()
        self.text = ""

    def write(self, s):
        with self.lock:
            self.text += s

    def flush(self):
        pass

    def messages(self):
        with self.lock:
            return [json.loads(line) for line in self.text.splitlines() if line.strip()]


def wait_for(predicate, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return predicate()


class SketchbookTest(unittest.TestCase):
    def test_yaml_get(self):
        text = ("# config\nboard_manager:\n  additional_urls: []\ndirectories:\n"
                "  data: /home/a/.arduino15\n  user: \"/home/a/My Sketches\"  \nlogging:\n  user: no\n")
        self.assertEqual(ia.yaml_get(text, "directories", "user"), "/home/a/My Sketches")
        self.assertEqual(ia.yaml_get(text, "directories", "data"), "/home/a/.arduino15")
        self.assertIsNone(ia.yaml_get(text, "directories", "downloads"))
        self.assertEqual(ia.yaml_get("directories:\n    user: C:\\Users\\a\\Arduino # mine\n",
                                     "directories", "user"), "C:\\Users\\a\\Arduino")
        self.assertIsNone(ia.yaml_get("directories:\n  user:\n", "directories", "user"))

    def test_default_sketchbook_on_each_system(self):
        self.assertEqual(ia.default_sketchbook("linux", "/home/a"), "/home/a/Arduino")
        self.assertEqual(ia.default_sketchbook("darwin", "/Users/a"), "/Users/a/Documents/Arduino")
        self.assertEqual(ia.default_sketchbook("win32", "C:\\Users\\a", documents="D:\\OneDrive\\Documenti"),
                         "D:\\OneDrive\\Documenti\\Arduino")
        self.assertEqual(ia.data_folder("win32", "C:\\Users\\a"), "C:\\Users\\a\\AppData\\Local\\Arduino15")
        self.assertEqual(ia.data_folder("darwin", "/Users/a"), "/Users/a/Library/Arduino15")
        self.assertEqual(ia.data_folder("linux", "/home/a"), "/home/a/.arduino15")

    def test_the_ide_configuration_comes_first(self):
        files = {"/home/a/.arduinoIDE/arduino-cli.yaml": "directories:\n  user: /home/a/ide\n",
                 "/home/a/.arduino15/arduino-cli.yaml": "directories:\n  user: /home/a/cli\n"}
        find = lambda env, fs=files: ia.find_sketchbook("linux", "/home/a", env, read=fs.get)  # noqa: E731
        self.assertEqual(find({}), "/home/a/ide")
        del files["/home/a/.arduinoIDE/arduino-cli.yaml"]
        self.assertEqual(find({}), "/home/a/cli")
        files["/etc/mine.yaml"] = "directories:\n  user: /srv/mine\n"
        self.assertEqual(find({"ARDUINO_CONFIG_FILE": "/etc/mine.yaml"}), "/srv/mine")
        self.assertEqual(find({"ARDUINO_DIRECTORIES_DATA": "/opt/data"}), "/home/a/Arduino")
        files["/opt/data/arduino-cli.yaml"] = "directories:\n  user: /opt/user\n"
        self.assertEqual(find({"ARDUINO_DIRECTORIES_DATA": "/opt/data"}), "/opt/user")
        self.assertEqual(ia.find_sketchbook("linux", "/home/a", {"ARDUINO_DIRECTORIES_USER": "/tmp/sb"},
                                            read=lambda p: None), "/tmp/sb")
        self.assertEqual(ia.find_sketchbook("win32", "C:\\Users\\a", {}, documents="C:\\Users\\a\\Documents",
                                            read=lambda p: None), "C:\\Users\\a\\Documents\\Arduino")


class PlatformFilesTest(unittest.TestCase):
    def files(self, platform="linux", root="/opt/icaro", webots="/usr/local/webots", python="/usr/bin/python3"):
        return ia.platform_files(root, webots, python, platform, source=ROOT)

    def test_boards_are_those_of_boards_h(self):
        props = properties(ia.boards_txt())
        self.assertEqual(props["teensy41.name"], "ICARO Sim · Teensy 4.1 (virtuale)")
        self.assertEqual(props["teensy41.build.icaro_board"], "TEENSY41")
        self.assertEqual(props["teensy40.build.core"], ia.CORE)
        for board in ("teensy41", "teensy40"):
            for key in ("upload.tool", "upload.tool.default", "upload.tool.icaro"):
                self.assertEqual(props["%s.%s" % (board, key)], "icaro_upload")
            # Arduino CLI uploads without a programmer only to a board with upload.protocol.
            self.assertEqual(props["%s.upload.protocol" % board], "icaro")

    def test_core_includes_the_sources_of_the_simulator(self):
        files = ia.core_files(ROOT)
        self.assertIn("cores/icaro/arduino_main.cpp", files)
        self.assertIn("cores/icaro/hal_webots.cpp", files)
        for name, text in files.items():
            included = re.search(r'#include "([^"]+)"', text).group(1)
            self.assertTrue(os.path.isfile(os.path.join(ROOT, "libraries", included)), (name, included))

    def test_every_property_of_the_recipes_is_defined(self):
        files = self.files()
        defined = set(properties(files["platform.txt"])) | set(properties(files["platform.local.txt"])) | BUILTIN
        defined |= {k.split(".", 1)[1] for k in properties(files["boards.txt"]) if k.startswith("teensy41.")}
        used = set(re.findall(r"\{([a-z_.]+)\}", files["platform.txt"]))
        self.assertTrue(used, "no {property} in platform.txt")
        self.assertEqual(used - defined, set())

    def test_the_tools_of_the_recipes_exist(self):
        text = self.files()["platform.txt"]
        for rel in re.findall(r'"\{icaro\.sim\}/([^"]+)"', text):
            if not rel.startswith("libraries/"):
                self.assertTrue(os.path.isfile(os.path.join(ROOT, *rel.split("/"))), rel)
        props = properties(text)
        self.assertIn("icaro_discovery.py", props["pluggable_discovery.icaro.pattern"])
        self.assertIn("icaro_monitor.py", props["pluggable_monitor.pattern.icaro"])
        self.assertIn("--robot \"{upload.port.address}\"", props["tools.icaro_upload.upload.pattern"])

    def test_local_properties_linux(self):
        props = properties(self.files()["platform.local.txt"])
        self.assertEqual(props["icaro.sim"], "/opt/icaro")
        self.assertEqual((props["icaro.cc"], props["icaro.cxx"], props["icaro.ar"]), ("gcc", "g++", "ar"))
        self.assertEqual(props["icaro.python"], '"/usr/bin/python3"')
        self.assertIn('"-I/opt/icaro/libraries/arduino_sim"', props["icaro.cflags"])
        self.assertIn('"-I/usr/local/webots/include/controller/cpp"', props["icaro.cflags"])
        self.assertIn('"-L/usr/local/webots/lib/controller"', props["icaro.ldflags"])
        self.assertIn('"-Wl,-rpath,/usr/local/webots/lib/controller"', props["icaro.ldflags"])
        self.assertTrue(props["icaro.ldflags"].endswith("-lm"))
        self.assertEqual(props["icaro.exe"], "")

    def test_local_properties_macos(self):
        props = properties(self.files("darwin", webots="/Applications/Webots.app")["platform.local.txt"])
        self.assertEqual((props["icaro.cc"], props["icaro.cxx"]), ("cc", "c++"))
        self.assertIn('"-Wl,-rpath,/Applications/Webots.app"', props["icaro.ldflags"])
        self.assertNotIn("-lm", props["icaro.ldflags"])

    def test_local_properties_windows(self):
        files = self.files("win32", root="C:\\Users\\a\\icaro-soccer-sim", webots="C:\\Program Files\\Webots",
                           python="C:\\Python312\\pythonw.exe")
        props = properties(files["platform.local.txt"])
        self.assertEqual(props["icaro.sim"], "C:/Users/a/icaro-soccer-sim")
        self.assertEqual(props["icaro.cxx"], '"C:/Python312/pythonw.exe" "C:/Users/a/icaro-soccer-sim/tools/arduino/'
                                             'icaro_arduino.py" run "C:/Program Files/Webots" g++')
        self.assertTrue(props["icaro.ar"].endswith(" ar"))
        self.assertIn('"-LC:/Program Files/Webots/lib/controller"', props["icaro.ldflags"])
        self.assertNotIn("rpath", props["icaro.ldflags"])
        self.assertEqual(props["icaro.exe"], ".exe")

    def test_python_command_prefers_python_to_pythonw(self):
        with tempfile.TemporaryDirectory() as d:
            for name in ("python.exe", "pythonw.exe"):
                open(os.path.join(d, name), "w", encoding="utf-8").close()
            self.assertEqual(ia.python_command(os.path.join(d, "pythonw.exe")), os.path.join(d, "python.exe"))
        self.assertEqual(ia.python_command("/usr/bin/python3"), "/usr/bin/python3")

    def test_paths_the_recipes_cannot_take(self):
        self.assertEqual(ia.slash("C:\\a b\\c"), "C:/a b/c")
        for bad in ('C:\\a"b', "/home/{x}"):
            with self.assertRaises(ia.InstallError):
                ia.slash(bad)
        with self.assertRaises(ia.InstallError):
            self.files(root="/home/a/{sim}")


class InstallTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.sketchbook = os.path.join(self.tmp.name, "Arduino")

    def test_install_writes_the_platform_and_again_replaces_it(self):
        folder = ia.install(self.sketchbook, "/usr/local/webots", "/usr/bin/python3", root=ROOT, platform="linux")
        self.assertEqual(folder, os.path.join(self.sketchbook, "hardware", "icaro", "sim"))
        for rel in ("platform.txt", "boards.txt", "platform.local.txt", "cores/icaro/arduino_main.cpp"):
            self.assertTrue(os.path.isfile(os.path.join(folder, *rel.split("/"))), rel)
        self.assertEqual(ia.installed(self.sketchbook), ROOT.replace("\\", "/"))
        stale = os.path.join(folder, "cores", "icaro", "old.cpp")
        with open(stale, "w", encoding="utf-8") as f:
            f.write("// gone at the next install\n")
        ia.install(self.sketchbook, "/usr/local/webots", "/usr/bin/python3", root=ROOT, platform="linux")
        self.assertFalse(os.path.exists(stale))

    def test_a_folder_of_someone_else_stays(self):
        self.assertIsNone(ia.installed(self.sketchbook))
        folder = ia.platform_folder(self.sketchbook)
        os.makedirs(folder)
        self.assertTrue(ia.ours(folder))  # empty
        with open(os.path.join(folder, "platform.txt"), "w", encoding="utf-8") as f:
            f.write("name=Mine\n")
        self.assertFalse(ia.ours(folder))
        with self.assertRaises(ia.InstallError):
            ia.install(self.sketchbook, "/usr/local/webots", "/usr/bin/python3", root=ROOT, platform="linux")
        self.assertTrue(os.path.isfile(os.path.join(folder, "platform.txt")))

    def test_main_install_and_where(self):
        with mock.patch.object(ia, "find_webots_home", return_value="/usr/local/webots"), \
                mock.patch("sys.stdout"):
            self.assertEqual(ia.main(["install", "--sketchbook", self.sketchbook]), 0)
        self.assertIsNotNone(ia.installed(self.sketchbook))
        with mock.patch.object(ia, "find_webots_home", side_effect=ia.InstallError("no Webots")), \
                mock.patch("sys.stderr"):
            self.assertEqual(ia.main(["install", "--sketchbook", self.sketchbook]), 1)


class RecipeToolsTest(unittest.TestCase):
    def test_size_report(self):
        with tempfile.TemporaryDirectory() as d:
            program = os.path.join(d, "prova.ino")
            with open(program, "wb") as f:
                f.write(b"\0" * 1234)
            report = ia.size_report(program)
            self.assertEqual(report["severity"], "info")
            self.assertIn("1234 byte", report["output"])
            self.assertEqual(report["sections"], [])
            self.assertEqual(ia.size_report(os.path.join(d, "none"))["severity"], "error")

    def test_size_prints_json(self):
        out = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "arduino", "icaro_arduino.py"), "size",
                              os.path.join(ROOT, "README.md")], capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(json.loads(out.stdout)["severity"], "info")

    def test_run_puts_the_folders_of_webots_on_path(self):
        with mock.patch.object(ia.subprocess, "call", return_value=0) as call:
            self.assertEqual(ia.main(["run", "C:\\Webots", "g++", "-c", "a b.cpp", "-o", "x.o"]), 0)
        argv, env = call.call_args[0][0], call.call_args[1]["env"]
        self.assertEqual(argv[0], os.path.join("C:\\Webots", "msys64", "mingw64", "bin", "g++.exe"))
        self.assertEqual(argv[1:], ["-c", "a b.cpp", "-o", "x.o"])
        first = ia.icaro_sim.toolchain_path("C:\\Webots", "win32")
        self.assertEqual(first[1], "C:\\Webots\\msys64\\mingw64\\bin")
        self.assertTrue(env["PATH"].startswith(os.pathsep.join(first) + os.pathsep), env["PATH"])


class GetArduinoCliTest(unittest.TestCase):
    """The CI's download of Arduino CLI: pinned archives, only the program taken out."""

    def test_pinned(self):
        for platform, (name, sha) in get_arduino_cli.ARCHIVES.items():
            self.assertIn("_%s_" % get_arduino_cli.VERSION, name)
            self.assertRegex(sha, "^[0-9a-f]{64}$")
        self.assertEqual(set(get_arduino_cli.ARCHIVES), {"linux", "win32"})

    def test_only_the_program_comes_out(self):
        import io
        import tarfile
        import zipfile
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as t:
            for name, data in (("LICENSE.txt", b"license"), ("arduino-cli", b"\x7fELF program")):
                info = tarfile.TarInfo(name)
                info.size = len(data)
                t.addfile(info, io.BytesIO(data))
        self.assertEqual(get_arduino_cli.program(buf.getvalue(), "a.tar.gz"), b"\x7fELF program")
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("LICENSE.txt", b"license")
            z.writestr("arduino-cli.exe", b"MZ program")
        self.assertEqual(get_arduino_cli.program(buf.getvalue(), "a.zip"), b"MZ program")
        with self.assertRaises(ValueError):
            get_arduino_cli.program(buf.getvalue().replace(b"arduino-cli.exe", b"arduino-xyz.exe"), "a.zip")


class PluggableTest(unittest.TestCase):
    def test_hello(self):
        self.assertEqual(pluggable.hello('1 "arduino-cli 1.6.0"'),
                         {"eventType": "hello", "protocolVersion": 1, "message": "OK"})
        self.assertEqual(pluggable.hello('2 "future"')["protocolVersion"], 1)
        self.assertTrue(pluggable.hello("x")["error"])

    def test_port(self):
        p = pluggable.port("blu2")
        self.assertEqual((p["address"], p["label"], p["protocol"]), ("blu2", "ICARO Sim · blu 2", "icaro"))
        self.assertEqual(p["properties"]["usb"], str(pluggable.flash.usb_port("blu2")))

    def test_app_open_follows_the_contact_file(self):
        with tempfile.TemporaryDirectory() as d:
            contact = os.path.join(d, "app.json")
            self.assertFalse(pluggable.app_open(contact))
            server = socket.create_server(("127.0.0.1", 0))
            port = server.getsockname()[1]
            with open(contact, "w", encoding="utf-8") as f:
                json.dump({"url": "http://127.0.0.1:%d" % port, "token": "k"}, f)
            self.assertTrue(pluggable.app_open(contact))
            server.close()
            self.assertFalse(pluggable.app_open(contact))


class DiscoveryTest(unittest.TestCase):
    def setUp(self):
        self.out = Lines()
        self.open = True
        self.d = icaro_discovery.Discovery(self.out, is_open=lambda: self.open, poll=0.02)
        self.addCleanup(self.d.stop_sync)

    def test_list(self):
        self.d.command('HELLO 1 "arduino-cli 1.6.0"')
        self.d.command("LIST")
        self.d.command("START")
        self.d.command("LIST")
        self.open = False
        self.d.command("LIST")
        hello, early, start, full, empty = self.out.messages()
        self.assertEqual(hello["protocolVersion"], 1)
        self.assertTrue(early["error"])
        self.assertEqual(start, {"eventType": "start", "message": "OK"})
        self.assertEqual([p["address"] for p in full["ports"]], ["giallo1", "giallo2", "blu1", "blu2"])
        self.assertEqual(full["ports"][0]["label"], "ICARO Sim · giallo 1")
        self.assertEqual(empty["ports"], [])

    def test_events_follow_the_app(self):
        self.d.command("START_SYNC")
        msgs = self.out.messages()
        self.assertEqual(msgs[0], {"eventType": "start_sync", "message": "OK"})
        self.assertEqual([m["eventType"] for m in msgs[1:]], ["add"] * 4)
        self.open = False
        self.assertTrue(wait_for(lambda: len(self.out.messages()) >= 9))
        removed = self.out.messages()[5:9]
        self.assertEqual({m["port"]["address"] for m in removed}, {"giallo1", "giallo2", "blu1", "blu2"})
        self.assertTrue(all(m["eventType"] == "remove" and m["port"]["protocol"] == "icaro" for m in removed))
        self.open = True
        self.assertTrue(wait_for(lambda: len(self.out.messages()) >= 13))
        self.d.command("START_SYNC")
        self.assertTrue(self.out.messages()[-1]["error"])
        self.d.command("STOP")
        count = len(self.out.messages())
        self.open = False
        time.sleep(0.1)  # several polls: after STOP no event comes
        self.assertEqual(len(self.out.messages()), count)
        self.assertTrue(self.d.command("NOPE"))
        self.assertFalse(self.d.command("QUIT"))
        msgs = self.out.messages()
        self.assertEqual([m["eventType"] for m in msgs[-3:]], ["stop", "command_error", "quit"])

    def test_main_reads_until_quit(self):
        out = Lines()
        lines = ['HELLO 1 "x"\n', "START\n", "QUIT\n", "LIST\n"]
        with mock.patch.object(pluggable, "app_open", return_value=False):
            self.assertEqual(icaro_discovery.main(iter(lines), out), 0)
        self.assertEqual([m["eventType"] for m in out.messages()], ["hello", "start", "quit"])


class MonitorTest(unittest.TestCase):
    """The monitor between a fake USB port of the app and a fake Arduino CLI, on real sockets."""

    def setUp(self):
        self.board_server = socket.create_server(("127.0.0.1", 0))
        self.cli_server = socket.create_server(("127.0.0.1", 0))
        for s in (self.board_server, self.cli_server):
            s.settimeout(5)
            self.addCleanup(s.close)
        self.out = Lines()
        self.m = icaro_monitor.Monitor(self.out, usb_port=lambda robot: self.board_server.getsockname()[1])

    def open(self):
        cli = "127.0.0.1:%d" % self.cli_server.getsockname()[1]
        self.assertTrue(self.m.command("OPEN %s giallo1" % cli))
        self.assertEqual(self.out.messages()[-1], {"eventType": "open", "message": "OK"})
        board, _ = self.board_server.accept()
        client, _ = self.cli_server.accept()
        for s in (board, client):
            s.settimeout(5)
            self.addCleanup(s.close)
        return board, client

    def test_describe_and_configure(self):
        self.m.command("DESCRIBE")
        d = self.out.messages()[-1]["port_description"]
        self.assertEqual(d["protocol"], "icaro")
        self.assertEqual(d["configuration_parameters"]["baudrate"]["selected"], "115200")
        self.assertIn("9600", d["configuration_parameters"]["baudrate"]["value"])
        self.m.command("CONFIGURE baudrate 9600")
        self.m.command("CONFIGURE baudrate 12")
        self.m.command("CONFIGURE parity none")
        self.m.command("DESCRIBE")
        ok, bad_value, bad_name, d = self.out.messages()[-4:]
        self.assertEqual(ok, {"eventType": "configure", "message": "OK"})
        self.assertTrue(bad_value["error"] and bad_name["error"])
        self.assertEqual(d["port_description"]["configuration_parameters"]["baudrate"]["selected"], "9600")

    def test_bytes_go_both_ways_and_close(self):
        board, client = self.open()
        board.sendall(b"pronto\r\n")
        self.assertEqual(client.recv(100), b"pronto\r\n")
        client.sendall(b"g")
        self.assertEqual(board.recv(100), b"g")
        self.m.command("OPEN 127.0.0.1:1 giallo2")
        self.assertEqual(self.out.messages()[-1]["message"], "port already opened")
        self.m.command("CLOSE")
        self.assertEqual(self.out.messages()[-1], {"eventType": "close", "message": "OK"})
        self.assertEqual(board.recv(100), b"")  # the robot sees the port closed
        self.assertEqual(client.recv(100), b"")
        self.m.command("CLOSE")
        self.assertEqual(self.out.messages()[-1]["message"], "port already closed")
        self.assertNotIn("port_closed", [m["eventType"] for m in self.out.messages()])

    def test_the_app_closing_closes_the_port(self):
        board, client = self.open()
        board.close()
        self.assertTrue(wait_for(lambda: self.out.messages()[-1]["eventType"] == "port_closed"))
        self.assertEqual(client.recv(100), b"")
        self.m.command("CLOSE")
        self.assertEqual(self.out.messages()[-1], {"eventType": "close", "message": "OK"})
        self.assertIsNone(self.m.session)

    def test_open_again_after_the_app_went_away(self):
        board, client = self.open()
        board.close()
        self.assertTrue(wait_for(lambda: self.out.messages()[-1]["eventType"] == "port_closed"))
        board, client = self.open()  # no CLOSE in between: the port opens again
        board.sendall(b"di nuovo\n")
        self.assertEqual(client.recv(100), b"di nuovo\n")

    def test_open_errors(self):
        self.m.command("OPEN 127.0.0.1:1 rosso1")
        self.assertEqual(self.out.messages()[-1]["message"], "unknown port rosso1")
        self.board_server.close()  # ICARO Sim is not open
        self.m.command("OPEN 127.0.0.1:%d blu1" % self.cli_server.getsockname()[1])
        self.assertEqual(self.out.messages()[-1]["message"], icaro_monitor.NOT_OPEN)
        self.assertTrue(self.m.command("WHAT"))
        self.assertEqual(self.out.messages()[-1]["eventType"], "command_error")
        self.assertFalse(self.m.command("QUIT"))
        self.assertEqual(self.out.messages()[-1], {"eventType": "quit", "message": "OK"})

    def test_split_address(self):
        self.assertEqual(icaro_monitor.split_address("127.0.0.1:41235"), ("127.0.0.1", 41235))
        self.assertEqual(icaro_monitor.split_address("[::1]:5"), ("::1", 5))
        with self.assertRaises(ValueError):
            icaro_monitor.split_address("localhost")


class RouteTest(unittest.TestCase):
    """Installa per l'Arduino IDE, in the Campo di prova tab of the app."""

    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.sketchbook = os.path.join(self.folder, "Il mio Arduino")
        self.app = app.App(root=ROOT)
        self.app.webots = lambda: "/usr/local/webots/webots"
        self.server = app.serve(self.app, port=0)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.client = app.Client(self.server, self.app)

    def test_install_from_the_app(self):
        query = "/api/campo/arduino?sketchbook=" + urllib.parse.quote(self.sketchbook)
        code, res = self.client.call("GET", query)
        self.assertEqual(code, 200, res)
        self.assertEqual(res["sketchbook"], self.sketchbook)
        self.assertFalse(res["installata"])
        self.assertTrue(res["rilevata"])  # the sketchbook of this computer's IDE, for the placeholder
        code, res = self.client.call("POST", "/api/campo/arduino", {"sketchbook": self.sketchbook})
        self.assertEqual(code, 200, res)
        self.assertTrue(res["installata"] and res["aggiornata"], res)
        self.assertIn("ICARO Sim · giallo 1", res["message"])
        folder = os.path.join(self.sketchbook, "hardware", "icaro", "sim")
        self.assertEqual(res["cartella"], folder)
        with open(os.path.join(folder, "platform.local.txt"), encoding="utf-8") as f:
            props = properties(f.read())
        self.assertEqual(props["icaro.sim"], ROOT.replace("\\", "/"))
        self.assertEqual(props["icaro.webots"],
                         app.flash.webots_home("/usr/local/webots/webots").replace("\\", "/"))
        self.assertTrue(self.client.call("GET", query)[1]["aggiornata"])
        # A platform of another simulator folder: installed, not this one.
        with open(os.path.join(folder, "platform.local.txt"), "w", encoding="utf-8") as f:
            f.write(ia.MARK + "\nicaro.sim=/somewhere/else\n")
        res = self.client.call("GET", query)[1]
        self.assertEqual((res["installata"], res["aggiornata"], res["simulatore"]), (True, False, "/somewhere/else"))

    def test_a_folder_of_someone_else_is_an_error_for_the_page(self):
        folder = os.path.join(self.sketchbook, "hardware", "icaro", "sim")
        os.makedirs(folder)
        with open(os.path.join(folder, "boards.txt"), "w", encoding="utf-8") as f:
            f.write("mine.name=Mine\n")
        code, res = self.client.call("POST", "/api/campo/arduino", {"sketchbook": self.sketchbook})
        self.assertEqual(code, 400)
        self.assertIn("non l'ha scritta ICARO Sim", res["error"])
        self.assertEqual(self.client.call("POST", "/api/campo/arduino", {"sketchbook": 3})[0], 400)


if __name__ == "__main__":
    unittest.main()
