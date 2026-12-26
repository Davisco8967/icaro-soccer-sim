#!/usr/bin/env python3
"""Autotuning (docs/ROADMAP.md fase 42): finds better values for the numbers of a sketch, with the
situations of the Palestra (fase 40) as the exam. Python 3 standard library only.

The sketch says which numbers may change, and between which values, with a comment on their line:
  const float CHASE_DUTY = 0.5f;   // going to the ball @regola 0.3 .. 0.9
  #define FRONT_DEG 12             // @regola 5 .. 25
Any other constant written like this can be chosen too, with its limits (--set NAME=MIN..MAX).

How it searches (search()): the sketch as it is and some sets of values spread at random over the
limits play the same tries; at each round the worse part is dropped and the others play twice as
many new tries. The best one left meets the original on tries never used before, and only an exact
sign test on those says whether it is better. The sketch of the team is never written: the
candidates run in a copy of it, compiled once, that reads its values from the environment
(icaro_tune.h), and the winner becomes a new sketch. Everything played is kept in
logs/tune_<stamp>.json: an interrupted search goes on from there (--resume).

  python3 scripts/tune.py esempio_attaccante --exam palla_alle_spalle --exam rigore"""

import argparse
import concurrent.futures
import glob
import hashlib
import json
import math
import os
import random
import re
import shutil
import subprocess
import sys
import threading
import time

import files
import match
import robots as robot_configs
import scenarios
import sketches
from sketches import UserError

ROOT = match.ROOT
CANDIDATES, TRIES, FINAL_TRIES = 16, 6, 40      # default size of a search
LIMITS = {"candidati": (2, 200), "prove": (2, 50), "finale": (10, 200), "insieme": (1, 8)}
GOOD = ("meglio", "veloce")  # verdicts worth a new sketch
FINALISTS = 2          # the rounds stop when this many are left
MAX_PARAMS = 8         # more than this needs far more candidates than anybody waits for
FINAL_SEED = 900000    # first seed of the final check: no round uses it
TUNE_ID = re.compile(r"^tune_\d{8}_\d{6}(_\d+)?$")
ENV = "ICARO_TUNE"     # "NAME=value;NAME=value"
HEADER = "icaro_tune.h"
MARKER = sketches.WORKING_COPY  # in the copies made here: only a folder with it is ever removed
COPY_PREFIX = "icaro_regola_"

NUMBER = r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?"
INTEGER = r"(?:(?:unsigned|signed)\s+)?(?:int|long\s+long|long|short|char)(?:\s+int)?|unsigned|u?int(?:8|16|32|64)_t|byte|size_t"
CONSTANT = re.compile(r"^(?=\s*(?:(?:static|inline)\s+)*const(?:expr)?\s)(?P<head>\s*(?:(?:static|constexpr|const|inline)\s+)+(?P<type>float|double|%s)\s+"
                      r"(?P<name>[A-Za-z_]\w*)\s*=\s*)(?P<value>%s)(?P<suffix>[fFuUlL]*)(?P<tail>\s*;.*)$" % (INTEGER, NUMBER))
DEFINE = re.compile(r"^(?P<head>\s*#\s*define\s+(?P<name>[A-Za-z_]\w*)\s+\(?)(?P<value>%s)(?P<suffix>[fFuUlL]*)"
                    r"(?P<tail>\)?\s*(?://.*|/\*.*)?)$" % NUMBER)
MARK = re.compile(r"@regola\b\s*(?P<rest>.*)$")
LIMIT = r"[-+]?(?:\d+(?:[.,]\d+)?|[.,]\d+)(?:[eE][-+]?\d+)?"  # in a comment also 0,5 as Italians write it
RANGE = re.compile(r"^:?\s*(?P<lo>%s)(?:\s*\.\.+\s*|\s*;\s*|,\s+|\s+)(?P<hi>%s)(?![\w.,]\w)" % (LIMIT, LIMIT))

HEADER_TEXT = """// Written by scripts/tune.py: the constants being tuned read their value here.
#pragma once
#include <cstdlib>
#include <cstring>

// The value of `name` in ICARO_TUNE ("NAME=value;NAME=value"), `value` if it is not there.
inline double icaro_tune_value(const char *name, double value) {
  const char *at = std::getenv("ICARO_TUNE");
  const std::size_t n = std::strlen(name);
  while (at && *at) {
    if (std::strncmp(at, name, n) == 0 && at[n] == '=') return std::strtod(at + n + 1, nullptr);
    at = std::strchr(at, ';');
    if (at) at++;
  }
  return value;
}
"""


