"""Unit tests of the test field and of the flash (app/flash_app.py, tools/icaro_upload.py),
without Webots: a fake Webots announces the robots as Webots --extern-urls does, the empty
Teensy and the supervisor are small Python programs, the programs loaded are Python too."""

import contextlib
import io
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "app"))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import icaro_app as app  # noqa: E402  (puts scripts/ on the path)
import flash  # noqa: E402
import flash_app  # noqa: E402
import icaro_upload  # noqa: E402
from sketches import UserError  # noqa: E402

# Webots with campo_prova.wbt and --extern-urls: the port of the 3D view (--stream, fase 27a),
# one URL per "<extern>" robot, then it runs until it is stopped.
FAKE_WEBOTS = r"""
import sys, time
print("INFO: Streaming server listening on port 1299.")
for name in ("giallo1", "giallo2", "blu1", "blu2", "campo"):
    print("ipc://1299/%s" % name)
    print("tcp://<ip_address>:1299/%s" % name)
sys.stdout.flush()
time.sleep(600)
"""
# The board with no program: waits for its end.
FAKE_EMPTY = r"""
import sys
sys.stdin.buffer.read()
"""
# controllers/campo_prova: answers each command with a state line.
FAKE_SUPERVISOR = r"""
import json, sys
state = {"t": 0.0, "palla": [0.3, 0.2], "robot": {"giallo1": [1.0, 0.0, 0.0]}}
print(json.dumps(state), flush=True)
for line in sys.stdin:
    cmd = json.loads(line)
    state["t"] += 0.1
    if cmd.get("tutto"):
        state["palla"], state["robot"]["giallo1"] = [0.0, 0.0], [-0.25, 0.0, 0.0]
    elif "palla" in cmd:
        state["palla"] = cmd["palla"]
    elif "robot" in cmd:
        state["robot"][cmd["robot"]] = [-0.25, 0.0, 0.0]
    print(json.dumps(state), flush=True)
"""
# A program that writes its live state where the app said (flash.LIVE_ENV), as the HAL does.
LIVE = ("import json, os, sys\npath = os.environ['ICARO_LIVE']\n"
        "with open(path + '.tmp', 'w', encoding='utf-8') as f:\n"
        "    json.dump({'robot': sys.argv[-1], 'ir': [1, 2], 'pins': [{'pin': 2, 'use': 'motor 0 pwm'}]}, f)\n"
        "os.replace(path + '.tmp', path)\nsys.stdin.buffer.read()\n")
# Bytes, as a sketch writes them (print would send "\r\n" on Windows).
HELLO = ("import sys\nsys.stdout.buffer.write(b'ciao da ' + sys.argv[-1].encode() + b'\\n')\nsys.stdout.flush()\n"
         "sys.stdin.buffer.read()\n")
# Webots of a match: its lines come to MatchRobots.feed() from the test.
SLEEPER = [sys.executable, "-c", "import time\ntime.sleep(600)"]


def wait_for(check, timeout=10.0):
    end = time.time() + timeout
    while time.time() < end:
        if check():
            return True
        time.sleep(0.02)
    return check()


def label(board):
    """The program on a board, read without the lock: None while a flash replaces it."""
    program = board.program
    return program.label if program is not None else None


