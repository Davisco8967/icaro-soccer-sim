"""Unit tests for scripts/webots_prefs.py (docs/ROADMAP.md fase 19): the preferences of
Webots R2025a on the three systems, with made-up homes, a fake `defaults` and a fake
registry. Nothing of this computer is touched."""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import webots_prefs as prefs  # noqa: E402

# A piece of the file Webots R2025a writes on Linux (the [%General] group of QSettings).
LINUX_CONF = """[Directories]
projects=/home/team/Documents/

[%General]
checkWebotsUpdateOnStartup=true
language=
theme=webots_classic.qss

[MainWindow]
position=@Point(0 0)
"""


class LinuxTest(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.path = os.path.join(self.home, ".config", "Cyberbotics", "Webots-R2025a.conf")

    def tearDown(self):
        shutil.rmtree(self.home)

    def read(self):
        with open(self.path, encoding="utf-8") as f:
            return f.read()

    def test_path(self):
        self.assertEqual(prefs.store("linux", self.home).where(), self.path)

    def test_existing_file_keeps_the_rest(self):
        os.makedirs(os.path.dirname(self.path))
        with open(self.path, "w", encoding="utf-8") as f:
            f.write(LINUX_CONF)
        done = prefs.apply(prefs.store("linux", self.home), "linux")
        self.assertEqual(done, {"General/checkWebotsUpdateOnStartup": False, "Internal/firstLaunch": False,
                                "General/telemetry": False})  # the theme was there: kept
        text = self.read()
        self.assertIn("[%General]\ncheckWebotsUpdateOnStartup=false\nlanguage=\ntheme=webots_classic.qss\n"
                      "telemetry=false\n\n[MainWindow]", text)
        self.assertIn("position=@Point(0 0)", text)
        self.assertIn("projects=/home/team/Documents/", text)
        self.assertTrue(text.endswith("[Internal]\nfirstLaunch=false\n"))
        self.assertEqual(prefs.apply(prefs.store("linux", self.home), "linux"), {})  # nothing more to do

    def test_no_file_yet(self):
        prefs.apply(prefs.store("linux", self.home), "linux")
        p = prefs.store("linux", self.home)
        self.assertEqual(p.get("General/theme"), "webots_night.qss")
        self.assertEqual(p.get("General/telemetry"), "false")
        self.assertEqual(p.get("Internal/firstLaunch"), "false")

    def test_user_choices_stay(self):
        os.makedirs(os.path.dirname(self.path))
        with open(self.path, "w", encoding="utf-8") as f:
            f.write("[%General]\ntelemetry=true\ntheme=webots_dusk.qss\n")
        prefs.apply(prefs.store("linux", self.home), "linux")
        p = prefs.store("linux", self.home)
        self.assertEqual((p.get("General/telemetry"), p.get("General/theme")), ("true", "webots_dusk.qss"))


class FakeDefaults:
    """The `defaults` command of macOS over a dict."""

    def __init__(self, values=None):
        self.values = dict(values or {})
        self.calls = []

    def __call__(self, cmd, **kw):
        self.calls.append(cmd)
        if cmd[1] == "read":
            if cmd[3] not in self.values:
                return subprocess.CompletedProcess(cmd, 1, "", "does not exist")
            return subprocess.CompletedProcess(cmd, 0, self.values[cmd[3]] + "\n", "")
        kind, value = cmd[4], cmd[5]
        self.values[cmd[3]] = {"true": "1", "false": "0"}[value] if kind == "-bool" else value
        return subprocess.CompletedProcess(cmd, 0, "", "")


class MacTest(unittest.TestCase):
    def test_defaults_domain_and_keys(self):
        fake = FakeDefaults({"General.theme": "webots_classic.qss", "General.checkWebotsUpdateOnStartup": "1"})
        done = prefs.apply(prefs.store("darwin", run=fake), "darwin")
        self.assertEqual(sorted(done), ["General/checkWebotsUpdateOnStartup", "General/telemetry",
                                        "Internal/firstLaunch"])
        self.assertTrue(all(c[:3] in (["defaults", "read", "com.cyberbotics.Webots-R2025a"],
                                      ["defaults", "write", "com.cyberbotics.Webots-R2025a"]) for c in fake.calls))
        self.assertIn(["defaults", "write", "com.cyberbotics.Webots-R2025a", "General.checkWebotsUpdateOnStartup",
                       "-bool", "false"], fake.calls)
        self.assertEqual(fake.values["Internal.firstLaunch"], "0")
        self.assertEqual(fake.values["General.theme"], "webots_classic.qss")
        fake.calls.clear()
        self.assertEqual(prefs.apply(prefs.store("darwin", run=fake), "darwin"), {})
        self.assertFalse([c for c in fake.calls if c[1] == "write"])

    def test_theme_when_missing(self):
        fake = FakeDefaults()
        prefs.apply(prefs.store("darwin", run=fake), "darwin")
        self.assertIn(["defaults", "write", "com.cyberbotics.Webots-R2025a", "General.theme", "-string",
                       "webots_classic.qss"], fake.calls)


class MinimizedTest(unittest.TestCase):
    """Before a start with --minimize: on macOS the window saved as maximized (otherwise
    Webots R2025a never loads the world), every time; nothing else, nowhere else."""

    def test_mac(self):
        for before in ({}, {"MainWindow.maximized": "0", "MainWindow.size": "@Size(800 600)"}):
            fake = FakeDefaults(before)
            done = prefs.apply(prefs.store("darwin", run=fake), "darwin", minimized=True)
            self.assertEqual(done, {"MainWindow/maximized": True})
            self.assertEqual([c for c in fake.calls if c[1] == "write"],
                             [["defaults", "write", "com.cyberbotics.Webots-R2025a", "MainWindow.maximized", "-bool",
                               "true"]])
            self.assertEqual(prefs.apply(prefs.store("darwin", run=fake), "darwin", minimized=True), {})

    def test_elsewhere_nothing(self):
        home = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, home)
        self.assertEqual(prefs.apply(prefs.store("linux", home=home), "linux", minimized=True), {})
        self.assertFalse(os.path.exists(os.path.join(home, ".config")))
        reg = FakeWinreg()
        self.assertEqual(prefs.apply(prefs.store("win32", winreg=reg), "win32", minimized=True), {})
        self.assertEqual(reg.keys, {})

    def test_prepare_every_time_on_mac(self):
        webots = tempfile.NamedTemporaryFile(delete=False)
        webots.close()
        self.addCleanup(os.remove, webots.name)
        fake = FakeDefaults()
        with mock.patch.object(prefs, "system", return_value="darwin"), \
                mock.patch.object(prefs, "store", return_value=prefs.MacDefaults(fake)), \
                mock.patch.dict(os.environ, {"ICARO_NO_WEBOTS_PREFS": ""}):
            prefs.prepare(webots.name, minimized=True)
            fake.values["MainWindow.maximized"] = "0"  # Webots opened by hand in the meantime
            prefs.prepare(webots.name, minimized=True)
        writes = [c for c in fake.calls if c[1] == "write"]
        self.assertEqual(len(writes), 2)
        self.assertEqual(fake.values, {"MainWindow.maximized": "1"})


