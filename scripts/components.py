#!/usr/bin/env python3
"""Electronic components of the robot builder (scheda Robot of the app, docs/SVILUPPO.md
"Componenti elettronici").

A component is componenti/<id>.json, written by the team, made in the app's editor or
imported: a microcontroller, a solenoid, a gear motor, a motor driver board, a multiplexer,
a ball IR sensor, a line sensor, an ultrasonic sensor, an IMU, a battery, an omni wheel or
an I2C device described by its registers (a line "sensor" of the wiring, not a slot),
with the numbers of its datasheet. Example (every key but "tipo" and "parametri" is optional):

  {"formato": 1, "tipo": "solenoide", "nome": "Solenoide 12 V del kicker",
   "produttore": "...", "codice": "...", "datasheet": "https://...", "note": "...",
   "parametri": {"forza": 95, "corsa": 0.03, "massa_pistone": 0.1}}

A robot configuration (robots/<name>.json, scripts/robots.py) picks one component for each
slot of the robot: {"componenti": {"kicker": "<id>", "microcontrollore": "nano"}}. expand()
turns the slots into IcaroRobot fields (a field set by hand in the configuration wins);
check_wiring_components() checks the wiring against the driver and the multiplexers; a
microcontroller is a board of the simulated core: header() writes it for boards.h
(libraries/arduino_sim/boards_custom.h, generated, not in git).

Components use the physical models the simulator already has: their numbers become the
fields of those models. Units are SI, as in protos/IcaroRobot.proto.
Python 3 standard library only.
"""

import json
import math
import os
import re
import sys

import files  # same folder

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FOLDER = os.path.join(ROOT, "componenti")
HEADER = os.path.join(ROOT, "libraries", "arduino_sim", "boards_custom.h")
FORMAT = 1
NAME = re.compile(r"^[a-z][a-z0-9_]{0,30}$")  # as sketches.NAME and robot configurations
MAX_BYTES = 64 * 1024  # an imported file
MAX_PINS = 64  # libraries/arduino_sim/pin_bus.h kMaxPins
# Boards of libraries/arduino_sim/boards.h, and the generic core: a component cannot be one.
RESERVED_BOARDS = ("teensy41", "teensy40", "generic")
TEXT_KEYS = ("nome", "produttore", "codice", "datasheet", "note")
NUMBER_KEYS = {"massa": 5, "costo": 100000}  # kg and euro of one: for the parts list of the robot (parts.py)
MACRO = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")
FQBN = re.compile(r"^[A-Za-z0-9_.\-]+:[A-Za-z0-9_.\-]+:[A-Za-z0-9_.\-]+$")
PIO_BOARD = re.compile(r"^[A-Za-z0-9_.\-]{1,64}$")
# The CPU time of the calls to the core (libraries/arduino_sim/boards.h CpuCosts), in order.
COSTS = ("pinMode", "digitalRead", "digitalWrite", "fastPin", "analogRead", "analogWrite", "micros", "millis",
         "serialByte", "yield", "interrupt")


class ComponentError(ValueError):
    """A message in Italian for the team."""


def _err(msg):
    raise ComponentError(msg)


def _ui(check, **hint):
    """The input the app's form shows for a parameter (input_of): kind and limits."""
    check.ui = hint
    return check


# ---- Parameters of each type ------------------------------------------------------------
# name: (label, unit, check, required). check(value) -> value or ComponentError.

def _positive(v, what):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v <= 0:
        _err("%s: serve un numero maggiore di zero" % what)
    return float(v)


_ui(_positive, kind="number", min=0, strict=True)


def _not_negative(v, what):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v < 0:
        _err("%s: serve un numero non negativo" % what)
    return float(v)


_ui(_not_negative, kind="number", min=0)


def _int_in(lo, hi):
    def check(v, what):
        if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
            _err("%s: serve un intero da %d a %d" % (what, lo, hi))
        return v
    return _ui(check, kind="int", min=lo, max=hi)


def _choice(*choices):
    def check(v, what):
        if v not in choices:
            _err("%s: una tra %s" % (what, ", ".join(str(c) for c in choices)))
        return v
    return _ui(check, kind="choice", choices=list(choices))


def _pins(v, what):
    if not isinstance(v, list) or len(v) > MAX_PINS:
        _err("%s: serve una lista di numeri di pin" % what)
    for p in v:
        _int_in(0, MAX_PINS - 1)(p, what)
    if len(set(v)) != len(v):
        _err("%s: un pin compare due volte" % what)
    return v


_ui(_pins, kind="pins")


def _i2c(v, what):
    if not isinstance(v, list) or len(v) > 8:
        _err('%s: serve una lista come [{"wire": 0, "sda": 18, "scl": 19}]' % what)
    for bus in v:
        if not isinstance(bus, dict) or set(bus) != {"wire", "sda", "scl"}:
            _err('%s: ogni bus è {"wire": 0, "sda": 18, "scl": 19}' % what)
        _int_in(0, 7)(bus["wire"], what + " wire")
        for k in ("sda", "scl"):
            _int_in(0, MAX_PINS - 1)(bus[k], what + " " + k)
    return v


