"""Autotuning (scripts/tune.py, docs/ROADMAP.md fase 42): the numbers read in a sketch, the search
played with made-up results (it finds a spoiled parameter again), resuming, and the files."""

import os
import random
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import sketches  # noqa: E402
import tune  # noqa: E402

CODE = """// Tuning: @regola min .. max marks a number.
#include <Arduino.h>
#define FRONT_DEG 12   // degrees @regola 5 .. 25
#define BACK (-0.4f)
const float DUTY = 0.15f;   // speed @regola 0.1 .. 0.9
static constexpr int STEPS = 4; // @regola: 2, 8
const unsigned long WAIT_MS = 220;
const int MODE = 0755;
const int MASK = 0x1F;
/* const float OLD = 1.0f; // @regola 0 .. 2
   const float OLDER = 1.0f; */
static unsigned long last = 0;
float state = 0.5f;
const float HALF = DUTY / 2;
void setup() {}
void loop() { const float inside = 1.5f; (void)inside; }
"""


def rows(code=CODE):
    return {r["nome"]: r for r in tune.constants_of(code, "src/main.cpp")}


class ReadTest(unittest.TestCase):
    def test_constants(self):
        found = rows()
        self.assertEqual(sorted(found), ["BACK", "DUTY", "FRONT_DEG", "STEPS", "WAIT_MS"])
        got = lambda n: tuple(found[n][k] for k in ("valore", "intero", "min", "max", "dichiarato"))  # noqa: E731
        self.assertEqual(got("DUTY"), (0.15, False, 0.1, 0.9, True))
        self.assertEqual(got("FRONT_DEG"), (12, True, 5, 25, True))
        self.assertEqual(got("STEPS"), (4, True, 2, 8, True))
        self.assertEqual(got("BACK"), (-0.4, False, None, None, False))
        self.assertEqual(found["DUTY"]["riga"], 5)

    def test_ranges_as_people_write_them(self):
        for text, want in (("0.2 .. 0.8", (0.2, 0.8)), ("0,2 .. 0,8", (0.2, 0.8)), (": 0.2..0.8, prova", (0.2, 0.8)), ("0.2, 0.8", (0.2, 0.8)),
                           ("0,2; 0,8", (0.2, 0.8)), ("0 1", (0, 1)), ("0..1", (0, 1)), ("-1 .. 1e0", (-1, 1)), ("0.2 ... 0.8.", (0.2, 0.8)),
                           (".2 .. .8", (0.2, 0.8)), ("0,8", None), ("0.2", None), ("0.2 .. alto", None)):
            row = tune.constants_of("const float A = 0.5f; // @regola " + text)[0]
            self.assertEqual((row["min"], row["max"]), want or (None, None), (text, row))
            self.assertEqual("errore" in row, want is None, text)

    def test_wrong_marks_are_told(self):
        for line, said in (("const float A = 0.5f; // @regola", "minimo e il massimo"),
                           ("const float A = 0.5f; // @regola 0.9 .. 0.1", "più piccolo"),
                           ("const float A = 0.5f; // @regola 1 .. 2", "di adesso"),
                           ("const int A = 5; // @regola 1.5 .. 9", "intero"),
                           ("const float A = B * 2; // @regola 1 .. 2", "accanto a un numero"),
                           ("float a = 0.5f; // @regola 0 .. 2", "accanto a un numero")):
            found = tune.constants_of(line)
            self.assertEqual(len(found), 1, line)
            self.assertIn(said, found[0].get("errore", ""), line)

    def test_examples_declare_theirs(self):
        # The marks of the sketches of the project are good.
        for name in sketches.list_sketches():
            for r in tune.constants(name):
                self.assertFalse(r["dichiarato"] and r.get("errore"), (name, r))
        self.assertGreater(len(tune.choose("esempio_attaccante")), 2)


