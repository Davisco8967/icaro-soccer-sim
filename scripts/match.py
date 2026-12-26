#!/usr/bin/env python3
"""Plays a 2 v 2 match from the command line (docs/ROADMAP.md fase 8); the app
(app/icaro_app.py) plays through play() too.

  python3 scripts/match.py --yellow esempio_attaccante --blue esempio_attaccante
  python3 scripts/match.py --yellow mio_sketch --blue esempio_attaccante --half 120 --fast --record
  python3 scripts/match.py --yellow esempio_camera --yellow-camera icaro_base --light scarsa --flicker 0.1 --audience
  python3 scripts/match.py --yellow esempio_attaccante --yellow2 esempio_portiere --blue esempio_squadra

Builds a temporary copy of worlds/match_2v2.wbt with the chosen sketch (and robot
configuration, robots/*.json) for each robot, starts Webots, and at the end prints the
events and the score from the referee log, and how fast it ran compared with real time
(SPEC §7). --fast: no graphics, as fast as possible; otherwise Webots opens and plays in
real time. Everything about one match goes to logs/match_<date>/: info.json (teams and
settings), events.jsonl (referee log), replay.html (--record), telemetry_*.csv
(--telemetry). Run `make build` first: every sketch needs its controller.
--yellow-camera / --blue-camera SCRIPT: the robots of that team get the omni camera
(omniCamera TRUE) running openmv/SCRIPT/main.py (docs/SPEC.md §4.5).
Robot 2 of a team (docs/ROADMAP.md fase 16, robotNumber() 2: the one the referee puts in
front of its own area) plays as robot 1 unless --yellow2 / --blue2 (sketch),
--yellow2-robot / --blue2-robot (configuration) or --yellow2-camera / --blue2-camera (script,
"none" for no camera) say otherwise. --light, --flicker,
--audience: the hall around the field (RCJHall, RCJAudience, SPEC §4.6); the omni camera
reads the flicker from the world file, so it is written into the world that Webots opens.
--rules FILE.json (fase 32): the referee settings, {"preset": "allenamento", "lop_time": 15}
(controllers/referee/rcj_rules.py SETTINGS, PRESETS); copied to rules.json in the match folder.
--seed N (docs/ROADMAP.md fase 17): the noise seeds of the robots become 10 N + 1 .. 10 N + 4
(yellow 1, yellow 2, blue 1, blue 2); without it they stay those of the world (1 .. 4, as
--seed 0). Same seed, same match; another seed, other sensor noise and so another match.
The referee also writes poses.csv in the match folder: ball and robots 10 times a second
(scripts/stats.py reads it). Two matches started in the same second get two folders
(logs/match_<date>_2/ for the second).
Python 3 standard library only.
"""

import argparse
import datetime
import glob
import itertools
import json
import os
import re
import shutil
import subprocess
import sys
import time

sys.path.insert(1, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "controllers",
                                "referee"))
import rcj_rules  # noqa: E402  (pure Python: the referee settings)
import files  # noqa: E402
import openmv_scripts  # noqa: E402
import robots as robot_configs  # noqa: E402
import webots_prefs  # noqa: E402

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
                "lack_of_progress", "robot_return", "ball_out", "half_time", "team_damaged", "unstuck", "paused", "resumed",
                "try_end")
# The human referee (the app) writes its commands here, in the match folder; the referee
# reads them (controllers/referee/referee.py --control).
CONTROL_FILE = "control.json"
# The referee rewrites this in the match folder ten times a second (real time) for the app's
# 2D view (controllers/referee/referee.py --live, docs/ROADMAP.md fase 19).
LIVE_FILE = "live.json"
# Shots of the 3D view (fase 22): name -> fields of the Viewpoint. "tribuna" is the Viewpoint of
# the world (from behind the long side, looking down 42 degrees); "alto" looks straight down
# with +X (the blue goal) to the right, as the 2D field of the app; "palla" starts closer,
# behind the long side, and follows the ball (Webots "Tracking Shot": the camera keeps its
# offset from the ball and its direction).
VIEWS = {
    "tribuna": {},
    "alto": {"position": "0 0 4.8", "orientation": "-0.57735 0.57735 0.57735 2.0944"},
    "palla": {"position": "0 -1.6 1.21", "orientation": "-0.2999 0.2999 0.9056 1.6698",
              "follow": '"ball"', "followType": '"Tracking Shot"', "followSmoothness": "0"},
}
# The 3D view inside the app (fase 27a): Webots streams the scene (--stream, W3D: the scene
# and its changes over a WebSocket, drawn by the browser with Webots' web client) on the
# first free port from this one, and says which on stdout.
STREAM_PORT = 1234
STREAM_LINE = re.compile(r"Streaming server listening on port (\d+)")