_ui(_i2c, kind="i2c")


def _macros(v, what):
    if not isinstance(v, list) or len(v) > 16 or not all(isinstance(m, str) and MACRO.match(m) for m in v):
        _err("%s: serve una lista di nomi di macro C (es. ARDUINO_AVR_NANO)" % what)
    return v


_ui(_macros, kind="names")


def _string(pattern, example):
    def check(v, what):
        if not isinstance(v, str) or not pattern.match(v):
            _err("%s: non valido (es. %s)" % (what, example))
        return v
    return _ui(check, kind="text", example=example)


def _costs(v, what):
    if not isinstance(v, dict) or set(v) != set(COSTS):
        _err("%s: servono i tempi in ns di %s" % (what, ", ".join(COSTS)))
    for k in COSTS:
        _int_in(0, 10 ** 7)(v[k], "%s %s" % (what, k))
    return v


_ui(_costs, kind="costs", keys=list(COSTS))


# ---- I2C devices described by their registers (fase 39, libraries/sim_models/i2c_table.h) --
# Quantity -> (label, unit, one for each sensor of the robot: the kind of the wiring).
QUANTITIES = {
    "direzione_oraria": ("Direzione dal nord, in senso orario (0-360)", "°", None),
    "direzione_antioraria": ("Direzione dal nord, in senso antiorario (0-360)", "°", None),
    "beccheggio": ("Beccheggio, muso in su positivo", "°", None),
    "rollio": ("Rollio, fianco sinistro in su positivo", "°", None),
    "giro_x": ("Velocità di rotazione, asse x (avanti)", "°/s", None),
    "giro_y": ("Velocità di rotazione, asse y (sinistra)", "°/s", None),
    "giro_z": ("Velocità di rotazione, asse z (su)", "°/s", None),
    "acc_x": ("Accelerazione, asse x (avanti)", "g", None),
    "acc_y": ("Accelerazione, asse y (sinistra)", "g", None),
    "acc_z": ("Accelerazione, asse z (su): 1 da fermo", "g", None),
    "mag_x": ("Campo magnetico, asse x (avanti)", "µT", None),
    "mag_y": ("Campo magnetico, asse y (sinistra)", "µT", None),
    "mag_z": ("Campo magnetico, asse z (su)", "µT", None),
    "batteria": ("Tensione della batteria", "V", None),
    "corrente": ("Corrente dalla batteria", "A", None),
    "palla": ("Palla in bocca (0 o 1)", "", None),
    "tempo": ("Tempo dall'accensione", "ms", None),
    "distanza": ("Distanza di un sensore a ultrasuoni", "cm", "ultrasonic"),
    "ir": ("Impulso di un sensore IR", "µs", "ir"),
    "linea": ("Lettura di un sensore di linea (0-1023)", "", "line"),
    "encoder": ("Conteggio di un encoder", "", "encoder"),
}
FORMATS = {n + e: int(n[1:]) // 8 for n in ("u8", "i8", "u16", "i16", "u24", "i24", "u32", "i32")
           for e in (("",) if n[1:] == "8" else ("le", "be"))}
REGISTER_KEYS = {"registro", "nome", "grandezza", "numero", "valore", "formato", "scala", "zero", "sposta", "scrivibile"}
MAX_REGISTERS = 64


def _hex(v, lo, hi, what):
    """An address, as a number or as text ("0x60")."""
    if isinstance(v, str):
        try:
            v = int(v.strip(), 0)
        except ValueError:
            _err("%s: %r non è un indirizzo (es. 0x%02x)" % (what, v, lo))
    if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
        _err("%s: serve un indirizzo da 0x%02x a 0x%02x" % (what, lo, hi))
    return v


def _i2c_address(v, what):
    _hex(v, 0x08, 0x77, what)
    return v


_ui(_i2c_address, kind="text", example="0x60")


def _finite(v, what):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        _err("%s: serve un numero" % what)
    return v


