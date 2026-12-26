"""RoboCupJunior Soccer Infrared 2027 rules for the automatic referee (docs/SPEC.md §6,
docs/regolamento/rules.adoc). Pure Python (standard library), no Webots: the Webots
supervisor (referee.py) feeds the positions in and carries the actions out, so every rule
can be unit tested (tests/unit/test_referee_rules.py).

Field frame: origin at the centre, +X towards the blue goal (SPEC §1). In the first half
the yellow team defends the yellow goal (-X); the teams swap at half time.
"""

import math
import random

# ---- Field (docs/SPEC.md §2), metres ---------------------------------------
HX, HY = 2.43 / 2, 1.82 / 2           # inner faces of the walls
WALL_H = 0.22
GOAL_MOUTH = 1.075                    # |x| of the goal mouth
GOAL_BACK = GOAL_MOUTH + 0.074        # |x| of the inside of the goal back
GOAL_HALF_W = 0.30
GOAL_H = 0.10                         # inside height of the goals (under the roof)
AREA_FRONT = 0.825                    # |x| of the front of the penalty areas (line included)
AREA_HALF_W = 0.40
AREA_R = 0.15
PUSH_LINE = 0.05                      # the pushing line runs this far inside the edge of the penalty area
CIRCLE_R = 0.30
NEUTRAL_SPOTS = [(0.0, 0.0), (0.645, 0.40), (0.645, -0.40), (-0.645, 0.40), (-0.645, -0.40)]
BALL_R = 0.0427 / 2

TEAMS = ("yellow", "blue")


def field_geometry():
    """The field as the app draws it (docs/ROADMAP.md fase 19), metres: from the constants
    above, so the drawing and the referee agree."""
    return {"hx": HX, "hy": HY, "goal_mouth": GOAL_MOUTH, "goal_back": GOAL_BACK, "goal_half_w": GOAL_HALF_W,
            "area_front": AREA_FRONT, "area_half_w": AREA_HALF_W, "area_r": AREA_R, "circle_r": CIRCLE_R,
            "neutral_spots": [list(p) for p in NEUTRAL_SPOTS], "ball_r": BALL_R}


CORNER_GAP = 0.03  # m between a robot put back in a corner and the white lines
# Events that interrupt the game: robots whose minute is over come back (rules 2027, out of bounds).
INTERRUPTIONS = ("pushing", "multiple_defense", "lack_of_progress", "goal_disallowed", "ball_out")
PUSH_COS = 0.3  # an opponent pushes a robot out if it is behind it, within ~72 deg of the way out

# ---- Referee knobs (docs/SPEC.md §6): the defaults, overridable from referee.py --
DEFAULTS = {
    "half_length": 600.0,        # s, [knob]
    "penalty_time": 60.0,        # s out of play after out of bounds or damage
    "lop_time": 10.0,            # s without progress before lack of progress, [knob]
    "lop_radius": 0.15,          # m: the ball staying within this is no progress
    "kickoff_delay": 1.0,        # s between placing the robots and the start signal
    "spot_clearance": 0.25,      # m: a neutral spot with a robot or the ball closer is occupied
    "contact_margin": 0.01,      # m added to radii to call two bodies in contact
    "max_goal_difference": 10,
    # Damaged robots (docs/ROADMAP.md fase 18):
    "flip_angle": 45.0,          # deg of tilt beyond which a robot is turned over, [knob]
    "flip_time": 1.0,            # s turned over before it is damaged, [knob]
    "still_time": 20.0,          # s without moving (not stuck to a robot) before it is damaged, [knob]
    "still_distance": 0.02,      # m: moving less is not moving, [knob]
    "still_turn": 10.0,          # deg: turning less is not moving, [knob]
    "repeat_count": 3,           # out of bounds (or multiple defenses) in repeat_window: damaged, [knob]
    "repeat_window": 60.0,       # s of repeat_count, [knob]
    "repair_time": 60.0,         # s a damaged robot needs before it may come back at a kick-off, [knob]
    "early_start_distance": 0.05,  # m a robot may move before the start signal of a kick-off, [knob]
    "early_start_turn": 30.0,    # deg a robot may turn before the start signal of a kick-off, [knob]
    "unstick_time": 5.0,         # s two robots stay stuck together before the referee parts them, [knob]
    "unstick_ball": 0.30,        # m: robots stuck with the ball this close are not parted, [knob]
    "unstick_gap": 0.02,         # m left between two robots parted, [knob]
    "team_damaged_goal": 30.0,   # s for each goal while a whole team is damaged at a kick-off, [knob]
    # Accuracy and fairness (docs/SPEC.md §6, "Arbitro personalizzabile"):
    "goal_tolerance": 0.02,      # m: the ball centre this close to its touching point on the back is a goal, [knob]
    "ball_out_margin": 0.03,     # m beyond the walls before the ball is out of the field, [knob]
    "pushed_out_nudge": 0.12,    # m a robot pushed out by an opponent is moved back into the field, [knob]
    "flip_contact_time": 1.0,    # s: touching an opponent this long before turning over = turned over by it, [knob]
    # Rules that can be switched off or changed (training, tests, local tournaments):
    "out_of_bounds": True,       # a wall touched or fully in a penalty area: out for penalty_time
    "pushed_out": True,          # out of bounds pushed by an opponent: no penalty
    "pushing": True,             # contact with a defender on its pushing line: ball to the furthest spot
    "pushing_again": 1.0,        # s apart before the same two robots, without the ball, push again, [knob]
    "multiple_defense": True,    # two robots of a team in a penalty area: the further moved away
    "multiple_defense_area": "own",  # only the "own" penalty area (rules) or "any" of the two
    "lack_of_progress": True,
    "unstick": True,             # robots stuck together parted by the referee
    "damage_flipped": True,
    "flipped_by_opponent": "right",  # turned over by an opponent: "right" it in place or "damage" it
    "damage_still": True,
    "damage_early_start": True,
    "damage_ball_out": True,
    "damage_repeated": True,     # repeated out of bounds / multiple defense
    "team_damaged_goals": True,  # goals while a whole team is damaged at a kick-off
    "all_out_kickoff": True,     # every robot of both teams out of play: neutral kick-off
    "disallow_goals": True,      # no goal as a result of pushing or scored by a robot out of bounds
}