def write(path, text, mode=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    if mode:
        os.chmod(path, mode)
    return path


class Fakes:
    """The fake programs in a temporary folder, and a Field that runs them."""

    def __init__(self, folder, webots=FAKE_WEBOTS, empty=FAKE_EMPTY):
        self.folder = folder
        self.webots = write(os.path.join(folder, "webots.py"), webots)
        self.empty = write(os.path.join(folder, "teensy_vuoto", "teensy_vuoto.py"), empty)
        self.supervisor = write(os.path.join(folder, "campo_prova", "campo_prova.py"), FAKE_SUPERVISOR)

    def field(self, ports, root=None):
        return flash_app.Field([sys.executable, self.webots], "/opt/webots", root or self.folder,
                               [sys.executable, self.empty], [sys.executable, self.supervisor], ports)


ANY_PORT = {r: 0 for r in flash.ROBOTS}


def usb_ports(test):
    """The USB ports of the robots on free TCP ports, closed at the end of the test."""
    ports = flash_app.open_usb_ports(ANY_PORT)
    test.addCleanup(lambda: [p.close() for p in ports.values()])
    return ports


class ContactTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.path = os.path.join(self.folder, "sub", "app.json")

    def test_write_read_remove(self):
        flash_app.write_contact(8642, "abc", "/progetto", self.path)
        with open(self.path, encoding="utf-8") as f:
            info = json.load(f)
        self.assertEqual((info["url"], info["porta"], info["token"], info["pid"], info["root"]),
                         ("http://127.0.0.1:8642", 8642, "abc", os.getpid(), "/progetto"))
        if os.name != "nt":
            self.assertEqual(stat.S_IMODE(os.stat(self.path).st_mode), 0o600)  # the key is in it
        self.assertEqual(icaro_upload.read_contact(self.path)["token"], "abc")
        flash_app.remove_contact(self.path)
        self.assertFalse(os.path.exists(self.path))

    def test_another_app_keeps_its_file(self):
        write(self.path, json.dumps({"url": "http://127.0.0.1:8643", "token": "x", "pid": os.getpid() + 1}))
        flash_app.remove_contact(self.path)
        self.assertTrue(os.path.exists(self.path))

    def test_path_from_environment(self):
        self.assertEqual(flash_app.contact_path({"ICARO_SIM_APP": "/x/app.json"}), "/x/app.json")
        self.assertTrue(flash_app.contact_path({}).endswith(os.path.join(".icaro-sim", "app.json")))
        self.assertEqual(icaro_upload.contact_path({"ICARO_SIM_APP": "/x/app.json"}), "/x/app.json")

    def test_tool_writes_utf8(self):
        # Arduino CLI passes the tool's output to the IDE as UTF-8, also on Windows (cp1252).
        program = os.path.join(self.folder, "prova")
        write(program, "x")
        env = dict(os.environ, PYTHONIOENCODING="cp1252", ICARO_SIM_APP=self.path)
        res = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "icaro_upload.py"), program],
                             env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.assertEqual(res.returncode, 1)
        self.assertIn("ICARO Sim non è aperta".encode("utf-8"), res.stderr)

    def test_tool_agrees_with_the_app(self):
        self.assertEqual(icaro_upload.ROBOTS, flash.ROBOTS)
        self.assertEqual(icaro_upload.CONTACT_ENV, flash_app.CONTACT_ENV)

    def test_helpers(self):
        self.assertEqual(flash_app.clean_label("main<script>", "x"), "mainscript")
        self.assertEqual(flash_app.clean_label("", "programma"), "programma")
        self.assertEqual(flash_app.exe_name("a", windows=True), "a.exe")
        self.assertEqual(flash_app.exe_name("a", windows=False), "a")


class FieldTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.fakes = Fakes(self.folder)
        self.field = self.fakes.field(usb_ports(self))
        self.addCleanup(self.field.stop)
        self.field.start()
        self.assertTrue(self.field.wait_ready(10))

    def test_every_robot_gets_the_empty_teensy(self):
        state = self.field.state()
        self.assertTrue(state["acceso"] and state["pronto"])
        self.assertEqual([r["robot"] for r in state["robot"]], list(flash.ROBOTS))
        for r in state["robot"]:
            self.assertEqual((r["programma"], r["acceso"], r["collegato"]), (flash_app.EMPTY, True, True))
            self.assertNotEqual(r["porta"], 0)
        self.assertIn("ipc://1299/campo", state["webots"])
        self.assertEqual(state["stream"], 1299)  # fase 27a: the page connects its 3D view there
        self.assertEqual(self.field.boards["blu1"].webots_port, 1299)
        self.assertTrue(wait_for(lambda: self.field.state()["palla"] == [0.3, 0.2]))  # the supervisor talks

    def test_flash_restart_and_empty(self):
        board = self.field.boards["giallo1"]
        p = self.field.flash("giallo1", [sys.executable, "-c", HELLO, "uno"], "saluto")
        self.assertTrue(wait_for(lambda: board.usb.read(0)[0].endswith(b"ciao da uno\n")))
        self.assertEqual(self.field.state()["robot"][0]["caricato"], "saluto")
        self.field.restart("giallo1")  # the reset button: the same program from the start
        self.assertFalse(p.running)
        self.assertTrue(wait_for(lambda: board.usb.read(0)[0].count(b"ciao da uno") == 2))
        self.assertEqual(board.flashes, 3)
        self.field.empty("giallo1")
        self.assertEqual((board.program.label, self.field.state()["robot"][0]["caricato"]), (flash_app.EMPTY, None))
        with self.assertRaises(UserError):
            self.field.flash("rosso1", [sys.executable, "-c", HELLO], "x")
        with self.assertRaises(UserError):
            self.field.flash("giallo2", [os.path.join(self.folder, "non_esiste")], "x")

    def test_program_that_ends_leaves_the_empty_teensy(self):
        code = "import sys\nsys.stderr.write('pin 40 non esiste\\n')\nsys.exit(3)\n"
        self.field.flash("blu2", [sys.executable, "-c", code], "rotto")
        self.assertTrue(wait_for(lambda: label(self.field.boards["blu2"]) == flash_app.EMPTY))
        robot = self.field.state()["robot"][3]
        self.assertEqual((robot["fine"]["programma"], robot["fine"]["uscita"], robot["fine"]["errori"]),
                         ("rotto", 3, ["pin 40 non esiste"]))
        self.assertTrue(robot["acceso"])
        # The team's program again, not the empty one (it ends again at once: the program returned).
        self.assertEqual(self.field.restart("blu2").label, "rotto")

    def test_programs_get_their_live_file(self):
        board = self.field.boards["blu1"]
        self.assertEqual(board.live, os.path.join(self.folder, "logs", "campo", "dal_vivo", "live_blu1.json"))
        self.field.flash("blu1", [sys.executable, "-c", LIVE, "blu1"], "dal vivo")
        self.assertTrue(wait_for(lambda: os.path.isfile(board.live)))
        with open(board.live, encoding="utf-8") as f:
            self.assertEqual(json.load(f)["robot"], "blu1")
        # The environment of a program names its own file, never one the app inherited.
        lone, env = flash.Board("giallo2", "/opt/webots", 1299, self.folder, usb=mock.Mock()), {}
        with mock.patch.dict(os.environ, {flash.LIVE_ENV: "altro.json"}), \
                mock.patch.object(flash, "Program", lambda argv, full, cwd, usb, label: env.update(full)):
            lone.flash([sys.executable, "-c", ""], "x")
            self.assertNotIn(flash.LIVE_ENV, env)
            lone.live = "giallo2.json"
            lone.flash([sys.executable, "-c", ""], "x")
            self.assertEqual(env[flash.LIVE_ENV], "giallo2.json")

    def test_place_goes_to_the_supervisor(self):
        self.assertTrue(wait_for(lambda: self.field.state()["palla"] is not None))
        self.field.place({"palla": [0.5, -0.1]})
        self.assertTrue(wait_for(lambda: self.field.state()["palla"] == [0.5, -0.1]))
        self.field.place({"tutto": True})
        self.assertTrue(wait_for(lambda: self.field.state()["robot"][0]["posa"] == [-0.25, 0.0, 0.0]))

    def test_supervisor_starts_again(self):
        first = self.field.supervisor
        first.proc.kill()
        self.assertTrue(wait_for(lambda: self.field.supervisor is not first and self.field.supervisor.running))

    def test_stop(self):
        programs = [b.program for b in self.field.boards.values()]
        self.field.stop()
        self.assertFalse(self.field.running)
        self.assertTrue(all(not p.running for p in programs))
        self.assertEqual(self.field.state()["fine"], "spento dall'app")
        with self.assertRaises(UserError):
            self.field.flash("giallo1", [sys.executable, "-c", HELLO], "x")


class FieldEndsTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder, True)

    def test_webots_closed_stops_everything(self):
        field = Fakes(self.folder).field(usb_ports(self))
        self.addCleanup(field.stop)
        field.start()
        self.assertTrue(field.wait_ready(10))
        programs = [b.program for b in field.boards.values()]
        field.proc.kill()  # the team closed the Webots window
        self.assertTrue(wait_for(lambda: not field.running and all(not p.running for p in programs)))
        self.assertEqual(field.state()["fine"], "Webots è stato chiuso")

    def test_broken_empty_teensy_is_not_restarted_forever(self):
        fakes = Fakes(self.folder, empty="import sys\nsys.stderr.write('manca libController\\n')\nsys.exit(1)\n")
        field = fakes.field(usb_ports(self))
        self.addCleanup(field.stop)
        field.start()
        self.assertTrue(field.wait_ready(10))
        board = field.boards["giallo1"]
        self.assertTrue(wait_for(lambda: field.failures.get(("giallo1", flash_app.EMPTY)) == flash_app.RETRIES))
        flashes = board.flashes
        time.sleep(4 * flash_app.GUARD_S)
        self.assertEqual(board.flashes, flashes)
        end = field.state()["robot"][0]["fine"]
        self.assertEqual((end["programma"], end["errori"]), (flash_app.EMPTY, ["manca libController"]))

    def test_usb_port_taken(self):
        taken = usb_ports(self)["giallo1"].number
        with self.assertRaises(UserError) as e:
            flash_app.open_usb_ports(dict(ANY_PORT, giallo2=taken))
        self.assertIn("giallo2", str(e.exception))


