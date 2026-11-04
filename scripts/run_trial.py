#!/usr/bin/env python3
"""Runs the calibration trials (sketches/prova_taratura, docs/TARATURA.md) in the simulator
and saves their CSV lines, ready for scripts/compare_runs.py.

  python3 scripts/run_trial.py                      # -> logs/prova_sim.csv
  python3 scripts/run_trial.py --out logs/prova_sim_2.csv --webots /path/to/webots

Run `make build` first. Python 3 standard library only.
"""

import argparse
import os
import signal
import subprocess
import sys

import match  # same folder: find_webots, webots_command

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def csv_lines(stream):
    """CSV rows (without the "CSV," prefix) from the sketch output, up to "CSV_END"."""
    for raw in stream:
        line = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else raw
        line = line.strip()
        if line == "CSV_END":
            return
        if line.startswith("CSV,"):
            yield line[4:]


def stop(proc):
    """Ends Webots and everything it started."""
    try:
        os.killpg(proc.pid, signal.SIGTERM)
        proc.wait(timeout=30)
    except (ProcessLookupError, subprocess.TimeoutExpired):
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def main(argv=None):
    p = argparse.ArgumentParser(description="Run the calibration trials in Webots.")
    p.add_argument("--world", default=os.path.join(ROOT, "worlds", "prova_taratura.wbt"))
    p.add_argument("--out", default=os.path.join(ROOT, "logs", "prova_sim.csv"))
    p.add_argument("--webots", default=None)
    args = p.parse_args(argv)
    webots = match.find_webots(args.webots)
    if not webots:
        sys.exit("Webots not found: install Webots R2025a or pass --webots")
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    # Own process group: xvfb-run and the webots script start children that must stop too.
    proc = subprocess.Popen(match.webots_command(webots, args.world, fast=True), stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, start_new_session=True)
    rows = 0
    try:
        with open(args.out, "w") as out:
            for row in csv_lines(proc.stdout):
                out.write(row + "\n")
                rows += 1
    finally:
        stop(proc)
    if rows < 2:
        sys.exit("no trial data from the simulator (is the controller built? make build)")
    print("%d rows -> %s" % (rows - 1, os.path.relpath(args.out, ROOT)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
