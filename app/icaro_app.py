#!/usr/bin/env python3
"""I.C.A.RO Sim, the app of the simulator (docs/ROADMAP.md fase 10).

  python3 app/icaro_app.py               # opens the app in a window of its own (or double click "ICARO Sim")
  python3 app/icaro_app.py --browser     # opens it in a tab of the default browser instead
  python3 app/icaro_app.py --no-browser  # only prints the address
  python3 app/icaro_app.py --selftest    # plays a short match through the app API and checks it (make test)

A small web server on 127.0.0.1 with the page in app/ui/: matches, sketches, robot
configurations, telemetry charts and calibration, without a terminal. Webots shows the 3D.
Whatever runs a program (build, match, trial, rules check) is a job: one at a time, the page
polls it. Only this computer can reach the server, and only with the token of the address the
app opened (a cookie for the files, a header for the API), so other web pages cannot use it.
Python 3 standard library only.
"""

import argparse
import array
import bisect
import collections
import csv
import json
import math
import mimetypes
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

APP_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(APP_DIR)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(1, os.path.join(ROOT, "controllers", "referee"))  # rcj_rules: pure Python

import app_window  # noqa: E402  (app/: the window of the app, fase 27b)
import boards  # noqa: E402
import compare_runs  # noqa: E402
import components  # noqa: E402
import design  # noqa: E402
import drill_app  # noqa: E402  (app/: the Palestra, fase 40)
import tune_app  # noqa: E402  (app/: the autotuning, fase 42)
import flash  # noqa: E402
import files  # noqa: E402
import flash_app  # noqa: E402  (app/: the test field and the flash of the virtual Teensy)
import fusion_import  # noqa: E402
import match  # noqa: E402
import omni_app  # noqa: E402  (app/: the omni camera routes)
import rcj_rules  # noqa: E402  (the field the 2D view draws, as the referee sees it)
import parts  # noqa: E402
import robots  # noqa: E402
import run_trial  # noqa: E402
import series  # noqa: E402
import sketches  # noqa: E402
import stats  # noqa: E402
import webview  # noqa: E402  (app/: Webots' web client for the 3D view, fase 27a)
from sketches import NAME, UserError  # noqa: E402

UI_DIR = os.path.join(APP_DIR, "ui")
LOGS = os.path.join(ROOT, "logs")
WORLDS = os.path.join(ROOT, "worlds")
FIELD_TEXTURE = os.path.join(ROOT, "protos", "textures", "rcj_field.png")  # lines of the 2D view
PORT = 8642
WEBOTS_VERSION = "R2027a"
WEBOTS_DOWNLOAD = "https://github.com/cyberbotics/webots/releases/tag/R2027a"
DEMOS = [
    {"id": "partita", "title": "Partita 2 contro 2", "world": "match_2v2.wbt"},
    {"id": "attaccante", "title": "Attaccante da solo", "world": "striker_demo.wbt"},
    {"id": "guida", "title": "Guida omni", "world": "drive_demo.wbt"},
    {"id": "campo", "title": "Solo il campo", "world": "field.wbt"},
    {"id": "taratura", "title": "Prove di taratura", "world": "prova_taratura.wbt"},
]
SOLO_WORLD = os.path.join(WORLDS, "striker_demo.wbt")
RULES_WORLD = os.path.join(WORLDS, "test_rules_robot.wbt")
RULES_ROBOTS = ("ROBOT4", "ROBOT3")
TRIAL_SKETCH = "prova_taratura"
MATCH_ID = re.compile(r"^match_\d{8}_\d{6}(_\d+)?$")
SERIES_ID = re.compile(r"^series_\d{8}_\d{6}(_\d+)?$")
SERIES_MATCHES = (2, 200)    # matches in a series from the app
SERIES_PARALLEL = (1, 8)     # matches at the same time
COMPILER_LINE = re.compile(r"^(.+?):(\d+):(?:(\d+):)? (fatal error|error|warning): (.*)$")
UPLOAD_NAME = re.compile(r"[^A-Za-z0-9._-]")
MAX_JSON = 1 << 20
MAX_UPLOAD = 64 << 20
FUSION_SCRIPT = os.path.join("tools", "fusion", "ICARO Sim Export")  # the script that runs inside Fusion
MAX_LINES = 4000
MIME = {".w3d": "text/plain; charset=utf-8", ".js": "text/javascript; charset=utf-8",
        ".css": "text/css; charset=utf-8", ".html": "text/html; charset=utf-8", ".csv": "text/csv; charset=utf-8",
        ".json": "application/json", ".jsonl": "text/plain; charset=utf-8", ".svg": "image/svg+xml",
        ".wasm": "application/wasm", ".data": "application/octet-stream"}
# Where the 3D view of a match or of the test field is (fase 27a): inside the app (Webots
# streams it, no Webots window) or in the window of Webots, as before.
VIEW3D = ("app", "window")


# ---- Helpers (tested in tests/unit/test_app.py) --------------------------------------------

