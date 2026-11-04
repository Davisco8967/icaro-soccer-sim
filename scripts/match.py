#!/usr/bin/env python3
"""Plays a 2 v 2 match from the command line (docs/ROADMAP.md fase 8).

  python3 scripts/match.py --yellow esempio_attaccante --blue esempio_attaccante
  python3 scripts/match.py --yellow mio_sketch --blue esempio_attaccante --half 120 --fast --record

Builds a temporary copy of worlds/match_2v2.wbt with the chosen sketch for each team (the
controller of its two robots), starts Webots, and at the end prints the events and the score
from the referee log. --fast: no graphics, as fast as possible; otherwise Webots opens and
plays in real time. Run `make build` first: every sketch needs its controller.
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


def find_webots(explicit=None):
    if explicit:
        return explicit
    home = os.environ.get("WEBOTS_HOME")
    candidates = []
    if home:
        candidates += [os.path.join(home, "Contents", "MacOS", "webots"), os.path.join(home, "webots")]
    candidates += ["/Applications/Webots.app/Contents/MacOS/webots", "/usr/local/webots/webots"]
    for c in candidates:
        if os.path.isfile(c):
            return c
    return shutil.which("webots")


def webots_command(webots, world, fast):
    cmd = [webots]
    if fast:
        cmd += ["--batch", "--mode=fast", "--no-rendering", "--stdout", "--stderr", "--minimize"]
        # Linux without a display (CI, cloud): Webots still needs an X server.
        if sys.platform.startswith("linux") and not os.environ.get("DISPLAY") and shutil.which("xvfb-run"):
            cmd = ["xvfb-run", "-a"] + cmd
    else:
        cmd += ["--mode=realtime"]
    return cmd + [world]


def summary(log_path):
    """Lines to print from the referee log (JSON lines), and the final score."""
    lines, score = [], None
    with open(log_path) as f:
        for raw in f:
            e = json.loads(raw)
            if e["event"] in ("goal", "out_of_bounds", "pushed_out", "damaged", "multiple_defense", "pushing",
                              "lack_of_progress", "ball_out", "half_time"):
                details = {k: v for k, v in e.items() if k not in ("t", "half", "event")}
                lines.append("%7.1f s  %-17s %s" % (e["t"], e["event"], json.dumps(details)))
            if e["event"] == "match_end":
                score = e["score"]
    return lines, score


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
    referee_args = ["--half", "%g" % args.half, "--log", log, "--quit-at-end"]
    if args.record:
        referee_args += ["--record", os.path.join(ROOT, "logs", "match_%s" % stamp, "replay.html")]
    with open(BASE_WORLD) as f:
        world = make_world(f.read(), args.yellow, args.blue, referee_args)
    path = os.path.join(ROOT, "worlds", ".match_%d.wbt" % os.getpid())  # next to the protos it uses
    with open(path, "w") as f:
        f.write(world)
    print("yellow: %s   blue: %s   %g s per half" % (args.yellow, args.blue, args.half), flush=True)
    try:
        status = subprocess.call(webots_command(webots, path, args.fast),
                                 stdout=subprocess.DEVNULL if args.fast else None, stderr=subprocess.STDOUT)
    finally:
        os.remove(path)
    if not os.path.isfile(log):
        sys.exit("no referee log: did the match start? (Webots exit status %s)" % status)
    lines, score = summary(log)
    print("\n".join(lines))
    if score is None:
        print("match not finished; log in %s" % os.path.relpath(log, ROOT))
        return 1
    print("final score: yellow %d - %d blue   (log: %s)" % (score["yellow"], score["blue"], os.path.relpath(log, ROOT)))
    if args.record:
        print("replay: logs/match_%s/replay.html (open it through a web server, e.g. python3 -m http.server)" % stamp)
    return 0


if __name__ == "__main__":
    sys.exit(main())