def _registers(v, what):
    if not isinstance(v, list) or not v or len(v) > MAX_REGISTERS:
        _err("%s: serve una lista da 1 a %d registri" % (what, MAX_REGISTERS))
    for k, r in enumerate(v, 1):
        if not isinstance(r, dict):
            _err('%s: il numero %d non è un oggetto come {"registro": "0x02", "grandezza": "direzione_oraria"}' % (what, k))
        unknown = sorted(set(r) - REGISTER_KEYS)
        if unknown:
            _err("%s: chiavi sconosciute nel registro %d: %s" % (what, k, ", ".join(map(str, unknown))))
        if "registro" not in r:
            _err("%s: nel numero %d manca «registro», il suo indirizzo" % (what, k))
        name = "%s %s" % (what, r["registro"])
        _hex(r["registro"], 0, 255, name)
        if not isinstance(r.get("nome", ""), str) or len(r.get("nome", "")) > 60:
            _err("%s: il nome è un testo di al massimo 60 caratteri" % name)
        if ("grandezza" in r) == ("valore" in r):
            _err("%s: serve una grandezza misurata oppure un valore fisso" % name)
        if r.get("formato", "u8") not in tuple(FORMATS):
            _err("%s: formato %r sconosciuto (uno tra %s)" % (name, r["formato"], ", ".join(FORMATS)))
        for key in ("scala", "zero", "valore"):
            if key in r:
                _finite(r[key], "%s, %s" % (name, key))
        if "sposta" in r:
            _int_in(0, 8 * FORMATS[r.get("formato", "u8")] - 1)(r["sposta"], name + ", sposta")
        if not isinstance(r.get("scrivibile", False), bool):
            _err("%s: scrivibile è true o false" % name)
        if "grandezza" not in r:
            if "numero" in r or "scala" in r or "zero" in r:
                _err("%s: scala, zero e numero valgono solo con una grandezza" % name)
            continue
        if r["grandezza"] not in tuple(QUANTITIES):
            _err("%s: grandezza sconosciuta %r (una tra %s)" % (name, r["grandezza"], ", ".join(QUANTITIES)))
        if r.get("scrivibile"):
            _err("%s: un registro con una misura non è scrivibile" % name)
        if QUANTITIES[r["grandezza"]][2]:
            _int_in(0, 63)(r.get("numero", 0), name + ", numero")
        elif "numero" in r:
            _err("%s: %s è una sola, non vuole un numero" % (name, r["grandezza"]))
    return v


_ui(_registers, kind="registers", formats=list(FORMATS),
    quantities=[{"name": n, "label": lab, "unit": unit, "many": bool(many)} for n, (lab, unit, many) in QUANTITIES.items()])


PARAMS = {
    "microcontrollore": {
        "pin_digitali": ("Pin digitali", "", _int_in(1, MAX_PINS), True),
        "pin_analogici": ("Pin di A0, A1...", "", _pins, True),
        "pin_pwm": ("Pin con PWM", "", _pins, True),
        "i2c": ("Bus I2C (Wire, Wire1...)", "", _i2c, False),
        "risoluzione_adc": ("Risoluzione di analogRead", "bit", _int_in(1, 16), True),
        "risoluzione_pwm": ("Risoluzione di analogWrite", "bit", _int_in(1, 16), True),
        "media_adc": ("Letture mediate da analogRead", "", _int_in(1, 32), False),
        "vref": ("Tensione di fondo scala dell'ADC", "V", _positive, True),
        "seriali": ("Porte seriali hardware (Serial1...)", "", _int_in(0, 8), False),
        "eeprom": ("EEPROM", "byte", _int_in(0, 1 << 20), False),
        "f_cpu": ("Frequenza della CPU (F_CPU)", "Hz", _int_in(1, 10 ** 10), True),
        "led_builtin": ("Pin di LED_BUILTIN", "", _int_in(0, MAX_PINS - 1), False),
        "macro": ("Macro del build vero", "", _macros, False),
        "fqbn": ("FQBN dell'Arduino IDE", "", _string(FQBN, "arduino:avr:nano"), False),
        "platformio": ("Board di PlatformIO", "", _string(PIO_BOARD, "nanoatmega328"), False),
        "tempi": ("Tempo delle chiamate al core", "ns", _costs, False),
    },
    "solenoide": {
        "forza": ("Forza sul piatto a piena potenza", "N", _positive, False),
        "corsa": ("Corsa utile", "m", _positive, False),
        "massa_pistone": ("Massa di piatto e pistone", "kg", _positive, False),
        "impulso": ("Durata della spinta", "s", _positive, False),
        "molla_ritorno": ("Forza della molla di ritorno", "N", _not_negative, False),
        "ricarica": ("Ricarica del condensatore", "s", _not_negative, False),
    },
    "motore": {
        "coppia_stallo": ("Coppia di stallo alla ruota", "N m", _positive, False),
        "velocita_vuoto": ("Velocità a vuoto alla ruota", "rad/s", _positive, False),
        "tensione_nominale": ("Tensione nominale", "V", _positive, False),
        "corrente_stallo": ("Corrente di stallo", "A", _positive, False),
        "attrito": ("Attrito del riduttore", "N m", _not_negative, False),
        "inerzia_rotore": ("Inerzia del rotore alla ruota", "kg m²", _not_negative, False),
        "impulsi_giro": ("Impulsi dell'encoder per giro della ruota", "", _positive, False),
        "tolleranza": ("Differenza tra un motore e l'altro (deviazione standard relativa)", "", _not_negative, False),
    },
    "driver_motori": {
        "interfaccia": ("Ingressi", "", _choice("pwm_dir", "in1_in2"), False),
        "corrente_max": ("Corrente massima per motore", "A", _positive, False),
    },
    "multiplexer": {
        "canali": ("Canali", "", _choice(8, 16), True),
    },
    # Sensors and parts with a model already in the robot (SPEC §4): their numbers are the
    # same fields, in the PROTO's units.
    "sensore_ir": {
        "portata": ("Distanza a cui vede la palla a piena potenza", "m", _positive, False),
        "morbidezza": ("Larghezza di ogni gradino", "ottave", _positive, False),
        "rumore": ("Rumore della misura (deviazione standard)", "µs", _not_negative, False),
    },
    "sensore_linea": {
        "portata": ("Distanza a cui la lettura va a zero", "m", _positive, False),
        "rumore": ("Rumore relativo (deviazione standard)", "", _not_negative, False),
    },
    "ultrasuoni": {
        "apertura": ("Apertura del cono", "rad", _positive, False),
        "portata": ("Portata massima", "m", _positive, False),
        "rumore": ("Rumore relativo (deviazione standard)", "", _not_negative, False),
    },
    "imu": {
        "rumore_direzione": ("Rumore della direzione (deviazione standard)", "°", _not_negative, False),
        "deriva": ("Deriva della direzione", "°/min", _not_negative, False),
        "rumore_giroscopio": ("Rumore del giroscopio (deviazione standard)", "°/s", _not_negative, False),
    },
    "batteria": {
        "tensione": ("Tensione a inizio partita", "V", _positive, False),
        "calo": ("Calo della tensione", "V/min", _not_negative, False),
        "resistenza": ("Resistenza interna, con cavi e connettori", "ohm", _not_negative, False),
        "capacita": ("Capacità", "Ah", _positive, False),
        "tensione_scarica": ("Tensione da scarica", "V", _positive, False),
    },
    "ruota": {
        "raggio": ("Raggio della ruota omni", "m", _positive, False),
        "larghezza": ("Larghezza", "m", _positive, False),
        "massa": ("Massa di una ruota", "kg", _positive, False),
    },
    # Any chip on the I2C bus, from the register map of its datasheet.
    "dispositivo_i2c": {
        "indirizzo": ("Indirizzo I2C (7 bit)", "", _i2c_address, True),
        "byte_per_registro": ("Byte di ogni registro", "", _choice(1, 2), False),
        "registri": ("Registri", "", _registers, True),
        "autoincremento_bit7": ("Il bit 7 del registro chiede l'autoincremento (chip ST)", "", _choice("no", "si"), False),
        "periodo": ("Tempo tra due misure", "s", _not_negative, False),
        "avvio": ("Tempo prima di rispondere, dall'accensione", "s", _not_negative, False),
    },
}
TYPE_LABELS = {"microcontrollore": "Microcontrollore", "solenoide": "Solenoide", "motore": "Motoriduttore",
               "driver_motori": "Scheda driver motori", "multiplexer": "Scheda multiplexer",
               "sensore_ir": "Sensore IR della palla", "sensore_linea": "Sensore di linea", "ultrasuoni": "Sensore a ultrasuoni",
               "imu": "IMU (bussola e giroscopio)", "batteria": "Batteria", "ruota": "Ruota omni",
               "dispositivo_i2c": "Dispositivo I2C"}

