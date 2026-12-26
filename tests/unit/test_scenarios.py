"""Unit tests of the situations to train on (docs/ROADMAP.md fase 40): controllers/referee/drill.py
judging tries fed by hand, and scripts/scenarios.py. No Webots needed."""

import json
import math
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import scenarios  # noqa: E402  (puts controllers/referee on the path)
import drill  # noqa: E402
import rcj_rules as rules  # noqa: E402
from sketches import UserError  # noqa: E402

STILL = {"posizione": 0, "direzione": 0, "velocita": 0}


def situation(goal="gol", **more):
    return dict({"obiettivo": goal, "tempo": 2, "palla": {"x": -0.3, "y": 0.0}, "robot": {"Y1": {"x": -0.6, "y": 0}},
                 "variazione": STILL}, **more)


class CheckTest(unittest.TestCase):
    def test_files_of_the_project(self):
        found = scenarios.list_all()
        self.assertGreaterEqual(len(found), 5)
        for s in found:
            self.assertNotIn("errore", s)
            self.assertTrue(s["descrizione"], s["nome"])

    def test_wrong_situations(self):
        for wrong, why in ((3, "oggetto"), ({}, "robot giallo"), (situation("vincere"), "obiettivo"), (situation([]), "obiettivo"),
                           (situation(tempo="8"), "tempo"), (situation(tempo=float("nan")), "tempo"),
                           (situation(palla={"x": 9}), "palla x"), (situation(palla={"z": 1}), "chiavi"),
                           (situation(robot={"Y3": {}}), "chiavi"), (situation(robot={"Y1": {"fermo": 1}}), "fermo"),
                           (situation(robot={"B1": {}}), "robot giallo"), (situation(robot={"Y1": {"x": -0.3}}), "uno sopra l'altro"),
                           (situation(robot={"Y1": {"x": 0.3}, "B1": {"x": 0.4}}), "Y1|B1"), (situation(robba=1), "chiavi")):
            with self.assertRaisesRegex(ValueError, why, msg=repr(wrong)):
                drill.check(wrong)

    def test_variations_repeat_and_stay_inside(self):
        s = drill.check(situation(palla={"x": 1.1, "y": 0.8, "vx": 1}, robot={"Y1": {"x": 0.9, "y": 0.7}, "B1": {"x": 0.6, "y": 0.7}},
                                  variazione={"posizione": 0.3, "direzione": 180, "velocita": 1}))
        tries = [drill.varied(s, 4, n) for n in range(1, 40)]
        self.assertEqual(tries, [drill.varied(s, 4, n) for n in range(1, 40)])
        self.assertNotEqual(tries[0], tries[1])
        self.assertNotEqual(tries[0], drill.varied(s, 5, 1))
        for robots, ball in tries:
            self.assertIsNone(drill._overlap(robots, ball))
            self.assertLess(abs(ball["x"]), rules.HX)
            self.assertTrue(0 <= ball["vx"] <= 2)
            for r in robots.values():
                self.assertFalse(rules.Robot("Y1", "yellow", r["x"], r["y"]).touches_wall(), r)


class DrillTest(unittest.TestCase):
    """A Drill stepped by hand; move(seconds since the start signal, drill) gives the ball."""

    def play(self, s, move, tries=1):
        robots = [rules.Robot(n, "yellow" if n[0] == "Y" else "blue") for n in drill.ROBOTS]
        d, events, actions, t = drill.Drill(robots, s, tries, 1), [], [], 0.0
        ball = rules.Ball()
        while d.phase != "finished" and t < 60:
            ev, ac = d.step(t, ball)
            events += ev
            actions += ac
            for a in ac:
                if a["do"] == "place_robot":
                    r = d.robots[a["robot"]]
                    r.x, r.y, r.yaw = a["x"], a["y"], a["yaw"]
                elif a["do"] == "place_ball":
                    ball = rules.Ball(a["x"], a["y"])
            if d.phase == "play":
                ball = move(t - d.started, d) or ball
            t += 0.004
        self.assertEqual(d.phase, "finished")
        return [e for e in events if e["event"] == "try_end"], actions, events

    def test_outcomes(self):
        goal = rules.GOAL_BACK - rules.BALL_R
        ball = lambda x, y=0.0: lambda t, d: rules.Ball(x, y) if t > 0.5 else None  # noqa: E731

        def leaves(t, d):
            if t > 0.5:
                d.robots["Y1"].y = rules.HY

        def reaches(t, d):
            if t > 0.5:
                d.robots["Y1"].x = -0.42
        still = lambda t, d: None  # noqa: E731
        for kind, move, want in (
                ("gol", ball(goal), (True, "gol")), ("gol", ball(-goal), (False, "subito")), ("gol", still, (False, "tempo")),
                ("gol", ball(0, rules.HY + 0.1), (False, "palla_fuori")), ("gol", leaves, (False, "fuori")),
                ("difendi", still, (True, "resistito")), ("difendi", ball(-goal), (False, "subito")),
                ("difendi", ball(0, rules.HY + 0.1), (True, "palla_fuori")), ("difendi", leaves, (False, "fuori")),
                ("allontana", ball(0.01), (True, "allontanata")), ("allontana", still, (False, "tempo")),
                ("tocca", reaches, (True, "toccata")), ("tocca", still, (False, "tempo")),
                ("non_uscire", still, (True, "resistito")), ("non_uscire", leaves, (False, "fuori"))):
            (end,), _, _ = self.play(drill.check(situation(kind)), move)
            self.assertEqual((end["ok"], end["why"]), want, (kind, want))

    def test_the_sequence_of_a_try(self):
        s = situation(robot={"Y1": {"x": -0.6, "y": 0, "direzione": 90}, "B1": {"x": 0.5, "y": 0, "fermo": True}},
                      palla={"x": 0, "y": 0, "vx": -1})
        ends, actions, events = self.play(s, lambda t, d: None, tries=3)
        self.assertEqual([e["try"] for e in ends], [1, 2, 3])
        self.assertEqual(events[-1]["event"], "match_end")
        kinds = [a["do"] for a in actions]
        self.assertEqual(kinds.count("restart_controllers"), 3)
        self.assertEqual(sorted(a["robot"] for a in actions if a["do"] == "remove_robot"), ["B2", "Y2"])
        # The programs start looking at the blue goal (their compass zero), then the robot turns.
        yaws = [round(math.degrees(a["yaw"])) for a in actions if a["do"] == "place_robot" and a["robot"] == "Y1"]
        self.assertEqual(yaws, [0, 90] * 3)
        self.assertEqual([a for a in actions if a["do"] == "roll_ball"], [{"do": "roll_ball", "vx": -1.0, "vy": 0.0}] * 3)
        # Webots stops a ball moved and pushed in the same step.
        d = drill.Drill([rules.Robot(n, "yellow") for n in drill.ROBOTS], s, 1, 1)
        for i in range(2000):
            _, now = d.step(i * 0.004, rules.Ball())
            self.assertFalse({"roll_ball", "place_ball"} <= {a["do"] for a in now})
        self.assertEqual(d.frozen, ["B1"])


class ScenariosTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)

    def test_files(self):
        scenarios.save("prova", situation(), self.root)
        self.assertEqual([s["nome"] for s in scenarios.list_all(self.root)], ["prova"])
        with self.assertRaisesRegex(UserError, "c'è già"):
            scenarios.save("prova", situation(), self.root, replace=False)
        for name in ("../x", "", None, "Con spazi"):
            with self.assertRaises(UserError):
                scenarios.save(name, situation(), self.root)
        with open(os.path.join(self.root, "situazioni", "rotta.json"), "w", encoding="utf-8") as f:
            f.write("{")
        self.assertIn("non si legge", scenarios.list_all(self.root)[1]["errore"])
        scenarios.delete("prova", self.root)
        with self.assertRaisesRegex(UserError, "sconosciuta"):
            scenarios.load("prova", self.root)

    @staticmethod
    def tries(oks):
        return scenarios.results([{"event": "try_end", "try": i + 1, "ok": ok, "why": "gol" if ok else "tempo", "time": 1.0 + i}
                                  for i, ok in enumerate(oks)], len(oks))

    def test_results_and_comparison(self):
        r = self.tries([True] * 13 + [False] * 7)
        self.assertEqual((r["riuscite"], r["n"], r["tempo"], r["perche"]), (13, 20, 7.0, {"gol": 13, "tempo": 7}))
        self.assertAlmostEqual(r["da"], 0.433, 3)
        self.assertAlmostEqual(r["a"], 0.819, 3)
        self.assertEqual(self.tries([])["quota"], None)
        # Exact sign test: 5 against 0 is 2/32, not enough; 6 against 0 is 2/64.
        base = self.tries([False] * 10)
        c = scenarios.comparison(self.tries([True] * 5 + [False] * 5), base)
        self.assertEqual((c["solo_a"], c["solo_b"], c["caso"], c["verdetto"]), (5, 0, 0.0625, "incerto"))
        self.assertEqual(scenarios.comparison(self.tries([True] * 6 + [False] * 4), base)["verdetto"], "a")
        self.assertEqual(scenarios.comparison(base, self.tries([True] * 6 + [False] * 4))["verdetto"], "b")
        self.assertEqual(scenarios.comparison(base, base)["caso"], 1.0)

    def test_run_writes_its_result(self):
        os.makedirs(os.path.join(self.root, "logs", "match_1"))

        def play(yellow, blue, **options):
            self.assertEqual((options["drill"]["prove"], options["seed"]), (2, 7))
            with open(os.path.join(self.root, "logs", "match_1", "events.jsonl"), "w", encoding="utf-8") as f:
                f.write(json.dumps({"t": 1, "event": "try_end", "try": 1, "ok": True, "why": "gol", "time": 1.5}) + "\n")
            return {"id": "match_1", "drill": {"nome": "x", "prove": 2, "seme": 7}, "problems": []}
        with mock.patch.object(scenarios.match, "play", play):
            info = scenarios.run("x", "a", tries=2, seed=7, situation=situation(), root=self.root)
            self.assertEqual((info["drill"]["riuscite"], info["drill"]["n"], info["drill"]["chieste"]), (1, 1, 2))
            self.assertIn("1 su 1", scenarios.text("x", "a", info["drill"]))
            with self.assertRaises(UserError):
                scenarios.run("x", "a", tries=0, situation=situation(), root=self.root)


if __name__ == "__main__":
    unittest.main()
