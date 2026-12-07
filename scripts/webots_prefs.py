#!/usr/bin/env python3
"""Webots preferences for a clean 3D view (docs/ROADMAP.md fase 19): Webots opens on the
world, without the "new version" dialog, the guided tour or the update check.

Webots R2025a reads them at startup (src/webots/gui/WbGuiApplication.cpp, WbMainWindow.cpp):
- no General/theme or no General/telemetry: the "new version" dialog (theme, telemetry);
- Internal/firstLaunch true and no world on the command line: the guided tour;
- General/checkWebotsUpdateOnStartup true: the dialog proposing a newer Webots (the project
  needs exactly R2025a).
They live where Qt's QSettings puts the preferences of organization "Cyberbotics",
application "Webots-R2025a" (src/webots/core/WbPreferences.cpp):
- Linux: ~/.config/Cyberbotics/Webots-R2025a.conf, INI (the group General is [%General]);
- macOS: the domain com.cyberbotics.Webots-R2025a (~/Library/Preferences/<domain>.plist), keys
  with "." for "/" (General.checkWebotsUpdateOnStartup); written with `defaults`, because
  cfprefsd caches the file and would overwrite a direct edit;
- Windows: the registry, HKEY_CURRENT_USER\\Software\\Cyberbotics\\Webots-R2025a, a subkey per
  group, booleans as the strings "true" / "false" as Qt writes them.
Only these keys change, and theme and telemetry only when missing (telemetry: off); the rest
of the preferences stays.

Started minimized (--minimize: fast matches, series, `make test`) on macOS, Webots R2025a whose
window has never been shown never initializes OpenGL, so it loads no world and plays nothing,
forever (a fresh Webots, as the one of the single package, every time; seen on macOS 15.7 and
15.8, with and without tools/macos/connect_fix.c). With MainWindow/maximized true the
constructor of the main window shows it first (WbMainWindow::restorePreferredGeometry), then
WbGuiApplication minimizes it; so before every minimized start on macOS that key is set (the
window also opens maximized when Webots is opened by hand). Python 3 standard library only.

  python3 scripts/webots_prefs.py          # set them
  python3 scripts/webots_prefs.py --show   # where they are and what would change
"""

import argparse
import os
import subprocess
import sys

ORGANIZATION = "Cyberbotics"
APPLICATION = "Webots-R2025a"
MAC_DOMAIN = "com.cyberbotics." + APPLICATION
REGISTRY_KEY = "Software\\%s\\%s" % (ORGANIZATION, APPLICATION)
# Always: no update check and no guided tour.
ALWAYS = {"General/checkWebotsUpdateOnStartup": False, "Internal/firstLaunch": False}
# Before every minimized start, macOS only (see above).
MINIMIZED_MAC = {"MainWindow/maximized": True}
# Webots' own default theme on each system (WbPreferences.cpp); set only when missing.
THEMES = {"linux": "webots_night.qss", "darwin": "webots_classic.qss", "win32": "webots_classic.qss"}


def system(platform=sys.platform):
    return "linux" if platform.startswith("linux") else platform


def if_missing(platform=sys.platform):
    """Keys the "new version" dialog looks for: set only when the user has none."""
    return {"General/theme": THEMES.get(system(platform), "webots_classic.qss"), "General/telemetry": False}


def text(value):
    """A value as Qt writes it in INI files and in the registry."""
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


# ---- Linux: INI file ----------------------------------------------------------------------

def conf_path(home):
    return os.path.join(home, ".config", ORGANIZATION, APPLICATION + ".conf")


def _section(key):
    group, name = key.split("/", 1)
    return "[%s]" % ("%General" if group == "General" else group), name


def ini_get(lines, key):
    """Value of key in the lines of a QSettings INI file, or None."""
    section, name = _section(key)
    current = None
    for line in lines:
        s = line.strip()
        if s.startswith("[") and s.endswith("]"):
            current = s
        elif current == section and "=" in s and s.split("=", 1)[0].strip() == name:
            return s.split("=", 1)[1].strip()
    return None


def ini_set(lines, key, value):
    """The lines with key set to value (the section is added at the end if missing)."""
    section, name = _section(key)
    lines = list(lines)
    start = next((i for i, line in enumerate(lines) if line.strip() == section), None)
    if start is None:
        if lines and lines[-1].strip():
            lines.append("")
        return lines + [section, "%s=%s" % (name, text(value))]
    end = start + 1
    while end < len(lines) and not lines[end].strip().startswith("["):
        if "=" in lines[end] and lines[end].split("=", 1)[0].strip() == name:
            lines[end] = "%s=%s" % (name, text(value))
            return lines
        end += 1
    while end > start + 1 and not lines[end - 1].strip():
        end -= 1  # before the blank line that ends the section
    lines.insert(end, "%s=%s" % (name, text(value)))
    return lines