# ---- The numbers of a sketch ------------------------------------------------------------------

def _read(path):
    with open(path, encoding="utf-8", errors="surrogateescape", newline="") as f:
        return f.read()


def _write(path, text):
    files.write_whole(path, text, errors="surrogateescape", newline="")


def source_files(name, root=ROOT):
    """The files of the sketch where a constant can be: sources and headers (C++ only), relative
    to its folder. The libraries it brings (lib/) are left alone."""
    folder = sketches.sketch_dir(name, root)
    found = set()
    for top in sketches.project_include_dirs(name, root) if sketches.is_platformio(name, root) else [folder]:
        for base, dirs, files in os.walk(top):
            dirs[:] = [d for d in dirs if d not in sketches.SKIP_DIRS] if sketches.is_platformio(name, root) else []
            found.update(os.path.relpath(os.path.join(base, f), folder) for f in files
                         if f.endswith((".cpp", ".h", ".hpp", ".ino")))
    return sorted(found)


def _constant(line):
    m = CONSTANT.match(line) or DEFINE.match(line)
    if m and (re.match(r"[-+]?0\d", m.group("value")) and _is_whole(m) or not math.isfinite(float(m.group("value")))):
        return None  # octal, or too big for a double
    return m


def _is_whole(m):
    if "type" in m.re.groupindex:
        return m.group("type") not in ("float", "double")
    return not re.search(r"[.eE]", m.group("value")) and "f" not in m.group("suffix").lower()


def constants_of(text, path=""):
    """The constants written as a plain number in a source file, in order: {nome, valore, intero,
    file, riga, dichiarato (it has a @regola), min, max (None without a good one)}; with "errore" if
    its @regola cannot be used, and only {nome, file, riga, dichiarato, errore} if it is not beside a number."""
    out, comment = [], False
    for number, line in enumerate(text.splitlines(), 1):
        code = line
        if comment:  # inside /* ... */
            if "*/" not in line:
                continue
            code, comment = line.split("*/", 1)[1], False
        bare = re.sub(r"//.*", "", code)
        if "/*" in bare and "*/" not in bare.split("/*", 1)[1]:
            comment = True
        if code is not line or code.lstrip().startswith(("//", "/*", "*")):
            continue  # only a comment, as this one: it may talk about @regola
        m, mark = _constant(line), MARK.search(line)
        if not m:
            if mark:
                out.append({"nome": "", "file": path, "riga": number, "dichiarato": True, "errore":
                            "@regola vale solo accanto a un numero: const float NOME = 0.5f; oppure #define NOME 0.5"})
            continue
        whole = _is_whole(m)
        row = {"nome": m.group("name"), "valore": int(float(m.group("value"))) if whole else float(m.group("value")),
               "intero": whole, "file": path, "riga": number, "dichiarato": bool(mark), "min": None, "max": None}
        if mark:
            r = RANGE.match(mark.group("rest"))
            if not r:
                row["errore"] = "%s: dopo @regola servono il minimo e il massimo, per esempio @regola 0.2 .. 0.8" % row["nome"]
            else:
                try:
                    row["min"], row["max"] = check_range(row, *(float(r.group(k).replace(",", ".")) for k in ("lo", "hi")))
                except UserError as e:
                    row["errore"] = str(e)
        out.append(row)
    return out


def check_range(row, lo, hi):
    """(min, max) of a constant, checked: the value of the sketch must be inside."""
    for v in (lo, hi):
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or abs(v) > 1e9:
            raise UserError("%s: minimo e massimo devono essere numeri" % row["nome"])
    if row["intero"]:
        if lo != int(lo) or hi != int(hi):
            raise UserError("%s è un numero intero: anche minimo e massimo devono esserlo" % row["nome"])
        lo, hi = int(lo), int(hi)
    if not lo < hi:
        raise UserError("%s: il minimo deve essere più piccolo del massimo" % row["nome"])
    if not lo <= row["valore"] <= hi:
        raise UserError("%s: il valore di adesso (%s) deve stare tra il minimo e il massimo" % (row["nome"], number_text(row["valore"])))
    return lo, hi


