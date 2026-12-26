"""Situations to train on (docs/ROADMAP.md fase 40, SPEC §6ter): the same moment of a match played
many times, each with small changes, and how many times the yellow team makes it. Pure Python
(standard library), no Webots: Drill takes the place of rcj_rules.Match in referee.py and is
unit tested (tests/unit/test_scenarios.py).

A situation (situazioni/<name>.json), metres and degrees, field frame of rcj_rules (yellow
defends -X; 0 degrees looks at the blue goal, positive to the left):
  {"descrizione": "...", "obiettivo": "gol", "tempo": 8,
   "palla": {"x": 0.2, "y": 0.3, "vx": 0, "vy": 0},
   "robot": {"Y1": {"x": -0.2, "y": 0, "direzione": 0}, "B1": {..., "fermo": true}},
   "variazione": {"posizione": 0.03, "direzione": 10, "velocita": 0.1}}
Robots not listed stay beside the field; "fermo": an obstacle, its program sees "stop".
"""

import math
import random

import rcj_rules as rules

ROBOTS = ("Y1", "Y2", "B1", "B2")
GOALS = {  # objective: what the yellow team must do
    "gol": "segnare", "difendi": "non subire gol fino alla fine", "allontana": "portare la palla nella metà avversaria",
    "tocca": "arrivare sulla palla", "non_uscire": "restare in campo fino alla fine"}
HOLD = ("difendi", "non_uscire")  # reached when the time is over
WHY = {"gol": "gol", "subito": "gol subito", "tempo": "tempo scaduto", "fuori": "robot fuori", "palla_fuori": "palla fuori",
       "resistito": "resistito fino alla fine", "allontanata": "palla allontanata", "toccata": "palla toccata"}
TIME = (0.5, 60)          # s
MAX_TRIES = 200
MAX_BALL_SPEED = 5.0      # m/s
VARIATION = {"posizione": (0.03, 0.3), "direzione": (10.0, 180.0), "velocita": (0.1, 1.0)}  # default, largest
ROBOT_R = 0.11            # m, room of a robot
SETUP_S = 0.6             # s after the programs start again: sensors, IMU zero (robots look at the blue goal)
READY_S = 0.3             # s in place before the start signal


def _number(v, lo, hi, what):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not lo <= v <= hi:
        raise ValueError("%s: serve un numero da %g a %g" % (what, lo, hi))
    return float(v)


def _object(v, allowed, what):
    if not isinstance(v, dict):
        raise ValueError("%s: serve un oggetto JSON" % what)
    unknown = sorted(str(k) for k in set(v) - set(allowed))
    if unknown:
        raise ValueError("%s: chiavi sconosciute: %s" % (what, ", ".join(unknown)))
    return v


def check(data):
    """A situation with every value filled in; ValueError (Italian) if it cannot be played."""
    _object(data, ("descrizione", "obiettivo", "tempo", "palla", "robot", "variazione"), "situazione")
    text = data.get("descrizione", "")
    if not isinstance(text, str) or len(text) > 400 or any(ord(c) < 32 for c in text):
        raise ValueError("descrizione: serve un testo di al massimo 400 caratteri")
    goal = data.get("obiettivo", "gol")
    if not isinstance(goal, str) or goal not in GOALS:
        raise ValueError("obiettivo sconosciuto: uno tra %s" % ", ".join(GOALS))
    ball = _object(data.get("palla", {}), ("x", "y", "vx", "vy"), "palla")
    out = {"descrizione": text, "obiettivo": goal, "tempo": _number(data.get("tempo", 8), *TIME, what="tempo")}
    limits = {"x": rules.HX - rules.BALL_R, "y": rules.HY - rules.BALL_R, "vx": MAX_BALL_SPEED, "vy": MAX_BALL_SPEED}
    out["palla"] = {k: _number(ball.get(k, 0), -m, m, "palla " + k) for k, m in limits.items()}
    robots = _object(data.get("robot", {}), ROBOTS, "robot")
    if not any(n.startswith("Y") for n in robots):
        raise ValueError("serve almeno un robot giallo: è la squadra che si allena")
    out["robot"] = {}
    for name in ROBOTS:
        if name in robots:
            r = _object(robots[name], ("x", "y", "direzione", "fermo"), name)
            still = r.get("fermo", False)
            if not isinstance(still, bool):
                raise ValueError("%s: fermo deve essere true o false" % name)
            out["robot"][name] = {"x": _number(r.get("x", 0), -rules.HX + ROBOT_R, rules.HX - ROBOT_R, name + " x"),
                                  "y": _number(r.get("y", 0), -rules.HY + ROBOT_R, rules.HY - ROBOT_R, name + " y"),
                                  "direzione": _number(r.get("direzione", 0), -360, 360, name + " direzione"), "fermo": still}
    given = _object(data.get("variazione", {}), VARIATION, "variazione")
    out["variazione"] = {k: _number(given.get(k, d), 0, top, "variazione " + k) for k, (d, top) in VARIATION.items()}
    clash = _overlap(out["robot"], out["palla"])
    if clash:
        raise ValueError("%s e %s sono uno sopra l'altro" % clash)
    return out


