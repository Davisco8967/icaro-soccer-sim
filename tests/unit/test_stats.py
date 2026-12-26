"""Unit tests for scripts/stats.py and scripts/series.py (docs/ROADMAP.md fase 17): match
statistics from fake referee events and poses, Student and Wilson intervals, series summary
and verdict, a series played with a fake match.play()."""

import csv
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import match  # noqa: E402
import series  # noqa: E402
import stats  # noqa: E402

ROBOTS = ("Y1", "Y2", "B1", "B2")


def pose_row(phase, ball, robots, states=None):
    """A poses.csv row: ball (x, y), robots {name: (x, y)} (missing: far away), states
    {name: "in" | "out"} (default "in")."""
    row = {"t": 0.0, "half": 1.0, "phase": phase, "ball_x": ball[0], "ball_y": ball[1]}
    for name in ROBOTS:
        x, y = robots.get(name, (5.0, 5.0))
        row.update({name + "_x": x, name + "_y": y, name + "_yaw": 0.0, name + "_state": (states or {}).get(name, "in")})
    return row


class MatchTest(unittest.TestCase):
    def test_goals_and_fouls(self):
        events = [{"event": "match_start"}, {"event": "goal", "team": "yellow"}, {"event": "goal", "team": "blue"},
                  {"event": "goal", "team": "yellow"},
                  {"event": "out_of_bounds", "robot": "Y2", "team": "yellow", "reason": "wall"},
                  {"event": "out_of_bounds", "robot": "B1", "team": "blue", "reason": "penalty_area"},
                  {"event": "multiple_defense", "robot": "B2"}, {"event": "pushing", "robots": ["Y1", "B1"]},
                  {"event": "lack_of_progress"}]
        s = stats.match_stats(events)
        self.assertEqual(s["goals"], {"yellow": 2, "blue": 1})
        self.assertEqual(s["fouls"], {"yellow": 1, "blue": 2})
        self.assertEqual(s["foul_kinds"]["blue"], {"out_of_bounds": 1, "multiple_defense": 1})
        self.assertFalse(s["finished"])
        self.assertIsNone(s["possession"])
        # The final score of the referee is the last word (goal difference limit).
        s = stats.match_stats(events + [{"event": "match_end", "score": {"yellow": 10, "blue": 0}}])
        self.assertTrue(s["finished"])
        self.assertEqual(s["goals"], {"yellow": 10, "blue": 0})

    def test_possession(self):
        rows = [pose_row("play", (0, 0), {"Y1": (0.1, 0)}),                  # yellow
                pose_row("play", (0, 0), {"Y1": (0.2, 0), "B2": (0, 0.1)}),   # blue, nearer
                pose_row("play", (0, 0), {"B1": (0.24, 0)}),                  # blue
                pose_row("play", (0, 0), {"B1": (0.3, 0)}),                   # nobody: too far
                pose_row("play", (0, 0), {"Y2": (0.05, 0)}, {"Y2": "out"}),   # nobody: out of play
                pose_row("kickoff", (0, 0), {"Y1": (0.05, 0)})]               # not during play
        self.assertEqual(stats.possession(rows), {"yellow": 1 / 3, "blue": 2 / 3})
        self.assertIsNone(stats.possession([pose_row("play", (0, 0), {})]))

    def test_folder(self):
        folder = tempfile.mkdtemp()
        try:
            with open(os.path.join(folder, "events.jsonl"), "w", encoding="utf-8") as f:
                f.write(json.dumps({"event": "goal", "team": "blue"}) + "\n{half written")
            rows = [pose_row("play", (0.5, 0.2), {"B1": (0.5, 0.1)})]
            with open(os.path.join(folder, "poses.csv"), "w", encoding="utf-8", newline="") as f:
                w = csv.DictWriter(f, fieldnames=list(rows[0]))
                w.writeheader()
                w.writerows(rows)
            s = stats.folder_stats(folder)
            self.assertEqual(s["goals"], {"yellow": 0, "blue": 1})
            self.assertEqual(s["possession"], {"yellow": 0.0, "blue": 1.0})
        finally:
            shutil.rmtree(folder)

    def test_as_a(self):
        s = {"goals": {"yellow": 1, "blue": 3}, "fouls": {"yellow": 2, "blue": 0},
             "possession": {"yellow": 0.25, "blue": 0.75}}
        self.assertEqual(stats.as_a(s, "blue"), {"for": 3, "against": 1, "result": "W", "fouls_a": 0, "fouls_b": 2,
                                                 "possession_a": 0.75})
        self.assertEqual(stats.as_a(s, "yellow")["result"], "L")
        s["goals"] = {"yellow": 2, "blue": 2}
        self.assertEqual(stats.as_a(dict(s, possession=None), "yellow")["result"], "D")


