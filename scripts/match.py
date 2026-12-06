#!/usr/bin/env python3
"""Plays a 2 v 2 match from the command line (docs/ROADMAP.md fase 8); the app
(app/icaro_app.py) plays through play() too.

  python3 scripts/match.py --yellow esempio_attaccante --blue esempio_attaccante
  python3 scripts/match.py --yellow mio_sketch --blue esempio_attaccante --half 120 --fast --record
  python3 scripts/match.py --yellow esempio_camera --yellow-camera icaro_base --light scarsa --flicker 0.1 --audience

Builds a temporary copy of worlds/match_2v2.wbt with the chosen sketch (and robot
configuration, robots/*.json) for each team, starts Webots, and at the end prints the
events and the score from the referee log, and how fast it ran compared with real time
(SPEC §7). --fast: no graphics, as fast as possible; otherwise Webots opens and plays in
real time. Everything about one match goes to logs/match_<date>/: info.json (teams and
settings), events.jsonl (referee log), replay.html (--record), telemetry_*.csv
(--telemetry). Run `make build` first: every sketch needs its controller.
--yellow-camera / --blue-camera SCRIPT: the robots of that team get the omni camera
(omniCamera TRUE) running openmv/SCRIPT/main.py (docs/SPEC.md §4.5). --light, --flicker,
--audience: the hall around the field (RCJHall, RCJAudience, SPEC §4.6); the omni camera
reads the flicker from the world file, so it is written into the world that Webots opens.
Python 3 standard library only.
"""

import argparse
import datetime
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import time

import openmv_scripts
import robots as robot_configs

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE_WORLD = os.path.join(ROOT, "worlds", "match_2v2.wbt")
HALL_PROTO = os.path.join(ROOT, "protos", "RCJHall.proto")
AUDIENCE_PROTO = 'EXTERNPROTO "../protos/RCJAudience.proto"'
TEAMS = {"yellow": ("Y1", "Y2"), "blue": ("B1", "B2")}
ROBOT_NAMES = {"Y1": "yellow 1", "Y2": "yellow 2", "B1": "blue 1", "B2": "blue 2"}  # name fields of match_2v2.wbt
# A team whose robots run programs the app loads on them (the editors' Upload, app/flash_app.py):
# controller "<extern>", and Webots says on stdout which robots wait for a program.
EXTERN = "<extern>"
# Events worth showing (the others are kick-offs, starts and stops).
SHOWN_EVENTS = ("goal", "out_of_bounds", "pushed_out", "damaged", "multiple_defense", "pushing",
                "lack_of_progress", "ball_out", "half_time")


def set_controller(world, robot_def, controller):
    """World text with the controller of `DEF robot_def IcaroRobot { ... }` replaced (of the
    first IcaroRobot if robot_def is None)."""
    node = "DEF %s IcaroRobot" % re.escape(robot_def) if robot_def else r"IcaroRobot"
    pattern = re.compile(r'(^%s \{.*?\n  controller ")[^"]*(")' % node, re.S | re.M)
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


def hall_fields(path=HALL_PROTO):
    """Fields of RCJHall (light with its choices, flicker, mainsHz), read from its PROTO."""
    return robot_configs.proto_fields(path)


def light_choices(fields=None):
    """Light presets of the hall ("normale" first), from the PROTO."""
    return next(f["choices"] for f in fields or hall_fields() if f["name"] == "light")


def check_flicker(flicker):
    """`flicker` as a float in 0..1; UserError otherwise."""
    if isinstance(flicker, bool) or not isinstance(flicker, (int, float)) or not 0 <= flicker <= 1:
        raise robot_configs.UserError("lo sfarfallio va da 0 (luce fissa) a 1: %r" % (flicker,))
    return float(flicker)


def add_audience(world):
    """World text with an RCJAudience node after its RCJHall, and the EXTERNPROTO line it
    needs; unchanged if the world already has an audience. ValueError without an RCJHall."""
    lines = world.split("\n")
    if any(robot_configs.node_start("RCJAudience").match(line) for line in lines):
        return world
    hall = robot_configs.node_start("RCJHall")
    try:
        first = next(i for i, line in enumerate(lines) if hall.match(line))
        end = lines.index("}", first)
        last_proto = max(i for i, line in enumerate(lines) if line.startswith("EXTERNPROTO "))
    except (StopIteration, ValueError):
        raise ValueError("the audience needs a world with an RCJHall node and EXTERNPROTO lines")
    lines[end + 1:end + 1] = ["RCJAudience {", "}"]
    if AUDIENCE_PROTO not in lines:
        lines.insert(last_proto + 1, AUDIENCE_PROTO)
    return "\n".join(lines)