def write_json(path, data, attempts=20):
    """Writes a JSON file at once (temporary file, then replace), for whoever reads it while
    it changes. On Windows the replace fails while a reader has the file open: try again."""
    files.write_whole(path, json.dumps(data, indent=1), attempts)


def read_live(folder):
    """The last live.json of a match folder (the referee replaces it whole), or None."""
    try:
        with open(os.path.join(folder, LIVE_FILE), encoding="utf-8") as f:
            data = files.load_json(f)
    except (OSError, ValueError):
        return None  # not there yet, or (Windows) being replaced
    return data if isinstance(data, dict) else None


REFEREE_COMMANDS = ("pause", "resume", "neutral_kickoff", "damaged")


def referee_command(folder, do, robot=None):
    """Adds a command of the human referee to control.json in a match folder (the referee
    reads it during the match: controllers/referee/referee.py --control) and returns it."""
    if do not in REFEREE_COMMANDS:
        raise ValueError("unknown referee command %r" % do)
    if do == "damaged" and robot not in ROBOT_NAMES:
        raise ValueError("unknown robot %r" % robot)
    path = os.path.join(folder, CONTROL_FILE)
    try:
        with open(path, encoding="utf-8") as f:
            commands = files.load_json(f).get("commands", [])
    except (OSError, ValueError, AttributeError):
        commands = []
    commands = commands if isinstance(commands, list) else []
    command = {"id": max([c.get("id", 0) for c in commands if isinstance(c, dict)] + [0]) + 1, "do": do}
    if do == "damaged":
        command["robot"] = robot
    write_json(path, {"commands": commands + [command]})
    return command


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


def set_view(world, view):
    """World text with the Viewpoint of the shot `view` (a key of VIEWS): its fields replace
    the ones the world has. ValueError for an unknown shot or a world without a Viewpoint."""
    if view not in VIEWS:
        raise ValueError("unknown view %r: one of %s" % (view, ", ".join(VIEWS)))
    if not VIEWS[view]:
        return world
    m = re.search(r"^Viewpoint \{\n(.*?)^\}\n", world, re.S | re.M)
    if not m:
        raise ValueError("no Viewpoint in the world")
    kept = [line for line in m.group(1).split("\n") if line.strip() and line.split()[0] not in VIEWS[view]]
    body = kept + ["  %s %s" % (name, value) for name, value in VIEWS[view].items()]
    return world[:m.start(1)] + "\n".join(body) + "\n" + world[m.end(1):]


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


def per_robot(value):
    """(robot 1, robot 2) of a team setting: one value for both robots, or a pair."""
    if isinstance(value, (list, tuple)):
        if len(value) != 2:
            raise ValueError("a team setting is one value or one per robot: %r" % (value,))
        return tuple(value)
    return value, value


def team_text(value):
    """A team setting in one string: the value, or "robot 1 / robot 2" if they differ ("-" for
    none)."""
    first, second = per_robot(value)
    return first if first == second else "%s / %s" % (first or "-", second or "-")


def set_cameras(world, cameras, fields):
    """World text with the omni camera on the robots of each team of `cameras` ({"yellow":
    script name or None, or one per robot, ...}), running that OpenMV script."""
    for team, scripts in (cameras or {}).items():
        for robot, script in zip(TEAMS[team], per_robot(scripts)):
            if script:
                world = robot_configs.set_fields(world, {"omniCamera": True, "omniScript": script}, fields, robot)
    return world


