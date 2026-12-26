#!/usr/bin/env python3
"""Boards of the virtual core and the wiring check (docs/TEENSY_VIRTUALE.md §3.1-3.2).

The boards are read from libraries/arduino_sim/boards.h (the only place with their
numbers); check_wiring() is the twin of libraries/sim_models/pin_wiring.h for the app:
same syntax, same errors, messages in Italian. A sketch picks its board in
sketches/<name>/sketch.yaml (`default_fqbn: teensy:avr:teensy41`, the Arduino CLI format).
Python 3 standard library only.
"""

import os
import re
import sys

import components

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BOARDS_H = os.path.join(ROOT, "libraries", "arduino_sim", "boards.h")

GENERIC = "generic"
# The robot's board, for the wiring check of the app.
WIRING_BOARD = "teensy41"

_BOARD_BLOCK = re.compile(
    r"#(?:el)?if defined\(ARDUINO_SIM_BOARD_(\w+)\)\s*\n"
    r"\s*static const uint8_t analog\[\] = \{([^}]*)\};\s*\n"
    r"\s*static const I2cPins i2c\[\] = \{(.*)\};\s*\n"
    r"\s*static const BoardInfo b = \{\"(\w+)\", \"([^\"]+)\", true, (\d+),")
_I2C_PINS = re.compile(r"\{\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\}")
# The PWM mask of a BoardInfo: the expression after "analog, <count>,".
_PWM_MASK = re.compile(r"static const BoardInfo b = \{\"(\w+)\", \"[^\"]+\", true, \d+, analog, \d+,\s*(.*?),\s*\n")
_PWM_TERM = re.compile(r"range\((\d+),\s*(\d+)\)|bits\(\{([^}]*)\}\)")


def _pwm_pins(expr):
    """Pins of a pwmPins expression of boards.h: range(a, b) | bits({...}) | ..."""
    pins = set()
    for a, z, listed in _PWM_TERM.findall(expr):
        if listed:
            pins.update(int(x) for x in listed.replace(",", " ").split())
        else:
            pins.update(range(int(a), int(z) + 1))
    return sorted(pins)


def boards(path=BOARDS_H, folder=None):
    """[{id, macro, title, digital_pins, analog_pins, pwm_pins, i2c}] of the real boards in
    boards.h, then the microcontrollers of componenti/ (scripts/components.py, `folder`);
    i2c: [{wire, sda, scl}], the pin pairs of Wire (0), Wire1 (1), Wire2 (2)."""
    with open(path, encoding="utf-8") as f:
        text = f.read()
    pwm = {board_id: _pwm_pins(expr) for board_id, expr in _PWM_MASK.findall(text)}
    out = []
    for macro, analog, i2c, board_id, title, digital in _BOARD_BLOCK.findall(text):
        out.append({"id": board_id, "macro": macro, "title": title, "digital_pins": int(digital),
                    "analog_pins": [int(x) for x in analog.replace(",", " ").split()],
                    "pwm_pins": pwm.get(board_id, []),
                    "i2c": [{"wire": int(w), "sda": int(d), "scl": int(c)} for w, d, c in _I2C_PINS.findall(i2c)]})
    return out + components.boards(folder or components.FOLDER)


def board(board_id, path=BOARDS_H):
    for b in boards(path):
        if b["id"] == board_id:
            return b
    return None


def board_of_fqbn(fqbn, path=BOARDS_H):
    """Board id of an FQBN (teensy:avr:teensy41, icaro:sim:teensy41:usb=serial) or of a
    PlatformIO board name (teensy41); None if the simulator does not have that board."""
    if not isinstance(fqbn, str):
        return None
    parts = fqbn.strip().split(":")
    name = parts[2] if len(parts) >= 3 else parts[0]
    for b in boards(path):
        # A microcontroller of componenti/ also answers to its FQBN and its PlatformIO board.
        if name in (b["id"], b.get("platformio")) or (b.get("fqbn") and b["fqbn"].split(":")[2] == name):
            return b["id"]
    return None


# ---- Wiring (twin of libraries/sim_models/pin_wiring.h) ------------------------------
INDEXED = ("ir", "line", "ultrasonic", "motor", "encoder", "led", "switch", "push", "pot", "strip")
SINGLE = ("kicker", "dribbler", "ball", "button", "buzzer", "battery", "imu", "sensor", "display")
PIN_NAMES = ("pwm", "dir", "in1", "in2", "trig", "echo", "a", "b", "servo", "sig", "s0", "s1", "s2", "s3", "pin",
             "sda", "scl")