class IniFile:
    def __init__(self, path):
        self.path = path
        try:
            with open(path, encoding="utf-8") as f:
                self.lines = f.read().splitlines()
        except FileNotFoundError:
            self.lines = []
        self.changed = False

    def where(self):
        return self.path

    def get(self, key):
        return ini_get(self.lines, key)

    def set(self, key, value):
        self.lines = ini_set(self.lines, key, value)
        self.changed = True

    def save(self):
        if self.changed:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(self.path, "w", encoding="utf-8") as f:
                f.write("\n".join(self.lines) + "\n")


# ---- macOS: defaults ------------------------------------------------------------------------

class MacDefaults:
    def __init__(self, run=subprocess.run):
        self.run = run

    def where(self):
        return "defaults %s (~/Library/Preferences/%s.plist)" % (MAC_DOMAIN, MAC_DOMAIN)

    @staticmethod
    def mac_key(key):
        return key.replace("/", ".")

    def get(self, key):
        res = self.run(["defaults", "read", MAC_DOMAIN, self.mac_key(key)], capture_output=True, text=True)
        if res.returncode != 0:
            return None
        value = res.stdout.strip()
        return {"1": "true", "0": "false"}.get(value, value)  # defaults prints booleans as 1 / 0

    def set(self, key, value):
        kind = "-bool" if isinstance(value, bool) else "-string"
        self.run(["defaults", "write", MAC_DOMAIN, self.mac_key(key), kind, text(value)], check=True,
                 capture_output=True)

    def save(self):
        pass


# ---- Windows: registry ----------------------------------------------------------------------

class Registry:
    """The registry through a module like winreg (a fake in the tests)."""

    def __init__(self, winreg=None):
        if winreg is None:
            import winreg  # noqa: F811 (Windows only)
        self.reg = winreg

    def where(self):
        return "HKEY_CURRENT_USER\\" + REGISTRY_KEY

    @staticmethod
    def split(key):
        group, name = key.split("/", 1)
        return REGISTRY_KEY + "\\" + group.replace("/", "\\"), name

    def get(self, key):
        path, name = self.split(key)
        try:
            handle = self.reg.OpenKey(self.reg.HKEY_CURRENT_USER, path)
        except OSError:
            return None
        try:
            return str(self.reg.QueryValueEx(handle, name)[0])
        except OSError:
            return None
        finally:
            self.reg.CloseKey(handle)

    def set(self, key, value):
        path, name = self.split(key)
        handle = self.reg.CreateKey(self.reg.HKEY_CURRENT_USER, path)
        try:
            self.reg.SetValueEx(handle, name, 0, self.reg.REG_SZ, text(value))
        finally:
            self.reg.CloseKey(handle)

    def save(self):
        pass


def store(platform=sys.platform, home=None, run=subprocess.run, winreg=None):
    """Where the preferences of Webots R2025a live on this system."""
    platform = system(platform)
    if platform == "darwin":
        return MacDefaults(run)
    if platform == "win32":
        return Registry(winreg)
    return IniFile(conf_path(home or os.path.expanduser("~")))


def changes(prefs, platform=sys.platform, minimized=False):
    """{key: value} still to set for a clean start; minimized: for a start with --minimize."""
    if minimized:
        wanted = MINIMIZED_MAC if system(platform) == "darwin" else {}
        return {k: v for k, v in wanted.items() if prefs.get(k) != text(v)}
    todo = {k: v for k, v in ALWAYS.items() if prefs.get(k) != text(v)}
    todo.update({k: v for k, v in if_missing(platform).items() if prefs.get(k) is None})
    return todo


def apply(prefs, platform=sys.platform, minimized=False):
    """Sets what is missing; returns {key: value} set."""
    todo = changes(prefs, platform, minimized)
    for key, value in todo.items():
        prefs.set(key, value)
    prefs.save()
    return todo


_done = False


def prepare(webots, minimized=False):
    """Before Webots opens (scripts/match.py webots_command, scripts/run_worlds.py), only for a
    Webots that is there (not the made-up paths of the tests), never fatal. With its window:
    once per program. Minimized (--minimize): on macOS every time (a Webots opened by hand in
    the meantime may have saved its window as not maximized), elsewhere nothing."""
    global _done
    if not webots or not os.path.isfile(webots) or os.environ.get("ICARO_NO_WEBOTS_PREFS"):
        return
    if minimized:
        if system() != "darwin":
            return
    elif _done:
        return
    else:
        _done = True
    try:
        apply(store(), minimized=minimized)
    except Exception as e:  # noqa: BLE001 - a dialog in Webots is better than no Webots
        print("webots_prefs: %s" % e, file=sys.stderr)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--show", action="store_true", help="show where and what would change, without writing")
    args = p.parse_args(argv)
    prefs = store()
    print("preferenze di Webots: %s" % prefs.where())
    todo = changes(prefs) if args.show else apply(prefs)
    for key, value in todo.items():
        print("  %s%s = %s" % ("da mettere: " if args.show else "", key, text(value)))
    if not todo:
        print("  già a posto")
    return 0


if __name__ == "__main__":
    sys.exit(main())