# Slots of the robot: (label, type, {parameter: IcaroRobot field}).
SLOTS = {
    "microcontrollore": ("Microcontrollore", "microcontrollore", {}),
    "kicker": ("Kicker", "solenoide", {
        "forza": "kickerForce", "corsa": "kickerStroke", "massa_pistone": "kickerMass", "impulso": "kickerPulse",
        "molla_ritorno": "kickerReturnForce", "ricarica": "kickerRecharge"}),
    "motori": ("Motori delle ruote", "motore", {
        "coppia_stallo": "motorStallTorque", "velocita_vuoto": "motorNoLoadSpeed",
        "tensione_nominale": "motorNominalVoltage", "attrito": "motorFrictionTorque",
        "inerzia_rotore": "motorRotorInertia", "impulsi_giro": "encoderCountsPerTurn",
        "corrente_stallo": "motorStallCurrent", "tolleranza": "motorTolerance"}),
    "driver_motori": ("Driver dei motori", "driver_motori", {}),
    "dribbler": ("Motore del dribbler", "motore", {
        "coppia_stallo": "dribblerStallTorque", "velocita_vuoto": "dribblerNoLoadSpeed",
        "inerzia_rotore": "dribblerRotorInertia", "corrente_stallo": "dribblerStallCurrent"}),
    "multiplexer": ("Multiplexer dei sensori", "multiplexer", {}),
    "sensori_ir": ("Sensori IR della palla", "sensore_ir", {"portata": "irRange", "morbidezza": "irSoftness",
                                                            "rumore": "irNoise"}),
    "sensori_linea": ("Sensori di linea", "sensore_linea", {"portata": "lineSensorRange", "rumore": "lineSensorNoise"}),
    "ultrasuoni": ("Ultrasuoni", "ultrasuoni", {"apertura": "ultrasonicAperture", "portata": "ultrasonicMaxRange",
                                                 "rumore": "ultrasonicNoise"}),
    "imu": ("IMU", "imu", {"rumore_direzione": "imuHeadingNoise", "deriva": "imuDrift", "rumore_giroscopio": "gyroNoise"}),
    "batteria": ("Batteria", "batteria", {"tensione": "batteryVoltage", "calo": "batteryDropPerMinute",
                                              "resistenza": "batteryResistance", "capacita": "batteryCapacity",
                                              "tensione_scarica": "batteryEmptyVoltage"}),
    "ruote": ("Ruote", "ruota", {"raggio": "wheelRadius", "larghezza": "wheelWidth", "massa": "wheelMass"}),
}