class SearchTest(unittest.TestCase):
    """The search with a made-up robot: it makes a try more often the nearer DUTY is to 0.6."""

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root)
        folder = os.path.join(self.root, "sketches", "mio", "src")
        os.makedirs(folder)
        with open(os.path.join(folder, "main.cpp"), "w", encoding="utf-8", newline="") as f:
            f.write(CODE.replace("\n", "\r\n"))
        with open(os.path.join(self.root, "sketches", "mio", "platformio.ini"), "w", encoding="utf-8") as f:
            f.write("[env:teensy41]\nplatform = teensy\nboard = teensy41\nframework = arduino\n")
        self.seen = []

    def state(self, ranges=None, **kw):
        return tune.new_state("mio", tune.choose("mio", ranges, self.root), {"uno": {}, "due": {}}, root=self.root, **kw)

    def evaluate(self, state, good=lambda v: 1 - 1.6 * abs(v["DUTY"] - 0.6), stop_after=None, luck=False):
        def play(jobs):
            for job in jobs:
                if stop_after is not None and len(self.seen) >= stop_after:
                    raise tune.Stopped()
                c, name, seed, tries = job
                self.seen.append(job)
                rng, p = random.Random("%s %s %s" % (name, seed, c if luck else "")), good(state["candidati"][c])
                yield job, {"prove": [{"try": i + 1, "ok": rng.random() < p, "why": "gol", "time": 3.0} for i in range(tries)]}
        return play

    def test_finds_a_spoiled_parameter_again(self):
        state = self.state({"DUTY": (0.1, 0.9)})
        tune.search(state, self.evaluate(state))
        best = state["migliore"]
        self.assertAlmostEqual(best["valori"]["DUTY"], 0.6, delta=0.1)
        self.assertEqual(best["verdetto"], "meglio")
        self.assertIn("versione migliore", tune.summary(state))
        asked, done = tune.total_tries(state)
        self.assertEqual(asked, done)
        self.assertEqual(state["stato"], "finita")

    def test_the_final_tries_are_new(self):
        state = self.state()
        tune.search(state, self.evaluate(state))
        final = {seed for _, _, seed, tries in self.seen if tries == state["finale"]}
        self.assertEqual(len(final), 1)
        self.assertFalse(final & {seed for _, _, seed, tries in self.seen if tries != state["finale"]})
        # The same tries for all in a round.
        for seed in {j[2] for j in self.seen}:
            self.assertEqual(len({j[3] for j in self.seen if j[2] == seed}), 1)

    def test_says_when_nothing_is_better(self):
        # What is found by luck in the rounds does not pass the final check.
        for seed in range(1, 11):
            state = self.state(seed=seed)
            tune.search(state, self.evaluate(state, good=lambda v: 0.5, luck=True))
            self.assertNotEqual(state["migliore"]["verdetto"], "meglio", seed)
            self.assertIn("Nessun miglioramento", tune.summary(state))

    def test_faster_is_better_when_both_always_make_it(self):
        def play(state, slow):
            for job in state:
                c, name, seed, tries = job
                rng = random.Random("%s %s" % (name, seed))
                yield job, {"prove": [{"try": i + 1, "ok": True, "why": "gol", "time": rng.uniform(4, 5) + slow(c)} for i in range(tries)]}
        state = self.state({"DUTY": (0.1, 0.9)})
        tune.search(state, lambda jobs: play(jobs, lambda c: 3 * abs(state["candidati"][c]["DUTY"] - 0.6)))
        self.assertEqual(state["migliore"]["verdetto"], "veloce")
        self.assertAlmostEqual(state["migliore"]["valori"]["DUTY"], 0.6, delta=0.1)
        self.assertIn("ci mette in media", tune.summary(state))
        # Hardly any change: not faster.
        state = self.state({"DUTY": (0.1, 0.9)})
        noise = random.Random(3)
        tune.search(state, lambda jobs: play(jobs, lambda c: noise.random()))
        self.assertEqual(state["migliore"]["verdetto"], "incerto")
        self.assertIn("più difficili", tune.summary(state))

    def test_parameters_that_change_nothing(self):
        # Every candidate does the very same things: said after one round, not after all of them.
        state = self.state()
        same = lambda jobs: ((j, {"prove": [{"try": i, "ok": i % 2 == 0, "why": "gol", "time": 2.0} for i in range(j[3])]}) for j in jobs)  # noqa: E731
        tune.search(state, same)
        self.assertEqual((state["stato"], state["migliore"], len(state["giri"])), ("finita", None, 0))
        self.assertIn("non cambiano niente", tune.summary(state))
        with self.assertRaises(sketches.UserError):
            tune.write_sketch(state, "nuovo", self.root)

    def test_goes_on_from_where_it_stopped(self):
        whole = self.state()
        tune.search(whole, self.evaluate(whole))
        total, self.seen = len(self.seen), []
        half = self.state()
        with self.assertRaises(tune.Stopped):
            tune.search(half, self.evaluate(half, stop_after=20))
        tune.search(half, self.evaluate(half))
        self.assertEqual(len(self.seen), total)  # nothing played twice
        self.assertEqual(half["migliore"], whole["migliore"])

    def test_candidates(self):
        state = self.state(n=20)
        self.assertEqual(state["candidati"][0], {"FRONT_DEG": 12, "DUTY": 0.15, "STEPS": 4})
        for values in state["candidati"][1:]:
            self.assertTrue(5 <= values["FRONT_DEG"] <= 25 and 0.1 <= values["DUTY"] <= 0.9 and 2 <= values["STEPS"] <= 8, values)
            self.assertIsInstance(values["STEPS"], int)
        # Spread: every fifth of the range is tried.
        self.assertEqual({int((v["DUTY"] - 0.1) / 0.8 * 4.999) for v in state["candidati"][1:]}, {0, 1, 2, 3, 4})
        self.assertEqual(state["candidati"], self.state(n=20)["candidati"])
        self.assertEqual(tune.rounds(16, 6), [(16, 6), (6, 12), (2, 24)])

    def test_requests_are_checked(self):
        for kw in ({"n": 1}, {"n": True}, {"tries": 0}, {"final": 5}, {"seed": 0}):
            with self.assertRaises(sketches.UserError, msg=kw):
                self.state(**kw)
        for ranges in ({}, {"HALF": (0, 1)}, {"last": (0, 1)}, {"DUTY": (0.2, 0.9)}, {"DUTY": 3}, {"DUTY": ("a", 1)},
                       {"DUTY": (0, float("inf"))}, {"STEPS": (2.5, 8)}):
            with self.assertRaises(sketches.UserError, msg=ranges):
                self.state(ranges)

    def test_new_sketch(self):
        state = self.state()
        tune.search(state, self.evaluate(state))
        source = os.path.join(self.root, "sketches", "mio", "src", "main.cpp")
        with open(source, "rb") as f:
            before = f.read()
        self.assertEqual(tune.free_name("mio", self.root), "mio_regolato")
        tune.write_sketch(state, "mio_regolato", self.root)
        with open(source, "rb") as f:
            self.assertEqual(f.read(), before)  # the team's sketch is never touched
        values = state["migliore"]["valori"]
        with open(os.path.join(self.root, "sketches", "mio_regolato", "src", "main.cpp"), "rb") as f:
            text = f.read().decode("utf-8")
        found = {r["nome"]: r["valore"] for r in tune.constants("mio_regolato", self.root) if r["dichiarato"]}
        self.assertEqual(found, values)
        self.assertIn("const float DUTY = %rf;   // speed" % values["DUTY"], text)
        self.assertEqual(len(text.splitlines()), len(CODE.splitlines()))
        self.assertEqual(tune.free_name("mio_regolato", self.root), "mio_regolato_2")
        with self.assertRaises(sketches.UserError):
            tune.write_sketch(state, "mio_regolato", self.root)
        with open(source, "ab") as f:
            f.write(b"// changed\n")
        with self.assertRaises(sketches.UserError):
            tune.write_sketch(state, "altro", self.root)

    def test_run_keeps_what_was_played(self):
        # run() with Webots replaced: the copy goes away, the file is there, a stop is not an error.
        built, played = [], []

        def fake(name, yellow, blue, tries, seed, situation, root, env=None, folder=None, **kw):
            os.makedirs(folder)
            played.append((yellow, env[tune.ENV]))
            return {"id": os.path.basename(folder), "problems": [], "drill": {"n": tries, "prove": [
                {"try": i + 1, "ok": True, "why": "gol", "time": float(len(env[tune.ENV]))} for i in range(tries)]}}

        state = self.state(n=2)
        with mock.patch.object(tune.scenarios, "run", fake):
            tune.run(state, built.append, self.root, parallel=2, stopped=lambda: len(played) >= 3)
            self.assertEqual(state["stato"], "interrotta")
            again = tune.load(state["id"], self.root)
            self.assertGreater(len(again["giocate"]), 0)
            tune.run(again, built.append, self.root)
        self.assertEqual(again["stato"], "finita")
        self.assertTrue(built[0].startswith(tune.COPY_PREFIX))
        self.assertIn("DUTY=", played[0][1])
        self.assertEqual(sketches.list_sketches(self.root), ["mio"])
        self.assertEqual(os.listdir(os.path.join(self.root, "sketches")), ["mio"])
        self.assertEqual(sorted(os.listdir(os.path.join(self.root, "logs"))), [state["id"] + ".json"])
        shown = tune.list_all(self.root)
        self.assertEqual((len(shown), shown[0]["fatte"]), (1, shown[0]["chieste"]))
        self.assertNotIn("giocate", shown[0])
        for bad in ("tune_x", "../a", None, "tune_20260101_000000"):
            with self.assertRaises(sketches.UserError):
                tune.load(bad, self.root)


