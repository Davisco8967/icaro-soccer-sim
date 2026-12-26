"""Unit tests for the app (app/icaro_app.py, app/omni_app.py), without Webots: helpers, jobs,
and the HTTP API on a temporary project (token, cookie, sketches, robots, uploads, telemetry,
calibration, omni camera)."""

import base64
import gzip
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
from unittest import mock
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "app"))

import flash_app  # noqa: E402
import icaro_app as app  # noqa: E402
import omni_app  # noqa: E402
import series  # noqa: E402
from sketches import UserError  # noqa: E402


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


# A 10 cm cube on the floor, as Fusion exports an .obj (Importa da Fusion).
CUBE_OBJ = ("".join("v %g %g %g\n" % (x, y, z) for x in (-0.05, 0.05) for y in (-0.05, 0.05) for z in (0, 0.1))
            + "".join("f %d %d %d\n" % f for f in ((1, 3, 4), (1, 4, 2), (5, 6, 8), (5, 8, 7), (1, 2, 6), (1, 6, 5),
                                                  (3, 7, 8), (3, 8, 4), (1, 5, 7), (1, 7, 3), (2, 4, 8), (2, 8, 6)))
            ).encode("utf-8")


class HelpersTest(unittest.TestCase):
    def test_clean(self):
        self.assertEqual(app.clean({"a": [1.0, float("nan")], "b": float("inf"), "c": "x"}),
                         {"a": [1.0, None], "b": None, "c": "x"})

    def test_make_command(self):
        self.assertEqual(app.make_command(["build"], windows=True), ["cmd", "/c", "make.cmd", "build"])
        self.assertEqual(app.make_command(["build"], windows=False), ["make", "build"])

    def test_compiler_errors(self):
        lines = ["# compiling x.cpp", "../../sketches/x/x.ino:12:5: error: expected ';' before '}' token",
                 "x.cpp:3: warning: unused", "In file included from x.cpp:2:", "make: *** [x] Error 1"]
        errors = app.compiler_errors(lines, "x")
        self.assertEqual(errors[0], {"file": "sketches/x/x.ino", "line": 12, "col": 5, "kind": "error",
                                     "message": "expected ';' before '}' token"})
        self.assertEqual((errors[1]["file"], errors[1]["kind"], errors[1]["col"]), ("controllers/x/x.cpp", "warning", 0))
        self.assertEqual(len(errors), 2)

    def test_webots_version(self):
        top = tempfile.mkdtemp()
        try:
            layouts = {"linux": ("webots", ""), "mac": (os.path.join("Contents", "MacOS", "webots"), "Contents"),
                       "win": (os.path.join("msys64", "ucrt64", "bin", "webots.exe"), "")}
            for name, (exe, home) in layouts.items():
                base = os.path.join(top, name)
                write(os.path.join(base, exe), "")
                write(os.path.join(base, home, "resources", "version.txt"), "R2027a\n")
                self.assertEqual(app.webots_version(os.path.join(base, exe)), "R2027a", name)
            self.assertIsNone(app.webots_version(os.path.join(top, "nothing", "webots")))
            self.assertIsNone(app.webots_version(None))
        finally:
            shutil.rmtree(top)

    def test_compiler_status(self):
        none = lambda name: None  # noqa: E731
        self.assertFalse(app.compiler_status(None, platform="win32")["ok"])
        self.assertIn("xcode-select --install", app.compiler_status(
            None, platform="darwin", which=lambda n: "/usr/bin/make",
            run=lambda *a, **k: subprocess.CompletedProcess(a, 2))["hint"])
        self.assertTrue(app.compiler_status(None, platform="darwin", which=lambda n: "/usr/bin/" + n,
                                            run=lambda *a, **k: subprocess.CompletedProcess(a, 0))["ok"])
        # Without the Command Line Tools the page offers to install them (not when only make is missing).
        self.assertTrue(app.compiler_status(None, platform="darwin", which=lambda n: "/usr/bin/make",
                                            run=lambda *a, **k: subprocess.CompletedProcess(a, 2))["install"])
        self.assertFalse(app.compiler_status(None, platform="darwin", which=none,
                                             run=lambda *a, **k: subprocess.CompletedProcess(a, 0))["install"])
        self.assertFalse(app.compiler_status(None, platform="linux", which=none)["ok"])
        self.assertTrue(app.compiler_status(None, platform="linux", which=lambda n: "/usr/bin/" + n)["ok"])

    def test_safe_log_path(self):
        logs = tempfile.mkdtemp()
        try:
            self.assertEqual(app.safe_log_path("a/b.csv", logs), os.path.join(os.path.realpath(logs), "a", "b.csv"))
            for bad in ("../x.csv", "/etc/passwd", "", "a/../../x", None, "a\0b"):
                with self.assertRaises(UserError, msg=repr(bad)):
                    app.safe_log_path(bad, logs)
        finally:
            shutil.rmtree(logs)

    def test_upload_name(self):
        self.assertEqual(app.upload_name("../../prova vera.csv"), "prova_vera.csv")
        self.assertEqual(app.upload_name("C:\\dati\\seriale.txt"), "seriale.txt")
        self.assertEqual(app.upload_name(".bashrc"), "bashrc.csv")
        self.assertEqual(app.upload_name(""), "file.csv")

    def test_stamp_text(self):
        self.assertEqual(app.stamp_text("20261104_165151"), "04/11/2026 16:51")
        self.assertEqual(app.stamp_text("x"), "x")

    def test_live_state(self):
        events = [{"t": 0.0, "half": 1, "event": "match_start"},
                  {"t": 12.0, "half": 1, "event": "goal", "team": "blue", "score": {"yellow": 0, "blue": 1}},
                  {"t": 20.0, "half": 2, "event": "kickoff", "team": "yellow"}]
        live = app.live_state(events)
        self.assertEqual((live["score"], live["half"], live["t"], live["ended"]), ({"yellow": 0, "blue": 1}, 2, 20.0, False))
        self.assertEqual([e["event"] for e in live["events"]], ["goal"])
        self.assertTrue(app.live_state(events + [{"t": 30, "event": "match_end", "score": {}}])["ended"])

    def test_rules_result(self):
        good = ["INFO ROBOT4: 9 solids, 20 bounding shapes, diameter 0.2170 m, height 0.1580 m, mass 1.4500 kg, "
                "capture zone 0.0140 m",
                "WARN ROBOT4: LED 0 is red or orange (hue 0 deg): cover it",
                "INFO ROBOT3: 8 solids, 18 bounding shapes, diameter 0.2170 m, height 0.1580 m, mass 1.4500 kg",
                "PASS test_rules_robot (20 checks, t=0.004 s)"]
        self.assertEqual(app.rules_result(good), {"ok": True, "diameter": 0.217, "height": 0.158, "mass": 1.45,
                                                  "capture": 0.014, "problems": [],
                                                  "warnings": ["il LED 0 è rosso o arancione: la camera di un avversario "
                                                               "può scambiarlo per la palla, il regolamento chiede di coprirlo"]})
        self.assertIsNone(app.rules_result(good[2:], "ROBOT3")["capture"])  # older output: not measured
        bad = good[:2] + ["FAIL ROBOT4: mass 1.6000 kg, rules <= 1.5 kg", "FAIL ROBOT3: mass 1.6000 kg, rules <= 1.5 kg",
                          "FAIL test_rules_robot: 2 of 20 checks failed"]
        res = app.rules_result(bad)
        self.assertFalse(res["ok"])
        self.assertEqual(res["problems"], ["massa 1.6000 kg: il regolamento vuole al massimo 1.5 kg"])  # in Italian
        self.assertEqual(app.rules_text("ROBOT4: something new"), "ROBOT4: something new")  # unknown: as it is
        self.assertFalse(app.rules_result([])["ok"])

    def test_open_folder(self):
        calls = []
        app.open_folder("/x", platform="darwin", popen=lambda cmd, **k: calls.append(cmd))
        app.open_folder("/x", platform="linux", popen=lambda cmd, **k: calls.append(cmd))
        self.assertEqual(calls, [["open", "/x"], ["xdg-open", "/x"]])


TELEMETRY = "t,heading,ir0\n" + "".join("%g,%g,%s\n" % (0.004 * i, i % 360, "500" if i == 777 else ("nan" if i == 5 else "0"))
                                       for i in range(1, 2001))
TRIAL = "esempio: ready\n" + "".join("CSV,%s\n" % r for r in ["t_ms,trial,enc0,heading"] +
                                     ["%d,1,%d,0" % (1000 + 10 * i, 5 * i) for i in range(100)]) + "CSV_END\n"


class PosesViewTest(unittest.TestCase):
    def test_half_written_row_and_missing_file(self):
        """Fase 19: a row being written while the match runs is skipped."""
        folder = tempfile.mkdtemp()
        try:
            path = os.path.join(folder, "poses.csv")
            self.assertIsNone(app.poses_view(path))
            write(path, "t,half,phase,ball_x,ball_y,B1_x,B1_y,B1_yaw,B1_state\n"
                        "1.000,2,play,0.1,0.2,0.3,0.4,0.5,in\n1.100,2,play,0.1,0.")
            view = app.poses_view(path)
            self.assertEqual((view["t"], view["half"]), ([1.0], [2]))
            self.assertEqual(view["robots"]["B1"]["out"], [0])
        finally:
            shutil.rmtree(folder)


class SeriesViewTest(unittest.TestCase):
    def test_time_left(self):
        """Fase 24: a running series shows the time left, counting down from its last match."""
        folder = tempfile.mkdtemp()
        try:
            data = {"stamp": "x", "a": "a", "b": "b", "state": "running", "planned": 4, "parallel": 1,
                    "matches": [{"wall_s": 100.0}]}
            series.write_series(folder, data)
            mtime = os.path.getmtime(os.path.join(folder, "series.json"))
            self.assertAlmostEqual(app.series_view(folder, now=mtime + 30)["eta_s"], 270.0)
            self.assertEqual(app.series_view(folder, now=mtime + 1000)["eta_s"], 0.0)
            series.write_series(folder, dict(data, state="finished"))
            self.assertIsNone(app.series_view(folder)["eta_s"])
        finally:
            shutil.rmtree(folder)


class CsvTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.path = os.path.join(self.folder, "telemetry_x.csv")
        write(self.path, TELEMETRY)

    def tearDown(self):
        shutil.rmtree(self.folder)

    def test_header_and_time_column(self):
        self.assertEqual(app.csv_header(self.path), ["t", "heading", "ir0"])
        trial = os.path.join(self.folder, "prova.csv")
        write(trial, TRIAL)
        self.assertEqual(app.csv_header(trial), ["t_ms", "trial", "enc0", "heading"])
        self.assertEqual(app.time_column(["t_ms", "trial"]), ("t_ms", 0.001))
        self.assertEqual(app.time_column(["a", "b"]), ("a", 1.0))

    def test_columns_and_downsampling_keep_peaks(self):
        cache = app.ColumnCache()
        t, cols = cache.get(self.path, ["ir0", "heading"])
        self.assertEqual(len(t), 2000)
        self.assertTrue(cols["ir0"][4] != cols["ir0"][4])  # nan
        out = app.downsample(t, cols, points=100)
        self.assertLessEqual(len(out["t"]), 100)
        self.assertEqual(max(v for v in out["max"]["ir0"] if v is not None), 500)
        self.assertEqual(out["rows"], 2000)
        part = app.downsample(t, cols, t0=1.0, t1=2.0, points=1000)
        self.assertTrue(all(1.0 <= x <= 2.0 for x in part["t"]))
        self.assertEqual(part["min"]["heading"], part["max"]["heading"])  # few rows: no buckets
        with self.assertRaises(UserError):
            cache.get(self.path, ["nope"])

    def test_cache_reads_a_changed_file_again(self):
        cache = app.ColumnCache()
        self.assertEqual(len(cache.get(self.path, ["ir0"])[0]), 2000)
        write(self.path, "t,ir0\n0,1\n1,2\n")
        self.assertEqual(list(cache.get(self.path, ["ir0"])[1]["ir0"]), [1.0, 2.0])

    def test_cache_smaller_than_one_request(self):
        # A request for more columns than the cache keeps must not evict its own columns.
        cache = app.ColumnCache(limit=2)
        t, cols = cache.get(self.path, ["ir0", "heading"])
        self.assertEqual((len(t), len(cols["ir0"]), len(cols["heading"])), (2000, 2000, 2000))
        t, cols = cache.get(self.path, ["heading"])
        self.assertEqual(len(cols["heading"]), 2000)

    def test_trial_time_in_seconds(self):
        trial = os.path.join(self.folder, "prova.csv")
        write(trial, TRIAL)
        t, cols = app.ColumnCache().get(trial, ["enc0"])
        self.assertEqual((t[0], t[1], len(cols["enc0"])), (1.0, 1.01, 100))

    def test_thin(self):
        self.assertEqual(app.thin(list(range(10)), 5), [0, 2, 4, 6, 8])
        self.assertEqual(app.thin([1, 2], 600), [1, 2])

    def test_csv_files(self):
        write(os.path.join(self.folder, "match_20261104_165151", "telemetry_yellow_1.csv"), "t,a\n0,1\n")
        write(os.path.join(self.folder, "uploads", "vera.csv"), "t_ms,trial\n")
        write(os.path.join(self.folder, "match_20261104_165151", "textures", "x.csv"), "")
        files = {f["file"]: f for f in app.csv_files(self.folder)}
        self.assertEqual(set(files), {"telemetry_x.csv", "match_20261104_165151/telemetry_yellow_1.csv", "uploads/vera.csv"})
        self.assertEqual(files["match_20261104_165151/telemetry_yellow_1.csv"]["label"], "Partita 04/11/2026 16:51 · yellow 1")
        self.assertEqual(files["telemetry_x.csv"]["kind"], "telemetry")


class JobsTest(unittest.TestCase):
    def setUp(self):
        self.app = app.App(root=ROOT)

    def wait(self, job, timeout=30):
        end = time.monotonic() + timeout
        while job.state == "running" and time.monotonic() < end:
            time.sleep(0.05)
        return job

    def test_process_output_and_result(self):
        def work(job):
            status = self.app.run_process(job, [sys.executable, "-c", "print('uno'); print('due')"])
            return {"status": status}

        job = self.wait(self.app.jobs.start("test", "prova", work))
        self.assertEqual(job.state, "done")
        self.assertEqual(job.result, {"status": 0})
        snap = job.snapshot()
        self.assertEqual(snap["lines"], ["uno", "due"])
        self.assertEqual(job.snapshot(since=1)["lines"], ["due"])
        self.assertEqual(snap["next"], 2)

    def test_one_job_at_a_time_and_stop(self):
        job = self.app.jobs.start("test", "lungo", lambda j: self.app.run_process(
            j, [sys.executable, "-c", "import time; print('via', flush=True); time.sleep(60)"]))
        end = time.monotonic() + 20
        while job.proc is None and time.monotonic() < end:
            time.sleep(0.05)
        with self.assertRaises(UserError):
            self.app.jobs.start("test", "altro", lambda j: None)
        job.stop()
        self.assertEqual(self.wait(job).state, "stopped")
        self.assertEqual(self.wait(self.app.jobs.start("test", "dopo", lambda j: 1)).state, "done")

    def test_errors(self):
        def fail(job):
            raise UserError("niente")

        job = self.wait(self.app.jobs.start("test", "x", fail))
        self.assertEqual((job.state, job.error), ("failed", "niente"))
        job = self.wait(self.app.jobs.start("test", "y", lambda j: 1 / 0))
        self.assertEqual(job.state, "failed")
        self.assertIn("errore interno", job.error)

    def test_line_limit(self):
        job = app.Job(1, "t", "t")
        for i in range(app.MAX_LINES + 10):
            job.log(str(i))
        snap = job.snapshot(since=5)
        self.assertEqual(snap["lines"][0], "10")
        self.assertEqual(snap["next"], app.MAX_LINES + 10)


