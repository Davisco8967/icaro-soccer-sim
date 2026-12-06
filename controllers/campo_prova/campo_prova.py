"""Supervisor of the test field (worlds/campo_prova.wbt, docs/TEENSY_VIRTUALE.md §4).

The app starts it on the robot "campo" (controller "<extern>") and talks to it in JSON lines:
  stdin   {"palla": [x, y]}       the ball there, still (metres, field frame)
          {"robot": "giallo1"}    that robot back to where it started, still
          {"tutto": true}         the ball in the middle and every robot back
  stdout  {"t": s, "palla": [x, y], "robot": {"giallo1": [x, y, yaw_deg], ...}}  every STATE_S
Python 3 standard library and the Webots controller module.
"""

import json
import math
import queue
import sys
import threading

from controller import Supervisor

ROBOTS = {"giallo1": "GIALLO1", "giallo2": "GIALLO2", "blu1": "BLU1", "blu2": "BLU2"}
STATE_S = 0.1


def read_commands(out):
    for line in sys.stdin:
        line = line.strip()
        if line:
            try:
                out.put(json.loads(line))
            except ValueError:
                print(json.dumps({"errore": "comando non valido: %s" % line[:80]}), flush=True)
    out.put(None)  # the app has gone


def place(node, translation, rotation):
    node.getField("translation").setSFVec3f(list(translation))
    node.getField("rotation").setSFRotation(list(rotation))
    node.resetPhysics()


def main():
    sup = Supervisor()
    step = int(sup.getBasicTimeStep())
    ball = sup.getFromDef("BALL")
    robots = {name: sup.getFromDef(d) for name, d in ROBOTS.items()}
    start = {name: (n.getField("translation").getSFVec3f(), n.getField("rotation").getSFRotation())
             for name, n in robots.items()}
    ball_z = ball.getField("translation").getSFVec3f()[2]
    commands = queue.Queue()
    threading.Thread(target=read_commands, args=(commands,), daemon=True).start()
    next_state = 0.0
    while sup.step(step) != -1:
        while not commands.empty():
            cmd = commands.get()
            if cmd is None:
                return
            if "palla" in cmd or cmd.get("tutto"):
                x, y = cmd.get("palla") or (0.0, 0.0)
                place(ball, (float(x), float(y), ball_z), (0, 0, 1, 0))
            for name in robots if cmd.get("tutto") else [cmd.get("robot")]:
                if name in robots:
                    place(robots[name], *start[name])
        if sup.getTime() >= next_state - 1e-9:
            next_state = sup.getTime() + STATE_S
            state = {"t": round(sup.getTime(), 3), "palla": [round(v, 3) for v in ball.getPosition()[:2]], "robot": {}}
            for name, n in robots.items():
                p, m = n.getPosition(), n.getOrientation()
                state["robot"][name] = [round(p[0], 3), round(p[1], 3), round(math.degrees(math.atan2(m[3], m[0])), 1)]
            print(json.dumps(state), flush=True)


if __name__ == "__main__":
    main()