def _overlap(robots, ball):
    """Two robots, or a robot and the ball, in the same place: their names, or None."""
    names = sorted(robots)
    for i, a in enumerate(names):
        ra = robots[a]
        if math.hypot(ra["x"] - ball["x"], ra["y"] - ball["y"]) < ROBOT_R * 0.75 + rules.BALL_R:
            return a, "la palla"  # 0.75: the ball may start in the mouth
        for b in names[i + 1:]:
            if math.hypot(ra["x"] - robots[b]["x"], ra["y"] - robots[b]["y"]) < 2 * ROBOT_R:
                return a, b
    return None


def varied(situation, seed, number):
    """The robots and the ball of try `number`: the same for the same seed, whoever plays."""
    rng = random.Random("%d/%d" % (seed, number))
    var = situation["variazione"]

    def moved(x, y, room):
        a, d = rng.uniform(0, 2 * math.pi), var["posizione"] * math.sqrt(rng.random())
        mx, my = rules.HX - room, rules.HY - room
        return max(-mx, min(mx, x + d * math.cos(a))), max(-my, min(my, y + d * math.sin(a)))

    for _ in range(50):
        ball = dict(situation["palla"])
        ball["x"], ball["y"] = moved(ball["x"], ball["y"], rules.BALL_R)
        gain = 1 + rng.uniform(-1, 1) * var["velocita"]
        ball["vx"], ball["vy"] = ball["vx"] * gain, ball["vy"] * gain
        robots = {}
        for name, r in situation["robot"].items():
            x, y = moved(r["x"], r["y"], ROBOT_R)
            robots[name] = dict(r, x=x, y=y, direzione=r["direzione"] + rng.uniform(-1, 1) * var["direzione"])
        if _overlap(robots, ball) is None:
            return robots, ball
    return situation["robot"], situation["palla"]