class MatchRobotsTest(unittest.TestCase):
    """The robots of a match that a team plays with the programs loaded on them: Webots is a
    sleeping process and the test feeds its lines, as match.play() does."""

    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.fakes = Fakes(self.folder)
        self.ports = usb_ports(self)
        self.webots = subprocess.Popen(SLEEPER)
        self.addCleanup(self.webots.wait)
        self.addCleanup(self.webots.kill)

    def robots(self, programs):
        ports = {flash_app.MATCH_NAME[r]: self.ports[r] for r in ("giallo1", "giallo2")}
        robots = flash_app.MatchRobots(ports, "/opt/webots", [sys.executable, self.fakes.empty], programs)
        self.addCleanup(robots.stop)
        robots.attach(self.webots)
        for name in ("yellow 1", "yellow 2"):
            robots.feed("INFO: '%s' extern controller: Waiting for local or remote connection" % name)
            robots.feed("ipc://1299/" + name.replace(" ", "%20"))
            robots.feed("tcp://<ip_address>:1299/" + name.replace(" ", "%20"))
        return robots

    def test_programs_start_on_their_robots(self):
        self.assertEqual(flash_app.MATCH_NAME, {"giallo1": "yellow 1", "giallo2": "yellow 2",
                                                "blu1": "blue 1", "blu2": "blue 2"})
        robots = self.robots({"yellow 1": ([sys.executable, "-c", HELLO, "uno"], "saluto", None), "yellow 2": None})
        y1, y2 = robots.boards["yellow 1"], robots.boards["yellow 2"]
        self.assertEqual((y1.program.label, y2.program.label), ("saluto", flash_app.EMPTY))
        self.assertEqual((y1.webots_port, y1.flashes), (1299, 1))  # each announced once
        self.assertTrue(wait_for(lambda: self.ports["giallo1"].read(0)[0].endswith(b"ciao da uno\n")))
        self.assertEqual([r["caricato"] for r in robots.state()["robot"]], ["saluto", None])
        programs = [y1.program, y2.program]
        robots.stop()
        self.assertFalse(any(p.running for p in programs))
        with self.assertRaises(UserError):
            robots.flash("yellow 1", [sys.executable, "-c", HELLO], "x")

    def test_half_time_and_crash(self):
        short = ([sys.executable, "-c", "import time\ntime.sleep(1)"], "breve", None)  # ends with 0: half time
        broken = ([sys.executable, "-c", "import sys\nsys.stderr.write('pin 99\\n')\nsys.exit(3)"], "rotto", None)
        with mock.patch.object(flash_app, "SANE_S", 0.5):
            robots = self.robots({"yellow 1": short, "yellow 2": broken})
            y1, y2 = robots.boards["yellow 1"], robots.boards["yellow 2"]
            # The referee's restart: the team's program again, and nothing to report.
            self.assertTrue(wait_for(lambda: y1.flashes >= 3 and label(y1) == "breve"))
            self.assertNotIn("yellow 1", robots.ended)
            # A program that keeps crashing: the empty Teensy after RETRIES, and why.
            self.assertTrue(wait_for(lambda: label(y2) == flash_app.EMPTY))
            self.assertEqual(y2.flashes, flash_app.RETRIES + 1)
            end = robots.ended["yellow 2"]
            self.assertEqual((end["programma"], end["uscita"], end["errori"]), ("rotto", 3, ["pin 99"]))
            self.assertEqual(robots.restart("yellow 2").label, "rotto")  # the reset button


