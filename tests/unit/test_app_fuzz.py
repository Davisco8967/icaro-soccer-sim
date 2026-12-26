"""Wrong requests on every route of the app (docs/ROADMAP.md fase 48): whatever arrives, the
answer is a result or a message (UserError, ValueError -> 400), never an internal error (500).
The values are drawn from a fixed seed, so a failure can be repeated. No Webots needed."""

import os
import random
import re
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "app"))

import icaro_app as app  # noqa: E402
from sketches import UserError  # noqa: E402

ROUNDS = 150  # requests per route...
ROUTE_S = 1.0  # ...or fewer: some wait for an answer of Webots
# They install programs, write outside the project or close the app.
SKIPPED = ("/api/quit", "/api/compilatore/installa", "/api/campo/arduino", "/api/campo/platformio")
VALUES = [None, True, False, 0, -1, 1, 3.5, 1e308, float("nan"), float("inf"), 10 ** 30, "", " ", "esempio", "standard", "giallo1",
          "yellow", "../..", "../../etc/passwd", "a" * 5000, "è\u0000\n", "C:\\x", "0", "-1", "nan", "1e999", [], [None], [[]], [1, 2],
          ["x"], ["motor 0 = pwm=2"], [{}], {}, {"a": 1}, {"mass": 1.2}, {"mass": "x"}, {"mass": None}, {"wheelAngles": None},
          {"wheelAngles": [float("nan")] * 3}, {"wheelAngles": [0, 0, 0]}, {"componenti": {"kicker": "x"}}, {"componenti": []},
          {"componenti": {"kicker": None}}, {"wiring": [1]}, {"ledColors": [[1]]}, {"tipo": "motore", "parametri": {}},
          {"tipo": [], "parametri": 3}, {"tipo": "microcontrollore", "parametri": {"pin_pwm": [99]}}, {"omniMirrorProfile": [1]},
          {"bodyMeshes": ["x"]}, {"irResponseAngles": [], "irResponseGains": []}, {"motorStallTorque": 0}]
SOURCES = ("app/drill_app.py", "app/tune_app.py", "app/icaro_app.py", "app/omni_app.py", "app/flash_app.py")


def parameter_names():
    names = set()
    for path in SOURCES:
        with open(os.path.join(ROOT, path), encoding="utf-8") as f:
            names.update(re.findall(r"""\b(?:body|query|b|q)(?:\.get\(|\[)"(\w+)\"""", f.read()))
    return sorted(names)


class FuzzTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        for folder in ("logs", "robots", "componenti", "controllers", "openmv", "libraries/arduino_sim"):
            os.makedirs(os.path.join(self.root, folder))
        os.makedirs(os.path.join(self.root, "sketches", "esempio"))
        with open(os.path.join(self.root, "sketches", "esempio", "esempio.ino"), "w", encoding="utf-8") as f:
            f.write("void setup() {}\nvoid loop() {}\n")
        with open(os.path.join(self.root, "logs", "telemetry_x.csv"), "w", encoding="utf-8") as f:
            f.write("t,heading\n0,1\n0.1,2\n")
        self.app = app.App(root=self.root)
        busy = UserError("nessun lavoro nei test")
        patches = [mock.patch.object(self.app.jobs, "start", side_effect=busy), mock.patch("subprocess.Popen"),
                   mock.patch("subprocess.run"), mock.patch("webbrowser.open"),
                   mock.patch.object(app.components, "write_header"),
                   mock.patch.object(app.robots, "COMPONENTS", [os.path.join(self.root, "componenti")])]
        if hasattr(os, "startfile"):
            patches.append(mock.patch("os.startfile"))
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(shutil.rmtree, self.root, True)

    def test_no_route_breaks(self):
        names = parameter_names()
        self.assertGreater(len(names), 30)
        rng = random.Random(48)
        broken = {}
        for (method, path), handler in sorted(app.App.ROUTES.items()):
            if path in SKIPPED:
                continue
            # The names this handler reads come first: more of the requests go deep into it.
            end = time.monotonic() + ROUTE_S
            for _ in range(ROUNDS):
                if time.monotonic() > end:
                    break
                keys = rng.sample(names, rng.randint(0, 6))
                if path in app.App.RAW_BODY:
                    body = rng.choice([b"", b"x", b"PK\x03\x04rotto", bytes(rng.randrange(256) for _ in range(200)), b"o a\nf 1 2 3\n",
                                       b"v 0 0 nan\nv 1 0 0\nv 0 1 0\nf 1 2 3\n", b"solid x\nendsolid"])
                elif method == "GET":
                    body = {}
                else:
                    body = {k: rng.choice(VALUES) for k in keys + self.reads(handler)}
                query = {k: [str(rng.choice(VALUES))] for k in keys + self.reads(handler)} if method == "GET" or isinstance(body, bytes) else {}
                try:
                    getattr(self.app, handler)(query, body)
                except (UserError, ValueError):
                    pass
                except Exception as e:  # what dispatch() answers with a 500
                    broken.setdefault("%s %s: %s: %s" % (method, path, type(e).__name__, str(e)[:80]), (query, body))
        self.assertEqual(broken, {}, "\n".join("%s\n    %.300r" % kv for kv in broken.items()))

    _reads = {}

    def reads(self, handler):
        """The parameters the code of `handler` reads by name."""
        if handler not in self._reads:
            import inspect
            source = inspect.getsource(getattr(app.App, handler))
            self._reads[handler] = sorted(set(re.findall(r"""\b(?:body|query)(?:\.get\(|\[)"(\w+)\"""", source)))
        return self._reads[handler]


if __name__ == "__main__":
    unittest.main()
