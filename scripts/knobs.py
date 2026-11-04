#!/usr/bin/env python3
"""Collects every [knob] of the simulator into docs/KNOBS.md (docs/ROADMAP.md fase 9).

The values stay where they are used (PROTO fields, referee defaults, texture colour):
this script only reads the lines marked "[knob]" and writes one table, so nothing is
copied by hand. After changing a knob:  python3 scripts/knobs.py
`make unit` fails if docs/KNOBS.md is out of date (tests/unit/test_knobs.py).
Python 3 standard library only.
"""

import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTPUT = os.path.join(ROOT, "docs", "KNOBS.md")

SOURCES = [
    ("protos/RCJWorldInfo.proto", "Mondo: passo di simulazione e contatti (in ogni mondo, `RCJWorldInfo { ... }`)"),
    ("protos/IcaroRobot.proto", "Robot (in ogni robot, `IcaroRobot { ... }`)"),
    ("protos/IRBall.proto", "Palla IR (`IRBall { ... }`)"),
    ("protos/RCJInfraredField.proto", "Campo (`RCJInfraredField { ... }`)"),
    ("protos/RCJHall.proto", "Sala: luci e pubblico (`RCJHall { ... }`)", "Camera omnidirezionale"),
    ("scripts/gen_field_texture.py", "Texture del campo (poi `python3 scripts/gen_field_texture.py`)"),
    ("controllers/referee/rcj_rules.py", "Arbitro (`controllerArgs` dell'arbitro o `rcj_rules.DEFAULTS`)"),
    ("libraries/openmv_sim/models.py", "Modelli OpenMV: sensore e tempi del processore (`libraries/openmv_sim/models.py`)",
     "Camera omnidirezionale"),
]

PROTO_FIELD = re.compile(r"^\s*field\s+\w+(?:\{[^}]*\})?\s+(\w+)\s+(.+?)\s+#\s*\[knob\]\s*(.*)$")
PY_DICT_ITEM = re.compile(r'^\s*"(\w+)":\s*([^,#]+),\s*#\s*(.*?)\[knob\]\s*(.*)$')
PY_ASSIGN = re.compile(r"^\s*([A-Z_]+)\s*=\s*([^#]+?)\s*#\s*\[knob\]\s*(.*)$")

# Section of docs/TARATURA.md that explains how to measure a knob (first match wins).
SECTIONS = [
    (("ballDribbler", "dribbler"), "Dribbler"),
    (("ballKicker", "kicker"), "Kicker"),
    (("ball", "centerOfMass"), "Palla"),
    (("wheelCarpet", "wheelLateral", "motor", "encoder"), "Trazione"),
    (("battery",), "Batteria"),
    (("ir",), "Anello IR"),
    (("line", "CARPET"), "Sensori di linea"),
    (("imu", "gyro"), "IMU"),
    (("ultrasonic",), "Ultrasuoni"),
    (("omni",), "Camera omnidirezionale"),
    (("robot", "wedge"), "Urti e campo"),
    (("half_length", "lop_time"), "Arbitro"),
    (("basicTimeStep", "randomSeed"), "Simulazione"),
]


def section(name):
    for prefixes, title in SECTIONS:
        if name.startswith(prefixes):
            return title
    return "Misure del robot"


def read_knobs(path):
    """[(name, default, note)] of the [knob] lines of one source file."""
    knobs = []
    with open(os.path.join(ROOT, path), encoding="utf-8") as f:
        for line in f:
            if "[knob]" not in line:
                continue
            m = PROTO_FIELD.match(line)
            if m:
                knobs.append((m.group(1), m.group(2).strip(), m.group(3).strip()))
                continue
            m = PY_DICT_ITEM.match(line)
            if m:
                note = (m.group(3).strip().rstrip(",") + " " + m.group(4).strip()).strip()
                knobs.append((m.group(1), m.group(2).strip(), note))
                continue
            m = PY_ASSIGN.match(line)
            if m:
                knobs.append((m.group(1), m.group(2).strip(), m.group(3).strip()))
    return knobs


def render():
    out = [
        "# Knob della simulazione",
        "",
        "Generato da `scripts/knobs.py`: non modificare a mano. I valori stanno nei file indicati",
        "(campi PROTO o costanti), qui sono solo raccolti. Come misurarli sul robot vero:",
        "[`TARATURA.md`](TARATURA.md), sezione indicata nell'ultima colonna.",
        "",
    ]
    total = 0
    for path, title, *fixed in SOURCES:
        knobs = read_knobs(path)
        total += len(knobs)
        out += ["## %s" % title, "", "File: `%s`" % path, "", "| Knob | Default | Note | Taratura |",
                "|---|---|---|---|"]
        for name, default, note in knobs:
            out.append("| `%s` | `%s` | %s | %s |" % (name, default.replace("|", "\\|"), note.replace("|", "\\|"),
                                                   fixed[0] if fixed else section(name)))
        out.append("")
    out.append("Totale: %d knob." % total)
    return "\n".join(out) + "\n"


def main(argv):
    text = render()
    if "--check" in argv:
        with open(OUTPUT, encoding="utf-8") as f:
            if f.read() != text:
                print("docs/KNOBS.md is out of date: run python3 scripts/knobs.py", file=sys.stderr)
                return 1
        return 0
    with open(OUTPUT, "w", encoding="utf-8") as f:
        f.write(text)
    print("wrote %s" % os.path.relpath(OUTPUT, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
