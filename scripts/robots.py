#!/usr/bin/env python3
"""Robot configurations of the team (app/icaro_app.py, scheda Robot).

A configuration is robots/<name>.json: only the IcaroRobot fields that differ from the
defaults in protos/IcaroRobot.proto, e.g. {"wheelAngles": [60, 180, 300], "mass": 1.3}, and
the electronic components of its slots, {"componenti": {"kicker": "mio_solenoide"}}
(scripts/components.py: they give fields too, a field written here wins).
The defaults stay in the PROTO, so no number is copied in two places. When a world is
started, the fields are written into its IcaroRobot nodes.
Python 3 standard library only.
"""

import json
import math
import os
import re

import boards
import components
import files
import parts
from sketches import NAME, UserError

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROTO = os.path.join(ROOT, "protos", "IcaroRobot.proto")
FOLDER = os.path.join(ROOT, "robots")
STANDARD = "standard"  # every field at its PROTO default

FIELD = re.compile(r"^\s*field\s+(\w+)(\{[^}]*\})?\s+(\w+)\s+(.*)$")
# Fields a configuration may set: the robot itself, not its place, name, program or team.
# An SFString is configurable only with a list of choices, e.g. SFString{"cono", "iperbole"};
# an MFString only if it has a check in CHECKS (the wiring).
TYPES = ("SFFloat", "SFInt32", "SFBool", "SFColor", "MFFloat", "MFColor", "SFString", "MFString")
NOT_CONFIGURABLE = ("supervisor", "synchronization", "teamChannel", "refereeChannel", "teamColor", "noiseSeed",
                    "telemetry", "omniScript", "controllerArgs", "robotNumber")
# A free SFString written into a world (e.g. omniScript): a plain name, nothing to escape.
PLAIN_TEXT = re.compile(r"^[A-Za-z0-9_.\- ]{0,64}$")
# One line of an MFString written into a world: nothing to escape in VRML (no '"' or '\\'),
# and none of the separators of Robot.customData (';' between keys, '|' between lines).
LINE_TEXT = re.compile(r'^[^"\\;|\x00-\x1f]{0,200}$')
LONG_LINE = re.compile(r'^[^"\\;|\x00-\x1f]*$')
GENERATED = ("i2cDevices",)  # fields only the simulator writes: their lines can be longer
MAX_LIST = 200  # MFFloat/MFColor/MFString items (a measured mirror profile is a long list of r, z)
TOP_FIELD = re.compile(r"^  (\w+)\b(.*)$")


def node_start(node):
    """Regular expression of the first line of a top level `node` of a world, with its DEF
    name in group 2 (e.g. "DEF Y1 IcaroRobot {"); a comment may follow the brace."""
    return re.compile(r"^(DEF (\w+) )?%s \{(\s*#.*)?$" % re.escape(node))


def _split_comment(rest):
    """(value text, comment) of what follows the field name: the comment starts at the first
    '#' outside a quoted string (a wiring line may have its own '#' comment)."""
    quoted = False
    for i, c in enumerate(rest):
        if c == '"':
            quoted = not quoted
        elif c == "#" and not quoted:
            return rest[:i].strip(), rest[i + 1:].strip()
    return rest.strip(), ""


def parse_value(kind, text):
    """Python value of a VRML field value of type `kind` (as written in a PROTO or world)."""
    numbers = lambda s: [float(x) for x in s.replace(",", " ").split()]  # noqa: E731
    if kind == "SFFloat":
        return float(text)
    if kind == "SFInt32":
        return int(text)
    if kind == "SFBool":
        return text == "TRUE"
    if kind == "SFColor":
        return numbers(text)
    if kind == "MFFloat":
        return numbers(text.strip("[]"))
    if kind == "MFColor":
        return [numbers(c) for c in text.strip("[]").split(",") if c.strip()]
    if kind == "SFString":
        return text.strip('"')
    if kind == "MFString":
        return re.findall(r'"([^"]*)"', text)
    return text


