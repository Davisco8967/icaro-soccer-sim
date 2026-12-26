"""Automatic referee for 2 v 2 matches (docs/SPEC.md §6). Webots supervisor, Python 3
standard library only. The rules live in rcj_rules.py (unit tested); this file reads the
positions, carries out the actions, sends the start/stop signal to the robots (radio, like
the official Communication Module), shows score and time, and writes the event log as JSON
lines.

controllerArgs (all optional):
  --yellow Y1,Y2 --blue B1,B2   DEF names of the robots of each team
  --ball BALL                   DEF name of the ball
  --rules PATH.json             referee settings (arbitro personalizzabile): {"preset": "ufficiale" |
                                "allenamento" | "solo_gol", "<setting>": value, ...}, settings as
                                rcj_rules.SETTINGS; the options below win over the file
  --half 600                    seconds per half          [knob]
  --lop-time 10                 lack of progress seconds  [knob]
  --penalty 60                  seconds out of play
  --log PATH                    JSON lines log (default ../../logs/match_<date>.jsonl)
  --quit-at-end                 quit Webots when the match ends (tests, scripts/match.py)
  --record PATH.html            record a replay (Webots HTML animation) of the whole match
  --poses PATH.csv              ball and robots every POSES_PERIOD s (docs/ROADMAP.md fase 17):
                                t, half, phase, ball_x, ball_y, then for each robot <name>_x,
                                <name>_y, <name>_yaw and <name>_state (in: on the field, out:
                                out of play)
  --seed N                      coin toss of the first kick-off (default: yellow kicks off)
  --drill PATH.json             a situation to train on instead of a match (fase 40, drill.py):
                                {"situazione": {...}, "prove": 20, "seme": 1}
  --live PATH.json              the state of the match for the app's 2D view (fase 19): ball,
                                robots, score, clock, phase; rewritten at most every
                                LIVE_PERIOD s of real time, whatever the speed of the simulation
  --control PATH.json           the human referee (the app, fase 18): {"commands": [{"id": 1,
                                "do": "pause" | "resume" | "neutral_kickoff" | "damaged",
                                "robot": "Y1"}, ...]}, read every CONTROL_PERIOD s; each id once

Signal to the robots, every step: "start" or "stop", then one line with the name (Webots name
field) of each robot out of play: those see "stop" (rules: removed robots are turned off).
"""

import argparse
import csv
import datetime
import json
import math
import os
import sys
import time

from controller import Supervisor

import drill
import rcj_rules as rules

PARK_Y = rules.HY + 0.4  # robots out of play wait beside the field
POSES_PERIOD = 0.1       # s between two rows of poses.csv (10 Hz)
CONTROL_PERIOD = 0.2     # s of simulated time between two looks at control.json
LIVE_PERIOD = 0.1        # s of real time between two writes of live.json
LABELS = 3               # overlay labels 0..2 (score, clock, last event); their shadows are + LABELS
SHADOW = (0.0022, 0.0035, 0.15)  # shadow of a label: x and y offset (fractions of the 3D view), transparency


def parse_args(argv):
    p = argparse.ArgumentParser(prog="referee")
    p.add_argument("--yellow", default="Y1,Y2")
    p.add_argument("--blue", default="B1,B2")
    p.add_argument("--ball", default="BALL")
    p.add_argument("--rules", default=None)
    p.add_argument("--half", type=float, default=None)
    p.add_argument("--lop-time", type=float, default=None)
    p.add_argument("--penalty", type=float, default=None)
    p.add_argument("--log", default=None)
    p.add_argument("--quit-at-end", action="store_true")
    p.add_argument("--record", default=None)
    p.add_argument("--poses", default=None)
    p.add_argument("--seed", type=int, default=None)
    p.add_argument("--control", default=None)
    p.add_argument("--live", default=None)
    p.add_argument("--drill", default=None)
    return p.parse_args(argv)


def write_json_atomic(path, data):
    """Writes path whole or not at all (a reader never sees half a file); False if the file
    is busy (Windows: the app is reading it), the next write will do."""
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, separators=(",", ":"))
        os.replace(tmp, path)
        return True
    except OSError:
        return False


