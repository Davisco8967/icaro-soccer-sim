#!/usr/bin/env python3
"""Robots designed in Autodesk Fusion -> robot configurations (docs/FUSION.md).

Reads the .icaro.zip written by the Fusion script tools/fusion/ICARO Sim Export (or a plain
.obj/.stl), recognises wheels, sensors, kicker, camera and electronic components from the
names, part numbers and descriptions of the Fusion components, and writes
robots/<name>.json (IcaroRobot fields and component slots) with the shape in
robots/<name>/mesh_<k>.obj, one mesh per colour.

    python3 scripts/fusion_import.py robot.icaro.zip --nome mio_robot [--alto y] [--rotazione 90]
    python3 scripts/fusion_import.py robot.icaro.zip --analizza

Python 3 standard library only; errors in Italian (FusionError).
"""

import argparse
import io
import json
import math
import os
import re
import struct
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import components  # noqa: E402
import files  # noqa: E402
import robots  # noqa: E402
from sketches import NAME, UserError  # noqa: E402

FORMAT = 1
MAX_FILE = 64 << 20            # bytes of an export
MAX_PARTS = 5000
MAX_TRIANGLES = 400000         # read at most these (the script aims at 200 000)
MAX_MESH_FILES = robots.MAX_MESHES

# Roles of a group of bodies, in the order a name is tried (docs/FUSION.md "Nomi riconosciuti").
ROLES = [
    ("camera", "Camera omnidirezionale", ("openmv", "camera", "specchio", "mirror", "omnicam")),
    ("kicker", "Kicker", ("kicker", "solenoide", "solenoid")),
    ("dribbler", "Dribbler", ("dribbler", "rullo", "roller")),
    ("ultrasuoni", "Sensore a ultrasuoni", ("ultrasuoni", "ultrasonic", "sonar", "srf", "hcsr04", "sr04", "us")),
    ("linea", "Sensore di linea", ("linea", "line", "tcrt", "qre", "fototransistor", "phototransistor")),
    ("ir", "Ricevitore IR", ("tssp", "ir", "infrarossi", "infrarosso", "infrared")),
    ("imu", "IMU (BNO055)", ("bno055", "bno", "imu")),
    ("ruota", "Ruota", ("ruota", "ruote", "wheel", "wheels", "omni", "omniwheel")),
    ("motore", "Motore", ("motore", "motori", "motor", "motors", "motoriduttore", "gearmotor")),
]
PREFIXES = ("tssp", "srf", "hcsr", "tcrt", "qre", "bno")  # a token starting with these is enough
EXTRA_ROLES = [("elettronica", "Elettronica"), ("scocca", "Scocca"), ("ignora", "Ignora")]
ROLE_IDS = [r[0] for r in ROLES] + [r[0] for r in EXTRA_ROLES]
ROLE_LABELS = dict([(r[0], r[1]) for r in ROLES] + EXTRA_ROLES)
# Slot of a component of each type (a motor inside the dribbler group drives the dribbler).
TYPE_SLOT = {"microcontrollore": "microcontrollore", "solenoide": "kicker", "motore": "motori",
             "driver_motori": "driver_motori", "multiplexer": "multiplexer", "sensore_ir": "sensori_ir",
             "sensore_linea": "sensori_linea", "ultrasuoni": "ultrasuoni", "imu": "imu", "batteria": "batteria",
             "ruota": "ruote"}
TYPE_ROLE = {"solenoide": "kicker", "motore": "motore"}
# Groups not drawn in the shape: the PROTO draws its own wheels and omni camera.
NOT_IN_SHAPE = ("ruota", "camera", "ignora")
DIRECTIVE = re.compile(r"\bicaro\b(.*)", re.I | re.S)
PAIR = re.compile(r"([A-Za-z_]+)\s*=\s*(\"[^\"]*\"|[^\s]+)")
RULES_RADIUS, RULES_HEIGHT = 0.11, 0.22  # 2026 rules: fits a 22 cm cylinder, 22 cm high


class FusionError(Exception):
    """A problem with the file or the design, in Italian, for the user."""


def _err(msg):
    raise FusionError(msg)


# ---- Reading -------------------------------------------------------------------------------

def _finite(v, what):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        _err("robot.json: %s non è un numero" % what)
    return float(v)


def _vec(v, what):
    if not isinstance(v, list) or len(v) != 3:
        _err("robot.json: %s deve essere [x, y, z]" % what)
    return [_finite(x, what) for x in v]