def constants(name, root=ROOT):
    """constants_of() of every file of sketch `name`; "doppio": written in two places, it cannot be tuned."""
    folder, out = sketches.sketch_dir(name, root), []
    for path in source_files(name, root):
        out += constants_of(_read(os.path.join(folder, path)), path.replace(os.sep, "/"))
    names = [r["nome"] for r in out]
    for r in out:
        if r["nome"] and names.count(r["nome"]) > 1:
            r.update(doppio=True, errore="%s è scritto in più punti del codice" % r["nome"])
    return out


def choose(name, ranges=None, root=ROOT):
    """The parameters to tune: the ones of `ranges` ({name: (min, max)}), or those the sketch
    declares with @regola."""
    found = constants(name, root)
    if ranges is None:
        out = [r for r in found if r["dichiarato"]]
        for r in out:
            if r.get("errore"):
                raise UserError("%s, riga %d: %s" % (r["file"], r["riga"], r["errore"]))
    else:
        usable, out = {r["nome"]: r for r in found if "valore" in r and not r.get("doppio")}, []
        for key, limits in ranges.items():
            if key not in usable:
                raise UserError("%s non è una costante di %s che si può regolare" % (key, name))
            if not isinstance(limits, (list, tuple)) or len(limits) != 2:
                raise UserError("%s: servono minimo e massimo" % key)
            lo, hi = check_range(usable[key], *limits)
            out.append(dict({k: v for k, v in usable[key].items() if k != "errore"}, min=lo, max=hi))
    if not out:
        raise UserError("nessun parametro da regolare: scegline almeno uno, o aggiungi un commento @regola accanto a un numero dello sketch")
    if len(out) > MAX_PARAMS:
        raise UserError("al massimo %d parametri per volta (qui %d): con di più la ricerca diventa troppo lunga" % (MAX_PARAMS, len(out)))
    return out


def number_text(value):
    return ("%g" % value if isinstance(value, float) else str(value)).replace(".", ",")


def literal(row, value, suffix=""):
    """`value` as C++ writes it in place of the number of `row`."""
    if row["intero"]:
        return "%d%s" % (value, suffix)
    text = repr(float(value))
    return text + suffix


def rewrite(text, rows, value_of):
    """`text` of a source with the numbers of `rows` (their "riga") replaced by value_of(row, match)."""
    lines = text.splitlines(keepends=True)
    for row in rows:
        line = lines[row["riga"] - 1]
        body = line.rstrip("\r\n")
        m = _constant(body)
        if not m or m.group("name") != row["nome"]:
            raise UserError("%s non è più alla riga %d di %s: lo sketch è cambiato" % (row["nome"], row["riga"], row["file"]))
        head, new = value_of(row, m)
        lines[row["riga"] - 1] = head + new + m.group("tail") + line[len(body):]
    return "".join(lines)


def fingerprint(name, root=ROOT):
    """Of the code of the sketch: a search goes on only with the code it started with."""
    h, folder = hashlib.sha256(), sketches.sketch_dir(name, root)
    for path in source_files(name, root):
        h.update(path.replace(os.sep, "/").encode("utf-8") + b"\0")
        with open(os.path.join(folder, path), "rb") as f:
            h.update(f.read())
    return h.hexdigest()


# ---- The copies of the sketch -----------------------------------------------------------------

def copy_name(name, root=ROOT):
    """Name of the working copy of `name`; one left by an interrupted search is removed."""
    for n in range(1, 100):
        copy = (COPY_PREFIX + name)[:28] + ("" if n == 1 else "_%d" % n)
        folder = sketches.sketch_dir(copy, root)
        if os.path.exists(os.path.join(folder, MARKER)):
            remove_copy(copy, root)
        if not os.path.exists(folder) and not os.path.exists(os.path.join(root, "controllers", copy)):
            return copy
    raise UserError("troppe copie di prova in sketches/: cancella quelle che cominciano con %s" % COPY_PREFIX)


