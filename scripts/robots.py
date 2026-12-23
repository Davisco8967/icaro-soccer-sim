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


def format_value(kind, value, choices=None):
    """VRML text of `value` for a field of type `kind` (and its `choices`, if any);
    UserError if the value does not fit."""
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
            if not isinstance(line, str) or not LINE_TEXT.match(line):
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
    return errors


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


# Checks of a whole value beyond its type: field -> function(value, config, fields) -> [errors].
CHECKS = {"wiring": wiring_problems, "bodyMeshes": mesh_problems}


# Folder of the components (a list, so the tests and the app can point it elsewhere).
COMPONENTS = [components.FOLDER]
SLOTS_KEY = "componenti"


def expand(config):
    """`config` with its components turned into fields (components.expand)."""
    try:
        return components.expand(config, COMPONENTS[0])
    except components.ComponentError as e:
        raise UserError(str(e))


def check_config(config, fields):
    """`config` with every value checked against the PROTO `fields` (from proto_fields());
    UserError on an unknown field, a value of the wrong type, a wrong component or a wrong
    wiring."""
    if not isinstance(config, dict):
        raise UserError("la configurazione deve essere un oggetto JSON")
    allowed = configurable(fields)
    if SLOTS_KEY in config:
        if not config[SLOTS_KEY]:
            config = {k: v for k, v in config.items() if k != SLOTS_KEY}
        else:
            for name, value in expand({SLOTS_KEY: config[SLOTS_KEY]}).items():
                format_value(allowed[name]["type"], value)
    for name, value in config.items():
        if name == SLOTS_KEY:
            continue
        if name not in allowed:
            raise UserError("campo sconosciuto o non modificabile: %s" % name)
        try:
            format_value(allowed[name]["type"], value, allowed[name].get("choices"))
        except UserError as e:
            raise UserError("%s: %s" % (name, e))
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
    return {k: v for k, v in config.items() if (k != SLOTS_KEY or v)
            and (v != defaults.get(k) or (k in given and v != given[k]))}


def set_fields(world, values, fields, def_name=None, node="IcaroRobot"):
    """World text with `values` ({field: value}) written into the `node` node `def_name`
    (every `node` node if None). Lines already setting those fields are replaced.
    `fields` is proto_fields() of the PROTO of `node`; `telemetry`, `camera` and
    `omniScript` of IcaroRobot may be set here too."""
    if SLOTS_KEY in values:
        values = expand(values)
    by_name = {f["name"]: f for f in fields}
    for name in values:
        if name not in by_name or by_name[name]["type"] not in TYPES or name in ("name", "controller"):
            raise UserError("campo sconosciuto o non modificabile: %s" % name)
    new_lines = ["  %s %s" % (n, format_value(by_name[n]["type"], v, by_name[n].get("choices")))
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
    """Names of the saved configurations whose "componenti" pick component `cid`."""
    users = []
    for name in list_configs(folder):
        try:
            with open(config_path(name, folder), encoding="utf-8") as f:
                slots = json.load(f).get("componenti") or {}
        except (OSError, ValueError, AttributeError):
            continue
        if isinstance(slots, dict) and cid in slots.values():
            users.append(name)
    return users


def load_config(name, fields, folder=FOLDER):
    """{field: value} of configuration `name` ({} for STANDARD without a file), checked."""
    if not isinstance(name, str) or not NAME.match(name):
        raise UserError("nome di configurazione non valido: %r" % (name,))
    path = config_path(name, folder)
    if not os.path.isfile(path):
        if name == STANDARD:
            return {}
        raise UserError("configurazione robot sconosciuta: %s" % name)
    with open(path, encoding="utf-8") as f:
        try:
            config = json.load(f)
        except ValueError as e:
            raise UserError("robots/%s.json non è JSON valido: %s" % (name, e))
    return check_config(config, fields)


def save_config(name, config, fields, folder=FOLDER):
    """Writes robots/<name>.json with only the changed fields; returns what was written."""
    if not isinstance(name, str) or not NAME.match(name):
        raise UserError("nome non valido: solo lettere minuscole, cifre e _, inizia con una lettera")
    config = only_changes(check_config(config, fields), fields)
    os.makedirs(folder, exist_ok=True)
    with open(config_path(name, folder), "w", encoding="utf-8", newline="\n") as f:
        json.dump(config, f, indent=2, sort_keys=True)
        f.write("\n")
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