def parse_obj(text, scale=1.0):
    """[(name, vertices, triangles)] of an OBJ text: one entry per "o"/"g" name (all in one if
    none); polygons become fans of triangles, vertex indices are 0-based in each entry."""
    verts, objects, current = [], [], None
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line[0] == "#":
            continue
        head, _, rest = line.partition(" ")
        if head == "v":
            xyz = rest.split()
            if len(xyz) < 3:
                _err("OBJ: vertice non valido: %s" % line[:60])
            try:
                verts.append(tuple(float(x) * scale for x in xyz[:3]))
            except ValueError:
                _err("OBJ: vertice non valido: %s" % line[:60])
        elif head in ("o", "g"):
            current = None
            name = rest.strip() or "senza nome"
            objects.append([name, []])
        elif head == "f":
            if not objects:
                objects.append(["forma", []])
            idx = []
            for tok in rest.split():
                try:
                    i = int(tok.split("/")[0])
                except ValueError:
                    _err("OBJ: faccia non valida: %s" % line[:60])
                i = i - 1 if i > 0 else len(verts) + i
                if not 0 <= i < len(verts):
                    _err("OBJ: la faccia usa un vertice che non c'è: %s" % line[:60])
                idx.append(i)
            for k in range(1, len(idx) - 1):
                objects[-1][1].append((idx[0], idx[k], idx[k + 1]))
            if sum(len(o[1]) for o in objects) > MAX_TRIANGLES:
                _err("troppi triangoli (più di %d): esporta con qualità più bassa" % MAX_TRIANGLES)
    del current
    out = []
    for name, tris in objects:
        if not tris:
            continue
        used = sorted({i for t in tris for i in t})
        remap = {old: new for new, old in enumerate(used)}
        out.append((name, [verts[i] for i in used], [tuple(remap[i] for i in t) for t in tris]))
    return out


def parse_stl(data):
    """[(name, vertices, triangles)] of an STL file, ASCII (one entry per "solid") or binary."""
    head = data[:512].lstrip().lower()
    if head.startswith(b"solid") and b"facet" in data[:2048]:
        solids, verts, tris, index = [], [], [], {}
        name = "forma"
        for raw in data.decode("utf-8", "replace").splitlines():
            parts = raw.split()
            if not parts:
                continue
            if parts[0] == "solid":
                name, verts, tris, index = " ".join(parts[1:]) or "forma", [], [], {}
            elif parts[0] == "vertex" and len(parts) >= 4:
                try:
                    p = tuple(float(x) for x in parts[1:4])
                except ValueError:
                    _err("STL: vertice non valido: %s" % raw.strip()[:60])
                if len(tris) > 3 * MAX_TRIANGLES:
                    _err("troppi triangoli (più di %d): esporta con qualità più bassa" % MAX_TRIANGLES)
                if p not in index:
                    index[p] = len(verts)
                    verts.append(p)
                tris.append(index[p])
            elif parts[0] == "endsolid":
                solids.append((name, verts, [tuple(tris[i:i + 3]) for i in range(0, len(tris) - 2, 3)]))
                verts, tris = [], []
        if tris:
            solids.append((name, verts, [tuple(tris[i:i + 3]) for i in range(0, len(tris) - 2, 3)]))
        return [s for s in solids if s[2]]
    if len(data) < 84:
        _err("STL non valido")
    count = struct.unpack_from("<I", data, 80)[0]
    if count > MAX_TRIANGLES:
        _err("troppi triangoli (più di %d): esporta con qualità più bassa" % MAX_TRIANGLES)
    if len(data) < 84 + 50 * count:
        _err("STL troncato")
    verts, tris, index = [], [], {}
    for k in range(count):
        vals = struct.unpack_from("<12f", data, 84 + 50 * k)
        tri = []
        for j in range(3):
            p = vals[3 + 3 * j:6 + 3 * j]
            if p not in index:
                index[p] = len(verts)
                verts.append(p)
            tri.append(index[p])
        tris.append(tuple(tri))
    return [("forma", verts, tris)]


def _guess_scale(meshes):
    """Metres per unit of a plain OBJ/STL (no unit in the file): from the size of the robot."""
    lo = [min(p[k] for _, v, _ in meshes for p in v) for k in range(3)]
    hi = [max(p[k] for _, v, _ in meshes for p in v) for k in range(3)]
    size = max(h - l for h, l in zip(hi, lo))
    if size > 30:
        return 0.001, "mm"
    if size > 1:
        return 0.01, "cm"
    return 1.0, "m"


def _plain_export(meshes, filename):
    scale, unit = _guess_scale(meshes)
    parts = []
    for name, verts, tris in meshes:
        verts = [tuple(c * scale for c in p) for p in verts]
        parts.append({"corpo": name, "percorso": [name], "codici": [""], "descrizioni": [""], "colore": None,
                      "massa": None, "baricentro": None, "vertici": verts, "triangoli": tris})
    return {"formato": FORMAT, "documento": os.path.splitext(os.path.basename(filename))[0], "alto": None,
            "massa": None, "baricentro": None, "parti": parts,
            "avvisi": ["file senza unità: letto in %s; masse e baricentro restano quelli standard" % unit]}