def make_tunable(name, rows, root=ROOT):
    """A copy of sketch `name` whose `rows` read their value from ICARO_TUNE; its name."""
    copy = copy_name(name, root)
    try:
        sketches.create_sketch(copy, name, root)
        folder = sketches.sketch_dir(copy, root)
        _write(os.path.join(folder, MARKER), "copy made by scripts/tune.py\n")
        header = os.path.join(folder, HEADER)
        _write(header, HEADER_TEXT)

        def value(row, m):
            head = re.sub(r"\bconstexpr\b", "const", m.group("head"))
            end = m.group("suffix").lower()
            kind = m.groupdict().get("type") or (
                "float" if "f" in end and not row["intero"] else "double" if not row["intero"] else
                " ".join(["unsigned"] * ("u" in end) + ["long"] * ("l" in end)) or "int")
            return head, '((%s)icaro_tune_value("%s", %s))' % (kind, row["nome"], m.group("value"))

        for path in sorted({r["file"] for r in rows}):
            # The main file of an .ino sketch has the name of the sketch.
            full = os.path.join(folder, copy + ".ino" if path == name + ".ino" else path)
            text = rewrite(_read(full), [r for r in rows if r["file"] == path], value)
            _write(full, '#include "%s"\n#line 1\n%s' % (os.path.abspath(header).replace(os.sep, "/"), text))
    except BaseException:
        remove_copy(copy, root, force=True)
        raise
    return copy


def remove_copy(copy, root=ROOT, force=False):
    """Removes a working copy and its controller (only if make_tunable() made it)."""
    folder = sketches.sketch_dir(copy, root)
    if not copy.startswith(COPY_PREFIX) or not (force or os.path.exists(os.path.join(folder, MARKER))):
        return
    if sketches.is_sketch_controller(copy, root):
        shutil.rmtree(os.path.join(root, "controllers", copy), ignore_errors=True)
    shutil.rmtree(folder, ignore_errors=True)


def write_sketch(tuning, new, root=ROOT):
    """The sketch `new`: the one that was tuned with the best values in place; its path."""
    name, values = tuning["sketch"], (tuning.get("migliore") or {}).get("valori")
    if not values:
        raise UserError("questa ricerca non ha ancora un vincitore")
    if fingerprint(name, root) != tuning["impronta"]:
        raise UserError("%s è cambiato dopo la ricerca: rifalla sul codice nuovo" % name)
    path = sketches.create_sketch(new, name, root)
    try:
        folder = sketches.sketch_dir(new, root)
        for source in sorted({r["file"] for r in tuning["parametri"]}):
            full = os.path.join(folder, new + ".ino" if source == name + ".ino" else source)
            rows = [r for r in tuning["parametri"] if r["file"] == source]
            _write(full, rewrite(_read(full), rows, lambda row, m: (m.group("head"), literal(row, values[row["nome"]], m.group("suffix")))))
    except BaseException:
        shutil.rmtree(sketches.sketch_dir(new, root), ignore_errors=True)
        if sketches.is_sketch_controller(new, root):
            shutil.rmtree(os.path.join(root, "controllers", new), ignore_errors=True)
        raise
    return path


# ---- The search (no Webots here: tests/unit/test_tune.py plays it with made-up results) --------

def rounded(row, value):
    """`value` within the limits, with the digits that matter over their distance."""
    if row["intero"]:
        return max(row["min"], min(row["max"], int(round(value))))
    digits = max(0, 2 - math.floor(math.log10(row["max"] - row["min"])))
    return max(row["min"], min(row["max"], round(float(value), digits)))


def candidates(rows, n, seed):
    """[values of each candidate]: the sketch as it is, then up to `n` others at random, spread so
    that every part of every range is tried (latin hypercube)."""
    rng = random.Random(seed)
    columns = []
    for row in rows:
        order = list(range(n))
        rng.shuffle(order)
        columns.append([rounded(row, row["min"] + (k + rng.random()) / n * (row["max"] - row["min"])) for k in order])
    out = [{r["nome"]: r["valore"] for r in rows}]
    for i in range(n):
        values = {row["nome"]: column[i] for row, column in zip(rows, columns)}
        if values not in out:  # few whole numbers: the same set can come twice
            out.append(values)
    return out


def rounds(n, tries):
    """[(how many play, tries each)] from `n` candidates beside the original to FINALISTS."""
    out = []
    while True:
        out.append((n, tries))
        if n <= FINALISTS:
            return out
        n, tries = max(FINALISTS, math.ceil(n / 3)), min(2 * tries, LIMITS["prove"][1])


def score(results):
    """How good a candidate is on {situation: [results of each round]}: the mean share of tries
    made, then the time they took (shorter is better)."""
    shares, times = [], []
    for runs in results.values():
        tries = [t for r in runs for t in r["prove"]]
        shares.append(sum(t["ok"] for t in tries) / max(1, len(tries)))
        times += [t["time"] for t in tries if t["ok"] and t["why"] != "resistito"]
    return (round(sum(shares) / max(1, len(shares)), 9), -sum(times) / len(times) if times else -math.inf)