def make_world(base, yellow, blue, referee_args):
    """World text with the sketches of the teams (one for both robots, or one per robot)."""
    world = base
    for team, sketches in (("yellow", yellow), ("blue", blue)):
        for robot, sketch in zip(TEAMS[team], per_robot(sketches)):
            world = set_controller(world, robot, sketch)
    return set_referee_args(world, referee_args)


def webots_candidates(env, root=ROOT):
    """Where Webots R2027a may be: first the Webots of the single package (webots/ next to
    the project, scripts/package.py), then WEBOTS_HOME, then the default install folders of
    macOS, Linux and Windows (for all users or only for the current one)."""
    homes = [os.path.join(root, "webots", "Webots.app"), os.path.join(root, "webots")]
    homes += [env["WEBOTS_HOME"]] if env.get("WEBOTS_HOME") else []
    homes += ["/Applications/Webots.app", "/usr/local/webots"]
    if env.get("ProgramFiles"):
        homes.append(os.path.join(env["ProgramFiles"], "Webots"))
    if env.get("LOCALAPPDATA"):
        homes.append(os.path.join(env["LOCALAPPDATA"], "Programs", "Webots"))
    candidates = []
    for home in homes:
        candidates += [os.path.join(home, "Contents", "MacOS", "webots"),            # macOS
                       os.path.join(home, "msys64", "ucrt64", "bin", "webots.exe"),  # Windows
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


# macOS 15.8, 26.7 and later: Webots R2027a finds every port busy and quits, unless started
# with this library (the reason is in its source).
MAC_CONNECT_FIX_SOURCE = os.path.join("tools", "macos", "connect_fix.c")
MAC_CONNECT_FIX = os.path.join("build", "macos", "libicaro_connect_fix.dylib")
MAC_CLT = "/Library/Developer/CommandLineTools"


def mac_connect_fix(root=ROOT, run=subprocess.run):
    """Path of the connect fix for Webots on macOS, built with the compiler of the Command Line
    Tools the first time and when its source changes; None if it cannot be built."""
    source = os.path.join(root, MAC_CONNECT_FIX_SOURCE)
    library = os.path.join(root, MAC_CONNECT_FIX)
    try:
        if os.path.getmtime(library) >= os.path.getmtime(source):
            return library
    except OSError:
        pass
    os.makedirs(os.path.dirname(library), exist_ok=True)
    # Into another file first: two matches at once (a series) may build it together.
    part = "%s.%d" % (library, os.getpid())
    # As in the Makefile: the linker of an Xcode older than the Command Line Tools fails with
    # "tapi error: unknown architecture", so the compiler of the Command Line Tools is used.
    env = dict(os.environ)
    if os.path.exists(os.path.join(MAC_CLT, "usr", "bin", "ld")):
        env.setdefault("DEVELOPER_DIR", MAC_CLT)
    try:
        res = run(["cc", "-dynamiclib", "-arch", "arm64", "-arch", "x86_64", "-o", part, source],
                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env)
    except OSError:
        res = None
    if res is None or res.returncode != 0 or not os.path.isfile(part):
        if os.path.exists(part):
            os.remove(part)
        print("ICARO Sim: non riesco a compilare %s (servono i Command Line Tools): su macOS 15.8 "
              "e successivi Webots potrebbe non partire" % MAC_CONNECT_FIX_SOURCE, file=sys.stderr)
        return None
    os.replace(part, library)
    return library


def mac_prefix(platform=None, root=ROOT, run=subprocess.run):
    """What goes before Webots on macOS: /usr/bin/env with the connect fix in
    DYLD_INSERT_LIBRARIES. Through env it reaches Webots only (and what Webots starts); macOS
    would remove it from a protected program such as a shell. Elsewhere nothing."""
    if (platform or sys.platform) != "darwin":
        return []
    library = mac_connect_fix(root, run)
    return ["/usr/bin/env", "DYLD_INSERT_LIBRARIES=" + library] if library else []


def webots_command(webots, world, fast, field_only=False, platform=None, stream=False):
    """Command line of Webots for `world`. The controllers' prints always come out on the
    standard output (the app shows them); --fast: no window, as fast as possible. With a
    window (fase 19) Webots opens on the world without blocking dialogs (--batch), and the
    first time the preferences that show the welcome dialog, the guided tour and the update
    check are set (scripts/webots_prefs.py: also Webots opened by hand starts clean);
    field_only: only the 3D view, full screen (Esc leaves it). On macOS through mac_prefix(), and
    minimized only with the window saved as maximized (webots_prefs.py: otherwise Webots on macOS
    never loads the world). stream (fase 27a): in real time with the window minimized (without
    a display on Linux, as --fast) and the scene streamed for the 3D view of the app
    (stream_port() finds the port in the output); field_only does not apply."""
    cmd = mac_prefix(platform) + [webots]
    if fast:
        webots_prefs.prepare(webots, minimized=True)
        cmd = headless_prefix() + cmd + ["--batch", "--mode=fast", "--no-rendering", "--minimize"]
    elif stream:
        webots_prefs.prepare(webots, minimized=True)
        cmd = headless_prefix() + cmd + ["--batch", "--mode=realtime", "--no-rendering", "--minimize",
                                         "--stream=w3d", "--port=%d" % STREAM_PORT]
    else:
        webots_prefs.prepare(webots)
        cmd += ["--batch", "--mode=realtime"] + (["--fullscreen"] if field_only else [])
    return cmd + ["--stdout", "--stderr", world]


def stream_port(line):
    """The port of the 3D stream if `line` (Webots output) announces it, else None."""
    m = STREAM_LINE.search(line)
    return int(m.group(1)) if m else None


# What Webots (or the HAL's watchdog) prints when a program ends by itself.
CONTROLLER_END = re.compile(r"'([^']+)' controller (crashed|exited with status: (-?\d+))")


def controller_end(line):
    """(controller, why) if `line` of the Webots output says that a program ended with an error
    during the simulation, else None. Status 3 of a sketch: the HAL's watchdog (a sketch stuck in
    an endless loop, hal_webots.cpp)."""
    m = CONTROLLER_END.search(line)
    if not m or m.group(3) == "0":
        return None
    if m.group(2) == "crashed":
        return m.group(1), "il programma si è interrotto (crash): puntatori e indici fuori dagli array"
    if m.group(3) == "3":
        return m.group(1), "lo sketch si è bloccato in un ciclo senza fine"
    return m.group(1), "il programma è uscito da solo (stato %s)" % m.group(3)


def read_events(log_path):
    """Events of a referee log (JSON lines); a half-written last line is skipped."""
    events = []
    if not os.path.isfile(log_path):
        return events
    try:
        with open(log_path, encoding="utf-8", errors="replace") as f:
            for raw in f:
                try:
                    event = files.parse_json(raw)
                except ValueError:
                    continue
                if isinstance(event, dict):
                    events.append(event)
    except OSError:  # gone or unreadable: what was read so far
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


def reserve_stamp(root=ROOT, now=None, prefix="match_"):
    """A new stamp whose folder logs/<prefix><stamp>/ did not exist, with the folder created:
    the first to create it gets it, so matches started in the same second (a series, two apps)
    get <date>_2, <date>_3..."""
    base = new_stamp(now)
    for n in itertools.count(1):
        stamp = base if n == 1 else "%s_%d" % (base, n)
        try:
            os.makedirs(os.path.join(root, "logs", prefix + stamp))
            return stamp
        except FileExistsError:
            continue


def set_seed(world, seed, fields):
    """World text with the noise seeds of the four robots set from `seed` (10 seed + 1 .. 4)."""
    robots = [r for team in TEAMS.values() for r in team]
    for k, robot in enumerate(robots, 1):
        world = robot_configs.set_fields(world, {"noiseSeed": 10 * int(seed) + k}, fields, robot)
    return world


RULES_FILE = "rules.json"
DRILL_FILE = "drill.json"


def load_rules(path):
    """Referee settings of a rules file (JSON), checked: RuntimeError if wrong."""
    try:
        with open(path, encoding="utf-8") as f:
            rules = files.load_json(f)
        if not isinstance(rules, dict):
            raise ValueError("deve essere un oggetto JSON")
        rcj_rules.resolve(rules)
    except (OSError, ValueError) as e:
        raise RuntimeError("regole dell'arbitro %s: %s" % (path, e))
    return rules


def write_rules(path, rules):
    """The rules file of a match, after checking it (ValueError if wrong)."""
    rcj_rules.resolve(rules)
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(rules, f, indent=1, sort_keys=True)


def prepare_match(base, yellow, blue, half, folder, record=False, telemetry=False, robots=None, fields=None,
                  cameras=None, hall=None, seed=None, rules=None, drill=None):
    """Text of the match world: sketches, robot configurations ({"yellow": {field: value},
    "blue": ...}), telemetry on every robot, referee log, poses and replay in `folder`, camera
    scripts ({"yellow": "icaro_base"}), hall ({"light", "flicker", "audience"}) and noise seed
    (None: those of the world). Each team setting is one value for both robots or a pair
    (robot 1, robot 2). rules: referee settings ({"preset": ..., setting: value}, see
    rcj_rules.resolve), written to rules.json in `folder`; --half wins over them. drill: a
    situation to train on instead of a match (scripts/scenarios.py), written to drill.json."""
    referee_args = ["--half", "%g" % half, "--log", world_path(os.path.join(folder, "events.jsonl")),
                    "--poses", world_path(os.path.join(folder, "poses.csv")),
                    "--control", world_path(os.path.join(folder, CONTROL_FILE)),
                    "--live", world_path(os.path.join(folder, LIVE_FILE)), "--quit-at-end"]
    if seed is not None:
        referee_args += ["--seed", "%d" % int(seed)]  # coin toss of the first kick-off
    if record:
        referee_args += ["--record", world_path(os.path.join(folder, "replay.html"))]
    if rules:
        write_rules(os.path.join(folder, RULES_FILE), rules)
        referee_args += ["--rules", world_path(os.path.join(folder, RULES_FILE))]
    if drill:
        write_json(os.path.join(folder, DRILL_FILE), drill)
        referee_args += ["--drill", world_path(os.path.join(folder, DRILL_FILE))]
    world = make_world(base, yellow, blue, referee_args)
    fields = fields or robot_configs.proto_fields()
    for team, configs in (robots or {}).items():
        for robot, config in zip(TEAMS[team], per_robot(configs)):
            if config:
                world = robot_configs.set_fields(world, config, fields, robot)
    world = set_cameras(world, cameras, fields)
    if telemetry:
        world = robot_configs.set_fields(world, {"telemetry": True}, fields)
    if hall:
        world = set_hall(world, hall.get("light"), hall.get("flicker"), hall.get("audience", False))
    if seed is not None:
        world = set_seed(world, seed, fields)
    return world


_WORLD_NUMBERS = itertools.count(1)


def temporary_world(text, kind, root=ROOT):
    """Writes `text` to worlds/.<kind>_<pid>_<n>.wbt (next to the protos it uses; n: one per
    world of this process, for matches played at the same time); returns the path."""
    path = os.path.join(root, "worlds", ".%s_%d_%d.wbt" % (kind, os.getpid(), next(_WORLD_NUMBERS)))
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


def remove_world(path):
    """Removes a temporary world and the file Webots leaves beside it (its window layout)."""
    folder, name = os.path.split(path)
    files.remove(path)
    files.remove(os.path.join(folder, ".%s.wbproj" % os.path.splitext(name)[0]))


# The names temporary_world() gives, and Webots' file beside each.
TEMPORARY_WORLD = re.compile(r"^\.\.?[a-z]+_\d+_\d+\.(wbt|wbproj)$")
TEMPORARY_WORLD_S = 24 * 3600


def sweep_worlds(root=ROOT, older=TEMPORARY_WORLD_S):
    """Removes the temporary worlds that a program killed in the middle left in worlds/:
    those not touched for `older` seconds. Returns how many files."""
    folder, removed = os.path.join(root, "worlds"), 0
    for name in os.listdir(folder) if os.path.isdir(folder) else ():
        path = os.path.join(folder, name)
        try:
            if TEMPORARY_WORLD.match(name) and time.time() - os.path.getmtime(path) > older:
                os.remove(path)
                removed += 1
        except OSError:
            pass
    return removed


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
    files.write_whole(os.path.join(folder, "info.json"), json.dumps(info, indent=2) + "\n")


def _is_info(info):
    """Whether info.json holds a match: one broken file must not take the list of matches (and
    the whole app with it) down."""
    def score(s):
        return s is None or (isinstance(s, dict) and all(isinstance(s.get(t), int) for t in ("yellow", "blue")))
    return (isinstance(info, dict) and isinstance(info.get("stamp"), str) and score(info.get("score")) and
            all(isinstance(info.get(t), dict) and isinstance(info[t].get("sketch"), str) for t in ("yellow", "blue")))


def read_info(folder):
    """info.json of a match folder, or None (not there, cut in half, not a match)."""
    try:
        with open(os.path.join(folder, "info.json"), encoding="utf-8") as f:
            info = files.load_json(f)
    except (OSError, ValueError):
        return None
    if not _is_info(info):
        return None
    if info.get("state") == "running" and abandoned(folder):
        info["state"] = "stopped"
    return info


ABANDONED_S = 300


def abandoned(folder, now=None):
    """Whether what is "running" in `folder` was cut (the computer or the app went off): no file
    of it, nor of the matches inside, has changed for ABANDONED_S."""
    newest = 0.0
    for base, dirs, names in os.walk(folder):
        for name in names:
            try:
                newest = max(newest, os.path.getmtime(os.path.join(base, name)))
            except OSError:
                pass
    return (time.time() if now is None else now) - newest > ABANDONED_S


def list_matches(root=ROOT, limit=50):
    """Info of the matches in logs/match_*/, newest first, with the score of each: at most `limit`
    matches and `limit` runs of the Palestra ("drill"), so that many of these never hide the matches."""
    matches, left = [], {True: limit, False: limit}
    for folder in sorted(glob.glob(os.path.join(root, "logs", "match_*")), reverse=True)[:20 * limit]:
        info = read_info(folder) if os.path.isdir(folder) else None
        if info is None:
            continue
        drill = bool(info.get("drill"))
        if not left[drill]:
            continue
        left[drill] -= 1
        info["id"] = os.path.basename(folder)
        info["files"] = sorted(n for n in os.listdir(folder) if n != "info.json")
        matches.append(info)
        if not any(left.values()):
            break
    return matches


def play(yellow, blue, half=600, fast=False, record=False, telemetry=False, robots=None, robot_names=None,
         webots=None, on_start=None, on_line=None, root=ROOT, base_world=None, stamp=None, cameras=None, hall=None,
         labels=None, seed=None, folder=None, field_only=False, view="tribuna", stream=False, rules=None, drill=None,
         env=None):
    """Plays one match and returns its info (also in logs/match_<stamp>/info.json): teams,
    settings, final score (None if the match did not end), events, Webots exit status.
    stamp: one from reserve_stamp() (default: a new one); folder: the match folder instead of
    logs/match_<stamp>/ (a series puts its matches in its own folder); seed: see set_seed().
    on_start(proc) gets the Webots process (to stop it), on_line(text) every output line.
    cameras: {"yellow": OpenMV script or None, "blue": ...}; hall: see prepare_match().
    Sketches, robots, robot_names and cameras: per team one value for both robots or a pair
    (robot 1, robot 2). A team's sketch EXTERN: its robots wait for programs (the caller
    starts them when on_line gets "ipc://<port>/<robot name>"); labels: {"yellow": what the
    info calls it}; field_only: with a window, only the 3D view in full screen; view: the shot
    of the 3D view (VIEWS); stream: no Webots window, the 3D view streamed for the app (fase
    27a: webots_command(); on_line gets the line with the port, see stream_port()); rules: referee settings (prepare_match);
    drill: tries of a situation instead of a match (scenarios.run; info["drill"] keeps it); env: variables
    added to the environment of Webots and of its programs (scripts/tune.py)."""
    try:  # a referee that refuses its settings leaves Webots open with nobody to end the match
        rcj_rules.resolve(dict(rules or {}, half_length=half))
    except ValueError as e:
        raise RuntimeError("regole dell'arbitro: %s" % e)
    webots = find_webots(webots)
    if not webots:
        raise RuntimeError("Webots not found: install Webots R2027a or pass --webots")
    sketches = {"yellow": per_robot(yellow), "blue": per_robot(blue)}
    for sketch in set(sketches["yellow"] + sketches["blue"]):
        if sketch != EXTERN and not os.path.isfile(os.path.join(root, "controllers", sketch, "Makefile")):
            raise RuntimeError("no controller for sketch '%s' (controllers/%s): make build" % (sketch, sketch))
        # Webots would play on with that robot still, and only a line in its console.
        program = os.path.join(root, "controllers", sketch, sketch + (".exe" if os.name == "nt" else ""))
        if sketch != EXTERN and not os.path.isfile(program):
            raise RuntimeError("sketch '%s' is not compiled: make build" % sketch)
    cameras = {team: per_robot(scripts) for team, scripts in (cameras or {}).items() if any(per_robot(scripts))}
    for script in {s for pair in cameras.values() for s in pair if s}:
        try:
            openmv_scripts.check_script(script, root)
        except robot_configs.UserError as e:
            raise RuntimeError(str(e))
    if folder is None:
        stamp = stamp or reserve_stamp(root)
        folder = match_folder(stamp, root)
    else:
        stamp = stamp or new_stamp()
    os.makedirs(folder, exist_ok=True)
    with open(base_world or BASE_WORLD, encoding="utf-8") as f:
        world = prepare_match(f.read(), yellow, blue, half, folder, record, telemetry, robots,
                              cameras=cameras, hall=hall, seed=seed, rules=rules, drill=drill)
    if not fast:
        world = set_view(world, view)
    names = robot_names or {}
    stream = stream and not fast
    info = {"stamp": stamp, "half": half, "fast": fast, "stream": stream, "record": record, "telemetry": telemetry, "seed": seed,
            "rules": rules or {},
            "hall": {k: v for k, v in (hall or {}).items() if v is not None and v is not False},
            "state": "running", "score": None}
    if drill:
        info["drill"] = {k: drill[k] for k in ("nome", "prove", "seme")}
    for team in TEAMS:
        label = (labels or {}).get(team)
        pairs = {"sketch": (label, label) if label else sketches[team],
                 "robot": per_robot(names.get(team, robot_configs.STANDARD)),
                 "camera": cameras.get(team, (None, None))}
        # The team in one line (as before robot 2 could differ), then each robot.
        info[team] = {key: team_text(pair) for key, pair in pairs.items()}
        info[team]["robots"] = [{key: pair[i] for key, pair in pairs.items()} for i in range(2)]
    write_info(folder, info)
    path = temporary_world(world, "match", root)
    since, started = time.time(), time.monotonic()
    proc = None
    problems = []
    try:
        # Own process group (macOS, Linux; ignored on Windows): run_trial.stop() ends it all.
        cmd = webots_command(webots, path, fast, field_only, stream=stream)
        if EXTERN in sketches["yellow"] + sketches["blue"]:
            cmd[-1:-1] = ["--extern-urls"]
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True,
                                env=dict(os.environ, **env) if env else None)
        if on_start:
            on_start(proc)
        for raw in proc.stdout:
            line = raw.decode("utf-8", "replace").rstrip()
            if on_line:
                on_line(line)
            end = controller_end(line)
            if end and list(end) not in problems:
                problems.append(list(end))
                if end[0] == "referee":  # nobody would end the match
                    import run_trial  # see below
                    run_trial.stop(proc)
        status = proc.wait()
    finally:
        if proc is not None and proc.poll() is None:
            import run_trial  # same folder; imported here: run_trial imports this module
            run_trial.stop(proc)
        if proc is not None:
            proc.stdout.close()
        remove_world(path)
    events = read_events(os.path.join(folder, "events.jsonl"))
    ends = [e for e in events if e.get("event") == "match_end"]
    info.update(state="finished" if ends else "stopped", score=ends[-1]["score"] if ends else None,
                status=status, problems=problems, wall_s=round(time.monotonic() - started, 1),
                sim_s=events[-1].get("t", 0.0) if events else 0.0,
                telemetry_files=gather_telemetry(folder, since, root) if telemetry else [])
    write_info(folder, info)
    info["id"] = os.path.basename(folder)
    return info