def read_export(data, filename):
    """The export in `data` (bytes of a .icaro.zip, .obj or .stl named `filename`):
    {formato, documento, alto, massa, baricentro, parti: [{corpo, percorso, codici, descrizioni,
    colore, massa, baricentro, vertici, triangoli}], avvisi}; coordinates in metres."""
    if not isinstance(data, (bytes, bytearray)) or not data:
        _err("il file è vuoto")
    if len(data) > MAX_FILE:
        _err("file troppo grande (massimo %d MB)" % (MAX_FILE >> 20))
    lower = str(filename or "").lower()
    if lower.endswith(".obj"):
        meshes = parse_obj(bytes(data).decode("utf-8", "replace"))
        if not meshes:
            _err("l'OBJ non ha triangoli")
        return _plain_export(meshes, filename)
    if lower.endswith(".stl"):
        meshes = parse_stl(bytes(data))
        if not meshes:
            _err("l'STL non ha triangoli")
        return _plain_export(meshes, filename)
    try:
        archive = zipfile.ZipFile(io.BytesIO(bytes(data)))
    except zipfile.BadZipFile:
        _err("non è un file .icaro.zip valido: esportalo con lo script ICARO Sim Export di Fusion")
    with archive:
        names = set(archive.namelist())
        if "robot.json" not in names:
            _err("nel file manca robot.json: esportalo con lo script ICARO Sim Export di Fusion")
        try:
            doc = files.parse_json(archive.read("robot.json").decode("utf-8"))
        except ValueError as e:
            _err("robot.json non è JSON valido: %s" % e)
        if not isinstance(doc, dict) or doc.get("formato") != FORMAT:
            _err("formato %r non supportato (questa versione legge il formato %d): aggiorna il simulatore "
                 "o lo script di Fusion" % (doc.get("formato") if isinstance(doc, dict) else None, FORMAT))
        parts_in = doc.get("parti")
        if not isinstance(parts_in, list) or not parts_in:
            _err("robot.json: nessun corpo esportato (il robot è nascosto in Fusion?)")
        if len(parts_in) > MAX_PARTS:
            _err("troppi corpi (più di %d)" % MAX_PARTS)
        # The 64 MB limit is on the zip: a small zip can hold much more.
        if sum(i.file_size for i in archive.infolist()) > 4 * MAX_FILE:
            _err("export troppo grande una volta estratto (più di %d MB)" % (4 * MAX_FILE >> 20))
        parts, total = [], 0
        for k, p in enumerate(parts_in):
            if not isinstance(p, dict):
                _err("robot.json: parte %d non valida" % k)
            mesh = p.get("mesh")
            if not isinstance(mesh, str) or mesh not in names:
                _err("robot.json: la parte %d indica la mesh %r che non c'è" % (k, mesh))
            meshes = parse_obj(archive.read(mesh).decode("utf-8", "replace"))
            verts = [v for _, vs, _ in meshes for v in vs]
            tris, base = [], 0
            for _, vs, ts in meshes:
                tris.extend(tuple(i + base for i in t) for t in ts)
                base += len(vs)
            total += len(tris)
            if total > MAX_TRIANGLES:
                _err("troppi triangoli (più di %d): esporta con qualità più bassa" % MAX_TRIANGLES)
            path = p.get("percorso") or []
            if not isinstance(path, list) or not all(isinstance(s, str) for s in path):
                _err("robot.json: percorso della parte %d non valido" % k)

            def texts(key, path=path, p=p):
                v = p.get(key) or [""] * len(path)
                if not isinstance(v, list) or len(v) != len(path):
                    _err("robot.json: %s della parte %d non valido" % (key, k))
                return [s if isinstance(s, str) else "" for s in v]

            color = p.get("colore")
            if color is not None:
                color = [min(1.0, max(0.0, c)) for c in _vec(color, "colore")]
            mass = p.get("massa")
            parts.append({"corpo": str(p.get("corpo") or "corpo %d" % k), "percorso": path,
                          "codici": texts("codici"), "descrizioni": texts("descrizioni"), "colore": color,
                          "massa": None if mass is None else _finite(mass, "massa"),
                          "baricentro": None if p.get("baricentro") is None else _vec(p["baricentro"], "baricentro"),
                          "vertici": verts, "triangoli": tris})
    alto = doc.get("alto")
    return {"formato": FORMAT, "documento": str(doc.get("documento") or ""),
            "alto": alto if alto in ("y", "z") else None,
            "massa": None if doc.get("massa") is None else _finite(doc["massa"], "massa"),
            "baricentro": None if doc.get("baricentro") is None else _vec(doc["baricentro"], "baricentro"),
            "parti": parts, "avvisi": []}


# ---- Recognising -----------------------------------------------------------------------------

def tokens(text):
    """Lower case words of a Fusion name ("Ruota omni:2" -> ["ruota", "omni"]; "TSSP58038" ->
    ["tssp58038", "tssp"]): the occurrence number after ':' is dropped."""
    text = re.sub(r":\d+$", "", str(text)).lower()
    out = []
    for w in re.split(r"[^a-z0-9]+", text):
        if not w:
            continue
        out.append(w)
        letters = re.match(r"^[a-z]+", w)
        if letters and letters.group(0) != w:
            out.append(letters.group(0))
    return out


def _compact(text):
    return re.sub(r"[^a-z0-9]", "", re.sub(r":\d+$", "", str(text)).lower())


def role_of_name(name):
    words = tokens(name)
    for rid, _, keys in ROLES:
        if any(w in keys for w in words) or any(w.startswith(p) and p in keys for w in words for p in PREFIXES):
            return rid
    return None


def parse_directive(text):
    """{key: value} of an "icaro key=value ..." line in a Fusion description, or None."""
    m = DIRECTIVE.search(text or "")
    if not m:
        return None
    out = {}
    for key, value in PAIR.findall(m.group(1)):
        value = value.strip('"')
        if "," in value:
            try:
                out[key.lower()] = [int(x) for x in value.split(",") if x]
                continue
            except ValueError:
                pass
        try:
            out[key.lower()] = int(value) if re.match(r"^-?\d+$", value) else float(value)
        except ValueError:
            out[key.lower()] = value
    return out