def share(results):
    return score(results)[0]


def key_of(candidate, situation, seed):
    return "%d|%s|%d" % (candidate, situation, seed)


def merged(runs):
    """The results of the same candidate on several situations as one list of tries."""
    return {"prove": [dict(t, **{"try": "%s %s" % (name, t["try"])}) for name, r in runs.items() for t in r["prove"]]}


def faster(new, old):
    """The same tries made by both: how many the new version ends sooner, how many later, and the
    probability of that by chance (scenarios.comparison), with the mean seconds of both."""
    before = {t["try"]: t["time"] for t in old["prove"] if t["ok"] and t["why"] != "resistito"}
    pairs = [(t["time"], before[t["try"]]) for t in new["prove"] if t["ok"] and t["try"] in before]
    turns = {"prove": [{"try": i, "ok": a < b} for i, (a, b) in enumerate(pairs)]}
    other = {"prove": [{"try": i, "ok": b < a} for i, (a, b) in enumerate(pairs)]}
    mean = lambda k: sum(p[k] for p in pairs) / len(pairs) if pairs else None  # noqa: E731
    return dict(scenarios.comparison(turns, other), nuovo=mean(0), originale=mean(1))


def search(state, evaluate, save=lambda state: None):
    """Plays the search described by `state` (new_state()) and returns it finished. evaluate(jobs)
    plays [(candidate, situation, seed, tries)] and yields (job, results()) as they end: what
    state["giocate"] already has is not played again, so an interrupted search goes on. save(state)
    after each result."""
    names, played = state["situazioni"], state["giocate"]

    def play(who, seed, tries):
        jobs = [(c, s, seed, tries) for c in who for s in names if key_of(c, s, seed) not in played]
        for (c, s, k, _), result in evaluate(jobs):
            played[key_of(c, s, k)] = {"prove": result["prove"]}
            save(state)
        return {c: {s: played[key_of(c, s, seed)] for s in names} for c in who}

    alive, results = list(range(1, len(state["candidati"]))), {}
    plan = rounds(len(alive), state["prove"])
    state["giri"] = []
    for level, (n, tries) in enumerate(plan):
        alive = alive[:n]
        state["fase"] = "giro %d di %d" % (level + 1, len(plan))
        for c, runs in play([0] + alive, state["seme"] * 1000 + level, tries).items():
            for s, r in runs.items():
                results.setdefault(c, {}).setdefault(s, []).append(r)
        if level == 0 and all(results[c] == results[0] for c in alive):  # nothing to choose among
            state.update(fase="", stato="finita", inutile=True)
            save(state)
            return state
        # Those with the same score stay in the order they came: the same search, the same end.
        alive.sort(key=lambda c: score(results[c]), reverse=True)
        state["giri"].append({"prove": tries, "ordine": [{"candidato": c, "quota": share(results[c])}
                                                         for c in sorted([0] + alive, key=lambda c: score(results[c]), reverse=True)]})
        save(state)
    best = alive[0]
    state["fase"] = "verifica finale"
    last = play([0, best], FINAL_SEED + state["seme"], state["finale"])
    old, new = merged(last[0]), merged(last[best])
    c = scenarios.comparison(new, old)
    count = lambda r: {"riuscite": sum(t["ok"] for t in r["prove"]), "n": len(r["prove"])}  # noqa: E731
    state["migliore"] = {"candidato": best, "valori": state["candidati"][best], "originale": count(old), "nuovo": count(new),
                         "per_situazione": {s: {"originale": count(last[0][s]), "nuovo": count(last[best][s])} for s in names},
                         "confronto": c, "tempi": faster(new, old),
                         "verdetto": {"a": "meglio", "b": "peggio"}.get(c["verdetto"], "incerto")}
    m = state["migliore"]
    if m["verdetto"] == "incerto" and m["tempi"]["verdetto"] == "a" and m["nuovo"]["riuscite"] >= m["originale"]["riuscite"]:
        m["verdetto"] = "veloce"  # it makes as many, in less time
    state["fase"], state["stato"] = "", "finita"
    save(state)
    return state