def clean(obj):
    """`obj` ready for strict JSON: NaN and infinities become None."""
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, dict):
        return {k: clean(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [clean(v) for v in obj]
    return obj


def make_command(args, windows=os.name == "nt"):
    """make with `args`: on Windows through make.cmd (it finds the make and g++ of Webots).
    Runs in the project folder: make.cmd is found there, also when the path has spaces."""
    return (["cmd", "/c", "make.cmd"] if windows else ["make"]) + list(args)


def compiler_errors(lines, controller):
    """[{file, line, col, kind, message}] of the g++ errors and warnings in `lines`, with the
    file relative to the project (g++ runs in controllers/<controller>/)."""
    found = []
    for text in lines:
        m = COMPILER_LINE.match(text.strip())
        if not m:
            continue
        path, line, col, kind, message = m.groups()
        full = os.path.normpath(os.path.join(ROOT, "controllers", controller, path))
        rel = os.path.relpath(full, ROOT) if full.startswith(ROOT + os.sep) else path
        found.append({"file": rel.replace(os.sep, "/"), "line": int(line), "col": int(col or 0),
                      "kind": "warning" if kind == "warning" else "error", "message": message})
    return found


def webots_version(webots_path):
    """Version written in the resources of the Webots install that `webots_path` starts (Linux,
    macOS and Windows layouts), or None."""
    if not webots_path:
        return None
    exe = os.path.realpath(webots_path)
    here = os.path.dirname(exe)
    for home in (here, os.path.dirname(here), os.path.dirname(os.path.dirname(os.path.dirname(here)))):
        try:
            with open(os.path.join(home, "resources", "version.txt"), encoding="utf-8") as f:
                return f.read().strip() or None
        except OSError:
            continue
    return None


def compiler_status(webots_path, platform=sys.platform, which=shutil.which, run=subprocess.run):
    """{ok, hint}: can sketches be built here? On Windows make and g++ come with Webots."""
    if platform.startswith("win"):
        if not webots_path:
            return {"ok": False, "hint": "Il compilatore è dentro Webots: installa prima Webots %s." % WEBOTS_VERSION}
        home = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(webots_path)))))
        ok = os.path.isfile(os.path.join(home, "msys64", "usr", "bin", "make.exe"))
        return {"ok": ok, "hint": "" if ok else "Nella cartella di Webots manca make.exe: reinstalla Webots."}
    if platform == "darwin":
        try:
            tools = run(["xcode-select", "-p"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
        except OSError:
            tools = False
        ok = tools and bool(which("make"))
        # The Command Line Tools cannot be shipped in the package: the app offers to install them.
        return {"ok": ok, "hint": "" if ok else "Mancano i Command Line Tools di Apple (xcode-select --install)",
                "install": not tools}
    ok = bool(which("make")) and bool(which("g++") or which("c++"))
    return {"ok": ok, "hint": "" if ok else "Installa make e g++ (ad esempio: sudo apt install build-essential)."}


def safe_log_path(rel, logs=LOGS):
    """Absolute path of `rel` inside logs/; UserError if it points elsewhere."""
    if not isinstance(rel, str) or not rel or "\0" in rel:
        raise UserError("file non valido")
    base = os.path.realpath(logs)
    path = os.path.realpath(os.path.join(base, rel.replace("/", os.sep)))
    if not path.startswith(base + os.sep):
        raise UserError("il file deve stare nella cartella logs/")
    return path


def rel_log(path, logs=LOGS):
    return os.path.relpath(path, logs).replace(os.sep, "/")


def upload_name(name):
    """Safe file name for an uploaded CSV (basename, plain characters, .csv or .txt)."""
    base = UPLOAD_NAME.sub("_", os.path.basename(str(name or "").replace("\\", "/")))
    base = base.lstrip(".") or "file.csv"
    if not base.lower().endswith((".csv", ".txt")):
        base += ".csv"
    return base[-80:]


def csv_files(logs=LOGS):
    """[{file, size, mtime, label, kind}] of the CSVs in logs/, newest first. kind: telemetry,
    trial (calibration trials) or other."""
    found = []
    for folder, dirs, names in os.walk(logs):
        dirs[:] = [d for d in dirs if d != "textures"]
        for name in names:
            if not name.lower().endswith((".csv", ".txt")) or name == "poses.csv":  # poses: scripts/stats.py
                continue
            path = os.path.join(folder, name)
            rel = rel_log(path, logs)
            parent = rel.split("/")[0] if "/" in rel else ""
            kind = "telemetry" if name.startswith("telemetry_") else ("trial" if name.startswith("prova") else "other")
            if parent.startswith("match_"):
                label = "Partita %s · %s" % (stamp_text(parent[6:]), name[10:-4].replace("_", " "))
            elif parent == "uploads":
                label = "Caricato · %s" % name
            else:
                label = name
            st = os.stat(path)
            found.append({"file": rel, "size": st.st_size, "mtime": st.st_mtime, "label": label, "kind": kind})
    return sorted(found, key=lambda f: -f["mtime"])


def stamp_text(stamp):
    """"20261104_165151" -> "04/11/2026 16:51"."""
    m = re.match(r"^(\d{4})(\d\d)(\d\d)_(\d\d)(\d\d)", stamp)
    return "%s/%s/%s %s:%s" % (m.group(3), m.group(2), m.group(1), m.group(4), m.group(5)) if m else stamp


def split_csv_line(line):
    line = line.strip()
    if line.startswith("CSV,"):  # raw serial capture of sketches/prova_taratura
        line = line[4:]
    return line.split(",") if line else []


def _is_number(text):
    try:
        float(text)
        return True
    except ValueError:
        return False


def csv_header(path):
    """Column names of a CSV: the first line that is not all numbers (a serial capture may have
    other prints before it)."""
    with open(path, encoding="utf-8", errors="replace") as f:
        for i, line in enumerate(f):
            cells = split_csv_line(line)
            if len(cells) > 1 and not all(_is_number(c) for c in cells):
                return cells
            if i > 1000:
                break
    raise UserError("nessuna intestazione CSV trovata")


def time_column(header):
    """(name, scale to seconds) of the time column: t (s), t_ms (ms) or the first one."""
    if "t" in header:
        return "t", 1.0
    if "t_ms" in header:
        return "t_ms", 0.001
    return header[0], 1.0


def same_token(given, token):
    """`given` is the app's key (bytes compared: compare_digest refuses non-ASCII text)."""
    return secrets.compare_digest(str(given).encode("utf-8", "replace"), token.encode("utf-8"))


class ColumnCache:
    """Columns of CSV files as arrays of doubles, read only when asked and kept for the next
    request (a 10 minute match writes about 60 MB per robot)."""

    def __init__(self, limit=64):
        self.limit, self.data, self.lock = limit, collections.OrderedDict(), threading.Lock()

    def get(self, path, names):
        """(time in s, {name: array}) of `names` in file `path`."""
        st = os.stat(path)
        key = (path, st.st_mtime, st.st_size)
        header = csv_header(path)
        tname, scale = time_column(header)
        wanted = [n for n in names if n in header]
        if len(wanted) != len(names):
            raise UserError("colonne sconosciute: %s" % ", ".join(n for n in names if n not in header))
        found = {}
        with self.lock:
            for n in [tname] + wanted:
                if (key, n) in self.data:
                    self.data.move_to_end((key, n))
                    found[n] = self.data[(key, n)]
        missing = [n for n in [tname] + wanted if n not in found]
        if missing:
            # The arrays just read, not the cache: reading may evict the columns of this
            # same request when it asks for more than the cache keeps.
            found.update(self._read(path, key, header, missing))
        t = found[tname]
        cols = {n: found[n] for n in wanted}
        if scale != 1.0:
            t = array.array("d", (v * scale for v in t))
        return t, cols

    def _read(self, path, key, header, names):
        index = [header.index(n) for n in names]
        out = [array.array("d") for _ in names]
        seen_header = False
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                cells = split_csv_line(line)
                if not seen_header:
                    seen_header = cells == header
                    continue
                if len(cells) != len(header):
                    continue
                for a, i in zip(out, index):
                    try:
                        a.append(float(cells[i]))
                    except ValueError:
                        a.append(float("nan"))
        with self.lock:
            for n, a in zip(names, out):
                self.data[(key, n)] = a
            while len(self.data) > self.limit:
                self.data.popitem(last=False)
        return dict(zip(names, out))


def downsample(t, columns, t0=None, t1=None, points=1500):
    """At most `points` buckets of the samples with t0 <= t <= t1: {t: bucket start times,
    min: {name: [...]}, max: {name: [...]}}. Min and max of each bucket keep the peaks that
    plain skipping would lose; NaN samples are ignored (None if a bucket has only NaN)."""
    i0 = 0 if t0 is None else bisect.bisect_left(t, t0)
    i1 = len(t) if t1 is None else bisect.bisect_right(t, t1)
    n = max(i1 - i0, 0)
    points = max(int(points), 2)
    step = max(1, math.ceil(n / points))
    starts = list(range(i0, i1, step))
    out = {"t": [t[i] for i in starts], "min": {}, "max": {}, "rows": n}
    for name, values in columns.items():
        lo, hi = [], []
        for s in starts:
            chunk = [v for v in values[s:min(s + step, i1)] if v == v]
            lo.append(min(chunk) if chunk else None)
            hi.append(max(chunk) if chunk else None)
        out["min"][name], out["max"][name] = lo, hi
    return out


def thin(values, points):
    """Every k-th value so that at most about `points` are left (charts of short runs)."""
    step = max(1, math.ceil(len(values) / max(points, 1)))
    return values[::step]


def package_info(root=ROOT):
    """pacchetto.json of the single package (scripts/package.py), or None in a repository."""
    try:
        with open(os.path.join(root, "pacchetto.json"), encoding="utf-8") as f:
            info = files.load_json(f)
    except (OSError, ValueError):
        return None
    return info if isinstance(info, dict) else None


def install_command_line_tools(platform=sys.platform, popen=subprocess.Popen):
    """macOS: opens Apple's window that installs the Command Line Tools (xcode-select --install)."""
    if platform != "darwin":
        raise UserError("i Command Line Tools servono solo su macOS")
    popen(["xcode-select", "--install"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def open_folder(path, platform=sys.platform, popen=subprocess.Popen):
    """Shows `path` in Finder, Explorer or the Linux file manager."""
    if platform.startswith("win"):
        os.startfile(path)  # noqa: only on Windows
    else:
        try:
            popen(["open" if platform == "darwin" else "xdg-open", path],
                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            raise UserError("non riesco ad aprire la cartella da qui: è %s" % path)


def view3d_of(body):
    """Where the request wants the 3D view (VIEW3D; default inside the app)."""
    view3d = body.get("view3d") or VIEW3D[0]
    if view3d not in VIEW3D:
        raise UserError("vista 3D sconosciuta: %s" % view3d)
    return view3d


def int_in(value, bounds, what):
    """`value` as an int within bounds (low, high); UserError otherwise."""
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise UserError("%s: numero non valido" % what)
    if not bounds[0] <= number <= bounds[1]:
        raise UserError("%s: da %d a %d" % (what, bounds[0], bounds[1]))
    return number


def series_view(folder, now=None):
    """series.json of a series folder with its "id" (None before it is written), and "eta_s",
    the seconds left to a running series (series.eta, less the time since the file changed)."""
    data = series.read_series(folder)
    if data is not None:
        data["id"] = os.path.basename(folder)
        left = series.eta(data)
        if left is not None:
            try:
                left -= (time.time() if now is None else now) - os.path.getmtime(os.path.join(folder, "series.json"))
            except OSError:
                pass
            left = max(0.0, left)
        data["eta_s"] = left
    return data


def series_row(data):
    """A series in the list of the Partita tab: its settings and summary, not its matches."""
    row = {k: v for k, v in data.items() if k != "matches"}
    row["played"] = len(data.get("matches") or [])
    return row


def live_state(events):
    """What the page shows while a match runs: score, half, simulated time, shown events."""
    state = {"score": {"yellow": 0, "blue": 0}, "half": 1, "t": 0.0, "events": [], "ended": False}
    for e in events:
        state["t"] = e.get("t", state["t"])
        state["half"] = e.get("half", state["half"])
        if isinstance(e.get("score"), dict):
            state["score"] = e["score"]
        if e.get("event") in match.SHOWN_EVENTS:
            state["events"].append(e)
        if e.get("event") == "match_end":
            state["ended"] = True
    return state


def poses_view(path):
    """poses.csv of a match for the 2D replay (docs/ROADMAP.md fase 19), column by column:
    {"t", "half", "phase", "ball": [xs, ys], "robots": {name: {"x", "y", "yaw", "out"}}};
    a half-written last row is skipped. None without the file."""
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8", newline="") as f:
        reader = csv.reader(f)
        header = next(reader, None) or []
        names = [h[:-2] for h in header[5::4]]
        view = {"t": [], "half": [], "phase": [], "ball": [[], []],
                "robots": {n: {"x": [], "y": [], "yaw": [], "out": []} for n in names}}
        for row in reader:
            if len(row) != len(header):
                continue
            try:
                numbers = [float(row[0]), int(float(row[1])), float(row[3]), float(row[4])]
                poses = [(float(row[i]), float(row[i + 1]), float(row[i + 2]), row[i + 3] == "out")
                         for i in range(5, len(row), 4)]
            except ValueError:
                continue
            view["t"].append(numbers[0])
            view["half"].append(numbers[1])
            view["phase"].append(row[2])
            view["ball"][0].append(numbers[2])
            view["ball"][1].append(numbers[3])
            for name, (x, y, yaw, out) in zip(names, poses):
                r = view["robots"][name]
                r["x"].append(x)
                r["y"].append(y)
                r["yaw"].append(yaw)
                r["out"].append(1 if out else 0)
    return view


# The messages of test_rules_robot (English, as the code) in Italian for the team.
RULES_TEXTS = [
    (r"diameter ([\d.]+) m, rules <= ([\d.]+) m", lambda m: "diametro %s m: il regolamento vuole al massimo %s m" % m.groups()),
    (r"height ([\d.]+) m, rules <= ([\d.]+) m", lambda m: "altezza %s m: il regolamento vuole al massimo %s m" % m.groups()),
    (r"mass ([\d.]+) kg, rules <= ([\d.]+) kg", lambda m: "massa %s kg: il regolamento vuole al massimo %s kg" % m.groups()),
    (r"capture zone ([\d.]+) mm .*rules <= ([\d.]+) mm",
     lambda m: "la palla entra di %s mm nella sagoma del robot: il regolamento ammette al massimo %s mm" % m.groups()),
    (r"every Physics node needs an explicit mass", lambda m: "ogni parte con fisica deve avere una massa (Physics senza density)"),
    (r"no kicker plate", lambda m: "manca il piatto del kicker: zona di cattura non misurata"),
    (r"Physics masses add up to ([\d.]+) kg, field mass ([\d.]+) kg",
     lambda m: "le masse delle parti fanno %s kg, ma il campo mass dice %s kg" % m.groups()),
    (r"body colour hue (\d+) deg is orange, yellow or blue",
     lambda m: "il colore del corpo (tinta %s°) è arancione, giallo o blu: il regolamento lo vieta" % m.groups()),
    (r"LED (\d+) is red or orange", lambda m: "il LED %s è rosso o arancione: la camera di un avversario può scambiarlo per "
     "la palla, il regolamento chiede di coprirlo" % m.groups()),
    (r"no bounding objects found", lambda m: "il robot non ha forme di collisione"),
]


def rules_text(text):
    """`text` (after "FAIL <robot>: ") in Italian, or as it is if unknown."""
    for pattern, italian in RULES_TEXTS:
        m = re.search(pattern, text)
        if m:
            return italian(m)
    return text


def rules_result(lines, robot=RULES_ROBOTS[0]):
    """{ok, diameter, height, mass, capture, problems, warnings} from the output of
    test_rules_robot (capture: how deep the ball enters the convex hull, m)."""
    out = {"ok": False, "diameter": None, "height": None, "mass": None, "capture": None, "problems": [],
           "warnings": []}
    measured = re.compile(r"^INFO %s: .*diameter ([\d.]+) m, height ([\d.]+) m, mass ([\d.]+) kg"
                          r"(?:, capture zone (-?[\d.]+) m)?" % robot)
    for line in lines:
        m = measured.match(line)
        if m:
            out["diameter"], out["height"], out["mass"] = (float(x) for x in m.groups()[:3])
            out["capture"] = float(m.group(4)) if m.group(4) else None
        elif line.startswith("FAIL %s:" % robot):
            out["problems"].append(rules_text(line[5:]))
        elif line.startswith("WARN %s:" % robot):
            out["warnings"].append(rules_text(line[5:]))
        elif line.startswith("PASS test_rules_robot"):
            out["ok"] = True
    out["ok"] = out["ok"] and not out["problems"] and out["mass"] is not None
    return out


# ---- Jobs ---------------------------------------------------------------------------------

class Job:
    def __init__(self, number, kind, title):
        self.id, self.kind, self.title = number, kind, title
        self.state, self.error, self.result = "running", None, None
        self.lines, self.dropped = [], 0
        self.proc, self.procs, self.stopping = None, [], False  # procs: all (a series plays several at once)
        self.events_path = None  # referee log of the match, for the live score
        self.series_folder = None  # folder of a series, for its progress
        self.drill = None  # tries of a situation so far (drill_app.py)
        self.tune = None  # a search so far (tune_app.py)
        self.stream = None  # port of the 3D view streamed by Webots (fase 27a)
        self.started = time.time()
        self.lock = threading.Lock()

    def log(self, text):
        with self.lock:
            self.lines.extend(str(text).splitlines() or [""])
            extra = len(self.lines) - MAX_LINES
            if extra > 0:
                del self.lines[:extra]
                self.dropped += extra

    def all_lines(self):
        with self.lock:
            return list(self.lines)

    def attach(self, proc):
        with self.lock:
            self.proc = proc
            self.procs = [p for p in self.procs if p.poll() is None] + [proc]
        if self.stopping:
            run_trial.stop(proc)

    def stop(self, wait=False):
        """Stops the job's programs; with `wait` (the app is closing) before returning, or the
        interpreter could end before Webots is told to (it runs in a session of its own)."""
        self.stopping = True
        with self.lock:
            procs = list(self.procs)
        threads = [threading.Thread(target=run_trial.stop, args=(proc,), daemon=True)
                   for proc in procs if proc.poll() is None]
        for t in threads:
            t.start()
        if wait:
            for t in threads:
                t.join(timeout=15)

    def snapshot(self, since=0):
        with self.lock:
            start = max(int(since) - self.dropped, 0)
            snap = {"id": self.id, "kind": self.kind, "title": self.title, "state": self.state,
                    "error": self.error, "result": self.result, "lines": self.lines[start:],
                    "next": self.dropped + len(self.lines), "elapsed": round(time.time() - self.started, 1)}
        if self.events_path:
            snap["live"] = live_state(match.read_events(self.events_path))
        if self.series_folder:
            snap["series"] = series_view(self.series_folder)
        if self.drill:
            snap["drill"] = self.drill
        if self.tune:
            snap["tune"] = self.tune
        if self.stream:
            snap["stream"] = self.stream
        return snap


class Jobs:
    def __init__(self):
        self.lock, self.current, self.count = threading.Lock(), None, 0

    def start(self, kind, title, work, wait=False):
        """Runs work(job) in a thread; UserError if another job is running."""
        with self.lock:
            if self.current is not None and self.current.state == "running":
                raise UserError("aspetta: è in corso «%s»" % self.current.title)
            self.count += 1
            job = self.current = Job(self.count, kind, title)

        def run():
            try:
                job.result = clean(work(job))
                job.state = "stopped" if job.stopping else "done"
            except UserError as e:
                job.error = "fermato" if job.stopping else str(e)
                job.state = "stopped" if job.stopping else "failed"
            except Exception as e:  # shown on the page: the app must keep running
                job.log(traceback.format_exc())
                text = files.problem(e) if isinstance(e, OSError) else None
                job.error, job.state = text or "errore interno: %s" % e, "failed"

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        if wait:
            thread.join()
        return job


# ---- The app ------------------------------------------------------------------------------

class App(omni_app.OmniMixin, flash_app.FieldMixin, drill_app.DrillMixin, tune_app.TuneMixin):
    def __init__(self, root=ROOT, robots_folder=None, webots=None, windows=os.name == "nt"):
        self.root, self.windows = root, windows
        self.robots_folder = robots_folder or os.path.join(root, "robots")
        self.webots_override = webots
        self.token = secrets.token_urlsafe(24)
        self.jobs, self.cache = Jobs(), ColumnCache()
        self.build_errors = {}  # controller -> errors of its last failed build
        self._boards = None  # board_choices(), read once from boards.h
        self.fields = robots.proto_fields()
        self.server = None
        self._webview = None  # webview.Client, made at the first file of the 3D view

    # -- state
    def webots(self):
        return match.find_webots(self.webots_override)

    def logs(self):
        return os.path.join(self.root, "logs")

    def log_path(self, rel):
        """Absolute path of `rel` inside logs/ (UserError if it points elsewhere)."""
        return safe_log_path(rel, self.logs())

    def open_folder(self, path):
        open_folder(path)

    def require_webots(self):
        path = self.webots()
        if not path:
            raise UserError("Webots non trovato: installa Webots %s" % WEBOTS_VERSION)
        return path

    @property
    def webview(self):
        if self._webview is None:
            webots = self.webots()
            self._webview = webview.Client(flash.webots_home(webots) if webots else None)
        return self._webview

    def webview_file(self, rel):
        """A file of the web client of Webots under /wwi/ (fase 27a): (status, bytes)."""
        try:
            return 200, self.webview.get(rel)
        except webview.NotFound:
            return 404, b"not found"
        except OSError as e:
            return 502, str(e).encode("utf-8")

    def sketch_libraries(self, name):
        """The Arduino libraries sketch `name` includes (librerie/ and ICARO_LIBRERIE)."""
        try:
            return sketches.sketch_libraries(name, self.root)
        except (OSError, UserError):
            return []

    def sketch_state(self, name, libraries=None):
        """"pronto", "da compilare" (a file of the sketch, of its controller or of one of its
        libraries is newer than the program) or "errori"."""
        if name in self.build_errors:
            return "errori"
        exe = os.path.join(self.root, "controllers", name, name + (".exe" if self.windows else ""))
        if not os.path.isfile(exe):
            return "da compilare"
        folders = [os.path.join(self.root, "controllers", name)] + sketches.project_include_dirs(name, self.root)
        files = sketches.project_sources(name, self.root)
        if sketches.is_platformio(name, self.root):
            files.append(os.path.join(self.root, "sketches", name, sketches.PLATFORMIO_INI))
        for lib in self.sketch_libraries(name) if libraries is None else libraries:
            folders += lib.includes
            files += lib.sources
        for folder in folders:
            # Subfolders too: a PlatformIO project keeps headers in src/<module>/ and include/<module>/.
            for top, dirs, names in os.walk(folder):
                dirs[:] = [d for d in dirs if d not in sketches.SKIP_DIRS and not d.startswith(".")]
                files += [os.path.join(top, n) for n in names
                          if n.endswith((".ino", ".h", ".hpp", ".cpp", ".c", "Makefile"))]
        newest = max([os.path.getmtime(p) for p in files if os.path.isfile(p)] or [0.0])
        return "da compilare" if newest > os.path.getmtime(exe) else "pronto"

    def sketch_info(self, name):
        libraries = self.sketch_libraries(name)
        try:
            board = sketches.sketch_board(name, self.root) or boards.GENERIC
        except UserError:  # a platformio.ini that does not parse: the build says why
            board = boards.GENERIC
        return {"name": name, "state": self.sketch_state(name, libraries),
                "path": sketches.sketch_path(name, self.root),
                "platformio": sketches.is_platformio(name, self.root),
                "board": board,
                "libraries": [lib.name for lib in libraries]}

    def status(self, query=None, body=None):
        webots = self.webots()
        job = self.jobs.current
        return {
            "webots": webots, "webots_version": webots_version(webots), "webots_wanted": WEBOTS_VERSION,
            "webots_download": WEBOTS_DOWNLOAD, "compiler": compiler_status(webots),
            "python": sys.version.split()[0], "root": self.root, "package": package_info(self.root),
            "sketches": [self.sketch_info(n) for n in sketches.list_sketches(self.root)],
            "boards": self.board_choices(),
            "templates": sketches.template_names(self.root),
            "robots": robots.list_configs(self.robots_folder),
            "demos": DEMOS,
            "matches": match.list_matches(self.root, limit=30),
            "series": [series_row(s) for s in series.list_series(self.root, limit=20)],
            "omni": self.omni_status(),
            "field": rcj_rules.field_geometry(),
            "referee": rcj_rules.describe_settings(),
            "campo": {"acceso": self.field is not None and self.field.running},
            "job": job.snapshot(since=10 ** 9) if job else None,
        }

    # -- building
    def run_process(self, job, cmd):
        """Runs `cmd` in the project folder with its output in the job; returns the exit status."""
        proc = subprocess.Popen(cmd, cwd=self.root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                start_new_session=True)
        job.attach(proc)
        with proc.stdout:
            for raw in proc.stdout:
                job.log(raw.decode("utf-8", "replace").rstrip())
        return proc.wait()

    def build(self, job, controllers=None):
        """Builds the controllers named (all if None); UserError with the compiler errors if one fails."""
        for name in controllers or [None]:
            if name is not None and not os.path.isfile(os.path.join(self.root, "controllers", name, "Makefile")):
                raise UserError("nessun controller per '%s'" % name)
            args = ["--no-print-directory", "build"] + (["CONTROLLERS=controllers/%s/" % name] if name else [])
            job.log("== compilo %s" % (name or "tutti i controller"))
            first = len(job.all_lines())
            status = self.run_process(job, make_command(args, self.windows))
            if job.stopping:
                raise UserError("fermato")
            if status != 0:
                lines = job.all_lines()[first:]
                errors = compiler_errors(lines, name or "")
                self.build_errors[name or "*"] = errors
                job.result = {"errors": errors}
                raise UserError("la compilazione di %s non è riuscita: guarda gli errori" % (name or "tutto"))
            self.build_errors.pop(name or "*", None)
            if name is None:
                self.build_errors.clear()

    def check_sketch(self, name):
        if name not in sketches.list_sketches(self.root):
            raise UserError("sketch sconosciuto: %r" % (name,))
        return name

    # -- actions (one method per API call; `body` is the JSON of the request)
    def build_job(self, query, body):
        names = body.get("sketches")
        if names is not None:
            if not isinstance(names, list):
                raise UserError("sketches: serve una lista di nomi")
            names = [self.check_sketch(n) for n in names]
        title = "Compila " + (", ".join(names) if names else "tutto")
        return self.jobs.start("build", title, lambda job: (self.build(job, names), {"built": names or "tutto"})[1])

    def team_settings(self, body, loaded=True):
        """Sketches, robot configuration names and camera scripts of the two teams of a request,
        as pairs (robot 1, robot 2). A team's sketch FROM_FIELD (only if `loaded`): it plays
        with the programs loaded on its robots, match.EXTERN. Robot 2 of a team ("yellow2",
        "yellow2_robot", "yellow2_camera"): as robot 1 when the key is missing; a null camera
        is no camera."""
        sketches, names, cameras = {}, {}, {}
        for team in match.TEAMS:
            first = body.get(team)
            if first == flash_app.FROM_FIELD:
                if not loaded:
                    raise UserError("una serie gioca più partite insieme: non può usare i programmi caricati sui "
                                    "robot, scegli uno sketch")
                pair = (match.EXTERN, match.EXTERN)
            else:
                second = body.get(team + "2") or first
                if second == flash_app.FROM_FIELD:
                    raise UserError("i programmi caricati sui robot valgono per tutta la squadra: sceglili "
                                    "per il robot 1")
                pair = (self.check_sketch(first), self.check_sketch(second))
            sketches[team] = pair
            name = body.get(team + "_robot") or robots.STANDARD
            names[team] = (name, body.get(team + "2_robot") or name)
            script = self.check_camera_script(body[team + "_camera"]) if body.get(team + "_camera") else None
            if team + "2_camera" in body:
                second = body[team + "2_camera"]
                cameras[team] = (script, self.check_camera_script(second) if second else None)
            else:
                cameras[team] = (script, script)
        return sketches, names, cameras

    def half_of(self, body, default=120):
        try:
            half = float(body.get("half", default))
        except (TypeError, ValueError):
            raise UserError("durata non valida")
        if not 5 <= half <= 1200:
            raise UserError("la durata di un tempo va da 5 secondi a 20 minuti")
        return half

    @staticmethod
    def rules_of(body):
        """The referee settings of a match or series ("rules": {"preset": ..., setting: value}),
        checked; None for the official rules."""
        rules = body.get("rules")
        if not rules:
            return None
        if not isinstance(rules, dict):
            raise UserError("regole dell'arbitro non valide")
        try:
            rcj_rules.resolve(rules)
        except ValueError as e:
            raise UserError(str(e))
        return rules

    def match_job(self, query, body):
        """A match. A team's sketch FROM_FIELD: it plays with the programs loaded on its robots
        (test field or Upload from an editor), which the app starts as on the test field.
        Robot 2 of a team: see team_settings()."""
        sketches, names, cameras = self.team_settings(body)
        loaded = [team for team in match.TEAMS if sketches[team][0] == match.EXTERN]
        programs, labels = self.team_programs(loaded)
        configs = {team: tuple(robots.load_config(n, self.fields, self.robots_folder) for n in pair)
                   for team, pair in names.items()}
        half = self.half_of(body)
        rules = self.rules_of(body)
        fast, record, telemetry = (bool(body.get(k)) for k in ("fast", "record", "telemetry"))
        stream = view3d_of(body) == "app" and not fast  # fase 27a: the 3D view inside the app
        field_only = bool(body.get("field_only")) and not fast and not stream  # fase 19: Webots full screen
        view = body.get("view") or "tribuna"  # fase 22: shot of the 3D view
        if view not in match.VIEWS:
            raise UserError("inquadratura sconosciuta: %s" % view)
        hall = omni_app.hall_options(body, self.light_choices())
        webots = self.require_webots()

        shown = {team: labels.get(team) or match.team_text(sketches[team]) for team in match.TEAMS}

        def work(job):
            # The empty Teensy: the robot of a team with one program only, or after a crash.
            needed = ({s for pair in sketches.values() for s in pair if s != match.EXTERN}
                      | ({flash_app.EMPTY} if loaded else set()))
            self.build(job, sorted(needed))
            stamp = match.reserve_stamp(self.root)
            job.events_path = os.path.join(match.match_folder(stamp, self.root), "events.jsonl")
            job.log("== partita: gialli %s, blu %s" % (shown["yellow"], shown["blue"]))
            for team, scripts in cameras.items():
                if any(scripts):
                    job.log("== camera omni dei %s: script %s" % ({"yellow": "gialli", "blue": "blu"}[team],
                                                                  match.team_text(scripts)))
            extern = self.start_match_robots(programs, flash.webots_home(webots), job) if loaded else None
            on_start, log = job.attach, job.log
            if extern is not None:
                on_start = lambda proc: (extern.attach(proc), job.attach(proc))  # noqa: E731
                log = lambda line: (extern.feed(line), job.log(line))  # noqa: E731

            def on_line(line):
                job.stream = job.stream or match.stream_port(line)
                log(line)

            try:
                info = match.play(sketches["yellow"], sketches["blue"], half, fast, record, telemetry, configs, names,
                                  webots,
                                  on_start=on_start, on_line=on_line, root=self.root, stamp=stamp,
                                  cameras=cameras, hall=hall, labels=labels, field_only=field_only,
                                  view=view, stream=stream, rules=rules)
            finally:
                if extern is not None:
                    extern.stop()
            info["events"] = live_state(match.read_events(job.events_path))["events"]
            return info

        return self.jobs.start("match", "Partita %s contro %s" % (shown["yellow"], shown["blue"]), work)

    def series_job(self, query, body):
        """A series of fast matches (scripts/series.py) to compare two versions: A plays with
        the settings of the yellow team, B with those of the blue one (see team_settings());
        "matches", "parallel" (matches at the same time), "half". A is yellow in the odd
        matches and blue in the even ones."""
        sketches, names, cameras = self.team_settings(body, loaded=False)
        configs = {team: tuple(robots.load_config(n, self.fields, self.robots_folder) for n in pair)
                   for team, pair in names.items()}
        half = self.half_of(body, 60)
        rules = self.rules_of(body)
        n = int_in(body.get("matches", 10), SERIES_MATCHES, "partite della serie")
        parallel = int_in(body.get("parallel", 1), SERIES_PARALLEL, "partite insieme")
        webots = self.require_webots()
        a, b = match.team_text(sketches["yellow"]), match.team_text(sketches["blue"])

        def work(job):
            self.build(job, sorted({s for pair in sketches.values() for s in pair}))
            stamp = match.reserve_stamp(self.root, prefix="series_")
            job.series_folder = series.series_folder(stamp, self.root)
            job.log("== serie: A %s, B %s, %d partite da 2 x %g s, %d insieme" % (a, b, n, half, parallel))

            def done(data, row):
                score = row.get("score") or {}
                job.log("partita %d (seme %d, A %s): gialli %s - %s blu" % (
                    row["number"], row["seed"], "gialla" if row["a_team"] == "yellow" else "blu",
                    score.get("yellow", "-"), score.get("blue", "-")))

            data = series.run_series(sketches["yellow"], sketches["blue"], n, half, parallel,
                                     robots={"a": configs["yellow"], "b": configs["blue"]},
                                     robot_names={"a": names["yellow"], "b": names["blue"]}, webots=webots,
                                     root=self.root, stamp=stamp, on_start=job.attach, on_match=done,
                                     stopped=lambda: job.stopping, cameras={"a": cameras["yellow"], "b": cameras["blue"]},
                                     rules=rules)
            if data["summary"]:
                job.log(stats.series_text(data["summary"], "A (%s)" % a, "B (%s)" % b))
            return data

        return self.jobs.start("series", "Serie %s contro %s" % (a, b), work)

    def referee_command(self, query, body):
        """The human referee during a match (fase 18): {"do": "pause" | "resume" |
        "neutral_kickoff" | "damaged", "robot": "Y1"}. The command goes to control.json in the
        match folder; the referee reads it within CONTROL_PERIOD of simulated time."""
        job = self.jobs.current
        if job is None or job.kind != "match" or job.state != "running" or not job.events_path:
            raise UserError("nessuna partita in corso")
        try:
            return match.referee_command(os.path.dirname(job.events_path), body.get("do"), body.get("robot"))
        except ValueError as e:
            raise UserError("comando dell'arbitro non valido: %s" % e) from None

    def series_detail(self, query, body):
        sid = (query.get("id") or [""])[0]
        data = series_view(os.path.join(self.root, "logs", sid)) if SERIES_ID.match(sid) else None
        if data is None:
            raise UserError("serie sconosciuta")
        return data

    def match_detail(self, query, body):
        mid = (query.get("id") or [""])[0]
        if not MATCH_ID.match(mid):
            raise UserError("partita sconosciuta")
        folder = os.path.join(self.root, "logs", mid)
        info = match.read_info(folder)
        if info is None:
            raise UserError("partita sconosciuta")
        info["id"] = mid
        info["files"] = sorted(n for n in os.listdir(folder) if n != "info.json")
        info["live"] = live_state(match.read_events(os.path.join(folder, "events.jsonl")))
        return info

    def match_live(self, query, body):
        """The match being played seen from above (fase 19): live.json of its folder, which
        the referee rewrites ten times a second; None before it is there or without a match."""
        job = self.jobs.current
        if job is None or job.kind != "match" or not job.events_path:
            return {"live": None, "running": False}
        running = job.state == "running"
        return {"live": match.read_live(os.path.dirname(job.events_path)), "running": running,
                "job": job.id, "stream": job.stream if running else None}

    def match_poses(self, query, body):
        """A finished match for the 2D replay (fase 19): poses.csv by column, the shown events
        and the telemetry files of its folder (for the cursor shared with the Telemetria)."""
        mid = (query.get("id") or [""])[0]
        if not MATCH_ID.match(mid):
            raise UserError("partita sconosciuta")
        folder = os.path.join(self.root, "logs", mid)
        view = poses_view(os.path.join(folder, "poses.csv"))
        if view is None:
            raise UserError("questa partita non ha poses.csv (partite giocate prima della fase 17)")
        view["id"] = mid
        view["events"] = live_state(match.read_events(os.path.join(folder, "events.jsonl")))["events"]
        view["telemetry"] = sorted(n for n in os.listdir(folder) if n.startswith("telemetry_") and n.endswith(".csv"))
        return view

    def install_tools(self, query, body):
        """The button next to "Mancano i Command Line Tools" (macOS)."""
        install_command_line_tools()
        return {"message": "Si è aperta la finestra di Apple: installa i Command Line Tools, poi ricarica la pagina."}

    def stop_job(self, query, body):
        job = self.jobs.current
        if job is None or job.state != "running":
            raise UserError("nessun lavoro in corso")
        job.stop()
        return {"stopping": job.id}

    def job_state(self, query, body):
        job = self.jobs.current
        since = (query.get("since") or ["0"])[0]
        if not since.isdigit():
            raise UserError("since non valido: %s" % since)
        return job.snapshot(since) if job else None

    def open_world(self, path):
        """Opens a world in Webots with its window, not as a job (Webots stays open by itself)."""
        webots = self.require_webots()
        subprocess.Popen(match.webots_command(webots, path, fast=False), cwd=self.root,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        return {"opened": os.path.basename(path)}

    def open_demo(self, query, body):
        demo = next((d for d in DEMOS if d["id"] == body.get("id")), None)
        if demo is None:
            raise UserError("mondo sconosciuto")
        return self.open_world(os.path.join(self.root, "worlds", demo["world"]))

    def new_sketch(self, query, body):
        path = sketches.create_sketch(body.get("name"), body.get("template") or sketches.BASE, self.root)
        return {"name": body.get("name"), "path": path}

    def import_sketch(self, query, body):
        """Importa progetto PlatformIO: a copy of the robot's project (its folder on this
        computer) in sketches/, to play matches and series with it; `update`: over the sketch
        of that name, after a change in VS Code."""
        folder = body.get("folder")
        if not isinstance(folder, str) or not folder.strip():
            raise UserError("scrivi la cartella del progetto PlatformIO (quella con platformio.ini)")
        name = body.get("name")
        path = sketches.import_project(name, folder, self.root, replace=bool(body.get("update")))
        self.build_errors.pop(name, None)
        cameras = sorted(sketches.camera_script_names(name, os.path.abspath(os.path.expanduser(folder.strip()))))
        return {"name": name, "path": path, "cameras": cameras}

    def board_choices(self):
        """[{id, title}] of the boards a sketch can be built for: the generic core first."""
        if self._boards is None:
            self._boards = [{"id": boards.GENERIC, "title": "Generica (icaro_hal.h)"}] + [
                {"id": b["id"], "title": b["title"]} for b in boards.boards()]
        return self._boards

    def set_sketch_board(self, query, body):
        """Board of a sketch (Scheda Sketch): written into its sketch.yaml, as the Arduino IDE
        and Arduino CLI read it; the controller follows and needs a new build."""
        name = self.check_sketch(body.get("name"))
        board = body.get("board")
        if not isinstance(board, str):
            raise UserError("scheda non valida")
        result = sketches.set_board(name, board, self.root)
        self.build_errors.pop(name, None)
        return {"name": name, "board": result, "state": self.sketch_state(name)}

    def open_sketch_folder(self, query, body):
        name = self.check_sketch(body.get("name"))
        open_folder(os.path.join(self.root, "sketches", name))
        return {"opened": name}

    def open_libraries_folder(self, query, body):
        """librerie/ (made if missing): the Arduino libraries that sketches include, one folder
        each, as in the libraries folder of the Arduino IDE."""
        folder = os.path.join(self.root, sketches.LIBRARIES)
        os.makedirs(folder, exist_ok=True)
        self.open_folder(folder)
        return {"opened": folder}

    def try_sketch(self, query, body):
        """The sketch alone on the field (striker_demo) with a robot configuration, in Webots
        with its window; the Serial prints come to the page."""
        name = self.check_sketch(body.get("name"))
        robot = body.get("robot") or robots.STANDARD
        config = robots.load_config(robot, self.fields, self.robots_folder)
        webots = self.require_webots()

        def work(job):
            self.build(job, [name])
            with open(os.path.join(self.root, "worlds", os.path.basename(SOLO_WORLD)), encoding="utf-8") as f:
                world = match.set_controller(f.read(), None, name)
            if config:
                world = robots.set_fields(world, config, self.fields)
            path = match.temporary_world(world, "solo", self.root)
            job.log("== %s da solo in campo (robot %s): chiudi Webots per finire" % (name, robot))
            try:
                status = self.run_process(job, match.webots_command(webots, path, fast=False))
            finally:
                match.remove_world(path)
            return {"status": status}

        return self.jobs.start("try", "Prova %s" % name, work)

    def robot_fields(self, query, body):
        return {"fields": list(robots.configurable(self.fields).values())}

    def robot_get(self, query, body):
        name = (query.get("name") or [robots.STANDARD])[0]
        return {"name": name, "config": robots.load_config(name, self.fields, self.robots_folder, limits=False)}

    def robot_save(self, query, body):
        name = body.get("name")
        saved = robots.save_config(name, body.get("config", {}), self.fields, self.robots_folder)
        return {"name": name, "config": saved}

    def _check_but_wiring(self, config):
        """The configuration being edited without its wiring lines, which have their own check. The
        components apart: the default wiring need not fit them (a DRV8833 has two inputs per motor)."""
        robots.check_config({k: v for k, v in config.items() if k not in ("wiring", robots.SLOTS_KEY)},
                            self.fields, limits=False)
        if config.get(robots.SLOTS_KEY):
            robots.expand({robots.SLOTS_KEY: config[robots.SLOTS_KEY]})

    def robot_wiring(self, query, body):
        """Errors of the wiring lines of a configuration being edited (scheda Robot,
        "Collegamenti"), one message per wrong line, "riga N (...)" first."""
        lines, config = body.get("lines"), body.get("config") or {}
        if not isinstance(lines, list) or not isinstance(config, dict):
            raise UserError("servono lines (lista di righe) e config")
        robots.format_value("MFString", lines)
        known = robots.configurable(self.fields)
        config = {k: v for k, v in config.items() if (k in known or k in robots.SPECIAL_KEYS) and k != "wiring"}
        self._check_but_wiring(config)
        board_id = robots.wiring_board(config)
        return {"errors": robots.wiring_problems(lines, config, self.fields),
                "warnings": boards.wiring_warnings(lines, board_id),
                "pins": sorted(boards.pin_usage(lines, board_id)),
                "board": boards.board(board_id)}

    def robot_pins(self, query, body):
        """The pin map of a configuration being edited (scheda Robot, "Pin della scheda"):
        its board, {pin: use} of its wiring (the field "wiring" or the PROTO default) and
        the errors of that wiring."""
        config = body.get("config")
        config = {} if config is None else config
        if not isinstance(config, dict):
            raise UserError("serve config (un oggetto)")
        known = robots.configurable(self.fields)
        config = {k: v for k, v in config.items() if k in known or k in robots.SPECIAL_KEYS}
        lines = config.get("wiring")
        if lines is None:
            lines = {f["name"]: f["default"] for f in self.fields}.get("wiring") or []
        if not isinstance(lines, list):
            raise UserError("wiring deve essere una lista di righe")
        robots.format_value("MFString", lines)
        if config.get(robots.SLOTS_KEY):
            robots.expand({robots.SLOTS_KEY: config[robots.SLOTS_KEY]})
        board_id = robots.wiring_board(config)
        return {"board": boards.board(board_id),
                "pins": {str(p): use for p, use in sorted(boards.pin_usage(lines, board_id).items())},
                "errors": robots.wiring_problems(lines, config, self.fields)}

    def robot_design(self, query, body):
        """How the configuration being edited will behave (scheda Robot, "Come andrà"), and the
        saved robot "confronta" beside it: scripts/design.py, no Webots."""
        config, other = body.get("config"), body.get("confronta")
        if not isinstance(config, dict):
            raise UserError("serve config (un oggetto)")
        self._check_but_wiring(config)
        res = {"righe": [dict(zip(("id", "nome", "unita", "decimali", "fattore", "meglio"), row)) for row in design.ROWS],
               "robot": design.report(config, self.fields)}
        if other:
            res["confronto"] = design.report(robots.load_config(other, self.fields, self.robots_folder, limits=False),
                                             self.fields)
        return res

    # ---- Electronic components (scripts/components.py, scheda Robot "Componenti") ------
    def components_list(self, query, body):
        """The components of componenti/ (with the error of a wrong file), the slots of the
        robot and the parameters of each type, for the form and the import."""
        slots = [{"id": k, "label": label, "tipo": kind, "campi": sorted(fields.values())}
                 for k, (label, kind, fields) in components.SLOTS.items()]
        params = {kind: components.param_list(kind) for kind in components.PARAMS}
        defaults = {f["name"]: f["default"] for f in self.fields}
        # What a parameter becomes in the robot, with the value of the standard robot: the
        # form shows it, and "Valori del robot standard" starts a component from those.
        fields = {kind: {param: [{"field": fld, "default": defaults.get(fld)} for fld in names]
                         for param, names in components.used_fields(kind).items()}
                  for kind in components.PARAMS}
        found = components.list_all(robots.COMPONENTS[0])
        used = {c["id"]: robots.configs_using_component(c["id"], self.robots_folder) for c in found}
        # The pins of the simulator's own boards: a new microcontroller can start from them.
        boards_pins = [{"id": b["id"], "title": b["title"], "parametri": {
            "pin_digitali": b["digital_pins"], "pin_analogici": b["analog_pins"], "pin_pwm": b["pwm_pins"],
            "i2c": b["i2c"]}} for b in boards.boards() if not b.get("component")]
        return {"components": found, "slots": slots, "params": params, "fields": fields, "used_by": used,
                "boards": boards_pins, "types": components.TYPE_LABELS}

    def component_check(self, body):
        """(id, data) of {id, component} from the form, checked (ComponentError otherwise)."""
        data = body.get("component")
        if not isinstance(data, dict):
            raise components.ComponentError("manca il componente")
        cid = components.check_id(body.get("id"))
        return cid, components.check_component(dict(data, formato=components.FORMAT), cid)

    def components_check(self, query, body):
        """The form of a component while it is typed: {ok, error?, exists}; never a 400, the
        form shows the reason under the fields."""
        cid = body.get("id")
        exists = isinstance(cid, str) and bool(components.NAME.match(cid)) and \
            os.path.isfile(components.path_of(cid, robots.COMPONENTS[0]))
        try:
            self.component_check(body)
        except components.ComponentError as e:
            return {"ok": False, "error": str(e), "exists": exists}
        return {"ok": True, "exists": exists}

    def components_save(self, query, body):
        """Writes the component of the form: {id, component, replace?}."""
        try:
            cid, data = self.component_check(body)
            saved = components.save(cid, data, robots.COMPONENTS[0], replace=bool(body.get("replace")))
            if saved["tipo"] == "microcontrollore":
                components.write_header(robots.COMPONENTS[0])
                self._boards = None
        except components.ComponentError as e:
            raise UserError(str(e))
        return {"id": cid, "component": saved}

    def components_import(self, query, body):
        """Saves an imported component file: {text, filename, id?, replace?}."""
        try:
            cid, data = components.parse_import(body.get("text"), body.get("filename"))
            if body.get("id"):
                cid = components.check_id(body["id"])
            saved = components.save(cid, data, robots.COMPONENTS[0], replace=bool(body.get("replace")))
            if saved["tipo"] == "microcontrollore":
                components.write_header(robots.COMPONENTS[0])
                self._boards = None
        except components.ComponentError as e:
            raise UserError(str(e))
        return {"id": cid, "component": saved}

    def components_fields(self, query, body):
        """{field: [value, slot]} that the components {slot: id} of a robot give, and its parts
        list with slot "pezzi". "distinta": the totals of the list (parts.summary) of "config", the
        robot being edited, or {"errore"} of a wrong part."""
        slots = body.get("componenti") or {}
        out = {}
        try:
            for slot in components.check_slots(slots, robots.COMPONENTS[0]):
                for field, value in components.fields_of({slot: slots[slot]}, robots.COMPONENTS[0]).items():
                    out[field] = [value, slot]
            for field, value in components.fields_of(slots, robots.COMPONENTS[0]).items():
                out.setdefault(field, [value, "driver_motori"])  # what two slots give together
        except components.ComponentError as e:
            raise UserError(str(e))
        config = body.get("config") or {}
        if not isinstance(config, dict):
            raise UserError("config deve essere un oggetto")
        config = {k: v for k, v in config.items() if k not in robots.PARTS_FIELDS}
        listed = config.pop(robots.PARTS_KEY, None) or []
        self._check_but_wiring(config)
        values = {f["name"]: f["default"] for f in self.fields}
        values.update(robots.expand(config))
        try:
            total = parts.summary(listed, values)
            out.update((field, [value, robots.PARTS_KEY]) for field, value in total["campi"].items())
        except parts.PartsError as e:
            total = {"errore": str(e)}
        return {"fields": out, "distinta": dict(total, massimo=robots.MAX_MASS)}

    def components_delete(self, query, body):
        cid = body.get("id")
        users = robots.configs_using_component(cid, self.robots_folder) if isinstance(cid, str) else []
        if users and not body.get("force"):
            raise UserError("%s è usato da %s: sceglilo altrove in quei robot, poi eliminalo"
                            % (cid, ", ".join(users)))
        try:
            components.delete(cid, robots.COMPONENTS[0])
        except components.ComponentError as e:
            raise UserError(str(e))
        self._boards = None
        return {"deleted": body.get("id")}

    # ---- Robot from Fusion (scripts/fusion_import.py, scheda Robot "Importa da Fusion") ----
    @staticmethod
    def fusion_request(query, data):
        """(file name, options) of a Fusion request: the file is the body, the options are the
        JSON of the query parameter "opzioni"."""
        filename = (query.get("name") or [""])[0]
        if not data:
            raise UserError("file vuoto: scegli l'export di Fusion (.icaro.zip, .obj o .stl)")
        text = (query.get("opzioni") or [""])[0]
        try:
            options = files.parse_json(text) if text else {}
        except ValueError:
            raise UserError("opzioni non valide")
        if not isinstance(options, dict):
            raise UserError("opzioni non valide")
        return filename, options

    def fusion_analyze(self, query, data):
        """What the import would make of an export of Fusion: groups and their roles, fields,
        components, warnings and the top view. Writes nothing."""
        filename, options = self.fusion_request(query, data)
        try:
            export = fusion_import.read_export(data, filename)
            return fusion_import.public(fusion_import.analyze(export, options, components_folder=robots.COMPONENTS[0]))
        except fusion_import.FusionError as e:
            raise UserError(str(e))

    def fusion_import_robot(self, query, data):
        """Writes robots/<robot>.json and its meshes (and the new components) from an export."""
        filename, options = self.fusion_request(query, data)
        name = (query.get("robot") or [""])[0]
        if not NAME.match(name):
            raise UserError("nome del robot non valido: solo lettere minuscole, cifre e _, inizia con una lettera")
        if name == robots.STANDARD:
            raise UserError("«standard» è il robot di default: scegli un altro nome")
        try:
            result = fusion_import.import_robot(data, filename, name, options, robots_folder=self.robots_folder,
                                                components_folder=robots.COMPONENTS[0])
        except fusion_import.FusionError as e:
            raise UserError(str(e))
        slots = (result.get("config") or {}).get(robots.SLOTS_KEY) or {}
        if slots.get("microcontrollore"):  # a new board for the simulated core
            components.write_header(robots.COMPONENTS[0])
        self._boards = None
        return result

    def open_fusion_folder(self, query, body):
        """The folder of the script ICARO Sim Export, to add it to Fusion (docs/FUSION.md)."""
        folder = os.path.join(self.root, FUSION_SCRIPT)
        if not os.path.isdir(folder):
            raise UserError("cartella dello script non trovata: %s" % FUSION_SCRIPT.replace(os.sep, "/"))
        self.open_folder(folder)
        return {"opened": folder}

    def robot_delete(self, query, body):
        robots.delete_config(body.get("name"), self.robots_folder)
        return {"deleted": body.get("name")}

    def robot_check(self, query, body):
        """Rules check (diameter, height, mass, colour) of a configuration: test_rules_robot
        on a copy of its world with the configuration on both robots."""
        config = body.get("config")
        if config is None:
            config = robots.load_config(body.get("name") or robots.STANDARD, self.fields, self.robots_folder)
        values = dict(robots.check_config(config, self.fields))
        defaults = {f["name"]: f["default"] for f in self.fields}
        values.setdefault("wheelAngles", defaults["wheelAngles"])  # ROBOT3 has 3 wheels of its own
        webots = self.require_webots()

        def work(job):
            self.build(job, ["test_rules_robot"])
            with open(os.path.join(self.root, "worlds", os.path.basename(RULES_WORLD)), encoding="utf-8") as f:
                world = f.read()
            for robot in RULES_ROBOTS:
                world = robots.set_fields(world, values, self.fields, robot)
            path = match.temporary_world(world, "rules", self.root)
            first = len(job.all_lines())
            try:
                self.run_process(job, match.webots_command(webots, path, fast=True))
            finally:
                match.remove_world(path)
            return rules_result(job.all_lines()[first:])

        return self.jobs.start("rules", "Controllo regolamento", work)

    def telemetry_files(self, query, body):
        return {"files": csv_files(os.path.join(self.root, "logs"))}

    def telemetry_columns(self, query, body):
        path = safe_log_path((query.get("file") or [""])[0], os.path.join(self.root, "logs"))
        if not os.path.isfile(path):
            raise UserError("file non trovato")
        header = csv_header(path)
        return {"columns": header, "time": time_column(header)[0]}

    def telemetry_data(self, query, body):
        path = safe_log_path((query.get("file") or [""])[0], os.path.join(self.root, "logs"))
        if not os.path.isfile(path):
            raise UserError("file non trovato")
        names = [c for c in (query.get("cols") or [""])[0].split(",") if c][:12]
        if not names:
            raise UserError("scegli almeno una colonna")

        def number(key):
            v = (query.get(key) or [""])[0]
            if v in ("", None):
                return None
            try:
                x = float(v)
            except ValueError:
                x = float("nan")
            if not math.isfinite(x):
                raise UserError("%s non valido: %s" % (key, v))
            return x

        t, cols = self.cache.get(path, names)
        out = downsample(t, cols, number("t0"), number("t1"), number("points") or 1500)
        out["range"] = [t[0], t[-1]] if len(t) else [0, 0]
        return out

    def upload(self, query, data):
        if (query.get("kind") or [""])[0] == "photo":  # Camera tab
            return self.upload_photo((query.get("name") or ["foto.bmp"])[0], data)
        name = upload_name((query.get("name") or ["file.csv"])[0])
        folder = os.path.join(self.root, "logs", "uploads")
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, name)
        with open(path, "wb") as f:
            f.write(data)
        return {"file": rel_log(path, os.path.join(self.root, "logs"))}

    def trial_run(self, query, body):
        robot = body.get("robot") or robots.STANDARD
        config = robots.load_config(robot, self.fields, self.robots_folder)
        webots = self.require_webots()

        def work(job):
            self.build(job, [TRIAL_SKETCH])
            with open(os.path.join(self.root, "worlds", os.path.basename(run_trial.WORLD)), encoding="utf-8") as f:
                world = f.read()
            if config:
                world = robots.set_fields(world, config, self.fields, "ROBOT")
            path = match.temporary_world(world, "trial", self.root)
            out = os.path.join(self.root, "logs", "prova_sim_%s.csv" % robot)
            job.log("== prove di taratura in simulazione (robot %s)" % robot)
            try:
                rows = run_trial.run(webots, path, out, on_start=job.attach)
            except RuntimeError as e:
                raise UserError(str(e))
            finally:
                match.remove_world(path)
            job.log("%d righe -> logs/%s" % (rows, os.path.basename(out)))
            return {"file": rel_log(out, os.path.join(self.root, "logs")), "rows": rows}

        return self.jobs.start("trial", "Prove di taratura (%s)" % robot, work)

    def trial_compare(self, query, body):
        logs = os.path.join(self.root, "logs")
        files = {}
        for key in ("sim", "real"):
            path = safe_log_path(body.get(key), logs)
            if not os.path.isfile(path):
                raise UserError("file non trovato: %s" % body.get(key))
            try:
                header, rows = compare_runs.load(path)
            except ValueError:
                raise UserError("%s non contiene le prove (manca la riga t_ms,trial,...)" % body.get(key))
            files[key] = compare_runs.by_trial(header, rows)
        try:
            tolerance = float(body.get("tolerance", 0.15))
        except (TypeError, ValueError):
            raise UserError("tolleranza non valida")
        results = compare_runs.compare(files["sim"], files["real"])
        if not results:
            raise UserError("niente da confrontare: nessuna prova o colonna in comune")
        table = [{"trial": trial, "column": name, "rmse": rmse, "max": worst, "nrmse": nrmse,
                  "ok": nrmse <= tolerance} for trial, name, rmse, worst, nrmse, _ in results]
        charts = {}
        for trial, (st, cols) in compare_runs.aligned(files["sim"], files["real"]).items():
            charts[str(trial)] = {"t": thin(st, 600),
                                  "cols": {c: {"sim": thin(s, 600), "real": thin(r, 600)} for c, (s, r) in cols.items()}}
        return {"table": table, "charts": charts, "tolerance": tolerance,
                "ok": sum(1 for r in table if r["ok"]), "total": len(table)}

    def quit(self, query, body):
        job = self.jobs.current
        if job is not None and job.state == "running":
            job.stop()
        threading.Thread(target=self.field_shutdown, daemon=True).start()
        if self.server is not None:
            threading.Thread(target=self.server.shutdown, daemon=True).start()
        return {"bye": True}

    ROUTES = {
        ("GET", "/api/status"): "status",
        ("GET", "/api/job"): "job_state",
        ("POST", "/api/job/stop"): "stop_job",
        ("POST", "/api/compilatore/installa"): "install_tools",
        ("POST", "/api/build"): "build_job",
        ("POST", "/api/match"): "match_job",
        ("GET", "/api/match"): "match_detail",
        ("GET", "/api/match/live"): "match_live",
        ("GET", "/api/match/poses"): "match_poses",
        ("POST", "/api/series"): "series_job",
        ("GET", "/api/series"): "series_detail",
        ("POST", "/api/referee"): "referee_command",
        ("POST", "/api/demo"): "open_demo",
        ("POST", "/api/sketch/new"): "new_sketch",
        ("POST", "/api/sketch/import"): "import_sketch",
        ("POST", "/api/sketch/folder"): "open_sketch_folder",
        ("POST", "/api/libraries/folder"): "open_libraries_folder",
        ("POST", "/api/sketch/board"): "set_sketch_board",
        ("POST", "/api/sketch/try"): "try_sketch",
        ("GET", "/api/robot/fields"): "robot_fields",
        ("GET", "/api/robot"): "robot_get",
        ("POST", "/api/robot/save"): "robot_save",
        ("POST", "/api/robot/delete"): "robot_delete",
        ("POST", "/api/robot/check"): "robot_check",
        ("POST", "/api/robot/wiring"): "robot_wiring",
        ("POST", "/api/robot/pins"): "robot_pins",
        ("POST", "/api/robot/progetto"): "robot_design",
        ("POST", "/api/robot/fusion/analizza"): "fusion_analyze",
        ("POST", "/api/robot/fusion/importa"): "fusion_import_robot",
        ("POST", "/api/robot/fusion/cartella"): "open_fusion_folder",
        ("GET", "/api/componenti"): "components_list",
        ("POST", "/api/componenti/importa"): "components_import",
        ("POST", "/api/componenti/controlla"): "components_check",
        ("POST", "/api/componenti/salva"): "components_save",
        ("POST", "/api/componenti/elimina"): "components_delete",
        ("POST", "/api/componenti/campi"): "components_fields",
        ("GET", "/api/telemetry/files"): "telemetry_files",
        ("GET", "/api/telemetry/columns"): "telemetry_columns",
        ("GET", "/api/telemetry/data"): "telemetry_data",
        ("POST", "/api/upload"): "upload",
        ("POST", "/api/trial/run"): "trial_run",
        ("POST", "/api/trial/compare"): "trial_compare",
        ("POST", "/api/quit"): "quit",
        **omni_app.ROUTES,
        **drill_app.ROUTES,
        **tune_app.ROUTES,
        **flash_app.ROUTES,
    }
    RAW_BODY = ("/api/upload", "/api/robot/fusion/analizza", "/api/robot/fusion/importa") + flash_app.RAW_BODY


# ---- HTTP ---------------------------------------------------------------------------------

class Handler(BaseHTTPRequestHandler):
    server_version = "IcaroSim"

    def log_message(self, fmt, *args):  # quiet: the terminal shows only the address and errors
        pass

    def do_GET(self):
        self.dispatch("GET")

    def do_POST(self):
        self.dispatch("POST")

    @property
    def app(self):
        return self.server.app

    def cookie_name(self):
        return "icaro_%d" % self.server.server_address[1]

    def has_cookie(self):
        for part in (self.headers.get("Cookie") or "").split(";"):
            name, _, value = part.strip().partition("=")
            if name == self.cookie_name() and same_token(value, self.app.token):
                return True
        return False

    def host_ok(self):
        port = self.server.server_address[1]
        return self.headers.get("Host") in ("127.0.0.1:%d" % port, "localhost:%d" % port)

    def send(self, status, body, content_type, extra=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def send_json(self, status, obj):
        self.send(status, json.dumps(clean(obj), allow_nan=False).encode("utf-8"), "application/json")

    def send_file(self, path):
        if not os.path.isfile(path):
            return self.send(404, b"not found", "text/plain")
        ext = os.path.splitext(path)[1].lower()
        kind = MIME.get(ext) or mimetypes.guess_type(path)[0] or "application/octet-stream"
        with open(path, "rb") as f:
            self.send(200, f.read(), kind)

    def forbidden(self):
        text = ("<!doctype html><meta charset=utf-8><title>ICARO Sim</title><p style='font:16px sans-serif'>"
                "Apri ICARO Sim con il suo lanciatore (doppio clic su <b>ICARO Sim</b> nella cartella del "
                "progetto): l'indirizzo giusto contiene una chiave.</p>")
        self.send(403, text.encode("utf-8"), "text/html; charset=utf-8")

    def index(self, query):
        token = (query.get("t") or [""])[0]
        if not (token and same_token(token, self.app.token)) and not self.has_cookie():
            return self.forbidden()
        with open(os.path.join(UI_DIR, "index.html"), encoding="utf-8") as f:
            page = f.read().replace("__ICARO_TOKEN__", self.app.token)
        cookie = "%s=%s; Path=/; HttpOnly; SameSite=Strict" % (self.cookie_name(), self.app.token)
        self.send(200, page.encode("utf-8"), "text/html; charset=utf-8", {"Set-Cookie": cookie})

    def read_body(self, limit):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            raise UserError("Content-Length non valido")
        if length < 0:
            raise UserError("Content-Length non valido")
        if length > limit:
            raise UserError("file troppo grande (massimo %d MB)" % (limit >> 20))
        return self.rfile.read(length) if length else b""

    def dispatch(self, method):
        if not self.host_ok():
            return self.forbidden()
        url = urllib.parse.urlsplit(self.path)
        path, query = url.path, urllib.parse.parse_qs(url.query)
        if method == "GET" and path in ("/", "/index.html"):
            return self.index(query)
        if not self.has_cookie():
            return self.forbidden()
        if method == "GET" and path == "/field.png":  # the lines of the field, for the 2D view
            return self.send_file(FIELD_TEXTURE)
        if method == "GET" and path.startswith(webview.LOCAL):  # fase 27a: Webots' web client
            status, data = self.app.webview_file(urllib.parse.unquote(path[len(webview.LOCAL):]))
            ext = os.path.splitext(path)[1].lower()
            kind = MIME.get(ext) or mimetypes.guess_type(path)[0] or "application/octet-stream"
            return self.send(status, data, kind if status == 200 else "text/plain; charset=utf-8")
        if method == "GET" and path.startswith("/ui/"):
            target = os.path.realpath(os.path.join(UI_DIR, path[4:]))
            if not target.startswith(os.path.realpath(UI_DIR) + os.sep):
                return self.send(404, b"not found", "text/plain")
            return self.send_file(target)
        if method == "GET" and path.startswith("/logs/"):
            try:
                target = safe_log_path(urllib.parse.unquote(path[6:]), os.path.join(self.app.root, "logs"))
            except UserError:
                return self.send(404, b"not found", "text/plain")
            return self.send_file(target)
        if not path.startswith("/api/"):
            return self.send(404, b"not found", "text/plain")
        token = self.headers.get("X-Icaro-Token") or ""
        if not same_token(token, self.app.token):
            return self.send_json(403, {"error": "chiave mancante"})
        if path.startswith("/api/flash/"):  # /api/flash/<robot> (tools/icaro_upload.py)
            query["robot"] = [urllib.parse.unquote(path[len("/api/flash/"):])]
            path = "/api/flash"
        handler = App.ROUTES.get((method, path))
        if handler is None:
            return self.send_json(404, {"error": "richiesta sconosciuta"})
        try:
            if path in App.RAW_BODY:
                body = self.read_body(MAX_UPLOAD)
            else:
                raw = self.read_body(MAX_JSON)
                body = files.parse_json(raw.decode("utf-8")) if raw else {}
                if not isinstance(body, dict):
                    raise UserError("richiesta non valida")
            result = getattr(self.app, handler)(query, body)
            if isinstance(result, Job):
                result = result.snapshot()
            self.send_json(200, result)
        except UserError as e:
            self.send_json(400, {"error": str(e)})
        except ValueError as e:
            self.send_json(400, {"error": "richiesta non valida: %s" % e})
        except OSError as e:
            text = files.problem(e)
            if text is None:
                traceback.print_exc()
            self.send_json(500 if text is None else 400, {"error": text or "errore interno: %s" % e})
        except Exception as e:  # the app keeps running; the terminal shows what went wrong
            traceback.print_exc()
            self.send_json(500, {"error": "errore interno: %s" % e})


def serve(app, port=PORT, tries=20):
    """Starts the server on 127.0.0.1, on `port` or the next free one (0: any free port)."""
    for p in [port] if port == 0 else range(port, port + tries):
        try:
            server = ThreadingHTTPServer(("127.0.0.1", p), Handler)
            break
        except OSError:
            continue
    else:
        raise SystemExit("nessuna porta libera tra %d e %d" % (port, port + tries - 1))
    server.daemon_threads = True
    server.app, app.server = app, server
    return server


def url_of(server, app):
    return "http://127.0.0.1:%d/?t=%s" % (server.server_address[1], app.token)


# ---- Self test (make test) ----------------------------------------------------------------

class Client:
    """Talks to a running app like the page does (tests and --selftest)."""

    def __init__(self, server, app):
        self.port = server.server_address[1]
        self.base = "http://127.0.0.1:%d" % self.port
        self.headers = {"X-Icaro-Token": app.token,
                        "Cookie": "icaro_%d=%s" % (server.server_address[1], app.token)}
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # never through a proxy

    def call(self, method, path, body=None, raw=None, headers=None, timeout=60):
        data = raw if raw is not None else (json.dumps(body).encode("utf-8") if body is not None else None)
        req = urllib.request.Request(self.base + path, data=data, method=method,
                                     headers=dict(self.headers, **(headers or {})))
        try:
            with self.opener.open(req, timeout=timeout) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8") or "null")
        except urllib.error.HTTPError as e:
            text = e.read().decode("utf-8", "replace")
            try:
                return e.code, json.loads(text)
            except ValueError:
                return e.code, text

    def wait(self, timeout=900, quiet=False):
        """Polls the current job until it ends; returns its last state."""
        since, end = 0, time.monotonic() + timeout
        while time.monotonic() < end:
            _, job = self.call("GET", "/api/job?since=%d" % since)
            for line in job["lines"]:
                if not quiet:
                    print("   " + line, flush=True)
            since = job["next"]
            if job["state"] != "running":
                return job
            time.sleep(0.5)
        raise RuntimeError("job still running after %d s" % timeout)


def selftest_live(client, expect, timeout=600):
    """While the match runs (fase 19): the 2D view gets live.json with the ball and 4 robots."""
    end, live = time.monotonic() + timeout, {}
    while time.monotonic() < end:
        live = client.call("GET", "/api/match/live")[1].get("live") or {}
        if len(live.get("robots", [])) == 4 and live.get("t", 0) > 0:
            break
        if client.call("GET", "/api/job?since=%d" % 10 ** 9)[1]["state"] != "running":
            break
        time.sleep(0.2)
    expect(len(live.get("robots", [])) == 4 and len(live.get("ball", [])) == 2 and "clock" in live,
           "live 2D view during the match: t %s, phase %s" % (live.get("t"), live.get("phase")))


SELFTEST_POSE = (-0.35, 0.2, 30.0)  # robot x, y (m) and heading (deg) of the camera selftest
SELFTEST_BALL = (0.2, 0.45)         # the ball 60 cm away, 5.6 deg to the right of the robot


def selftest_drill(client, expect):
    """The Palestra (fase 40): a shot at the yellow goal with the goalkeeper in the middle and
    with it still in a corner, the same tries. The ball must really roll (without a goalkeeper
    it goes in) and the example goalkeeper must stop more than an obstacle does."""
    status, found = client.call("GET", "/api/situazioni")
    shot = next((s for s in found.get("situazioni", []) if s["nome"] == "parata"), None)
    expect(status == 200 and shot is not None and "errore" not in shot, "situations listed")
    if shot is None:
        return
    shot.pop("nome")
    won = {}
    for label, y1 in (("goalkeeper", shot["robot"]["Y1"]), ("nobody", {"x": -0.7, "y": 0.6, "fermo": True})):
        client.call("POST", "/api/situazioni/prova", {"nome": "parata", "situazione": dict(shot, robot={"Y1": y1}),
                                                     "sketch": "esempio_portiere", "contro": "esempio_portiere", "prove": 4})
        job = client.wait()
        rows = [r["risultato"] or {} for g in (job["result"] or {}).get("giri", []) for r in g["versioni"]]
        expect(job["state"] == "done" and len(rows) == 2 and rows[0]["prove"] == rows[1]["prove"] and rows[0]["n"] == 4,
               "situation played, same tries same outcome (%s): %s %s" % (label, [r.get("perche") for r in rows], job.get("error") or ""))
        won[label] = rows[0].get("riuscite") if rows else None
    expect(won["nobody"] == 0 and (won["goalkeeper"] or 0) >= 3, "saves out of 4: %s" % won)


def selftest_tune(client, expect):
    """The autotuning (fase 42): a small search on the example striker, circling round the ball at
    a third of its speed or more. The values must reach the program, nothing must be left behind."""
    status, res = client.call("POST", "/api/regola/avvia", {
        "sketch": "esempio_attaccante", "parametri": {"ORBIT_DUTY": [0.15, 0.7]}, "situazioni": ["palla_alle_spalle"],
        "candidati": 2, "prove": 2, "finale": 10, "insieme": 2})
    expect(status == 200, "search started: %s" % (res.get("error") or ""))
    if status != 200:
        return
    job = client.wait()
    found = job["result"] or {}
    expect(job["state"] == "done" and found.get("stato") == "finita" and found["fatte"] == found["chieste"],
           "search finished: %s %s" % (job.get("error") or "", found.get("testo")))
    expect(not found.get("inutile") and bool(found.get("migliore")), "the values change what the robot does")
    left = [n for n in os.listdir(os.path.join(ROOT, "sketches")) if n.startswith(tune_app.tune.COPY_PREFIX)]
    expect(not left, "no working copy left: %s" % left)


def selftest_camera(client, app, status, expect):
    """Part of selftest(): a camera preview job of the standard robot, then openmv/icaro_base
    on its image without Webots; its packets must put the ball where it is."""
    omni = status.get("omni") or {}
    script = omni_app.openmv_scripts.DEFAULT
    expect(script in (omni.get("scripts") or []), "camera scripts: %s" % omni.get("scripts"))
    code, _ = client.call("POST", "/api/omni/preview", {"robot": robots.STANDARD, "pose": list(SELFTEST_POSE),
                                                        "ball": list(SELFTEST_BALL)})
    expect(code == 200, "camera preview started")
    job = client.wait()
    res = job["result"] or {}
    info = res.get("info") or {}
    image = res.get("image") or ""
    expect(job["state"] == "done" and image and omni_app.complete_bmp(app.log_path(image)),
           "camera preview: %s %s %s" % (job["state"], job.get("error") or "", image))
    w, h = info.get("w") or 0, info.get("h") or 0
    cx, cy = info.get("center") or (0, 0)
    ring = info.get("ring") or (0, 0)
    expect(abs(cx - w / 2) <= 3 and abs(cy - h / 2) <= 3 and 90 <= ring[1] <= 120,
           "mirror in the image: %s x %s px, centre (%s, %s), ring %s px" % (w, h, cx, cy, ring))
    iso = info.get("iso") or {}
    expect(sorted(iso) == ["0.25", "0.5", "1", "1.5"] and all(len(p) > 8 for p in iso.values()),
           "floor circles in the preview: %s" % sorted(iso))
    code, off = client.call("POST", "/api/omni/offline", {"photos": [image], "script": script,
                                                         "frames": omni_app.DEFAULT_FRAMES},
                            timeout=omni_app.OFFLINE_TIMEOUT_S + 30)
    off = off if isinstance(off, dict) else {"errors": [off]}
    packets = off.get("packets") or []
    ball = packets[-1]["ball"] if packets else {}
    x, y, heading = SELFTEST_POSE
    bx, by = SELFTEST_BALL
    angle = (math.degrees(math.atan2(by - y, bx - x)) - heading + 180) % 360 - 180
    cm = math.hypot(bx - x, by - y) * 100
    expect(code == 200 and not off.get("errors") and ball.get("seen")
           and abs(ball["angle"] - angle) <= 3 and abs(ball["cm"] - cm) <= 6,
           "%s on the preview sees the ball at %s deg %s cm (it is at %.1f deg %.1f cm) %s"
           % (script, ball.get("angle"), ball.get("cm"), angle, cm, off.get("errors") or ""))


SELFTEST_ROBOT = "blu1"  # starts at (0.46, 0) in worlds/campo_prova.wbt


def selftest_field(client, app, folder, expect):
    """Part of selftest(): the test field without a window. prova_flash goes on blu1 through
    tools/icaro_upload.py (as the editors upload), the page's Serial view opens its USB port
    and gets the hello, "g" turns the robot and the live view shows its PWM pin and motors,
    "Rimetti tutto a posto" brings it back; then the empty Teensy and the field off."""
    sys.path.insert(0, os.path.join(app.root, "tools"))
    import icaro_upload
    robot = SELFTEST_ROBOT

    def pose():
        return next(r for r in client.call("GET", "/api/campo")[1]["robot"] if r["robot"] == robot)["posa"]

    def until(check, timeout):
        end = time.monotonic() + timeout
        while not check() and time.monotonic() < end:
            time.sleep(0.2)
        return check()

    client.call("POST", "/api/campo/start", {"fast": True})
    job = client.wait(quiet=True)
    expect(job["state"] == "done", "test field on: %s" % (job.get("error") or job["state"]))
    if job["state"] != "done":
        return
    try:
        contact = flash_app.write_contact(client.port, app.token, app.root, os.path.join(folder, "app.json"))
        program = os.path.join(app.root, "controllers", "prova_flash", "prova_flash" + (".exe" if app.windows else ""))
        try:
            res = icaro_upload.upload(program, robot, "prova_flash", contact=contact)
        except icaro_upload.UploadError as e:
            res = {"error": str(e)}
        expect(res.get("robot") == robot and res.get("programma") == "prova_flash", "upload on %s: %s" % (robot, res))
        client.call("POST", "/api/campo/monitor", {"robot": robot, "open": True})
        text = {"t": "", "next": 0}

        def serial(what):
            res = client.call("GET", "/api/campo/serial?robot=%s&since=%d" % (robot, text["next"]))[1]
            text["t"] += res.get("text", "")
            text["next"] = res.get("next", text["next"])
            return what in text["t"]

        expect(until(lambda: serial("prova_flash: pronto"), 20), "the page's Serial view gets the hello")
        start = pose()
        client.call("POST", "/api/campo/serial", {"robot": robot, "text": "g"})
        expect(until(lambda: serial("gira"), 10), "the answer to g")

        def live():
            return client.call("GET", "/api/campo/live?robot=%s" % robot)[1].get("live") or {}

        def pwm_pin_on():  # prova_flash: analogWrite(2, 77) on "motor 0 = pwm=2 dir=6"
            pin = next((p for p in live().get("pins") or [] if p.get("pin") == 2), {})
            return pin.get("use") == "motor 0 pwm" and abs(pin.get("out", 0) - 77 / 256) < 0.01

        expect(until(pwm_pin_on, 10), "live pins of %s: %s" % (robot, live().get("pins")))
        now = live()
        expect(len(now.get("ir", [])) == 16 and abs(abs(now["motors"][0]["duty"]) - 77 / 256) < 0.01,
               "live sensors and motors of %s: %s" % (robot, now))
        # The field may have no pose of the robot (no program on it): the checks fail, no crash.
        def turned():
            now = pose()
            return bool(now and start) and abs((now[2] - start[2] + 180) % 360 - 180) > 10

        def in_place():
            now = pose()
            return bool(now) and math.hypot(now[0] - 0.46, now[1]) < 0.05

        expect(until(turned, 20), "%s turns" % robot)
        code, _ = client.call("POST", "/api/campo/posto", {"cosa": "tutto"})
        expect(code == 200 and until(in_place, 10), "every robot back in place: %s at %s" % (robot, pose()))
        code, res = client.call("POST", "/api/campo/svuota", {"robot": robot})
        expect(code == 200 and res.get("programma") == flash_app.EMPTY, "the empty Teensy on %s" % robot)
    finally:
        code, _ = client.call("POST", "/api/campo/stop", {})
        expect(code == 200 and not client.call("GET", "/api/campo")[1]["acceso"], "test field off")


def selftest_loaded_match(client, app, expect):
    """Part of selftest(): a short match where the yellow team plays with the programs loaded on
    its robots (esempio_attaccante on giallo1, nothing on giallo2): Webots connects the program,
    the referee restarts it at half time and it connects again."""
    name = "esempio_attaccante"
    program = os.path.join(app.root, "controllers", name, name + (".exe" if app.windows else ""))
    app.remember("giallo1", ([app.keep_program("giallo1", source=program)], name, os.path.dirname(program)))
    app.remember("giallo2", None)
    status, job = client.call("POST", "/api/match", {"yellow": flash_app.FROM_FIELD, "blue": name, "half": 10,
                                                     "fast": True, "telemetry": True})
    expect(status == 200, "match with the programs loaded on the yellow robots: %s" % (job.get("error") or "started"))
    if status != 200:
        return
    job = client.wait(quiet=True)
    info = job["result"] or {}
    expect(job["state"] == "done" and info.get("state") == "finished"
           and (info.get("yellow") or {}).get("sketch") == "robot: %s / fermo" % name,
           "it finished: %s %s %s" % (job["state"], job.get("error") or "", info.get("yellow")))
    lines = client.call("GET", "/api/job?since=0")[1]["lines"]
    connected = sum(1 for line in lines if line.startswith("INFO: 'yellow 1' extern controller: connected"))
    expect(connected == 2, "yellow 1 connected in both halves (%d times)" % connected)
    status, data = client.call("GET", "/api/telemetry/data?file=%s/telemetry_yellow_1.csv&cols=heading&points=50"
                               % info.get("id"))
    span = data.get("range", [None, None]) if status == 200 else [None, None]
    expect(span[0] is not None and span[0] < 1 and span[1] > 19, "its telemetry covers both halves: %s s" % span)


def selftest():
    """Plays a short fast match through the HTTP API, yellow with a 3 wheel robot 1 and a
    standard robot 2 with another sketch, then checks score, teams, telemetry (3 motors against
    4) and the rules check; a series of 2 short matches at once (fase 17); then the
    omni camera: a preview and the base OpenMV script on its image, which must find the ball
    where it is (SELFTEST_POSE, SELFTEST_BALL); then the test field (selftest_field) and a
    match with the programs loaded on the robots (selftest_loaded_match)."""
    folder = tempfile.mkdtemp()
    app = App(robots_folder=folder)
    server = serve(app, port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    client = Client(server, app)
    problems = []

    def expect(ok, what):
        print(("ok    " if ok else "FAIL  ") + what, flush=True)
        if not ok:
            problems.append(what)

    try:
        status, st = client.call("GET", "/api/status")
        expect(status == 200 and st["webots"] is not None, "status: Webots found (%s)" % st.get("webots"))
        status, saved = client.call("POST", "/api/robot/save",
                                    {"name": "tre_ruote", "config": {"wheelAngles": [60, 180, 300], "mass": 1.35}})
        expect(status == 200 and saved["config"]["mass"] == 1.35, "robot configuration saved")
        status, job = client.call("POST", "/api/match", {"yellow": "esempio_attaccante", "blue": "esempio_attaccante",
                                                         "yellow_robot": "tre_ruote", "yellow2": "esempio_portiere",
                                                         "yellow2_robot": robots.STANDARD, "half": 15, "fast": True,
                                                         "telemetry": True})
        expect(status == 200, "match started")
        selftest_live(client, expect)
        job = client.wait()
        info = job["result"] or {}
        expect(job["state"] == "done" and info.get("state") == "finished",
               "match finished: %s %s" % (job["state"], job.get("error") or ""))
        status, poses = client.call("GET", "/api/match/poses?id=%s" % info.get("id"))
        expect(status == 200 and len(poses.get("t", [])) > 250 and poses["t"][-1] > 29
               and sorted(poses.get("robots", {})) == ["B1", "B2", "Y1", "Y2"]
               and any(e["event"] == "half_time" for e in poses.get("events", [])),
               "2D replay: %d poses up to %s s, events %s" % (len(poses.get("t", [])), (poses.get("t") or [None])[-1],
                                                              [e["event"] for e in poses.get("events", [])]))
        expect(isinstance(info.get("score"), dict), "final score %s" % info.get("score"))
        files = info.get("telemetry_files") or []
        expect(len(files) == 4, "4 telemetry files: %s" % files)
        status, cols = client.call("GET", "/api/telemetry/columns?file=%s/telemetry_yellow_1.csv" % info.get("id"))
        yellow_cols = cols.get("columns", []) if status == 200 else []
        expect("motor2_duty" in yellow_cols and "motor3_duty" not in yellow_cols,
               "yellow robot has the 3 wheels of its configuration")
        status, cols = client.call("GET", "/api/telemetry/columns?file=%s/telemetry_blue_1.csv" % info.get("id"))
        expect(status == 200 and "motor3_duty" in cols.get("columns", []), "blue robot has 4 wheels")
        status, cols = client.call("GET", "/api/telemetry/columns?file=%s/telemetry_yellow_2.csv" % info.get("id"))
        expect(status == 200 and "motor3_duty" in cols.get("columns", []), "yellow robot 2 has 4 wheels (standard)")
        team = [(r.get("sketch"), r.get("robot")) for r in (info.get("yellow") or {}).get("robots", [])]
        expect(team == [("esempio_attaccante", "tre_ruote"), ("esempio_portiere", robots.STANDARD)],
               "yellow robots in the match info: %s" % team)
        status, data = client.call("GET", "/api/telemetry/data?file=%s/telemetry_yellow_1.csv&cols=heading,ir0&points=300"
                                   % info.get("id"))
        expect(status == 200 and 0 < len(data["t"]) <= 300 and len(data["max"]["ir0"]) == len(data["t"]),
               "telemetry chart data (%s buckets of %s rows)" % (len(data.get("t", [])), data.get("rows")))
        # The referee restarts the controllers at half time: the log must keep the first half.
        span = data.get("range", [None, None])
        expect(span[0] is not None and span[0] < 1 and span[1] > 29, "telemetry covers both halves: %s s" % span)
        # A series of 2 short matches at the same time (fase 17): seeds, sides, poses, summary.
        status, job = client.call("POST", "/api/series", {"yellow": "esempio_squadra", "blue": "esempio_attaccante",
                                                          "matches": 2, "parallel": 2, "half": 10})
        expect(status == 200, "series started")
        job = client.wait()
        res = job["result"] or {}
        played = res.get("matches") or []
        expect(job["state"] == "done" and res.get("state") == "finished" and len(played) == 2,
               "series finished: %s %s, %d matches" % (job["state"], job.get("error") or "", len(played)))
        expect([(m.get("seed"), m.get("a_team")) for m in played] == [(1, "yellow"), (2, "blue")],
               "series seeds and sides: %s" % [(m.get("seed"), m.get("a_team")) for m in played])
        expect(all(m.get("possession_a") is not None for m in played), "possession from the poses of each match")
        expect(bool(res.get("summary")) and res["summary"].get("matches") == 2,
               "series summary: %s" % (res.get("summary") or {}).get("verdict_text"))
        selftest_drill(client, expect)
        selftest_tune(client, expect)
        status, job = client.call("POST", "/api/robot/check", {"name": "tre_ruote"})
        job = client.wait()
        res = job["result"] or {}
        expect(job["state"] == "done" and res.get("ok") and abs((res.get("mass") or 0) - 1.35) < 1e-6
               and 0 < (res.get("capture") or 0) <= 0.015,
               "rules check: ok, mass %s kg, diameter %s m, capture zone %s m" % (
                   res.get("mass"), res.get("diameter"), res.get("capture")))
        selftest_camera(client, app, st, expect)
        # The programs the team has on the robots stay out of the way, then go back.
        loaded = dict(app.loaded_programs())
        try:
            for robot in flash.ROBOTS:
                app.remember(robot, None)
            selftest_field(client, app, folder, expect)
            selftest_loaded_match(client, app, expect)
        finally:
            for robot in flash.ROBOTS:
                app.remember(robot, loaded.get(robot))
    finally:
        app.field_shutdown()
        server.shutdown()
        shutil.rmtree(folder)
    if problems:
        print("FAIL app selftest: %d problems" % len(problems))
        return 1
    print("PASS app selftest")
    return 0


def exit_on_signals():
    """Closing the terminal window (SIGHUP) or a kill (SIGTERM) ends the app as Ctrl+C does:
    main() then stops the test field and its programs and removes the contact file."""
    for name in ("SIGTERM", "SIGHUP"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), lambda *args: sys.exit(0))


def show_page(url, in_browser=False):
    """Opens the page: in a window of its own (app_window, build/app-window keeps its size) or,
    with --browser, in the default browser as before fase 27b."""
    if in_browser:
        webbrowser.open(url)
    else:
        app_window.open_app(url, os.path.join(ROOT, "build", "app-window"))


def running_app(root, path=None, timeout=2.0):
    """The address of an ICARO Sim already open on this project, or None.

    A second double click on the launcher then brings back the open app instead of starting
    another server on the next port (two apps would build and write the same files)."""
    try:
        with open(path or flash_app.contact_path(), encoding="utf-8") as f:
            info = files.load_json(f)
    except (OSError, ValueError):
        return None
    if not isinstance(info, dict):
        return None
    url, token, other = info.get("url"), info.get("token"), info.get("root")
    if not (isinstance(url, str) and url.startswith("http://127.0.0.1:") and isinstance(token, str)
            and isinstance(other, str) and os.path.realpath(other) == os.path.realpath(root)):
        return None
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    port = url.rsplit(":", 1)[1]  # the page's cookie (Handler.cookie_name) and the API key
    req = urllib.request.Request(url + "/api/job", headers={"X-Icaro-Token": token, "Cookie": "icaro_%s=%s" % (port, token)})
    try:
        with opener.open(req, timeout=timeout) as resp:
            if resp.status != 200:
                return None
    except (OSError, ValueError):
        return None
    return "%s/?t=%s" % (url, token)


def main(argv=None):
    p = argparse.ArgumentParser(description="I.C.A.RO Sim app.")
    p.add_argument("--port", type=int, default=None, help="port of the app (default %d or the next free one)" % PORT)
    p.add_argument("--new", action="store_true", help="start a new app even if one is already open on this project")
    p.add_argument("--no-browser", action="store_true", help="do not open the browser")
    p.add_argument("--browser", action="store_true",
                   help="open the app in the default browser instead of a window of its own")
    p.add_argument("--selftest", action="store_true", help="play a short match through the app and check it")
    args = p.parse_args(argv)
    if args.selftest:
        return selftest()
    if args.port is None and not args.new and not args.no_browser:
        url = running_app(ROOT)
        if url:
            print("ICARO Sim è già aperto: riapro la sua finestra (%s). Per un'altra app: --new." % url.split("/?")[0])
            show_page(url, args.browser)
            return 0
    match.sweep_worlds()  # of an app that was killed
    app = App()
    server = serve(app, PORT if args.port is None else args.port)
    url = url_of(server, app)
    try:
        flash_app.write_contact(server.server_address[1], app.token, app.root)
    except OSError as e:  # the editors' upload will not find the app; the rest works
        print("non riesco a scrivere %s: %s" % (flash_app.contact_path(), e))
    print("ICARO Sim: %s" % url)
    print("Lascia aperta questa finestra mentre usi l'app; chiudila (o premi Ctrl+C) per uscire.", flush=True)
    exit_on_signals()
    if not app.webview.available():  # fase 27a: the 3D view works offline from then on
        threading.Thread(target=app.webview.fetch_all, kwargs={"log": lambda *a: None}, daemon=True).start()
    if not args.no_browser:
        threading.Timer(0.5, show_page, [url, args.browser]).start()
    try:
        server.serve_forever()
    except (KeyboardInterrupt, SystemExit):
        pass
    finally:
        job = app.jobs.current
        if job is not None and job.state == "running":
            job.stop(wait=True)
        app.field_shutdown()
        flash_app.remove_contact()
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