class IntervalTest(unittest.TestCase):
    def test_student(self):
        self.assertAlmostEqual(stats.t975(1), 12.706)
        self.assertAlmostEqual(stats.t975(30), 2.042)
        # Beyond the table: published values 2.021 (40), 2.000 (60), 1.980 (120).
        for df, t in ((40, 2.021), (60, 2.000), (120, 1.980)):
            self.assertAlmostEqual(stats.t975(df), t, delta=0.001)
        self.assertRaises(ValueError, stats.t975, 0)
        mean, low, high = stats.mean_interval([1, 2, 3])
        # mean 2, sd 1, half width t(2) / sqrt(3)
        self.assertAlmostEqual(mean, 2)
        self.assertAlmostEqual(high - mean, 4.303 / 3 ** 0.5, places=6)
        self.assertAlmostEqual(mean - low, high - mean)
        self.assertEqual(stats.mean_interval([2]), (2, None, None))
        self.assertEqual(stats.mean_interval([]), (None, None, None))

    def test_wilson(self):
        # Published example: 8 out of 10 -> 0.490 .. 0.943
        p, low, high = stats.wilson(8, 10)
        self.assertAlmostEqual(p, 0.8)
        self.assertAlmostEqual(low, 0.490, places=3)
        self.assertAlmostEqual(high, 0.943, places=3)
        p, low, high = stats.wilson(0, 5)
        self.assertEqual(p, 0.0)
        self.assertAlmostEqual(low, 0.0)
        self.assertGreater(high, 0.4)
        self.assertEqual(stats.wilson(0, 0), (None, None, None))


def played(results):
    """as_a() rows from (for, against) pairs."""
    return [{"for": f, "against": a, "result": "W" if f > a else ("L" if f < a else "D"),
             "fouls_a": 1, "fouls_b": 2, "possession_a": 0.6} for f, a in results]


class SeriesTest(unittest.TestCase):
    def test_summary(self):
        s = stats.series_stats(played([(3, 1), (2, 2), (4, 0), (1, 2)]))
        self.assertEqual((s["matches"], s["wins"], s["draws"], s["losses"]), (4, 2, 1, 1))
        self.assertEqual((s["goals_for"], s["goals_against"]), (10, 5))
        self.assertAlmostEqual(s["goal_diff"], 1.25)
        self.assertAlmostEqual(s["win_share"], 2 / 3)
        self.assertEqual((s["fouls_a"], s["fouls_b"]), (4, 8))
        self.assertAlmostEqual(s["possession_a"], 0.6)
        self.assertIn("4 partite, 2 vinte, 1 pari, 1 perse", stats.series_text(s))

    def test_verdict(self):
        self.assertEqual(stats.series_stats(played([(3, 0), (4, 1), (2, 0), (3, 1), (5, 2)]))["verdict"], "a")
        self.assertEqual(stats.series_stats(played([(0, 3), (1, 4), (0, 2), (1, 3), (2, 5)]))["verdict"], "b")
        self.assertEqual(stats.series_stats(played([(1, 1)] * 6 + [(2, 2)] * 6))["verdict"], "pari")
        self.assertEqual(stats.series_stats(played([(3, 0), (0, 3), (2, 1), (1, 2)]))["verdict"], "more")
        self.assertEqual(stats.series_stats(played([(3, 0)]))["verdict"], "more")  # one match says nothing
        text = stats.series_text(stats.series_stats(played([(3, 0), (4, 1), (2, 0)])), "nuovo", "vecchio")
        self.assertIn("verdetto: nuovo è meglio", text)

    def test_command_line(self):
        folder = tempfile.mkdtemp()
        try:
            for i, (team, goals) in enumerate((("yellow", 2), ("blue", 1))):
                sub = os.path.join(folder, "match_%02d" % (i + 1))
                os.makedirs(sub)
                with open(os.path.join(sub, "events.jsonl"), "w", encoding="utf-8") as f:
                    for _ in range(goals):
                        f.write(json.dumps({"event": "goal", "team": team}) + "\n")
            with open(os.path.join(folder, "series.json"), "w", encoding="utf-8") as f:
                json.dump({"a": "nuovo", "b": "vecchio", "matches": [{"folder": "match_01", "a_team": "yellow"},
                                                                     {"folder": "match_02", "a_team": "blue"}]}, f)
            import contextlib
            import io
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(stats.main([folder]), 0)
            self.assertIn("nuovo contro vecchio: 2 partite, 2 vinte", out.getvalue())
        finally:
            shutil.rmtree(folder)