def new_state(name, rows, situations, n=CANDIDATES, tries=TRIES, final=FINAL_TRIES, seed=1, blue=scenarios.BLUE,
              robot=robot_configs.STANDARD, root=ROOT):
    """A search to play: what is tuned, its candidates and its exam (situations: {name: data})."""
    for value, key in ((n, "candidati"), (tries, "prove"), (final, "finale"), (seed, "seme")):
        lo, hi = LIMITS.get(key, (1, 800))
        if isinstance(value, bool) or not isinstance(value, int) or not lo <= value <= hi:
            raise UserError("%s: serve un intero da %d a %d" % (key, lo, hi))
    if not situations:
        raise UserError("scegli almeno una situazione della Palestra su cui provare")
    chosen = candidates(rows, n, seed)
    if len(chosen) < 2:
        raise UserError("tra minimo e massimo non c'è niente di diverso da provare")
    return {"sketch": name, "impronta": fingerprint(name, root), "parametri": rows, "situazioni": situations,
            "candidati": chosen, "prove": tries, "finale": final, "seme": seed, "blu": blue, "robot": robot,
            "giocate": {}, "giri": [], "fase": "", "secondi": 0, "stato": "in corso", "migliore": None}


def total_tries(state):
    """Tries of the whole search, and those already played."""
    n, plan = len(state["situazioni"]), rounds(len(state["candidati"]) - 1, state["prove"])
    return (n * (sum((who + 1) * tries for who, tries in plan) + 2 * state["finale"]),
            sum(len(r["prove"]) for r in state["giocate"].values()))


def summary(state):
    """What the search found, in words."""
    m = state.get("migliore")
    if state.get("inutile"):
        return ("Questi parametri non cambiano niente nelle situazioni scelte: ogni versione fa le stesse identiche cose. "
                "Scegli situazioni in cui contano, o altri parametri")
    if not m:
        return "ricerca non finita"
    values = ", ".join("%s = %s (era %s)" % (r["nome"], number_text(m["valori"][r["nome"]]), number_text(r["valore"])) for r in state["parametri"])
    head = {"meglio": "Trovata una versione migliore", "veloce": "Trovata una versione più veloce", "peggio": "Nessun miglioramento: sulle prove nuove va meglio lo sketch di prima",
            "incerto": "Nessun miglioramento sicuro: la differenza può essere un caso"}[m["verdetto"]]
    text = "%s. Su prove mai viste riesce %d volte su %d, prima %d su %d. Valori: %s" % (
        head, m["nuovo"]["riuscite"], m["nuovo"]["n"], m["originale"]["riuscite"], m["originale"]["n"], values)
    t = m["tempi"]
    if t["nuovo"] is not None and t["verdetto"] != "incerto":
        text += ". Nelle prove riuscite da tutti e due ci mette in media %s s, prima %s s" % tuple(
            ("%.1f" % t[k]).replace(".", ",") for k in ("nuovo", "originale"))
    if m["originale"]["riuscite"] == m["originale"]["n"] and m["verdetto"] != "veloce":
        text += ". Lo sketch riesce già sempre: scegli situazioni più difficili"
    return text


# ---- Files and Webots -------------------------------------------------------------------------

def path_of(tid, root=ROOT):
    if not isinstance(tid, str) or not TUNE_ID.match(tid):
        raise UserError("ricerca sconosciuta: %r" % (tid,))
    return os.path.join(root, "logs", tid + ".json")


def _is_search(state):
    """Whether the file holds a search: a broken one is not listed instead of stopping the page."""
    if not isinstance(state, dict):
        return False
    played = state.get("giocate")
    return (all(isinstance(state.get(k), list) for k in ("parametri", "candidati")) and isinstance(state.get("situazioni"), dict) and
            isinstance(played, dict) and
            all(isinstance(r, dict) and isinstance(r.get("prove"), list) and all(isinstance(t, dict) for t in r["prove"])
                for r in played.values()))


def load(tid, root=ROOT):
    path = path_of(tid, root)
    try:
        with open(path, encoding="utf-8") as f:
            state = json.load(f)
    except (OSError, ValueError, RecursionError):
        state = None
    if not _is_search(state):
        raise UserError("la ricerca %s non c'è o non si legge" % tid)
    return dict(state, id=tid)


def list_all(root=ROOT, limit=10):
    """The last searches, newest first, without what was played."""
    out = []
    for path in sorted(glob.glob(os.path.join(root, "logs", "tune_*.json")), reverse=True):
        try:
            state = load(os.path.basename(path)[:-5], root)
            out.append(view(state))
        except (UserError, KeyError, TypeError):
            continue
        if len(out) >= limit:
            break
    return out


