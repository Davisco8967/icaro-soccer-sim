#!/usr/bin/env python3
"""Design bench: how a robot configuration will behave, from its numbers alone (docs/ROADMAP.md
fase 36, docs/SVILUPPO.md "Banco di progetto"). No Webots: the Costruttore of the app shows it
while the robot is being changed, before the robot exists.

The motor and battery formulas are those of libraries/sim_models/dc_motor.h and battery.h; the
robot moves as in the world: omni wheels that grip along their rolling direction and slide
freely along their axle, each carrying the same share of the weight. Left out: weight moving
between the wheels while accelerating, the wedge along the walls, contacts with other robots.
tests/unit/test_design.py compares the results with runs measured in Webots.

  python3 scripts/design.py                      # the standard robot
  python3 scripts/design.py mio_robot altro      # robots/*.json side by side

Python 3 standard library only; SI units inside, Italian text for the team.
"""

import math
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(1, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "controllers", "referee"))
import rcj_rules  # noqa: E402  (pure Python: the field)
import robots  # noqa: E402

G = 9.81
LINE_INNER_Y = 1.58 / 2 - 0.02  # m: inner edge of the side line (SPEC §2)
MAX_MASS = 1.5                  # kg (SPEC §4)
MAX_DIAMETER = 0.22             # m (SPEC §4)
HALF_HOURS = 10 / 60            # one half (rules); the robot starts again at half time
DT = 0.002                      # s, step of the sprints
MAX_S = 4.0                     # s, longest sprint worked out
WORLD_INFO = os.path.join(robots.ROOT, "protos", "RCJWorldInfo.proto")


def wheel_grip(path=WORLD_INFO):
    """Friction coefficient of the wheels on the carpet: the knob of the worlds."""
    with open(path, encoding="utf-8") as f:
        return float(re.search(r"field\s+SFFloat\s+wheelCarpetFriction\s+([\d.]+)", f.read()).group(1))


