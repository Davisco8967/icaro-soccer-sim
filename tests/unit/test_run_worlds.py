"""Unit tests for scripts/run_worlds.py (no Webots needed)."""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import run_worlds  # noqa: E402


class RunWorldsTest(unittest.TestCase):
    def test_host_warnings_are_ignored(self):
        out = ("WARNING: System below the minimal requirements.\n"
               "WARNING: WARNING: System below the minimal requirements.\n"
               "WARNING: It is not recommended to run Webots as root.\n"
               "ERROR: USER or USERNAME environment variable not set, falling back.\n"
               "INFO: test_x: Starting controller\n")
        self.assertEqual(run_worlds.warnings_in(out), [])

    def test_world_warnings_are_reported(self):
        out = ("INFO: ok\n"
               "WARNING: RCJInfraredField.proto: texture size is not a power of two\n"
               "ERROR: field.wbt:12: unknown node\n")
        self.assertEqual(len(run_worlds.warnings_in(out)), 2)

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


class DigestTest(unittest.TestCase):
    def test_digest_line(self):
        self.assertEqual(run_worlds.digest("INFO x\nDIGEST test_match_short 0123abcd\nPASS test_match_short\n"),
                         "0123abcd")
        self.assertIsNone(run_worlds.digest("PASS test_field\n"))
        self.assertIsNone(run_worlds.digest("INFO DIGEST is not at the start\n"))


class FindWebotsTest(unittest.TestCase):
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