class ApiTest(unittest.TestCase):
    """The routes of the test field and POST /api/flash/<robot>, through HTTP."""

    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.root = os.path.join(self.folder, "progetto")
        os.makedirs(os.path.join(self.root, "logs"))
        self.fakes = Fakes(self.folder)
        self.app = app.App(root=self.root)
        self.app.usb_numbers = ANY_PORT
        self.app.new_field = lambda fast=False, stream=False: self.fakes.field(self.app.usb_ports(), self.root)
        self.server = app.serve(self.app, port=0)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.addCleanup(self.app.field_shutdown)
        self.client = app.Client(self.server, self.app)

    def test_field_off(self):
        code, state = self.client.call("GET", "/api/campo")
        self.assertEqual((code, state["acceso"], state["porte"]["blu2"]), (200, False, 8654))
        for path, body in (("/api/campo/riavvia", {"robot": "giallo1"}), ("/api/campo/posto", {"cosa": "tutto"}),
                           ("/api/campo/stop", {})):
            code, res = self.client.call("POST", path, body)
            self.assertEqual(code, 400)
            self.assertIn("spento", res["error"])
        code, st = self.client.call("GET", "/api/status")
        self.assertEqual(st["campo"], {"acceso": False})

    def open(self):
        field = self.app.open_field()
        self.assertTrue(field.wait_ready(10))
        return field

    def test_serial_monitor_and_place(self):
        field = self.open()
        field.flash("giallo2", [sys.executable, "-c", "import sys\nfor l in sys.stdin.buffer: "
                                "sys.stdout.buffer.write(b'<' + l + b'>'); sys.stdout.flush()"], "eco")
        code, res = self.client.call("POST", "/api/campo/monitor", {"robot": "giallo2", "open": True})
        self.assertEqual((code, res["monitor"]), (200, True))
        self.client.call("POST", "/api/campo/monitor", {"robot": "giallo2", "open": True})  # twice: still one
        self.assertEqual(field.boards["giallo2"].usb.monitors, 1)
        # FF 01 (port open), then the typed line
        self.assertEqual(self.client.call("POST", "/api/campo/serial", {"robot": "giallo2", "text": "ciao\n"})[0], 200)
        self.assertTrue(wait_for(lambda: b"ciao" in field.boards["giallo2"].usb.read(0)[0]))
        code, res = self.client.call("GET", "/api/campo/serial?robot=giallo2&since=0")
        self.assertEqual(code, 200)
        self.assertTrue(res["text"].endswith("ciao\n>"), res)
        code, more = self.client.call("GET", "/api/campo/serial?robot=giallo2&since=%d" % res["next"])
        self.assertEqual(more["text"], "")
        self.client.call("POST", "/api/campo/monitor", {"robot": "giallo2", "open": False})
        self.assertFalse(field.boards["giallo2"].usb.is_open)
        code, res = self.client.call("POST", "/api/campo/posto", {"cosa": "palla", "pos": [0.1, 0.2]})
        self.assertEqual((code, res), (200, {"palla": [0.1, 0.2]}))
        self.assertTrue(wait_for(lambda: self.client.call("GET", "/api/campo")[1]["palla"] == [0.1, 0.2]))
        self.assertEqual(self.client.call("POST", "/api/campo/posto", {"cosa": "robot", "robot": "blu1"})[0], 200)
        self.assertEqual(self.client.call("POST", "/api/campo/posto", {"cosa": "porta"})[0], 400)
        self.assertEqual(self.client.call("GET", "/api/campo/serial?robot=rosso")[0], 400)
        code, res = self.client.call("POST", "/api/campo/svuota", {"robot": "giallo2"})
        self.assertEqual((code, res["programma"]), (200, flash_app.EMPTY))
        self.assertEqual(self.client.call("GET", "/api/status")[1]["campo"], {"acceso": True})
        self.assertEqual(self.client.call("POST", "/api/campo/stop", {})[0], 200)
        self.assertFalse(field.running)

    def test_controls(self):
        move = lambda **b: self.client.call("POST", "/api/campo/comando", dict({"robot": "giallo1", "kind": "pot", "n": 0, "value": 0.5}, **b))  # noqa: E731
        code, res = move()
        self.assertEqual(code, 400)
        self.assertIn("spento", res["error"])
        field = self.open()
        for wrong in ({"kind": "motor"}, {"n": -1}, {"n": True}, {"n": 1.5}, {"value": 2}, {"value": None}, {"value": float("nan")},
                      {"robot": "rosso"}):
            self.assertEqual(move(**wrong)[0], 400, wrong)
        self.assertEqual(move()[0], 200)
        self.assertEqual(move(kind="switch", n=1, value=1)[0], 200)
        self.assertEqual(move(value=0.25)[0], 200)
        path = field.boards["giallo1"].controls
        with open(path, encoding="utf-8") as f:
            self.assertEqual(f.read(), "pot 0 0.25\nswitch 1 1\n")
        # The program is told where they are.
        field.flash("giallo1", [sys.executable, "-c", "import os; print(os.environ['ICARO_CONTROLS'], flush=True)"], "p")
        self.assertTrue(wait_for(lambda: os.path.basename(path).encode() in field.boards["giallo1"].usb.read(0)[0]))
        self.assertFalse(os.path.exists(field.boards["blu1"].controls))

    def test_load_turns_the_field_on(self):
        """"Accendi e carica": one click with the field off; without "accendi" it is an error."""
        exe = os.path.join(self.root, "controllers", "uno", flash_app.exe_name("uno", self.app.windows))
        os.makedirs(os.path.dirname(exe), exist_ok=True)
        write(exe, "x")
        done = []
        self.app.check_sketch = lambda name: name
        self.app.build = lambda job, names: done.append(("build", names))
        self.app.checked_flash = lambda robot, argv, label, *a, **k: done.append(("flash", robot, label, self.app.field.running)) or {}
        code, res = self.client.call("POST", "/api/campo/carica", {"robot": "blu1", "sketch": "uno"})
        self.assertEqual(code, 400)
        self.assertIn("spento", res["error"])
        code, res = self.client.call("POST", "/api/campo/carica", {"robot": "blu1", "sketch": "uno", "accendi": {"modello": "manca"}})
        self.assertEqual((code, done), (400, []))
        code, job = self.client.call("POST", "/api/campo/carica", {"robot": "blu1", "sketch": "uno", "accendi": {"fast": True}})
        self.assertEqual(code, 200)
        self.assertTrue(wait_for(lambda: self.app.jobs.current.state != "running"))
        self.assertEqual((self.app.jobs.current.state, self.app.jobs.current.error), ("done", None))
        self.assertEqual(done, [("build", ["uno", flash_app.EMPTY]), ("flash", "blu1", "uno", True)])
        # Already on: only the program.
        done.clear()
        self.client.call("POST", "/api/campo/carica", {"robot": "blu2", "sketch": "uno", "accendi": {"fast": True}})
        self.assertTrue(wait_for(lambda: self.app.jobs.current.state != "running"))
        self.assertEqual(done, [("build", ["uno"]), ("flash", "blu2", "uno", True)])

    def test_robot_of_the_field(self):
        """The configuration of the Costruttore on the four robots, in a world that goes at the end."""
        del self.app.new_field  # the real one, with a fake Webots
        os.makedirs(os.path.join(self.root, "worlds"))
        for name in (flash_app.FIELD_WORLD,):
            shutil.copy(os.path.join(ROOT, "worlds", name), os.path.join(self.root, "worlds"))
        os.makedirs(os.path.join(self.root, "robots"), exist_ok=True)
        write(os.path.join(self.root, "robots", "leggero.json"), '{"mass": 0.9}')
        self.assertEqual(self.app.field_model(), "standard")
        self.app.field_model("leggero")
        self.app.require_webots = lambda: "/opt/webots/webots"
        self.app.field_programs = lambda windows=None: ([sys.executable, self.fakes.empty], [sys.executable, self.fakes.supervisor])
        field = self.app.new_field()
        with open(field.temporary, encoding="utf-8") as f:
            self.assertEqual(f.read().count("  mass 0.9"), 4)
        self.assertEqual(field.cmd[-1], field.temporary)
        path = field.temporary
        field.stop()
        self.assertFalse(os.path.exists(path))
        self.assertEqual(self.client.call("GET", "/api/campo")[1]["modello"], "leggero")
        self.assertEqual(self.client.call("POST", "/api/campo/start", {"modello": "manca"})[0], 400)
        os.remove(os.path.join(self.root, "robots", "leggero.json"))  # gone meanwhile: the standard one
        self.assertEqual(self.app.field_model(), "standard")

    def test_live_sensors_and_pins(self):
        code, res = self.client.call("GET", "/api/campo/live?robot=giallo1")
        self.assertEqual((code, res["acceso"], res["live"]), (200, False, None))
        field = self.open()
        # A field of before leaves nothing: its file goes when the field starts again.
        self.assertFalse(os.path.exists(field.boards["giallo1"].live))
        code, res = self.client.call("GET", "/api/campo/live?robot=giallo1")
        self.assertEqual((code, res["acceso"], res["live"], res["age"]), (200, True, None, None))
        field.flash("giallo1", [sys.executable, "-c", LIVE, "giallo1"], "dal vivo")
        self.assertTrue(wait_for(lambda: self.client.call("GET", "/api/campo/live?robot=giallo1")[1]["live"]))
        code, res = self.client.call("GET", "/api/campo/live?robot=giallo1")
        self.assertEqual(res["live"]["pins"], [{"pin": 2, "use": "motor 0 pwm"}])
        self.assertGreaterEqual(res["age"], 0)
        self.assertEqual(self.client.call("GET", "/api/campo/live?robot=rosso")[0], 400)
        # Half a file (a writer without the atomic rename): nothing, no error.
        with open(field.boards["blu2"].live, "w", encoding="utf-8") as f:
            f.write('{"robot": ')
        self.assertEqual(self.client.call("GET", "/api/campo/live?robot=blu2")[1]["live"], None)

    def test_programs_are_remembered(self):
        field = self.open()
        self.app.checked_flash("blu1", [sys.executable, "-c", HELLO, "due"], "saluto")
        self.assertEqual(self.client.call("GET", "/api/campo")[1]["caricati"], {"blu1": "saluto"})
        field.stop()
        field = self.open()  # the program goes back on its robot
        self.assertEqual(field.boards["blu1"].program.label, "saluto")
        self.assertEqual(field.boards["blu2"].program.label, flash_app.EMPTY)
        self.assertEqual(app.App(root=self.root).loaded_programs()["blu1"][1], "saluto")  # the next app too
        self.client.call("POST", "/api/campo/svuota", {"robot": "blu1"})
        self.assertEqual(self.client.call("GET", "/api/campo")[1]["caricati"], {})

    def test_match_with_the_loaded_programs(self):
        code, res = self.client.call("POST", "/api/match", {"yellow": "@campo", "blue": "@campo"})
        self.assertEqual(code, 400)
        self.assertIn("nessun programma su giallo1 e giallo2", res["error"])
        hello = [sys.executable, "-c", HELLO, "tre"]
        self.app.remember("giallo2", (hello, "saluto", None))
        code, res = self.client.call("POST", "/api/match", {"yellow": "@campo", "blue": "@campo"})
        self.assertIn("nessun programma su blu1 e blu2", res["error"])
        programs, labels = self.app.team_programs(["yellow"])
        self.assertEqual(programs, {"yellow 1": None, "yellow 2": (hello, "saluto", None)})
        self.assertEqual(labels, {"yellow": "robot: fermo / saluto"})

        field = self.open()
        self.app.field_programs = lambda windows=None: ([sys.executable, self.fakes.empty], None)
        robots = self.app.start_match_robots(programs, "/opt/webots", mock.Mock())
        self.addCleanup(robots.stop)
        self.assertFalse(field.running)  # the same robots and USB ports
        webots = subprocess.Popen(SLEEPER)
        self.addCleanup(webots.wait)
        self.addCleanup(webots.kill)
        robots.attach(webots)
        robots.feed("ipc://1299/yellow%201")
        robots.feed("ipc://1299/yellow%202")
        state = self.client.call("GET", "/api/campo")[1]
        self.assertEqual([r["programma"] for r in state["partita"]["robot"]], [flash_app.EMPTY, "saluto"])
        # An upload for a robot of the match goes to the match; the Serial view reads it.
        res = self.app.checked_flash("giallo1", hello, "nuovo")
        self.assertTrue(res["partita"])
        self.assertEqual(robots.boards["yellow 1"].program.label, "nuovo")
        self.assertEqual(self.app.loaded_programs()["giallo1"][1], "nuovo")
        self.assertTrue(wait_for(lambda: "ciao da tre" in self.client.call(
            "GET", "/api/campo/serial?robot=giallo1&since=0")[1]["text"]))
        with self.assertRaises(UserError) as e:  # not a robot of the match: no test field meanwhile
            self.app.checked_flash("blu1", hello, "x", open_field=True)
        self.assertIn("partita", str(e.exception))
        robots.stop()
        self.assertIsNone(self.client.call("GET", "/api/campo")[1]["partita"])

    def test_kept_programs(self):
        self.app.windows = False
        paths = [self.app.keep_program("blu1", data=b"%d" % i) for i in range(6)]
        folder = os.path.join(self.root, "logs", flash_app.PROGRAMS)
        self.assertEqual(sorted(os.listdir(folder)), ["blu1-3", "blu1-4", "blu1-5", "blu1-6"])
        self.assertEqual(os.path.basename(paths[-1]), "blu1-6")
        if os.name != "nt":
            self.assertTrue(os.access(paths[-1], os.X_OK))

    @unittest.skipIf(os.name == "nt", "the uploaded program is a Python script with #!: not a Windows program")
    def test_upload_with_the_tool(self):
        program = write(os.path.join(self.folder, "build", "programma"),
                        "#!%s\n%s" % (sys.executable, HELLO), 0o755)
        contact = flash_app.write_contact(self.server.server_address[1], self.app.token, self.root,
                                          os.path.join(self.folder, "app.json"))
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"ICARO_SIM_APP": contact}), contextlib.redirect_stdout(out):
            status = icaro_upload.main(["--robot", "blu1", "--label", "attaccante", program])
        self.assertEqual(status, 0)
        field = self.app.field  # the field opened for the upload
        self.assertIn("attaccante gira su blu1. Serial Monitor: socket://localhost:%d" % field.boards["blu1"].usb.number,
                      out.getvalue())
        self.assertTrue(wait_for(lambda: b"ciao da" in field.boards["blu1"].usb.read(0)[0]))
        self.assertEqual(field.state()["robot"][2]["programma"], "attaccante")
        # A program that ends at once: the tool says why.
        broken = write(os.path.join(self.folder, "build", "rotto"),
                       "#!%s\nimport sys\nsys.stderr.write('wiring: pin 99\\n')\nsys.exit(2)\n" % sys.executable, 0o755)
        err = io.StringIO()
        with mock.patch.dict(os.environ, {"ICARO_SIM_APP": contact}), contextlib.redirect_stderr(err):
            self.assertEqual(icaro_upload.main(["--robot", "blu1", broken]), 1)
        self.assertIn("rotto è uscito subito (codice 2): wiring: pin 99", err.getvalue())
        self.assertEqual(self.app.loaded_programs()["blu1"][1], "attaccante")  # the next match gets the good one

    def test_upload_errors(self):
        contact = flash_app.write_contact(self.server.server_address[1], self.app.token, self.root,
                                          os.path.join(self.folder, "app.json"))
        program = write(os.path.join(self.folder, "p"), "x")
        with self.assertRaises(icaro_upload.UploadError) as e:
            icaro_upload.upload(program, "rosso1", contact=contact)
        self.assertIn("giallo1, giallo2, blu1, blu2", str(e.exception))
        with self.assertRaises(icaro_upload.UploadError) as e:
            icaro_upload.upload(os.path.join(self.folder, "manca"), "giallo1", contact=contact)
        self.assertIn("la compilazione è riuscita?", str(e.exception))
        with self.assertRaises(icaro_upload.UploadError) as e:
            icaro_upload.upload(program, "giallo1", contact=os.path.join(self.folder, "nessuna.json"))
        self.assertIn("ICARO Sim non è aperta", str(e.exception))
        empty = write(os.path.join(self.folder, "vuoto"), "")
        with self.assertRaises(icaro_upload.UploadError) as e:
            icaro_upload.upload(empty, "giallo1", contact=contact)
        self.assertIn("il programma è vuoto", str(e.exception))
        code, res = self.client.call("POST", "/api/flash/rosso1", raw=b"x")
        self.assertEqual(code, 400)
        self.assertIn("robot sconosciuto", res["error"])
        self.assertIsNone(self.app.field)  # nothing opened for a bad upload
        stale = flash_app.write_contact(1, "x", self.root, os.path.join(self.folder, "vecchio.json"))
        with self.assertRaises(icaro_upload.UploadError) as e:
            icaro_upload.upload(program, "giallo1", contact=stale, timeout=5)
        self.assertIn("non risponde", str(e.exception))


if __name__ == "__main__":
    unittest.main()