# What each setting is, for the app's form and for checking a rules file (fase "arbitro
# personalizzabile"): key -> (group, label, kind, unit, min, max, help). kind: "float",
# "int", "bool" or a tuple of the allowed strings.
SETTINGS = {
    "half_length": ("Partita", "Durata di un tempo", "float", "s", 5, 3600, "Regolamento: 10 minuti."),
    "kickoff_delay": ("Partita", "Attesa prima del via", "float", "s", 0.1, 3600,
                      "Tra il posizionamento del calcio d'inizio e lo start."),
    "max_goal_difference": ("Partita", "Differenza reti massima", "int", "gol", 0, 100,
                            "Il risultato finale è tagliato a questa differenza (0: nessun taglio). Regolamento: 10."),
    "out_of_bounds": ("Fuori campo", "Fuori campo", "bool", "", None, None,
                      "Robot che tocca un muro o entra tutto nell'area di rigore: fuori per la penalità."),
    "penalty_time": ("Fuori campo", "Penalità", "float", "s", 0, 3600,
                     "Regolamento: almeno 1 minuto, poi rientra alla prima interruzione del gioco, in un angolo della sua metà."),
    "pushed_out": ("Fuori campo", "Spinto fuori", "bool", "", None, None,
                   "Nessuna penalità se un avversario lo ha spinto fuori (da dietro)."),
    "pushed_out_nudge": ("Fuori campo", "Spostamento dello spinto fuori", "float", "m", 0, 0.5,
                         "Quanto l'arbitro lo rimette dentro il campo."),
    "pushing": ("Area di rigore", "Spinta in area (pushing)", "bool", "", None, None,
                "Avversari a contatto, anche attraverso la palla, con il difensore sulla linea nera della spinta: "
                "palla al punto neutro più lontano."),
    "pushing_again": ("Area di rigore", "Nuova spinta dopo", "float", "s", 0, 60,
                      "Gli stessi due robot, lontani dalla palla, devono staccarsi per questo tempo."),
    "multiple_defense": ("Area di rigore", "Difesa multipla", "bool", "", None, None,
                         "Due robot di una squadra in area: il più lontano dalla palla va su un punto neutro."),
    "multiple_defense_area": ("Area di rigore", "Difesa multipla in", ("own", "any"), "", None, None,
                              "own: solo la propria (regolamento); any: qualsiasi area."),
    "disallow_goals": ("Area di rigore", "Annulla i gol irregolari", "bool", "", None, None,
                       "Nessun gol su spinta in area o segnato da un robot fuori campo."),
    "all_out_kickoff": ("Fuori campo", "Kick-off neutro se sono tutti fuori", "bool", "", None, None,
                        "Nessun robot in campo: si riparte dal centro."),
    "lack_of_progress": ("Mancanza di progresso", "Mancanza di progresso", "bool", "", None, None,
                         "Palla ferma: l'arbitro la sposta sul punto neutro libero più vicino."),
    "lop_time": ("Mancanza di progresso", "Tempo", "float", "s", 1, 3600, "Senza progresso per questo tempo."),
    "lop_radius": ("Mancanza di progresso", "Raggio", "float", "m", 0.01, 1,
                   "La palla che resta in questo cerchio non fa progresso."),
    "spot_clearance": ("Mancanza di progresso", "Punto neutro occupato entro", "float", "m", 0.05, 1,
                       "Un robot più vicino occupa il punto neutro."),
    "damage_flipped": ("Ribaltato", "Ribaltato", "bool", "", None, None,
                       "Inclinato oltre l'angolo per il tempo indicato."),
    "flip_angle": ("Ribaltato", "Angolo di ribaltamento", "float", "°", 5, 180, ""),
    "flip_time": ("Ribaltato", "Tempo ribaltato", "float", "s", 0, 3600, ""),
    "flipped_by_opponent": ("Ribaltato", "Ribaltato da un avversario", ("right", "damage"), "", None, None,
                            "right: l'arbitro lo rimette in piedi (regolamento: danneggiato solo se si ribalta da "
                            "solo); damage: danneggiato comunque."),
    "flip_contact_time": ("Ribaltato", "Contatto prima del ribaltamento", "float", "s", 0, 3600,
                          "Un contatto con un avversario fino a questo tempo prima conta come ribaltato da lui."),
    "damage_still": ("Robot fermo", "Fermo", "bool", "", None, None, "Non si muove (e non tocca robot)."),
    "still_time": ("Robot fermo", "Tempo fermo", "float", "s", 1, 3600, ""),
    "still_distance": ("Robot fermo", "Spostamento minimo", "float", "m", 0, 0.5, ""),
    "still_turn": ("Robot fermo", "Rotazione minima", "float", "°", 0, 180, ""),
    "damage_early_start": ("Altri danni", "Partito prima del via", "bool", "", None, None, ""),
    "early_start_distance": ("Altri danni", "Spostamento ammesso prima del via", "float", "m", 0, 0.5, ""),
    "early_start_turn": ("Altri danni", "Rotazione ammessa prima del via", "float", "°", 0, 180, ""),
    "damage_ball_out": ("Altri danni", "Palla fuori dal campo", "bool", "", None, None,
                        "L'ultimo robot che l'ha toccata è danneggiato."),
    "ball_out_margin": ("Altri danni", "Palla fuori oltre i muri di", "float", "m", 0, 0.5, ""),
    "damage_repeated": ("Altri danni", "Falli ripetuti", "bool", "", None, None,
                        "Troppi fuori campo o difese multiple in poco tempo."),
    "repeat_count": ("Altri danni", "Quante volte", "int", "", 2, 100, ""),
    "repeat_window": ("Altri danni", "In quanto tempo", "float", "s", 1, 3600, ""),
    "repair_time": ("Altri danni", "Tempo di riparazione", "float", "s", 0, 3600,
                    "Prima di poter rientrare a un calcio d'inizio."),
    "team_damaged_goals": ("Altri danni", "Gol se una squadra è tutta danneggiata", "bool", "", None, None, ""),
    "team_damaged_goal": ("Altri danni", "Un gol ogni", "float", "s", 1, 3600, "Regolamento: 30 s."),
    "unstick": ("Robot incastrati", "Separa i robot incastrati", "bool", "", None, None,
                "Lontano dalla palla, l'arbitro li allontana quanto basta."),
    "unstick_time": ("Robot incastrati", "Dopo", "float", "s", 0.5, 3600, ""),
    "unstick_ball": ("Robot incastrati", "Palla più lontana di", "float", "m", 0, 2, ""),
    "unstick_gap": ("Robot incastrati", "Spazio lasciato", "float", "m", 0, 0.2, ""),
    "goal_tolerance": ("Precisione", "Tolleranza del gol", "float", "m", 0, 0.05,
                       "Il centro della palla a questa distanza dal punto in cui tocca il fondo è gol."),
    "contact_margin": ("Precisione", "Margine di contatto", "float", "m", 0, 0.05,
                       "Aggiunto ai raggi per dire che due corpi si toccano."),
}

# Words of the choices in the app.
CHOICE_TEXT = {"any": "qualsiasi area", "own": "solo la propria", "right": "rimesso in piedi",
               "damage": "danneggiato"}

# A setting that means something only while a rule is on (the app greys it out otherwise).
REQUIRES = {
    "penalty_time": "out_of_bounds", "pushed_out": "out_of_bounds", "pushed_out_nudge": "pushed_out",
    "multiple_defense_area": "multiple_defense", "pushing_again": "pushing", "lop_time": "lack_of_progress", "lop_radius": "lack_of_progress",
    "flip_angle": "damage_flipped", "flip_time": "damage_flipped", "still_time": "damage_still",
    "still_distance": "damage_still", "still_turn": "damage_still", "early_start_distance": "damage_early_start",
    "early_start_turn": "damage_early_start", "repeat_count": "damage_repeated", "repeat_window": "damage_repeated",
    "team_damaged_goal": "team_damaged_goals", "unstick_time": "unstick", "unstick_ball": "unstick",
    "unstick_gap": "unstick",
}

# Ready-made sets of settings: only what differs from DEFAULTS (the official rules).
PRESETS = {
    "ufficiale": {"label": "Regolamento 2027", "help": "Le regole RoboCupJunior Soccer 2027, come in gara.",
                  "settings": {}},
    "allenamento": {"label": "Allenamento",
                    "help": "Regole vere ma penalità brevi e nessun danno per robot fermo: si gioca di più.",
                    "settings": {"penalty_time": 15.0, "repair_time": 15.0, "damage_still": False,
                                 "damage_repeated": False, "max_goal_difference": 0}},
    "solo_gol": {"label": "Solo gol", "help": "Nessun fallo: solo gol e mancanza di progresso. Per provare "
                 "una strategia d'attacco.",
                 "settings": {"out_of_bounds": False, "pushing": False, "multiple_defense": False,
                              "damage_flipped": False, "damage_still": False, "damage_early_start": False,
                              "damage_ball_out": False, "damage_repeated": False, "disallow_goals": False,
                              "max_goal_difference": 0}},
}