def settings(args):
    """The referee settings: the rules file, then the options given."""
    cfg = {}
    if args.rules:
        try:
            with open(args.rules, encoding="utf-8") as f:
                cfg = rules.resolve(json.load(f))
        except (OSError, ValueError) as e:
            sys.exit("referee: rules file %s: %s" % (args.rules, e))
    for key, value in (("half_length", args.half), ("lop_time", args.lop_time), ("penalty_time", args.penalty)):
        if value is not None:
            try:
                cfg[key] = rules.check_setting(key, value)
            except ValueError as e:
                sys.exit("referee: %s" % e)
    return cfg


def default_log_path():
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    return os.path.join("..", "..", "logs", "match_%s.jsonl" % stamp)


class Referee:
    def __init__(self, args):
        self.sup = Supervisor()
        self.step_ms = int(self.sup.getBasicTimeStep())
        self.args = args
        self.ball = self._node(args.ball)
        self.view = self._view_following(self.ball)
        self.nodes, robots, self.channels, self.names = {}, [], set(), {}
        for team, names in (("yellow", args.yellow), ("blue", args.blue)):
            for name in [n for n in names.split(",") if n]:
                node = self._node(name)
                self.nodes[name] = node
                field = node.getField("name")
                self.names[name] = field.getSFString() if field is not None else name
                robots.append(rules.Robot(name, team, radius=self._number(node, "bodyRadius", 0.1085)))
                self.channels.add(int(self._number(node, "refereeChannel", 99)))
        if args.drill:
            try:
                with open(args.drill, encoding="utf-8") as f:
                    asked = json.load(f)
                self.match = drill.Drill(robots, asked["situazione"], asked["prove"], asked["seme"])
            except (OSError, ValueError, KeyError, TypeError) as e:
                sys.exit("referee: drill file %s: %s" % (args.drill, e))
        else:
            self.match = rules.Match(robots, seed=args.seed, **settings(args))
        self.frozen = getattr(self.match, "frozen", [])  # on the field, but they see "stop"
        # Webots sends these poses with every step: without tracking, each getPose is a request
        # and an answer, and the robots wait for the referee (a quarter of a fast match).
        for node in list(self.nodes.values()) + [self.ball]:
            node.enablePoseTracking(self.step_ms)
        self.control, self.control_mtime, self.control_done, self.next_control = args.control, None, 0, 0.0
        if self.control:  # commands of an earlier match are not for this one
            try:
                os.remove(self.control)
            except OSError:
                pass
        self.emitter = self.sup.getDevice("referee emitter")
        self.signal = "stop"
        self.parked = {}
        path = args.log or default_log_path()
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self.log = open(path, "w", encoding="utf-8")
        self.log_path = path
        self.banner, self.banner_until = "", 0.0  # last event shown on screen
        self.labels = {}  # overlay text last sent to Webots, by label id
        self.poses, self.poses_file, self.next_pose = None, None, 0.0
        if args.poses:
            os.makedirs(os.path.dirname(os.path.abspath(args.poses)), exist_ok=True)
            self.poses_file = open(args.poses, "w", encoding="utf-8", newline="")
            self.poses = csv.writer(self.poses_file)
            header = ["t", "half", "phase", "ball_x", "ball_y"]
            for name in self.nodes:
                header += [name + "_x", name + "_y", name + "_yaw", name + "_state"]
            self.poses.writerow(header)
        self.live, self.next_live = args.live, 0.0
        if self.live:
            os.makedirs(os.path.dirname(os.path.abspath(self.live)), exist_ok=True)
        self.recording = False
        if args.record:
            os.makedirs(os.path.dirname(os.path.abspath(args.record)), exist_ok=True)
            self.recording = bool(self.sup.animationStartRecording(args.record))
            if not self.recording:
                print("referee: cannot record %s" % args.record, file=sys.stderr)

    def _node(self, name):
        node = self.sup.getFromDef(name)
        if node is None:
            sys.exit("referee: no node with DEF %s in the world" % name)
        return node

    @staticmethod
    def _number(node, field, default):
        f = node.getField(field)
        if f is None:
            return default
        return f.getSFInt32() if field == "refereeChannel" else f.getSFFloat()

    # ---- Reading the world ---------------------------------------------------
    def update_positions(self):
        for name, node in self.nodes.items():
            if name in self.parked:
                continue
            r = self.match.robots[name]
            r.x, r.y, r.yaw, r.tilt = self._pose(node, tilt=True)
        m = self.ball.getPose()
        return rules.Ball(m[3], m[7], m[11])

    @staticmethod
    def _pose(node, tilt=False):
        """(x, y, yaw) of a node, from its tracked pose; and the angle between its up axis and
        the vertical, with tilt."""
        m = node.getPose()  # 4 x 4, row by row
        pose = (m[3], m[7], math.atan2(m[4], m[0]))
        return pose + (math.acos(max(-1.0, min(1.0, m[10]))),) if tilt else pose

    def _view_following(self, node):
        """The position field of the 3D view if it follows `node` (scripts/match.py --view palla,
        fase 22), else None. Webots moves the view with the ball as it rolls, not when the referee
        puts the ball elsewhere: place_ball moves the view by as much."""
        children = self.sup.getRoot().getField("children")
        name = node.getField("name")
        for i in range(children.getCount()):
            child = children.getMFNode(i)
            if child.getTypeName() == "Viewpoint":
                follow = child.getField("follow").getSFString()
                if follow and name is not None and follow == name.getSFString():
                    return child.getField("position")
        return None

    # ---- Acting on the world --------------------------------------------------
    @staticmethod
    def _place(node, x, y, z, yaw):
        node.getField("translation").setSFVec3f([x, y, z])
        node.getField("rotation").setSFRotation([0, 0, 1, yaw])
        node.resetPhysics()

    def apply(self, action):
        do = action["do"]
        if do == "signal":
            self.signal = action["value"]
        elif do == "place_ball":
            if self.view is not None:
                bx, by, _ = self.ball.getPosition()
                vx, vy, vz = self.view.getSFVec3f()
                self.view.setSFVec3f([vx + action["x"] - bx, vy + action["y"] - by, vz])
            self._place(self.ball, action["x"], action["y"], rules.BALL_R, 0)
        elif do == "roll_ball":  # never in the step of a place_ball: Webots would stop the ball again
            vx, vy, r = action["vx"], action["vy"], rules.BALL_R
            self.ball.setVelocity([vx, vy, 0, -vy / r, vx / r, 0])
        elif do == "place_robot":
            self.parked.pop(action["robot"], None)
            self._place(self.nodes[action["robot"]], action["x"], action["y"], 0, action["yaw"])
        elif do == "remove_robot":
            name = action["robot"]
            index = sorted(self.nodes).index(name)
            self.parked[name] = (-0.75 + 0.5 * index, PARK_Y)
        elif do == "restart_controllers":
            for node in self.nodes.values():
                node.restartController()
        elif do == "end":
            self.log.flush()

    def hold_parked(self):
        """Robots out of play wait beside the field (the floor goes on outside the walls) with
        their controllers running: put one back only when its wheels moved it away."""
        for name, (x, y) in self.parked.items():
            node = self.nodes[name]
            if rules.drifted(*self._pose(node), x, y, 0.0):
                self._place(node, x, y, 0, 0)

    def write_pose(self, t, ball):
        """A row of poses.csv every POSES_PERIOD of simulated time."""
        if self.poses is None or t + 1e-9 < self.next_pose:
            return
        while self.next_pose <= t + 1e-9:
            self.next_pose += POSES_PERIOD
        m = self.match
        row = ["%.3f" % t, m.half, m.phase, "%.4f" % ball.x, "%.4f" % ball.y]
        for name in self.nodes:
            r = m.robots[name]
            out = name in self.parked or name in m.penalties
            row += ["%.4f" % r.x, "%.4f" % r.y, "%.4f" % r.yaw, "out" if out else "in"]
        self.poses.writerow(row)
        if int(t) != int(t - POSES_PERIOD):  # flushed once a second: readable while the match runs
            self.poses_file.flush()

    def write_live(self, t, ball, force=False):
        """live.json for the app (fase 19): the match as the referee sees it, at most every
        LIVE_PERIOD of real time (a fast match runs many steps in that time)."""
        if not self.live:
            return
        now = time.monotonic()
        if now < self.next_live and not force:
            return
        self.next_live = now + LIVE_PERIOD
        state = self.match.snapshot(t, ball)
        state["signal"] = self.signal
        state["banner"] = self.banner if t < self.banner_until else ""
        write_json_atomic(self.live, state)

    def send_signal(self):
        message = "\n".join([self.signal] + [self.names[name] for name in sorted(set(self.parked) | set(self.frozen))])
        for channel in sorted(self.channels):
            self.emitter.setChannel(channel)
            self.emitter.send(message.encode())

    def read_control(self, t):
        """New commands of the human referee in control.json: [(id, command)]."""
        if not self.control or t + 1e-9 < self.next_control:
            return []
        self.next_control = t + CONTROL_PERIOD
        try:
            mtime = os.stat(self.control).st_mtime_ns
            if mtime == self.control_mtime:
                return []
            with open(self.control, encoding="utf-8") as f:
                commands = json.load(f).get("commands", [])
            self.control_mtime = mtime
        except (OSError, ValueError, AttributeError):
            return []  # not there yet, or being written: next time
        new = sorted((c for c in commands if isinstance(c, dict) and isinstance(c.get("id"), int)
                      and c["id"] > self.control_done), key=lambda c: c["id"])
        if new:
            self.control_done = new[-1]["id"]
        return new

    def human(self, t, command):
        """(events, actions) of a command of the human referee."""
        m, do = self.match, command.get("do")
        if do == "pause":
            return m.pause(t)
        if do == "resume":
            return m.resume(t)
        if do == "neutral_kickoff":
            return m.neutral_kickoff(t)
        if do == "damaged":
            return m.deem_damaged(t, str(command.get("robot", "")))
        print("referee: unknown command %r in %s" % (do, self.control), file=sys.stderr)
        return [], []

    def show(self, t):
        m = self.match
        half_time = m.clock(t)
        if self.args.drill:
            self._label(0, m.title(), 0.02, 0.09, 0xFFFFFF, "Arial Black")
            self._label(1, "%.0f s" % half_time, 0.08, 0.07, 0xFFFFFF)
            self._label(2, self.banner if t < self.banner_until else "", 0.14, 0.08, 0xFFDD33)
            return
        self._label(0, "GIALLI %d - %d BLU" % (m.score["yellow"], m.score["blue"]), 0.02, 0.09, 0xFFFFFF,
                    "Arial Black")
        state = {"paused": "PAUSA", "waiting": "ATTESA"}.get(m.phase, "" if self.signal == "start" else "STOP")
        self._label(1, "%d° tempo  %d:%02d  %s" % (m.half, int(half_time) // 60, int(half_time) % 60, state),
                    0.08, 0.07, 0xFFFFFF)
        self._label(2, self.banner if t < self.banner_until else "", 0.14, 0.08, 0xFFDD33)

    def _label(self, i, text, y, size, color, font="Arial"):
        """Overlay label i, sent to Webots only when its text changes (once a second at most),
        over a dark copy of it a little lower right (label i + LABELS): readable on the light
        floor of the hall as on the carpet."""
        if self.labels.get(i) != text:
            self.labels[i] = text
            self.sup.setLabel(i + LABELS, text, 0.02 + SHADOW[0], y + SHADOW[1], size, 0x000000, SHADOW[2], font)
            self.sup.setLabel(i, text, 0.02, y, size, color, 0, font)

    def write(self, t, event):
        record = {"t": round(t, 3), "half": self.match.half}
        record.update(event)
        line = json.dumps(record, sort_keys=False)
        self.log.write(line + "\n")
        self.log.flush()
        print("referee: " + line, flush=True)
        text = rules.describe(event)
        if text:
            self.banner, self.banner_until = text, t + 3.0

    # ---- Main loop ------------------------------------------------------------
    def run(self):
        while self.sup.step(self.step_ms) != -1:
            t = self.sup.getTime()
            ball = self.update_positions()
            self.write_pose(t, ball)
            events, actions = self.match.step(t, ball)
            for command in self.read_control(t):
                ev, ac = self.human(t, command)
                events, actions = events + ev, actions + ac
            for event in events:
                self.write(t, event)
            for action in actions:
                self.apply(action)
            self.hold_parked()
            self.send_signal()
            self.show(t)
            self.write_live(t, ball, force=self.match.phase == "finished")
            if self.match.phase == "finished":
                self.log.close()
                if self.poses_file is not None:
                    self.poses_file.close()
                    self.poses = None
                if self.recording:
                    self.sup.animationStopRecording()
                    self.recording = False
                if self.args.quit_at_end:
                    self.sup.simulationQuit(0)
                    self.sup.step(self.step_ms)
                break
        # Keep the robots stopped once the match is over.
        while self.sup.step(self.step_ms) != -1:
            self.send_signal()


if __name__ == "__main__":
    Referee(parse_args(sys.argv[1:])).run()