VALUE_NAMES = ("ratio", "present", "absent", "min", "max", "ch", "i2c", "mount", "count", "height", "value")
# BNO055 with COM3 low or high, SSD1306 with SA0 low or high, every address I2C does not
# reserve; Wire on the Teensy 4 when sda=/scl= are not given.
I2C_ADDRESSES = {"imu": (0x28, 0x29), "display": (0x3C, 0x3D), "sensor": range(0x08, 0x78)}
DEFAULT_SDA, DEFAULT_SCL = 18, 19
FLAGS = ("invert", "start", "switch", "mux", "bno055", "ssd1306", "on", "rgbw")
MAX_STRIP = 300  # LEDs of a strip


def _int(text):
    try:
        return int(text, 0)
    except ValueError:
        return None


def _number(text):
    v = _int(text)
    if v is not None:
        return float(v)
    try:
        return float(text)
    except ValueError:
        return None


def sensors_of(lines):
    """[(line number, component)] of the lines "sensor = <component> ..." of a wiring."""
    out = []
    for n, raw in enumerate(lines, 1):
        m = re.match(r"^\s*sensor\s*=\s*([^\s,=]+)(?![^\s,]*\s*=)", raw.split("#", 1)[0], re.I) if isinstance(raw, str) else None
        if m:
            out.append((n, m.group(1).lower()))
    return out


def check_wiring(lines, board_id=WIRING_BOARD, path=BOARDS_H):
    """Errors (Italian) of the wiring `lines` (the IcaroRobot field `wiring`) on board
    `board_id`; [] if it is right."""
    return _wiring(lines, board_id, path)[0]


def pin_usage(lines, board_id=WIRING_BOARD, path=BOARDS_H):
    """{pin: use} of the wiring `lines` on board `board_id`, e.g. {2: "motor 0 pwm",
    14: "ir 3", 18: "Wire SDA"}: the pins check_wiring accepts, line by line (a wrong
    line claims no pin)."""
    return _wiring(lines, board_id, path)[1]


def wiring_warnings(lines, board_id=WIRING_BOARD, path=BOARDS_H):
    """Lines that are accepted but will not work as meant on the real board: an analog reading on
    a pin without converter, a PWM on a pin that cannot do it. In Italian, for the page."""
    b = board(board_id, path)
    if b is None:
        return []
    out = []
    for pin, use in sorted(_wiring(lines, board_id, path)[1].items()):
        if re.match(r"(pot|line) \d+$|battery$|mux \d+ sig \(line\)$", use) and pin not in b["analog_pins"]:
            out.append("%s è sul pin %d, che sulla %s non legge tensioni (analogRead): serve un pin A0, A1…"
                       % (use, pin, b["title"]))
        if re.match(r"(motor \d+ (pwm|in1|in2)|dribbler pwm)$", use) and b["pwm_pins"] and pin not in b["pwm_pins"]:
            out.append("%s è sul pin %d, che sulla %s non fa il PWM: il motore va solo fermo o al massimo"
                       % (use, pin, b["title"]))
    return out


