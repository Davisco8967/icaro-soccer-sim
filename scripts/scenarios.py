#!/usr/bin/env python3
"""Situations to train on (docs/ROADMAP.md fase 40): files in situazioni/, many tries of each in one
Webots run (controllers/referee/drill.py judges them), and how often the yellow team makes it.

  python3 scripts/scenarios.py list
  python3 scripts/scenarios.py run rigore --yellow mio_sketch [--blue esempio_portiere] [--tries 20]
  python3 scripts/scenarios.py run rigore --yellow versione_nuova --against versione_vecchia
  python3 scripts/scenarios.py all --yellow mio_sketch       every situation of the folder

With --against both versions play the same tries (same places, same noise), so the difference is
in the sketch: comparison() says whether it could still be chance. Python standard library only."""

import argparse
import concurrent.futures
import json
import math
import os
import sys

import match  # same folder: play (and it finds controllers/referee)
import robots as robot_configs
import stats
from sketches import NAME, UserError

import drill  # noqa: E402  (controllers/referee, on the path since match)

ROOT = match.ROOT
FOLDER = "situazioni"
TRIES = 20
BLUE = "esempio_portiere"
CHANCE = 0.05  # below this probability a difference is not put down to chance


def folder_of(root=ROOT):
    return os.path.join(root, FOLDER)


def path_of(name, root=ROOT):
    if not isinstance(name, str) or not NAME.match(name):
        raise UserError("nome della situazione non valido: solo lettere minuscole, cifre e _, inizia con una lettera")
    return os.path.join(folder_of(root), name + ".json")


def check(data):
    try:
        return drill.check(data)
    except ValueError as e:
        raise UserError(str(e))


