"""Unit tests for scripts/run_worlds.py (no Webots needed)."""

import contextlib
import io
import os
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import run_worlds  # noqa: E402


class RunWorldsTest(unittest.TestCase):
    def test_host_warnings_are_ignored(self):
        out = ("WARNING: System below the minimal requirements.\n"
               "WARNING: WARNING: System below the minimal requirements.\n"
               "WARNING: It is not recommended to run Webots as root.\n"
               "ERROR: USER or USERNAME environment variable not set, falling back.\n"
               'Warning: QProcess: Destroyed while process ("bash") is still running.\n'
               "INFO: test_x: Starting controller\n")
        self.assertEqual(run_worlds.warnings_in(out), [])

    def test_world_warnings_are_reported(self):
        out = ("INFO: ok\n"
               'Warning: QProcess: Destroyed while process ("test_x") is still running.\n'
               "WARNING: RCJInfraredField.proto: texture size is not a power of two\n"
               "ERROR: field.wbt:12: unknown node\n")
        self.assertEqual(len(run_worlds.warnings_in(out)), 3)

    def test_controller_library_warnings_are_reported(self):
        out = ('Warning: "telemetry emitter" device not found.\n'
               "Error: wb_motor_set_torque() called with a NaN value.\n"
               "INFO hal: a Warning: in the middle is not one\n")
        self.assertEqual(len(run_worlds.warnings_in(out)), 2)

    def test_expected_pass_name(self):
        self.assertEqual(run_worlds.expected_pass("worlds/test_field.wbt"), "test_field")
        self.assertEqual(run_worlds.expected_pass("worlds/field.wbt"), run_worlds.OPEN_CHECK)

    def test_pass_line_must_start_the_line(self):
        self.assertTrue(run_worlds.passed("x\nPASS test_field t=1\n", "test_field"))
        self.assertFalse(run_worlds.passed("echo PASS test_field\n", "test_field"))
        self.assertFalse(run_worlds.passed("PASS test_fiel\n", "test_field"))

    def test_open_check_copy_stays_in_worlds(self):
        # The copy must sit next to the world so relative EXTERNPROTO paths still work.
        self.assertEqual(run_worlds.open_check_copy(os.path.join("worlds", "field.wbt")),
                         os.path.join("worlds", ".open_field.wbt"))

    def test_open_check_gives_extern_robots_no_controller(self):
        # The test field: no app starts the programs of its "<extern>" robots there.
        text = run_worlds.open_check_text('A {\n  controller "<extern>"\n}\nB {\n  controller "x"\n}\n')
        self.assertIn('A {\n  controller "<none>"\n}', text)
        self.assertIn('controller "x"', text)
        self.assertTrue(text.endswith(run_worlds.OPEN_CHECK_NODE))


class DigestTest(unittest.TestCase):
    def test_digest_line(self):
        self.assertEqual(run_worlds.digest("INFO x\nDIGEST test_match_short 0123abcd\nPASS test_match_short\n"),
                         "0123abcd")
        self.assertIsNone(run_worlds.digest("PASS test_field\n"))
        self.assertIsNone(run_worlds.digest("INFO DIGEST is not at the start\n"))


class TimeoutTest(unittest.TestCase):
    # A "Webots" that starts a child which keeps writing to the file it gets (like the
    # controllers and xvfb-run that Webots starts), then waits: it never ends by itself.
    CHILD = ("import sys, time\n"
             "while True:\n"
             "    with open(sys.argv[1], 'a', encoding='utf-8') as f:\n"
             "        f.write('x')\n"
             "    time.sleep(0.05)\n")
    PARENT = ("import subprocess, sys, time\n"
              "subprocess.Popen([sys.executable, '-c', %r, sys.argv[1]])\n"
              "print('started', flush=True)\n"
              "time.sleep(120)\n" % CHILD)

    def test_timeout_of(self):
        self.assertEqual(run_worlds.timeout_of(os.path.join("worlds", "test_omni_striker.wbt")),
                         run_worlds.TIMEOUTS["test_omni_striker"])
        self.assertGreater(run_worlds.TIMEOUTS["test_omni_striker"], run_worlds.TIMEOUT_S)
        self.assertEqual(run_worlds.timeout_of(os.path.join("worlds", "test_field.wbt")), run_worlds.TIMEOUT_S)
        self.assertEqual(run_worlds.timeout_of(os.path.join("worlds", ".open_field.wbt")), run_worlds.TIMEOUT_S)

    def test_timeout_stops_everything_it_started(self):
        folder = tempfile.mkdtemp()
        beat = os.path.join(folder, "beat.txt")
        try:
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                output, status = run_worlds.launch([sys.executable, "-c", self.PARENT], [], beat, timeout=3)
            self.assertEqual(status, "timeout")
            self.assertIn("started", output)  # the output before the timeout is kept
            self.assertIn("did not finish in time", " ".join(run_worlds.problems_in(output, status, "test_x")))
            time.sleep(0.5)
            size = os.path.getsize(beat)
            self.assertGreater(size, 0)  # the child did run
            time.sleep(1.0)
            self.assertEqual(os.path.getsize(beat), size, "the child of the stopped process still runs")
        finally:
            shutil.rmtree(folder, ignore_errors=True)

    def test_normal_exit(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            output, status = run_worlds.launch([sys.executable, "-c", "import sys; print('PASS test_x'); sys.exit(3)"],
                                               [], "unused.wbt", timeout=60)
        self.assertEqual((status, output.strip()), (3, "PASS test_x"))
        self.assertEqual(run_worlds.problems_in(output, status, "test_x"), ["Webots exit status 3"])


class FindWebotsTest(unittest.TestCase):
    def test_minimized_webots_gets_its_preferences(self):
        """make test on macOS: a minimized Webots loads no world without its window saved as
        maximized (scripts/webots_prefs.py)."""
        calls = []
        with mock.patch.object(run_worlds.webots_prefs, "prepare", lambda w, minimized=False: calls.append(
                (w, minimized))), mock.patch.object(run_worlds.match, "mac_prefix", return_value=[]), \
                mock.patch.object(run_worlds, "run", return_value=[]), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(run_worlds.main(["--webots", "'/W/Webots.app/Contents/MacOS/webots'",
                                              "--flags=--batch --minimize", "worlds/test_x.wbt"]), 0)
            self.assertEqual(calls, [("/W/Webots.app/Contents/MacOS/webots", True)])
            run_worlds.main(["--webots", "/W/webots", "--flags=--batch", "worlds/test_x.wbt"])
            self.assertEqual(len(calls), 1)

    def test_without_webots_option_and_without_webots(self):
        # make test on Windows passes no --webots: run_worlds looks for Webots itself.
        saved = run_worlds.match.find_webots
        run_worlds.match.find_webots = lambda: None
        try:
            self.assertEqual(run_worlds.main(["--flags=--batch", os.path.join("worlds", "field.wbt")]), 1)
        finally:
            run_worlds.match.find_webots = saved


if __name__ == "__main__":
    unittest.main()
