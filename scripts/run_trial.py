#!/usr/bin/env python3
"""Runs the calibration trials (sketches/prova_taratura, docs/TARATURA.md) in the simulator
and saves their CSV lines, ready for scripts/compare_runs.py.

  python3 scripts/run_trial.py                      # -> logs/prova_sim.csv
  python3 scripts/run_trial.py --out logs/prova_sim_2.csv --webots /path/to/webots

On Windows write `python` instead of `python3`.

Run `make build` first. Python 3 standard library only.
"""

import argparse
import os
import signal
import subprocess
import sys
import threading

import match  # same folder: find_webots, webots_command

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORLD = os.path.join(ROOT, "worlds", "prova_taratura.wbt")


# The three trials last about 15 s of simulated time; Webots fast mode needs much less, so
# no CSV_END after this long means the sketch or Webots is stuck.
TIMEOUT_S = 300


def collect(stream):
    """(CSV rows without the "CSV," prefix, whether the sketch printed "CSV_END") from the
    sketch output. Rows after CSV_END are not read."""
    rows = []
    for raw in stream:
        line = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else raw
        line = line.strip()
        if line == "CSV_END":
            return rows, True
        if line.startswith("CSV,"):
            rows.append(line[4:])
    return rows, False


def stop(proc, windows=os.name == "nt", call=subprocess.call):
    """Ends Webots and everything it started (xvfb-run, the Webots launcher, the controllers)."""
    if windows:
        # No process groups: taskkill /T ends the whole tree. Only while the launcher still
        # runs, or the number could belong to another program by now.
        if proc.poll() is None:
            call(["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                proc.wait(timeout=30)
            except subprocess.TimeoutExpired:
                pass
        return
    try:
        os.killpg(proc.pid, signal.SIGTERM)
        proc.wait(timeout=30)
    except (ProcessLookupError, subprocess.TimeoutExpired):
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def run(webots, world, out, timeout=TIMEOUT_S, on_start=None):
    """Runs the trials of `world` in Webots and writes their CSV to `out`; returns the number
    of rows. RuntimeError if the sketch printed no data or did not finish in `timeout` s.
    on_start(proc) gets the Webots process (to stop it from elsewhere)."""
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    # Own process group (macOS, Linux; ignored on Windows): xvfb-run and the webots script
    # start children that must stop too.
    proc = subprocess.Popen(match.webots_command(webots, world, fast=True), stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, start_new_session=True)
    if on_start:
        on_start(proc)
    timer = threading.Timer(timeout, stop, [proc])  # ends the output, so collect() returns
    timer.start()
    try:
        rows, finished = collect(proc.stdout)
    finally:
        timer.cancel()
        stop(proc)
    if len(rows) < 2:
        raise RuntimeError("no trial data from the simulator (is the controller built? make build)")
    if not finished:
        raise RuntimeError("the trials did not finish (no CSV_END after %d rows, timeout %g s): file not written"
                           % (len(rows) - 1, timeout))
    with open(out, "w", encoding="utf-8") as f:
        f.write("\n".join(rows) + "\n")
    return len(rows) - 1


def main(argv=None):
    p = argparse.ArgumentParser(description="Run the calibration trials in Webots.")
    p.add_argument("--world", default=WORLD)
    p.add_argument("--out", default=os.path.join(ROOT, "logs", "prova_sim.csv"))
    p.add_argument("--webots", default=None)
    p.add_argument("--timeout", type=float, default=TIMEOUT_S, help="seconds before giving up")
    args = p.parse_args(argv)
    webots = match.find_webots(args.webots)
    if not webots:
        sys.exit("Webots not found: install Webots R2025a or pass --webots")
    try:
        n = run(webots, args.world, args.out, args.timeout)
    except RuntimeError as e:
        sys.exit(str(e))
    print("%d rows -> %s" % (n, os.path.relpath(args.out, ROOT)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
