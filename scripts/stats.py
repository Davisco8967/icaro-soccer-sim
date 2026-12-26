"""Statistics of matches and of a series of matches (docs/ROADMAP.md fase 17, docs/SPEC.md §6).
Pure Python, standard library only, no Webots: it reads what the referee writes in each match
folder (events.jsonl, poses.csv) and tells whether version A of a sketch plays better than
version B.

Per match: goals, fouls (out of bounds, multiple defense) and possession of each team.
Possession: at each pose sample during play (phase "play"), the team of the robot on the field
nearest to the ball, if it is within POSSESSION_RADIUS of it; samples with no robot that close
belong to nobody.

Per series of A against B (A's point of view): wins, draws and losses; the mean goal difference
with its 95% interval (Student's t); the share of the decided matches that A won, with its 95%
Wilson interval; a verdict in words. The verdict follows the goal difference: "A è meglio" if
the whole interval is above 0, "B è meglio" if below, "pari" if the interval lies within
+-EQUIVALENT_GOALS, else "gioca più partite".

  python3 scripts/stats.py logs/match_20261206_101500        # one match
  python3 scripts/stats.py logs/series_20261206_101500       # a series (series.json)
"""

import csv
import math
import os
import sys

import files  # same folder

POSSESSION_RADIUS = 0.25   # m: the ball is a team's when its nearest robot is this close [knob]
EQUIVALENT_GOALS = 0.5     # goals per match: a smaller difference is "pari" [knob]
FOULS = ("out_of_bounds", "multiple_defense")
TEAMS = ("yellow", "blue")
VERDICTS = {"a": "A è meglio", "b": "B è meglio", "pari": "pari", "more": "gioca più partite"}

# Student's t, 97.5% quantile, for 1..30 degrees of freedom (two-sided 95%).
T975 = [12.706, 4.303, 3.182, 2.776, 2.571, 2.447, 2.365, 2.306, 2.262, 2.228, 2.201, 2.179, 2.160, 2.145,
        2.131, 2.120, 2.110, 2.101, 2.093, 2.086, 2.080, 2.074, 2.069, 2.064, 2.060, 2.056, 2.052, 2.048,
        2.045, 2.042]
Z975 = 1.959964


def t975(df):
    """97.5% quantile of Student's t with `df` degrees of freedom (df >= 1): the table up to 30,
    then the Cornish-Fisher expansion around the normal quantile (error < 0.001)."""
    if df < 1:
        raise ValueError("degrees of freedom must be at least 1")
    if df <= len(T975):
        return T975[int(df) - 1]
    z = Z975
    return (z + (z ** 3 + z) / (4 * df) + (5 * z ** 5 + 16 * z ** 3 + 3 * z) / (96 * df ** 2)
            + (3 * z ** 7 + 19 * z ** 5 + 17 * z ** 3 - 15 * z) / (384 * df ** 3))


def team_of(robot):
    """Team of a robot of the match worlds (Y1, Y2: yellow; B1, B2: blue)."""
    return {"Y": "yellow", "B": "blue"}.get(str(robot)[:1])


def read_events(path):
    """Events of a referee log (JSON lines); a half-written last line is skipped."""
    events = []
    if not os.path.isfile(path):
        return events
    with open(path, encoding="utf-8") as f:
        for line in f:
            try:
                events.append(files.parse_json(line))
            except ValueError:
                pass
    return events


