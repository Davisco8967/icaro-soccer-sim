#!/usr/bin/env python3
"""Robot configurations of the team (app/icaro_app.py, scheda Robot).

A configuration is robots/<name>.json: only the IcaroRobot fields that differ from the
defaults in protos/IcaroRobot.proto, e.g. {"wheelAngles": [60, 180, 300], "mass": 1.3}.
The defaults stay in the PROTO, so no number is copied in two places. When a world is
started, the fields are written into its IcaroRobot nodes.
Python 3 standard library only.
"""

import json
import math
import os
import re

from sketches import NAME, UserError

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROTO = os.path.join(ROOT, "protos", "IcaroRobot.proto")
FOLDER = os.path.join(ROOT, "robots")
STANDARD = "standard"  # every field at its PROTO default

FIELD = re.compile(r"^\s*field\s+(\w+)(\{[^}]*\})?\s+(\w+)\s+(.*)$")
# Fields a configuration may set: the robot itself, not its place, name, program or team.
# An SFString is configurable only with a list of choices, e.g. SFString{"cono", "iperbole"}.
TYPES = ("SFFloat", "SFInt32", "SFBool", "SFColor", "MFFloat", "MFColor", "SFString")
NOT_CONFIGURABLE = ("supervisor", "synchronization", "teamChannel", "refereeChannel", "teamColor", "noiseSeed",
                    "telemetry", "omniScript")
# A free SFString written into a world (e.g. omniScript): a plain name, nothing to escape.
PLAIN_TEXT = re.compile(r"^[A-Za-z0-9_.\- ]{0,64}$")
MAX_LIST = 200  # MFFloat/MFColor items (a measured mirror profile is a long list of r, z)
TOP_FIELD = re.compile(r"^  (\w+)\b(.*)$")


def node_start(node):
    """Regular expression of the first line of a top level `node` of a world, with its DEF
    name in group 2 (e.g. "DEF Y1 IcaroRobot {"); a comment may follow the brace."""
    return re.compile(r"^(DEF (\w+) )?%s \{(\s*#.*)?$" % re.escape(node))


def _split_comment(rest):
    """(value text, comment) of what follows the field name; '#' never appears in a value here."""
    if "#" in rest:
        value, comment = rest.split("#", 1)
        return value.strip(), comment.strip()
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
            and (f["type"] != "SFString" or f.get("choices"))}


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
    raise UserError("tipo di campo non gestito: %s" % kind)


def check_config(config, fields):
    """`config` with every value checked against the PROTO `fields` (from proto_fields());
    UserError on an unknown field or a value of the wrong type."""
    if not isinstance(config, dict):
        raise UserError("la configurazione deve essere un oggetto JSON")
    allowed = configurable(fields)
    for name, value in config.items():
        if name not in allowed:
            raise UserError("campo sconosciuto o non modificabile: %s" % name)
        try:
            format_value(allowed[name]["type"], value, allowed[name].get("choices"))
        except UserError as e:
            raise UserError("%s: %s" % (name, e))
    return config


def only_changes(config, fields):
    """`config` without the values equal to the PROTO default (so the file holds only changes)."""
    defaults = {f["name"]: f["default"] for f in fields}
    return {k: v for k, v in config.items() if v != defaults.get(k)}


def set_fields(world, values, fields, def_name=None, node="IcaroRobot"):
    """World text with `values` ({field: value}) written into the `node` node `def_name`
    (every `node` node if None). Lines already setting those fields are replaced.
    `fields` is proto_fields() of the PROTO of `node`; `telemetry`, `camera` and
    `omniScript` of IcaroRobot may be set here too."""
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