def proto_fields(path=PROTO):
    """[{name, type, default, comment, knob}] of the interface of a PROTO file, in order."""
    fields, inside = [], False
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.startswith("PROTO "):
                inside = True
                continue
            if inside and line.strip() == "]":
                break
            m = FIELD.match(line) if inside else None
            if not m:
                continue
            kind, choices, name, rest = m.groups()
            text, comment = _split_comment(rest)
            knob = "[knob]" in comment
            field = {"name": name, "type": kind, "default": parse_value(kind, text),
                     "comment": comment.replace("[knob]", "").strip(), "knob": knob}
            if choices:
                field["choices"] = re.findall(r'"([^"]*)"', choices)
            fields.append(field)
    return fields


def configurable(fields):
    """{name: field} of the fields a configuration may set."""
    return {f["name"]: f for f in fields if f["type"] in TYPES and f["name"] not in NOT_CONFIGURABLE
            and (f["type"] != "SFString" or f.get("choices")) and (f["type"] != "MFString" or f["name"] in CHECKS)}


def _number(v):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise UserError("valore non numerico: %r" % (v,))
    return float(v)


def _color(v):
    if not isinstance(v, list) or len(v) != 3 or not all(0 <= _number(c) <= 1 for c in v):
        raise UserError("un colore sono 3 numeri tra 0 e 1: %r" % (v,))
    return [float(c) for c in v]


def _num_text(v):
    return format(float(v), ".9g")


def format_value(kind, value, choices=None, generated=False):
    """VRML text of `value` for a field of type `kind` (and its `choices`, if any);
    UserError if the value does not fit. generated: a field of GENERATED."""
    if kind == "SFFloat":
        return _num_text(_number(value))
    if kind == "SFInt32":
        if isinstance(value, bool) or not isinstance(value, int):
            raise UserError("serve un numero intero: %r" % (value,))
        return str(value)
    if kind == "SFBool":
        if not isinstance(value, bool):
            raise UserError("serve vero o falso: %r" % (value,))
        return "TRUE" if value else "FALSE"
    if kind == "SFColor":
        return " ".join(_num_text(c) for c in _color(value))
    if kind == "MFFloat":
        if not isinstance(value, list) or len(value) > MAX_LIST:
            raise UserError("serve una lista di numeri: %r" % (value,))
        return "[" + " ".join(_num_text(_number(x)) for x in value) + "]"
    if kind == "SFString":
        if not isinstance(value, str):
            raise UserError("serve un testo: %r" % (value,))
        if choices:
            if value not in choices:
                raise UserError("%r non è tra le scelte: %s" % (value, ", ".join(choices)))
        elif not PLAIN_TEXT.match(value):
            raise UserError("testo non valido (solo lettere, cifre, _ . -): %r" % (value,))
        return '"%s"' % value
    if kind == "MFColor":
        if not isinstance(value, list) or len(value) > MAX_LIST:
            raise UserError("serve una lista di colori: %r" % (value,))
        return "[" + ", ".join(" ".join(_num_text(c) for c in _color(x)) for x in value) + "]"
    if kind == "MFString":
        if not isinstance(value, list) or len(value) > MAX_LIST:
            raise UserError("serve una lista di righe: %r" % (value,))
        for line in value:
            if not isinstance(line, str) or not (LONG_LINE if generated else LINE_TEXT).match(line):
                raise UserError('riga non valida (al massimo 200 caratteri, senza " \\ ; |): %r' % (line,))
        return "[" + " ".join('"%s"' % line for line in value) + "]"
    raise UserError("tipo di campo non gestito: %s" % kind)


# ---- Wiring (docs/TEENSY_VIRTUALE.md §3.2): pins of the devices, for sketches built for a
# board. The devices a robot has follow from its other fields (hal_webots.cpp).
DEVICE_COUNTS = {"ir": "irSensorAngles", "line": "lineSensorAngles", "ultrasonic": "ultrasonicAngles",
                 "motor": "wheelAngles", "encoder": "wheelAngles", "led": "ledColors"}
WIRING_DEVICE = re.compile(r"^\s*(ir|line|ultrasonic|motor|encoder|led)\s+(\d+)(?:\s*-\s*(\d+))?\s*=", re.I)
DEVICE_NAMES = {"ir": "sensori IR", "line": "sensori di linea", "ultrasonic": "ultrasuoni", "motor": "motori",
                "encoder": "encoder", "led": "LED"}


