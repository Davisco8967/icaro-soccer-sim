"""The app in a window of its own (docs/ROADMAP.md fase 27b).

open_app() shows the page of app/icaro_app.py in a Chromium based browser that is already on
the computer, in "app mode" (--app=URL): a window without tabs and address bar, like a desktop
program. The window has its own profile folder (--user-data-dir in build/app-window), so it is
separate from the user's browser and remembers its size and place. Windows: Microsoft Edge
(always there on Windows 10 and 11) or Chrome; macOS: Chrome, Edge, Brave or Chromium in
/Applications; Linux: the first of them on PATH. Without any of them, or when the launch fails,
the default browser opens the page as before.

Every lookup (platform, files, PATH, registry) can be replaced, so the tests run anywhere.
Python 3 standard library only.
"""

import os
import shutil
import subprocess
import sys
import webbrowser

WINDOW_SIZE = (1440, 900)  # first opening only: then the window keeps the size the user gives it

# Windows: (environment variable of the base folder, path below it).
WINDOWS_PATHS = [
    ("ProgramFiles(x86)", r"Microsoft\Edge\Application\msedge.exe"),
    ("ProgramFiles", r"Microsoft\Edge\Application\msedge.exe"),
    ("LOCALAPPDATA", r"Microsoft\Edge\Application\msedge.exe"),
    ("ProgramFiles", r"Google\Chrome\Application\chrome.exe"),
    ("ProgramFiles(x86)", r"Google\Chrome\Application\chrome.exe"),
    ("LOCALAPPDATA", r"Google\Chrome\Application\chrome.exe"),
]
WINDOWS_APP_PATHS = ["msedge.exe", "chrome.exe"]  # keys under App Paths in the registry

# macOS: application bundles, looked for in /Applications and then ~/Applications.
MAC_APPS = ["Google Chrome", "Microsoft Edge", "Brave Browser", "Chromium"]

# Linux (and other Unix): commands on PATH.
UNIX_COMMANDS = ["google-chrome", "google-chrome-stable", "chromium", "chromium-browser",
                 "microsoft-edge", "microsoft-edge-stable", "brave-browser"]


def windows_registry_path(exe):
    """Path of exe from the App Paths key of the registry (current user, then machine), or
    None. Only on Windows: elsewhere winreg does not exist."""
    try:
        import winreg
    except ImportError:
        return None
    key = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths" + "\\" + exe
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(hive, key) as k:
                value = winreg.QueryValue(k, None)
        except OSError:
            continue
        if value:
            return value
    return None


def find_browser(platform=None, isfile=os.path.isfile, which=shutil.which, env=None,
                 registry=windows_registry_path, home=None):
    """The executable of a Chromium based browser to open the app window with, or None."""
    platform = sys.platform if platform is None else platform
    env = os.environ if env is None else env
    if platform.startswith("win"):
        for var, rel in WINDOWS_PATHS:
            base = env.get(var)
            if base:
                path = base.rstrip("\\/") + "\\" + rel
                if isfile(path):
                    return path
        for exe in WINDOWS_APP_PATHS:
            path = (registry(exe) or "").strip().strip('"')
            if path and isfile(path):
                return path
        return None
    if platform == "darwin":
        home = os.path.expanduser("~") if home is None else home
        for folder in ("/Applications", home.rstrip("/") + "/Applications"):
            for name in MAC_APPS:
                path = "%s/%s.app/Contents/MacOS/%s" % (folder, name, name)
                if isfile(path):
                    return path
        return None
    for name in UNIX_COMMANDS:
        path = which(name)
        if path:
            return path
    return None


def window_command(browser, url, profile, first_time=True, size=WINDOW_SIZE):
    """Command line that opens url in an app window with its own profile folder. The size goes
    only the first time, so that later the window opens as the user left it."""
    cmd = [browser, "--app=" + url, "--user-data-dir=" + profile,
           "--no-first-run", "--no-default-browser-check"]
    if first_time:
        cmd.append("--window-size=%d,%d" % size)
    return cmd


def launch(cmd, platform=None, popen=subprocess.Popen):
    """Starts the browser detached from the app: its output does not fill the app's terminal
    and Ctrl+C there does not reach it."""
    platform = sys.platform if platform is None else platform
    kw = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if platform.startswith("win"):
        kw["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x200) | \
            getattr(subprocess, "DETACHED_PROCESS", 0x8)
    else:
        kw["start_new_session"] = True
    return popen(cmd, **kw)


def open_app(url, profile, find=find_browser, popen=subprocess.Popen, fallback=webbrowser.open,
             platform=None, log=print):
    """Opens url in an app window, or in the default browser when there is no Chromium based
    browser or it does not start. Returns "window" or "browser"."""
    browser = find()
    if browser:
        first_time = not os.path.isdir(profile)
        try:
            os.makedirs(profile, exist_ok=True)
            launch(window_command(browser, url, profile, first_time), platform, popen)
            return "window"
        except OSError as e:
            log("non riesco ad aprire la finestra con %s (%s): apro il browser" % (browser, e))
    fallback(url)
    return "browser"
