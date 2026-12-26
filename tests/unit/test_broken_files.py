"""Files of the project that are broken, cut in half or gone (docs/ROADMAP.md fase 48): a power
cut, a full disk, a file edited by hand or a cloud folder that syncs half of it. Whatever is on
the disk, the lists every page needs (status, components, drills, files) must still come, and
the other routes answer with a result or a message, never with an internal error. No Webots."""

import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "app"))

import icaro_app as app  # noqa: E402
from sketches import UserError  # noqa: E402

MATCH, SERIES = "match_20260101_100000", "series_20260101_110000"
TEAM = {"sketch": "esempio", "robot": "rob", "camera": None, "robots": [{"sketch": "esempio", "robot": "rob", "camera": None}] * 2}
INFO = {"stamp": MATCH[6:], "half": 20.0, "fast": True, "seed": 7, "rules": {}, "hall": {}, "state": "finished", "problems": ["x"],
        "score": {"yellow": 3, "blue": 0}, "yellow": TEAM, "blue": TEAM, "status": 0, "wall_s": 24.1, "sim_s": 40.0,
        "telemetry_files": ["telemetry_yellow_1.csv"]}
DRILL = {"descrizione": "prova", "obiettivo": "allontana", "tempo": 12, "palla": {"x": -0.6, "y": 0.1},
         "robot": {"Y1": {"x": -0.25, "y": 0}}, "variazione": {"posizione": 0.06, "direzione": 20}}
JSON_FILES = {
    "robots/rob.json": {"bodyRadius": 0.1, "componenti": {"kicker": "sol"}, "wiring": ["motor 0 = pwm=2 dir=6", "sensor = chip i2c=0x60"],
                        "pezzi": [{"nome": "Batteria", "massa": 0.2, "x": 0, "y": 0, "z": 0.02}]},
    "componenti/sol.json": {"formato": 1, "tipo": "solenoide", "nome": "Sol", "parametri": {"forza": 90, "corsa": 0.03}},
    "componenti/chip.json": {"formato": 1, "tipo": "dispositivo_i2c", "nome": "Chip", "parametri": {
        "indirizzo": "0x60", "registri": [{"registro": "0x02", "grandezza": "palla"}]}},
    "situazioni/tiro.json": DRILL,
    "logs/%s/info.json" % MATCH: INFO,
    "logs/%s/live.json" % MATCH: {
        "t": 40.0, "half": 2, "phase": "finished", "clock": 0.0, "score": {"yellow": 3, "blue": 0}, "ball": [0.7, 0.2],
        "robots": [{"name": "Y1", "team": "yellow", "x": 0.6, "y": 0.3, "yaw": -2.9, "radius": 0.1, "out": False}], "signal": "stop"},
    "logs/%s/series.json" % SERIES: {
        "stamp": SERIES[7:], "a": "esempio", "b": "esempio", "half": 10.0, "planned": 1, "parallel": 1, "first_seed": 1, "rules": {},
        "a_robot": "standard", "b_robot": "standard", "state": "finished",
        "matches": [{"number": 1, "folder": "match_01", "seed": 1, "a_team": "yellow", "state": "finished", "score": {"yellow": 0, "blue": 0},
                     "wall_s": 21.5, "problems": [], "for": 0, "against": 0, "result": "D", "fouls_a": 1, "fouls_b": 0, "possession_a": 0.6}],
        "summary": {"matches": 1, "wins": 0, "draws": 1, "losses": 0, "verdict": "more", "verdict_text": "gioca più partite"}},
    "logs/%s/match_01/info.json" % SERIES: INFO,
    "logs/tune_20260101_120000.json": {
        "sketch": "esempio", "impronta": "0", "parametri": [{"nome": "K", "valore": 0.4, "intero": False, "file": "esempio.ino", "riga": 1,
                                                            "dichiarato": True, "min": 0.1, "max": 0.7}],
        "situazioni": {"tiro": DRILL}, "candidati": [{"K": 0.4}, {"K": 0.5}], "prove": 1, "finale": 1, "seme": 1, "blu": "esempio",
        "robot": "standard", "giocate": {"0|tiro|1000": {"prove": [{"try": 1, "ok": True, "why": "x", "time": 2.9}]}}},
    "logs/campo/programmi/caricati.json": {"giallo1": {"argv": ["x"], "label": "x", "cwd": None}},
    "logs/omni_anteprima.json": {"width": 10, "height": 10},
}
TEXT_FILES = {
    "logs/%s/poses.csv" % MATCH: "t,half,phase,ball_x,ball_y,Y1_x,Y1_y,Y1_yaw,Y1_state\n0.004,1,start,0,0,-0.25,0,0,in\n0.1,1,play,0,0,-0.2,0,0,out\n",
    "logs/%s/events.jsonl" % MATCH: '{"t": 1.0, "event": "goal", "team": "yellow", "score": {"yellow": 1, "blue": 0}}\n' * 2,
    "logs/%s/telemetry_yellow_1.csv" % MATCH: "t,heading\n0,1\n0.1,2\n",
    "logs/omni_photos/foto.ppm": "P6\n8 8\n255\n" + "abc" * 64,
    "logs/campo/robot.txt": "rob\n",
    "sketches/esempio/esempio.ino": "const float K = 0.4;  // @regola 0.1 .. 0.7\nvoid setup() {}\nvoid loop() {}\n",
    "sketches/progetto/platformio.ini": "[env:teensy41]\nplatform = teensy\nboard = teensy41\nframework = arduino\n",
    "sketches/progetto/src/main.cpp": "#include <Arduino.h>\nvoid setup() {}\nvoid loop() {}\n",
    "sketches/esempio/sketch.yaml": "default_fqbn: teensy:avr:teensy41\n",
}
RAW = [None, b"", b"\x00\xff\xfe\x80", b"; velocit\xe0\n", b"[]", b"null", b"3", b'"x"', b"{}", b'{"a": ', b"[" * 5000, b"[" * 100000, "folder"]
WRONG = [None, "x", -1, 1e308, [], {}, [None], {"a": 1}, True]
ALWAYS = [("status", {}), ("components_list", {}), ("drills_list", {}), ("telemetry_files", {}), ("field_state", {}), ("omni_photos", {}),
          ("omni_scripts", {}), ("robot_fields", {})]
