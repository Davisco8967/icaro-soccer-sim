#!/usr/bin/env python3
"""Open Webots worlds headless and check them. Used by `make test`.

- worlds/test_<name>.wbt: passes if Webots exits 0 and prints "PASS test_<name>".
- any other world: a copy with a small supervisor (controllers/world_open_check)
  appended must open, run a few steps and quit cleanly.
- in both cases any Webots warning or error in the output fails the world, except
  the known messages about the machine (software OpenGL in CI and cloud).
- a world that prints "DIGEST <name> <value>" (a fingerprint of the whole run) is run a
  second time and must print the same value: same seed, same simulation (SPEC §7).
- a world that does not finish in its time (TIMEOUT_S, or TIMEOUTS for the slow ones) fails,
  and Webots is stopped with everything it started, so the next world finds no Webots left.

Usage: run_worlds.py [--webots "<command>"] --flags "<flags>" WORLD...
Without --webots (make test on Windows) Webots is found as in scripts/match.py.
"""

import argparse
import os
import shlex
import subprocess
import sys

import match  # same folder: find_webots, headless_prefix, mac_prefix
import webots_prefs  # same folder: prepare
import run_trial  # same folder: stop() ends Webots and what it started

OPEN_CHECK = "world_open_check"
TIMEOUT_S = 600
# Worlds that need more. test_omni_striker simulates 13 s with the omni camera at 150 fps:
# about 270 s on a Linux CI runner and 520 s on Windows, more than twice that on a slow one.
TIMEOUTS = {"test_omni_striker": 1800, "test_stuck": 120}
STOP_WAIT_S = 60  # after stopping a world that ran out of time, for the rest of its output

# Messages about the host, not about the world (CI and cloud run Webots as root,
# without USER and with software OpenGL).
IGNORED = (
    "System below the minimal requirements",
    "It is not recommended to run Webots as root",
    "USER or USERNAME environment variable not set",
    'Detected locale "C"',
    # macOS: Webots reads the rpath of each controller with `bash -c "otool -l ..."` and waits
    # 500 ms (WbController::copyBinaryAndDependencies); the first otool of a Mac (xcrun looking
    # for the Command Line Tools) can take longer, then the rpath just stays as it is.
    'QProcess: Destroyed while process ("bash") is still running',
)

# Warnings a world is there to cause.
EXPECTED = {"test_stuck": ("'hal_probe' controller exited with status: 3",)}

OPEN_CHECK_NODE = """
Robot {
  name "%s"
  controller "%s"
  supervisor TRUE
}
""" % (OPEN_CHECK, OPEN_CHECK)


def warnings_in(output):
    """Lines of `output` that report a Webots warning or error (Webots prints
    "WARNING:"/"ERROR:", the controller library "Warning:"/"Error:")."""
    found = []
    for line in output.splitlines():
        flagged = "WARNING" in line or "ERROR" in line or line.startswith(("Warning:", "Error:"))
        if flagged and not any(i in line for i in IGNORED):
            found.append(line)
    return found


def expected_pass(world):
    name = os.path.splitext(os.path.basename(world))[0]
    return name if name.startswith("test_") else OPEN_CHECK


def open_check_copy(world):
    """Path of the temporary copy of `world` with the open-check supervisor."""
    folder, base = os.path.split(world)
    return os.path.join(folder, ".open_" + base)


def open_check_text(text):
    """The world with the open-check supervisor. Robots with controller "<extern>" (the test
    field: the app starts their programs) get none, or the simulation would wait for them."""
    return text.replace('controller "<extern>"', 'controller "<none>"').rstrip("\n") + "\n" + OPEN_CHECK_NODE


def passed(output, name):
    return any(line.startswith("PASS " + name) for line in output.splitlines())


def digest(output):
    """Value of the "DIGEST <name> <value>" line of a world's output, or None."""
    for line in output.splitlines():
        parts = line.split()
        if len(parts) == 3 and parts[0] == "DIGEST":
            return parts[2]
    return None


def timeout_of(world):
    """Seconds `world` may run before it fails."""
    return TIMEOUTS.get(os.path.splitext(os.path.basename(world))[0], TIMEOUT_S)