class Library:
    """The components of componenti/, looked up by id, code or name."""

    def __init__(self, folder):
        self.folder = folder
        self.items = [c for c in components.list_all(folder) if "errore" not in c]

    def match(self, name, code, description):
        keys = [_compact(code), _compact(name)]
        for c in self.items:
            ids = [_compact(c["id"]), _compact(c.get("codice", "")), _compact(c.get("nome", ""))]
            for k in keys:
                if not k:
                    continue
                for i in ids:
                    if i and (k == i or (len(i) >= 5 and i in k)):
                        return c
        return None


def _new_component(directive, name, code, used):
    """(id, data) of a component described in a Fusion description, or FusionError."""
    kind = directive.get("tipo")
    if kind not in components.PARAMS:
        return None
    cid = directive.get("id") or _compact(code) or _compact(name)
    cid = re.sub(r"^[^a-z]+", "", str(cid).lower())[:31] or kind
    base, n = cid, 2
    while cid in used:
        cid = "%s_%d" % (base[:28], n)
        n += 1
    params = {k: v for k, v in directive.items() if k in components.PARAMS[kind]}
    data = {"formato": components.FORMAT, "tipo": kind, "nome": str(directive.get("nome") or re.sub(r":\d+$", "", name)),
            "codice": code or "", "note": "importato da Fusion", "parametri": params}
    try:
        components.check_id(cid)
        components.check_component(data, cid)
    except components.ComponentError as e:
        _err("%s: componente descritto in Fusion non valido: %s" % (re.sub(r":\d+$", "", name), e))
    return cid, data


def groups_of(export, library):
    """Groups of bodies: [{nome, percorso, ruolo, componente, nuovo, parti: [indices]}], each
    the innermost Fusion component with a known role, or (for the rest) the first two levels."""
    groups, by_key = [], {}
    used = {c["id"] for c in library.items}
    new_ids = {}
    for k, part in enumerate(export["parti"]):
        path, codes, descs = part["percorso"], part["codici"], part["descrizioni"]
        found = None
        for level in range(len(path) - 1, -1, -1):
            name, code, desc = path[level], codes[level], descs[level]
            directive = parse_directive(desc) or parse_directive(code)
            role, comp, new = None, None, None
            if directive:
                key = tuple(path[:level + 1])
                if directive.get("tipo"):
                    if key in new_ids:
                        comp, new = new_ids[key], True
                    else:
                        made = _new_component(directive, name, code, used)
                        if made:
                            used.add(made[0])
                            new_ids[key] = made
                            comp, new = made, True
                role = directive.get("ruolo") if directive.get("ruolo") in ROLE_IDS else None
            if comp is None:
                match = library.match(name, code, desc)
                if match:
                    comp = (match["id"], match)
            if comp and role is None:
                role = TYPE_ROLE.get(comp[1]["tipo"], "elettronica")
            if role is None:
                role = role_of_name(name)
            if role or comp:
                found = (level, role, comp, new is not None)
                break
        if found and found[1] != "ruota":
            # A wheel turns whole: its rollers ("rullo") or hub belong to it.
            for up in range(found[0] - 1, -1, -1):
                if role_of_name(path[up]) == "ruota":
                    found = (up, "ruota", None, False)
                    break
        if found:
            level, role, comp, is_new = found
            key = ("r",) + tuple(path[:level + 1])
        else:
            level, role, comp, is_new = min(len(path), 2) - 1, "scocca", None, False
            key = ("s",) + tuple(path[:2])
        if key not in by_key:
            by_key[key] = len(groups)
            name = re.sub(r":\d+$", "", path[level]) if level >= 0 else "Corpi del documento"
            groups.append({"nome": name, "percorso": " / ".join(path[:level + 1]) or "(radice)", "ruolo": role,
                           "componente": comp[0] if comp else None, "dati_componente": comp[1] if comp else None,
                           "nuovo": is_new, "parti": []})
        groups[by_key[key]]["parti"].append(k)
    return groups


# ---- Geometry --------------------------------------------------------------------------------

def _to_z_up(p, alto):
    return (p[0], -p[2], p[1]) if alto == "y" else tuple(p)


def _bbox(points):
    return ([min(p[k] for p in points) for k in range(3)], [max(p[k] for p in points) for k in range(3)])


def _hull(points):
    """Convex hull (counter-clockwise) of 2D points."""
    pts = sorted(set((round(x, 4), round(y, 4)) for x, y in points))
    if len(pts) < 3:
        return [list(p) for p in pts]

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lower, upper = [], []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return [list(p) for p in lower[:-1] + upper[:-1]]


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


def _r(v, digits=5):
    return round(float(v), digits)


def _angle(x, y):
    return _r(math.degrees(math.atan2(y, x)) % 360.0, 2) % 360.0


