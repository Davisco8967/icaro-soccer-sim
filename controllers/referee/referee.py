"""Automatic referee for 2 v 2 matches (docs/SPEC.md §6). Webots supervisor, Python 3
standard library only. The rules live in rcj_rules.py (unit tested); this file reads the
positions, carries out the actions, sends the start/stop signal to the robots (radio, like
the official Communication Module), shows score and time, and writes the event log as JSON
lines.

controllerArgs (all optional):
  --yellow Y1,Y2 --blue B1,B2   DEF names of the robots of each team
  --ball BALL                   DEF name of the ball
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
"""

import argparse
import csv
import datetime
import json
import math
import os
import sys

from controller import Supervisor

import rcj_rules as rules

PARK_Y = rules.HY + 0.4  # robots out of play wait beside the field
POSES_PERIOD = 0.1       # s between two rows of poses.csv (10 Hz)


def parse_args(argv):
    p = argparse.ArgumentParser(prog="referee")
    p.add_argument("--yellow", default="Y1,Y2")
    p.add_argument("--blue", default="B1,B2")
    p.add_argument("--ball", default="BALL")
    p.add_argument("--half", type=float, default=rules.DEFAULTS["half_length"])
    p.add_argument("--lop-time", type=float, default=rules.DEFAULTS["lop_time"])
    p.add_argument("--penalty", type=float, default=rules.DEFAULTS["penalty_time"])
    p.add_argument("--log", default=None)
    p.add_argument("--quit-at-end", action="store_true")
    p.add_argument("--record", default=None)
    p.add_argument("--poses", default=None)
    return p.parse_args(argv)


def default_log_path():
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    return os.path.join("..", "..", "logs", "match_%s.jsonl" % stamp)


class Referee:
    def __init__(self, args):
        self.sup = Supervisor()
        self.step_ms = int(self.sup.getBasicTimeStep())
        self.args = args
        self.ball = self._node(args.ball)
        self.nodes, robots, self.channels = {}, [], set()
        for team, names in (("yellow", args.yellow), ("blue", args.blue)):
            for name in [n for n in names.split(",") if n]:
                node = self._node(name)
                self.nodes[name] = node
                robots.append(rules.Robot(name, team, radius=self._number(node, "bodyRadius", 0.1085)))
                self.channels.add(int(self._number(node, "refereeChannel", 99)))
        self.match = rules.Match(robots, half_length=args.half, lop_time=args.lop_time, penalty_time=args.penalty)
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
            r.x, r.y, r.yaw = self._pose(node)
        bx, by, bz = self.ball.getPosition()
        return rules.Ball(bx, by, bz)

    @staticmethod
    def _pose(node):
        """(x, y, yaw) of a node, with one request to Webots."""
        m = node.getPose()  # 4 x 4, row by row
        return m[3], m[7], math.atan2(m[4], m[0])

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
            self._place(self.ball, action["x"], action["y"], rules.BALL_R, 0)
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

    def send_signal(self):
        for channel in sorted(self.channels):
            self.emitter.setChannel(channel)
            self.emitter.send(self.signal.encode())

    def show(self, t):
        m = self.match
        half_time = max(0.0, m.cfg["half_length"] - (t - m.half_start)) if m.phase != "start" else m.cfg["half_length"]
        self._label(0, "Yellow %d - %d Blue" % (m.score["yellow"], m.score["blue"]), 0.02, 0.09, 0xFFFFFF)
        self._label(1, "Half %d  %d:%02d  %s" % (m.half, int(half_time) // 60, int(half_time) % 60,
                                                 "" if self.signal == "start" else "STOP"), 0.08, 0.07, 0xFFFFFF)
        self._label(2, self.banner if t < self.banner_until else "", 0.14, 0.08, 0xFFDD33)

    def _label(self, i, text, y, size, color):
        """Overlay label i, sent to Webots only when its text changes (once a second at most)."""
        if self.labels.get(i) != text:
            self.labels[i] = text
            self.sup.setLabel(i, text, 0.02, y, size, color, 0, "Arial")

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
            for event in events:
                self.write(t, event)
            for action in actions:
                self.apply(action)
            self.hold_parked()
            self.send_signal()
            self.show(t)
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