def set_hall(world, light=None, flicker=None, audience=False, fields=None):
    """World text with the hall asked (docs/SPEC.md §4.6): `light` (a choice of RCJHall) and
    `flicker` (0..1) written into its RCJHall node, the audience added if `audience`. None
    leaves a value as the world has it. UserError for a value that does not fit."""
    values = {}
    if light is not None:
        values["light"] = light
    if flicker is not None:
        values["flicker"] = check_flicker(flicker)
    if values:
        world = robot_configs.set_fields(world, values, fields or hall_fields(), node="RCJHall")
    return add_audience(world) if audience else world


def set_cameras(world, cameras, fields):
    """World text with the omni camera on the robots of each team of `cameras` ({"yellow":
    script name or None, ...}), running that OpenMV script."""
    for team, script in (cameras or {}).items():
        if script:
            for robot in TEAMS[team]:
                world = robot_configs.set_fields(world, {"omniCamera": True, "omniScript": script}, fields, robot)
    return world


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
    """Command line of Webots for `world`. The controllers' prints always come out on the
    standard output (the app shows them); --fast: no window, as fast as possible."""
    cmd = [webots]
    if fast:
        cmd = headless_prefix() + cmd + ["--batch", "--mode=fast", "--no-rendering", "--minimize"]
    else:
        cmd += ["--mode=realtime"]
    return cmd + ["--stdout", "--stderr", world]


def read_events(log_path):
    """Events of a referee log (JSON lines); a half-written last line is skipped."""
    events = []
    if not os.path.isfile(log_path):
        return events
    with open(log_path, encoding="utf-8") as f:
        for raw in f:
            try:
                events.append(json.loads(raw))
            except ValueError:
                pass
    return events


def event_text(e):
    """One line for event `e`, as printed at the end of a match."""
    details = {k: v for k, v in e.items() if k not in ("t", "half", "event")}
    return "%7.1f s  %-17s %s" % (e["t"], e["event"], json.dumps(details))


def summary(log_path):
    """Lines to print from the referee log (JSON lines), the final score and the simulated
    time of the last event."""
    lines, score, last_t = [], None, 0.0
    for e in read_events(log_path):
        last_t = e.get("t", last_t)
        if e["event"] in SHOWN_EVENTS:
            lines.append(event_text(e))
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


def new_stamp(now=None):
    return (now or datetime.datetime.now()).strftime("%Y%m%d_%H%M%S")


def match_folder(stamp, root=ROOT):
    return os.path.join(root, "logs", "match_" + stamp)


def prepare_match(base, yellow, blue, half, folder, record=False, telemetry=False, robots=None, fields=None,
                  cameras=None, hall=None):
    """Text of the match world: sketches, robot configurations ({"yellow": {field: value},
    "blue": ...}), telemetry on every robot, referee log and replay in `folder`, camera
    scripts ({"yellow": "icaro_base"}) and hall ({"light", "flicker", "audience"})."""
    referee_args = ["--half", "%g" % half, "--log", world_path(os.path.join(folder, "events.jsonl")),
                    "--quit-at-end"]
    if record:
        referee_args += ["--record", world_path(os.path.join(folder, "replay.html"))]
    world = make_world(base, yellow, blue, referee_args)
    fields = fields or robot_configs.proto_fields()
    for team, config in (robots or {}).items():
        for robot in TEAMS[team]:
            if config:
                world = robot_configs.set_fields(world, config, fields, robot)
    world = set_cameras(world, cameras, fields)
    if telemetry:
        world = robot_configs.set_fields(world, {"telemetry": True}, fields)
    if hall:
        world = set_hall(world, hall.get("light"), hall.get("flicker"), hall.get("audience", False))
    return world