class RunSeriesTest(unittest.TestCase):
    """series.run_series() with a fake match.play(): A wins every match by one goal."""

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.calls, self.real_play = [], match.play

        def play(yellow, blue, half, fast=False, robots=None, robot_names=None, folder=None, seed=None, **kw):
            self.calls.append({"yellow": yellow, "blue": blue, "half": half, "fast": fast, "seed": seed,
                               "folder": folder, "robots": robots, "names": robot_names})
            os.makedirs(folder, exist_ok=True)
            a_team = "yellow" if match.per_robot(yellow)[0] == "nuovo" else "blue"
            score = {a_team: 2, "yellow" if a_team == "blue" else "blue": 1}
            with open(os.path.join(folder, "events.jsonl"), "w", encoding="utf-8") as f:
                f.write(json.dumps({"event": "match_end", "score": score}) + "\n")
            return {"state": "finished", "score": score, "wall_s": 1.0}

        match.play = play

    def tearDown(self):
        match.play = self.real_play
        shutil.rmtree(self.root)

    def test_plan(self):
        self.assertEqual(series.plan(3, 5), [(1, 5, "yellow"), (2, 6, "blue"), (3, 7, "yellow")])

    def test_eta(self):
        """Fase 24: time left from the mean wall time of the ended matches, K at a time."""
        rows = [{"wall_s": 50.0}, {"wall_s": 70.0}, {"wall_s": None}]
        s = {"state": "running", "planned": 10, "parallel": 2, "matches": rows}
        self.assertEqual(series.eta(s), 4 * 60.0)  # 7 to go, 2 at a time: 4 rounds of 60 s
        self.assertEqual(series.eta(dict(s, parallel=1)), 7 * 60.0)
        self.assertIsNone(series.eta(dict(s, state="finished")))
        self.assertIsNone(series.eta(dict(s, matches=[])))
        self.assertIsNone(series.eta(dict(s, planned=3)))
        self.assertEqual(series.eta_text(30), "about 1 min left")
        self.assertEqual(series.eta_text(600), "about 10 min left")

    def test_series(self):
        rows = []
        result = series.run_series("nuovo", ("vecchio", "portiere"), 4, half=30, parallel=2, first_seed=10,
                                   robots={"a": {"mass": 1.2}}, robot_names={"a": "pesante"}, root=self.root,
                                   on_match=lambda s, row: rows.append(row["number"]))
        self.assertEqual(sorted(rows), [1, 2, 3, 4])
        self.assertEqual(result["state"], "finished")
        self.assertEqual([m["seed"] for m in result["matches"]], [10, 11, 12, 13])
        self.assertEqual([m["a_team"] for m in result["matches"]], ["yellow", "blue", "yellow", "blue"])
        self.assertTrue(all(m["result"] == "W" and m["for"] == 2 for m in result["matches"]))
        self.assertEqual((result["summary"]["wins"], result["summary"]["goal_diff"]), (4, 1.0))
        self.assertEqual(result["summary"]["verdict"], "a")
        self.assertEqual((result["a"], result["b"], result["a_robot"]), ("nuovo", "vecchio / portiere", "pesante"))
        # Every match fast, in the series folder, with A and its robot on its side.
        second = sorted(self.calls, key=lambda c: c["seed"])[1]
        self.assertTrue(second["fast"])
        self.assertEqual((second["yellow"], second["blue"]), (("vecchio", "portiere"), "nuovo"))
        self.assertEqual(second["robots"], {"blue": {"mass": 1.2}, "yellow": None})
        self.assertEqual(second["names"]["blue"], "pesante")
        self.assertEqual(os.path.dirname(second["folder"]), os.path.join(self.root, "logs", result["id"]))
        saved = series.read_series(os.path.join(self.root, "logs", result["id"]))
        self.assertEqual(saved["state"], "finished")
        self.assertEqual(len(saved["matches"]), 4)
        self.assertEqual([s["id"] for s in series.list_series(self.root)], [result["id"]])

    def test_stop(self):
        result = series.run_series("nuovo", "vecchio", 5, root=self.root, stopped=lambda: len(self.calls) >= 2)
        self.assertEqual(len(result["matches"]), 2)
        self.assertEqual(result["state"], "stopped")
        self.assertRaises(ValueError, series.run_series, "a", "b", 0, root=self.root)

    def test_failed_match_stops_the_series(self):
        tries = []

        def play(*a, **kw):
            tries.append(1)
            raise RuntimeError("Webots crashed")
        match.play = play
        with self.assertRaises(RuntimeError):
            series.run_series("nuovo", "vecchio", 8, root=self.root, parallel=1)
        self.assertLess(len(tries), 8)  # the queued matches were not played

    def test_write_while_read(self):
        """On Windows series.json cannot be replaced while the app has it open: try again."""
        real_replace, failures = os.replace, []

        def replace(src, dst):
            if len(failures) < 2:
                failures.append(dst)
                raise PermissionError(13, "in use", dst)
            real_replace(src, dst)

        data = {"stamp": "x", "a": "a", "b": "b", "planned": 1, "matches": [], "state": "running"}
        os.replace = replace
        try:
            series.write_series(self.root, data)
        finally:
            os.replace = real_replace
        self.assertEqual(len(failures), 2)
        self.assertEqual(series.read_series(self.root), data)
        self.assertEqual([n for n in os.listdir(self.root) if n.endswith(".tmp")], [])


if __name__ == "__main__":
    unittest.main()