class FakeWinreg:
    """The bits of winreg webots_prefs uses, over a dict {path: {name: value}}."""
    HKEY_CURRENT_USER = "HKCU"
    REG_SZ = 1

    def __init__(self, keys=None):
        self.keys = {k: dict(v) for k, v in (keys or {}).items()}

    def OpenKey(self, root, path):
        if path not in self.keys:
            raise FileNotFoundError(path)
        return path

    def CreateKey(self, root, path):
        self.keys.setdefault(path, {})
        return path

    def QueryValueEx(self, handle, name):
        if name not in self.keys[handle]:
            raise FileNotFoundError(name)
        return self.keys[handle][name], self.REG_SZ

    def SetValueEx(self, handle, name, reserved, kind, value):
        assert kind == self.REG_SZ and isinstance(value, str)
        self.keys[handle][name] = value

    def CloseKey(self, handle):
        pass


class WindowsTest(unittest.TestCase):
    KEY = "Software\\Cyberbotics\\Webots-R2025a"

    def test_registry(self):
        reg = FakeWinreg({self.KEY + "\\General": {"telemetry": "true"}})
        store = prefs.store("win32", winreg=reg)
        self.assertEqual(store.where(), "HKEY_CURRENT_USER\\" + self.KEY)
        prefs.apply(store, "win32")
        self.assertEqual(reg.keys[self.KEY + "\\General"], {"telemetry": "true", "checkWebotsUpdateOnStartup": "false",
                                                            "theme": "webots_classic.qss"})
        self.assertEqual(reg.keys[self.KEY + "\\Internal"], {"firstLaunch": "false"})
        self.assertEqual(prefs.apply(prefs.store("win32", winreg=reg), "win32"), {})


class PrepareTest(unittest.TestCase):
    def test_made_up_webots_is_left_alone(self):
        """The tests pass made-up Webots paths to match.webots_command: no preferences then."""
        before = prefs._done
        prefs.prepare("/no/such/webots")
        prefs.prepare(None)
        self.assertEqual(prefs._done, before)


if __name__ == "__main__":
    unittest.main()
