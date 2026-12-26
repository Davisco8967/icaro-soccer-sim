#!/usr/bin/env python3
"""Parts list of a robot (docs/ROADMAP.md fase 37): "pezzi" of robots/<name>.json. The mass, the
centre of mass and the moments of inertia of the simulated robot come from its parts instead of
being guessed. Pure Python, standard library only.

  {"pezzi": [{"nome": "Batteria LiPo", "massa": 0.12, "z": 0.03, "x": -0.02,
              "dimensioni": [0.07, 0.035, 0.02], "costo": 15, "link": "https://..."},
             {"nome": "Motore", "massa": 0.082, "x": 0.05, "z": 0.025, "ruote": true}]}

SI units; x forward, y left, z above the floor, of the middle of the part. "quantita" equal
parts sit in the same place; with "ruote" there is one for each wheel, x from the centre along
its axle. A part with no "dimensioni" counts as a cube of POINT_SIZE.
What the simulated robot already has as separate bodies (wheels, kicker plunger, dribbler roller,
omni camera: wheelMass...) is added to the mass by itself and must not be listed again."""

import math

KEY = "pezzi"
FIELDS = ("mass", "centerOfMassX", "centerOfMassY", "centerOfMassHeight", "bodyInertia")  # what the list gives
MAX_PARTS = 200
MAX_XY, MAX_Z = 0.15, 0.25  # m
POINT_SIZE = 0.02           # m
NUMBERS = {  # key: (lowest, highest, default; None: required)
    "massa": (0.0, 5.0, None), "x": (-MAX_XY, MAX_XY, 0.0), "y": (-MAX_XY, MAX_XY, 0.0), "z": (0.0, MAX_Z, 0.0),
    "costo": (0.0, 100000.0, 0.0)}


class PartsError(ValueError):
    pass


def _is_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _text(v):
    return isinstance(v, str) and len(v) <= 400 and not any(ord(c) < 32 for c in v)


def check(parts):
    """The list with every key filled in; PartsError (Italian) on a wrong part."""
    if not isinstance(parts, list) or len(parts) > MAX_PARTS:
        raise PartsError("pezzi: serve una lista di al massimo %d pezzi" % MAX_PARTS)
    out = []
    for i, part in enumerate(parts):
        where = "pezzo %d" % (i + 1)
        if not isinstance(part, dict):
            raise PartsError("%s: serve un oggetto con nome e massa" % where)
        unknown = sorted(set(part) - set(NUMBERS) - {"nome", "link", "quantita", "ruote", "dimensioni"})
        if unknown:
            raise PartsError("%s: chiavi sconosciute: %s" % (where, ", ".join(map(str, unknown))))
        name = part.get("nome", "")
        if not _text(name) or not name.strip():
            raise PartsError("%s: manca il nome" % where)
        where = "%s (%s)" % (where, name[:40])
        p = {"nome": name}
        for key, (lo, hi, default) in NUMBERS.items():
            v = part.get(key, default)
            if not _is_number(v) or not lo <= v <= hi:
                raise PartsError("%s: %s deve essere un numero da %g a %g" % (where, key, lo, hi))
            p[key] = float(v)
        p["quantita"] = part.get("quantita", 1)
        if not isinstance(p["quantita"], int) or isinstance(p["quantita"], bool) or not 0 <= p["quantita"] <= 1000:
            raise PartsError("%s: quantita deve essere un intero da 0 a 1000" % where)
        p["ruote"] = part.get("ruote", False)
        if not isinstance(p["ruote"], bool):
            raise PartsError("%s: ruote deve essere true o false" % where)
        p["link"] = part.get("link", "")
        if not _text(p["link"]) or (p["link"] and not p["link"].startswith(("https://", "http://"))):
            raise PartsError("%s: il link deve iniziare con https://" % where)
        size = part.get("dimensioni") or [POINT_SIZE] * 3
        if not isinstance(size, list) or len(size) != 3 or not all(_is_number(s) and 0 < s <= 0.3 for s in size):
            raise PartsError("%s: dimensioni sono 3 numeri tra 0 e 0,3 m (lunga, larga, alta)" % where)
        p["dimensioni"] = [float(s) for s in size]
        out.append(p)
    return out


def moving(values):
    """[(name, how many, kg of each)] of what the PROTO makes as separate bodies."""
    rows = [("Ruote", len(values["wheelAngles"]), values["wheelMass"]), ("Pistone del kicker", 1, values["kickerMass"]),
            ("Rullo del dribbler", 1, values["dribblerMass"])]
    if values["omniCamera"]:
        rows.append(("Camera omnidirezionale", 1, values["omniMass"]))
    return rows


def _boxes(parts, values):
    """[(kg, (x, y, z), (length, width, height), angle)] of every single part."""
    boxes = []
    for p in check(parts):
        if p["ruote"]:
            for a in values["wheelAngles"]:
                a = math.radians(a)
                boxes.append((p["massa"], (p["x"] * math.cos(a), p["x"] * math.sin(a), p["z"]), p["dimensioni"], a))
        elif p["quantita"]:
            boxes.append((p["massa"] * p["quantita"], (p["x"], p["y"], p["z"]), p["dimensioni"], 0.0))
    return boxes


def fields_of(parts, values):
    """{field: value} (FIELDS) of the robot `values` with these parts; {} for an empty list.
    bodyInertia: ixx iyy izz ixy ixz iyz about the centre of mass, as Webots' inertiaMatrix."""
    boxes = [b for b in _boxes(parts, values) if b[0] > 0]
    if not boxes:
        return {}
    body = sum(m for m, _, _, _ in boxes)
    com = [sum(m * c[k] for m, c, _, _ in boxes) / body for k in range(3)]
    ixx = iyy = izz = ixy = ixz = iyz = 0.0
    for m, c, (l, w, h), a in boxes:
        x, y, z = (c[k] - com[k] for k in range(3))
        # The part's own box, turned by `a` around the vertical.
        along, across = m * (w * w + h * h) / 12, m * (l * l + h * h) / 12
        cos2, sin2 = math.cos(a) ** 2, math.sin(a) ** 2
        ixx += along * cos2 + across * sin2 + m * (y * y + z * z)
        iyy += along * sin2 + across * cos2 + m * (x * x + z * z)
        izz += m * (l * l + w * w) / 12 + m * (x * x + y * y)
        ixy += (along - across) * math.sin(a) * math.cos(a) - m * x * y
        ixz -= m * x * z
        iyz -= m * y * z
    total = body + sum(n * kg for _, n, kg in moving(values))
    r = lambda v: round(v, 9)  # noqa: E731
    return {"mass": r(total), "centerOfMassX": r(com[0]), "centerOfMassY": r(com[1]), "centerOfMassHeight": r(com[2]),
            "bodyInertia": [r(v) for v in (ixx, iyy, izz, ixy, ixz, iyz)]}


def summary(parts, values):
    """What the app shows beside the list: totals and what is added by itself."""
    full = check(parts)
    wheels = len(values["wheelAngles"])
    count = lambda p: wheels if p["ruote"] else p["quantita"]  # noqa: E731
    return {"campi": fields_of(parts, values),
            "corpo": sum(count(p) * p["massa"] for p in full), "costo": sum(count(p) * p["costo"] for p in full),
            "da_soli": [{"nome": n, "quantita": q, "massa": kg} for n, q, kg in moving(values)]}