def check_setting(key, value):
    """The value of a setting, converted and checked against SETTINGS; ValueError otherwise."""
    if key not in SETTINGS:
        raise ValueError("impostazione dell'arbitro sconosciuta: %s" % key)
    _, label, kind, _, lo, hi, _ = SETTINGS[key]
    if isinstance(kind, tuple):
        if value not in kind:
            raise ValueError("%s (%s): deve essere uno tra %s" % (label, key, ", ".join(kind)))
        return value
    if kind == "bool":
        if not isinstance(value, bool):
            raise ValueError("%s (%s): deve essere vero o falso" % (label, key))
        return value
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value:
        raise ValueError("%s (%s): deve essere un numero" % (label, key))
    if kind == "int":
        if value != int(value):
            raise ValueError("%s (%s): deve essere un numero intero" % (label, key))
        value = int(value)
    else:
        value = float(value)
    if (lo is not None and value < lo) or (hi is not None and value > hi):
        raise ValueError("%s (%s): deve stare tra %g e %g" % (label, key, lo, hi))
    return value


def resolve(rules=None):
    """Settings of the referee from a rules file (dict): {"preset": "allenamento", "lop_time": 15,
    ...}: DEFAULTS, then the preset, then the single settings. ValueError for an unknown preset or
    setting or a value out of range."""
    rules = dict(rules or {})
    preset = rules.pop("preset", "ufficiale") or "ufficiale"
    if preset not in PRESETS:
        raise ValueError("preset dell'arbitro sconosciuto: %s (%s)" % (preset, ", ".join(PRESETS)))
    cfg = dict(DEFAULTS)
    for key, value in list(PRESETS[preset]["settings"].items()) + list(rules.items()):
        cfg[key] = check_setting(key, value)
    return cfg


def changed(cfg):
    """The settings of cfg that differ from the official rules (for the log)."""
    return {k: v for k, v in sorted(cfg.items()) if DEFAULTS.get(k) != v}


def describe_settings():
    """Everything the app needs to draw the form of the referee settings (JSON)."""
    return {"defaults": dict(DEFAULTS),
            "presets": {k: {"label": p["label"], "help": p["help"], "settings": dict(p["settings"])}
                        for k, p in PRESETS.items()},
            "settings": [{"key": k, "group": g, "label": lab, "unit": unit, "min": lo, "max": hi, "help": h,
                          "kind": "choice" if isinstance(kind, tuple) else kind,
                          "choices": [[c, CHOICE_TEXT.get(c, c)] for c in kind] if isinstance(kind, tuple) else None,
                          "requires": REQUIRES.get(k)}
                         for k, (g, lab, kind, unit, lo, hi, h) in SETTINGS.items()]}


# Words of the on-screen texts, in Italian as the app (fase 22).
TEAM_TEXT = {"yellow": "GIALLI", "blue": "BLU"}
OUT_TEXT = {"wall": "muro", "penalty_area": "area di rigore"}
DAMAGE_TEXT = {"flipped": "ribaltato", "still": "fermo da troppo", "early_start": "partito prima del via",
               "ball_out": "palla fuori dal campo", "repeated_out_of_bounds": "troppe uscite",
               "repeated_multiple_defense": "troppe difese multiple", "referee": "deciso dall'arbitro"}


DISALLOW_TEXT = {"pushing": "spinta in area", "out_of_bounds": "robot fuori campo"}


def describe(event):
    """Short text of an event for the on-screen overlay and the app (live.json), or None if
    not worth showing."""
    kind = event.get("event")
    robot = event.get("robot", "")
    team = event.get("team")
    team_text = TEAM_TEXT.get(team, str(team or "").upper())
    reason = event.get("reason")
    robots = " / ".join(event.get("robots", []))
    texts = {
        "goal": "GOL DEI %s" % team_text,
        "out_of_bounds": "FUORI %s%s" % (robot, " (%s)" % OUT_TEXT.get(reason, reason) if reason else ""),
        "pushed_out": "%s SPINTO FUORI DA %s" % (robot, event.get("by", "")),
        "damaged": "%s DANNEGGIATO%s" % (robot, " (%s)" % DAMAGE_TEXT.get(reason, reason) if reason else ""),
        "team_damaged": "%s TUTTI DANNEGGIATI: 1 GOL OGNI %d s" % (team_text, event.get("every", 30)),
        "unstuck": "STACCATI %s" % robots,
        "early_start": "%s PARTITO PRIMA DEL VIA" % robot,
        "paused": "PAUSA",
        "resumed": "SI RIPRENDE",
        "robot_return": "%s RIENTRA" % robot,
        "multiple_defense": "DIFESA MULTIPLA %s" % robot,
        "pushing": "SPINTA %s" % robots,
        "goal_disallowed": "GOL ANNULLATO AI %s (%s)" % (team_text, DISALLOW_TEXT.get(reason, reason)),
        "righted": "%s RIMESSO IN PIEDI" % robot,
        "lack_of_progress": "MANCANZA DI PROGRESSO",
        "ball_out": "PALLA FUORI",
        "half_time": "FINE DEL PRIMO TEMPO",
        "match_end": "FINE DELLA PARTITA",
        "kickoff": "CALCIO D'INIZIO %s" % ("NEUTRO" if team is None else team_text),
        "try_end": "PROVA %s %s" % (event.get("try"), "RIUSCITA" if event.get("ok") else "FALLITA"),
    }
    return texts.get(kind)


def drifted(x, y, yaw, to_x, to_y, to_yaw, max_shift=0.01, max_turn=0.17):
    """True when the pose (x, y, yaw) is more than max_shift (m) or max_turn (rad) away from
    the target pose. The referee puts a robot out of play back on its waiting spot only then:
    moving it every step costs more than all the rest of the referee."""
    turn = abs((yaw - to_yaw + math.pi) % (2 * math.pi) - math.pi)
    return math.hypot(x - to_x, y - to_y) > max_shift or turn > max_turn


def other(team):
    return "blue" if team == "yellow" else "yellow"


def area_sdf(x, y, side, inset=0.0):
    """Signed distance to the penalty area in front of the goal at side * X (rounded front
    corners), negative inside. inset: the same shape that much smaller at the front and at the
    sides (PUSH_LINE: what the pushing line encloses)."""
    u, ay = side * x, abs(y)
    front, half_w = AREA_FRONT + inset, AREA_HALF_W - inset
    qu, qy = max(front - u, u - GOAL_MOUTH), ay - half_w
    if qu > 0 and qy > 0 and u > GOAL_MOUTH:
        return math.hypot(qu, qy)  # beyond a square back corner: the distance to the corner
    d = max(qu, qy)
    cu, cy = AREA_FRONT + AREA_R, AREA_HALF_W - AREA_R
    if u < cu and ay > cy:
        d = max(d, math.hypot(u - cu, ay - cy) - AREA_R + inset)
    return d


CORNER_ANGLES = tuple(math.radians(15 + 30 * k) for k in range(12))
INNER = math.cos(math.radians(15))  # inner radius / outer radius of a regular 12-gon
EPS = 1e-9