class ApiTest(unittest.TestCase):
    """The HTTP API on a temporary project with one sketch."""

    def setUp(self):
        self.root = tempfile.mkdtemp()
        write(os.path.join(self.root, "sketches", "esempio", "esempio.ino"), "void setup() {}\nvoid loop() {}\n")
        os.makedirs(os.path.join(self.root, "logs"))
        self.app = app.App(root=self.root)
        self.server = app.serve(self.app, port=0)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.client = app.Client(self.server, self.app)
        self.port = self.server.server_address[1]
        self.plain = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        shutil.rmtree(self.root)

    def test_running_app(self):
        # A second launch finds the open app of the same project through the contact file.
        contact = os.path.join(self.root, "app.json")
        self.assertIsNone(app.running_app(self.root, contact))  # no file
        flash_app.write_contact(self.port, self.app.token, self.root, contact)
        self.assertEqual(app.running_app(self.root, contact),
                         "http://127.0.0.1:%d/?t=%s" % (self.port, self.app.token))
        self.assertIsNone(app.running_app(os.path.join(self.root, "logs"), contact))  # other project
        flash_app.write_contact(self.port, "wrong", self.root, contact)
        self.assertIsNone(app.running_app(self.root, contact))  # 403: not this app
        write(contact, "{broken")
        self.assertIsNone(app.running_app(self.root, contact))

    def raw(self, path, headers=None):
        req = urllib.request.Request("http://127.0.0.1:%d%s" % (self.port, path), headers=headers or {})
        try:
            with self.plain.open(req, timeout=10) as resp:
                return resp.status, resp.read().decode("utf-8"), resp.headers
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode("utf-8"), e.headers

    def test_page_needs_the_token(self):
        self.assertEqual(self.raw("/")[0], 403)
        self.assertEqual(self.raw("/?t=wrong")[0], 403)
        status, page, headers = self.raw("/?t=" + self.app.token)
        self.assertEqual(status, 200)
        self.assertIn(self.app.token, page)
        self.assertIn("SameSite=Strict", headers["Set-Cookie"])
        self.assertEqual(self.raw("/ui/app.js")[0], 403)  # no cookie
        cookie = {"Cookie": "icaro_%d=%s" % (self.port, self.app.token)}
        self.assertEqual(self.raw("/ui/app.js", cookie)[0], 200)
        self.assertEqual(self.raw("/ui/../icaro_app.py", cookie)[0], 404)
        self.assertEqual(self.raw("/?t=" + self.app.token, {"Host": "evil.example:%d" % self.port})[0], 403)

    def test_api_needs_the_header(self):
        cookie = {"Cookie": "icaro_%d=%s" % (self.port, self.app.token)}
        self.assertEqual(self.raw("/api/status", cookie)[0], 403)
        status, st = self.client.call("GET", "/api/status")
        self.assertEqual(status, 200)
        self.assertEqual([s["name"] for s in st["sketches"]], ["esempio"])
        self.assertEqual(st["sketches"][0]["state"], "da compilare")
        self.assertEqual(st["robots"], ["standard"])
        self.assertIsNone(st["job"])
        for key in ("webots", "webots_download", "compiler", "templates", "demos", "matches"):
            self.assertIn(key, st)
        self.assertEqual(self.client.call("GET", "/api/nope")[0], 404)
        self.assertEqual(self.client.call("POST", "/api/sketch/new", raw=b"{not json")[0], 400)
        self.assertEqual(self.client.call("POST", "/api/sketch/new", raw=b"[1]")[0], 400)

    def test_new_sketch(self):
        status, res = self.client.call("POST", "/api/sketch/new", {"name": "mio", "template": "base"})
        self.assertEqual(status, 200)
        self.assertEqual(res["path"], os.path.join(self.root, "sketches", "mio", "src", "main.cpp"))
        self.assertTrue(os.path.isfile(os.path.join(self.root, "sketches", "mio", "platformio.ini")))
        self.assertTrue(os.path.isfile(os.path.join(self.root, "controllers", "mio", "Makefile")))
        status, res = self.client.call("POST", "/api/sketch/new", {"name": "mio"})
        self.assertEqual(status, 400)
        self.assertIn("esiste già", res["error"])
        info = next(s for s in self.client.call("GET", "/api/status")[1]["sketches"] if s["name"] == "mio")
        self.assertTrue(info["platformio"])
        self.assertEqual(info["path"], os.path.join(self.root, "sketches", "mio", "src", "main.cpp"))
        # The board of a PlatformIO project is in its platformio.ini, not chosen in the app.
        status, res = self.client.call("POST", "/api/sketch/board", {"name": "mio", "board": "teensy41"})
        self.assertEqual(status, 400)
        self.assertIn("platformio.ini", res["error"])

    def test_import_platformio_project(self):
        """Importa progetto PlatformIO: the robot's project, copied into sketches/; Aggiorna
        replaces its sources."""
        project = os.path.join(self.root, "fuori", "robot")
        write(os.path.join(project, "platformio.ini"), "[env:teensy41]\nplatform = teensy\nboard = teensy41\n"
              "framework = arduino\n")
        write(os.path.join(project, "src", "main.cpp"), "#include <Arduino.h>\nvoid setup() {}\nvoid loop() {}\n")
        write(os.path.join(project, ".pio", "build", "teensy41", "firmware.hex"), "x")
        status, res = self.client.call("POST", "/api/sketch/import", {"name": "robot", "folder": project})
        self.assertEqual(status, 200, res)
        self.assertFalse(os.path.exists(os.path.join(self.root, "sketches", "robot", ".pio", "build")))
        info = next(s for s in self.client.call("GET", "/api/status")[1]["sketches"] if s["name"] == "robot")
        self.assertEqual(info["board"], "teensy41")
        self.assertEqual(self.client.call("POST", "/api/sketch/import", {"name": "robot", "folder": project})[0], 400)
        write(os.path.join(project, "src", "main.cpp"), "#include <Arduino.h>\n// v2\nvoid setup() {}\nvoid loop() {}\n")
        status, res = self.client.call("POST", "/api/sketch/import", {"name": "robot", "folder": project, "update": True})
        self.assertEqual(status, 200, res)
        with open(os.path.join(self.root, "sketches", "robot", "src", "main.cpp"), encoding="utf-8") as f:
            self.assertIn("v2", f.read())
        status, res = self.client.call("POST", "/api/sketch/import", {"name": "altro", "folder": self.root})
        self.assertEqual(status, 400)
        self.assertIn("non è un progetto PlatformIO", res["error"])
        self.assertEqual(self.client.call("POST", "/api/build", {"sketches": ["nessuno"]})[0], 400)
        self.assertEqual(self.client.call("POST", "/api/match", {"yellow": "esempio", "blue": "x"})[0], 400)

    def test_match_per_robot(self):
        """Robot 2 of a team (fase 16): as robot 1 when the request has no key for it; its own
        sketch, configuration and camera otherwise (a null camera: none)."""
        write(os.path.join(self.root, "sketches", "portiere", "portiere.ino"), "void setup() {}\nvoid loop() {}\n")
        write(os.path.join(self.root, "openmv", "cam", "main.py"), "# cam\n")
        write(os.path.join(self.root, "robots", "leggero.json"), '{"mass": 1.2}')
        calls = []

        def play(yellow, blue, half, fast, record, telemetry, configs, names, webots, **kw):
            calls.append({"sketches": (yellow, blue), "configs": configs, "names": names, "cameras": kw["cameras"],
                          "field_only": kw["field_only"], "view": kw["view"], "stream": kw["stream"], "rules": kw["rules"]})
            return {"stamp": kw["stamp"], "score": {"yellow": 0, "blue": 0}}

        def run(body, fast=True):
            status, snap = self.client.call("POST", "/api/match", dict(body, half=10, fast=fast))
            self.assertEqual(status, 200, snap)
            end = time.monotonic() + 10
            while self.app.jobs.current.state == "running" and time.monotonic() < end:
                time.sleep(0.02)
            self.assertEqual(self.app.jobs.current.state, "done", self.app.jobs.current.snapshot())
            return calls[-1]

        with mock.patch.object(app.match, "play", play), mock.patch.object(self.app, "require_webots", lambda: "w"), \
                mock.patch.object(self.app, "build", lambda job, names: None):
            same = run({"yellow": "esempio", "blue": "esempio", "blue_camera": "cam"})
            self.assertEqual(same["sketches"], (("esempio", "esempio"), ("esempio", "esempio")))
            self.assertEqual(same["names"], {"yellow": ("standard", "standard"), "blue": ("standard", "standard")})
            self.assertEqual(same["cameras"], {"yellow": (None, None), "blue": ("cam", "cam")})
            two = run({"yellow": "esempio", "blue": "esempio", "yellow2": "portiere", "yellow2_robot": "leggero",
                       "yellow2_camera": "cam", "blue_camera": "cam", "blue2_camera": None})
            self.assertEqual(two["sketches"], (("esempio", "portiere"), ("esempio", "esempio")))
            self.assertEqual(two["names"], {"yellow": ("standard", "leggero"), "blue": ("standard", "standard")})
            self.assertEqual(two["configs"]["yellow"], ({}, {"mass": 1.2}))
            self.assertEqual(two["cameras"], {"yellow": (None, "cam"), "blue": ("cam", None)})
            self.assertIn("esempio / portiere", self.app.jobs.current.snapshot()["title"])
            # Fase 19: "Solo il campo" only with the 3D window (fase 27a: the window of Webots).
            self.assertFalse(same["field_only"])
            self.assertFalse(run({"yellow": "esempio", "blue": "esempio", "field_only": True})["field_only"])
            window = run({"yellow": "esempio", "blue": "esempio", "field_only": True, "view3d": "window"}, fast=False)
            self.assertEqual((window["field_only"], window["stream"]), (True, False))
            # Fase 27a: the 3D view inside the app by default, not with a fast match.
            inside = run({"yellow": "esempio", "blue": "esempio", "field_only": True}, fast=False)
            self.assertEqual((inside["field_only"], inside["stream"]), (False, True))
            self.assertFalse(same["stream"])
            # Fase 22: the shot of the 3D view, the stand by default.
            self.assertEqual(same["view"], "tribuna")
            self.assertEqual(run({"yellow": "esempio", "blue": "esempio", "view": "palla"}, fast=False)["view"], "palla")
            # Referee settings (arbitro personalizzabile): official rules by default, checked.
            self.assertIsNone(same["rules"])
            rules = {"preset": "solo_gol", "lop_time": 5}
            self.assertEqual(run({"yellow": "esempio", "blue": "esempio", "rules": rules})["rules"], rules)
            for bad in ({"preset": "nessuno"}, {"lop_time": -3}, {"nuova": 1}, ["x"]):
                status, err = self.client.call("POST", "/api/match", {"yellow": "esempio", "blue": "esempio",
                                                                      "half": 10, "fast": True, "rules": bad})
                self.assertEqual(status, 400, (bad, err))
        for body in ({"yellow2": "nessuno"}, {"yellow2_robot": "nessuno"}, {"yellow2_camera": "nessuna"},
                     {"yellow2": flash_app.FROM_FIELD}, {"view": "panoramica"}):
            status, res = self.client.call("POST", "/api/match", dict(body, yellow="esempio", blue="esempio"))
            self.assertEqual(status, 400, (body, res))
            self.assertNotIn("Webots", res["error"], body)  # refused before looking for Webots

    def test_referee_command(self):
        """The human referee (fase 18): only during a match, into control.json of its folder."""
        status, res = self.client.call("POST", "/api/referee", {"do": "pause"})
        self.assertEqual(status, 400, res)  # no match running
        folder = os.path.join(self.root, "logs", "match_1")
        os.makedirs(folder)
        release = threading.Event()

        def work(job):
            job.events_path = os.path.join(folder, "events.jsonl")
            release.wait(10)

        self.app.jobs.start("match", "Partita", work)
        try:
            end = time.monotonic() + 5
            while self.app.jobs.current.events_path is None and time.monotonic() < end:
                time.sleep(0.01)
            self.assertEqual(self.client.call("POST", "/api/referee", {"do": "pause"}), (200, {"id": 1, "do": "pause"}))
            status, res = self.client.call("POST", "/api/referee", {"do": "damaged", "robot": "Y2"})
            self.assertEqual((status, res["robot"], res["id"]), (200, "Y2", 2))
            for bad in ({"do": "kick"}, {"do": "damaged", "robot": "Z1"}):
                self.assertEqual(self.client.call("POST", "/api/referee", bad)[0], 400)
        finally:
            release.set()
        with open(os.path.join(folder, "control.json"), encoding="utf-8") as f:
            self.assertEqual([c["do"] for c in json.load(f)["commands"]], ["pause", "damaged"])

    def test_match_live(self):
        """The 2D view of the match being played (fase 19): live.json of its folder."""
        self.assertEqual(self.client.call("GET", "/api/match/live"), (200, {"live": None, "running": False}))
        folder = os.path.join(self.root, "logs", "match_20260101_120000")
        os.makedirs(folder)
        release = threading.Event()

        def work(job):
            job.events_path = os.path.join(folder, "events.jsonl")
            release.wait(10)

        self.app.jobs.start("match", "Partita", work)
        try:
            end = time.monotonic() + 5
            while self.app.jobs.current.events_path is None and time.monotonic() < end:
                time.sleep(0.01)
            status, res = self.client.call("GET", "/api/match/live")
            self.assertEqual((status, res["live"], res["running"]), (200, None, True))  # not written yet
            write(os.path.join(folder, "live.json"), json.dumps({"t": 2.5, "ball": [0.1, 0.2], "robots": []}))
            status, res = self.client.call("GET", "/api/match/live")
            self.assertEqual((status, res["live"]["t"], res["live"]["ball"]), (200, 2.5, [0.1, 0.2]))
            self.assertIsNone(res["stream"])
            self.app.jobs.current.stream = 1235  # fase 27a: Webots said where it streams the 3D view
            self.assertEqual(self.client.call("GET", "/api/match/live")[1]["stream"], 1235)
        finally:
            release.set()

    def test_view3d_choice(self):
        """Fase 27a: the 3D view inside the app unless the Webots window is asked for."""
        self.assertEqual(app.view3d_of({}), "app")
        self.assertEqual(app.view3d_of({"view3d": "window"}), "window")
        with self.assertRaises(UserError):
            app.view3d_of({"view3d": "altrove"})
        with self.assertRaises(UserError):
            self.app.field_start({}, {"view3d": "altrove"})

    def test_web_client_files(self):
        """Fase 27a: Webots' web client under /wwi/, with its addresses pointing to the app;
        only with the cookie, only inside its folder."""
        import webview
        cache = os.path.join(self.root, "wwi")
        write(os.path.join(cache, "WebotsView.js"), "import X from './x.js';\nconst u = '%scss/a.css';\n" % webview.REMOTE)
        write(os.path.join(cache, "fonts", "Arial Black.woff2"), "font")

        def offline(url, timeout):
            raise urllib.error.URLError("offline")

        self.app._webview = webview.Client(None, cache=cache, opener=offline)
        cookie = {"Cookie": "icaro_%d=%s" % (self.port, self.app.token)}
        self.assertEqual(self.raw("/wwi/WebotsView.js")[0], 403)
        status, text, headers = self.raw("/wwi/WebotsView.js", cookie)
        self.assertEqual(status, 200)
        self.assertIn("'/wwi/css/a.css'", text)
        self.assertTrue(headers["Content-Type"].startswith("text/javascript"))
        self.assertEqual(self.raw("/wwi/fonts/Arial%20Black.woff2", cookie)[:2], (200, "font"))
        self.assertEqual(self.raw("/wwi/%2e%2e/icaro_app.py", cookie)[0], 404)
        self.assertEqual(self.raw("/wwi/nodes/Missing.js", cookie)[0], 502)  # not here, no internet

    def test_match_poses(self):
        """The 2D replay of a match (fase 19): poses.csv by column, events, telemetry files."""
        folder = os.path.join(self.root, "logs", "match_20260101_120000")
        write(os.path.join(folder, "poses.csv"),
              "t,half,phase,ball_x,ball_y,Y1_x,Y1_y,Y1_yaw,Y1_state\n"
              "0.000,1,start,0.0000,0.0000,-0.3000,0.0000,0.0000,in\n"
              "0.100,1,play,0.0500,-0.0100,-0.2900,0.0100,0.1000,out\n")
        write(os.path.join(folder, "events.jsonl"),
              '{"t": 0.05, "half": 1, "event": "out_of_bounds", "robot": "Y1"}\n{"t": 0.0, "event": "kickoff"}\n')
        write(os.path.join(folder, "telemetry_Y1.csv"), "t,heading\n0,0\n")
        status, res = self.client.call("GET", "/api/match/poses?id=match_20260101_120000")
        self.assertEqual(status, 200, res)
        self.assertEqual((res["t"], res["half"], res["phase"]), ([0.0, 0.1], [1, 1], ["start", "play"]))
        self.assertEqual(res["ball"], [[0.0, 0.05], [0.0, -0.01]])
        self.assertEqual(res["robots"]["Y1"], {"x": [-0.3, -0.29], "y": [0.0, 0.01], "yaw": [0.0, 0.1], "out": [0, 1]})
        self.assertEqual([e["event"] for e in res["events"]], ["out_of_bounds"])  # only the shown ones
        self.assertEqual(res["telemetry"], ["telemetry_Y1.csv"])
        self.assertEqual(self.client.call("GET", "/api/match/poses?id=../x")[0], 400)
        os.makedirs(os.path.join(self.root, "logs", "match_20250101_120000"))
        self.assertEqual(self.client.call("GET", "/api/match/poses?id=match_20250101_120000")[0], 400)

    def test_field_for_the_2d_view(self):
        """Fase 19: the geometry of the field in the status and its lines as an image."""
        field = self.client.call("GET", "/api/status")[1]["field"]
        self.assertEqual(field["hx"], app.rcj_rules.HX)
        cookie = {"Cookie": "icaro_%d=%s" % (self.port, self.app.token)}
        req = urllib.request.Request("http://127.0.0.1:%d/field.png" % self.port, headers=cookie)
        with self.plain.open(req, timeout=10) as resp:
            self.assertEqual(resp.headers["Content-Type"], "image/png")
            self.assertEqual(resp.read(8), b"\x89PNG\r\n\x1a\n")

    def test_series(self):
        """A series (fase 17): A with the yellow settings, B with the blue ones; its progress in
        the job, its folder in the status and in /api/series."""
        write(os.path.join(self.root, "sketches", "nuovo", "nuovo.ino"), "void setup() {}\nvoid loop() {}\n")
        calls = []

        def run_series(a, b, n, half, parallel, robots=None, robot_names=None, webots=None, root=None, stamp=None,
                       on_start=None, on_match=None, stopped=None, cameras=None, rules=None):
            calls.append({"a": a, "b": b, "n": n, "half": half, "parallel": parallel, "names": robot_names,
                          "rules": rules})
            folder = series.series_folder(stamp, root)
            row = {"number": 1, "seed": 1, "a_team": "yellow", "state": "finished", "result": "W", "for": 2,
                   "against": 0, "fouls_a": 0, "fouls_b": 1, "possession_a": 0.5}
            data = {"stamp": stamp, "a": "nuovo", "b": "esempio", "planned": n, "half": half, "state": "finished",
                    "matches": [row], "summary": app.stats.series_stats([row])}
            series.write_series(folder, data)
            on_match(data, data["matches"][0])
            return dict(data, id=os.path.basename(folder))

        with mock.patch.object(app.series, "run_series", run_series), \
                mock.patch.object(self.app, "require_webots", lambda: "w"), \
                mock.patch.object(self.app, "build", lambda job, names: None):
            status, snap = self.client.call("POST", "/api/series", {"yellow": "nuovo", "blue": "esempio",
                                                                     "blue2": "nuovo", "matches": 4, "parallel": 2,
                                                                     "half": 30, "rules": {"preset": "allenamento"}})
            self.assertEqual(status, 200, snap)
            end = time.monotonic() + 10
            while self.app.jobs.current.state == "running" and time.monotonic() < end:
                time.sleep(0.02)
            job = self.app.jobs.current.snapshot()
        self.assertEqual(job["state"], "done", job)
        self.assertEqual(calls, [{"a": ("nuovo", "nuovo"), "b": ("esempio", "nuovo"), "n": 4, "half": 30.0,
                                  "parallel": 2, "names": {"a": ("standard", "standard"),
                                                           "b": ("standard", "standard")},
                                  "rules": {"preset": "allenamento"}}])
        self.assertEqual(job["series"]["matches"][0]["for"], 2)  # progress while it runs
        self.assertTrue(any("partita 1 (seme 1, A gialla)" in line for line in job["lines"]))
        sid = job["result"]["id"]
        status, st = self.client.call("GET", "/api/status")
        self.assertEqual([(r["id"], r["played"]) for r in st["series"]], [(sid, 1)])
        self.assertNotIn("matches", st["series"][0])
        status, data = self.client.call("GET", "/api/series?id=" + sid)
        self.assertEqual((status, data["summary"]["wins"]), (200, 1))
        self.assertEqual(self.client.call("GET", "/api/series?id=../x")[0], 400)
        self.assertEqual(self.client.call("GET", "/api/series?id=series_20990101_000000")[0], 400)
        for body in ({"matches": 1}, {"matches": "x"}, {"parallel": 0}, {"half": 2}, {"yellow": flash_app.FROM_FIELD},
                     {"blue": "nessuno"}):
            status, res = self.client.call("POST", "/api/series", dict({"yellow": "nuovo", "blue": "esempio"}, **body))
            self.assertEqual(status, 400, (body, res))
            self.assertNotIn("Webots", res["error"], body)  # refused before looking for Webots

    def test_robots(self):
        status, fields = self.client.call("GET", "/api/robot/fields")
        names = [f["name"] for f in fields["fields"]]
        self.assertIn("wheelAngles", names)
        self.assertNotIn("controller", names)
        status, res = self.client.call("POST", "/api/robot/save", {"name": "leggero", "config": {"mass": 1.2}})
        self.assertEqual((status, res["config"]), (200, {"mass": 1.2}))
        self.assertTrue(os.path.isfile(os.path.join(self.root, "robots", "leggero.json")))
        self.assertEqual(self.client.call("GET", "/api/robot?name=leggero")[1]["config"], {"mass": 1.2})
        self.assertEqual(self.client.call("GET", "/api/status")[1]["robots"], ["standard", "leggero"])
        self.assertEqual(self.client.call("POST", "/api/robot/save", {"name": "x", "config": {"mass": "a"}})[0], 400)
        self.assertEqual(self.client.call("POST", "/api/robot/delete", {"name": "leggero"})[0], 200)
        self.assertEqual(self.client.call("GET", "/api/robot?name=leggero")[0], 400)

    def test_robot_wiring(self):
        # Scheda Robot, "Collegamenti": the rows are checked while they are edited.
        status, fields = self.client.call("GET", "/api/robot/fields")
        wiring = [f for f in fields["fields"] if f["name"] == "wiring"][0]
        self.assertEqual(wiring["type"], "MFString")
        status, res = self.client.call("POST", "/api/robot/wiring", {"lines": wiring["default"], "config": {}})
        self.assertEqual((status, res["errors"], res["board"]["title"]), (200, [], "Teensy 4.1"))
        status, res = self.client.call("POST", "/api/robot/wiring",
                                       {"lines": ["kicker = 99", "", "led 0 = 13"], "config": {"mass": 1.2}})
        self.assertEqual(res["errors"], ["riga 1 (kicker = 99): il pin 99 non esiste sulla Teensy 4.1"])
        # The robot's own devices: with 3 wheels there is no motor 3.
        status, res = self.client.call("POST", "/api/robot/wiring",
                                       {"lines": ["motor 3 = pwm=5 dir=9"], "config": {"wheelAngles": [0, 120, 240]}})
        self.assertEqual(res["errors"], ["riga 1 (motor 3 = pwm=5 dir=9): il robot ha 3 motori (da 0 a 2)"])
        for body in ({"lines": "kicker = 3"}, {"lines": ['a"b']}, {"lines": [], "config": {"mass": "x"}}):
            self.assertEqual(self.client.call("POST", "/api/robot/wiring", body)[0], 400, body)
        # A wrong wiring is never saved.
        status, res = self.client.call("POST", "/api/robot/save", {"name": "fili", "config": {"wiring": ["kicker = 99"]}})
        self.assertEqual(status, 400)
        self.assertIn("riga 1", res["error"])
        status, res = self.client.call("POST", "/api/robot/save", {"name": "fili", "config": {"wiring": ["kicker = 33"]}})
        self.assertEqual((status, res["config"]), (200, {"wiring": ["kicker = 33"]}))

    def test_robot_pins(self):
        # Scheda Robot, "Pin della scheda": the board and the use of each wired pin.
        status, res = self.client.call("POST", "/api/robot/pins", {"config": {}})
        self.assertEqual((status, res["board"]["id"], res["errors"]), (200, "teensy41", []))
        self.assertEqual((res["pins"]["2"], res["pins"]["18"], res["pins"]["24"]), ("motor 0 pwm", "Wire SDA", "ir 0"))
        self.assertIn("pwm_pins", res["board"])
        status, res = self.client.call("POST", "/api/robot/pins",
                                       {"config": {"wiring": ["kicker = 33", "led 0 = 99"], "mass": 1.2}})
        self.assertEqual((status, res["pins"]), (200, {"33": "kicker"}))
        self.assertEqual(res["errors"], ["riga 2 (led 0 = 99): il pin 99 non esiste sulla Teensy 4.1"])
        # The robot's own devices: with 3 wheels there is no motor 3.
        status, res = self.client.call("POST", "/api/robot/pins",
                                       {"config": {"wiring": ["motor 3 = pwm=5 dir=9"], "wheelAngles": [0, 120, 240]}})
        self.assertEqual(res["errors"], ["riga 1 (motor 3 = pwm=5 dir=9): il robot ha 3 motori (da 0 a 2)"])
        for body in ({"config": []}, {"config": {"wiring": "kicker = 3"}}, {"config": {"wiring": ['a"b']}}):
            self.assertEqual(self.client.call("POST", "/api/robot/pins", body)[0], 400, body)

    def test_drills(self):
        status, found = self.client.call("GET", "/api/situazioni")
        self.assertEqual((status, found["situazioni"]), (200, []))
        good = {"robot": {"Y1": {"x": -0.2}}, "palla": {"x": 0.3}}
        self.assertEqual(self.client.call("POST", "/api/situazioni/controlla", {"situazione": good})[1], {"ok": True})
        status, res = self.client.call("POST", "/api/situazioni/controlla", {"situazione": {"robot": {}}})
        self.assertEqual((status, res["ok"]), (200, False))
        self.assertIn("robot giallo", res["errore"])
        self.assertEqual(self.client.call("POST", "/api/situazioni/salva", {"nome": "prova", "situazione": good})[0], 200)
        self.assertEqual(self.client.call("POST", "/api/situazioni/salva", {"nome": "prova", "situazione": good})[0], 400)
        for body in ({}, {"nome": "../x", "situazione": good}, {"nome": "a", "situazione": 3}):
            self.assertEqual(self.client.call("POST", "/api/situazioni/salva", body)[0], 400, body)
        run = {"nome": "prova", "situazione": good, "sketch": "esempio_attaccante"}
        for wrong in ({"sketch": "nessuno"}, {"prove": 0}, {"prove": 10 ** 6}, {"seme": "1"}, {"contro": "nessuno"}, {"robot": "nessuno"}):
            self.assertEqual(self.client.call("POST", "/api/situazioni/prova", dict(run, **wrong))[0], 400, wrong)
        self.assertEqual([s["nome"] for s in self.client.call("GET", "/api/situazioni")[1]["situazioni"]], ["prova"])
        self.assertEqual(self.client.call("POST", "/api/situazioni/elimina", {"nome": "prova"})[0], 200)
        self.assertEqual(self.client.call("POST", "/api/situazioni/elimina", {"nome": "prova"})[0], 400)
        import drill_app
        self.assertEqual(drill_app.try_line('referee: {"t": 1, "event": "try_end", "try": 2, "ok": true, "why": "gol", "time": 1.5}'),
                         {"try": 2, "ok": True, "why": "gol", "time": 1.5})
        self.assertIsNone(drill_app.try_line('Y1: "try_end"'))
        self.assertIsNone(drill_app.try_line('referee: {"event": "try_end"'))

    def test_tuning(self):
        # Palestra, "Regola da solo i numeri": the numbers of a sketch, a search, the new sketch.
        path = os.path.join(self.root, "sketches", "esempio", "src", "main.cpp")
        if not os.path.isfile(path):
            path = os.path.join(self.root, "sketches", "esempio", "esempio.ino")
        with open(path, "a", encoding="utf-8") as f:
            f.write("\nconst float DUTY = 0.2f;  // @regola 0.1 .. 0.9\nconst int STEPS = 4;\n")
        good = {"robot": {"Y1": {"x": -0.2}}, "palla": {"x": 0.3}}
        self.client.call("POST", "/api/situazioni/salva", {"nome": "prova", "situazione": good})
        status, res = self.client.call("GET", "/api/regola?sketch=esempio")
        self.assertEqual((status, res["nome"], res["ricerche"]), (200, "esempio_regolato", []))
        found = {r["nome"]: (r["dichiarato"], r["da"], r["a"]) for r in res["costanti"]}
        self.assertEqual(found, {"DUTY": (True, 0.1, 0.9), "STEPS": (False, 2, 6)})
        ask = {"sketch": "esempio", "parametri": {"DUTY": [0.1, 0.9]}, "situazioni": ["prova"], "blu": "esempio", "candidati": 6,
               "prove": 4, "finale": 40}
        for wrong in ({"sketch": "x"}, {"parametri": {}}, {"parametri": []}, {"parametri": {"DUTY": [1, 2]}}, {"parametri": {"NO": [1, 2]}},
                      {"situazioni": []}, {"situazioni": ["boh"]}, {"situazioni": [3]}, {"insieme": 99}, {"candidati": 10 ** 6},
                      {"blu": "x"}, {"robot": "x"}, {"robot": 3}, {"riprendi": "tune_1"}, {"riprendi": "../x"}):
            status, res = self.client.call("POST", "/api/regola/avvia", dict(ask, **wrong))
            self.assertEqual(status, 400, (wrong, res))

        def played(name, yellow, blue, tries, seed, situation, root, env=None, folder=None, **kw):
            duty = float(env["ICARO_TUNE"].split("=")[1])
            os.makedirs(folder)
            return {"id": "x", "problems": [], "drill": {"n": tries, "prove": [
                {"try": i, "ok": duty > 0.4, "why": "gol", "time": 5 - duty} for i in range(tries)]}}

        with mock.patch.object(self.app, "require_webots", return_value="webots"), mock.patch.object(self.app, "build"), \
                mock.patch.object(app.tune_app.tune.scenarios, "run", played):
            status, res = self.client.call("POST", "/api/regola/avvia", ask)
            self.assertEqual(status, 200, res)
            job = self.client.wait()
        self.assertEqual((job["state"], job["result"]["migliore"]["verdetto"]), ("done", "meglio"), job.get("error"))
        self.assertGreater(job["result"]["migliore"]["valori"]["DUTY"], 0.4)
        self.assertNotIn("giocate", job["result"])
        found = self.client.call("GET", "/api/regola?sketch=esempio")[1]["ricerche"]
        self.assertEqual([t["id"] for t in found], [job["result"]["id"]])
        self.assertEqual(self.client.call("POST", "/api/regola/avvia", {"riprendi": found[0]["id"]})[0], 400)  # over
        for name in ("esempio", "../x", None):
            self.assertEqual(self.client.call("POST", "/api/regola/crea", {"id": found[0]["id"], "nome": name})[0], 400, name)
        self.assertEqual(self.client.call("POST", "/api/regola/crea", {"id": found[0]["id"], "nome": "esempio_nuovo"})[0], 200)
        self.assertIn("esempio_nuovo", [s["name"] for s in self.client.call("GET", "/api/status")[1]["sketches"]])

    def test_parts_list(self):
        config = {"wheelAngles": [60, 180, 300], "pezzi": [{"nome": "motore", "massa": 0.1, "x": 0.05, "ruote": True, "costo": 20}]}
        status, res = self.client.call("POST", "/api/componenti/campi", {"config": config})
        self.assertEqual(status, 200)
        self.assertEqual(res["fields"]["mass"][1], "pezzi")
        self.assertAlmostEqual(res["distinta"]["corpo"], 0.3)
        self.assertEqual((res["distinta"]["costo"], res["distinta"]["massimo"]), (60, 1.5))
        config["pezzi"][0]["nome"] = ""  # while typing: a reason, not a 400
        status, res = self.client.call("POST", "/api/componenti/campi", {"config": config})
        self.assertEqual((status, res["fields"]), (200, {}))
        self.assertIn("manca il nome", res["distinta"]["errore"])

    def test_robot_design(self):
        # Scheda Robot, "Come andrà": numbers of the edited robot, beside a saved one.
        call = lambda body: self.client.call("POST", "/api/robot/progetto", body)  # noqa: E731
        status, res = call({"config": {"mass": 1.2}, "confronta": "standard"})
        self.assertEqual(status, 200)
        self.assertEqual((res["robot"]["massa"], res["confronto"]["massa"]), (1.2, 1.45))
        for row in res["righe"]:
            self.assertIn(row["id"], res["robot"])
        self.assertNotIn("confronto", call({"config": {}})[1])
        # A robot that cannot exist: said in words, and never saved.
        status, res = call({"config": {"mass": 50}})
        self.assertEqual(status, 200)
        self.assertIn("mass", res["robot"]["errori"][0])
        status, res = self.client.call("POST", "/api/robot/save", {"name": "pesante", "config": {"mass": 50}})
        self.assertEqual(status, 400)
        self.assertIn("fuori dai limiti", res["error"])
        for body in ({}, {"config": []}, {"config": {"mass": "tanta"}}, {"config": {}, "confronta": "nessuno"}):
            self.assertEqual(call(body)[0], 400, body)

    def test_saved_robots_open(self):
        # Every robot of robots/ opens in the pages that read it: figures, parts list, components.
        # esempio_fusion has a DRV8833, whose wiring is not the default one.
        for name in app.robots.list_configs():
            config = app.robots.load_config(name, self.app.fields, limits=False)
            status, res = self.client.call("POST", "/api/robot/progetto", {"config": config, "confronta": ""})
            self.assertEqual((status, res.get("error")), (200, None), name)
            self.assertNotIn("errori", res["robot"], name)
            status, res = self.client.call("POST", "/api/componenti/campi",
                                           {"componenti": config.get("componenti", {}), "config": config})
            self.assertEqual((status, res.get("error")), (200, None), name)

    def test_components(self):
        # Scheda Robot, "Componenti elettronici": import, slots, fields, wiring on the board.
        folder = os.path.join(self.root, "componenti")
        with mock.patch.object(app.robots, "COMPONENTS", [folder]):
            status, res = self.client.call("GET", "/api/componenti")
            self.assertEqual((status, res["components"]), (200, []))
            self.assertIn("kicker", [s["id"] for s in res["slots"]])
            self.assertIn("forza", [p["name"] for p in res["params"]["solenoide"]])
            text = json.dumps({"tipo": "solenoide", "nome": "Prova", "parametri": {"forza": 90}})
            status, res = self.client.call("POST", "/api/componenti/importa", {"text": text, "filename": "sol.json"})
            self.assertEqual((status, res["id"]), (200, "sol"))
            self.assertTrue(os.path.isfile(os.path.join(folder, "sol.json")))
            self.assertEqual(self.client.call("POST", "/api/componenti/importa", {"text": text, "filename": "sol.json"})[0], 400)
            bad = json.dumps({"tipo": "solenoide", "parametri": {"forza": 0}})
            status, res = self.client.call("POST", "/api/componenti/importa", {"text": bad, "filename": "b.json"})
            self.assertEqual(status, 400)
            self.assertIn("forza", res["error"])
            status, res = self.client.call("POST", "/api/componenti/campi", {"componenti": {"kicker": "sol"}})
            self.assertEqual(res["fields"], {"kickerForce": [90.0, "kicker"]})
            status, res = self.client.call("POST", "/api/robot/save",
                                           {"name": "con_sol", "config": {"componenti": {"kicker": "sol"}}})
            self.assertEqual((status, res["config"]), (200, {"componenti": {"kicker": "sol"}}))
            self.assertEqual(self.client.call("POST", "/api/robot/save",
                                              {"name": "x", "config": {"componenti": {"motori": "sol"}}})[0], 400)
            # The wiring is checked on the robot's microcontroller.
            status, res = self.client.call("POST", "/api/robot/wiring", {"lines": ["led 0 = 13"],
                                           "config": {"componenti": {"microcontrollore": "nano"}}})
            self.assertEqual(status, 400)  # no "nano" in this componenti/
            shutil.copy(os.path.join(ROOT, "componenti", "nano.json"), folder)
            status, res = self.client.call("POST", "/api/robot/wiring", {"lines": ["led 0 = 13", "led 1 = 24"],
                                           "config": {"componenti": {"microcontrollore": "nano"}}})
            self.assertEqual((status, res["board"]["id"]), (200, "nano"))
            self.assertEqual(res["errors"], ["riga 2 (led 1 = 24): il pin 24 non esiste sulla Arduino Nano (ATmega328P)"])
            # The pin map on the microcontroller of the robot.
            status, res = self.client.call("POST", "/api/robot/pins", {"config": {
                "componenti": {"microcontrollore": "nano"}, "wiring": ["led 0 = 13", "ball = A7"]}})
            self.assertEqual((status, res["board"]["id"], res["pins"]), (200, "nano", {"13": "led 0", "21": "ball"}))
            self.assertEqual(res["board"]["pwm_pins"], [3, 5, 6, 9, 10, 11])
            # The form of the editor: live check (never a 400), save, what the robot gets.
            status, res = self.client.call("GET", "/api/componenti")
            self.assertEqual(res["used_by"]["sol"], ["con_sol"])
            self.assertEqual(res["fields"]["solenoide"]["forza"][0]["field"], "kickerForce")
            self.assertIn("teensy41", [b["id"] for b in res["boards"]])
            self.assertEqual([p["input"]["kind"] for p in res["params"]["multiplexer"]], ["choice"])
            form = {"id": "nuovo_sol", "component": {"tipo": "solenoide", "nome": "Nuovo", "parametri": {"forza": -1}}}
            status, res = self.client.call("POST", "/api/componenti/controlla", form)
            self.assertEqual((status, res["ok"], res["exists"]), (200, False, False))
            self.assertIn("forza", res["error"])
            form["component"]["parametri"]["forza"] = 80
            self.assertTrue(self.client.call("POST", "/api/componenti/controlla", form)[1]["ok"])
            self.assertEqual(self.client.call("POST", "/api/componenti/salva", form)[0], 200)
            self.assertTrue(self.client.call("POST", "/api/componenti/controlla", form)[1]["exists"])
            self.assertEqual(self.client.call("POST", "/api/componenti/salva", form)[0], 400)  # exists
            form["component"]["parametri"]["forza"] = 70
            self.assertEqual(self.client.call("POST", "/api/componenti/salva", dict(form, replace=True))[0], 200)
            with open(os.path.join(folder, "nuovo_sol.json"), encoding="utf-8") as f:
                self.assertEqual(json.load(f)["parametri"], {"forza": 70.0})
            self.assertEqual(self.client.call("POST", "/api/componenti/salva", {"id": "Bad id", "component": {}})[0], 400)
            # Used by con_sol: refused with the robot's name, unless forced.
            status, res = self.client.call("POST", "/api/componenti/elimina", {"id": "sol"})
            self.assertEqual(status, 400)
            self.assertIn("con_sol", res["error"])
            self.assertEqual(self.client.call("POST", "/api/componenti/elimina", {"id": "sol", "force": True})[0], 200)
            self.assertEqual(self.client.call("POST", "/api/componenti/elimina", {"id": "sol"})[0], 400)

    def test_fusion(self):
        # Scheda Robot, "Importa da Fusion": the file is the body, the options a JSON in the query.
        folder = os.path.join(self.root, "componenti")
        os.makedirs(folder)
        opts = urllib.parse.quote(json.dumps({"rotazione": 90}))
        name = urllib.parse.quote("Robot prova.obj")
        with mock.patch.object(app.robots, "COMPONENTS", [folder]):
            status, res = self.client.call("POST", "/api/robot/fusion/analizza?name=%s&opzioni=%s" % (name, opts),
                                           raw=CUBE_OBJ)
            self.assertEqual(status, 200, res)
            for key in ("gruppi", "ruoli", "campi", "componenti", "avvisi", "anteprima"):
                self.assertIn(key, res)
            self.assertEqual(res["rotazione"], 90)
            self.assertFalse([k for k in res if k.startswith("_")])  # no vertices sent to the page
            self.assertTrue(res["gruppi"])
            self.assertIn(res["gruppi"][0]["ruolo"], [r["id"] for r in res["ruoli"]])
            self.assertFalse(os.path.exists(os.path.join(self.root, "robots")))  # the analysis writes nothing
            for path, raw in (("/api/robot/fusion/analizza?name=a.obj", b""),  # no file
                              ("/api/robot/fusion/analizza?name=a.obj&opzioni=%7B", CUBE_OBJ),  # options not JSON
                              ("/api/robot/fusion/analizza?name=a.obj&opzioni=%5B%5D", CUBE_OBJ),  # not an object
                              ("/api/robot/fusion/analizza?name=a.icaro.zip", b"PK not a zip"),  # FusionError
                              ("/api/robot/fusion/importa?name=a.obj&robot=Brutto%20nome", CUBE_OBJ),
                              ("/api/robot/fusion/importa?name=a.obj&robot=standard", CUBE_OBJ),
                              ("/api/robot/fusion/importa?name=a.obj", CUBE_OBJ)):
                status, res = self.client.call("POST", path, raw=raw)
                self.assertEqual(status, 400, (path, res))
                self.assertIsInstance(res.get("error"), str)
            status, res = self.client.call(
                "POST", "/api/robot/fusion/importa?name=%s&robot=cubo&opzioni=%s" % (name, opts), raw=CUBE_OBJ)
            self.assertEqual((status, res.get("robot")), (200, "cubo"), res)
            self.assertIsInstance(res["config"], dict)
            self.assertTrue(os.path.isfile(os.path.join(self.root, "robots", "cubo.json")))
            self.assertIn("cubo", self.client.call("GET", "/api/status")[1]["robots"])
            self.assertEqual(self.client.call("GET", "/api/robot?name=cubo")[0], 200)
        # "Script per Fusion" opens the folder of the script, if the project has it.
        opened = []
        self.app.open_folder = opened.append
        self.assertEqual(self.client.call("POST", "/api/robot/fusion/cartella", {})[0], 400)
        script = os.path.join(self.root, "tools", "fusion", "ICARO Sim Export")
        os.makedirs(script)
        self.assertEqual((self.client.call("POST", "/api/robot/fusion/cartella", {})[0], opened), (200, [script]))
        self.assertTrue(os.path.isdir(os.path.join(ROOT, "tools", "fusion", "ICARO Sim Export")))  # the real one

    def test_sketch_libraries(self):
        # Scheda Sketch: the libraries of librerie/ a sketch includes; a newer library file
        # means the sketch needs a new build.
        write(os.path.join(self.root, "librerie", "Sensore", "Sensore.h"), "")
        write(os.path.join(self.root, "librerie", "Sensore", "Sensore.cpp"), "")
        write(os.path.join(self.root, "sketches", "esempio", "esempio.ino"), "#include <Sensore.h>\nvoid setup() {}\n")
        with mock.patch.dict(os.environ, {"ICARO_LIBRERIE": ""}):
            sketch = self.client.call("GET", "/api/status")[1]["sketches"][0]
            self.assertEqual(sketch["libraries"], ["Sensore"])
            exe = os.path.join(self.root, "controllers", "esempio", "esempio" + (".exe" if self.app.windows else ""))
            write(exe, "")
            old = time.time() - 100
            for path in (os.path.join(self.root, "sketches", "esempio", "esempio.ino"),
                         os.path.join(self.root, "librerie", "Sensore", "Sensore.h"),
                         os.path.join(self.root, "librerie", "Sensore", "Sensore.cpp")):
                os.utime(path, (old, old))
            self.assertEqual(self.client.call("GET", "/api/status")[1]["sketches"][0]["state"], "pronto")
            os.utime(os.path.join(self.root, "librerie", "Sensore", "Sensore.cpp"), (old + 200, old + 200))
            self.assertEqual(self.client.call("GET", "/api/status")[1]["sketches"][0]["state"], "da compilare")
        opened = []
        self.app.open_folder = opened.append
        shutil.rmtree(os.path.join(self.root, "librerie"))
        status, res = self.client.call("POST", "/api/libraries/folder", {})
        self.assertEqual((status, opened), (200, [os.path.join(self.root, "librerie")]))
        self.assertTrue(os.path.isdir(opened[0]))

    def test_sketch_board(self):
        # Scheda Sketch: the board of a sketch goes into its sketch.yaml; the controller follows.
        st = self.client.call("GET", "/api/status")[1]
        self.assertEqual(st["sketches"][0]["board"], "generic")
        # Then the microcontrollers of componenti/ (scripts/components.py).
        self.assertEqual([b["id"] for b in st["boards"]][:3], ["generic", "teensy41", "teensy40"])
        self.assertIn("nano", [b["id"] for b in st["boards"]])
        self.assertEqual(st["boards"][1]["title"], "Teensy 4.1")
        status, res = self.client.call("POST", "/api/sketch/board", {"name": "esempio", "board": "teensy41"})
        self.assertEqual((status, res["board"], res["state"]), (200, "teensy41", "da compilare"))
        yaml = os.path.join(self.root, "sketches", "esempio", "sketch.yaml")
        with open(yaml, encoding="utf-8") as f:
            self.assertIn("default_fqbn: teensy:avr:teensy41\n", f.read())
        with open(os.path.join(self.root, "controllers", "esempio", "Makefile"), encoding="utf-8") as f:
            self.assertIn("BOARD = TEENSY41\n", f.read())
        self.assertEqual(self.client.call("GET", "/api/status")[1]["sketches"][0]["board"], "teensy41")
        status, res = self.client.call("POST", "/api/sketch/board", {"name": "esempio", "board": "generic"})
        self.assertEqual((status, res["board"]), (200, "generic"))
        self.assertFalse(os.path.exists(yaml))
        for body in ({"name": "esempio", "board": "uno"}, {"name": "esempio"}, {"name": "altro", "board": "teensy41"},
                     {"name": "esempio", "board": ["teensy41"]}):
            self.assertEqual(self.client.call("POST", "/api/sketch/board", body)[0], 400, body)

    def test_upload_telemetry_and_logs_files(self):
        status, res = self.client.call("POST", "/api/upload?name=../telemetria%20vera.csv", raw=TELEMETRY.encode("utf-8"),
                                       headers={"Content-Type": "text/csv"})
        self.assertEqual((status, res["file"]), (200, "uploads/telemetria_vera.csv"))
        files = self.client.call("GET", "/api/telemetry/files")[1]["files"]
        self.assertEqual([f["file"] for f in files], ["uploads/telemetria_vera.csv"])
        cols = self.client.call("GET", "/api/telemetry/columns?file=uploads/telemetria_vera.csv")[1]
        self.assertEqual(cols, {"columns": ["t", "heading", "ir0"], "time": "t"})
        status, data = self.client.call("GET", "/api/telemetry/data?file=uploads/telemetria_vera.csv&cols=ir0&points=50")
        self.assertEqual(status, 200)
        self.assertLessEqual(len(data["t"]), 50)
        self.assertEqual(max(v for v in data["max"]["ir0"] if v is not None), 500)
        self.assertEqual(self.client.call("GET", "/api/telemetry/data?file=../app/x.csv&cols=a")[0], 400)
        cookie = {"Cookie": "icaro_%d=%s" % (self.port, self.app.token)}
        status, text, _ = self.raw("/logs/uploads/telemetria_vera.csv", cookie)
        self.assertEqual((status, text[:13]), (200, "t,heading,ir0"))
        self.assertEqual(self.raw("/logs/uploads/telemetria_vera.csv")[0], 403)
        self.assertEqual(self.raw("/logs/%2e%2e/sketches/esempio/esempio.ino", cookie)[0], 404)

    def test_trial_compare(self):
        for name, scale in (("sim.csv", 5), ("vera.csv", 10)):
            rows = ["t_ms,trial,enc0,heading"] + ["%d,1,%d,0" % (1000 + 10 * i, scale * i) for i in range(100)]
            text = "".join("CSV,%s\n" % r for r in rows) + "CSV_END\n"
            self.client.call("POST", "/api/upload?name=" + name, raw=text.encode("utf-8"))
        status, res = self.client.call("POST", "/api/trial/compare", {"sim": "uploads/sim.csv", "real": "uploads/vera.csv"})
        self.assertEqual(status, 200)
        rows = {r["column"]: r for r in res["table"]}
        self.assertFalse(rows["enc0"]["ok"])
        self.assertTrue(rows["heading"]["ok"])
        self.assertEqual(res["total"], 2)
        chart = res["charts"]["1"]
        self.assertEqual(len(chart["t"]), len(chart["cols"]["enc0"]["sim"]))
        self.assertEqual(self.client.call("POST", "/api/trial/compare", {"sim": "uploads/sim.csv", "real": "nope.csv"})[0], 400)

    def test_match_detail(self):
        folder = os.path.join(self.root, "logs", "match_20261104_120000")
        os.makedirs(folder)
        with open(os.path.join(folder, "info.json"), "w", encoding="utf-8") as f:
            json.dump({"stamp": "20261104_120000", "score": {"yellow": 2, "blue": 1},
                       "yellow": {"sketch": "a"}, "blue": {"sketch": "b"}}, f)
        write(os.path.join(folder, "events.jsonl"), json.dumps(
            {"t": 3.0, "half": 1, "event": "goal", "team": "yellow", "score": {"yellow": 1, "blue": 0}}) + "\n")
        status, info = self.client.call("GET", "/api/match?id=match_20261104_120000")
        self.assertEqual((status, info["live"]["events"][0]["event"]), (200, "goal"))
        self.assertEqual(self.client.call("GET", "/api/match?id=../x")[0], 400)
        self.assertEqual(self.client.call("GET", "/api/status")[1]["matches"][0]["id"], "match_20261104_120000")

    def test_no_job_to_stop(self):
        self.assertEqual(self.client.call("GET", "/api/job")[1], None)
        self.assertEqual(self.client.call("POST", "/api/job/stop")[0], 400)


