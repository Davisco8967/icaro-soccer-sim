#!/usr/bin/env python3
"""Plays a 2 v 2 match from the command line (docs/ROADMAP.md fase 8).

  python3 scripts/match.py --yellow esempio_attaccante --blue esempio_attaccante
  python3 scripts/match.py --yellow mio_sketch --blue esempio_attaccante --half 120 --fast --record

Builds a temporary copy of worlds/match_2v2.wbt with the chosen sketch for each team (the
controller of its two robots), starts Webots, and at the end prints the events and the score
from the referee log, and how fast it ran compared with real time (SPEC §7). --fast: no
graphics, as fast as possible; otherwise Webots opens and plays in real time. Run
`make build` first: every sketch needs its controller.
Python 3 standard library only.
"""

import argparse
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE_WORLD = os.path.join(ROOT, "worlds", "match_2v2.wbt")
TEAMS = {"yellow": ("Y1", "Y2"), "blue": ("B1", "B2")}


def set_controller(world, robot_def, controller):
    """World text with the controller of `DEF robot_def IcaroRobot { ... }` replaced."""
    pattern = re.compile(r'(DEF %s IcaroRobot \{.*?\n  controller ")[^"]*(")' % re.escape(robot_def), re.S)
    new, n = pattern.subn(lambda m: m.group(1) + controller + m.group(2), world, count=1)
    if n != 1:
        raise ValueError("no robot DEF %s with a controller in the world" % robot_def)
    return new


def set_referee_args(world, args):
    """World text with the referee controllerArgs replaced by `args`."""
    body = "".join('    "%s"\n' % a for a in args)
    pattern = re.compile(r'(controller "referee"\n  controllerArgs \[\n).*?(  \])', re.S)
    new, n = pattern.subn(lambda m: m.group(1) + body + m.group(2), world, count=1)
    if n != 1:
        raise ValueError("no referee controllerArgs in the world")
    return new


def make_world(base, yellow, blue, referee_args):
    world = base
    for team, sketch in (("yellow", yellow), ("blue", blue)):
        for robot in TEAMS[team]:
            world = set_controller(world, robot, sketch)
    return set_referee_args(world, referee_args)


def webots_candidates(env):
    """Where Webots R2025a may be, WEBOTS_HOME first: the default install folders of macOS,
    Linux and Windows (for all users or only for the current one)."""
    homes = [env["WEBOTS_HOME"]] if env.get("WEBOTS_HOME") else []
    homes += ["/Applications/Webots.app", "/usr/local/webots"]
    if env.get("ProgramFiles"):
        homes.append(os.path.join(env["ProgramFiles"], "Webots"))
    if env.get("LOCALAPPDATA"):
        homes.append(os.path.join(env["LOCALAPPDATA"], "Programs", "Webots"))
    candidates = []
    for home in homes:
        candidates += [os.path.join(home, "Contents", "MacOS", "webots"),            # macOS
                       os.path.join(home, "msys64", "mingw64", "bin", "webots.exe"),  # Windows
                       os.path.join(home, "webots")]                                  # Linux
    return candidates


def find_webots(explicit=None, env=None, isfile=os.path.isfile, which=shutil.which):
    if explicit:
        return explicit
    for c in webots_candidates(os.environ if env is None else env):
        if isfile(c):
            return c
    return which("webots")


def world_path(path):
    """`path` as written in a world file: "\\" starts an escape in a Webots string, and
    Windows accepts "/" as well."""
    return path.replace("\\", "/")


def headless_prefix():
    """Linux without a display (CI, cloud): Webots still needs an X server, xvfb-run gives one."""
    if sys.platform.startswith("linux") and not os.environ.get("DISPLAY") and shutil.which("xvfb-run"):
        return ["xvfb-run", "-a"]
    return []


def webots_command(webots, world, fast):
    cmd = [webots]
    if fast:
        cmd = headless_prefix() + cmd + ["--batch", "--mode=fast", "--no-rendering", "--stdout", "--stderr",
                                         "--minimize"]
    else:
        cmd += ["--mode=realtime"]
    return cmd + [world]


