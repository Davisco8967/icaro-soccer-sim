"""Unit tests for scripts/compare_runs.py and for scripts/run_trial.py (CSV capture, stopping Webots)."""

import io
import math
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import compare_runs as cr  # noqa: E402
import run_trial  # noqa: E402


def write(text):
    f = tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False)
    f.write(text)
    f.close()
    return f.name


def run(trial_rows):
    """CSV text: t_ms,trial,enc0,heading,ir_max."""
    lines = ["t_ms,trial,enc0,heading,ir_max"]
    lines += ["%d,%d,%g,%g,%g" % row for row in trial_rows]
    return "\n".join(lines) + "\n"


class LoadTest(unittest.TestCase):
    def test_raw_serial_capture(self):
        path = write("esempio: ready\nCSV,t_ms,trial,x\nnoise\nCSV,10,1,0.5\nCSV,20,1,0.7\nCSV_END\n")
        try:
            header, rows = cr.load(path)
        finally:
            os.remove(path)
        self.assertEqual(header, ["t_ms", "trial", "x"])
        self.assertEqual(rows, [[10, 1, 0.5], [20, 1, 0.7]])

    def test_needs_header(self):
        path = write("a,b\n1,2\n")
        try:
            with self.assertRaises(ValueError):
                cr.load(path)
        finally:
            os.remove(path)


class CompareTest(unittest.TestCase):
    def test_identical_runs(self):
        rows = [(2000 + 10 * i, 1, 3 * i, 0.0, 400) for i in range(50)]
        path = write(run(rows))
        try:
            h, r = cr.load(path)
        finally:
            os.remove(path)
        trials = cr.by_trial(h, r)
        results = cr.compare(trials, trials)
        self.assertEqual(len(results), 3)
        for trial, name, rmse, worst, nrmse, n in results:
            self.assertEqual((rmse, worst), (0.0, 0.0))

    def test_offset_time_and_encoder_start(self):
        # Real run starts later and its encoder counter does not start at 0: both ignored.
        sim = [(2000 + 10 * i, 1, 2 * i, 0, 0) for i in range(100)]
        real = [(5000 + 10 * i, 1, 1000 + 2 * i + 4, 0, 0) for i in range(100)]
        ps, pr = write(run(sim)), write(run(real))
        try:
            s, r = cr.by_trial(*cr.load(ps)), cr.by_trial(*cr.load(pr))
        finally:
            os.remove(ps)
            os.remove(pr)
        res = {name: (rmse, nrmse) for _, name, rmse, _, nrmse, _ in cr.compare(s, r)}
        # Encoder relative to the trial start: real = sim exactly (the +4 offset is in both points 0).
        self.assertAlmostEqual(res["enc0"][0], 0.0)

    def test_heading_wraps(self):
        self.assertAlmostEqual(cr.difference("heading", 359.0, 1.0), -2.0)
        self.assertAlmostEqual(cr.difference("heading", 1.0, 359.0), 2.0)
        self.assertAlmostEqual(cr.difference("enc0", 359.0, 1.0), 358.0)

    def test_rmse_and_tolerance(self):
        sim = [(10 * i, 3, 0, 0, 100 + 10 * (i % 2)) for i in range(40)]
        real = [(10 * i, 3, 0, 0, 100) for i in range(40)]
        ps, pr = write(run(sim)), write(run(real))
        try:
            res = cr.compare(cr.by_trial(*cr.load(ps)), cr.by_trial(*cr.load(pr)), {"ir_max"})
            status = cr.main([ps, pr, "--columns", "ir_max"])
        finally:
            os.remove(ps)
            os.remove(pr)
        trial, name, rmse, worst, nrmse, n = res[0]
        self.assertEqual((trial, name, worst), (3, "ir_max", 10.0))
        self.assertAlmostEqual(rmse, math.sqrt(50.0))
        self.assertEqual(nrmse, float("inf"))  # real constant, sim not: never "ok"
        self.assertEqual(status, 1)

    def test_interpolate(self):
        self.assertEqual(cr.interpolate([0, 1, 2], [0, 10, 20], 1.5), 15)
        self.assertIsNone(cr.interpolate([0, 1], [0, 1], 2))


class AlignedTest(unittest.TestCase):
    def test_side_by_side(self):
        sim = {1: ([0.0, 1.0, 2.0], {"enc0": [0, 10, 20], "only_sim": [1, 1, 1]})}
        real = {1: ([0.0, 1.5], {"enc0": [0, 30]}), 2: ([0.0], {"enc0": [0]})}
        st, cols = cr.aligned(sim, real)[1]
        self.assertEqual(list(cr.aligned(sim, real)), [1])
        self.assertEqual(st, [0.0, 1.0, 2.0])
        self.assertEqual(list(cols), ["enc0"])
        self.assertEqual(cols["enc0"], ([0, 10, 20], [0.0, 20.0, None]))
        path = write("")
        try:
            cr.write_aligned(path, sim, real, None)
            with open(path, encoding="utf-8") as f:
                self.assertEqual(f.read().splitlines(), ["trial,t_s,enc0_sim,enc0_real", "1,0.000,0,0",
                                                         "1,1.000,10,20", "1,2.000,20,"])
        finally:
            os.remove(path)


class CaptureTest(unittest.TestCase):
    def test_rows_until_end(self):
        out = io.StringIO("INFO: start\nCSV,t_ms,trial\nhello\nCSV,4,1\nCSV_END\nCSV,8,1\n")
        self.assertEqual(run_trial.collect(out), (["t_ms,trial", "4,1"], True))

    def test_unfinished_run(self):
        # Webots stopped (crash, timeout) before the sketch printed CSV_END.
        out = io.BytesIO(b"CSV,t_ms,trial\nCSV,4,1\n")
        self.assertEqual(run_trial.collect(out), (["t_ms,trial", "4,1"], False))


class FakeProc:
    pid = 4321

    def __init__(self, running):
        self.running, self.waited = running, False

    def poll(self):
        return None if self.running else 0

    def wait(self, timeout=None):
        self.waited = True
        self.running = False


class StopTest(unittest.TestCase):
    def test_windows_ends_the_whole_tree(self):
        calls, proc = [], FakeProc(running=True)
        run_trial.stop(proc, windows=True, call=lambda cmd, **kw: calls.append(cmd))
        self.assertEqual(calls, [["taskkill", "/F", "/T", "/PID", "4321"]])
        self.assertTrue(proc.waited)

    def test_windows_leaves_a_finished_process_alone(self):
        # Its number may already belong to another program.
        calls = []
        run_trial.stop(FakeProc(running=False), windows=True, call=lambda cmd, **kw: calls.append(cmd))
        self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