class Robot:
    """A robot as the referee sees it: footprint = regular 12-sided body with its corners
    on a circle of `radius` (IcaroRobot), turned by `yaw`.

    The rules ask the same questions several times a step: the corners are kept until the pose
    changes, and a robot whose centre is farther than `radius` from an area or a wall is answered
    without them (area_sdf is a distance, so no corner can be on the other side)."""

    def __init__(self, name, team, x=0.0, y=0.0, yaw=0.0, radius=0.1085, tilt=0.0):
        self.name, self.team = name, team
        self.x, self.y, self.yaw, self.radius = x, y, yaw, radius
        self.tilt = tilt  # rad between the robot's up axis and the vertical
        self._corners_of, self._corners = None, None

    def corners(self):
        key = (self.x, self.y, self.yaw, self.radius)
        if key != self._corners_of:
            self._corners_of = key
            self._corners = tuple((self.x + self.radius * math.cos(self.yaw + a),
                                   self.y + self.radius * math.sin(self.yaw + a)) for a in CORNER_ANGLES)
        return self._corners

    def inner_radius(self):
        return self.radius * INNER

    def touches_wall(self, tolerance=0.001):
        if abs(self.x) + self.radius < HX - tolerance - EPS and abs(self.y) + self.radius < HY - tolerance - EPS:
            return False
        return any(abs(cx) > HX - tolerance or abs(cy) > HY - tolerance for cx, cy in self.corners())

    def fully_in_area(self, side):
        d = area_sdf(self.x, self.y, side)
        if d > self.radius + EPS:
            return False
        if d < -self.radius - EPS:
            return True
        return all(area_sdf(cx, cy, side) <= 0 for cx, cy in self.corners())

    def partly_in_area(self, side, inset=0.0):
        d = area_sdf(self.x, self.y, side, inset)
        if d > self.radius + EPS:
            return False
        return any(area_sdf(cx, cy, side, inset) < 0 for cx, cy in self.corners()) or d < self.inner_radius()

    def on_push_line(self, side):
        """It reaches the pushing line of the penalty area at side * X."""
        return self.partly_in_area(side, PUSH_LINE)

    def distance(self, x, y):
        return math.hypot(self.x - x, self.y - y)


class Ball:
    def __init__(self, x=0.0, y=0.0, z=BALL_R):
        self.x, self.y, self.z = x, y, z