class Robot:
    """The drive of a robot with IcaroRobot field `values` ({name: value}, all of them)."""

    def __init__(self, values, grip):
        v = self.v = values
        self.angles = [math.radians(a) for a in v["wheelAngles"]]
        self.n = len(self.angles)
        gains = list(v["motorGains"]) + [1.0] * self.n
        self.gains = gains[:self.n]
        self.r, self.arm = v["wheelRadius"], v["wheelDistance"]
        self.wheel_inertia = 0.5 * v["wheelMass"] * self.r ** 2 + v["motorRotorInertia"]
        self.grip_force = grip * v["mass"] * G / self.n  # N, the most one wheel can push

    def shares(self, direction):
        """Surface speed of each wheel per unit of robot speed towards `direction` (rad)."""
        return [math.sin(direction - a) for a in self.angles]

    def torque(self, i, duty, omega, volts):
        """(torque at the wheel, current in the motor): dcMotorTorque, dcMotorCurrent."""
        v = self.v
        stall, top = v["motorStallTorque"] * self.gains[i], v["motorNoLoadSpeed"] * self.gains[i]
        limit, friction = v["motorMaxTorque"], v["motorFrictionTorque"]
        tau = stall * duty * volts / v["motorNominalVoltage"] - stall / top * omega if stall > 0 else 0.0
        net = max(-limit, min(limit, tau))
        current = net / v["motorStallTorque"] * v["motorStallCurrent"]
        if abs(omega) > 1e-3:
            tau -= math.copysign(friction, omega)
        elif abs(tau) <= friction:
            tau = 0.0
        else:
            tau -= math.copysign(friction, tau)
        return max(-limit, min(limit, tau)), current

    def battery(self, duties, omegas):
        """(terminal voltage, battery current) with every motor at its duty and speed: loadedVoltage."""
        open_v, r = self.v["batteryVoltage"], self.v["batteryResistance"]

        def current(volts):
            return max(0.0, self.v["electronicsCurrent"] + sum(
                d * self.torque(i, d, w, volts)[1] for i, (d, w) in enumerate(zip(duties, omegas))))
        lo, hi = 0.0, open_v
        if r > 0:
            for _ in range(20):
                mid = 0.5 * (lo + hi)
                lo, hi = (lo, mid) if mid + r * current(mid) > open_v else (mid, hi)
        return hi, current(hi)

    def top_speed(self, direction):
        """Steady speed (m/s) towards `direction` with the most used wheel at full duty."""
        shares = self.shares(direction)
        most = max(abs(s) for s in shares)
        return self._free_speed([s / most for s in shares]) * self.r / most if most > 1e-6 else 0.0

    def top_spin(self):
        """Steady rotation on the spot (rad/s) at full duty."""
        return self._free_speed([1.0] * self.n) * self.r / self.arm

    def _free_speed(self, parts):
        """Speed of the fastest wheel (rad/s) when the pushes and the frictions of the wheels,
        turning at speeds in proportion to `parts`, balance."""
        lo, hi = 0.0, 3 * self.v["motorNoLoadSpeed"] * self.v["batteryVoltage"] / self.v["motorNominalVoltage"]
        for _ in range(40):
            w = 0.5 * (lo + hi)
            omegas = [p * w for p in parts]
            volts, _ = self.battery(parts, omegas)
            push = sum(p * self.torque(i, p, o, volts)[0] for i, (p, o) in enumerate(zip(parts, omegas)))
            lo, hi = (w, hi) if push > 0 else (lo, w)
        return lo

    def move(self, direction, duty, speed=0.0, seconds=None, distance=None, until_still=False):
        """Pushes towards `direction` with largest duty `duty` (negative: brakes) from `speed`,
        for `seconds`, `distance` metres or until still. A rolling wheel turns with
        the robot; one that would push harder than its grip slips: it pushes with its grip and
        its inertia no longer loads the robot."""
        shares = self.shares(direction)
        most = max(abs(s) for s in shares) or 1.0
        duties = [duty * s / most for s in shares]
        spin = [self.wheel_inertia * (s / self.r) ** 2 for s in shares]  # kg, of each rolling wheel
        t = x = 0.0
        out = {"volts": self.v["batteryVoltage"], "amps": 0.0, "slips": False, "accel": None}
        out["path"] = []  # (speed, metres so far) at each step
        while t < MAX_S:
            out["path"].append((speed, x))
            omegas = [speed * s / self.r for s in shares]
            volts, amps = self.battery(duties, omegas)
            pushes = [self.torque(i, duties[i], omegas[i], volts)[0] / self.r for i in range(self.n)]
            accel = sum(p * s for p, s in zip(pushes, shares)) / (self.v["mass"] + sum(spin))
            force, inertia = 0.0, self.v["mass"]
            for p, s, m in zip(pushes, shares, spin):
                if abs(p - self.wheel_inertia * accel * s / self.r ** 2) > self.grip_force:
                    p, out["slips"] = math.copysign(self.grip_force, p), True
                else:
                    inertia += m
                force += p * s
            accel = force / inertia
            if out["accel"] is None:
                out["accel"] = accel
            out["volts"], out["amps"] = min(out["volts"], volts), max(out["amps"], amps)
            x += speed * DT + 0.5 * accel * DT * DT
            speed += accel * DT
            t += DT
            if (until_still and speed <= 0) or (seconds is not None and t >= seconds - 1e-9) or \
                    (distance is not None and x >= distance) or (speed <= 0 and accel <= 0 and not until_still):
                break
        out.update(t=t, x=x, speed=max(0.0, speed))
        return out

    def tipping_accel(self):
        """Acceleration (m/s²) that lifts the wheels on one side: the centre of mass against the
        nearest side of the polygon of the wheel contacts."""
        h = self.v["centerOfMassHeight"]
        if h <= 0:
            return math.inf
        cx, cy = self.v["centerOfMassX"], self.v["centerOfMassY"]
        points = [(self.arm * math.cos(a), self.arm * math.sin(a)) for a in sorted(self.angles)]
        nearest = math.inf
        for (x0, y0), (x1, y1) in zip(points, points[1:] + points[:1]):
            side = math.hypot(x1 - x0, y1 - y0)
            if side > 1e-9:
                nearest = min(nearest, ((x1 - x0) * (cy - y0) - (y1 - y0) * (cx - x0)) / side)
        return max(0.0, G * nearest / h)


def ir_view(v):
    """What the IR ring misses: {reach, deg} of the worst direction (m at which a ball there is
    still seen at full power) and the blind directions [(from, to)] in degrees."""
    angles, xs, gains = v["irSensorAngles"], v["irResponseAngles"], v["irResponseGains"]

    def gain(off):
        if off >= xs[-1]:
            return gains[-1] if off == xs[-1] else 0.0
        for i in range(1, len(xs)):
            if off <= xs[i]:
                return gains[i - 1] + (gains[i] - gains[i - 1]) * max(0.0, off - xs[i - 1]) / (xs[i] - xs[i - 1])
        return 0.0
    best = [max([gain(abs((d - a + 180) % 360 - 180)) for a in angles] or [0.0]) for d in range(360)]
    worst = min(range(360), key=lambda d: best[d])
    return {"portata": v["irRange"] * math.sqrt(max(0.0, best[worst])), "gradi": worst, "ciechi": _arcs([b <= 0 for b in best])}