def wiring_board(config):
    """Board id the wiring of `config` is for: its microcontroller (componenti), or the
    Teensy 4.1 of the robot."""
    return components.wiring_board(config, COMPONENTS[0]) or boards.WIRING_BOARD


def wiring_problems(lines, config, fields):
    """Errors (Italian) of the wiring `lines` for a robot with configuration `config`: the
    syntax and the pins on its board (boards.check_wiring), the driver and multiplexers of
    its components, then devices the robot does not have (e.g. "ir 16" on a robot with 16
    sensors, 0-15)."""
    errors = boards.check_wiring(lines, wiring_board(config))
    if errors:
        return errors
    try:
        errors = components.check_wiring_components(lines, config, COMPONENTS[0])
    except components.ComponentError as e:
        return [str(e)]
    if errors:
        return errors
    values = {f["name"]: f["default"] for f in fields}
    values.update(expand(config))
    for n, line in enumerate(lines, 1):
        m = WIRING_DEVICE.match(line.split("#", 1)[0])
        if not m:
            continue
        kind = m.group(1).lower()
        last = int(m.group(3) if m.group(3) is not None else m.group(2))
        have = len(values.get(DEVICE_COUNTS[kind]) or [])
        if last >= have:
            errors.append("riga %d (%s): il robot ha %d %s (da 0 a %d)" % (n, line, have, DEVICE_NAMES[kind], have - 1)
                          if have else "riga %d (%s): il robot non ha %s" % (n, line, DEVICE_NAMES[kind]))
    counts = {kind: len(values.get(field) or []) for kind, field in DEVICE_COUNTS.items()}
    return errors + components.device_problems(boards.sensors_of(lines), counts, COMPONENTS[0])


# A shape imported from Fusion (scripts/fusion_import.py): a mesh file under robots/, as seen
# from worlds/ and protos/ (both next to robots/).
MESH_PATH = re.compile(r"^\.\./robots/[a-z][a-z0-9_]{0,30}/[A-Za-z0-9_.\-]{1,64}\.(obj|stl)$")
MAX_MESHES = 32  # the PROTO draws at most these


def mesh_problems(lines, config, fields):
    """Errors (Italian) of bodyMeshes: paths of mesh files under robots/<name>/."""
    if len(lines) > MAX_MESHES:
        return ["al massimo %d file di forma" % MAX_MESHES]
    return ["%s: serve un file .obj o .stl in robots/<nome>/, scritto ../robots/<nome>/<file>" % line
            for line in lines if not MESH_PATH.match(line)]


# ---- Limits: the PROTO replaces a value out of its range with the default, with only a line in
# Webots' console, so the robot tried would not be the robot designed. The ranges are read from
# the calls of the PROTO that check them (no number is copied here).
LIMIT = re.compile(r"\b(?:checked|mmOf)\(fields\.(\w+), '(\w+)', ([^,()]+), ([^,()]+)\)")
BALL_RADIUS = re.compile(r"const BALL_R = ([\d.]+) / 2;")
_limits_cache = {}


def proto_limits(path=PROTO):
    """{field: (lowest, highest)} as written in the PROTO: numbers, or expressions with H (body
    height) and BALL_R (ball radius)."""
    if path not in _limits_cache:
        with open(path, encoding="utf-8") as f:
            text = f.read()
        ball = BALL_RADIUS.search(text)
        _limits_cache[path] = ({name: (lo.strip(), hi.strip()) for name, _, lo, hi in LIMIT.findall(text)},
                               float(ball.group(1)) / 2 if ball else 0.0)
    return _limits_cache[path]


def _limit_value(text, height, ball_radius):
    """Value of a limit such as "0.3", "H", "H - 0.02" or "2 * BALL_R + 0.004"."""
    names = {"H": height, "BALL_R": ball_radius}
    total, sign = 0.0, 1
    for term in re.split(r" ([+-]) ", text):
        if term in ("+", "-"):
            sign = 1 if term == "+" else -1
            continue
        product = 1.0
        for factor in term.split(" * "):
            product *= names[factor] if factor in names else float(factor)
        total += sign * product
    return total


def _shown(v):
    return format(v, ".4g").replace(".", ",")


