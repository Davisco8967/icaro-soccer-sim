"""Unit tests for the window of the app (app/app_window.py, fase 27b), without a browser: the
lookup on each system with fake files, PATH and registry, the command line, the fallback to the
default browser and the --browser and --no-browser flags of icaro_app.main()."""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "app"))

import app_window  # noqa: E402
import icaro_app  # noqa: E402

EDGE_X86 = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
WIN_ENV = {"ProgramFiles(x86)": r"C:\Program Files (x86)", "ProgramFiles": r"C:\Program Files",
           "LOCALAPPDATA": r"C:\Users\ikaro\AppData\Local"}


def files(*paths):
    return lambda p: p in paths


def no_which(name):
    return None


class FindBrowserTest(unittest.TestCase):
    def find(self, platform, present=(), which=no_which, registry=lambda exe: None):
        return app_window.find_browser(platform=platform, isfile=files(*present), which=which,
                                       env=WIN_ENV, registry=registry, home="/Users/ikaro")

    def test_windows_edge_in_program_files(self):
        self.assertEqual(self.find("win32", [EDGE_X86]), EDGE_X86)
        edge64 = r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"
        self.assertEqual(self.find("win32", [edge64]), edge64)

    def test_windows_edge_before_chrome(self):
        chrome = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
        self.assertEqual(self.find("win32", [chrome, EDGE_X86]), EDGE_X86)
        self.assertEqual(self.find("win32", [chrome]), chrome)

    def test_windows_registry(self):
        other = r"D:\Edge\msedge.exe"
        reg = {"msedge.exe": '"%s"' % other}
        self.assertEqual(self.find("win32", [other], registry=reg.get), other)
        # A registry entry whose file is gone does not count.
        self.assertIsNone(self.find("win32", [], registry=reg.get))

    def test_windows_never_uses_path(self):
        self.assertIsNone(self.find("win32", which=lambda n: "/usr/bin/" + n))

    def test_registry_lookup_off_windows(self):
        if sys.platform != "win32":
            self.assertIsNone(app_window.windows_registry_path("msedge.exe"))

    def test_macos_bundles(self):
        chrome = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
        brave = "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser"
        mine = "/Users/ikaro/Applications/Chromium.app/Contents/MacOS/Chromium"
        self.assertEqual(self.find("darwin", [brave, chrome]), chrome)
        self.assertEqual(self.find("darwin", [brave]), brave)
        self.assertEqual(self.find("darwin", [mine]), mine)
        self.assertIsNone(self.find("darwin", which=lambda n: "/usr/local/bin/" + n))

    def test_linux_path(self):
        on_path = {"chromium": "/usr/bin/chromium", "microsoft-edge": "/usr/bin/microsoft-edge"}
        self.assertEqual(self.find("linux", which=on_path.get), "/usr/bin/chromium")
        self.assertIsNone(self.find("linux"))


class CommandTest(unittest.TestCase):
    URL = "http://127.0.0.1:8642/?t=abc"

    def test_first_time(self):
        cmd = app_window.window_command(EDGE_X86, self.URL, r"C:\ICARO\build\app-window")
        self.assertEqual(cmd, [EDGE_X86, "--app=" + self.URL,
                               r"--user-data-dir=C:\ICARO\build\app-window",
                               "--no-first-run", "--no-default-browser-check",
                               "--window-size=1440,900"])

    def test_later_keeps_size(self):
        cmd = app_window.window_command("/usr/bin/chromium", self.URL, "/p", first_time=False)
        self.assertFalse(any(a.startswith("--window-size") for a in cmd))
        self.assertIn("--app=" + self.URL, cmd)

    def test_only_known_flags(self):
        cmd = app_window.window_command("b", self.URL, "/p")
        known = ("--app=", "--user-data-dir=", "--no-first-run", "--no-default-browser-check",
                 "--window-size=")
        for arg in cmd[1:]:
            self.assertTrue(arg.startswith(known), arg)

    def test_launch_detached(self):
        seen = {}

        def popen(cmd, **kw):
            seen.update(kw)
        app_window.launch(["b"], platform="win32", popen=popen)
        self.assertTrue(seen["creationflags"])
        self.assertNotIn("start_new_session", seen)
        self.assertIs(seen["stdout"], subprocess.DEVNULL)
        seen.clear()
        app_window.launch(["b"], platform="darwin", popen=popen)
        self.assertTrue(seen["start_new_session"])
        self.assertNotIn("creationflags", seen)


class OpenAppTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.profile = os.path.join(self.tmp, "build", "app-window")
        self.launched, self.opened = [], []

    def popen(self, cmd, **kw):
        self.launched.append(cmd)

    def open(self, find, popen=None):
        return app_window.open_app("http://u", self.profile, find=find, popen=popen or self.popen,
                                   fallback=self.opened.append, platform="linux", log=lambda m: None)

    def test_window_and_profile(self):
        self.assertEqual(self.open(lambda: "/usr/bin/chromium"), "window")
        self.assertTrue(os.path.isdir(self.profile))
        self.assertIn("--window-size=1440,900", self.launched[0])
        self.assertEqual(self.opened, [])
        self.assertEqual(self.open(lambda: "/usr/bin/chromium"), "window")
        self.assertFalse(any(a.startswith("--window-size") for a in self.launched[1]))

    def test_fallback_without_browser(self):
        self.assertEqual(self.open(lambda: None), "browser")
        self.assertEqual(self.opened, ["http://u"])
        self.assertEqual(self.launched, [])

    def test_fallback_when_launch_fails(self):
        def broken(cmd, **kw):
            raise FileNotFoundError(cmd[0])
        self.assertEqual(self.open(lambda: "/gone/chrome", popen=broken), "browser")
        self.assertEqual(self.opened, ["http://u"])


class MainFlagsTest(unittest.TestCase):
    """main() with a server that stops at once: which way the page opens."""

    def run_main(self, argv):
        calls = []

        class Server:
            server_address = ("127.0.0.1", 8642)

            def serve_forever(self):
                raise KeyboardInterrupt

            def server_close(self):
                pass

        class Timer:
            def __init__(self, delay, fn, args):
                self.fn, self.args = fn, args

            def start(self):
                self.fn(*self.args)

        with mock.patch.object(icaro_app, "serve", return_value=Server()), \
                mock.patch.object(icaro_app.flash_app, "write_contact"), \
                mock.patch.object(icaro_app.flash_app, "remove_contact"), \
                mock.patch.object(icaro_app, "exit_on_signals"), \
                mock.patch.object(icaro_app.threading, "Timer", Timer), \
                mock.patch.object(icaro_app.app_window, "open_app",
                                  lambda url, profile: calls.append(("window", profile))), \
                mock.patch.object(icaro_app.webbrowser, "open",
                                  lambda url: calls.append(("browser", url))), \
                mock.patch("builtins.print"):
            self.assertEqual(icaro_app.main(argv), 0)
        return calls

    def test_window_by_default(self):
        calls = self.run_main([])
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0], ("window", os.path.join(ROOT, "build", "app-window")))

    def test_browser_flag(self):
        calls = self.run_main(["--browser"])
        self.assertEqual([c[0] for c in calls], ["browser"])

    def test_no_browser(self):
        self.assertEqual(self.run_main(["--no-browser"]), [])


if __name__ == "__main__":
    unittest.main()