def _arcs(flags):
    """[(first, last)] of the runs of True around a circle of len(flags) degrees."""
    n = len(flags)
    if all(flags):
        return [(0, n - 1)]
    start = flags.index(False)
    arcs, run = [], None
    for k in range(start, start + n + 1):
        if flags[k % n] and run is None:
            run = k
        elif not flags[k % n] and run is not None:
            arcs.append((run % n, (k - 1) % n))
            run = None
    return arcs


def line_room(v):
    """(metres left to stop, direction) when the line sensors first see a side line met in the
    worst direction: from there until the body touches the wall (out of bounds)."""
    room = []
    for d in range(360):
        reach = max([v["lineSensorRadius"] * math.cos(math.radians(a - d)) for a in v["lineSensorAngles"]] or [0.0])
        room.append((rcj_rules.HY - v["bodyRadius"]) - (LINE_INNER_Y - reach))
    worst = min(range(360), key=lambda d: room[d])
    return room[worst], worst


def report(config, fields, grip=None):
    """The behaviour of `config` (a robots/*.json, components included) as a dict of numbers,
    with "avvisi": [{"livello": "errore"|"attenzione"|"nota", "testo"}] in Italian."""
    problems = robots.limit_problems(config, fields)
    if problems:
        return {"errori": problems}
    values = {f["name"]: f["default"] for f in fields}
    values.update(robots.expand(config))
    bot = Robot(values, wheel_grip() if grip is None else grip)
    rose = [bot.top_speed(math.radians(d)) for d in range(0, 360, 5)]
    out = {"massa": values["mass"], "rosa": rose, "avanti": rose[0], "lato": rose[18],
           "minima": min(rose), "massima": max(rose), "rotazione": bot.top_spin()}
    sprint = bot.move(0.0, 1.0, distance=1.0)
    out.update(accelerazione=sprint["accel"], metro=sprint["t"] if sprint["x"] >= 1.0 else None, slitta=sprint["slips"],
               corrente=sprint["amps"], tensione=sprint["volts"], tensione_piena=values["batteryVoltage"])
    stop = bot.move(0.0, -1.0, speed=out["avanti"], until_still=True)
    out["frenata"] = stop["x"]
    room, room_deg = line_room(values)
    out["margine_linea"] = room
    # The highest forward speed from which it still stops within that room: braking passes
    # through every lower speed, and from there on the road is the same.
    out["velocita_linea"] = next((v for v, x in stop["path"] if stop["x"] - x <= room), 0.0)
    ah = values["batteryCapacity"]
    out["corrente_media"] = ah / HALF_HOURS if ah > 0 else None
    out["ribaltamento"] = bot.tipping_accel()
    out["ir"] = ir_view(values)
    out["avvisi"] = _warnings(values, bot, out, room_deg)
    return out


def _n(x, digits=1):
    return ("%.*f" % (digits, x)).replace(".", ",")