class CopyTest(unittest.TestCase):
    """The copy that reads its values from ICARO_TUNE, compiled for real."""

    @unittest.skipUnless(shutil.which("g++"), "no g++")
    def test_values_from_the_environment(self):
        with tempfile.TemporaryDirectory() as root:
            folder = os.path.join(root, "sketches", "mio")
            os.makedirs(folder)
            code = CODE.replace("#include <Arduino.h>", "#include <cstdio>").replace("#define BACK (-0.4f)", "#define BACK (-0.4f) // @regola -1 .. 0")
            code += 'int main() { setup(); loop(); printf("%g %d %g %d %g\\n", DUTY, FRONT_DEG, BACK, STEPS, HALF); }\n'
            with open(os.path.join(folder, "mio.ino"), "w", encoding="utf-8") as f:
                f.write(code)
            copy = tune.make_tunable("mio", tune.choose("mio", None, root), root)
            self.assertEqual(sketches.list_sketches(root), ["mio"])
            program = os.path.join(root, "prova")
            subprocess.run(["g++", "-std=c++17", "-x", "c++", os.path.join(root, "sketches", copy, copy + ".ino"), "-o", program], check=True)

            def out(values):
                env = dict(os.environ, **{tune.ENV: values})
                return subprocess.run([program], env=env, stdout=subprocess.PIPE, check=True).stdout.decode().split()

            self.assertEqual(out(""), ["0.15", "12", "-0.4", "4", "0.075"])
            self.assertEqual(out("STEPS=7;DUTY=0.5;FRONT_DEG=20;BACK=-0.25"), ["0.5", "20", "-0.25", "7", "0.25"])
            tune.remove_copy(copy, root)
            self.assertEqual(os.listdir(os.path.join(root, "sketches")), ["mio"])
            tune.remove_copy("mio", root)  # never a sketch of the team
            self.assertEqual(sketches.list_sketches(root), ["mio"])


if __name__ == "__main__":
    unittest.main()