def launch(webots, flags, path, timeout=TIMEOUT_S):
    """(output, exit status) of one Webots run; status "timeout" if it did not end in `timeout` s.
    Then Webots is stopped with all it started (xvfb-run, the launcher, the controllers): a
    Webots left running would keep port 1234 and its warning would fail every next world."""
    # Absolute: the Webots launcher of Windows may not start Webots in this folder.
    # Own process group (macOS, Linux; ignored on Windows) for run_trial.stop().
    proc = subprocess.Popen(webots + flags + [os.path.abspath(path)], stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, start_new_session=True)
    try:
        out, _ = proc.communicate(timeout=timeout)
        status = proc.returncode
    except subprocess.TimeoutExpired:
        run_trial.stop(proc)
        try:
            out, _ = proc.communicate(timeout=STOP_WAIT_S)
        except subprocess.TimeoutExpired as e:  # something still holds the output open
            out = e.output
        status = "timeout"
    except KeyboardInterrupt:  # Ctrl+C does not reach a process in another group
        run_trial.stop(proc)
        raise
    output = (out or b"").decode("utf-8", "replace")
    print(output, end="" if output.endswith("\n") else "\n")
    return output, status


def problems_in(output, status, name):
    problems = []
    if status == "timeout":
        problems.append("Webots did not finish in time (stopped)")
    elif status != 0:
        problems.append("Webots exit status %s" % status)
    if not passed(output, name):
        problems.append('missing "PASS %s"' % name)
    problems += ["warning: " + w for w in warnings_in(output) if not any(e in w for e in EXPECTED.get(name, ()))]
    return problems


def run(webots, flags, world):
    """Run one world (twice if it prints a digest); return a list of problems (empty if it passed)."""
    name = expected_pass(world)
    path = world
    if name == OPEN_CHECK:
        path = open_check_copy(world)
        with open(world, encoding="utf-8") as src, open(path, "w", encoding="utf-8") as dst:
            dst.write(open_check_text(src.read()))
    timeout = timeout_of(world)
    try:
        output, status = launch(webots, flags, path, timeout)
        problems = problems_in(output, status, name)
        first = digest(output)
        if first is not None and not problems:
            print("== %s again: the same seed must give the same run (SPEC 7)" % world, flush=True)
            output, status = launch(webots, flags, path, timeout)
            problems = problems_in(output, status, name)
            second = digest(output)
            if second != first:
                problems.append("not deterministic: digest %s the first time, %s the second" % (first, second))
    finally:
        if path != world:
            os.remove(path)
    return problems


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--webots", default=None, help="command that starts Webots")
    parser.add_argument("--flags", default="", help="Webots command-line flags")
    parser.add_argument("worlds", nargs="+")
    args = parser.parse_args(argv)
    # Windows writes to a pipe in cp1252: a character outside it must not stop the run.
    if hasattr(sys.stdout, "reconfigure"):  # not on a test's StringIO
        sys.stdout.reconfigure(errors="replace")
    if args.webots:
        webots = match.mac_prefix() + shlex.split(args.webots)
    else:
        found = match.find_webots()
        if not found:
            print("Webots not found: install Webots R2027a, set WEBOTS_HOME or pass --webots")
            return 1
        webots = match.headless_prefix() + match.mac_prefix() + [found]
    flags = shlex.split(args.flags)
    if "--minimize" in flags:
        # On macOS a minimized Webots loads no world unless its window is saved as maximized.
        webots_prefs.prepare(webots[-1], minimized=True)
    # Test worlds first, in a stable order.
    worlds = sorted(args.worlds, key=lambda w: (expected_pass(w) == OPEN_CHECK, w))
    failed = []
    for world in worlds:
        print("== %s" % world, flush=True)
        problems = run(webots, flags, world)
        for p in problems:
            print("FAIL %s: %s" % (world, p))
        if problems:
            failed.append(world)
    if failed:
        print("Failed worlds: %s" % ", ".join(failed))
        return 1
    print("All %d worlds passed" % len(worlds))
    return 0


if __name__ == "__main__":
    sys.exit(main())