def load(name, root=ROOT):
    """The situation `name`, checked and with every value."""
    try:
        with open(path_of(name, root), encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        raise UserError("situazione sconosciuta: %s" % name)
    except (OSError, ValueError) as e:
        raise UserError("%s/%s.json non si legge: %s" % (FOLDER, name, e))
    try:
        return check(data)
    except UserError as e:
        raise UserError("%s/%s.json: %s" % (FOLDER, name, e))


def list_all(root=ROOT):
    """[{nome, ...situation} or {nome, errore}] of the folder, by name."""
    folder, found = folder_of(root), []
    names = sorted(n[:-5] for n in os.listdir(folder) if n.endswith(".json")) if os.path.isdir(folder) else []
    for name in names:
        if not NAME.match(name):
            continue
        try:
            found.append(dict(load(name, root), nome=name))
        except UserError as e:
            found.append({"nome": name, "errore": str(e)})
    return found


def save(name, data, root=ROOT, replace=True):
    path, data = path_of(name, root), check(data)
    if not replace and os.path.exists(path):
        raise UserError("la situazione %s c'è già" % name)
    os.makedirs(folder_of(root), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, path)
    return dict(data, nome=name)


def delete(name, root=ROOT):
    try:
        os.remove(path_of(name, root))
    except FileNotFoundError:
        raise UserError("situazione sconosciuta: %s" % name)


def results(events, asked):
    """What the tries of a run say: how many, how many made it, their share with its 95%
    interval (Wilson), the median time of those, and why each ended."""
    tries = [{k: e.get(k) for k in ("try", "ok", "why", "time")} for e in events if e["event"] == "try_end"]
    won = [t for t in tries if t["ok"]]
    why = {}
    for t in tries:
        why[t["why"]] = why.get(t["why"], 0) + 1
    times = sorted(t["time"] for t in won if t["why"] != "resistito")
    middle = len(times) // 2
    n = len(tries)
    _, low, high = stats.wilson(len(won), n)
    return {"chieste": asked, "prove": tries, "n": n, "riuscite": len(won), "quota": len(won) / n if n else None,
            "da": low, "a": high, "perche": why,
            "tempo": None if not times else times[middle] if len(times) % 2 else (times[middle - 1] + times[middle]) / 2}


def comparison(a, b):
    """Two versions on the same tries (results()): how many only one of them made, the
    probability of such a difference if they were equal (exact sign test) and the verdict."""
    other = {t["try"]: t["ok"] for t in b["prove"]}
    pairs = [(t["ok"], other[t["try"]]) for t in a["prove"] if t["try"] in other]
    only_a, only_b = sum(x and not y for x, y in pairs), sum(y and not x for x, y in pairs)
    n = only_a + only_b
    chance = min(1.0, 2 * sum(math.comb(n, k) for k in range(min(only_a, only_b) + 1)) / 2 ** n) if n else 1.0
    verdict = "incerto" if chance >= CHANCE else "a" if only_a > only_b else "b"
    return {"solo_a": only_a, "solo_b": only_b, "caso": chance, "verdetto": verdict}


def run(name, yellow, blue=BLUE, tries=TRIES, seed=1, situation=None, root=ROOT, **options):
    """Plays the tries (match.play, to which `options` go) and returns its info with "drill" =
    results(). situation: the data instead of the file `name` (the editor of the app)."""
    situation = check(situation) if situation is not None else load(name, root)
    if isinstance(tries, bool) or not isinstance(tries, int) or not 1 <= tries <= drill.MAX_TRIES:
        raise UserError("prove: serve un intero da 1 a %d" % drill.MAX_TRIES)
    asked = {"nome": name, "situazione": situation, "prove": tries, "seme": seed}
    info = match.play(yellow, blue, seed=seed, root=root, drill=asked, **options)
    folder = os.path.join(root, "logs", info["id"])
    info["drill"].update(results(match.read_events(os.path.join(folder, "events.jsonl")), tries))
    match.write_info(folder, info)
    return info


def why_text(why):
    return ", ".join("%s %d" % (drill.WHY.get(k, k), n) for k, n in sorted(why.items(), key=lambda kv: -kv[1]))


def text(name, label, r):
    if not r["n"]:
        return "%s · %s: nessuna prova finita" % (name, label)
    took = "" if r["tempo"] is None else ", di solito in %s s" % ("%.1f" % r["tempo"]).replace(".", ",")
    return "%s · %s: riuscita %d su %d (%.0f%%, probabile tra %.0f%% e %.0f%%)%s — %s" % (
        name, label, r["riuscite"], r["n"], 100 * r["quota"], 100 * r["da"], 100 * r["a"], took, why_text(r["perche"]))


def comparison_text(c, a, b):
    if c["verdetto"] == "incerto":
        return "differenza che può essere un caso (%d prove solo %s, %d solo %s): prova con più ripetizioni" % (
            c["solo_a"], a, c["solo_b"], b)
    return "%s è meglio (%d prove solo %s, %d solo %s; per caso succede %s volte su 100)" % (
        a if c["verdetto"] == "a" else b, c["solo_a"], a, c["solo_b"], b, ("%.1f" % (100 * c["caso"])).replace(".", ","))


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("do", choices=("list", "run", "all"))
    p.add_argument("name", nargs="?")
    p.add_argument("--yellow", default="esempio_attaccante", metavar="SKETCH", help="the version to train")
    p.add_argument("--against", default=None, metavar="SKETCH", help="another version on the same tries")
    p.add_argument("--blue", default=BLUE, metavar="SKETCH", help="the opponents (default %s)" % BLUE)
    p.add_argument("--yellow-robot", default=robot_configs.STANDARD, help="robot configuration (robots/*.json)")
    p.add_argument("--tries", type=int, default=TRIES)
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--webots", default=None)
    args = p.parse_args(argv)
    try:
        if args.do == "list":
            for s in list_all():
                print("%-20s %s" % (s["nome"], s.get("errore") or drill.GOALS[s["obiettivo"]] + " · " + s["descrizione"]))
            return 0
        if args.do == "run" and not args.name:
            p.error("run: serve il nome della situazione")
        config = robot_configs.load_config(args.yellow_robot, robot_configs.proto_fields())
        names = [args.name] if args.do == "run" else [s["nome"] for s in list_all()]
        for name in names:
            versions = [args.yellow] + ([args.against] if args.against else [])
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                infos = list(pool.map(lambda v: run(name, v, args.blue, args.tries, args.seed, fast=True, webots=args.webots,
                                                    robots={"yellow": config}, robot_names={"yellow": args.yellow_robot}), versions))
            for version, info in zip(versions, infos):
                print(text(name, version, info["drill"]), " (logs/%s)" % info["id"], flush=True)
                for who, why in info["problems"]:
                    print("ATTENZIONE %s: %s" % (who, why))
            if len(infos) == 2:
                print("  " + comparison_text(comparison(infos[0]["drill"], infos[1]["drill"]), *versions))
    except (UserError, RuntimeError) as e:
        sys.exit(str(e))
    return 0


if __name__ == "__main__":
    sys.exit(main())