def _warnings(v, bot, r, room_deg):
    out = []

    def say(level, text):
        out.append({"livello": level, "testo": text})
    if v["mass"] > MAX_MASS:
        say("errore", "Pesa %s g: il regolamento ne ammette %d." % (_n(1000 * v["mass"], 0), 1000 * MAX_MASS))
    elif v["mass"] > MAX_MASS - 0.05:
        say("nota", "Restano %s g prima del limite di %d g." % (_n(1000 * (MAX_MASS - v["mass"]), 0), 1000 * MAX_MASS))
    wheel = math.hypot(bot.arm + v["wheelWidth"] / 2, bot.r)
    diameter = 2 * max(v["bodyRadius"], wheel)
    if diameter > MAX_DIAMETER + 1e-9:
        say("errore", "Diametro di %s cm%s: il regolamento ne ammette %s." % (
            _n(100 * diameter), " (le ruote sporgono)" if wheel > v["bodyRadius"] else "", _n(100 * MAX_DIAMETER)))
    elif wheel > v["bodyRadius"]:
        say("attenzione", "Le ruote sporgono dal corpo di %s mm." % _n(1000 * (wheel - v["bodyRadius"])))
    if v["bodyHeight"] > rcj_rules.WALL_H:
        say("errore", "Alto %s cm: il regolamento ne ammette 22." % _n(100 * v["bodyHeight"]))
    if r["minima"] < 0.05 or r["accelerazione"] <= 0:
        say("errore", "Con queste ruote e questi motori il robot non si muove in tutte le direzioni.")
        return out
    # Motors: what limits the push.
    stall = v["motorStallTorque"] * v["batteryVoltage"] / v["motorNominalVoltage"]
    if v["motorMaxTorque"] < 0.95 * stall:
        say("attenzione", "Il driver taglia la corrente: alla partenza passa il %d%% della coppia del motore."
            % round(100 * v["motorMaxTorque"] / stall))
    if r["slitta"]:
        say("attenzione", "Alla partenza le ruote slittano: i motori spingono più di quanto la moquette tenga.")
    if v["batteryVoltage"] > 1.2 * v["motorNominalVoltage"]:
        say("attenzione", "La batteria supera la tensione nominale dei motori (%s V contro %s V): si scaldano." % (
            _n(v["batteryVoltage"]), _n(v["motorNominalVoltage"])))
    sag = 1 - r["tensione"] / v["batteryVoltage"]
    if sag > 0.15:
        say("attenzione", "Alla partenza la batteria scende a %s V (-%d%%): controlla che la scheda resti accesa." % (
            _n(r["tensione"]), round(100 * sag)))
    if v["batteryResistance"] == 0:
        say("nota", "Resistenza della batteria a zero: la tensione non cala mai. Misurala e scrivila per vedere il calo vero.")
    if r["accelerazione"] > r["ribaltamento"]:
        say("errore", "Accelerando al massimo si ribalta: abbassa il baricentro (%s cm) o allarga le ruote." % _n(
            100 * v["centerOfMassHeight"]))
    # Line.
    if not v["lineSensorAngles"]:
        say("attenzione", "Nessun sensore di linea: il robot non si accorge di uscire.")
    elif r["margine_linea"] <= 0:
        say("errore", "Quando i sensori vedono la linea il corpo tocca già il muro: portali più in fuori.")
    elif r["velocita_linea"] < 0.98 * r["avanti"]:
        say("attenzione", "Vista la linea ha %s cm per fermarsi e a tutta velocità gliene servono %s: vicino ai bordi "
            "resta sotto %s m/s." % (_n(100 * r["margine_linea"]), _n(100 * r["frenata"]), _n(r["velocita_linea"])))
    # Ball.
    if not v["irSensorAngles"]:
        say("attenzione", "Nessun sensore IR: il robot non vede la palla.")
    elif r["ir"]["ciechi"]:
        say("attenzione", "L'anello IR è cieco verso %s." % ", ".join(
            "%d-%d°" % a if a[0] != a[1] else "%d°" % a[0] for a in r["ir"]["ciechi"][:4]))
    elif r["ir"]["portata"] < 0.6 * v["irRange"]:
        say("attenzione", "Verso %d° la palla si vede solo entro %s m: i sensori IR sono troppo distanti tra loro." % (
            r["ir"]["gradi"], _n(r["ir"]["portata"])))
    return out


# What the app and the terminal show: key, label, unit, digits, factor, which way is better.
ROWS = [
    ("avanti", "Velocità in avanti", "m/s", 2, 1, 1), ("lato", "Velocità di lato", "m/s", 2, 1, 1),
    ("rotazione", "Rotazione", "giri/s", 1, 1 / (2 * math.pi), 1),
    ("accelerazione", "Accelerazione da fermo", "m/s²", 1, 1, 1), ("metro", "Primo metro", "s", 2, 1, -1),
    ("frenata", "Frenata da tutta velocità", "cm", 0, 100, -1),
    ("margine_linea", "Spazio dopo aver visto la linea", "cm", 1, 100, 1),
    ("velocita_linea", "Velocità sicura vicino alla linea", "m/s", 2, 1, 1),
    ("corrente", "Corrente di spunto", "A", 1, 1, -1), ("tensione", "Tensione allo spunto", "V", 1, 1, 1),
    ("corrente_media", "Corrente media per finire un tempo", "A", 1, 1, 1),
    ("massa", "Massa", "g", 0, 1000, -1),
]


def main(argv=None):
    names = (sys.argv[1:] if argv is None else argv) or [robots.STANDARD]
    fields = robots.proto_fields()
    try:
        reports = [report(robots.load_config(n, fields, limits=False), fields) for n in names]
    except robots.UserError as e:
        print("ERRORE %s" % e)
        return 1
    print("%-38s%s" % ("", "".join("%14s" % n[:13] for n in names)))
    for key, label, unit, digits, factor, _ in ROWS:
        cells = [("—" if r.get(key) is None else _n(r[key] * factor, digits)) for r in reports]
        print("%-38s%s" % ("%s (%s)" % (label, unit), "".join("%14s" % c for c in cells)))
    for n, r in zip(names, reports):
        for text in r.get("errori", []) + ["%s: %s" % (a["livello"], a["testo"]) for a in r.get("avvisi", [])]:
            print("%s  %s" % (n, text))
    return 0


if __name__ == "__main__":
    sys.exit(main())