FIXTURE = os.path.join(ROOT, "tests", "unit", "data", "omni_fixture.bmp.gz")
# Where things are in the fixture (tests/unit/test_openmv_examples.py): robot at (-0.35, 0.2)
# facing 30 degrees, ball at (0.2, 0.45). Seen from the robot: angle and distance.
FIXTURE_BALL = (math.degrees(math.atan2(0.45 - 0.2, 0.2 + 0.35)) - 30, math.hypot(0.55, 0.25) * 100)
BALL_LAB = [51, 69, 20, 47, 33, 54]  # LAB of the orange ball in simulation (docs/CAMERA_OMNI.md §4)


def packet(seq, flags, values):
    body = struct.pack("<BBhHhHhHhH", seq, flags, *values)
    return b"\xa5\x5a" + body + bytes([sum(body) & 255])


class OmniHelpersTest(unittest.TestCase):
    def test_decode_packets(self):
        good = packet(7, 0b0101, [-123, 600, 0, 0, 1800, 1149, 0, 0])
        bad = bytearray(packet(8, 1, [1, 2, 3, 4, 5, 6, 7, 8]))
        bad[20] ^= 1  # checksum
        found = omni_app.decode_packets(b"\x00\xa5" + bytes(bad) + good + b"\xa5\x5a\x01")
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["seq"], 7)
        self.assertEqual(found[0]["ball"], {"seen": True, "angle": -12.3, "cm": 60.0})
        self.assertEqual(found[0]["blue"], {"seen": True, "angle": 180.0, "cm": 114.9})
        self.assertFalse(found[0]["yellow"]["seen"])
        self.assertEqual(omni_app.decode_packets(b""), [])

    def test_uart_text(self):
        self.assertEqual(omni_app.uart_text(b"P 1 2 3 4 5\nP 6 7 8 9 10\n"), "P 1 2 3 4 5\nP 6 7 8 9 10")
        self.assertEqual(omni_app.uart_text(packet(1, 0, [0] * 8)), "")

    def test_names(self):
        self.assertEqual(omni_app.photo_name("../../foto vera.JPG"), "foto_vera.bmp")
        self.assertEqual(omni_app.photo_name("C:\\foto\\campo.png"), "campo.bmp")
        self.assertEqual(omni_app.photo_name(""), "foto.bmp")
        self.assertEqual(omni_app.file_safe("yellow 1"), "yellow_1")
        self.assertTrue(omni_app.is_photo(b"BM\x00") and omni_app.is_photo(b"P6\n") and not omni_app.is_photo(b"\x89PNG"))

    def test_hall_options(self):
        lights = ["normale", "scarsa"]
        self.assertEqual(omni_app.hall_options({}, lights), {"light": None, "flicker": None, "audience": False})
        self.assertEqual(omni_app.hall_options({"light": "scarsa", "flicker": 0.1, "audience": True}, lights),
                         {"light": "scarsa", "flicker": 0.1, "audience": True})
        for body in ({"light": "buio"}, {"flicker": 2}, {"flicker": "0.1"}):
            with self.assertRaises(UserError, msg=body):
                omni_app.hall_options(body, lights)

    def test_set_controller_args(self):
        world = 'Robot {\n}\nDEF PREVIEW IcaroRobot {  # x\n  name "a"\n}\n'
        new = omni_app.set_controller_args(world, "PREVIEW", ["C:/logs/a b", "1.2"])
        self.assertIn('DEF PREVIEW IcaroRobot {  # x\n  controllerArgs [\n    "C:/logs/a b"\n    "1.2"\n  ]\n  name "a"', new)
        with self.assertRaises(UserError):
            omni_app.set_controller_args(world, "OTHER", ["x"])
        with self.assertRaises(UserError):
            omni_app.set_controller_args(world, "PREVIEW", ['a"b'])

    def test_numbers(self):
        self.assertEqual(omni_app.numbers(None, 2, (1, 2), "x"), [1, 2])
        self.assertEqual(omni_app.numbers([1, 2.5], 2, None, "x"), [1.0, 2.5])
        for bad in ([1], [1, "2"], [1, True], "12", [1, float("nan")]):
            with self.assertRaises(UserError, msg=repr(bad)):
                omni_app.numbers(bad, 2, None, "x")

    def test_parse_offline(self):
        lines = [json.dumps({"kind": "print", "t": 0.1, "text": "ciao"}), "not json",
                 json.dumps({"kind": "uart", "hex": packet(1, 1, [100, 500, 0, 0, 0, 0, 0, 0]).hex()}),
                 json.dumps({"kind": "frame", "file": "/x/frame_000.bmp"}),
                 json.dumps({"kind": "error", "text": "line 3: NameError"}),
                 json.dumps({"kind": "done", "frames": 4, "fps": 30.5})]
        out = omni_app.parse_offline(lines)
        self.assertEqual((out["prints"][0]["text"], out["errors"], out["frames"], out["fps"]),
                         ("ciao", ["line 3: NameError"], 4, 30.5))
        self.assertEqual((out["packets_total"], out["packets"][0]["ball"]["angle"], out["uart_bytes"]), (1, 10.0, 21))
        self.assertEqual(out["frame"], "/x/frame_000.bmp")

    def test_photo_files_and_prune(self):
        logs = tempfile.mkdtemp()
        try:
            write(os.path.join(logs, "omni_photos", "vera.bmp"), "BM")
            write(os.path.join(logs, "omni_photos", "note.txt"), "x")
            write(os.path.join(logs, "omni_yellow_1_raw.bmp"), "BM")
            write(os.path.join(logs, "omni_yellow_1.bmp"), "BM")  # with the drawings: not a photo
            for i in range(4):
                write(os.path.join(logs, "omni_preview", "2026_%d.bmp" % i), "BM")
                write(os.path.join(logs, "omni_preview", "2026_%d.json" % i), "{}")
            omni_app.prune(os.path.join(logs, "omni_preview"), 2, (".bmp", ".json"))
            self.assertEqual(sorted(os.listdir(os.path.join(logs, "omni_preview"))),
                             ["2026_2.bmp", "2026_2.json", "2026_3.bmp", "2026_3.json"])
            files = {f["file"]: f for f in omni_app.photo_files(logs)}
            self.assertEqual(set(files), {"omni_photos/vera.bmp", "omni_yellow_1_raw.bmp", "omni_preview/2026_2.bmp",
                                          "omni_preview/2026_3.bmp"})
            self.assertEqual(files["omni_yellow_1_raw.bmp"]["kind"], "camera")
            self.assertEqual(files["omni_yellow_1_raw.bmp"]["label"], "Camera di yellow 1 (ultima foto)")
            real_listdir = os.listdir

            def listdir(path):  # sparita.bmp is listed, then removed before it is read
                names = real_listdir(path)
                return names + ["sparita.bmp"] if path.endswith("omni_photos") else names

            with mock.patch.object(omni_app.os, "listdir", listdir), \
                    mock.patch.object(omni_app.os.path, "isfile", lambda path: True):
                files = {f["file"] for f in omni_app.photo_files(logs)}
            self.assertIn("omni_photos/vera.bmp", files)
            self.assertNotIn("omni_photos/sparita.bmp", files)
        finally:
            shutil.rmtree(logs)

    def test_complete_bmp(self):
        folder = tempfile.mkdtemp()
        try:
            path = os.path.join(folder, "a.bmp")
            data = b"BM" + (60).to_bytes(4, "little") + bytes(54)
            with open(path, "wb") as f:
                f.write(data)
            self.assertTrue(omni_app.complete_bmp(path))
            with open(path, "wb") as f:
                f.write(data[:40])  # still being written
            self.assertFalse(omni_app.complete_bmp(path))
            self.assertFalse(omni_app.complete_bmp(os.path.join(folder, "none.bmp")))
        finally:
            shutil.rmtree(folder)

    def test_worlds_the_routes_use(self):
        # The preview and live worlds have the robot the routes write into and read from.
        with open(os.path.join(ROOT, "worlds", omni_app.PREVIEW_WORLD), encoding="utf-8") as f:
            preview = f.read()
        self.assertIn("DEF %s IcaroRobot {" % omni_app.PREVIEW_ROBOT, preview)
        self.assertNotIn("controllerArgs", preview)
        with open(os.path.join(ROOT, "worlds", omni_app.LIVE_WORLD), encoding="utf-8") as f:
            self.assertIn('  name "%s"' % omni_app.LIVE_ROBOT, f.read())