def analyze(export, options=None, components_folder=components.FOLDER):
    """What the import would make of `export` (read_export) with `options` {alto, rotazione,
    ruoli: {group index: role}}: see docs/FUSION.md "L'import"."""
    options = options or {}
    if not isinstance(options, dict):
        _err("opzioni non valide")
    library = Library(components_folder)
    groups = groups_of(export, library)
    overrides = options.get("ruoli") or {}
    if not isinstance(overrides, dict):
        _err("opzioni: ruoli deve essere un oggetto")
    for key, role in overrides.items():
        try:
            g = groups[int(key)]
        except (ValueError, IndexError):
            _err("opzioni: gruppo %r sconosciuto" % (key,))
        if role not in ROLE_IDS:
            _err("opzioni: ruolo %r sconosciuto" % (role,))
        g["automatico"] = g["ruolo"] == role
        g["ruolo"] = role
    warnings = list(export.get("avvisi", []))
    parts = export["parti"]

    # Which way is up: asked, else the axis the wheel centres agree on, else Fusion's preference.
    alto = options.get("alto") if options.get("alto") in ("y", "z") else None
    wheel_groups = [g for g in groups if g["ruolo"] == "ruota"]

    def raw_center(g):
        lo, hi = _bbox([p for k in g["parti"] for p in parts[k]["vertici"]])
        return [(a + b) / 2 for a, b in zip(lo, hi)]
    if alto is None and len(wheel_groups) >= 3:
        centers = [raw_center(g) for g in wheel_groups]
        spread = {ax: max(c[i] for c in centers) - min(c[i] for c in centers) for ax, i in (("z", 2), ("y", 1))}
        alto = "z" if spread["z"] <= spread["y"] else "y"
    alto = alto or export.get("alto") or "z"

    verts = [[_to_z_up(p, alto) for p in part["vertici"]] for part in parts]
    all_points = [p for vs in verts for p in vs]
    if not all_points:
        _err("il file non ha forme")

    def group_points(g):
        return [p for k in g["parti"] for p in verts[k]]

    def center3(points):
        lo, hi = _bbox(points)
        return [(a + b) / 2 for a, b in zip(lo, hi)]

    # Centre and floor: the wheels if there are at least three, else the whole shape.
    if len(wheel_groups) >= 3:
        cs = [center3(group_points(g)) for g in wheel_groups]
        cx, cy = sum(c[0] for c in cs) / len(cs), sum(c[1] for c in cs) / len(cs)
        floor = min(p[2] for g in wheel_groups for p in group_points(g))
    else:
        lo, hi = _bbox(all_points)
        cx, cy, floor = (lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2]
        warnings.append("meno di 3 ruote riconosciute: centro del robot al centro della forma, ruote standard "
                        "(chiama i componenti delle ruote \"Ruota 1\", \"Ruota 2\"...)")

    # Front: the kicker, then the turn asked (0, 90, 180, 270 degrees counter-clockwise).
    try:
        turn = int(options.get("rotazione") or 0)
    except (TypeError, ValueError):
        _err("opzioni: rotazione non valida")
    if turn not in (0, 90, 180, 270):
        _err("opzioni: rotazione deve essere 0, 90, 180 o 270")
    kicker = [p for g in groups if g["ruolo"] == "kicker" for p in group_points(g)]
    yaw = 0.0
    if kicker:
        kc = center3(kicker)
        if math.hypot(kc[0] - cx, kc[1] - cy) > 0.01:
            yaw = math.atan2(kc[1] - cy, kc[0] - cx)
    yaw += math.radians(turn)
    cos, sin = math.cos(-yaw), math.sin(-yaw)

    def robot_frame(p):
        x, y = p[0] - cx, p[1] - cy
        return (x * cos - y * sin, x * sin + y * cos, p[2] - floor)

    local = [[robot_frame(p) for p in vs] for vs in verts]
    for g in groups:
        pts = [p for k in g["parti"] for p in local[k]]
        g["_points"] = pts
        g["centro"] = [_r(c, 4) for c in center3(pts)]
        g.setdefault("automatico", True)

    fields, slots = {}, {}
    by_role = {}
    for g in groups:
        by_role.setdefault(g["ruolo"], []).append(g)

    # Wheels.
    wheels = by_role.get("ruota", [])
    if len(wheels) >= 3:
        wheels = sorted(wheels, key=lambda g: _angle(g["centro"][0], g["centro"][1]))
        fields["wheelAngles"] = [_angle(g["centro"][0], g["centro"][1]) for g in wheels]
        fields["wheelDistance"] = _r(_clamp(sum(math.hypot(g["centro"][0], g["centro"][1]) for g in wheels)
                                            / len(wheels), 0.02, 0.2))
        radii, widths = [], []
        for g in wheels:
            a = math.atan2(g["centro"][1], g["centro"][0])
            ux, uy = math.cos(a), math.sin(a)
            along = [p[0] * ux + p[1] * uy for p in g["_points"]]
            widths.append(max(along) - min(along))
            zs = [p[2] for p in g["_points"]]
            radii.append((max(zs) - min(zs)) / 2)
        fields["wheelRadius"] = _r(_clamp(sum(radii) / len(radii), 0.005, 0.06))
        fields["wheelWidth"] = _r(_clamp(sum(widths) / len(widths), 0.002, 0.05))
        masses = [sum(parts[k]["massa"] for k in g["parti"]) for g in wheels
                  if all(parts[k]["massa"] is not None for k in g["parti"])]
        if len(masses) == len(wheels):
            fields["wheelMass"] = _r(_clamp(sum(masses) / len(masses), 0.001, 0.3))
        if len(wheels) > 8:
            warnings.append("%d ruote: controlla che siano davvero ruote" % len(wheels))

    # Body: everything drawn but the wheels and the camera.
    body = [p for g in groups if g["ruolo"] not in NOT_IN_SHAPE for p in g["_points"]]
    if body:
        radius = max(math.hypot(p[0], p[1]) for p in body)
        height = max(p[2] for p in body)
        fields["bodyRadius"] = _r(_clamp(radius, 0.03, 0.2))
        fields["bodyHeight"] = _r(_clamp(height, 0.03, 0.3))
        fields["groundClearance"] = _r(_clamp(min(p[2] for p in body), 0, 0.03))
        if radius > RULES_RADIUS + 1e-4:
            warnings.append("il robot è largo %.1f cm: il regolamento vuole al massimo 22 cm di diametro"
                            % (200 * radius))
        if height > RULES_HEIGHT + 1e-4:
            warnings.append("il robot è alto %.1f cm: il regolamento vuole al massimo 22 cm" % (100 * height))
    H = fields.get("bodyHeight", 0.15)

    # Mass and centre of mass (Fusion's physical properties).
    if export.get("massa"):
        fields["mass"] = _r(_clamp(export["massa"], 0.1, 10))
        if export["massa"] > robots.MAX_MASS:
            warnings.append("massa %.0f g: il regolamento 2026 ne ammette %.0f" % (1000 * export["massa"], 1000 * robots.MAX_MASS))
    elif export["formato"] == FORMAT and export.get("massa") is not None:
        warnings.append("massa zero: assegna i materiali in Fusion")
    if export.get("baricentro"):
        c = robot_frame(_to_z_up(export["baricentro"], alto))
        fields["centerOfMassHeight"] = _r(_clamp(c[2], 0, H))
        fields["centerOfMassX"] = _r(c[0])
        fields["centerOfMassY"] = _r(c[1])
    no_mass = [parts[k]["corpo"] for g in groups if g["ruolo"] not in ("ignora",) for k in g["parti"]
               if parts[k]["massa"] in (None, 0)]
    if no_mass and export.get("massa") is not None:
        warnings.append("%d corpi senza massa (manca il materiale in Fusion), es. %s" % (len(no_mass), no_mass[0]))

    # Sensors on a ring: angle from the front, mean distance and height.
    def ring(role, angles, radius, height, height_of, lo_h):
        gs = sorted(by_role.get(role, []), key=lambda g: _angle(g["centro"][0], g["centro"][1]))
        if not gs:
            return
        fields[angles] = [_angle(g["centro"][0], g["centro"][1]) for g in gs]
        rs = [math.hypot(g["centro"][0], g["centro"][1]) for g in gs]
        if radius:
            fields[radius] = _r(_clamp(sum(rs) / len(rs), 0, 0.2))
            if max(rs) - min(rs) > 0.01:
                warnings.append("%s a distanze diverse dal centro (%.1f-%.1f cm): il simulatore li mette tutti a "
                                "%.1f cm" % (ROLE_LABELS[role], 100 * min(rs), 100 * max(rs), 100 * fields[radius]))
        hs = [height_of(g) for g in gs]
        fields[height] = _r(_clamp(sum(hs) / len(hs), lo_h, 0.3 if role != "linea" else 0.05))

    ring("ir", "irSensorAngles", "irRingRadius", "irRingHeight", lambda g: g["centro"][2], 0)
    ring("linea", "lineSensorAngles", "lineSensorRadius", "lineSensorHeight",
         lambda g: min(p[2] for p in g["_points"]), 0.001)
    ring("ultrasuoni", "ultrasonicAngles", None, "ultrasonicHeight", lambda g: g["centro"][2], 0)

    cams = by_role.get("camera", [])
    if cams:
        pts = [p for g in cams for p in g["_points"]]
        lo, hi = _bbox(pts)
        fields["omniCamera"] = True
        fields["omniCameraOffsetX"] = _r(500 * (lo[0] + hi[0]), 2)
        fields["omniCameraOffsetY"] = _r(500 * (lo[1] + hi[1]), 2)
        fields["omniCameraHeight"] = _r(max(0.0, 1000 * (lo[2] - H)), 2)
    if not kicker:
        warnings.append("nessun kicker riconosciuto: il davanti del robot è l'asse +X di Fusion")

    # Electronics: one component per slot; a motor in the dribbler group drives the dribbler.
    new_components = []
    for g in groups:
        if not g["componente"] or g["ruolo"] == "ignora":
            continue
        kind = g["dati_componente"]["tipo"]
        slot = "dribbler" if kind == "motore" and g["ruolo"] == "dribbler" else TYPE_SLOT.get(kind)
        if slot in slots and slots[slot] != g["componente"]:
            warnings.append("due componenti diversi per %s (%s e %s): uso %s"
                            % (components.SLOTS[slot][0], slots[slot], g["componente"], slots[slot]))
            continue
        slots[slot] = g["componente"]
        if g["nuovo"] and all(c["id"] != g["componente"] for c in new_components):
            new_components.append({"id": g["componente"], "tipo": kind, "nome": g["dati_componente"]["nome"],
                                   "dati": g["dati_componente"]})

    wiring, wiring_warnings = trim_wiring(fields)
    warnings.extend(wiring_warnings)
    if wiring is not None:
        fields["wiring"] = wiring

    outlines = [{"ruolo": g["ruolo"], "gruppo": i, "punti": [[_r(x, 4), _r(y, 4)] for x, y in
                                                            _hull([(p[0], p[1]) for p in g["_points"]])]}
                for i, g in enumerate(groups) if g["_points"]]
    triangles = sum(len(p["triangoli"]) for p in parts)
    if triangles > 200000:
        warnings.append("%d triangoli: la vista 3D sarà lenta, esporta con qualità più bassa" % triangles)
    out_groups = [{"indice": i, "nome": g["nome"], "percorso": g["percorso"], "ruolo": g["ruolo"],
                   "automatico": g["automatico"], "componente": g["componente"], "nuovo": g["nuovo"],
                   "centro": g["centro"], "parti": len(g["parti"])} for i, g in enumerate(groups)]
    return {"documento": export.get("documento", ""), "gruppi": out_groups,
            "ruoli": [{"id": r, "label": ROLE_LABELS[r]} for r in ROLE_IDS],
            "campi": fields, "componenti": slots,
            "nuovi_componenti": [{k: c[k] for k in ("id", "tipo", "nome")} for c in new_components],
            "avvisi": warnings, "alto": alto, "rotazione": turn, "triangoli": triangles,
            "anteprima": {"contorni": outlines, "raggio": fields.get("bodyRadius", 0.1085)},
            "_groups": groups, "_local": local, "_new": new_components}


