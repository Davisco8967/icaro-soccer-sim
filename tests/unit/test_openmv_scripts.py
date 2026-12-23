"""Unit tests for scripts/openmv_scripts.py: the OpenMV scripts of openmv/ (list, check, new
from a model). No Webots needed."""

import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import openmv_scripts  # noqa: E402
from sketches import UserError  # noqa: E402


class ScriptsTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        base = os.path.join(self.root, "openmv", "base_test")
        os.makedirs(base)
        with open(os.path.join(base, "main.py"), "w", encoding="utf-8") as f:
            f.write("# base_test: finds the ball.\nimport sensor\n# base_test: not the first line\n")
        with open(os.path.join(base, "lab.txt"), "w", encoding="utf-8") as f:
            f.write("soglie\n")
        os.makedirs(os.path.join(self.root, "openmv", "vuota"))  # no main.py: not a script
        os.makedirs(os.path.join(self.root, "openmv", "Maiuscola"))
        with open(os.path.join(self.root, "openmv", "Maiuscola", "main.py"), "w", encoding="utf-8") as f:
            f.write("x = 1\n")

    def tearDown(self):
        shutil.rmtree(self.root)

    def test_list_and_check(self):
        found = openmv_scripts.list_scripts(self.root)
        self.assertEqual([s["name"] for s in found], ["base_test"])
        self.assertEqual(found[0]["summary"], "base_test: finds the ball.")
        self.assertEqual(openmv_scripts.check_script("base_test", self.root), "base_test")
        for bad in ("vuota", "Maiuscola", "../openmv/base_test", "", None, "a/b"):
            with self.assertRaises(UserError, msg=repr(bad)):
                openmv_scripts.check_script(bad, self.root)
        self.assertEqual(openmv_scripts.list_scripts(os.path.join(self.root, "nothing")), [])

    def test_new_from_a_model(self):
        path = openmv_scripts.create_script("mio", "base_test", self.root)
        self.assertEqual(path, os.path.join(self.root, "openmv", "mio", "main.py"))
        with open(path, encoding="utf-8") as f:
            text = f.read()
        self.assertTrue(text.startswith("# mio (da base_test): finds the ball.\n"), text)
        self.assertIn("# base_test: not the first line", text)  # only the first line changes
        self.assertTrue(os.path.isfile(os.path.join(self.root, "openmv", "mio", "lab.txt")))
        self.assertIn("mio", [s["name"] for s in openmv_scripts.list_scripts(self.root)])
        with self.assertRaises(UserError):
            openmv_scripts.create_script("mio", "base_test", self.root)  # exists
        with self.assertRaises(UserError):
            openmv_scripts.create_script("Mio", "base_test", self.root)  # name
        with self.assertRaises(UserError):
            openmv_scripts.create_script("altro", "nessuno", self.root)  # model

    def test_summary_whole_paragraph(self):
        # The first comment paragraph on one line: the app shows no sentence cut in half.
        path = os.path.join(self.root, "openmv", "base_test", "main.py")
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n# base_test: finds the ball. One search per\n# frame.\n#\n# Not this.\nimport sensor\n")
        self.assertEqual(openmv_scripts.summary(path), "base_test: finds the ball. One search per frame.")
        self.assertEqual(openmv_scripts.summary(path, limit=30), "base_test: finds the ball.")
        self.assertEqual(openmv_scripts.summary(os.path.join(self.root, "nothing.py")), "")

    def test_real_examples(self):
        names = [s["name"] for s in openmv_scripts.list_scripts()]
        self.assertIn(openmv_scripts.DEFAULT, names)
        for s in openmv_scripts.list_scripts():
            self.assertTrue(s["summary"].startswith(s["name"] + ":"), s)


if __name__ == "__main__":
    unittest.main()