def _wiring(lines, board_id, path):
    """(errors, {pin: use}) of the wiring `lines`: check_wiring and pin_usage."""
    b = board(board_id, path)
    if b is None:
        return ["scheda sconosciuta: %s" % board_id], {}
    errors, used, uses, muxes, i2c_devices = [], {}, {}, [], set()
    for n, raw in enumerate(lines, 1):
        def error(msg):
            errors.append("riga %d (%s): %s" % (n, raw, msg))

        if not isinstance(raw, str):
            errors.append("riga %d: serve un testo" % n)
            continue
        line = raw.split("#", 1)[0].replace(",", " ").replace("\t", " ")
        if not line.strip():
            continue
        if any(c in raw for c in ';|"'):
            error("i caratteri ; | \" non sono ammessi")
            continue
        if "=" not in line:
            error('serve "<dispositivo> [numero] = <pin>"')
            continue
        head, rhs = line.split("=", 1)
        head = head.lower().split()
        if not head:
            error('serve "<dispositivo> [numero] = <pin>"')
            continue
        kind = head[0]
        if kind not in INDEXED and kind not in SINGLE:
            error('dispositivo sconosciuto "%s"' % kind)
            continue
        first = last = -1
        if kind in INDEXED:
            if len(head) != 2:
                error('"%s" vuole un numero o un intervallo, es. %s 0 o %s 0-3' % (kind, kind, kind))
                continue
            if "-" in head[1]:
                a, _, z = head[1].partition("-")
                first, last = _int(a), _int(z)
                if first is None or last is None or first < 0 or last < first:
                    error('intervallo non valido "%s"' % head[1])
                    continue
            else:
                first = last = _int(head[1])
                if first is None or first < 0:
                    error('numero non valido "%s"' % head[1])
                    continue
        elif len(head) != 1:
            error('"%s" non vuole un numero' % kind)
            continue
        count = last - first + 1
        # "trig = 10" written with spaces.
        tokens = re.sub(r"\s*=\s*", "=", rhs.strip()).split()
        bare = [t for t in tokens if "=" not in t]
        named = [tuple(t.split("=", 1)) for t in tokens if "=" in t]
        ok = True

        def pin_of(token):
            if token[:1] in ("A", "a"):
                a = _int(token[1:])
                if a is None or a < 0:
                    error('pin non valido "%s"' % token)
                    return None
                if a >= len(b["analog_pins"]):
                    error("%s non esiste sulla %s" % (token, b["title"]))
                    return None
                return b["analog_pins"][a]
            v = _int(token)
            if v is None or v < 0:
                error('pin non valido "%s"' % token)
                return None
            if v >= b["digital_pins"]:
                error("il pin %d non esiste sulla %s" % (v, b["title"]))
                return None
            return v

        pins, values, flags = {}, {}, set()
        for name, value in named:
            name = name.lower()
            if name in PIN_NAMES:
                p = pin_of(value)
                ok = ok and p is not None
                pins[name] = p
            elif name in VALUE_NAMES:
                # mount=p3 (the datasheet's name) or mount=3.
                v = _number(value[1:] if name == "mount" and value[:1] in ("p", "P") else value)
                if v is None:
                    error('valore non valido "%s" per %s' % (value, name))
                    ok = False
                values[name] = v
            elif name == "active":
                if value.lower() not in ("low", "high"):
                    error("active vuole low o high")
                    ok = False
            else:
                error('opzione sconosciuta "%s"' % name)
                ok = False
        bare_pins, component = [], None
        for t in bare:
            if kind == "sensor" and component is None:
                component = t.lower()
                continue
            if t.lower() in FLAGS:
                flags.add(t.lower())
                continue
            p = pin_of(t)
            ok = ok and p is not None
            bare_pins.append(p)
        if not ok:
            continue

        def claim(pin, what, use=None):
            if used.get(pin, what) != what:
                error("il pin %d è già usato da %s" % (pin, used[pin]))
                return False
            used[pin] = what
            uses.setdefault(pin, use or what)
            return True

        def only(*allowed):
            for name in pins:
                if name not in allowed:
                    error('"%s=" non è un\'opzione di %s' % (name, kind))
                    return False
            return True

        name = "%s %d" % (kind, first) if kind in INDEXED else kind
        if kind in ("ir", "line"):
            if "mux" in flags:
                if not only("s0", "s1", "s2", "s3", "sig") or bare_pins:
                    continue
                select = []
                for s in ("s0", "s1", "s2", "s3"):
                    if s not in pins:
                        break
                    select.append(pins[s])
                if "sig" not in pins or not select or len(pins) != len(select) + 1:
                    error("un multiplexer vuole sig= e s0=, s1=... in ordine")
                    continue
                ch0 = int(values.get("ch", 0))
                if ch0 < 0 or ch0 + count > (1 << len(select)):
                    error("il multiplexer ha %d canali" % (1 << len(select)))
                    continue
                key = (pins["sig"], tuple(select))
                if key not in muxes:
                    if not claim(pins["sig"], "mux sig %d" % len(muxes),
                                 "mux %d sig (%s)" % (len(muxes), kind)):
                        continue
                    if not all(used.get(s, "mux select").startswith("mux select")
                               and claim(s, "mux select", "mux %d s%d" % (len(muxes), i))
                               for i, s in enumerate(select)):
                        error("i pin di selezione sono già usati")
                        continue
                    muxes.append(key)
            else:
                if not only() or len(bare_pins) != count:
                    error("servono %d pin, ne sono dati %d" % (count, len(bare_pins)))
                    continue
                for i, p in enumerate(bare_pins):
                    claim(p, "%s %d" % (kind, first + i))
            continue
        if count > 1:
            error("un %s per riga" % kind)
            continue
        if kind == "ultrasonic":
            if not only("trig", "echo"):
                continue
            if len(bare_pins) == 1 and not pins:
                pins = {"trig": bare_pins[0]}
            elif bare_pins or "trig" not in pins or "echo" not in pins:
                error("gli ultrasuoni vogliono trig= ed echo=, oppure un pin solo")
                continue
            elif pins["echo"] == pins["trig"]:
                del pins["echo"]
        elif kind in ("motor", "dribbler"):
            if not only("pwm", "dir", "in1", "in2", "servo"):
                continue
            if kind == "dribbler" and len(bare_pins) == 1 and not pins:
                pins, bare_pins = {"pwm": bare_pins[0]}, []
            pwm_dir = "pwm" in pins and "in1" not in pins and "in2" not in pins
            inputs = "in1" in pins and "in2" in pins and "dir" not in pins
            servo = kind == "dribbler" and "servo" in pins and len(pins) == 1
            if (not pwm_dir and not inputs and not servo) or ("servo" in pins and not servo) or bare_pins:
                error("%s vuole pwm= [dir=], in1= in2=, oppure pwm= in1= in2=%s"
                      % (kind, ", oppure servo=" if kind == "dribbler" else ""))
                continue
        elif kind == "encoder":
            if not only("a", "b") or bare_pins or "a" not in pins or "b" not in pins:
                error("l'encoder vuole a= e b=")
                continue
        elif kind in I2C_ADDRESSES:
            named = component if kind == "sensor" else ("bno055" if kind == "imu" else "ssd1306") in flags
            if not named or "i2c" not in values or bare_pins:
                error({"imu": 'imu vuole "bno055 i2c=0x28" (o 0x29)',
                       "display": 'display vuole "ssd1306 i2c=0x3c" (o 0x3d)',
                       "sensor": "sensor vuole il nome del suo componente e i2c=, es. cmps12 i2c=0x60"}[kind])
                continue
            if not only("sda", "scl"):
                continue
            if values["i2c"] not in I2C_ADDRESSES[kind]:
                error({"imu": "la BNO055 risponde a i2c=0x28 o i2c=0x29",
                       "display": "l'SSD1306 risponde a i2c=0x3c o i2c=0x3d",
                       "sensor": "un indirizzo I2C va da 0x08 a 0x77"}[kind])
                continue
            if values.get("height", 64) not in (32, 64):
                error("height= è 64 o 32")
                continue
            mount = values.get("mount", 1)
            if not (0 <= mount <= 7 and mount == int(mount)):
                error("mount è la posizione del chip, p0..p7")
                continue
            if ("sda" in pins) != ("scl" in pins):
                error("sda= e scl= vanno insieme")
                continue
            sda, scl = pins.get("sda", DEFAULT_SDA), pins.get("scl", DEFAULT_SCL)
            buses = [p["wire"] for p in b["i2c"] if (p["sda"], p["scl"]) == (sda, scl)]
            if not buses:
                error("sda=%d scl=%d non sono i pin di un bus I2C della %s" % (sda, scl, b["title"]))
                continue
            if (sda, scl, values["i2c"]) in i2c_devices:
                error("un altro dispositivo risponde a questo indirizzo su questi pin")
                continue
            # Devices on the same bus share its pins.
            wire = "Wire" if buses[0] == 0 else "Wire%d" % buses[0]
            if claim(sda, wire + " SDA") and claim(scl, wire + " SCL"):
                i2c_devices.add((sda, scl, values["i2c"]))
            continue
        else:
            if pins or len(bare_pins) != 1:
                error("%s vuole un pin" % kind)
                continue
            if kind == "battery" and not 0 < values.get("ratio", 0) <= 1:
                error("la batteria vuole ratio= (0..1], il partitore: V_pin = ratio x V_batteria")
                continue
            if kind == "pot" and not 0 <= values.get("value", 0) <= 1:
                error("value= va da 0 a 1")
                continue
            leds = values.get("count", 0)
            if kind == "strip" and not (1 <= leds <= MAX_STRIP and leds == int(leds)):
                error("strip vuole count=, quanti LED ha (da 1 a %d)" % MAX_STRIP)
                continue
            pins = {"pin": bare_pins[0]}
        for role, p in pins.items():
            if role == "trig" and "echo" not in pins:
                role = "trig/echo"
            claim(p, name, name if role == "pin" else "%s %s" % (name, role))
    return errors, uses


def main(argv=None):
    import argparse
    p = argparse.ArgumentParser(description="Boards of the virtual core (libraries/arduino_sim/boards.h).")
    p.add_argument("--macros", action="store_true",
                   help="print the ARDUINO_SIM_BOARD_<macro> names of the boards, e.g. TEENSY41 TEENSY40")
    args = p.parse_args(argv)
    if args.macros:
        print(" ".join(b["macro"] for b in boards()))
    else:
        for b in boards():
            print("%-10s %-12s %d pin digitali, %d analogici" % (b["id"], b["title"], b["digital_pins"],
                                                              len(b["analog_pins"])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