def _positive_definite(m):
    """As the check of bodyInertia in the PROTO: [ixx, iyy, izz, ixy, ixz, iyz]."""
    if len(m) != 6:
        return False
    a, b, c, d, e, f = m
    return a > 0 and a * b - d * d > 0 and a * (b * c - f * f) - d * (d * c - f * e) + e * (d * f - b * e) > 0


def limit_problems(config, fields, path=PROTO):
    """Errors (Italian) of a configuration whose values the PROTO would not use: out of range,
    lists too short or too long, masses that do not add up. Only what the configuration
    changes is checked, on the robot it gives."""
    given = expand(config)
    values = {f["name"]: f["default"] for f in fields}
    values.update(given)
    if "wheelAngles" not in values:
        return []  # not the fields of IcaroRobot
    limits, ball_radius = proto_limits(path)
    height = values.get("bodyHeight", 0)
    errors = []
    for name, (lo, hi) in limits.items():
        # The limits of some fields move with the body height.
        if name not in given and not ("H" in hi.split() and "bodyHeight" in given):
            continue
        low, high = _limit_value(lo, height, ball_radius), _limit_value(hi, height, ball_radius)
        if not low <= values[name] <= high:
            errors.append("%s: %s è fuori dai limiti, da %s a %s" % (name, _shown(values[name]), _shown(low), _shown(high)))
    if len(values["wheelAngles"]) < 3:
        errors.append("wheelAngles: servono almeno 3 ruote")
    for name in ("wheelAngles", "irSensorAngles", "lineSensorAngles", "ultrasonicAngles"):
        if any(not -360 <= a <= 360 for a in values[name]):
            errors.append("%s: gli angoli vanno da -360 a 360 gradi" % name)
    if any(not 0 <= g <= 2 for g in values["motorGains"]):
        errors.append("motorGains: ogni valore va da 0 a 2 (1 = come il datasheet)")
    if len(values["motorGains"]) > len(values["wheelAngles"]):
        errors.append("motorGains: più valori (%d) che ruote (%d)" % (len(values["motorGains"]), len(values["wheelAngles"])))
    if len(values["irResponseAngles"]) < 2 or len(values["irResponseAngles"]) != len(values["irResponseGains"]):
        errors.append("irResponseAngles e irResponseGains: servono due liste lunghe uguali, di almeno 2 valori")
    inertia = values["bodyInertia"]
    if inertia and not _positive_definite(inertia):
        errors.append("bodyInertia: servono 6 numeri (ixx iyy izz ixy ixz iyz) di un corpo possibile")
    if any(n in given and abs(values[n]) > values["bodyRadius"] for n in ("centerOfMassX", "centerOfMassY")):
        errors.append("centerOfMassX e centerOfMassY: il baricentro è fuori dal corpo")
    if len(values["ledColors"]) > 8:
        errors.append("ledColors: al massimo 8 LED")
    if values["batteryEmptyVoltage"] > values["batteryVoltage"]:
        errors.append("batteryEmptyVoltage: la tensione da scarica supera quella a inizio partita")
    parts = (len(values["wheelAngles"]) * values["wheelMass"] + values["kickerMass"] + values["dribblerMass"]
             + (values["omniMass"] if values["omniCamera"] else 0))
    if values["mass"] <= parts + 0.1:
        errors.append("mass: %s kg non bastano, solo ruote, kicker, dribbler e camera pesano %s kg (al corpo ne servono"
                      " almeno 0,1)" % (_shown(values["mass"]), _shown(parts)))
    return errors


# Checks of a whole value beyond its type: field -> function(value, config, fields) -> [errors].
CHECKS = {"wiring": wiring_problems, "bodyMeshes": mesh_problems}


# Folder of the components (a list, so the tests and the app can point it elsewhere).
COMPONENTS = [components.FOLDER]
SLOTS_KEY = "componenti"
PARTS_KEY = parts.KEY          # the parts list: mass, centre of mass and inertia (parts.py)
PARTS_FIELDS = parts.FIELDS
MAX_MASS = 1.5                 # kg, regolamento 2026 Soccer Infrared (SPEC §4)
SPECIAL_KEYS = (SLOTS_KEY, PARTS_KEY)  # keys of a configuration that are not PROTO fields