# ---- Wiring ------------------------------------------------------------------------------------

WIRING_LINE = re.compile(r"^\s*(ir|line|ultrasonic|motor|encoder)\s+(\d+)(?:\s*-\s*(\d+))?\s*=\s*(.*)$", re.I)
COUNT_FIELD = {"ir": "irSensorAngles", "line": "lineSensorAngles", "ultrasonic": "ultrasonicAngles",
               "motor": "wheelAngles", "encoder": "wheelAngles"}


def trim_wiring(fields, proto=None):
    """(wiring lines, warnings) of the default wiring of the PROTO fitted to the devices of
    `fields` (fewer sensors: their pins are dropped), or (None, warnings) if it fits as it is."""
    defaults = {f["name"]: f["default"] for f in (proto or robots.proto_fields())}
    lines, out, warnings, changed = defaults["wiring"], [], [], False
    covered = {}
    for line in lines:
        m = WIRING_LINE.match(line)
        if m:
            kind = m.group(1).lower()
            covered[kind] = max(covered.get(kind, 0), int(m.group(3) or m.group(2)) + 1)
    for kind, n in covered.items():
        have = len(fields.get(COUNT_FIELD[kind], defaults[COUNT_FIELD[kind]]))
        if have > n and kind != "encoder":
            warnings.append("%s da %d a %d senza pin nei collegamenti: aggiungili nella scheda Robot se lo sketch "
                            "li legge dai pin" % (robots.DEVICE_NAMES[kind], n, have - 1))
    for line in lines:
        m = WIRING_LINE.match(line)
        if not m:
            out.append(line)
            continue
        kind, first, last, rest = m.group(1).lower(), int(m.group(2)), m.group(3), m.group(4)
        last = int(last) if last is not None else first
        have = len(fields.get(COUNT_FIELD[kind], defaults[COUNT_FIELD[kind]]))
        if first >= have:
            changed = True
            continue
        if last >= have:
            changed = True
            n = have - first
            if rest.lower().startswith("mux"):
                pins = rest
            else:
                pins = " ".join(rest.split()[:n])
            line = ("%s %d = %s" % (kind, first, pins)) if n == 1 else ("%s %d-%d = %s" % (kind, first, have - 1, pins))
        out.append(line)
    return (out if changed else None), warnings