def summary(log_path):
    """Lines to print from the referee log (JSON lines), the final score and the simulated
    time of the last event."""
    lines, score, last_t = [], None, 0.0
    with open(log_path, encoding="utf-8") as f:
        for raw in f:
            e = json.loads(raw)
            last_t = e.get("t", last_t)
            if e["event"] in ("goal", "out_of_bounds", "pushed_out", "damaged", "multiple_defense", "pushing",
                              "lack_of_progress", "ball_out", "half_time"):
                details = {k: v for k, v in e.items() if k not in ("t", "half", "event")}
                lines.append("%7.1f s  %-17s %s" % (e["t"], e["event"], json.dumps(details)))
            if e["event"] == "match_end":
                score = e["score"]
    return lines, score, last_t


def speed_text(sim_seconds, wall_seconds):
    """How many times real time the match ran (docs/SPEC.md §7: at least 1x on the team Macs)."""
    if wall_seconds <= 0:
        return "speed: unknown"
    factor = sim_seconds / wall_seconds
    note = "" if factor >= 0.98 else "  (slower than real time: SPEC section 7 asks for at least 1x)"
    return "speed: %.0f s of match in %.0f s, %.2fx real time%s" % (sim_seconds, wall_seconds, factor, note)


def main(argv=None):
    p = argparse.ArgumentParser(description="Play a 2 v 2 match in Webots.")
    p.add_argument("--yellow", default="esempio_attaccante", help="sketch of the yellow team")
    p.add_argument("--blue", default="esempio_attaccante", help="sketch of the blue team")
    p.add_argument("--half", type=float, default=600, help="seconds per half")
    p.add_argument("--fast", action="store_true", help="no graphics, as fast as possible")
    p.add_argument("--record", action="store_true", help="also save a replay (HTML) in logs/")
    p.add_argument("--webots", default=None, help="path of the webots executable")
    args = p.parse_args(argv)

    for sketch in (args.yellow, args.blue):
        if not os.path.isfile(os.path.join(ROOT, "controllers", sketch, "Makefile")):
            sys.exit("no controller for sketch '%s' (controllers/%s); see README, then make build" % (sketch, sketch))
    webots = find_webots(args.webots)
    if not webots:
        sys.exit("Webots not found: install Webots R2025a or pass --webots")

    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    log = os.path.join(ROOT, "logs", "match_%s.jsonl" % stamp)
    referee_args = ["--half", "%g" % args.half, "--log", world_path(log), "--quit-at-end"]
    if args.record:
        referee_args += ["--record", world_path(os.path.join(ROOT, "logs", "match_%s" % stamp, "replay.html"))]
    with open(BASE_WORLD, encoding="utf-8") as f:
        world = make_world(f.read(), args.yellow, args.blue, referee_args)
    path = os.path.join(ROOT, "worlds", ".match_%d.wbt" % os.getpid())  # next to the protos it uses
    with open(path, "w", encoding="utf-8") as f:
        f.write(world)
    print("yellow: %s   blue: %s   %g s per half" % (args.yellow, args.blue, args.half), flush=True)
    started = time.monotonic()
    try:
        status = subprocess.call(webots_command(webots, path, args.fast),
                                 stdout=subprocess.DEVNULL if args.fast else None, stderr=subprocess.STDOUT)
    finally:
        os.remove(path)
    wall = time.monotonic() - started
    if not os.path.isfile(log):
        sys.exit("no referee log: did the match start? (Webots exit status %s)" % status)
    lines, score, sim_end = summary(log)
    print("\n".join(lines))
    if score is None:
        print("match not finished; log in %s" % os.path.relpath(log, ROOT))
        return 1
    print("final score: yellow %d - %d blue   (log: %s)" % (score["yellow"], score["blue"], os.path.relpath(log, ROOT)))
    # Wall time includes starting Webots (a few seconds): the factor is a little pessimistic.
    print(speed_text(sim_end, wall))
    if args.record:
        print("replay: logs/match_%s/replay.html (open it through a web server, e.g. python3 -m http.server)" % stamp)
    return 0


if __name__ == "__main__":
    sys.exit(main())