_defaults_cache = {}


def _defaults(path=PROTO):
    """{field: default} of the PROTO (a new dict)."""
    if path not in _defaults_cache:
        _defaults_cache[path] = {f["name"]: f["default"] for f in proto_fields(path)}
    return dict(_defaults_cache[path])


def expand(config):
    """`config` with its components (components.expand) and its parts list (parts.fields_of)
    turned into fields."""
    try:
        config = components.expand(config, COMPONENTS[0])
        listed = config.pop(PARTS_KEY, None)
        if listed is not None:
            values = _defaults()
            values.update((k, v) for k, v in config.items() if k not in PARTS_FIELDS)
            config.update(parts.fields_of(listed, values))
        return config
    except (components.ComponentError, parts.PartsError) as e:
        raise UserError(str(e))


def check_config(config, fields, limits=True):
    """`config` with every value checked against the PROTO `fields` (from proto_fields());
    UserError on an unknown field, a value of the wrong type, a value the PROTO would not use
    (limit_problems; not with limits=False), a wrong component or a wrong wiring."""
    if not isinstance(config, dict):
        raise UserError("la configurazione deve essere un oggetto JSON")
    allowed = configurable(fields)
    if SLOTS_KEY in config:
        if not config[SLOTS_KEY]:
            config = {k: v for k, v in config.items() if k != SLOTS_KEY}
        else:
            for name, value in expand({SLOTS_KEY: config[SLOTS_KEY]}).items():
                format_value(allowed[name]["type"], value)
    if PARTS_KEY in config:
        if not config[PARTS_KEY]:
            config = {k: v for k, v in config.items() if k != PARTS_KEY}
        else:
            expand({PARTS_KEY: config[PARTS_KEY]})
            twice = [n for n in PARTS_FIELDS if n in config]
            if twice:
                raise UserError("%s: con la distinta dei pezzi si calcola da solo, toglilo dai campi" % ", ".join(twice))
    for name, value in config.items():
        if name in SPECIAL_KEYS:
            continue
        if name not in allowed:
            raise UserError("campo sconosciuto o non modificabile: %s" % name)
        try:
            format_value(allowed[name]["type"], value, allowed[name].get("choices"))
        except UserError as e:
            raise UserError("%s: %s" % (name, e))
    errors = limit_problems(config, fields) if limits else []
    if errors:
        raise UserError("; ".join(errors))
    defaults = {f["name"]: f["default"] for f in fields}
    for name, check in CHECKS.items():
        # With components, the default wiring must fit them too (e.g. another board).
        if name in config or config.get(SLOTS_KEY):
            errors = check(config.get(name, defaults.get(name)), config, fields)
            if errors:
                raise UserError("%s: %s" % (name, "; ".join(errors)))
    return config


def only_changes(config, fields):
    """`config` without the values equal to the PROTO default (so the file holds only changes);
    a value that differs from what a component gives stays, as it wins over it."""
    defaults = {f["name"]: f["default"] for f in fields}
    given = expand({SLOTS_KEY: config[SLOTS_KEY]}) if config.get(SLOTS_KEY) else {}
    return {k: v for k, v in config.items() if (k not in SPECIAL_KEYS or v)
            and (v != defaults.get(k) or (k in given and v != given[k]))}


