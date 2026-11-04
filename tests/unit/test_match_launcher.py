"""Unit tests for scripts/match.py (no Webots needed): the temporary world gets the chosen
sketches and referee options, and the log summary reads the final score."""

import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import match  # noqa: E402


class MakeWorldTest(unittest.TestCase):
    def setUp(self):
        with open(match.BASE_WORLD) as f:
            self.base = f.read()

    def test_sketches_and_referee_args(self):
        world = match.make_world(self.base, "mio_sketch", "altro", ["--half", "120", "--quit-at-end"])
        for robot, sketch in (("Y1", "mio_sketch"), ("Y2", "mio_sketch"), ("B1", "altro"), ("B2", "altro")):
            block = world[world.index("DEF %s IcaroRobot" % robot):]
            block = block[:block.index("\n}")]
            self.assertIn('controller "%s"' % sketch, block)
        self.assertIn('controller "referee"\n  controllerArgs [\n    "--half"\n    "120"\n    "--quit-at-end"\n  ]', world)
        self.assertEqual(world.count('controller "esempio_attaccante"'), 0)
        # Nothing else changes.
        self.assertEqual(len(world.splitlines()), len(self.base.splitlines()) + 1)

    def test_missing_robot(self):
        with self.assertRaises(ValueError):
            match.set_controller("Robot {\n}\n", "Y1", "x")


class CommandTest(unittest.TestCase):
    def test_fast_is_headless(self):
        cmd = match.webots_command("/opt/webots", "w.wbt", fast=True)
        self.assertIn("--no-rendering", cmd)
        self.assertEqual(cmd[-1], "w.wbt")
        self.assertIn("--mode=realtime", match.webots_command("/opt/webots", "w.wbt", fast=False))


class SummaryTest(unittest.TestCase):
    def test_score_and_events(self):
        events = [{"t": 0.0, "half": 1, "event": "match_start"},
                  {"t": 12.5, "half": 1, "event": "goal", "team": "yellow", "score": {"yellow": 1, "blue": 0}},
                  {"t": 40.0, "half": 2, "event": "match_end", "score": {"yellow": 1, "blue": 0}}]
        with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False) as f:
            f.write("".join(json.dumps(e) + "\n" for e in events))
        try:
            lines, score, sim_end = match.summary(f.name)
        finally:
            os.remove(f.name)
        self.assertEqual(score, {"yellow": 1, "blue": 0})
        self.assertEqual(sim_end, 40.0)
        self.assertEqual(len(lines), 1)
        self.assertIn("goal", lines[0])


class SpeedTest(unittest.TestCase):
    def test_factor_and_warning(self):
        self.assertIn("2.00x real time", match.speed_text(120, 60))
        self.assertNotIn("slower", match.speed_text(120, 60))
        self.assertIn("slower than real time", match.speed_text(120, 150))
        self.assertIn("unknown", match.speed_text(120, 0))


if __name__ == "__main__":
    unittest.main()
