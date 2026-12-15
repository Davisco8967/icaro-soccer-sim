"""Unit tests of scripts/webots_fork.py (ROADMAP fase 26): what is taken out of the Webots
sources before the build of .github/workflows/webots.yml."""

import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import webots_fork  # noqa: E402


def write(path, text=""):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


class StripTest(unittest.TestCase):
    def setUp(self):
        self.src = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.src)
        write(os.path.join(self.src, "src", "webots", "core", "WbStandardPaths.cpp"))
        for name in ("default", "robots", "samples", "objects"):
            write(os.path.join(self.src, "projects", name, "Makefile"))
        write(os.path.join(self.src, "projects", "Makefile"), "release:\n\t@+make -s -C robots $@\n")
        write(os.path.join(self.src, "scripts", "packaging", "omit_in_projects.txt"),
              "projects/samples/a/\nprojects/default/b\nprojects/robots/c/d.py\n")
        write(os.path.join(self.src, "scripts", "packaging", "controllers_with_urls.txt"),
              "/projects/samples/x.c\n/projects/default/y.py\n/tests/z.c\n")

    def test_strip(self):
        removed = webots_fork.strip(self.src, log=lambda *a: None)
        self.assertEqual(removed, ["objects", "robots", "samples"])
        self.assertEqual(sorted(os.listdir(os.path.join(self.src, "projects"))), ["Makefile", "default"])
        with open(os.path.join(self.src, "projects", "Makefile"), encoding="utf-8") as f:
            makefile = f.read()
        self.assertIn("-C default $@", makefile)
        self.assertNotIn("robots", makefile)
        with open(os.path.join(self.src, "scripts", "packaging", "omit_in_projects.txt"), encoding="utf-8") as f:
            self.assertEqual(f.read(), "projects/default/b\n")
        with open(os.path.join(self.src, "scripts", "packaging", "controllers_with_urls.txt"), encoding="utf-8") as f:
            self.assertEqual(f.read(), "/projects/default/y.py\n/tests/z.c\n")

    def test_not_webots(self):
        with self.assertRaises(webots_fork.ForkError):
            webots_fork.strip(os.path.join(self.src, "projects"), log=lambda *a: None)

    def test_worlds_use_no_webots_project(self):
        """The worlds and PROTO files of ICARO name no PROTO of Webots' projects/, so they open
        in the stripped Webots."""
        for folder in ("worlds", "protos"):
            for name in os.listdir(os.path.join(ROOT, folder)):
                if name.endswith((".wbt", ".proto")):
                    with open(os.path.join(ROOT, folder, name), encoding="utf-8") as f:
                        self.assertNotIn("webots://projects/", f.read(), name)

    def test_tag(self):
        self.assertEqual(webots_fork.WEBOTS_TAG, "R2027a")
        with open(os.path.join(ROOT, ".github", "workflows", "webots.yml"), encoding="utf-8") as f:
            text = f.read()
        self.assertIn("WEBOTS_TAG: R2027a", text)
        self.assertIn("repository: cyberbotics/webots", text)
        self.assertIn("webots_fork.py strip webots", text)


if __name__ == "__main__":
    unittest.main()