def input_of(kind, name):
    """{kind, min, max, choices...} of parameter `name` of type `kind`, for the app's form."""
    return dict(getattr(PARAMS[kind][name][2], "ui", {"kind": "text"}))


def param_list(kind):
    """[{name, label, unit, required, input}] of the parameters of type `kind`, in order."""
    return [{"name": n, "label": lab, "unit": unit, "required": req, "input": input_of(kind, n)}
            for n, (lab, unit, _, req) in PARAMS[kind].items()]


def used_fields(kind):
    """{parameter: [IcaroRobot field, ...]} that a component of type `kind` sets, over every
    slot that takes it (a motor: the wheels and the dribbler)."""
    out = {}
    for _, slot_kind, fields in SLOTS.values():
        if slot_kind == kind:
            for param, field in fields.items():
                out.setdefault(param, []).append(field)
    if kind == "driver_motori":
        out.setdefault("corrente_max", []).append("motorMaxTorque")
    if kind == "motore":
        out.setdefault("corrente_stallo", []).append("motorMaxTorque")
    return out


# ---- Files ------------------------------------------------------------------------------

def check_id(cid):
    if not isinstance(cid, str) or not NAME.match(cid):
        _err("nome del componente non valido: solo lettere minuscole, cifre e _, inizia con una lettera")
    return cid


def check_component(data, cid=None):
    """`data` (a parsed component file) checked; ComponentError with the reason otherwise."""
    if not isinstance(data, dict):
        _err("un componente è un oggetto JSON")
    allowed = {"formato", "tipo", "parametri", "id"} | set(TEXT_KEYS) | set(NUMBER_KEYS)
    unknown = sorted(set(data) - allowed)
    if unknown:
        _err("chiavi sconosciute: %s" % ", ".join(unknown))
    if data.get("formato", FORMAT) != FORMAT:
        _err("formato %r non supportato (questa versione legge il formato %d)" % (data.get("formato"), FORMAT))
    kind = data.get("tipo")
    if not isinstance(kind, str) or kind not in PARAMS:
        _err("tipo sconosciuto %r: uno tra %s" % (kind, ", ".join(PARAMS)))
    for k in TEXT_KEYS:
        v = data.get(k, "")
        if not isinstance(v, str) or len(v) > 400 or any(ord(c) < 32 and c not in "\n\t" for c in v):
            _err("%s: serve un testo di al massimo 400 caratteri" % k)
    for k, top in NUMBER_KEYS.items():
        v = data.get(k, 0)
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= top:
            _err("%s: serve un numero da 0 a %d" % (k, top))
    params = data.get("parametri", {})
    if not isinstance(params, dict):
        _err("parametri: serve un oggetto JSON")
    spec = PARAMS[kind]
    unknown = sorted(set(params) - set(spec))
    if unknown:
        _err("parametri sconosciuti per un %s: %s" % (kind, ", ".join(unknown)))
    for name, (_, _, check, required) in spec.items():
        if name in params:
            check(params[name], name)
        elif required:
            _err("manca il parametro %s" % name)
    if kind == "microcontrollore":
        _check_board(params, cid)
    if kind == "dispositivo_i2c":
        _check_registers(params)
    return dict(data, parametri=params)


def _check_registers(p):
    """Registers of the right size, one place each."""
    width, taken = p.get("byte_per_registro", 1), {}
    for r in p["registri"]:
        size = FORMATS[r.get("formato", "u8" if width == 1 else "u16be")]
        if size % width:
            _err("registri: %s ha un formato di %d byte, ma ogni registro è di %d" % (r["registro"], size, width))
        start = _hex(r["registro"], 0, 255, "registri") * width
        if start + size > 256 * width:
            _err("registri: %s esce dall'ultimo registro (0xff)" % r["registro"])
        for b in range(start, start + size):
            if b in taken:
                _err("registri: %s e %s si sovrappongono" % (taken[b], r["registro"]))
            taken[b] = r["registro"]


def device_line(cid, params):
    """An I2C device as a line of the IcaroRobot field i2cDevices (sim_models/i2c_table.h)."""
    width = params.get("byte_per_registro", 1)
    out = [cid, "width=%d" % width, "bit7=%d" % (params.get("autoincremento_bit7") == "si"),
           "period=%r" % float(params.get("periodo", 0)), "boot=%r" % float(params.get("avvio", 0))]
    for r in params["registri"]:
        if "grandezza" in r:
            source = r["grandezza"] + (".%d" % r.get("numero", 0) if QUANTITIES[r["grandezza"]][2] else "")
        else:
            source = repr(float(r["valore"]))
        out.append("0x%02x=%s:%s:%r:%r:%d%s" % (
            _hex(r["registro"], 0, 255, "registro"), source, r.get("formato", "u8" if width == 1 else "u16be"),
            float(r.get("scala", 1)), float(r.get("zero", 0)), r.get("sposta", 0), ":rw" if r.get("scrivibile") else ""))
    return " ".join(out)