OTHERS = [("match_detail", {"id": [MATCH]}), ("match_live", {}), ("match_poses", {"id": [MATCH]}),
          ("series_detail", {"id": [SERIES]}), ("robot_get", {"name": ["rob"]}),
          ("tune_info", {"sketch": ["esempio"]}), ("tune_info", {"sketch": ["progetto"]}), ("omni_lab", {"photo": ["omni_photos/foto.ppm"]}),
          ("telemetry_columns", {"file": [MATCH + "/telemetry_yellow_1.csv"]}),
          ("telemetry_data", {"file": [MATCH + "/telemetry_yellow_1.csv"], "cols": ["heading"]})]


def paths_in(value, path=()):
    """Every place inside a JSON value."""
    if path:
        yield path
    items = value.items() if isinstance(value, dict) else enumerate(value) if isinstance(value, list) else ()
    for k, v in items:
        yield from paths_in(v, path + (k,))


def changed(value, path, new):
    """A copy of `value` with `new` at `path` (without that key: new is KeyError)."""
    value = json.loads(json.dumps(value))
    at = value
    for k in path[:-1]:
        at = at[k]
    if new is KeyError:
        del at[path[-1]]
    else:
        at[path[-1]] = new
    return value


class BrokenFilesTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        for folder in ("controllers", "openmv", "libraries/arduino_sim", "worlds"):
            os.makedirs(os.path.join(self.root, folder))
        for path, value in JSON_FILES.items():
            self.put(path, json.dumps(value).encode())
        for path, text in TEXT_FILES.items():
            self.put(path, text.encode())
        self.app = app.App(root=self.root)
        for p in (mock.patch("subprocess.Popen"), mock.patch("subprocess.run"),
                  mock.patch.object(app.components, "write_header"),
                  mock.patch.object(app.components, "FOLDER", os.path.join(self.root, "componenti")),
                  mock.patch.object(app.robots, "COMPONENTS", [os.path.join(self.root, "componenti")])):
            p.start()
            self.addCleanup(p.stop)

    def put(self, path, data):
        path = os.path.join(self.root, *path.split("/"))
        if os.path.isdir(path):
            os.rmdir(path)
        elif os.path.exists(path):
            os.remove(path)
        if data == "folder":
            os.makedirs(path)
        elif data is not None:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as f:
                f.write(data)

    def ask(self, broken, what):
        for name, query in ALWAYS + OTHERS:
            try:
                json.dumps(getattr(self.app, name)(query, {}))
            except (UserError, ValueError) as e:
                if (name, query) in ALWAYS:
                    broken.setdefault("%s: %s: %s" % (name, type(e).__name__, str(e)[:90]), what)
            except Exception as e:  # what dispatch() answers with a 500
                broken.setdefault("%s: %s: %s" % (name, type(e).__name__, str(e)[:90]), what)
        self.app._loaded = None  # read caricati.json again

    def test_the_sample_is_right(self):
        broken = {}
        self.ask(broken, "")
        self.assertEqual(broken, {})
        for name, query in OTHERS:
            getattr(self.app, name)(query, {})
        self.assertEqual(self.app.status()["matches"][0]["id"], MATCH)

    def test_whole_files(self):
        broken = {}
        for path in [*JSON_FILES, *TEXT_FILES]:
            good = json.dumps(JSON_FILES[path]).encode() if path in JSON_FILES else TEXT_FILES[path].encode()
            for data in RAW + [good[:len(good) // 2], good[:-3]]:
                self.put(path, data)
                self.ask(broken, (path, data if data is None else data[:40]))
            self.put(path, good)
        self.assertEqual(broken, {}, "\n".join("%s\n    %.200r" % kv for kv in broken.items()))

    def test_values_inside(self):
        broken = {}
        for path, value in JSON_FILES.items():
            for at in list(paths_in(value)):
                for new in WRONG + [KeyError]:
                    self.put(path, json.dumps(changed(value, at, new)).encode())
                    self.ask(broken, (path, at, new))
            self.put(path, json.dumps(value).encode())
        self.assertEqual(broken, {}, "\n".join("%s\n    %.200r" % kv for kv in broken.items()))


if __name__ == "__main__":
    unittest.main()
