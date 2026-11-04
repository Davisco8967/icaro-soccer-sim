#!/usr/bin/env python3
"""Open Webots worlds headless and check them. Used by `make test`.

- worlds/test_<name>.wbt: passes if Webots exits 0 and prints "PASS test_<name>".
- any other world: a copy with a small supervisor (controllers/world_open_check)
  appended must open, run a few steps and quit cleanly.
- in both cases any Webots warning or error in the output fails the world, except
  the known messages about the machine (software OpenGL in CI and cloud).
- a world that prints "DIGEST <name> <value>" (a fingerprint of the whole run) is run a
  second time and must print the same value: same seed, same simulation (SPEC §7).

Usage: run_worlds.py [--webots "<command>"] --flags "<flags>" WORLD...
Without --webots (make test on Windows) Webots is found as in scripts/match.py.
"""

import argparse
import os
import shlex
import subprocess
import sys

import match  # same folder: find_webots, headless_prefix

OPEN_CHECK = "world_open_check"
TIMEOUT_S = 600

# Messages about the host, not about the world (CI and cloud run Webots as root,
# without USER and with software OpenGL).
IGNORED = (
    "System below the minimal requirements",
    "It is not recommended to run Webots as root",
    "USER or USERNAME environment variable not set",
    'Detected locale "C"',
)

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


def passed(output, name):
    return any(line.startswith("PASS " + name) for line in output.splitlines())


def digest(output):
    """Value of the "DIGEST <name> <value>" line of a world's output, or None."""
    for line in output.splitlines():
        parts = line.split()
        if len(parts) == 3 and parts[0] == "DIGEST":
            return parts[2]
    return None


def launch(webots, flags, path):
    """(output, exit status) of one Webots run."""
    try:
        # Absolute: the Webots launcher of Windows may not start Webots in this folder.
        proc = subprocess.run(webots + flags + [os.path.abspath(path)], stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, timeout=TIMEOUT_S)
        output, status = proc.stdout.decode("utf-8", "replace"), proc.returncode
    except subprocess.TimeoutExpired as e:
        output, status = (e.stdout or b"").decode("utf-8", "replace"), "timeout"
    print(output, end="" if output.endswith("\n") else "\n")
    return output, status


def problems_in(output, status, name):
    problems = []
    if status != 0:
        problems.append("Webots exit status %s" % status)
    if not passed(output, name):
        problems.append('missing "PASS %s"' % name)
    problems += ["warning: " + w for w in warnings_in(output)]
    return problems


def run(webots, flags, world):
    """Run one world (twice if it prints a digest); return a list of problems (empty if it passed)."""
    name = expected_pass(world)
    path = world
    if name == OPEN_CHECK:
        path = open_check_copy(world)
        with open(world, encoding="utf-8") as src, open(path, "w", encoding="utf-8") as dst:
            dst.write(src.read().rstrip("\n") + "\n" + OPEN_CHECK_NODE)
    try:
        output, status = launch(webots, flags, path)
        problems = problems_in(output, status, name)
        first = digest(output)
        if first is not None and not problems:
            print("== %s again: the same seed must give the same run (SPEC 7)" % world, flush=True)
            output, status = launch(webots, flags, path)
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
        webots = shlex.split(args.webots)
    else:
        found = match.find_webots()
        if not found:
            print("Webots not found: install Webots R2025a, set WEBOTS_HOME or pass --webots")
            return 1
        webots = match.headless_prefix() + [found]
    flags = shlex.split(args.flags)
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
