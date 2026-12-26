#!/usr/bin/env python3
"""A series of matches between two versions of a sketch (docs/ROADMAP.md fase 17): is version
A really better than version B, or was the last match luck?

  python3 scripts/series.py --a mio_sketch --b esempio_attaccante --matches 10 --half 60 --parallel 2
  python3 scripts/series.py --a esempio_attaccante --a2 esempio_portiere --b esempio_attaccante

N fast matches A against B (scripts/match.py), each with its own noise seed (match i: seed
first_seed + i - 1), so each is a different match; A plays yellow in the odd matches and blue
in the even ones (the sides are not equal; the seed also draws the first kick-off). K at a time
(--parallel; each Webots takes a processor core). Everything goes to logs/series_<date>/:
series.json (settings, each match as it ends, the summary of scripts/stats.py) and one folder
per match (match_01/ ... as scripts/match.py writes them, poses.csv included). At the end
prints the summary and the verdict. Run `make build` first. Python 3 standard library only.
"""

import argparse
import concurrent.futures
import json
import os
import sys
import threading

import match
import robots as robot_configs
import stats

ROOT = match.ROOT
OTHER = {"yellow": "blue", "blue": "yellow"}


def series_folder(stamp, root=ROOT):
    return os.path.join(root, "logs", "series_" + stamp)


def plan(n, first_seed=1):
    """[(number, seed, side of A)] of a series of n matches: A yellow in the odd ones."""
    return [(i, first_seed + i - 1, "yellow" if i % 2 else "blue") for i in range(1, n + 1)]


def eta(series):
    """Seconds left to a running series when its last match ended: the matches still to end, K
    at a time (parallel), each as long as the mean of the ended ones. None before the first
    ends and once the series is over."""
    rows = series.get("matches") or []
    walls = [r["wall_s"] for r in rows if r.get("wall_s")]
    left = series.get("planned", 0) - len(rows)
    if series.get("state") != "running" or not walls or left <= 0:
        return None
    parallel = max(1, int(series.get("parallel") or 1))
    return -(-left // parallel) * sum(walls) / len(walls)


def eta_text(seconds):
    """The time left in words, for the terminal and the app."""
    minutes = round(seconds / 60)
    return "about 1 min left" if minutes <= 1 else "about %d min left" % minutes


def write_series(folder, series):
    match.write_json(os.path.join(folder, "series.json"), series)  # the app reads it meanwhile


def read_series(folder):
    """series.json of a series folder, or None (not there, cut in half, not a series)."""
    try:
        with open(os.path.join(folder, "series.json"), encoding="utf-8") as f:
            s = json.load(f)
    except (OSError, ValueError, RecursionError):
        return None
    ok = (isinstance(s, dict) and all(isinstance(s.get(k), str) for k in ("stamp", "a", "b")) and
          isinstance(s.get("planned"), int) and isinstance(s.get("matches"), list) and
          all(isinstance(m, dict) for m in s["matches"]) and isinstance(s.get("summary"), (dict, type(None))))
    if ok and s.get("state") == "running" and match.abandoned(folder):
        s["state"] = "stopped"
    return s if ok else None


def list_series(root=ROOT, limit=20):
    """series.json of the series in logs/series_*/, newest first, each with its "id"."""
    found = []
    logs = os.path.join(root, "logs")
    names = sorted((n for n in os.listdir(logs) if n.startswith("series_")), reverse=True) if os.path.isdir(logs) else []
    for name in names:
        series = read_series(os.path.join(logs, name))
        if series is not None:
            series["id"] = name
            found.append(series)
            if len(found) >= limit:
                break
    return found


def run_series(a, b, n, half=60, parallel=1, first_seed=1, robots=None, robot_names=None, webots=None, root=ROOT,
               stamp=None, on_start=None, on_match=None, stopped=None, base_world=None, cameras=None, rules=None):
    """Plays the series and returns its series.json. a, b: the sketch of each version, one for
    both robots or a pair (robot 1, robot 2); robots, robot_names, cameras: {"a": ..., "b": ...}
    as match.play() takes them per team. on_start(proc): every Webots started; on_match(series,
    row): after each match, with its row; stopped(): true when the series must stop (no new
    match starts); rules: referee settings of every match (match.play)."""
    if n < 1:
        raise ValueError("a series has at least one match")
    stamp = stamp or match.reserve_stamp(root, prefix="series_")
    folder = series_folder(stamp, root)
    os.makedirs(folder, exist_ok=True)
    robots, robot_names, cameras = robots or {}, robot_names or {}, cameras or {}
    series = {"stamp": stamp, "a": match.team_text(a), "b": match.team_text(b), "half": half, "planned": n,
              "parallel": parallel, "first_seed": first_seed, "rules": rules or {},
              "a_robot": match.team_text(robot_names.get("a", robot_configs.STANDARD)),
              "b_robot": match.team_text(robot_names.get("b", robot_configs.STANDARD)),
              "state": "running", "matches": [], "summary": None}
    write_series(folder, series)
    lock = threading.Lock()
    failed = threading.Event()  # a match raised: the queued ones do not start

    def one(number, seed, a_team):
        if failed.is_set() or (stopped and stopped()):
            return None
        sides = {a_team: (a, robots.get("a"), robot_names.get("a", robot_configs.STANDARD), cameras.get("a")),
                 OTHER[a_team]: (b, robots.get("b"), robot_names.get("b", robot_configs.STANDARD), cameras.get("b"))}
        sub = "match_%02d" % number
        info = match.play(sides["yellow"][0], sides["blue"][0], half, fast=True,
                          robots={team: sides[team][1] for team in sides},
                          robot_names={team: sides[team][2] for team in sides}, webots=webots, on_start=on_start,
                          cameras={team: sides[team][3] for team in sides},
                          root=root, base_world=base_world, seed=seed, folder=os.path.join(folder, sub),
                          stamp="%s_%02d" % (stamp, number), rules=rules)
        row = {"number": number, "folder": sub, "seed": seed, "a_team": a_team, "state": info["state"],
               "score": info.get("score"), "wall_s": info.get("wall_s"),
               "problems": info.get("problems", [])}
        if info["state"] == "finished":
            row.update(stats.as_a(stats.folder_stats(os.path.join(folder, sub)), a_team))
        return row

    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, int(parallel))) as pool:
            futures = [pool.submit(one, *p) for p in plan(n, first_seed)]
            for future in concurrent.futures.as_completed(futures):
                try:
                    row = future.result()
                except BaseException:
                    failed.set()
                    raise
                if row is None:
                    continue
                with lock:
                    series["matches"] = sorted(series["matches"] + [row], key=lambda r: r["number"])
                    done = [r for r in series["matches"] if r["state"] == "finished"]
                    series["summary"] = stats.series_stats(done) if done else None
                    write_series(folder, series)
                if on_match:
                    on_match(series, row)
    finally:
        finished = sum(r["state"] == "finished" for r in series["matches"])
        series["state"] = "finished" if finished == n else "stopped"
        write_series(folder, series)
    series["id"] = os.path.basename(folder)
    return series