def temporary_world(text, kind, root=ROOT):
    """Writes `text` to worlds/.<kind>_<pid>.wbt (next to the protos it uses); returns the path."""
    path = os.path.join(root, "worlds", ".%s_%d.wbt" % (kind, os.getpid()))
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


def gather_telemetry(folder, since, root=ROOT):
    """Moves the telemetry CSVs written since `since` (time.time()) from logs/ to `folder`;
    returns their new names."""
    moved = []
    for path in sorted(glob.glob(os.path.join(root, "logs", "telemetry_*.csv"))):
        if os.path.getmtime(path) >= since - 1:
            shutil.move(path, os.path.join(folder, os.path.basename(path)))
            moved.append(os.path.basename(path))
    return moved


def write_info(folder, info):
    with open(os.path.join(folder, "info.json"), "w", encoding="utf-8") as f:
        json.dump(info, f, indent=2)
        f.write("\n")


def read_info(folder):
    try:
        with open(os.path.join(folder, "info.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def list_matches(root=ROOT, limit=50):
    """Info of the matches in logs/match_*/, newest first, with the score of each."""
    matches = []
    for folder in sorted(glob.glob(os.path.join(root, "logs", "match_*")), reverse=True):
        info = read_info(folder) if os.path.isdir(folder) else None
        if info is None:
            continue
        info["id"] = os.path.basename(folder)
        info["files"] = sorted(n for n in os.listdir(folder) if n != "info.json")
        matches.append(info)
        if len(matches) >= limit:
            break
    return matches


def play(yellow, blue, half=600, fast=False, record=False, telemetry=False, robots=None, robot_names=None,
         webots=None, on_start=None, on_line=None, root=ROOT, base_world=None, stamp=None, cameras=None, hall=None,
         labels=None):
    """Plays one match and returns its info (also in logs/match_<stamp>/info.json): teams,
    settings, final score (None if the match did not end), events, Webots exit status.
    on_start(proc) gets the Webots process (to stop it), on_line(text) every output line.
    cameras: {"yellow": OpenMV script or None, "blue": ...}; hall: see prepare_match().
    A team's sketch EXTERN: its robots wait for programs (the caller starts them when
    on_line gets "ipc://<port>/<robot name>"); labels: {"yellow": what the info calls it}."""
    webots = find_webots(webots)
    if not webots:
        raise RuntimeError("Webots not found: install Webots R2025a or pass --webots")
    for sketch in (yellow, blue):
        if sketch != EXTERN and not os.path.isfile(os.path.join(root, "controllers", sketch, "Makefile")):
            raise RuntimeError("no controller for sketch '%s' (controllers/%s): make build" % (sketch, sketch))
    cameras = {team: script for team, script in (cameras or {}).items() if script}
    for script in cameras.values():
        try:
            openmv_scripts.check_script(script, root)
        except robot_configs.UserError as e:
            raise RuntimeError(str(e))
    stamp = stamp or new_stamp()
    folder = match_folder(stamp, root)
    os.makedirs(folder, exist_ok=True)
    with open(base_world or BASE_WORLD, encoding="utf-8") as f:
        world = prepare_match(f.read(), yellow, blue, half, folder, record, telemetry, robots,
                              cameras=cameras, hall=hall)
    names = robot_names or {}
    info = {"stamp": stamp, "half": half, "fast": fast, "record": record, "telemetry": telemetry,
            "yellow": {"sketch": (labels or {}).get("yellow", yellow), "robot": names.get("yellow", robot_configs.STANDARD),
                       "camera": cameras.get("yellow")},
            "blue": {"sketch": (labels or {}).get("blue", blue), "robot": names.get("blue", robot_configs.STANDARD),
                     "camera": cameras.get("blue")},
            "hall": {k: v for k, v in (hall or {}).items() if v is not None and v is not False},
            "state": "running", "score": None}
    write_info(folder, info)
    path = temporary_world(world, "match", root)
    since, started = time.time(), time.monotonic()
    proc = None
    try:
        # Own process group (macOS, Linux; ignored on Windows): run_trial.stop() ends it all.
        cmd = webots_command(webots, path, fast)
        if EXTERN in (yellow, blue):
            cmd[-1:-1] = ["--extern-urls"]
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)
        if on_start:
            on_start(proc)
        for raw in proc.stdout:
            if on_line:
                on_line(raw.decode("utf-8", "replace").rstrip())
        status = proc.wait()
    finally:
        if proc is not None and proc.poll() is None:
            import run_trial  # same folder; imported here: run_trial imports this module
            run_trial.stop(proc)
        os.remove(path)
    events = read_events(os.path.join(folder, "events.jsonl"))
    ends = [e for e in events if e["event"] == "match_end"]
    info.update(state="finished" if ends else "stopped", score=ends[-1]["score"] if ends else None,
                status=status, wall_s=round(time.monotonic() - started, 1),
                sim_s=events[-1].get("t", 0.0) if events else 0.0,
                telemetry_files=gather_telemetry(folder, since, root) if telemetry else [])
    write_info(folder, info)
    info["id"] = os.path.basename(folder)
    return info


def main(argv=None):
    p = argparse.ArgumentParser(description="Play a 2 v 2 match in Webots.")
    p.add_argument("--yellow", default="esempio_attaccante", help="sketch of the yellow team")
    p.add_argument("--blue", default="esempio_attaccante", help="sketch of the blue team")
    p.add_argument("--yellow-robot", default=robot_configs.STANDARD, help="robot configuration (robots/*.json)")
    p.add_argument("--blue-robot", default=robot_configs.STANDARD, help="robot configuration (robots/*.json)")
    p.add_argument("--half", type=float, default=600, help="seconds per half")
    p.add_argument("--fast", action="store_true", help="no graphics, as fast as possible")
    p.add_argument("--record", action="store_true", help="also save a replay (HTML) in logs/")
    p.add_argument("--telemetry", action="store_true", help="CSV of every robot in logs/match_<date>/")
    p.add_argument("--yellow-camera", metavar="SCRIPT", default=None,
                   help="omni camera on the yellow robots, running openmv/SCRIPT/main.py")
    p.add_argument("--blue-camera", metavar="SCRIPT", default=None,
                   help="omni camera on the blue robots, running openmv/SCRIPT/main.py")
    p.add_argument("--light", choices=light_choices(), default=None, help="lights of the hall (RCJHall)")
    p.add_argument("--flicker", type=float, default=None,
                   help="ripple of the lights, 0 steady .. 1 (only the omni camera sees it)")
    p.add_argument("--audience", action="store_true", help="people around the field (RCJAudience)")
    p.add_argument("--webots", default=None, help="path of the webots executable")
    args = p.parse_args(argv)

    fields = robot_configs.proto_fields()
    try:
        robots = {"yellow": robot_configs.load_config(args.yellow_robot, fields),
                  "blue": robot_configs.load_config(args.blue_robot, fields)}
        if args.flicker is not None:
            check_flicker(args.flicker)
    except robot_configs.UserError as e:
        sys.exit(str(e))
    cameras = {"yellow": args.yellow_camera, "blue": args.blue_camera}
    hall = {"light": args.light, "flicker": args.flicker, "audience": args.audience}
    print("yellow: %s   blue: %s   %g s per half" % (args.yellow, args.blue, args.half), flush=True)
    for team, script in cameras.items():
        if script:
            print("%s: omni camera with openmv/%s" % (team, script), flush=True)
    try:
        info = play(args.yellow, args.blue, args.half, args.fast, args.record, args.telemetry, robots,
                    {"yellow": args.yellow_robot, "blue": args.blue_robot}, args.webots,
                    on_line=None if args.fast else print, cameras=cameras, hall=hall)
    except (RuntimeError, robot_configs.UserError) as e:
        sys.exit(str(e))
    folder = os.path.join("logs", info["id"])
    lines, score, sim_end = summary(os.path.join(ROOT, folder, "events.jsonl"))
    print("\n".join(lines))
    if score is None:
        print("match not finished; log in %s" % folder)
        return 1
    print("final score: yellow %d - %d blue   (log: %s)" % (score["yellow"], score["blue"], folder))
    # Wall time includes starting Webots (a few seconds): the factor is a little pessimistic.
    print(speed_text(sim_end, info["wall_s"]))
    if args.record:
        print("replay: %s/replay.html (open it from the app, or through a web server)" % folder)
    return 0


if __name__ == "__main__":
    sys.exit(main())