def view(state):
    """A search for the page: all but the tries, with its progress."""
    asked, done = total_tries(state)
    return dict({k: v for k, v in state.items() if k not in ("giocate", "situazioni", "impronta")},
                situazioni=list(state["situazioni"]), chieste=asked, fatte=done,
                mancano=round(state["secondi"] / done * (asked - done)) if done and state["stato"] == "in corso" else None,
                testo=summary(state) if state["stato"] == "finita" else "")


def reserve(root=ROOT):
    """The id of a new search: its file is created here, so two searches never share one."""
    os.makedirs(os.path.join(root, "logs"), exist_ok=True)
    base = "tune_" + match.new_stamp()
    for n in range(1, 1000):
        tid = base if n == 1 else "%s_%d" % (base, n)
        try:
            os.close(os.open(path_of(tid, root), os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            return tid
        except FileExistsError:
            continue
    raise UserError("troppe ricerche nello stesso secondo")


def run(state, build, root=ROOT, parallel=2, webots=None, robot_config=None, on_start=None, on_line=None, stopped=lambda: False,
        on_change=lambda state: None):
    """Plays (or goes on with) a search in Webots. build(sketch) compiles one; stopped(): true when
    it must stop: what was played is kept. on_change(state) after each run."""
    state.setdefault("id", None)
    if state["id"] is None:
        state["id"] = reserve(root)
    if fingerprint(state["sketch"], root) != state["impronta"]:
        raise UserError("%s è cambiato da quando la ricerca è cominciata: fanne una nuova" % state["sketch"])
    lock, failed = threading.Lock(), threading.Event()
    spent, started = state.get("secondi", 0), [None]  # started: when the tries begin, the build is not counted

    def save(s):
        s["secondi"] = round(spent + (time.monotonic() - started[0] if started[0] else 0), 1)  # for how long is left
        with lock:
            match.write_json(path_of(s["id"], root), {k: v for k, v in s.items() if k != "id"})
        on_change(s)

    state["stato"] = "in corso"
    save(state)
    copy = None

    def one(job):
        c, name, seed, tries = job
        if failed.is_set() or stopped():
            return None
        values = ";".join("%s=%r" % kv for kv in state["candidati"][c].items())
        folder = os.path.join(root, "logs", "%s_run_%d_%s_%d" % (state["id"], c, name, seed))
        try:
            info = scenarios.run(name, copy, state["blu"], tries, seed, state["situazioni"][name], root, fast=True, webots=webots,
                                 folder=folder, env={ENV: values}, on_start=on_start, on_line=on_line,
                                 robots={"yellow": robot_config}, robot_names={"yellow": state["robot"]})
        finally:
            shutil.rmtree(folder, ignore_errors=True)  # hundreds of them: the results are in the state
        if stopped():
            return None
        if info["drill"]["n"] < tries:
            why = "; ".join("%s: %s" % tuple(p) for p in info["problems"]) or "Webots si è chiuso prima della fine"
            raise UserError("le prove di %s non sono arrivate in fondo (%s)" % (name, why))
        return info["drill"]

    def evaluate(jobs):
        with concurrent.futures.ThreadPoolExecutor(max_workers=parallel) as pool:
            futures = {pool.submit(one, job): job for job in jobs}
            for future in concurrent.futures.as_completed(futures):
                try:
                    result = future.result()
                except BaseException:
                    failed.set()
                    raise
                if result is None:
                    failed.set()
                    raise Stopped()
                yield futures[future], result

    try:
        copy = make_tunable(state["sketch"], state["parametri"], root)
        build(copy)
        started[0] = time.monotonic()
        search(state, evaluate, save)
    except Stopped:
        state["stato"] = "interrotta"
        save(state)
    except BaseException:
        state["stato"] = "interrotta"
        save(state)
        raise
    finally:
        if copy:
            remove_copy(copy, root)
    return state


class Stopped(Exception):
    """The search was asked to stop."""


def free_name(name, root=ROOT):
    """A name for the tuned version of `name` that no sketch or controller has."""
    base = re.sub(r"_regolato(_\d+)?$", "", name)
    for n in range(1, 1000):
        end = "_regolato" if n == 1 else "_regolato_%d" % n
        new = base[:31 - len(end)] + end
        if not os.path.exists(sketches.sketch_dir(new, root)) and not os.path.exists(os.path.join(root, "controllers", new)):
            return new
    raise UserError("troppe versioni regolate di %s" % name)


def build_with_make(name, root=ROOT):
    make = ["cmd", "/c", "make.cmd"] if os.name == "nt" else ["make"]
    done = subprocess.run(make + ["--no-print-directory", "build", "CONTROLLERS=controllers/%s/" % name], cwd=root,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if done.returncode:
        raise UserError("la compilazione non è riuscita:\n" + done.stdout.decode("utf-8", "replace")[-3000:])


def parse_set(text):
    m = re.match(r"^(\w+)=(%s)\.\.(%s)$" % (NUMBER, NUMBER), text)
    if not m:
        raise argparse.ArgumentTypeError("scrivi NOME=MINIMO..MASSIMO")
    return m.group(1), (float(m.group(2)), float(m.group(3)))


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("sketch", nargs="?")
    p.add_argument("--exam", action="append", metavar="SITUATION", help="situation to play (default: all of situazioni/)")
    p.add_argument("--set", action="append", type=parse_set, metavar="NAME=MIN..MAX", help="tune these instead of the @regola ones")
    p.add_argument("--list", action="store_true", help="the numbers of the sketch that can be tuned, and stop")
    p.add_argument("--candidates", type=int, default=CANDIDATES)
    p.add_argument("--tries", type=int, default=TRIES, help="tries per situation in the first round")
    p.add_argument("--final", type=int, default=FINAL_TRIES, help="tries per situation in the final check")
    p.add_argument("--parallel", type=int, default=2, help="Webots at the same time")
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--blue", default=scenarios.BLUE, metavar="SKETCH")
    p.add_argument("--robot", default=robot_configs.STANDARD, help="robot configuration (robots/*.json)")
    p.add_argument("--resume", metavar="ID", help="go on with an interrupted search (tune_...)")
    p.add_argument("--save", metavar="NAME", help="name of the new sketch (default: <sketch>_regolato)")
    p.add_argument("--webots", default=None)
    a = p.parse_args(argv)
    if not a.sketch and not a.resume:
        p.error("serve lo sketch, o --resume")
    try:
        if a.resume:
            state = load(a.resume)
        else:
            if a.sketch not in sketches.list_sketches():
                raise UserError("sketch sconosciuto: %s" % a.sketch)
            if a.list:
                for r in constants(a.sketch):
                    limits = "" if r.get("min") is None else "   @regola %s .. %s" % (number_text(r["min"]), number_text(r["max"]))
                    print("%s:%d  %s%s%s" % (r["file"], r["riga"], r["nome"], " = " + number_text(r["valore"]) if "valore" in r else "",
                                             "  " + r["errore"] if r.get("errore") else limits))
                return 0
            rows = choose(a.sketch, dict(a.set) if a.set else None)
            names = a.exam or [s["nome"] for s in scenarios.list_all() if "errore" not in s]
            state = new_state(a.sketch, rows, {n: scenarios.load(n) for n in names}, a.candidates, a.tries, a.final, a.seed,
                              a.blue, a.robot)
        if not LIMITS["insieme"][0] <= a.parallel <= LIMITS["insieme"][1]:
            raise UserError("--parallel: da %d a %d" % LIMITS["insieme"])
        config = robot_configs.load_config(state["robot"], robot_configs.proto_fields())
        shown, started = [0], time.monotonic()

        def progress(s):
            asked, done = total_tries(s)
            if done - shown[0] >= asked / 40 or done == asked:
                shown[0] = done
                print("%s: %d prove su %d (%.0f s)" % (s["fase"], done, asked, time.monotonic() - started), flush=True)

        build_with_make(state["blu"])
        state = run(state, build_with_make, parallel=a.parallel, webots=a.webots, robot_config=config, on_change=progress)
        print("logs/%s.json" % state["id"])
        print(summary(state))
        if state["migliore"] and (state["migliore"]["verdetto"] in GOOD or a.save):
            new = a.save or free_name(state["sketch"])
            write_sketch(state, new)
            print("nuovo sketch: sketches/%s" % new)
    except KeyboardInterrupt:
        sys.exit("fermata: riprendi con --resume")
    except (UserError, RuntimeError) as e:
        sys.exit(str(e))
    return 0


if __name__ == "__main__":
    sys.exit(main())