# ---- Writing -------------------------------------------------------------------------------------

def mesh_files(result, export, max_files=MAX_MESH_FILES):
    """[(colour or None, obj text)] of the shape: the bodies drawn (not wheels, camera or
    ignored), in robot coordinates, one OBJ per colour."""
    by_color = {}
    for g in result["_groups"]:
        if g["ruolo"] in NOT_IN_SHAPE:
            continue
        for k in g["parti"]:
            c = export["parti"][k]["colore"]
            key = tuple(round(x, 2) for x in c) if c else None
            by_color.setdefault(key, []).append(k)
    keys = sorted(by_color, key=lambda c: -sum(len(export["parti"][k]["triangoli"]) for k in by_color[c]))
    if len(keys) > max_files:  # the rarest colours join the last one
        for c in keys[max_files:]:
            by_color[keys[max_files - 1]].extend(by_color.pop(c))
        keys = keys[:max_files]
    out = []
    for c in keys:
        lines, base = ["# ICARO Sim: shape imported from Fusion (metres, robot frame)"], 1
        for k in by_color[c]:
            vs = result["_local"][k]
            lines.extend("v %.6f %.6f %.6f" % p for p in vs)
            lines.extend("f %d %d %d" % (a + base, b + base, d + base) for a, b, d in export["parti"][k]["triangoli"])
            base += len(vs)
        out.append((list(c) if c else None, "\n".join(lines) + "\n"))
    return out