def problems_of(series):
    """The programs that ended by themselves in the matches of the series, once each."""
    found = []
    for row in series["matches"]:
        found += [p for p in row.get("problems") or [] if p not in found]
    return found


def parser():
    p = argparse.ArgumentParser(description="Play a series of matches between two versions of a sketch.")
    p.add_argument("--a", required=True, metavar="SKETCH", help="version A (both robots unless --a2)")
    p.add_argument("--b", required=True, metavar="SKETCH", help="version B (both robots unless --b2)")
    p.add_argument("--a2", default=None, metavar="SKETCH", help="robot 2 of version A")
    p.add_argument("--b2", default=None, metavar="SKETCH", help="robot 2 of version B")
    p.add_argument("--a-robot", default=robot_configs.STANDARD, help="robot configuration of A (robots/*.json)")
    p.add_argument("--b-robot", default=robot_configs.STANDARD, help="robot configuration of B")
    p.add_argument("--matches", type=int, default=10, help="number of matches")
    p.add_argument("--half", type=float, default=60, help="seconds per half")
    p.add_argument("--parallel", type=int, default=1, help="matches at the same time")
    p.add_argument("--first-seed", type=int, default=1, help="seed of the first match (then +1 each)")
    p.add_argument("--rules", metavar="FILE.json", default=None, help="referee settings (as match.py --rules)")
    p.add_argument("--webots", default=None, help="path of the webots executable")
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    if args.matches < 1 or args.parallel < 1:
        sys.exit("--matches and --parallel must be at least 1")
    fields = robot_configs.proto_fields()
    try:
        robots = {"a": robot_configs.load_config(args.a_robot, fields), "b": robot_configs.load_config(args.b_robot, fields)}
        rules = match.load_rules(args.rules) if args.rules else None
    except (robot_configs.UserError, RuntimeError) as e:
        sys.exit(str(e))
    a = (args.a, args.a2 or args.a)
    b = (args.b, args.b2 or args.b)
    print("A: %s   B: %s   %d matches of 2 x %g s, %d at a time" % (match.team_text(a), match.team_text(b),
                                                                     args.matches, args.half, args.parallel), flush=True)

    def progress(series, row):
        score = row.get("score") or {}
        left = eta(series)
        print("%d/%d: match %d (seed %d, A %s) yellow %s - %s blue%s" % (
            len(series["matches"]), series["planned"], row["number"], row["seed"], row["a_team"],
            score.get("yellow", "-"), score.get("blue", "-"), "" if left is None else "   " + eta_text(left)),
            flush=True)

    try:
        series = run_series(a, b, args.matches, args.half, args.parallel, args.first_seed, robots,
                            {"a": args.a_robot, "b": args.b_robot}, args.webots, on_match=progress, rules=rules)
    except (RuntimeError, robot_configs.UserError) as e:
        sys.exit(str(e))
    print("folder: logs/%s" % series["id"])
    for name, why in problems_of(series):
        print("ATTENZIONE %s: %s (il confronto non è alla pari)" % (name, why))
    if series["summary"] is None:
        print("no match finished")
        return 1
    print(stats.series_text(series["summary"], "A (%s)" % series["a"], "B (%s)" % series["b"]))
    return 0 if series["state"] == "finished" else 1


if __name__ == "__main__":
    sys.exit(main())