def set_fields(world, values, fields, def_name=None, node="IcaroRobot"):
    """World text with `values` ({field: value}) written into the `node` node `def_name`
    (every `node` node if None). Lines already setting those fields are replaced.
    `fields` is proto_fields() of the PROTO of `node`; `telemetry`, `camera` and
    `omniScript` of IcaroRobot may be set here too."""
    if SLOTS_KEY in values or PARTS_KEY in values:
        values = expand(values)
    sensors = [cid for _, cid in boards.sensors_of(values.get("wiring") or [])]
    if sensors:  # the robot carries the registers of the chips its wiring names
        try:
            values = dict(values, i2cDevices=components.device_lines(sensors, COMPONENTS[0]))
        except components.ComponentError as e:
            raise UserError("wiring: %s" % e)
    by_name = {f["name"]: f for f in fields}
    for name in values:
        if name not in by_name or by_name[name]["type"] not in TYPES or name in ("name", "controller"):
            raise UserError("campo sconosciuto o non modificabile: %s" % name)
    new_lines = ["  %s %s" % (n, format_value(by_name[n]["type"], v, by_name[n].get("choices"), n in GENERATED))
                 for n, v in values.items()]
    start = node_start(node)
    out, lines, i, found = [], world.split("\n"), 0, 0
    while i < len(lines):
        line = lines[i]
        m = start.match(line)
        out.append(line)
        i += 1
        if not m or (def_name is not None and m.group(2) != def_name):
            continue
        found += 1
        out.extend(new_lines)
        # Copy the node up to its closing brace, without the lines of the fields set above.
        while i < len(lines) and lines[i] != "}":
            f = TOP_FIELD.match(lines[i])
            if f and f.group(1) in values:
                multi = f.group(2).strip().endswith("[")
                i += 1
                while multi and i < len(lines) and lines[i].strip() != "]":
                    i += 1
                i += multi
                continue
            out.append(lines[i])
            i += 1
    if not found:
        raise UserError("nel mondo non c'è un %s %s" % (node, def_name or ""))
    return "\n".join(out)


def config_path(name, folder=FOLDER):
    return os.path.join(folder, name + ".json")


def list_configs(folder=FOLDER):
    """Names of the saved configurations, STANDARD first (it always exists, even with no file)."""
    names = set()
    if os.path.isdir(folder):
        names = {n[:-5] for n in os.listdir(folder) if n.endswith(".json") and NAME.match(n[:-5])}
    names.discard(STANDARD)
    return [STANDARD] + sorted(names)


def configs_using_component(cid, folder=FOLDER):
    """Names of the saved configurations whose "componenti" pick component `cid`, or whose
    wiring has it as a "sensor"."""
    users = []
    for name in list_configs(folder):
        try:
            with open(config_path(name, folder), encoding="utf-8") as f:
                config = files.load_json(f)
            slots, wiring = config.get("componenti") or {}, config.get("wiring") or []
        except (OSError, ValueError, AttributeError):
            continue
        if (isinstance(slots, dict) and cid in slots.values()) or \
                (isinstance(wiring, list) and cid in [c for _, c in boards.sensors_of(wiring)]):
            users.append(name)
    return users


def load_config(name, fields, folder=FOLDER, limits=True):
    """{field: value} of configuration `name` ({} for STANDARD without a file), checked. With
    limits=False values out of range are let through: the Costruttore opens them to be fixed."""
    if not isinstance(name, str) or not NAME.match(name):
        raise UserError("nome di configurazione non valido: %r" % (name,))
    path = config_path(name, folder)
    if not os.path.isfile(path):
        if name == STANDARD:
            return {}
        raise UserError("configurazione robot sconosciuta: %s" % name)
    with open(path, encoding="utf-8") as f:
        try:
            config = files.load_json(f)
        except ValueError as e:
            raise UserError("robots/%s.json non è JSON valido: %s" % (name, e))
    return check_config(config, fields, limits)


def save_config(name, config, fields, folder=FOLDER):
    """Writes robots/<name>.json with only the changed fields; returns what was written."""
    if not isinstance(name, str) or not NAME.match(name):
        raise UserError("nome non valido: solo lettere minuscole, cifre e _, inizia con una lettera")
    config = only_changes(check_config(config, fields), fields)
    os.makedirs(folder, exist_ok=True)
    files.write_whole(config_path(name, folder), json.dumps(config, indent=2, sort_keys=True) + "\n")
    return config


def delete_config(name, folder=FOLDER):
    if name == STANDARD:
        raise UserError("la configurazione standard non si cancella")
    if not isinstance(name, str) or not NAME.match(name) or not os.path.isfile(config_path(name, folder)):
        raise UserError("configurazione robot sconosciuta: %s" % (name,))
    os.remove(config_path(name, folder))
    shape = os.path.join(folder, name)  # meshes of a robot imported from Fusion
    if os.path.isdir(shape):
        for f in os.listdir(shape):
            if re.match(r"^mesh_\d+\.obj$", f):
                os.remove(os.path.join(shape, f))
        if not os.listdir(shape):
            os.rmdir(shape)