class Drill(rules.Match):
    """Plays `tries` tries of a situation: step() as rcj_rules.Match. Events: "try_start" and
    "try_end" {"try", "ok", "why" (WHY), "time": s from the start signal}, then "match_end".
    `frozen`: robots on the field that must not move (signal "stop")."""

    def __init__(self, robots, situation, tries=10, seed=1, **config):
        super().__init__(robots, **config)
        self.situation = check(situation)
        if isinstance(tries, bool) or not isinstance(tries, int) or not 1 <= tries <= MAX_TRIES:
            raise ValueError("prove: un intero da 1 a %d" % MAX_TRIES)
        self.tries, self.seed, self.number, self.won = tries, seed, 0, 0
        self.stage, self.at, self.started = "", 0.0, 0.0
        self.frozen = sorted(n for n, r in self.situation["robot"].items() if r["fermo"])
        self.absent = sorted(n for n in self.robots if n not in self.situation["robot"])

    def _begin(self, t):
        """The programs start again with the robots looking at the blue goal, as at a kick-off:
        that is the zero of their compass."""
        self.number += 1
        self.now, self.ball_now = varied(self.situation, self.seed, self.number)
        self.phase, self.stage, self.at = "kickoff", "setup", t + SETUP_S
        actions = [{"do": "signal", "value": "stop"}, {"do": "restart_controllers"}]
        if self.number == 1:
            self.penalties = {n: math.inf for n in self.absent}
            actions += [{"do": "remove_robot", "robot": n} for n in self.absent]
        return [], actions + self._place(facing=True)

    def _place(self, facing=False):
        blue = {"B1": math.pi, "B2": math.pi}
        return [{"do": "place_robot", "robot": n, "x": r["x"], "y": r["y"],
                 "yaw": blue.get(n, 0.0) if facing else math.radians(r["direzione"])}
                for n, r in sorted(self.now.items())] + [
            {"do": "place_ball", "x": self.ball_now["x"], "y": self.ball_now["y"]}]

    def _outcome(self, t, ball):
        """(made it, why) when the try is over, else None."""
        goal = self.situation["obiettivo"]
        side = self._goal_side(ball)
        if side:
            return (True, "gol") if side > 0 else (False, "subito")
        if goal == "tocca" and (self.last_touch or "").startswith("Y"):
            return True, "toccata"
        if any(self._out_reason(self.robots[n]) for n in self.now if n.startswith("Y")):
            return False, "fuori"
        margin = self.cfg["ball_out_margin"]
        if abs(ball.x) > rules.HX + margin or abs(ball.y) > rules.HY + margin:
            return goal in HOLD + ("allontana",), "palla_fuori"
        if goal == "allontana" and ball.x > 0:
            return True, "allontanata"
        if t - self.started >= self.situation["tempo"]:
            return (True, "resistito") if goal in HOLD else (False, "tempo")
        return None

    def step(self, t, ball):
        if self.phase == "finished":
            return [], []
        if self.phase == "start":
            events, actions = self._begin(t)
            return [{"event": "drill_start", "tries": self.tries, "seed": self.seed}] + events, actions
        if self.stage == "setup":
            if t < self.at:
                return [], []
            self.stage, self.at = "ready", t + READY_S
            return [], self._place()
        if self.stage == "ready":
            if t < self.at:
                return [], []
            self.phase, self.stage, self.started = "play", "play", t
            self.last_touch, self._ball_trail = None, []
            vx, vy = self.ball_now["vx"], self.ball_now["vy"]
            return ([{"event": "try_start", "try": self.number}],
                    ([{"do": "roll_ball", "vx": vx, "vy": vy}] if vx or vy else []) + [{"do": "signal", "value": "start"}])
        self._track_touch(ball)
        outcome = self._outcome(t, ball)
        self._ball_trail = (self._ball_trail + [(ball.x, ball.y, ball.z)])[-2:]
        if outcome is None:
            return [], []
        ok, why = outcome
        self.won += ok
        events = [{"event": "try_end", "try": self.number, "ok": ok, "why": why, "time": round(t - self.started, 3)}]
        if self.number < self.tries:
            ev, actions = self._begin(t)
            return events + ev, actions
        self.phase = "finished"
        return (events + [{"event": "match_end", "score": {team: 0 for team in rules.TEAMS}}],
                [{"do": "signal", "value": "stop"}, {"do": "end"}])

    def clock(self, t):
        """Seconds left in this try."""
        left = self.situation["tempo"] - (t - self.started if self.phase == "play" else 0)
        return 0.0 if self.phase == "finished" else max(0.0, left)

    def title(self):
        return "Prova %d di %d · %d riuscite" % (max(1, self.number), self.tries, self.won)

    def snapshot(self, t, ball):
        return dict(super().snapshot(t, ball), drill=self.title())

    # The human referee has nothing to do here.
    def pause(self, t):
        return [], []

    resume = neutral_kickoff = pause

    def deem_damaged(self, t, name):
        return [], []