class OmniApiTest(unittest.TestCase):
    """The camera routes on a temporary project with the real icaro_base script and the fixture."""

    def setUp(self):
        self.root = tempfile.mkdtemp()
        write(os.path.join(self.root, "sketches", "esempio", "esempio.ino"), "void setup() {}\nvoid loop() {}\n")
        os.makedirs(os.path.join(self.root, "logs"))
        shutil.copytree(os.path.join(ROOT, "openmv", "icaro_base"), os.path.join(self.root, "openmv", "icaro_base"))
        write(os.path.join(self.root, "openmv", "rotto", "main.py"), "# rotto: an error\nimport sensor\nx = y + 1\n")
        with gzip.open(FIXTURE, "rb") as f:
            self.photo = f.read()
        self.app = app.App(root=self.root)
        self.app.webots = lambda: None  # as on a computer without Webots, also where it is installed
        self.server = app.serve(self.app, port=0)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.client = app.Client(self.server, self.app)

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        shutil.rmtree(self.root)

    def upload(self, name="../foto vera.jpg"):
        return self.client.call("POST", "/api/upload?kind=photo&name=" + urllib.parse.quote(name), raw=self.photo)

    def test_scripts(self):
        status, res = self.client.call("GET", "/api/omni/scripts")
        self.assertEqual([s["name"] for s in res["scripts"]], ["icaro_base", "rotto"])
        self.assertEqual(res["default"], "icaro_base")
        status, res = self.client.call("POST", "/api/omni/script/new", {"name": "mio", "template": "icaro_base"})
        self.assertEqual(status, 200)
        self.assertTrue(os.path.isfile(os.path.join(self.root, "openmv", "mio", "main.py")))
        self.assertEqual(self.client.call("POST", "/api/omni/script/new", {"name": "mio"})[0], 400)
        self.assertEqual(self.client.call("POST", "/api/omni/script/folder", {"name": "../x"})[0], 400)
        st = self.client.call("GET", "/api/status")[1]["omni"]
        self.assertEqual((st["scripts"], st["default"], st["cameras"]), (["icaro_base", "mio", "rotto"], "icaro_base", []))
        self.assertIn("scarsa", st["lights"])
        self.client.call("POST", "/api/robot/save", {"name": "con_camera", "config": {"omniCamera": True}})
        self.assertEqual(self.client.call("GET", "/api/status")[1]["omni"]["cameras"], ["con_camera"])

    def test_upload_and_photos(self):
        status, res = self.upload()
        self.assertEqual((status, res["file"]), (200, "omni_photos/foto_vera.bmp"))
        status, res = self.client.call("POST", "/api/upload?kind=photo&name=x.png", raw=b"\x89PNG not a photo")
        self.assertEqual(status, 400)
        status, res = self.client.call("POST", "/api/upload?kind=photo&name=x.bmp", raw=b"BM broken")
        self.assertEqual(status, 400)
        self.assertFalse(os.path.exists(os.path.join(self.root, "logs", "omni_photos", "x.bmp")))
        photos = self.client.call("GET", "/api/omni/photos")[1]["photos"]
        self.assertEqual([p["file"] for p in photos], ["omni_photos/foto_vera.bmp"])
        # A CSV upload still goes where it went.
        self.assertEqual(self.client.call("POST", "/api/upload?name=a.csv", raw=b"t,a\n")[1]["file"], "uploads/a.csv")

    def test_lab_and_blobs(self):
        name = self.upload()[1]["file"]
        status, lab = self.client.call("GET", "/api/omni/lab?photo=" + name)
        self.assertEqual((status, lab["w"], lab["h"], lab["gray"]), (200, 320, 240, False))
        planes = {k: base64.b64decode(lab[k]) for k in "LAB"}
        self.assertTrue(all(len(p) == 320 * 240 for p in planes.values()))
        status, res = self.client.call("POST", "/api/omni/blobs", {"photo": name, "thresholds": [BALL_LAB],
                                                                   "pixels_threshold": 5, "area_threshold": 5})
        self.assertEqual(status, 200)
        ball = res["blobs"][0]
        i = ball["cy"] * 320 + ball["cx"]
        l_, a_, b_ = planes["L"][i], planes["A"][i] - 128, planes["B"][i] - 128
        self.assertTrue(BALL_LAB[0] <= l_ <= BALL_LAB[1] and BALL_LAB[2] <= a_ <= BALL_LAB[3]
                        and BALL_LAB[4] <= b_ <= BALL_LAB[5], (l_, a_, b_))
        # Its direction in the image is the direction of the ball (0 = front at the top,
        # counter-clockwise positive: atan2(x - cx, cy - y), docs/CAMERA_OMNI.md §4).
        angle = math.degrees(math.atan2(ball["cx"] - 160, 120 - ball["cy"]))
        self.assertLess(abs(angle - FIXTURE_BALL[0]), 4, angle)
        for body in ({"photo": name, "thresholds": []}, {"photo": name, "thresholds": [[1, "a"]]},
                     {"photo": name, "thresholds": [BALL_LAB], "roi": [400, 0, 10, 10]},
                     {"photo": "../app/x.bmp", "thresholds": [BALL_LAB]}, {"photo": "nessuna.bmp", "thresholds": [BALL_LAB]}):
            self.assertEqual(self.client.call("POST", "/api/omni/blobs", body)[0], 400, body)
        self.assertEqual(self.client.call("GET", "/api/omni/lab?photo=../x.bmp")[0], 400)

    def test_offline(self):
        name = self.upload()[1]["file"]
        # icaro_base skips 0.6 s of frames (90 at 150 fps) before it sends anything.
        status, res = self.client.call("POST", "/api/omni/offline", {"script": "icaro_base", "photos": [name], "frames": 100})
        self.assertEqual((status, res["errors"], res["status"]), (200, [], 0))
        self.assertGreaterEqual(res["packets_total"], 5)
        self.assertEqual((res["frames"], res["fps"]), (100, 150))
        ball = res["packets"][-1]["ball"]
        self.assertTrue(ball["seen"])
        self.assertLess(abs(ball["angle"] - FIXTURE_BALL[0]), 3)
        self.assertLess(abs(ball["cm"] - FIXTURE_BALL[1]), 0.1 * FIXTURE_BALL[1])
        self.assertTrue(res["frame"].startswith("omni_offline/"))
        self.assertTrue(os.path.isfile(os.path.join(self.root, "logs", res["frame"])))
        self.assertEqual(os.listdir(os.path.join(self.root, "logs", "omni_offline")), [os.path.basename(res["frame"])])
        self.assertIn("icaro_base: packets on UART(3) at 115200", [p["text"] for p in res["prints"]])
        # A script with an error: the error with its line, as on the camera.
        status, res = self.client.call("POST", "/api/omni/offline", {"script": "rotto", "photos": [name], "frames": 2})
        self.assertEqual(status, 200)
        self.assertTrue(res["errors"] and "line 3" in res["errors"][0], res["errors"])
        for body in ({"script": "nessuno", "photos": [name]}, {"script": "icaro_base", "photos": []},
                     {"script": "icaro_base", "photos": [name], "frames": 0},
                     {"script": "icaro_base", "photos": [name], "model": "OpenMV H9"}):
            self.assertEqual(self.client.call("POST", "/api/omni/offline", body)[0], 400, body)

    def test_snap(self):
        old = omni_app.SNAP_WAIT_S
        omni_app.SNAP_WAIT_S = 0.4
        try:
            status, res = self.client.call("POST", "/api/omni/snap", {"robot": "yellow 1"})
            self.assertEqual(status, 400)  # no camera running
            self.assertFalse(os.path.exists(os.path.join(self.root, "logs", "omni_yellow_1.snap")))
            omni_app.SNAP_WAIT_S = 10

            def camera():  # what the camera does when the trigger appears
                trigger = os.path.join(self.root, "logs", "omni_yellow_1.snap")
                end = time.monotonic() + 5
                while not os.path.exists(trigger) and time.monotonic() < end:
                    time.sleep(0.02)
                os.remove(trigger)
                with open(os.path.join(self.root, "logs", "omni_yellow_1_raw.bmp"), "wb") as f:
                    f.write(self.photo)

            threading.Thread(target=camera, daemon=True).start()
            status, res = self.client.call("POST", "/api/omni/snap", {"robot": "yellow 1"})
            self.assertEqual(status, 200, res)
            self.assertTrue(res["file"].startswith("omni_photos/yellow_1_"))
            with open(os.path.join(self.root, "logs", res["file"]), "rb") as f:
                self.assertEqual(f.read(), self.photo)
        finally:
            omni_app.SNAP_WAIT_S = old

    def test_jobs_check_their_requests(self):
        for path, body in (("/api/omni/preview", {"pose": [5, 0, 0]}), ("/api/omni/preview", {"ball": [0, 2]}),
                           ("/api/omni/preview", {"light": "buio"}), ("/api/omni/preview", {"config": {"nope": 1}}),
                           ("/api/omni/live", {"sketch": "nessuno"}), ("/api/omni/live", {"sketch": "esempio", "script": "x"}),
                           ("/api/match", {"yellow": "esempio", "blue": "esempio", "yellow_camera": "nessuno"}),
                           ("/api/match", {"yellow": "esempio", "blue": "esempio", "flicker": 3})):
            status, res = self.client.call("POST", path, body)
            self.assertEqual(status, 400, (path, body, res))
            self.assertNotIn("Webots", res["error"], (path, body))  # refused before looking for Webots
        status, res = self.client.call("POST", "/api/omni/preview", {"pose": [0, 0, 90]})
        self.assertEqual(status, 400)
        self.assertIn("Webots non trovato", res["error"])
        self.assertIsNone(self.client.call("GET", "/api/job")[1])  # no job started