def device_lines(names, folder=FOLDER):
    """The field i2cDevices for the components `names` that the lines "sensor" of a wiring use."""
    out = []
    for cid in dict.fromkeys(names):
        data = load(cid, folder)
        if data["tipo"] != "dispositivo_i2c":
            _err("%s è un %s, non un dispositivo I2C" % (cid, TYPE_LABELS[data["tipo"]].lower()))
        out.append(device_line(cid, data["parametri"]))
    return out


def device_problems(sensors, counts, folder=FOLDER):
    """Errors of the lines "sensor": `sensors` [(line number, component)], `counts` {kind of the
    wiring: how many the robot has}: missing components, measures of a sensor the robot lacks."""
    errors = []
    for n, cid in sensors:
        try:
            device_lines([cid], folder)
        except ComponentError as e:
            errors.append("riga %d (sensor = %s): %s" % (n, cid, e))
            continue
        for r in load(cid, folder)["parametri"]["registri"]:
            kind = QUANTITIES[r["grandezza"]][2] if "grandezza" in r else None
            if kind and r.get("numero", 0) >= counts.get(kind, 0):
                errors.append("riga %d (sensor = %s): il registro %s vuole %s %d, ma il robot ne ha %d"
                              % (n, cid, r["registro"], kind, r.get("numero", 0), counts.get(kind, 0)))
    return errors

def _check_board(p, cid):
    if cid in RESERVED_BOARDS:
        _err("%s è già una scheda del simulatore: scegli un altro nome" % cid)
    n = p["pin_digitali"]
    if not p["pin_analogici"]:
        _err("pin_analogici: serve almeno A0")
    for k in ("pin_pwm",):
        bad = [x for x in p[k] if x >= n]
        if bad:
            _err("%s: il pin %d non esiste (pin_digitali è %d)" % (k, bad[0], n))
    for bus in p.get("i2c", []):
        for k in ("sda", "scl"):
            if bus[k] >= n:
                _err("i2c: il pin %d non esiste (pin_digitali è %d)" % (bus[k], n))
    if p.get("led_builtin", 13) >= n and "led_builtin" in p:
        _err("led_builtin: il pin %d non esiste" % p["led_builtin"])


def path_of(cid, folder=FOLDER):
    return os.path.join(folder, cid + ".json")


def load(cid, folder=FOLDER):
    """The component `cid`, checked."""
    check_id(cid)
    path = path_of(cid, folder)
    if not os.path.isfile(path):
        _err("componente sconosciuto: %s" % cid)
    with open(path, encoding="utf-8") as f:
        try:
            data = json.load(f)
        except (ValueError, RecursionError) as e:
            _err("componenti/%s.json non è JSON valido: %s" % (cid, e))
    try:
        return check_component(data, cid)
    except ComponentError as e:
        _err("componenti/%s.json: %s" % (cid, e))


def list_all(folder=FOLDER):
    """[{id, tipo, nome, ..., errore?}] of every file in `folder`, sorted by id; a file with
    an error is listed with it, so the app can show it."""
    out = []
    if not os.path.isdir(folder):
        return out
    for name in sorted(os.listdir(folder)):
        if not name.endswith(".json") or not NAME.match(name[:-5]):
            continue
        cid = name[:-5]
        try:
            data = load(cid, folder)
            out.append(dict(data, id=cid))
        except ComponentError as e:
            out.append({"id": cid, "errore": str(e)})
    return out