class Match:
    """State of a 2 v 2 match. Call step() every simulation step with the positions of the
    robots on the field and of the ball; it returns (events, actions):
    - events: dicts for the JSON log, e.g. {"event": "goal", "team": "yellow", ...};
    - actions for the supervisor:
        {"do": "signal", "value": "start" | "stop"}   (robots out of play always see "stop")
        {"do": "place_ball", "x", "y"}
        {"do": "place_robot", "robot", "x", "y", "yaw"}
        {"do": "remove_robot", "robot"}        (out of play: park it outside the field)
        {"do": "restart_controllers"}           (half time: robots set up again)
        {"do": "end"}
    Robots out of bounds come back in a corner at the first interruption after their minute.
    A robot out of bounds while touching an opponent is "pushed out" (rules): no penalty,
    it is nudged back towards the centre.
    The human referee (app, control.json) calls pause(), resume(), neutral_kickoff() and
    deem_damaged(), which return (events, actions) too.
    Phases: start, kickoff (robots placed, waiting for the start signal), play, waiting (a
    whole team damaged at a kick-off), paused, finished.
    """

    def __init__(self, robots, seed=None, **config):
        unknown = set(config) - set(DEFAULTS)
        if unknown:
            raise ValueError("unknown referee settings: %s" % ", ".join(sorted(unknown)))
        self.cfg = dict(DEFAULTS, **{k: check_setting(k, v) for k, v in config.items()})
        self.robots = {r.name: r for r in robots}
        self.score = {team: 0 for team in TEAMS}
        self.half = 1
        self.half_start = 0.0
        # Coin toss for the first kick-off (rules: pre-match meeting); yellow without a seed.
        self.first_kickoff = random.Random(seed).choice(TEAMS) if seed is not None else "yellow"
        self.penalties = {}          # robot name -> time it may come back
        self.damaged = {}            # robot name -> time its repair ends (back at a kick-off)
        self.last_touch = None       # robot that touched the ball last
        self.phase = "start"
        self.kickoff_team = None
        self.kickoff_neutral = False
        self.start_at = 0.0
        self.lop_anchor = None       # (t, x, y) where the ball stood still since
        self.lop_spot = None         # spot used by the last lack of progress
        self.fouls = {}              # robot name -> {"out_of_bounds": [t...], "multiple_defense": [t...]}
        self.still = {}              # robot name -> (t, x, y, yaw) where it stands since t
        self.flipped = {}            # robot name -> time it turned over
        self.stuck = {}              # (name, name) -> (t, ax, ay, bx, by): touching since t
        self.kickoff_spots = {}      # robot name -> (x, y, yaw) where the kick-off put it
        self.wait = None             # whole team damaged at a kick-off: {"since", "goals"}
        self.paused_from, self.pause_at = None, 0.0
        self.contact = {}            # robot name -> last time it touched an opponent
        self.pushed = {}             # (defender, attacker) -> last time in a contact already called pushing
        self.out_with_ball = None    # robot that went out of bounds on the ball, nobody touched it since
        self.interrupted = False     # the referee stopped the game: robots may come back
        self._ball_trail = []        # the ball in the last two steps of play: [(x, y, z)]

    # ---- Sides --------------------------------------------------------------
    def defended_side(self, team):
        """-1 if the team defends the goal at -X (yellow goal), +1 otherwise."""
        first = -1 if team == "yellow" else 1
        return first if self.half == 1 else -first

    def on_field(self):
        return [r for r in self.robots.values() if r.name not in self.penalties]

    def members(self, team):
        return sorted(r.name for r in self.robots.values() if r.team == team)

    # ---- Neutral spots ------------------------------------------------------
    def _occupied(self, spot, ball, moving=None):
        """A spot is occupied by a robot near it; when a robot is to be placed (`moving`),
        also by the ball."""
        sx, sy = spot
        near = self.cfg["spot_clearance"]
        if moving is not None and math.hypot(ball.x - sx, ball.y - sy) < near:
            return True
        return any(r.distance(sx, sy) < near for r in self.on_field() if r.name != moving)

    def _free_spots(self, ball, moving=None):
        free = [s for s in NEUTRAL_SPOTS if not self._occupied(s, ball, moving)]
        return free or list(NEUTRAL_SPOTS)

    def furthest_spot(self, ball, moving=None):
        """Furthest unoccupied neutral spot from the ball, for the ball (moving=None) or for
        the robot named `moving`."""
        return max(self._free_spots(ball, moving), key=lambda s: math.hypot(s[0] - ball.x, s[1] - ball.y))

    def nearest_spot(self, ball, exclude=None):
        """Nearest unoccupied neutral spot from the ball, for the ball."""
        spots = [s for s in self._free_spots(ball) if s != exclude] or self._free_spots(ball)
        return min(spots, key=lambda s: math.hypot(s[0] - ball.x, s[1] - ball.y))

    def corner_spot(self, robot, ball):
        """Where a robot comes back after out of bounds: (x, y, yaw) in the corner of its own half
        further from the ball, off the white lines, facing its own goal. With both corners taken,
        further along the long sides."""
        side = self.defended_side(robot.team)
        x0 = GOAL_MOUTH - robot.radius - CORNER_GAP
        y0 = HY - (HX - GOAL_MOUTH) - robot.radius - CORNER_GAP  # the line is as wide on every side
        spots = []
        for k in range(4):
            row = [(side * (x0 - k * self.cfg["spot_clearance"]), y) for y in (y0, -y0)]
            row.sort(key=lambda s: -math.hypot(s[0] - ball.x, s[1] - ball.y))
            spots += row
        x, y = next((s for s in spots if not self._occupied(s, ball, robot.name)), spots[0])
        return x, y, math.atan2(-y, side * GOAL_MOUTH - x)

    def _clear_place(self, robot, x, y, ball, back=(0.0, 0.0)):
        """The place nearest to (x, y) where `robot` fits: inside the walls, not fully in an area,
        off the other robots and the ball, and at least half of `back` (m, a vector) away from where
        the robot is, that way. Two bodies put one into the other are thrown apart, and
        slow Webots down a hundred times until they are."""
        gap = self.cfg["contact_margin"] + self.cfg["unstick_gap"]
        x0, y0, (bx, by) = robot.x, robot.y, back
        others = [(o.x, o.y, o.radius) for o in self.on_field() if o is not robot] + [(ball.x, ball.y, BALL_R)]

        def fits(px, py):
            return ((px - x0) * bx + (py - y0) * by >= (bx * bx + by * by) / 2 - EPS
                    and all(math.hypot(px - ox, py - oy) >= robot.radius + r + gap - EPS for ox, oy, r in others)
                    and all(area_sdf(px, py, side) > -robot.radius for side in (-1, 1)))

        first = _inside(x, y, robot.radius)
        if fits(*first):
            return first
        for ring in range(1, 41):  # up to 80 cm away
            for k in range(24):
                a = math.radians(15 * k)
                px, py = x + 0.02 * ring * math.cos(a), y + 0.02 * ring * math.sin(a)
                if (px, py) == _inside(px, py, robot.radius) and fits(px, py):
                    return px, py
        return first

    # ---- Kick-off -----------------------------------------------------------
    def kickoff_positions(self, team, kicking, neutral=False):
        """Two positions in the team's own half, facing the opponent goal. The team not
        kicking off (and everybody at a neutral kick-off) stays outside the centre circle."""
        side = self.defended_side(team)
        yaw = 0.0 if side < 0 else math.pi
        first = 0.25 if kicking and not neutral else CIRCLE_R + 0.16
        return [(side * first, 0.0, yaw), (side * 0.75, 0.0, yaw)]

    def _ready(self, name, t):
        """A robot out of play may come back at a kick-off: always after out of bounds, after
        damage only once repaired (rules: if ready and fully functional)."""
        return t >= self.damaged.get(name, t)

    def _damaged_teams(self):
        """Teams with every robot out of play at a kick-off (all damaged: the others came back)."""
        return [team for team in TEAMS if all(n in self.penalties for n in self.members(team))]

    def _kickoff(self, t, team, neutral=False):
        events = [{"event": "kickoff", "team": None if neutral else team}]
        actions = [{"do": "signal", "value": "stop"}, {"do": "place_ball", "x": 0.0, "y": 0.0}]
        back = sorted(n for n in self.penalties if self._ready(n, t))
        if back:
            events.append({"event": "robots_return", "robots": back})
            for name in back:  # rules: back at a kick-off
                del self.penalties[name]
                self.damaged.pop(name, None)
        self.kickoff_spots = {}
        for name in TEAMS:
            for robot, (x, y, yaw) in zip(self.members(name), self.kickoff_positions(name, name == team, neutral)):
                if robot in self.penalties:
                    continue  # still being repaired
                self.kickoff_spots[robot] = (x, y, yaw)
                actions.append({"do": "place_robot", "robot": robot, "x": x, "y": y, "yaw": yaw})
        self.kickoff_team, self.kickoff_neutral = team, neutral
        self.lop_anchor = None
        self.last_touch = None
        self.contact.clear()
        self.pushed.clear()
        self.out_with_ball, self.interrupted = None, False
        self._ball_trail = []
        self.still.clear()
        self.flipped.clear()
        self.stuck.clear()
        out = self._damaged_teams() if self.cfg["team_damaged_goals"] else []
        if out:
            # Rules: both robots of a team damaged at a kick-off: play waits, the other team
            # scores a goal every team_damaged_goal seconds until one of them is back.
            if self.phase != "waiting":  # a kick-off again while waiting goes on counting
                self.wait = {"since": t, "goals": 0}
            self.phase = "waiting"
            every = self.cfg["team_damaged_goal"]
            events += [{"event": "team_damaged", "team": k, "every": every} for k in out]
        else:
            self.phase, self.start_at = "kickoff", t + self.cfg["kickoff_delay"]
        return events, actions

    def _waiting(self, t):
        """Phase waiting: a goal every team_damaged_goal s to the team on the field; the
        kick-off as soon as a robot of the damaged team is repaired."""
        events = []
        # Only a robot that may come back (_ready, as _kickoff decides): with penalty_time
        # shorter than repair_time an expired penalty alone would restart the kick-off on
        # every step and never award the goals.
        if any(self._ready(n, t) for n in self.penalties):
            events, actions = self._kickoff(t, self.kickoff_team, self.kickoff_neutral)
            return events, actions
        out = self._damaged_teams()
        if len(out) > 1:
            self.wait["since"] = t  # nobody to give goals to: the count starts with the first one back
        if len(out) == 1:
            scorer = other(out[0])
            due = int((t - self.wait["since"]) // self.cfg["team_damaged_goal"])
            while self.wait["goals"] < due:
                self.wait["goals"] += 1
                self.score[scorer] += 1
                events.append({"event": "goal", "team": scorer, "reason": "team_damaged", "score": dict(self.score)})
        return events, []

    def _early_start(self, t):
        """Kick-off: a robot that moves before the start signal is removed and damaged."""
        events, actions = [], []
        if not self.cfg["damage_early_start"]:
            return events, actions
        for name, (x, y, yaw) in sorted(self.kickoff_spots.items()):
            robot = self.robots[name]
            if name in self.penalties:
                continue
            if (robot.distance(x, y) > self.cfg["early_start_distance"]
                    or abs(_angle(robot.yaw - yaw)) > math.radians(self.cfg["early_start_turn"])):
                ev, ac = self._damage(t, robot, "early_start")
                events += ev
                actions += ac
        return events, actions

    # ---- The human referee (app) ----------------------------------------------
    def pause(self, t):
        """Interruption of the game: every robot stops where it is, the clock stops."""
        if self.phase not in ("kickoff", "play", "waiting"):
            return [], []
        self.paused_from, self.pause_at, self.phase = self.phase, t, "paused"
        return [{"event": "paused"}], [{"do": "signal", "value": "stop"}]

    def _unpause(self, t):
        """The time spent paused does not count: every timer moves on by it."""
        dt = t - self.pause_at
        self.half_start += dt
        self.start_at += dt
        for timers in (self.penalties, self.damaged, self.pushed):
            for name in timers:
                timers[name] += dt
        if self.wait:
            self.wait["since"] += dt
        self.lop_anchor = None
        self._ball_trail = []
        self.still.clear()
        self.flipped.clear()
        self.stuck.clear()
        self.phase = self.paused_from

    def resume(self, t):
        """Go on from the situation in which the game was stopped."""
        if self.phase != "paused":
            return [], []
        self._unpause(t)
        self.interrupted = True
        actions = [{"do": "signal", "value": "start"}] if self.phase == "play" else []
        return [{"event": "resumed"}], actions

    def neutral_kickoff(self, t):
        """A neutral kick-off (also to resume a paused game)."""
        if self.phase in ("start", "finished"):
            return [], []
        if self.phase == "paused":
            self._unpause(t)
        return self._kickoff(t, None, neutral=True)

    def deem_damaged(self, t, name):
        """The referee deems a robot on the field damaged."""
        robot = self.robots.get(name)
        if robot is None or name in self.penalties or self.phase in ("start", "finished"):
            return [], []
        return self._damage(t, robot, "referee")

    # ---- What the app shows ---------------------------------------------------
    def clock(self, t):
        """Seconds left in the half; the clock stops during a pause."""
        if self.phase == "start":
            return self.cfg["half_length"]
        now = self.pause_at if self.phase == "paused" else t
        return max(0.0, self.cfg["half_length"] - (now - self.half_start))

    def snapshot(self, t, ball):
        """The state of the match for the app's live view (referee.py --live, fase 19)."""
        return {"t": round(t, 3), "half": self.half, "phase": self.phase, "clock": round(self.clock(t), 1),
                "score": dict(self.score), "ball": [round(ball.x, 4), round(ball.y, 4)],
                "robots": [{"name": r.name, "team": r.team, "x": round(r.x, 4), "y": round(r.y, 4),
                            "yaw": round(r.yaw, 3), "radius": r.radius, "out": r.name in self.penalties,
                            "damaged": r.name in self.damaged}
                           for r in self.robots.values()]}

    # ---- Main step ----------------------------------------------------------
    def _clock(self, t):
        """Half time and end of the match, or None."""
        if t - self.half_start < self.cfg["half_length"]:
            return None
        if self.half == 1:
            self.half, self.half_start = 2, t
            # Half time: five minutes for the teams, every robot comes back repaired.
            self.damaged.clear()
            self.fouls.clear()
            ev, ac = self._kickoff(t, other(self.first_kickoff))
            return ([{"event": "half_time", "half": 1, "score": dict(self.score)}] + ev,
                    [{"do": "restart_controllers"}] + ac)
        self.phase = "finished"
        return ([{"event": "match_end", "score": self._final_score()}],
                [{"do": "signal", "value": "stop"}, {"do": "end"}])

    def step(self, t, ball):
        """Positions of the robots must be updated in self.robots before calling."""
        if self.phase in ("finished", "paused"):
            return [], []
        if self.phase == "start":
            events, actions = self._kickoff(t, self.first_kickoff)
            return [{"event": "match_start", "half_length": self.cfg["half_length"],
                     "first_kickoff": self.first_kickoff, "rules": changed(self.cfg)}] + events, actions
        if self.phase == "kickoff":
            events, actions = self._early_start(t)
            if t >= self.start_at:
                self.phase = "play"
                return events + [{"event": "play"}], actions + [{"do": "signal", "value": "start"}]
            return events, actions
        clock = self._clock(t)
        if clock:
            return clock
        if self.phase == "waiting":
            return self._waiting(t)
        events, actions = self._play(t, ball)
        if self.phase != "play":
            return events, actions
        for a in actions:
            if a["do"] == "place_ball":
                ball = Ball(a["x"], a["y"])
                self.out_with_ball = None
        # Rules: after the minute a robot out of bounds comes back at the next interruption.
        if self.interrupted or any(e["event"] in INTERRUPTIONS for e in events):
            self.interrupted = False
            for name in self._served(t):
                ev, ac = self._return(name, *self.corner_spot(self.robots[name], ball))
                events += ev
                actions += ac
        # Rules: every robot of both teams out of the field: neutral kick-off.
        if (self.cfg["all_out_kickoff"] and not self.on_field() and all(self.members(k) for k in TEAMS)
                and (self.cfg["team_damaged_goals"] or any(self._ready(n, t) for n in self.penalties))):
            ev, ac = self._kickoff(t, None, neutral=True)
            events += ev
            actions += ac
        return events, actions

    def _served(self, t):
        """Robots out of bounds whose minute is over: they wait for an interruption."""
        return sorted(n for n, until in self.penalties.items() if t >= until and n not in self.damaged)

    def _return(self, name, x, y, yaw):
        """The robot `name` back on the field."""
        del self.penalties[name]
        self.damaged.pop(name, None)
        self.still.pop(name, None)
        robot = self.robots[name]
        robot.x, robot.y, robot.yaw, robot.tilt = x, y, yaw, 0.0
        return ([{"event": "robot_return", "robot": name, "spot": [round(x, 4), round(y, 4)]}],
                [{"do": "place_robot", "robot": name, "x": x, "y": y, "yaw": yaw}])

    def _play(self, t, ball):
        """A step of play: the rules, in the order the referee calls them."""
        events, actions = [], []
        self._track_touch(ball)
        self._track_contacts(t)
        cfg = self.cfg

        # Goal: the ball under the roof touches the back of a goal, or bounced off it between
        # two steps; a ball on the roof is no goal. Not granted as a result of pushing or with
        # scored by a robot out of bounds (rules: scoring, pushing, out of bounds).
        goal_side = self._goal_side(ball)
        placed = False
        if goal_side:
            conceding = next(team for team in TEAMS if self.defended_side(team) == goal_side)
            scorer = other(conceding)
            reason = self._disallowed(t, scorer, ball)
            if reason is None:
                self.score[scorer] += 1
                goal = {"event": "goal", "team": scorer, "goal": "blue" if goal_side > 0 else "yellow",
                        "last_touch": self.last_touch, "score": dict(self.score)}
                ev, ac = self._kickoff(t, conceding)  # resets last_touch: build the event first
                return [goal] + ev, ac
            spot = self.furthest_spot(ball) if reason == "pushing" else self.nearest_spot(ball)
            events.append({"event": "goal_disallowed", "team": scorer, "reason": reason,
                           "last_touch": self.last_touch, "spot": list(spot)})
            actions.append({"do": "place_ball", "x": spot[0], "y": spot[1]})
            self.lop_anchor = None
            placed = True

        # Ball out of the field (beyond the walls, or over them): the robot that moved it there
        # is damaged. A ball lobbed high inside the field is still in play.
        margin = cfg["ball_out_margin"]
        over_wall = ball.z > WALL_H + BALL_R and (abs(ball.x) > HX - BALL_R or abs(ball.y) > HY - BALL_R)
        if not placed and (abs(ball.x) > HX + margin or abs(ball.y) > HY + margin or over_wall):
            spot = self.nearest_spot(ball)
            events.append({"event": "ball_out", "robot": self.last_touch, "spot": list(spot)})
            actions.append({"do": "place_ball", "x": spot[0], "y": spot[1]})
            if cfg["damage_ball_out"] and self.last_touch and self.last_touch not in self.penalties:
                ev, ac = self._damage(t, self.robots[self.last_touch], "ball_out")
                events += ev
                actions += ac
            self.lop_anchor = None
            self._ball_trail = []
            return events, actions

        # Damaged robots, repaired: furthest free spot, facing their goal. The ones out of bounds
        # wait for an interruption (step).
        for name in sorted(n for n, until in self.penalties.items() if t >= until and n in self.damaged):
            sx, sy = self.furthest_spot(ball, moving=name)
            yaw = math.pi if self.defended_side(self.robots[name].team) < 0 else 0.0
            ev, ac = self._return(name, sx, sy, yaw)
            events += ev
            actions += ac

        # Damaged: turned over, or not moving at all.
        for rule in (self._turned_over, self._not_moving):
            ev, ac = rule(t)
            events += ev
            actions += ac

        # Out of bounds: a wall touched or completely inside a penalty area.
        for robot in self.on_field() if cfg["out_of_bounds"] else []:
            reason = self._out_reason(robot)
            if not reason:
                continue
            pusher = self._pusher(robot, reason)
            if pusher:
                # Rules: pushed out by an opponent, no penalty; nudged back into the field,
                # away from the wall or the area, beside the opponent that is there.
                nx, ny = self._out_normal(robot, reason)
                back = -nx * cfg["pushed_out_nudge"], -ny * cfg["pushed_out_nudge"]
                robot.x, robot.y = self._clear_place(robot, robot.x + back[0], robot.y + back[1], ball, back)
                self.still.pop(robot.name, None)
                events.append({"event": "pushed_out", "robot": robot.name, "by": pusher.name, "reason": reason})
                actions.append({"do": "place_robot", "robot": robot.name, "x": robot.x, "y": robot.y,
                                "yaw": robot.yaw})
            else:
                if self.last_touch == robot.name and self._touching_ball(robot, ball):
                    self.out_with_ball = robot.name
                ev, ac = self._penalize(t, robot, "out_of_bounds", reason)
                # Where it happened, for whoever debugs the strategy from the log.
                ev[0]["x"], ev[0]["y"] = round(robot.x, 3), round(robot.y, 3)
                if reason == "penalty_area":
                    ev[0]["area"] = "own" if robot.fully_in_area(self.defended_side(robot.team)) else "opponent"
                events += ev + self._repeated(t, robot, "out_of_bounds")
                actions += ac

        # Pushing first, then multiple defense (SPEC §6).
        if not placed:
            ev, ac = self._pushing(t, ball)
            events += ev
            actions += ac
            placed = bool(ac)
        ev, ac = self._multiple_defense(t, ball)
        events += ev
        actions += ac
        moved = bool(ac)
        ev, ac = self._unstick(t, ball)
        events += ev
        actions += ac

        # Lack of progress: the ball has not left a small circle for lop_time seconds.
        if not moved and not placed:
            ev, ac = self._lack_of_progress(t, ball)
            events += ev
            actions += ac
            placed = bool(ac)
        # Where the ball was in the last steps, to see it bounce off the back of a goal.
        self._ball_trail = [] if placed else (self._ball_trail + [(ball.x, ball.y, ball.z)])[-2:]
        return events, actions

    # ---- Rules --------------------------------------------------------------
    def _touching(self, a, b):
        return a.distance(b.x, b.y) < a.radius + b.radius + self.cfg["contact_margin"]

    def _touching_ball(self, robot, ball):
        return robot.distance(ball.x, ball.y) < robot.radius + BALL_R + self.cfg["contact_margin"]

    def _track_touch(self, ball):
        touching = [r for r in self.on_field() if self._touching_ball(r, ball)]
        if touching:
            self.last_touch = min(touching, key=lambda r: r.distance(ball.x, ball.y)).name
            self.out_with_ball = None

    def _penalize(self, t, robot, event, reason=None):
        self.penalties[robot.name] = t + self.cfg["penalty_time"]
        ev = {"event": event, "robot": robot.name, "team": robot.team, "until": round(self.penalties[robot.name], 3)}
        if reason:
            ev["reason"] = reason
        self.still.pop(robot.name, None)
        self.flipped.pop(robot.name, None)
        return [ev], [{"do": "remove_robot", "robot": robot.name}]

    def _damage(self, t, robot, reason):
        """Damaged: out of play like out of bounds, and back at a kick-off only once repaired."""
        self.damaged[robot.name] = t + self.cfg["repair_time"]
        return self._penalize(t, robot, "damaged", reason)

    def _repeated(self, t, robot, foul):
        """Rules: a robot that continually goes out of bounds, or into a multiple defense,
        is damaged: repeat_count times within repeat_window s. Events of the damage (the
        caller has already taken the robot out of play, or does it)."""
        if not self.cfg["damage_repeated"]:
            return []
        times = self.fouls.setdefault(robot.name, {}).setdefault(foul, [])
        times[:] = [x for x in times if t - x < self.cfg["repeat_window"]] + [t]
        if len(times) < self.cfg["repeat_count"]:
            return []
        times.clear()
        self.damaged[robot.name] = t + self.cfg["repair_time"]
        return [{"event": "damaged", "robot": robot.name, "team": robot.team, "reason": "repeated_" + foul,
                 "until": round(self.penalties.get(robot.name, t + self.cfg["penalty_time"]), 3)}]

    def _turned_over(self, t):
        events, actions = [], []
        for robot in self.on_field():
            if robot.tilt <= math.radians(self.cfg["flip_angle"]):
                self.flipped.pop(robot.name, None)
                continue
            since = self.flipped.setdefault(robot.name, t)
            if t - since < self.cfg["flip_time"]:
                continue
            last = self.contact.get(robot.name)
            if (self.cfg["flipped_by_opponent"] == "right" and last is not None
                    and last >= since - self.cfg["flip_contact_time"]):
                # Rules: damaged if it turns over on its own accord; turned over by an
                # opponent, the referee puts it back on its wheels where it is.
                self.flipped.pop(robot.name, None)
                self.still.pop(robot.name, None)
                robot.x, robot.y = _inside(robot.x, robot.y, robot.radius)
                robot.tilt = 0.0
                events.append({"event": "righted", "robot": robot.name, "team": robot.team})
                actions.append({"do": "place_robot", "robot": robot.name, "x": robot.x, "y": robot.y,
                                "yaw": robot.yaw})
                continue
            if not self.cfg["damage_flipped"]:
                continue
            ev, ac = self._damage(t, robot, "flipped")
            events += ev
            actions += ac
        return events, actions

    def _not_moving(self, t):
        """A robot that has not moved (still_distance, still_turn) for still_time s is damaged
        (rules: unable to move), unless it is stuck to another robot."""
        events, actions = [], []
        if not self.cfg["damage_still"]:
            return events, actions
        for robot in self.on_field():
            anchor = self.still.get(robot.name)
            if anchor is None or (robot.distance(anchor[1], anchor[2]) > self.cfg["still_distance"]
                                  or abs(_angle(robot.yaw - anchor[3])) > math.radians(self.cfg["still_turn"])):
                self.still[robot.name] = (t, robot.x, robot.y, robot.yaw)
                continue
            if t - anchor[0] < self.cfg["still_time"]:
                continue
            if any(self._touching(robot, o) for o in self.on_field() if o is not robot):
                continue
            ev, ac = self._damage(t, robot, "still")
            events += ev
            actions += ac
        return events, actions

    def _unstick(self, t, ball):
        """Rules: the referee pulls apart two robots stuck together, if the ball is not
        disputed near them, just enough for them to move freely again."""
        events, actions = [], []
        if not self.cfg["unstick"]:
            return events, actions
        robots = self.on_field()
        for i, a in enumerate(robots):
            for b in robots[i + 1:]:
                key = (a.name, b.name)
                if (not self._touching(a, b) or a.distance(ball.x, ball.y) < self.cfg["unstick_ball"]
                        or b.distance(ball.x, ball.y) < self.cfg["unstick_ball"]):
                    self.stuck.pop(key, None)
                    continue
                since = self.stuck.get(key)
                if since is None or a.distance(since[1], since[2]) > self.cfg["still_distance"] \
                        or b.distance(since[3], since[4]) > self.cfg["still_distance"]:
                    self.stuck[key] = (t, a.x, a.y, b.x, b.y)
                    continue
                if t - since[0] < self.cfg["unstick_time"]:
                    continue
                del self.stuck[key]
                d = a.distance(b.x, b.y)
                ux, uy = ((b.x - a.x) / d, (b.y - a.y) / d) if d > 1e-6 else (1.0, 0.0)
                push = (a.radius + b.radius + self.cfg["contact_margin"] + self.cfg["unstick_gap"] - d) / 2
                for robot, sign in ((a, -1), (b, 1)):
                    robot.x, robot.y = _inside(robot.x + sign * push * ux, robot.y + sign * push * uy, robot.radius)
                for robot in (a, b):  # a wall or a third robot in the way
                    robot.x, robot.y = self._clear_place(robot, robot.x, robot.y, ball)
                    self.still.pop(robot.name, None)
                    actions.append({"do": "place_robot", "robot": robot.name, "x": robot.x, "y": robot.y,
                                    "yaw": robot.yaw})
                events.append({"event": "unstuck", "robots": [a.name, b.name]})
        return events, actions

    def _pushing_pair(self, t, ball):
        """Rules: an attacker and a defender in contact, robot to robot or through the ball, while
        the defender reaches the pushing line of its penalty area: (defender, attacker) or None.
        Two robots that stay in contact away from the ball are called once: the ball has already
        been moved, and they push again only after pushing_again s apart."""
        if not self.cfg["pushing"]:
            return None
        robots = self.on_field()
        found = None
        for d in robots:
            if not d.on_push_line(self.defended_side(d.team)):
                continue
            for a in robots:
                if a.team == d.team:
                    continue
                on_ball = self._touching_ball(a, ball), self._touching_ball(d, ball)
                if not self._touching(a, d) and not all(on_ball):
                    continue
                key = (d.name, a.name)
                last = self.pushed.get(key)
                if last is not None and not any(on_ball) and t - last < self.cfg["pushing_again"]:
                    self.pushed[key] = t
                elif found is None:
                    found = d, a
        return found

    def _pushing(self, t, ball):
        pair = self._pushing_pair(t, ball)
        if pair is None:
            return [], []
        self.pushed[(pair[0].name, pair[1].name)] = t
        sx, sy = self.furthest_spot(ball)
        self.lop_anchor = None
        return ([{"event": "pushing", "robots": sorted(r.name for r in pair), "spot": [sx, sy]}],
                [{"do": "place_ball", "x": sx, "y": sy}])

    def _goal_side(self, ball):
        """+1 or -1: the side of the goal the ball is in (it touches the back, or it bounced off
        the back between the last step and this one), else 0."""
        depth = GOAL_BACK - BALL_R - self.cfg["goal_tolerance"]
        if abs(ball.y) < GOAL_HALF_W and ball.z < GOAL_H and abs(ball.x) >= depth:
            return 1 if ball.x > 0 else -1
        if len(self._ball_trail) < 2:
            return 0
        (x0, _, _), (x1, y1, z1) = self._ball_trail
        vx = x1 - x0  # per step
        side = 1 if x1 > 0 else -1
        # In the goal last step, going towards the back fast enough to reach it within this
        # step, and now coming back: it struck the back (rules: strikes or touches).
        if (abs(y1) < GOAL_HALF_W and z1 < GOAL_H and side * x1 > GOAL_MOUTH and side * vx > 0
                and side * (x1 + vx) >= depth and side * (ball.x - x1) < 0):
            return side
        return 0

    def _disallowed(self, t, scorer, ball):
        """Why a goal of `scorer` is not granted, or None: "pushing" (rules: a goal as a result
        of pushing) or "out_of_bounds" (rules: scored by a penalized robot, that is one that went
        out of bounds on the ball; its own goals count)."""
        if not self.cfg["disallow_goals"]:
            return None
        pair = self._pushing_pair(t, ball)
        if pair is not None and pair[1].team == scorer:
            return "pushing"
        # A robot goes fully into the area before the ball ahead of it reaches the back of the goal.
        robot = self.robots.get(self.out_with_ball)
        return "out_of_bounds" if robot is not None and robot.team == scorer else None

    def _out_reason(self, robot):
        if robot.touches_wall():
            return "wall"
        if robot.fully_in_area(-1) or robot.fully_in_area(1):
            return "penalty_area"
        return None

    def _out_normal(self, robot, reason):
        """Unit vector from the field towards the wall touched or into the area."""
        if reason == "penalty_area":
            return (1.0 if robot.x > 0 else -1.0), 0.0
        nx = (1.0 if robot.x > 0 else -1.0) if abs(robot.x) + robot.radius >= HX - 0.002 else 0.0
        ny = (1.0 if robot.y > 0 else -1.0) if abs(robot.y) + robot.radius >= HY - 0.002 else 0.0
        if nx == 0.0 and ny == 0.0:  # a goal wall: the way out is towards the goal
            nx = 1.0 if robot.x > 0 else -1.0
        d = math.hypot(nx, ny)
        return nx / d, ny / d

    def _pusher(self, robot, reason):
        """The opponent that pushed `robot` out, or None (rules: pushed out). It must touch the
        robot from the field side: an opponent merely beside a robot that drives itself into
        the wall did not push it."""
        if not self.cfg["pushed_out"]:
            return None
        nx, ny = self._out_normal(robot, reason)
        best = None
        for o in self.on_field():
            if o.team == robot.team or not self._touching(robot, o):
                continue
            d = robot.distance(o.x, o.y) or 1e-9
            along = ((robot.x - o.x) * nx + (robot.y - o.y) * ny) / d
            if along >= PUSH_COS and (best is None or along > best[0]):
                best = (along, o)
        return best[1] if best else None

    def _track_contacts(self, t):
        """When each robot last touched an opponent (turned over by an opponent)."""
        robots = self.on_field()
        for i, a in enumerate(robots):
            for b in robots[i + 1:]:
                if a.team != b.team and self._touching(a, b):
                    self.contact[a.name] = self.contact[b.name] = t

    def _multiple_defense(self, t, ball):
        events, actions = [], []
        if not self.cfg["multiple_defense"]:
            return events, actions
        for team in TEAMS:
            sides = (-1, 1) if self.cfg["multiple_defense_area"] == "any" else (self.defended_side(team),)
            for side in sides:
                inside = [r for r in self.on_field() if r.team == team and r.partly_in_area(side)]
                if len(inside) < 2:
                    continue
                far = max(inside, key=lambda r: r.distance(ball.x, ball.y))
                damage = self._repeated(t, far, "multiple_defense")
                if damage:  # repeated: out of play instead of on a neutral spot
                    ev, ac = self._penalize(t, far, "multiple_defense")
                    events += ev + damage
                    actions += ac
                    continue
                sx, sy = self.furthest_spot(ball, moving=far.name)
                far.x, far.y = sx, sy
                events.append({"event": "multiple_defense", "robot": far.name, "team": team, "spot": [sx, sy]})
                actions.append({"do": "place_robot", "robot": far.name, "x": sx, "y": sy, "yaw": far.yaw})
        return events, actions

    def _lack_of_progress(self, t, ball):
        if not self.cfg["lack_of_progress"]:
            return [], []
        if self.lop_anchor is None or math.hypot(ball.x - self.lop_anchor[1], ball.y - self.lop_anchor[2]) > \
                self.cfg["lop_radius"]:
            self.lop_anchor = (t, ball.x, ball.y)
            return [], []
        if t - self.lop_anchor[0] < self.cfg["lop_time"]:
            return [], []
        if self._served(t):
            # Rules: first the robots whose minute is over come back (step does it); the ball is
            # moved only if this does not solve it.
            self.lop_anchor = (t, ball.x, ball.y)
            return [{"event": "lack_of_progress", "returned": self._served(t)}], []
        # A second call in a row moves the ball to a different spot.
        spot = self.nearest_spot(ball, exclude=self.lop_spot if self._at(ball, self.lop_spot) else None)
        self.lop_spot = spot
        self.lop_anchor = None
        return ([{"event": "lack_of_progress", "spot": list(spot)}],
                [{"do": "place_ball", "x": spot[0], "y": spot[1]}])

    @staticmethod
    def _at(ball, spot):
        return spot is not None and math.hypot(ball.x - spot[0], ball.y - spot[1]) < 0.05

    def _final_score(self):
        """At most max_goal_difference goals between winner and loser (rules)."""
        s = dict(self.score)
        hi, lo = max(TEAMS, key=lambda k: s[k]), min(TEAMS, key=lambda k: s[k])
        cap = self.cfg["max_goal_difference"]
        if cap and s[hi] - s[lo] > cap:
            s[hi] = s[lo] + cap
        return s


def _angle(a):
    """a wrapped to [-pi, pi)."""
    return (a + math.pi) % (2 * math.pi) - math.pi


def _inside(x, y, radius, margin=0.01):
    """(x, y) moved inside the walls, so that a robot of that radius there does not touch them."""
    lx, ly = HX - radius - margin, HY - radius - margin
    return max(-lx, min(lx, x)), max(-ly, min(ly, y))