class PageTest(unittest.TestCase):
    """The page calls only routes the server has, and loads nothing from the internet."""

    def read(self, name):
        with open(os.path.join(app.UI_DIR, name), encoding="utf-8") as f:
            return f.read()

    def test_api_calls_exist(self):
        js = self.read("app.js")
        used = set(re.findall(r"""["'`](/api/[a-z/]+)""", js))
        routes = {path for _, path in app.App.ROUTES}
        self.assertTrue(used)
        self.assertEqual(used - routes, set(), "unknown routes in app.js")
        self.assertEqual(routes - used - set(flash_app.TOOL_ROUTES), set(), "routes the page never uses")

    def test_element_ids_exist(self):
        # $("id") returns null for an id the page does not have: the tab breaks only when used.
        js, html = self.read("app.js"), self.read("index.html")
        used = set(re.findall(r"""\$\(["']([A-Za-z0-9_-]+)["']\)""", js))
        made = set(re.findall(r"""\bid:\s*["']([A-Za-z0-9_-]+)["']""", js))
        ids = re.findall(r"""\bid="([A-Za-z0-9_-]+)\"""", html)
        self.assertGreater(len(used), 50)
        self.assertEqual(used - set(ids) - made, set(), "ids used in app.js and missing in index.html")
        self.assertEqual(sorted(i for i in set(ids) if ids.count(i) > 1), [], "ids written twice in index.html")

    def test_theme(self):
        # The head script and the theme button agree with style.css on the two forced themes.
        html, css, js = self.read("index.html"), self.read("style.css"), self.read("app.js")
        self.assertIn('localStorage.getItem("icaro.theme")', html)
        self.assertIn('store.set("theme"', js)
        for name in ("light", "dark"):
            self.assertIn('[data-theme="%s"]' % name, css)
        self.assertIn("@media (prefers-color-scheme: dark)", css)

    def test_sections(self):
        # Every button of the sidebar opens a section, and the page starts on the first one.
        html, js = self.read("index.html"), self.read("app.js")
        tabs = re.findall(r'<button data-tab="([a-z]+)"', html)
        sections = re.findall(r'<section id="tab-([a-z]+)"( class="hidden")?>', html)
        self.assertEqual(sorted(tabs), sorted(name for name, _ in sections))
        self.assertEqual([name for name, hidden in sections if not hidden], [tabs[0]])
        self.assertIn('store.get("tab", "%s")' % tabs[0], js)
        self.assertLessEqual(len(tabs), 9)  # Alt+1..9
        for name in set(re.findall(r"""showTab\(["']([a-z]+)["']\)""", js)):
            self.assertIn(name, tabs)
        for part in re.split(r"<section ", html)[1:]:
            # One orange button per section: the thing to do. Dialogs and editors come after the sections.
            main = re.findall(r'class="btn[^"]*\bprimary\b[^"]*"', part.split("</section>")[0])
            self.assertLessEqual(len(main), 1, part[:40])

    def test_text_can_be_read(self):
        # Contrast (WCAG) of the text colours of the two themes on what is behind them.
        css = self.read("style.css")

        def tokens(selector):
            body = css[css.index(selector) + len(selector):]
            return dict(re.findall(r"--([a-z0-9-]+):\s*(#[0-9a-fA-F]{6})\b", body[:body.index("}")]))

        def light(color):
            rgb = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
            rgb = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
            return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]

        day = tokens(":root {")
        auto, night = tokens(':root:not([data-theme="light"]) {'), tokens(':root[data-theme="dark"] {')
        self.assertEqual(auto, night, "the dark theme is written twice, the same way")
        for name, theme in (("light", day), ("dark", dict(day, **night))):
            for text, behind in (("text", "bg"), ("text", "panel"), ("text", "panel-2"), ("muted", "bg"), ("muted", "panel"),
                                 ("muted", "panel-2"), ("accent", "bg"), ("accent", "panel"), ("accent-strong", "accent-soft"),
                                 ("primary-text", "primary"), ("select-text", "select"), ("ok", "ok-soft"), ("bad", "bad-soft")):
                a, b = sorted((light(theme[text]), light(theme[behind])), reverse=True)
                self.assertGreaterEqual((a + 0.05) / (b + 0.05), 4.5, (name, text, behind))

    def test_controls_have_names(self):
        # Each control of the page has a name a screen reader can say: an aria-label or title,
        # a <label for=...>, or a <label> around it. Hidden and file inputs are left out.
        import html.parser

        class Controls(html.parser.HTMLParser):
            def __init__(self):
                super().__init__()
                self.depth, self.found, self.labelled = 0, [], set()

            def handle_starttag(self, tag, attrs):
                a = dict(attrs)
                if tag == "label":
                    self.depth += 1
                    if a.get("for"):
                        self.labelled.add(a["for"])
                elif tag in ("input", "select", "textarea") and a.get("type") not in ("hidden", "file"):
                    named = self.depth or a.get("aria-label") or a.get("title") or a.get("aria-labelledby")
                    self.found.append((a.get("id"), bool(named)))

            def handle_endtag(self, tag):
                if tag == "label":
                    self.depth = max(0, self.depth - 1)

        parser = Controls()
        parser.feed(self.read("index.html"))
        self.assertGreater(len(parser.found), 10)
        nameless = [i for i, named in parser.found if not named and i not in parser.labelled]
        self.assertEqual(nameless, [], "controls without a name in index.html")
        # The builder's fields are made in app.js: renderField names each control.
        self.assertIn('c.setAttribute("aria-label"', self.read("app.js"))

    def test_offline(self):
        for name in ("index.html", "app.js", "style.css"):
            text = self.read(name)
            self.assertNotRegex(text, r"(src|href)\s*=\s*[\"']?https?:", name)
            self.assertNotIn("@import", text, name)
            self.assertNotRegex(text, r"fetch\(\s*[\"']https?:", name)
        self.assertIn("__ICARO_TOKEN__", self.read("index.html"))


if __name__ == "__main__":
    unittest.main()