def save(cid, data, folder=FOLDER, replace=False):
    """Writes componenti/<cid>.json (an import); returns what was written."""
    check_id(cid)
    data = dict(data)
    data.pop("id", None)
    data.setdefault("formato", FORMAT)
    check_component(data, cid)
    path = path_of(cid, folder)
    if os.path.exists(path) and not replace:
        _err("esiste già un componente %s: scegli un altro nome o sostituiscilo" % cid)
    os.makedirs(folder, exist_ok=True)
    files.write_whole(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    return data


def parse_import(text, filename=None):
    """(id, data) of the text of an imported file; the id is its "id" key, or the file name."""
    if not isinstance(text, str) or len(text.encode("utf-8")) > MAX_BYTES:
        _err("il file deve essere un testo JSON di al massimo %d KB" % (MAX_BYTES // 1024))
    try:
        data = json.loads(text)
    except ValueError as e:
        where = " (riga %d, colonna %d)" % (e.lineno, e.colno) if hasattr(e, "lineno") else ""
        _err("il file non è JSON valido%s: controlla virgole, virgolette e parentesi" % where)
    if not isinstance(data, dict):
        _err("un componente è un oggetto JSON")
    cid = data.get("id")
    if cid is None and filename:
        cid = re.sub(r"\.json$", "", os.path.basename(str(filename)).lower())
        cid = re.sub(r"[^a-z0-9_]", "_", cid)
    return check_id(cid), data


def delete(cid, folder=FOLDER):
    check_id(cid)
    path = path_of(cid, folder)
    if not os.path.isfile(path):
        _err("componente sconosciuto: %s" % cid)
    os.remove(path)


# ---- Robot slots ------------------------------------------------------------------------

def check_slots(slots, folder=FOLDER):
    """{slot: component} of a robot configuration checked: known slots, existing components of
    the right type. Returns {slot: component data}."""
    if not isinstance(slots, dict):
        _err('componenti: serve un oggetto come {"kicker": "mio_solenoide"}')
    out = {}
    for slot, cid in slots.items():
        if slot not in SLOTS:
            _err("componenti: slot sconosciuto %r (uno tra %s)" % (slot, ", ".join(SLOTS)))
        data = load(cid, folder) if isinstance(cid, str) else _err("componenti: %s vuole un nome" % slot)
        want = SLOTS[slot][1]
        if data["tipo"] != want:
            _err("componenti: %s vuole un %s, %s è un %s" % (slot, TYPE_LABELS[want].lower(), cid,
                                                             TYPE_LABELS[data["tipo"]].lower()))
        out[slot] = data
    return out


def fields_of(slots, folder=FOLDER):
    """{IcaroRobot field: value} that the components of the slots give."""
    parts = check_slots(slots, folder)
    fields = {}
    for slot, data in parts.items():
        for param, field in SLOTS[slot][2].items():
            if param in data["parametri"]:
                fields[field] = float(data["parametri"][param])
    driver, motor = parts.get("driver_motori"), parts.get("motori")
    if driver and motor:
        limit = driver["parametri"].get("corrente_max")
        stall_i = motor["parametri"].get("corrente_stallo")
        stall_t = motor["parametri"].get("coppia_stallo")
        if limit and stall_i and stall_t:
            # Torque is proportional to current: the driver limit as a torque at the wheel.
            fields["motorMaxTorque"] = float(stall_t) * min(1.0, float(limit) / float(stall_i))
    return fields


def expand(config, folder=FOLDER):
    """A robot configuration with its "componenti" turned into fields; a field the
    configuration sets by hand wins."""
    config = dict(config)
    slots = config.pop("componenti", None)
    if not slots:
        return config
    fields = fields_of(slots, folder)
    fields.update(config)
    return fields


def wiring_board(config, folder=FOLDER):
    """Board id the wiring of a configuration is for: its microcontroller, or None (the
    default of scripts/boards.py)."""
    cid = (config.get("componenti") or {}).get("microcontrollore")
    return cid if isinstance(cid, str) else None


def check_wiring_components(lines, config, folder=FOLDER):
    """Errors (Italian) of the wiring `lines` against the driver and the multiplexer of the
    configuration: "motor" lines with the inputs of the driver, mux lines with as many
    select pins as the multiplexer needs."""
    slots = config.get("componenti") or {}
    if not slots:
        return []
    parts = check_slots(slots, folder)
    errors = []
    driver = parts.get("driver_motori")
    iface = driver["parametri"].get("interfaccia") if driver else None
    mux = parts.get("multiplexer")
    select = int(math.log2(mux["parametri"]["canali"])) if mux else None
    for n, raw in enumerate(lines, 1):
        line = raw.split("#", 1)[0].lower()
        if "=" not in line:
            continue  # boards.check_wiring says what is wrong
        head, rhs = line.split("=", 1)
        head = head.split()
        words = re.sub(r"\s*=\s*", "=", rhs).replace(",", " ").split()
        if not head:
            continue
        if iface and head[0] == "motor":
            names = {w.split("=", 1)[0] for w in words if "=" in w}
            if iface == "pwm_dir" and ("in1" in names or "in2" in names) and "pwm" not in names:
                errors.append("riga %d (%s): il driver %s vuole pwm= dir=" % (n, raw, slots["driver_motori"]))
            if iface == "in1_in2" and ("in1" not in names or "in2" not in names):
                errors.append("riga %d (%s): il driver %s vuole in1= in2=" % (n, raw, slots["driver_motori"]))
        if select and "mux" in words:
            have = sum(1 for w in words if re.match(r"^s[0-3]=", w))
            if have != select:
                errors.append("riga %d (%s): il multiplexer %s ha %d canali, vuole s0= ... s%d="
                              % (n, raw, slots["multiplexer"], mux["parametri"]["canali"], select - 1))
    return errors


# ---- Boards of the simulated core -------------------------------------------------------

def boards(folder=FOLDER):
    """[{id, macro, title, digital_pins, analog_pins, pwm_pins, i2c, fqbn, platformio, component}] of the
    microcontrollers, as scripts/boards.py lists the boards of boards.h; files with an error
    are left out."""
    out = []
    for c in list_all(folder):
        if c.get("tipo") != "microcontrollore":
            continue
        p = c["parametri"]
        out.append({"id": c["id"], "macro": c["id"].upper(), "title": c.get("nome") or c["id"],
                    "digital_pins": p["pin_digitali"], "analog_pins": list(p["pin_analogici"]),
                    "pwm_pins": sorted(p["pin_pwm"]),
                    "i2c": [dict(b) for b in p.get("i2c", [])], "fqbn": p.get("fqbn", ""),
                    "platformio": p.get("platformio", ""), "component": True})
    return out


def _c_string(text):
    return '"%s"' % "".join(c if c.isalnum() or c in " .,-_+()/" else "_" for c in text)[:60]


def header_text(folder=FOLDER):
    """The C++ header of the microcontrollers (libraries/arduino_sim/boards_custom.h)."""
    out = ["// Boards of componenti/*.json (scripts/components.py --header): generated, do not edit.",
           "// core_macros.h includes it; each board is -DARDUINO_SIM_BOARD_<ID>.",
           "#ifndef ARDUINO_SIM_BOARDS_CUSTOM_H", "#define ARDUINO_SIM_BOARDS_CUSTOM_H", ""]
    first = True
    for c in list_all(folder):
        if c.get("tipo") != "microcontrollore":
            continue
        p, macro = c["parametri"], c["id"].upper()
        analog = p["pin_analogici"]
        pwm = 0
        for x in p["pin_pwm"]:
            pwm |= 1 << x
        i2c = p.get("i2c", [])
        timed = "tempi" in p
        costs = "{%s}" % ", ".join(str(p["tempi"][k]) for k in COSTS) if timed else "boarddetail::kFree"
        out.append("#%s defined(ARDUINO_SIM_BOARD_%s)" % ("if" if first else "elif", macro))
        first = False
        out.append("#define ARDUINO_SIM_CUSTOM_BOARD 1")
        if timed:
            out.append("#define ARDUINO_SIM_REAL_BOARD 1")
        out += ["#ifndef ARDUINO", "#define ARDUINO 10819", "#endif",
                "#ifndef F_CPU", "#define F_CPU %dUL" % p["f_cpu"], "#endif"]
        out += ["#define %s 1" % m for m in p.get("macro", [])]
        out += ["#define NUM_DIGITAL_PINS %d" % p["pin_digitali"], "#define NUM_ANALOG_INPUTS %d" % len(analog),
                "#define ARDUINO_SIM_LED_BUILTIN %d" % p.get("led_builtin", 13)]
        out += ["#define PIN_A%d (%d)" % (i, a) for i, a in enumerate(analog)]
        out.append("#define ARDUINO_SIM_CUSTOM_ANALOG_NAMES static const uint8_t %s;"
                   % ", ".join("A%d = PIN_A%d" % (i, i) for i in range(len(analog))))
        out.append("#define ARDUINO_SIM_CUSTOM_BOARD_TABLE \\")
        out.append("  static const uint8_t analog[] = {%s}; \\" % ", ".join(str(a) for a in analog))
        # An empty array is not C++: a board without I2C has one entry no pin matches.
        buses = ", ".join("{%d, %d, %d}" % (b["wire"], b["sda"], b["scl"]) for b in i2c) or "{-1, -1, -1}"
        out.append("  static const I2cPins i2c[] = {%s}; \\" % buses)
        out.append("  static const BoardInfo b = {%s, %s, %s, %d, analog, %d, 0x%xULL, %d, %d, %d, %s, %d, %d, %s, i2c, %d};"
                   % (_c_string(c["id"]), _c_string(c.get("nome") or c["id"]), "true" if timed else "false",
                      p["pin_digitali"], len(analog), pwm, p["risoluzione_adc"], p["risoluzione_pwm"],
                      p.get("media_adc", 1), repr(float(p["vref"])), p.get("seriali", 0), p.get("eeprom", 0),
                      costs, len(i2c)))
    if not first:
        out.append("#endif")
    out += ["", "#endif", ""]
    return "\n".join(out)


def write_header(folder=FOLDER, path=HEADER):
    """Writes the header if it changed (so make does not rebuild for nothing)."""
    text = header_text(folder)
    try:
        with open(path, encoding="utf-8") as f:
            if f.read() == text:
                return False
    except OSError:
        pass
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    return True


def main(argv=None):
    import argparse
    p = argparse.ArgumentParser(description="Electronic components of componenti/ (docs/SVILUPPO.md).")
    p.add_argument("--header", action="store_true",
                   help="write libraries/arduino_sim/boards_custom.h from the microcontrollers; prints ICARO_BOARDS_OK")
    p.add_argument("--check", action="store_true", help="check every file of componenti/; exit 1 on an error")
    args = p.parse_args(argv)
    if args.header:
        write_header()
        print("ICARO_BOARDS_OK")
        return 0
    bad = 0
    for c in list_all():
        if "errore" in c:
            bad += 1
            print("ERRORE %s" % c["errore"])
        else:
            print("%-24s %-18s %s" % (c["id"], TYPE_LABELS[c["tipo"]], c.get("nome", "")))
    return 1 if bad and args.check else 0


if __name__ == "__main__":
    sys.exit(main())
