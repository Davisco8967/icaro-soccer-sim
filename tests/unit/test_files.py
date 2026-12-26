"""What a power cut, a full disk or a killed program leave behind (docs/ROADMAP.md fase 48):
files written whole or not at all (scripts/files.py), temporary worlds, matches and series that
nobody plays any more. No Webots."""

import errno
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "app"))

import icaro_app as app  # noqa: E402
import components  # noqa: E402
import files  # noqa: E402
import match  # noqa: E402
import robots  # noqa: E402
import scenarios  # noqa: E402
import series  # noqa: E402


def put(path, text="{}", age=0):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    if age:
        os.utime(path, (time.time() - age, time.time() - age))
    return path


class FilesTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        os.makedirs(os.path.join(self.root, "logs"))

    def test_a_full_disk_leaves_the_old_file(self):
        fields = robots.proto_fields()
        folder = os.path.join(self.root, "robots")
        part = {"tipo": "solenoide", "parametri": {"forza": 90, "corsa": 0.03}}
        drill = {"obiettivo": "gol", "palla": {"x": 0, "y": 0}, "robot": {"Y1": {"x": -0.3, "y": 0}}}
        robots.save_config("rob", {"mass": 1.1}, fields, folder)
        components.save("sol", part, folder)
        scenarios.save("tiro", drill, self.root)
        paths = [os.path.join(folder, "rob.json"), os.path.join(folder, "sol.json"), scenarios.path_of("tiro", self.root)]
        before = [open(p, encoding="utf-8").read() for p in paths]  # noqa: SIM115
        real = open

        def full(path, mode="r", *args, **kwargs):  # the file opens, nothing fits in it
            f = real(path, mode, *args, **kwargs)
            if "w" in mode:
                f.close()
                raise OSError(errno.ENOSPC, "No space left on device", path)
            return f

        with mock.patch("builtins.open", full):
            for save in (lambda: robots.save_config("rob", {"mass": 1.4}, fields, folder),
                         lambda: components.save("sol", dict(part, nome="altro"), folder, replace=True),
                         lambda: scenarios.save("tiro", dict(drill, tempo=5), self.root)):
                with self.assertRaises(OSError) as cm:
                    save()
                self.assertIn("disco è pieno", files.problem(cm.exception))
        self.assertEqual([open(p, encoding="utf-8").read() for p in paths], before)  # noqa: SIM115
        self.assertEqual([n for n in os.listdir(folder) if n.endswith(".tmp")], [])

    def test_nested_beyond_reason(self):
        """RecursionError comes at a depth that changes with the Python: always a ValueError."""
        for depth in (3000, 100000):
            with self.assertRaises(ValueError):
                files.parse_json("[" * depth)
        self.assertEqual(files.parse_json('{"a": [1]}'), {"a": [1]})

    def test_two_saves_at_once(self):
        path, texts, errors = os.path.join(self.root, "a.json"), ["a" * 50000, "b" * 50000], []

        def write(text):
            try:
                for _ in range(20):
                    files.write_whole(path, text)
            except OSError as e:
                errors.append(e)

        threads = [threading.Thread(target=write, args=(t,)) for t in texts * 2]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        with open(path, encoding="utf-8") as f:
            self.assertIn(f.read(), texts)
        self.assertEqual(os.listdir(self.root).count("a.json"), 1)
        self.assertEqual([n for n in os.listdir(self.root) if n.endswith(".tmp")], [])

    def test_the_page_says_what_is_wrong(self):
        self.app = app.App(root=self.root)
        server = app.serve(self.app, port=0)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        client = app.Client(server, self.app)
        for error, text in ((OSError(errno.ENOSPC, "x"), "pieno"), (PermissionError(errno.EACCES, "x", "robots/a.json"), "robots/a.json"),
                            (FileNotFoundError(errno.ENOENT, "x"), "non c'è più")):
            with mock.patch.object(self.app, "status", side_effect=error):
                code, res = client.call("GET", "/api/status")
            self.assertEqual(code, 400)
            self.assertIn(text, res["error"])

    def test_temporary_worlds(self):
        worlds = os.path.join(self.root, "worlds")
        old = [put(os.path.join(worlds, n), age=2 * 86400) for n in (".match_12_1.wbt", "..match_12_1.wbproj", ".campo_9_10.wbt")]
        kept = [put(os.path.join(worlds, n), age=2 * 86400) for n in ("field.wbt", ".field.wbproj", ".match_a.wbt", "match_1_1.wbt")]
        kept.append(put(os.path.join(worlds, ".match_13_1.wbt")))  # being played
        self.assertEqual(match.sweep_worlds(self.root), 3)
        self.assertEqual([p for p in old if os.path.exists(p)], [])
        self.assertEqual([p for p in kept if not os.path.exists(p)], [])
        # A world that is done with takes the file Webots wrote beside it along.
        path = match.temporary_world("x", "match", self.root)
        beside = put(os.path.join(worlds, ".%s.wbproj" % os.path.basename(path)[:-4]))
        match.remove_world(path)
        self.assertFalse(os.path.exists(path) or os.path.exists(beside))
        match.remove_world(path)  # already gone: no error

    def test_what_nobody_plays_any_more(self):
        team = {"sketch": "a", "robot": "standard"}
        info = json.dumps({"stamp": "x", "state": "running", "score": None, "yellow": team, "blue": team})
        s = json.dumps({"stamp": "x", "a": "a", "b": "b", "planned": 5, "matches": [], "summary": None, "state": "running"})
        logs = os.path.join(self.root, "logs")
        put(os.path.join(logs, "match_20260101_100000", "info.json"), info, age=3600)
        put(os.path.join(logs, "match_20260101_110000", "info.json"), info, age=3600)
        put(os.path.join(logs, "match_20260101_110000", "poses.csv"), "", age=2)  # this one goes on
        put(os.path.join(logs, "series_20260101_100000", "series.json"), s, age=3600)
        put(os.path.join(logs, "series_20260101_110000", "series.json"), s, age=3600)
        put(os.path.join(logs, "series_20260101_110000", "match_01", "live.json"), "", age=2)
        self.assertEqual([m["state"] for m in match.list_matches(self.root)], ["running", "stopped"])
        self.assertEqual([x["state"] for x in series.list_series(self.root)], ["running", "stopped"])


if __name__ == "__main__":
    unittest.main()