def import_robot(data, filename, name, options=None, robots_folder=robots.FOLDER,
                 components_folder=components.FOLDER):
    """Writes robots/<name>.json and robots/<name>/mesh_<k>.obj from an export, saving the
    components described in Fusion; returns {robot, config, avvisi, nuovi_componenti}."""
    if not isinstance(name, str) or not NAME.match(name) or name == robots.STANDARD:
        _err("nome del robot non valido: solo lettere minuscole, cifre e _, inizia con una lettera")
    export = read_export(data, filename)
    result = analyze(export, options, components_folder)
    saved_components = []
    for c in result["_new"]:
        path = components.path_of(c["id"], components_folder)
        if os.path.exists(path):
            result["avvisi"].append("il componente %s c'era già: uso quello di componenti/" % c["id"])
            continue
        try:
            components.save(c["id"], c["dati"], components_folder)
        except components.ComponentError as e:
            _err(str(e))
        saved_components.append(c["id"])
    folder = os.path.join(robots_folder, name)
    meshes = mesh_files(result, export)
    config = dict(result["campi"])
    if result["componenti"]:
        config[robots.SLOTS_KEY] = dict(result["componenti"])
    if meshes:
        config["bodyMeshes"] = ["../robots/%s/mesh_%d.obj" % (name, k) for k in range(len(meshes))]
        default = [0.22, 0.22, 0.24]
        config["bodyMeshColors"] = [c or default for c, _ in meshes]
    fields = robots.proto_fields()
    old = robots.COMPONENTS[0]
    robots.COMPONENTS[0] = components_folder
    try:
        driver = result["componenti"].get("driver_motori")
        if driver:  # the default wiring has pwm= dir= inputs: fit them to the driver chosen
            interface = components.load(driver, components_folder)["parametri"].get("interfaccia", "pwm_dir")
            lines = config.get("wiring") or {f["name"]: f["default"] for f in fields}["wiring"]
            if interface == "in1_in2":
                fitted = [re.sub(r"^(\s*motor\s+\d+\s*=\s*)pwm=(\S+)\s+dir=(\S+)", r"\1in1=\2 in2=\3", x) for x in lines]
            else:
                fitted = [re.sub(r"^(\s*motor\s+\d+\s*=\s*)in1=(\S+)\s+in2=(\S+)", r"\1pwm=\2 dir=\3", x) for x in lines]
            if fitted != lines:
                config["wiring"] = fitted
        try:
            robots.check_config(dict(config), fields)
        except UserError as e:
            if "wiring" not in str(e) or config.get("wiring") == []:
                raise
            result["avvisi"].append("i collegamenti standard non vanno bene per la scheda scelta (%s): rifalli "
                                    "nella scheda Robot" % e)
            config["wiring"] = []
        os.makedirs(folder, exist_ok=True)
        for old_mesh in os.listdir(folder):
            if re.match(r"^mesh_\d+\.obj$", old_mesh):
                os.remove(os.path.join(folder, old_mesh))
        for k, (_, text) in enumerate(meshes):
            with open(os.path.join(folder, "mesh_%d.obj" % k), "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
        written = robots.save_config(name, config, fields, robots_folder)
    except UserError as e:
        _err(str(e))
    finally:
        robots.COMPONENTS[0] = old
    if any(c["tipo"] == "microcontrollore" for c in result["_new"]):
        components.write_header(components_folder)
    return {"robot": name, "config": written, "avvisi": result["avvisi"], "nuovi_componenti": saved_components}


def public(result):
    """`result` of analyze() without its private keys (for JSON)."""
    return {k: v for k, v in result.items() if not k.startswith("_")}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Importa un robot esportato da Fusion (docs/FUSION.md).")
    ap.add_argument("file", help=".icaro.zip dello script ICARO Sim Export, o .obj/.stl")
    ap.add_argument("--nome", help="nome della configurazione da scrivere in robots/")
    ap.add_argument("--alto", choices=("z", "y"), help="asse verso l'alto in Fusion (di solito lo capisce da solo)")
    ap.add_argument("--rotazione", type=int, default=0, choices=(0, 90, 180, 270),
                    help="gradi da aggiungere al davanti (antiorario)")
    ap.add_argument("--analizza", action="store_true", help="mostra cosa riconosce, senza scrivere niente")
    args = ap.parse_args(argv)
    with open(args.file, "rb") as f:
        data = f.read()
    options = {"alto": args.alto, "rotazione": args.rotazione}
    try:
        if args.analizza or not args.nome:
            result = public(analyze(read_export(data, args.file), options))
            for g in result["gruppi"]:
                print("%-12s %-30s %s" % (g["ruolo"], g["nome"][:30], g["componente"] or ""))
            print(json.dumps({"campi": result["campi"], "componenti": result["componenti"]}, indent=2,
                             ensure_ascii=False))
            for w in result["avvisi"]:
                print("avviso:", w)
            return 0
        out = import_robot(data, args.file, args.nome, options)
    except FusionError as e:
        print("errore:", e, file=sys.stderr)
        return 1
    for w in out["avvisi"]:
        print("avviso:", w)
    print("scritto robots/%s.json" % out["robot"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