def robot_settings(opt):
    """Sketches, configuration names and camera scripts of the command line, as pairs (robot 1,
    robot 2) per team: robot 2 as robot 1 unless given ("none": no camera)."""
    def pair(team, key):
        first, second = opt[team + key], opt[team + "2" + key]
        if second is None:
            return first, first
        return first, None if key == "_camera" and second == "none" else second

    return ({team: pair(team, "") for team in TEAMS}, {team: pair(team, "_robot") for team in TEAMS},
            {team: pair(team, "_camera") for team in TEAMS})


def parser():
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
    p.add_argument("--view", choices=list(VIEWS), default="tribuna",
                   help="shot of the 3D view: from the stand, from above, following the ball")
    p.add_argument("--field-only", action="store_true",
                   help="only the 3D view of the field, full screen (Esc leaves it); not with --fast")
    p.add_argument("--rules", metavar="FILE.json", default=None,
                   help='referee settings: {"preset": "ufficiale"|"allenamento"|"solo_gol", "<setting>": value}')
    p.add_argument("--stream", action="store_true",
                   help="no Webots window: stream the 3D view (shown by the app, Partita); not with --fast")
    p.add_argument("--seed", type=int, default=None,
                   help="noise seed: the robots get 10 N + 1 .. 4 (default: those of the world)")
    for team in TEAMS:
        p.add_argument("--%s2" % team, default=None, metavar="SKETCH",
                       help="sketch of robot 2 of the %s team (default: as robot 1)" % team)
        p.add_argument("--%s2-robot" % team, default=None, metavar="CONFIG",
                       help="robot configuration of robot 2 of the %s team (default: as robot 1)" % team)
        p.add_argument("--%s2-camera" % team, default=None, metavar="SCRIPT",
                       help="omni camera script of robot 2 of the %s team, 'none' for no camera "
                            "(default: as robot 1)" % team)
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    sketches, names, cameras = robot_settings(vars(args))
    fields = robot_configs.proto_fields()
    try:
        robots = {team: tuple(robot_configs.load_config(n, fields) for n in pair) for team, pair in names.items()}
        if args.flicker is not None:
            check_flicker(args.flicker)
        rules = load_rules(args.rules) if args.rules else None
    except (robot_configs.UserError, RuntimeError) as e:
        sys.exit(str(e))
    sweep_worlds()
    hall = {"light": args.light, "flicker": args.flicker, "audience": args.audience}
    print("yellow: %s   blue: %s   %g s per half" % (team_text(sketches["yellow"]), team_text(sketches["blue"]),
                                                    args.half), flush=True)
    for team, scripts in cameras.items():
        if any(scripts):
            print("%s: omni camera with openmv/%s" % (team, team_text(scripts)), flush=True)
    try:
        info = play(sketches["yellow"], sketches["blue"], args.half, args.fast, args.record, args.telemetry, robots,
                    names, args.webots, on_line=None if args.fast else print, cameras=cameras, hall=hall,
                    seed=args.seed, field_only=args.field_only, view=args.view, stream=args.stream, rules=rules)
    except (RuntimeError, robot_configs.UserError) as e:
        sys.exit(str(e))
    folder = os.path.join("logs", info["id"])
    lines, score, sim_end = summary(os.path.join(ROOT, folder, "events.jsonl"))
    print("\n".join(lines))
    for name, why in info["problems"]:
        print("ATTENZIONE %s: %s" % (name, why))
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