def read_poses(path):
    """Rows of poses.csv as dicts of floats (strings for phase and the robot states), or None
    if there is no file."""
    if not os.path.isfile(path):
        return None
    rows = []
    with open(path, encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            try:
                rows.append({k: (v if k == "phase" or k.endswith("_state") else float(v)) for k, v in row.items()})
            except (TypeError, ValueError):
                continue  # a row cut short (a match stopped while writing it)
    return rows


def possession(poses, radius=POSSESSION_RADIUS):
    """{"yellow": share, "blue": share} of the samples during play with a robot near the ball
    (shares of those samples: they add up to 1), or None without any."""
    count = {team: 0 for team in TEAMS}
    for row in poses or []:
        if row.get("phase") != "play":
            continue
        best, team = radius, None
        for key in row:
            if key.endswith("_state") and row[key] == "in":
                name = key[:-len("_state")]
                d = math.hypot(row[name + "_x"] - row["ball_x"], row[name + "_y"] - row["ball_y"])
                if d <= best:
                    best, team = d, team_of(name)
        if team:
            count[team] += 1
    total = sum(count.values())
    return {team: count[team] / total for team in TEAMS} if total else None


def match_stats(events, poses=None):
    """Goals, fouls and possession of one match: {"goals": {team: n}, "fouls": {team: n},
    "foul_kinds": {team: {kind: n}}, "possession": {team: share} or None, "finished": bool}."""
    goals = {team: 0 for team in TEAMS}
    fouls = {team: 0 for team in TEAMS}
    kinds = {team: {} for team in TEAMS}
    finished = False
    for e in events:
        kind = e.get("event")
        if kind == "goal" and e.get("team") in goals:
            goals[e["team"]] += 1
        elif kind in FOULS:
            team = e.get("team") or team_of(e.get("robot"))
            if team in fouls:
                fouls[team] += 1
                kinds[team][kind] = kinds[team].get(kind, 0) + 1
        elif kind == "match_end":
            finished = True
            if isinstance(e.get("score"), dict):
                goals = {team: int(e["score"].get(team, goals[team])) for team in TEAMS}  # the final word
    return {"goals": goals, "fouls": fouls, "foul_kinds": kinds, "possession": possession(poses), "finished": finished}


def folder_stats(folder):
    """match_stats() of a match folder (events.jsonl, poses.csv)."""
    return match_stats(read_events(os.path.join(folder, "events.jsonl")), read_poses(os.path.join(folder, "poses.csv")))


def as_a(stats, a_team):
    """One match from A's point of view (A played `a_team`): {"for", "against", "result" W/D/L,
    "fouls_a", "fouls_b", "possession_a" (or None)}."""
    b_team = "blue" if a_team == "yellow" else "yellow"
    gf, ga = stats["goals"][a_team], stats["goals"][b_team]
    pos = stats.get("possession")
    return {"for": gf, "against": ga, "result": "W" if gf > ga else ("L" if gf < ga else "D"),
            "fouls_a": stats["fouls"][a_team], "fouls_b": stats["fouls"][b_team],
            "possession_a": pos[a_team] if pos else None}


def mean_interval(values):
    """(mean, low, high) of the 95% Student interval of the mean; low and high are None with
    fewer than 2 values."""
    n = len(values)
    if n == 0:
        return None, None, None
    mean = sum(values) / n
    if n < 2:
        return mean, None, None
    sd = math.sqrt(sum((v - mean) ** 2 for v in values) / (n - 1))
    half = t975(n - 1) * sd / math.sqrt(n)
    return mean, mean - half, mean + half


def wilson(successes, n, z=Z975):
    """(share, low, high): Wilson score interval of a proportion; None values if n is 0."""
    if n == 0:
        return None, None, None
    p = successes / n
    d = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / d
    half = z / d * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return p, max(0.0, centre - half), min(1.0, centre + half)


def verdict(low, high, equivalent=EQUIVALENT_GOALS):
    """Code of the verdict from the interval of the mean goal difference (A - B)."""
    if low is None:
        return "more"
    if low > 0:
        return "a"
    if high < 0:
        return "b"
    if -equivalent < low and high < equivalent:
        return "pari"
    return "more"


def series_stats(matches):
    """Summary of a series from A's point of view; `matches`: as_a() of each match."""
    n = len(matches)
    wins = sum(m["result"] == "W" for m in matches)
    draws = sum(m["result"] == "D" for m in matches)
    losses = n - wins - draws
    diff, low, high = mean_interval([m["for"] - m["against"] for m in matches])
    share, w_low, w_high = wilson(wins, wins + losses)
    pos = [m["possession_a"] for m in matches if m.get("possession_a") is not None]
    code = verdict(low, high)
    return {"matches": n, "wins": wins, "draws": draws, "losses": losses,
            "goals_for": sum(m["for"] for m in matches), "goals_against": sum(m["against"] for m in matches),
            "goal_diff": diff, "goal_diff_low": low, "goal_diff_high": high,
            "win_share": share, "win_share_low": w_low, "win_share_high": w_high,
            "fouls_a": sum(m["fouls_a"] for m in matches), "fouls_b": sum(m["fouls_b"] for m in matches),
            "possession_a": sum(pos) / len(pos) if pos else None,
            "verdict": code, "verdict_text": VERDICTS[code]}


def _num(v, digits=2):
    return "-" if v is None else ("%.*f" % (digits, v)).replace(".", ",")


def series_text(s, a="A", b="B"):
    """The summary of series_stats() in a few lines of Italian."""
    lines = ["%s contro %s: %d partite, %d vinte, %d pari, %d perse (gol %d - %d)"
             % (a, b, s["matches"], s["wins"], s["draws"], s["losses"], s["goals_for"], s["goals_against"])]
    lines.append("differenza reti media %s per partita, intervallo al 95%% da %s a %s"
                 % (_num(s["goal_diff"]), _num(s["goal_diff_low"]), _num(s["goal_diff_high"])))
    if s["win_share"] is not None:
        lines.append("partite decise vinte da %s: %s%%, intervallo di Wilson al 95%% da %s%% a %s%%"
                     % (a, _num(100 * s["win_share"], 0), _num(100 * s["win_share_low"], 0),
                        _num(100 * s["win_share_high"], 0)))
    lines.append("falli: %s %d, %s %d" % (a, s["fouls_a"], b, s["fouls_b"]))
    if s["possession_a"] is not None:
        lines.append("possesso di %s: %s%%" % (a, _num(100 * s["possession_a"], 0)))
    lines.append("verdetto: " + s["verdict_text"].replace("A ", a + " ").replace("B ", b + " "))
    return "\n".join(lines)


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1 or not os.path.isdir(args[0]):
        sys.exit("usage: stats.py logs/match_<date> | logs/series_<date>")
    folder = args[0]
    series_file = os.path.join(folder, "series.json")
    if os.path.isfile(series_file):
        with open(series_file, encoding="utf-8") as f:
            series = files.load_json(f)
        played = [as_a(folder_stats(os.path.join(folder, m["folder"])), m["a_team"]) for m in series["matches"]
                  if os.path.isdir(os.path.join(folder, m["folder"]))
                  and m.get("state", "finished") == "finished"]  # as series.run_series counts them
        print(series_text(series_stats(played), series.get("a", "A"), series.get("b", "B")))
    else:
        s = folder_stats(folder)
        print("gol: gialli %d, blu %d" % (s["goals"]["yellow"], s["goals"]["blue"]))
        print("falli: gialli %d, blu %d" % (s["fouls"]["yellow"], s["fouls"]["blue"]))
        if s["possession"]:
            print("possesso: gialli %s%%, blu %s%%" % (_num(100 * s["possession"]["yellow"], 0),
                                                       _num(100 * s["possession"]["blue"], 0)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
