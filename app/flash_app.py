"""The virtual Teensy in the app: test field, flash and matches with the teams' programs
(docs/TEENSY_VIRTUALE.md §4, ROADMAP fase 14).

Test field: Webots runs worlds/campo_prova.wbt, whose four robots have controller "<extern>":
each one is a board on a USB cable. The app gives each one a program: the empty Teensy at
first, then the sketch a team loads from the page (Campo di prova tab) or the program an
editor uploads with tools/icaro_upload.py (POST /api/flash/<robot>). A program that ends by
itself (a crash, a wiring error) leaves the empty Teensy on its robot, so the simulation goes
on, and the page shows why it ended. The supervisor "campo" (controllers/campo_prova) puts
ball and robots back in place and says where they are.

Match: a team can play with the programs loaded on its robots (giallo1 and giallo2 are
"yellow 1" and "yellow 2"): their robots have controller "<extern>" and the app starts those
programs, again after the referee restarts them at half time; an upload during the match goes
to the match robot.

USB ports: one TCP port per robot (scripts/flash.py), opened once by the app and shared by the
test field and the matches, so the editor's Serial Monitor stays connected.

app/icaro_app.py mixes FieldMixin into its App and adds ROUTES to its own; FieldMixin uses
these App members: root, windows, jobs, build(), require_webots(), check_sketch(), logs().
The contact file (~/.icaro-sim/app.json) lets tools/icaro_upload.py find the app.
Python 3 standard library only.
"""

import collections
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time

APP_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(APP_DIR)
for _path in (os.path.join(ROOT, "scripts"), os.path.join(ROOT, "tools", "platformio"),
              os.path.join(ROOT, "tools", "arduino")):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import boards  # noqa: E402
import files  # noqa: E402
import flash  # noqa: E402
import icaro_arduino  # noqa: E402  (tools/arduino: the platform icaro:sim of the Arduino IDE)
import icaro_sim  # noqa: E402  (tools/platformio: the [env:sim] of PlatformIO)
import match  # noqa: E402
import robots as robot_configs  # noqa: E402
import run_trial  # noqa: E402
from sketches import UserError  # noqa: E402

FIELD_WORLD = "campo_prova.wbt"
FIELD_ROBOT = "campo"              # the supervisor robot of the world
EMPTY = "teensy_vuoto"             # controllers/teensy_vuoto: the board with no program
FROM_FIELD = "@campo"              # the "sketch" of a team that plays with the programs loaded on its robots
CONTROLS = {"switch": (0, 1), "push": (0, 1), "pot": (0, 1)}  # moved from the page (hal_sim.h halSimControl): range
PROGRAMS = os.path.join("campo", "programmi")  # in logs/: copies of the programs loaded
LIVE_DIR = os.path.join("campo", "dal_vivo")  # in logs/: live_<robot>.json, what each program reads and drives
MODEL_FILE = "robot.txt"           # in logs/campo/: the robot configuration of the test field
LOADED_FILE = "caricati.json"      # in PROGRAMS: the program each robot has, across app restarts
KEEP_PROGRAMS = 4                  # copies kept per robot (the loaded one among them)
WEBOTS_LINES = 300                 # lines of Webots output kept for the page
GUARD_S = 0.25                     # how often the programs are checked
START_TIMEOUT_S = 180              # Webots opens the world and announces its robots
CONNECT_TIMEOUT_S = 180            # a flash waits this long for a robot being opened
FLASH_CHECK_S = 1.0                # a program that ends this soon after a flash is reported
RETRIES = 3                        # a program ending this often in a row...
SANE_S = 5.0                       # ... each time within this many seconds of its start: not again
CONTACT_ENV = "ICARO_SIM_APP"      # path of the contact file, if not the usual one
LABEL = re.compile(r"[^A-Za-z0-9._ -]")
INI_BOARD = re.compile(r"^\s*board\s*=\s*(\S+)", re.M)
PIO_BACKUP = ".prima_di_icaro"     # platformio.ini as it was before the app first wrote [env:sim]
# Robot of the test field -> the same robot in a match (worlds/match_2v2.wbt).
MATCH_NAME = dict(zip(flash.ROBOTS, [match.ROBOT_NAMES[d] for d in match.TEAMS["yellow"] + match.TEAMS["blue"]]))
TEAM_ROBOTS = {"yellow": flash.ROBOTS[:2], "blue": flash.ROBOTS[2:]}


def contact_path(env=None):
    """~/.icaro-sim/app.json, where the editors' tools find the app (CONTACT_ENV first)."""
    env = os.environ if env is None else env
    return env.get(CONTACT_ENV) or os.path.join(os.path.expanduser("~"), ".icaro-sim", "app.json")


def write_contact(port, token, root, path=None):
    """Writes the contact file (readable only by this user): address and key of the app."""
    path = path or contact_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    info = {"url": "http://127.0.0.1:%d" % port, "porta": port, "token": token, "pid": os.getpid(), "root": root}
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(info, f)
    os.replace(tmp, path)
    return path


def remove_contact(path=None):
    """Removes the contact file if this app wrote it (another app may have opened since)."""
    path = path or contact_path()
    try:
        with open(path, encoding="utf-8") as f:
            mine = files.load_json(f).get("pid") == os.getpid()
    except (OSError, ValueError, AttributeError):
        return
    if mine:
        try:
            os.remove(path)
        except OSError:
            pass


def clean_label(text, fallback):
    text = LABEL.sub("", str(text or "")).strip()[:40]
    return text or fallback


def ini_board(text):
    """The virtual board for a platformio.ini: that of its first `board = teensy41` (or 40)
    line, Teensy 4.1 otherwise."""
    known = {b["id"]: b["macro"] for b in boards.boards()}
    for board in INI_BOARD.findall(text):
        if board in known:
            return known[board]
    return icaro_sim.DEFAULT_BOARD


def exe_name(name, windows=os.name == "nt"):
    return name + (".exe" if windows else "")


def open_usb_ports(numbers=None):
    """The USB ports of the robots, listening: {robot: UsbPort} on flash.usb_port(robot), or on
    numbers[robot] (0: any free port, for the tests). UserError if one is taken."""
    ports = {}
    for robot in flash.ROBOTS:
        port = flash.UsbPort(flash.usb_port(robot) if numbers is None else numbers[robot])
        try:
            port.listen()
        except OSError:
            for p in ports.values():
                p.close()
            raise UserError("la porta USB %d di %s è già in uso: c'è un'altra ICARO Sim aperta?" % (port.number, robot))
        ports[robot] = port
    return ports


class Robots:
    """The "<extern>" robots of one Webots, each a board on a USB cable (scripts/flash.py):
    the program each one runs, the one the team loaded (`loaded`), why the last one ended
    (`ended`). `ports`: robot name in the world -> its UsbPort. A program that ends is
    followed by next_program(); one that keeps ending at once is not started again."""

    off = "Webots è spento"

    def __init__(self, ports, home, empty):
        self.home = home
        self.empty_argv, self.empty_cwd = list(empty), os.path.dirname(empty[-1])
        self.boards = {name: flash.Board(name, home, None, cwd=self.empty_cwd, usb=port) for name, port in ports.items()}
        self.lock = threading.RLock()
        self.changed = threading.Condition(self.lock)
        self.loaded = {}     # robot -> (argv, label, cwd) the team loaded
        self.ended = {}      # robot -> the last program that ended by itself: label, exit code, errors
        self.failures = {}   # (robot, label) -> quick ends in a row
        self.proc = None     # Webots
        self.stopped = False
        self.end = None      # why it is off

    @property
    def running(self):
        return not self.stopped and self.proc is not None and self.proc.poll() is None

    def board(self, robot):
        if robot not in self.boards:
            raise UserError("robot sconosciuto: %r (sono %s)" % (robot, ", ".join(self.boards)))
        return self.boards[robot]

    def flash(self, robot, argv, label, cwd=None, timeout=CONNECT_TIMEOUT_S):
        """Loads `argv` on `robot` (from setup()), once Webots has announced it; returns the
        Program. UserError if Webots is off or the program cannot start."""
        board = self.board(robot)
        with self.changed:
            end = time.monotonic() + timeout
            while board.webots_port is None and not self.stopped and time.monotonic() < end:
                self.changed.wait(0.5)
            if not self.running:
                raise UserError(self.off)
            if board.webots_port is None:
                raise UserError("Webots non ha ancora aperto %s: riprova tra poco" % robot)
            self.loaded[robot] = (list(argv), label, cwd)
            self.ended.pop(robot, None)
            for key in [k for k in self.failures if k[0] == robot]:
                del self.failures[key]
            try:
                return board.flash(argv, label=label, cwd=cwd or self.empty_cwd)
            except OSError as e:
                self.loaded.pop(robot, None)
                raise UserError("%s non parte su questo computer: %s" % (label, e))

    def restart(self, robot):
        """The reset button of the board: the program the team loaded starts again."""
        argv, label, cwd = self.loaded.get(robot) or (self.empty_argv, EMPTY, None)
        return self.flash(robot, argv, label, cwd)

    def empty(self, robot):
        """The empty Teensy on `robot`: it stops."""
        program = self.flash(robot, self.empty_argv, EMPTY)
        self.loaded.pop(robot, None)
        return program

    def announced(self, robot, port):
        """Webots waits for a program on `robot` (its first announcement: what follows is the
        guard's job). False if the robot is not one of these boards."""
        if robot not in self.boards:
            return False
        board = self.boards[robot]
        first = board.webots_port is None
        board.webots_port = port
        if first and board.program is None:
            self._load(board, self.next_program(robot, None))
        return True

    def next_program(self, robot, ended):
        """(argv, label, cwd) to start on `robot` after `ended` (None at the start): the
        empty Teensy (test field)."""
        return self.empty_argv, EMPTY, None

    def notable(self, program, quick):
        """Whether the page should say that `program` ended (the empty Teensy only if broken)."""
        return program.label != EMPTY

    def _load(self, board, what):
        argv, label, cwd = what
        try:
            board.flash(argv, label=label, cwd=cwd or self.empty_cwd)
        except OSError as e:
            board.program = None
            self.ended[board.robot] = {"programma": label, "uscita": None, "errori": [str(e)]}
            self.failures[(board.robot, label)] = RETRIES

    def guard_boards(self):
        """One check of the programs (with the lock held): a program that ended is followed by
        next_program(), unless that one keeps ending at once (then the robot waits for a flash)."""
        if not self.running:
            return
        for name, board in self.boards.items():
            p = board.program
            if board.webots_port is None or (p is not None and p.running):
                continue
            if p is not None:
                quick = time.time() - p.started < SANE_S
                key = (name, p.label)
                self.failures[key] = self.failures.get(key, 0) + 1 if quick else 0
                if self.notable(p, quick) or self.failures[key] >= RETRIES:
                    self.ended[name] = {"programma": p.label, "uscita": p.exit_code, "errori": list(p.errors)[-20:],
                                        "dopo": round(time.time() - p.started, 1)}
            what = self.next_program(name, p)
            if self.failures.get((name, what[1]), 0) >= RETRIES:
                continue
            self._load(board, what)

    def robots_state(self):
        robots = []
        for name, board in self.boards.items():
            info = board.state()
            info.update({"collegato": board.webots_port is not None, "fine": self.ended.get(name),
                         "caricato": (self.loaded.get(name) or (None, None))[1]})
            robots.append(info)
        return robots

    def stop_boards(self):
        for board in self.boards.values():
            board.stop()


class Field(Robots):
    """One Webots with the test field: its robots (flash.ROBOTS), the supervisor and what they
    say. `cmd`: Webots; `empty`: argv of the empty Teensy; `supervisor`: argv of
    controllers/campo_prova; `ports`: {robot: UsbPort} (open_usb_ports()). `model`: the robot
    configuration on the field; `temporary`: a world file to remove at the end."""

    off = "il campo di prova è spento"

    def __init__(self, cmd, home, root, empty, supervisor, ports, model=robot_configs.STANDARD, temporary=None):
        super().__init__(ports, home, empty)
        self.model, self.temporary = model, temporary
        self.positions = {name: {} for name in ports}  # robot -> {"switch 0": value} moved from the page
        self.cmd, self.root = list(cmd), root
        self.supervisor_argv = list(supervisor)
        self.lines = collections.deque(maxlen=WEBOTS_LINES)
        self.supervisor = None
        self.supervisor_port = None
        self.supervisor_errors = collections.deque(maxlen=50)
        self.supervisor_failures = 0
        self.world = {}      # the last state of the supervisor: t, palla, robot
        self.buffer = b""
        self.started = None
        self.stream = None  # port of the 3D view streamed by Webots (fase 27a)
        # Every program writes what it reads and drives (flash.LIVE_ENV, hal_webots.cpp).
        self.live_dir = os.path.join(root, "logs", LIVE_DIR)
        for name, board in self.boards.items():
            board.live = os.path.join(self.live_dir, "live_%s.json" % name)
            board.controls = os.path.join(self.live_dir, "comandi_%s.txt" % name)

    # -- life
    def start(self):
        self.started = time.time()
        os.makedirs(self.live_dir, exist_ok=True)
        for board in self.boards.values():  # nothing from a field of before
            for path in (board.live, board.live + ".tmp", board.controls):
                try:
                    os.remove(path)
                except OSError:
                    pass
        try:
            self.proc = subprocess.Popen(self.cmd, cwd=self.root, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                         stderr=subprocess.STDOUT, start_new_session=True)
        except OSError as e:
            self.stopped, self.end = True, "Webots non parte: %s" % e
            self._forget_world()
            raise UserError(self.end)
        threading.Thread(target=self._read_webots, daemon=True).start()
        threading.Thread(target=self._guard, daemon=True).start()

    @property
    def ready(self):
        """Webots announced every robot and the supervisor."""
        return self.supervisor_port is not None and all(b.webots_port is not None for b in self.boards.values())

    def wait_ready(self, timeout, on_line=None):
        """Waits until every robot has a program; False if Webots ended or the time is up.
        on_line(text): the Webots lines meanwhile."""
        end, shown = time.monotonic() + timeout, 0
        with self.changed:
            while True:
                if on_line is not None:
                    lines = list(self.lines)
                    for line in lines[shown:]:
                        on_line(line)
                    shown = len(lines)
                if self.ready or not self.running or time.monotonic() >= end:
                    return self.ready and self.running
                self.changed.wait(0.5)

    def stop(self, why="spento dall'app"):
        """Ends the programs, the supervisor and Webots (the USB ports stay)."""
        with self.lock:
            if self.stopped:
                return
            self.stopped = True
            self.end = self.end or why
            self.changed.notify_all()
        self.stop_boards()
        if self.supervisor is not None:
            self.supervisor.stop()
        if self.proc is not None:
            run_trial.stop(self.proc)
        self._forget_world()

    def _forget_world(self):
        path, self.temporary = self.temporary, None
        if path:
            match.remove_world(path)

    def move_control(self, robot, kind, index, value):
        """A switch, a button or a potentiometer of `robot` in another position: the program
        reads the file again within 50 ms; a program loaded later finds it as it was left."""
        with self.lock:
            moved = self.positions[robot]
            moved["%s %d" % (kind, index)] = value
            text = "".join("%s %g\n" % kv for kv in sorted(moved.items()))
            files.write_whole(self.board(robot).controls, text)

    def place(self, command):
        """A command for the supervisor ({"palla": [x, y]}, {"robot": name}, {"tutto": true})."""
        with self.lock:
            if self.supervisor is None or not self.supervisor.running:
                raise UserError("il campo di prova non è pronto")
            self.supervisor.send((json.dumps(command) + "\n").encode("utf-8"))

    def state(self):
        with self.lock:
            robots = self.robots_state()
            for info in robots:
                info["posa"] = (self.world.get("robot") or {}).get(info["robot"])
            return {"acceso": self.running, "pronto": self.ready and self.running, "fine": self.end,
                    "da": round(time.time() - self.started, 1) if self.started else None,
                    "t": self.world.get("t"), "palla": self.world.get("palla"), "robot": robots,
                    "stream": self.stream if self.running else None, "modello": self.model,
                    "supervisore": list(self.supervisor_errors)[-10:], "webots": list(self.lines)[-40:]}

    def next_program(self, robot, ended):
        """At the start the program the robot had (`loaded`), the empty Teensy after an end."""
        if ended is None and robot in self.loaded:
            return self.loaded[robot]
        return self.empty_argv, EMPTY, None

    # -- threads
    def _read_webots(self):
        for raw in self.proc.stdout:
            line = raw.decode("utf-8", "replace").rstrip()
            announced = flash.extern_announced(line)
            with self.lock:
                self.lines.append(line)
                self.stream = self.stream or match.stream_port(line)
                if announced and not self.announced(announced[1], announced[0]) and announced[1] == FIELD_ROBOT:
                    if self.supervisor_port is None:
                        self.supervisor_port = announced[0]
                        self._start_supervisor()
                self.changed.notify_all()
        self.proc.stdout.close()
        self.proc.wait()
        with self.lock:
            if not self.stopped:
                self.end = "Webots è stato chiuso"
        self.stop()

    def _start_supervisor(self):
        env = flash.controller_env(self.home, self.supervisor_port, FIELD_ROBOT)
        env.pop(flash.USB_ENV, None)  # its stdout is the JSON state, not a Serial port
        self.buffer = b""
        try:
            self.supervisor = flash.Program(self.supervisor_argv, env, os.path.dirname(self.supervisor_argv[-1]),
                                            label=FIELD_ROBOT, on_output=self._supervisor_output)
        except OSError as e:
            self.supervisor_errors.append(str(e))
            self.supervisor_failures = RETRIES

    def _supervisor_output(self, data):
        self.buffer += data
        *lines, self.buffer = self.buffer.split(b"\n")
        for line in lines:
            try:
                msg = json.loads(line.decode("utf-8"))
            except ValueError:
                continue
            with self.lock:
                if "errore" in msg:
                    self.supervisor_errors.append(msg["errore"])
                else:
                    self.world = msg

    def _guard(self):
        """The programs (Robots.guard_boards) and the supervisor, which starts again."""
        while True:
            time.sleep(GUARD_S)
            dead = None
            with self.lock:
                if self.stopped:
                    return
                self.guard_boards()
                s = self.supervisor
                if s is not None and not s.running and self.supervisor_failures < RETRIES:
                    quick = time.time() - s.started < SANE_S
                    self.supervisor_failures = self.supervisor_failures + 1 if quick else 1
                    self.supervisor_errors.extend(list(s.errors)[-10:])
                    if self.supervisor_failures < RETRIES:
                        dead = s
                        self._start_supervisor()
            if dead is not None:
                dead.stop()  # its pipes; outside the lock, which its output thread may want


class MatchRobots(Robots):
    """The robots of a match whose team plays with the programs loaded on them: `programs`
    {match robot name: (argv, label, cwd) or None (the empty Teensy)}. match.play() runs
    Webots: give attach() its process (on_start) and feed() its lines (on_line). A program
    that ends (the referee restarts the robots at half time) starts again."""

    off = "la partita è finita"

    def __init__(self, ports, home, empty, programs):
        super().__init__(ports, home, empty)
        self.loaded = {name: tuple(p) for name, p in programs.items() if p}
        threading.Thread(target=self._guard, daemon=True).start()

    def attach(self, proc):
        with self.lock:
            self.proc = proc

    def feed(self, line):
        announced = flash.extern_announced(line)
        if announced:
            with self.lock:
                self.announced(announced[1], announced[0])
                self.changed.notify_all()

    def next_program(self, robot, ended):
        what = self.loaded.get(robot)
        if what is None or self.failures.get((robot, what[1]), 0) >= RETRIES:
            return self.empty_argv, EMPTY, None
        return what

    def notable(self, program, quick):
        # Ended at half time (exit status 0, after a while): the referee's restart, not news.
        return program.label != EMPTY and (quick or program.exit_code != 0)

    def stop(self, why="partita finita"):
        with self.lock:
            if self.stopped:
                return
            self.stopped, self.end = True, why
            self.changed.notify_all()
        self.stop_boards()

    def state(self):
        with self.lock:
            return {"acceso": self.running, "robot": self.robots_state()}

    def _guard(self):
        while True:
            time.sleep(GUARD_S)
            with self.lock:
                if self.stopped:
                    return
                self.guard_boards()


class FieldMixin:
    """Routes of the test field, of the flash and of the matches with the teams' programs
    (see the module docstring)."""

    field = None
    match_robots = None
    usb_numbers = None  # {robot: TCP port} instead of flash.usb_port() (the tests: 0, any free port)
    _usb = None
    _loaded = None
    _app_monitors = None
    _field_lock = threading.RLock()

    # -- shared state
    def usb_ports(self):
        """The USB ports of the robots, opened the first time (UserError if one is taken)."""
        with self._field_lock:
            if self._usb is None:
                self._usb = open_usb_ports(self.usb_numbers)
                self._app_monitors = set()
            return self._usb

    def loaded_programs(self):
        """{robot: (argv, label, cwd)} the program each robot has (logs/campo/programmi/caricati.json)."""
        with self._field_lock:
            if self._loaded is None:
                self._loaded = {}
                try:
                    with open(os.path.join(self.logs(), PROGRAMS, LOADED_FILE), encoding="utf-8") as f:
                        saved = files.load_json(f)
                    self._loaded = {r: (list(v["argv"]), v["label"], v.get("cwd")) for r, v in saved.items()
                                    if r in flash.ROBOTS and all(os.path.isfile(a) for a in v["argv"][:1])}
                except (OSError, ValueError, KeyError, TypeError, AttributeError):
                    pass
            return self._loaded

    def remember(self, robot, what):
        """The program `robot` has now (None: the empty Teensy), for the next field or match."""
        with self._field_lock:
            loaded = self.loaded_programs()
            if what is None:
                loaded.pop(robot, None)
            else:
                loaded[robot] = (list(what[0]), what[1], what[2])
            folder = os.path.join(self.logs(), PROGRAMS)
            os.makedirs(folder, exist_ok=True)
            data = {r: {"argv": a, "label": label, "cwd": cwd} for r, (a, label, cwd) in loaded.items()}
            files.write_whole(os.path.join(folder, LOADED_FILE), json.dumps(data, indent=1))

    def field_programs(self, windows=None):
        """argv of the empty Teensy and of the supervisor (UserError if not built)."""
        windows = self.windows if windows is None else windows
        empty = os.path.join(self.root, "controllers", EMPTY, exe_name(EMPTY, windows))
        supervisor = os.path.join(self.root, "controllers", "campo_prova", "campo_prova.py")
        if not os.path.isfile(empty):
            raise UserError("manca il Teensy vuoto (controllers/%s): premi Compila tutto e riprova" % EMPTY)
        return [empty], [sys.executable, supervisor]

    def field_model(self, name=None):
        """The robot configuration on the test field: `name` becomes the one, None: the last
        chosen (kept across app restarts: an editor's Upload opens the field by itself)."""
        path = os.path.join(self.logs(), "campo", MODEL_FILE)
        if name is None:
            try:
                with open(path, encoding="utf-8") as f:
                    name = f.read().strip()
            except (OSError, UnicodeDecodeError):
                name = ""
            return name if name in robot_configs.list_configs(self.robots_folder) else robot_configs.STANDARD
        os.makedirs(os.path.dirname(path), exist_ok=True)
        files.write_whole(path, name + "\n")
        return name

    def new_field(self, fast=False, stream=False):
        """stream (fase 27a): no Webots window, the 3D view inside the app. The four robots
        have the configuration field_model()."""
        webots = self.require_webots()
        empty, supervisor = self.field_programs()
        ports = self.usb_ports()
        path, temporary, model = os.path.join(self.root, "worlds", FIELD_WORLD), None, self.field_model()
        config = robot_configs.load_config(model, self.fields, self.robots_folder)
        if config:
            with open(path, encoding="utf-8") as f:
                world = robot_configs.set_fields(f.read(), config, self.fields)
            path = temporary = match.temporary_world(world, "campo", self.root)
        cmd = match.webots_command(webots, path, fast, stream=stream)
        cmd[-1:-1] = ["--extern-urls"]  # the robots waiting for a program, on stdout
        return Field(cmd, flash.webots_home(webots), self.root, empty, supervisor, ports, model, temporary)

    def field_on(self):
        field = self.field
        if field is None or not field.running:
            raise UserError("il campo di prova è spento: accendilo dalla scheda Campo di prova")
        return field

    def open_field(self, fast=False, stream=False):
        """Starts a test field if none is on (the programs the robots had go back on them);
        returns it, not yet ready."""
        with self._field_lock:
            if self.field is not None and self.field.running:
                return self.field
            # Not .running: that is False until match.play() has started Webots, and a field
            # opened meanwhile would take the same robots and USB ports.
            if self.match_robots is not None and not self.match_robots.stopped:
                raise UserError("c'è una partita con i programmi dei robot: aspetta che finisca")
            field = self.new_field(fast, stream)
            field.loaded.update(self.loaded_programs())
            field.start()
            self.field = field
            return field

    def stop_field(self):
        field = self.field
        if field is not None:
            field.stop()

    def field_shutdown(self):
        """At the end of the app: field, match robots and USB ports."""
        self.stop_field()
        robots = self.match_robots
        if robots is not None:
            robots.stop()
        with self._field_lock:
            ports, self._usb = self._usb, None
        for port in (ports or {}).values():
            port.close()

    def target(self, robot, open_field=False):
        """(robots, name) where a program for `robot` goes: the match that plays with it, or the
        test field (opened if `open_field`)."""
        robots = self.match_robots
        if robots is not None and not robots.stopped and MATCH_NAME[robot] in robots.boards:
            if not robots.running:
                raise UserError("la partita con i programmi dei robot sta partendo: riprova tra qualche secondo")
            return robots, MATCH_NAME[robot]
        return (self.open_field() if open_field else self.field_on()), robot

    # -- matches with the teams' programs
    def team_programs(self, teams):
        """{match robot name: program} for the teams that play with their robots' programs, and
        what the match info calls each team (UserError if a team has none)."""
        loaded = self.loaded_programs()
        programs, labels = {}, {}
        for team in teams:
            robots = TEAM_ROBOTS[team]
            if not any(r in loaded for r in robots):
                raise UserError("nessun programma su %s: caricali dalla scheda Campo di prova o con Upload "
                                "dall'editor" % " e ".join(robots))
            names = []
            for r in robots:
                programs[MATCH_NAME[r]] = loaded.get(r)
                names.append(loaded[r][1] if r in loaded else "fermo")
            labels[team] = "robot: " + (names[0] if names[0] == names[1] else " / ".join(names))
        return programs, labels

    def start_match_robots(self, programs, home, job):
        """The boards of a match's "<extern>" robots (the test field goes off first: same
        robots, same USB ports)."""
        if self.field is not None and self.field.running:
            job.log("== il campo di prova si spegne: i programmi dei robot vanno in partita")
            self.stop_field()
        empty, _ = self.field_programs()
        ports = self.usb_ports()
        byname = {MATCH_NAME[r]: ports[r] for r in flash.ROBOTS if MATCH_NAME[r] in programs}
        robots = MatchRobots(byname, home, empty, programs)
        self.match_robots = robots
        for name, what in programs.items():
            job.log("%s: %s" % (name, what[1] if what else "nessun programma (fermo)"))
        return robots

    # -- routes
    def field_state(self, query, body):
        state = self.field.state() if self.field is not None else {
            "acceso": False, "fine": None, "robot": [], "porte": {r: flash.usb_port(r) for r in flash.ROBOTS}}
        robots = self.match_robots
        state.setdefault("modello", self.field_model())
        state["partita"] = robots.state() if robots is not None and robots.running else None
        state["caricati"] = {r: what[1] for r, what in self.loaded_programs().items()}
        return state

    def field_start(self, query, body):
        turn_on = self.field_opener(body)

        def work(job):
            self.build(job, [EMPTY])
            return turn_on(job).state()

        return self.jobs.start("campo", "Campo di prova", work)

    def field_opener(self, body):
        """The part of a job that turns the test field on with the choices of the page ("fast",
        "view3d", "modello"), checked now: a function of the job, which returns the Field."""
        fast = bool(body.get("fast"))
        view3d = body.get("view3d") or "app"
        if view3d not in ("app", "window"):
            raise UserError("vista 3D sconosciuta: %s" % view3d)
        stream = view3d == "app" and not fast
        model = body.get("modello")
        if model is not None:
            robot_configs.load_config(model, self.fields, self.robots_folder)  # refused now, not in the job
            if self.field is None or not self.field.running:
                self.field_model(model)

        def turn_on(job):
            job.log("== campo di prova: Webots apre %s (robot %s)" % (FIELD_WORLD, self.field_model()))
            field = self.open_field(fast, stream)
            job.attach(field.proc)
            if not field.wait_ready(START_TIMEOUT_S, on_line=job.log):
                if not job.stopping:
                    field.stop("non si è acceso")
                raise UserError("il campo di prova non si è acceso: %s" % (field.end or "Webots non ha aperto i robot"))
            for board in field.boards.values():
                job.log("%s: %s, porta USB %d" % (board.robot, board.program.label if board.program else "-",
                                                  board.usb.number))
            return field

        return turn_on

    def field_stop(self, query, body):
        self.field_on().stop()
        return {"acceso": False}

    def field_robot(self, body):
        robot = body.get("robot")
        if robot not in flash.ROBOTS:
            raise UserError("robot sconosciuto: %r (sono %s)" % (robot, ", ".join(flash.ROBOTS)))
        return robot

    def keep_program(self, robot, source=None, data=None):
        """Copies a program into logs/campo/programmi/<robot>-<n>: the build of the sketch can
        go on while it runs, and an upload has a file. The oldest copies go."""
        folder = os.path.join(self.logs(), PROGRAMS)
        os.makedirs(folder, exist_ok=True)
        prefix = robot + "-"
        numbers = sorted(int(re.match(r"\d+", n[len(prefix):]).group()) for n in os.listdir(folder)
                         if n.startswith(prefix) and re.match(r"\d+", n[len(prefix):]))
        path = os.path.join(folder, exe_name(prefix + str((numbers[-1] if numbers else 0) + 1), self.windows))
        if source is not None:
            shutil.copyfile(source, path)
        else:
            with open(path, "wb") as f:
                f.write(data)
        os.chmod(path, 0o755)
        loaded = self.loaded_programs().get(robot)
        keep = os.path.normcase(os.path.abspath(loaded[0][0])) if loaded and loaded[0] else None
        for n in numbers[:max(0, len(numbers) + 1 - KEEP_PROGRAMS)]:
            old = os.path.join(folder, exe_name(prefix + str(n), self.windows))
            if keep and os.path.normcase(os.path.abspath(old)) == keep:
                continue  # the program the robot has: the next field or match loads it again
            try:
                os.remove(old)
            except OSError:  # still running (Windows), or gone
                pass
        return path

    def checked_flash(self, robot, argv, label, cwd=None, open_field=False):
        """Loads a team's program on `robot` (test field or match) and waits FLASH_CHECK_S: a
        program that ends at once is reported."""
        robots, name = self.target(robot, open_field)
        program = robots.flash(name, argv, label, cwd)
        end = time.monotonic() + FLASH_CHECK_S
        while program.running and time.monotonic() < end:
            time.sleep(0.05)
        if not program.running:
            program.wait_output(1)
            errors = list(program.errors)[-8:]
            raise UserError("%s è uscito subito (codice %s)%s" % (label, program.exit_code,
                                                                    ": " + " | ".join(errors) if errors else ""))
        self.remember(robot, (argv, label, cwd))  # for the next field or match: not one that ends at once
        return {"robot": robot, "programma": label, "porta": robots.boards[name].usb.number,
                "partita": robots is not self.field}

    def field_load(self, query, body):
        """A sketch of the project on a robot (job: build, then flash). "accendi" (the choices of
        field_start): a field that is off is turned on in between."""
        robot = self.field_robot(body)
        name = self.check_sketch(body.get("sketch"))
        turn_on, choices = None, body.get("accendi")
        try:
            self.target(robot)  # the field is on, or a match plays with this robot
        except UserError:
            if not isinstance(choices, dict) or self.match_robots is not None or (self.field is not None and self.field.running):
                raise
            turn_on = self.field_opener(choices)

        def work(job):
            self.build(job, [name] + ([EMPTY] if turn_on else []))
            if turn_on:
                turn_on(job)
            exe = os.path.join(self.root, "controllers", name, exe_name(name, self.windows))
            copy = self.keep_program(robot, source=exe)
            job.log("== %s su %s" % (name, robot))
            return self.checked_flash(robot, [copy], name, os.path.dirname(exe))

        return self.jobs.start("carica", "Carica %s su %s" % (name, robot), work)

    def flash_upload(self, query, data):
        """POST /api/flash/<robot>: the program an editor built (tools/icaro_upload.py). It goes
        to the match that plays with that robot, or to the test field (opened if off); it
        starts from setup()."""
        robot = (query.get("robot") or [""])[0]
        if robot not in flash.ROBOTS:
            raise UserError("robot sconosciuto: %r (sono %s)" % (robot, ", ".join(flash.ROBOTS)))
        if not data:
            raise UserError("il programma è vuoto")
        label = clean_label((query.get("label") or [""])[0], "programma")
        path = self.keep_program(robot, data=data)
        return self.checked_flash(robot, [path], label, open_field=True)

    def field_restart(self, query, body):
        robot = self.field_robot(body)
        robots, name = self.target(robot)
        program = robots.restart(name)
        return {"robot": robot, "programma": program.label}

    def field_empty(self, query, body):
        robot = self.field_robot(body)
        robots, name = self.target(robot)
        robots.empty(name)
        self.remember(robot, None)
        return {"robot": robot, "programma": EMPTY}

    def field_place(self, query, body):
        what = body.get("cosa")
        if what == "palla":
            pos = body.get("pos") or [0, 0]
            try:
                command = {"palla": [float(pos[0]), float(pos[1])]}
            except (TypeError, ValueError, IndexError):
                raise UserError("posizione della palla non valida")
        elif what == "robot":
            command = {"robot": self.field_robot(body)}
        elif what == "tutto":
            command = {"tutto": True}
        else:
            raise UserError("cosa rimettere a posto? palla, robot o tutto")
        self.field_on().place(command)
        return command

    def field_serial(self, query, body):
        """What the program of a robot wrote on its USB port after offset `since` (test field
        or match: the port is the same)."""
        robot = self.field_robot({"robot": (query.get("robot") or [""])[0]})
        try:
            since = int((query.get("since") or ["0"])[0])
        except ValueError:
            raise UserError("since non valido")
        port = self.usb_ports()[robot]
        data, offset = port.read(since)
        return {"robot": robot, "text": data.decode("utf-8", "replace"), "next": offset, "monitor": port.is_open}

    def field_live(self, query, body):
        """Sensors, actuators and pins of a robot of the test field as its program last wrote
        them (flash.LIVE_ENV): live None while there is nothing yet, `age` seconds since then."""
        robot = self.field_robot({"robot": (query.get("robot") or [""])[0]})
        field = self.field
        board = field.boards.get(robot) if field is not None and field.running else None
        if board is None or not board.live:
            return {"robot": robot, "acceso": False, "live": None, "age": None}
        try:
            with open(board.live, encoding="utf-8") as f:
                live = files.load_json(f)
            age = round(max(0.0, time.time() - os.path.getmtime(board.live)), 1)
        except (OSError, ValueError):
            live, age = None, None
        return {"robot": robot, "acceso": True, "live": live, "age": age}

    def field_control(self, query, body):
        """A control of a robot moved from the page: {robot, kind: switch|push|pot, n, value}."""
        robot, kind, n, value = self.field_robot(body), body.get("kind"), body.get("n"), body.get("value")
        if kind not in CONTROLS:
            raise UserError("comando sconosciuto: %r (sono %s)" % (kind, ", ".join(CONTROLS)))
        if isinstance(n, bool) or not isinstance(n, int) or not 0 <= n < boards.components.MAX_PINS:
            raise UserError("numero del comando non valido")
        lo, hi = CONTROLS[kind]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not lo <= value <= hi:
            raise UserError("il valore va da %d a %d" % (lo, hi))
        self.field_on().move_control(robot, kind, n, value)
        return {"robot": robot, "kind": kind, "n": n, "value": value}

    def field_type(self, query, body):
        robot = self.field_robot(body)
        text = body.get("text")
        if not isinstance(text, str):
            raise UserError("testo non valido")
        self.usb_ports()[robot].type(text.encode("utf-8"))
        return {"robot": robot, "sent": len(text)}

    def field_monitor(self, query, body):
        """The page's Serial view of a robot opens (open: true) or closes its port, like a
        Serial Monitor: while (!Serial) goes on."""
        robot = self.field_robot(body)
        port = self.usb_ports()[robot]
        opened = bool(body.get("open"))
        with self._field_lock:
            if opened != (robot in self._app_monitors):
                port.set_monitor(opened)
                (self._app_monitors.add if opened else self._app_monitors.discard)(robot)
        return {"robot": robot, "monitor": port.is_open}

    def field_platformio(self, query, body):
        """Collega PlatformIO: [env:sim] in the platformio.ini of a project (the robot's), so
        that its Upload goes to `robot` and its Monitor to that robot's USB port. The first
        time, the file as it was is kept next to it (platformio.ini.prima_di_icaro)."""
        robot = self.field_robot(body)
        folder = body.get("folder")
        if not isinstance(folder, str) or not folder.strip():
            raise UserError("scrivi la cartella del progetto PlatformIO (quella con platformio.ini)")
        folder = os.path.abspath(os.path.expanduser(folder.strip()))
        ini = os.path.join(folder, "platformio.ini")
        if not os.path.isfile(ini):
            raise UserError("in %s non c'è platformio.ini: scegli la cartella del progetto PlatformIO" % folder)
        webots = self.require_webots()
        with open(ini, encoding="utf-8") as f:
            text = f.read()
        port = self._usb[robot].number if self._usb is not None else flash.usb_port(robot)
        section = icaro_sim.platformio_env(self.root, flash.webots_home(webots), robot, port, ini_board(text))
        new = icaro_sim.set_env(text, section)
        if new != text:
            if not os.path.exists(ini + PIO_BACKUP):
                shutil.copyfile(ini, ini + PIO_BACKUP)
            with open(ini + ".tmp", "w", encoding="utf-8", newline="") as f:
                f.write(new)
            os.replace(ini + ".tmp", ini)
        return {"file": ini, "env": section, "robot": robot,
                "message": "%s: ambiente [env:%s] per %s (porta USB %d)" % (ini, icaro_sim.ENV_NAME, robot, port)}

    def arduino_state(self, sketchbook):
        installed = icaro_arduino.installed(sketchbook)
        try:
            current = installed == icaro_arduino.slash(self.root)
        except icaro_arduino.InstallError:
            current = False
        return {"sketchbook": sketchbook, "cartella": icaro_arduino.platform_folder(sketchbook),
                "installata": installed is not None, "aggiornata": installed is not None and current,
                "simulatore": installed}

    def field_arduino_state(self, query, body):
        """The sketchbook of the Arduino IDE of this computer (or `sketchbook`) and whether the
        platform icaro:sim is installed there, for this simulator folder."""
        sketchbook = (query.get("sketchbook") or [""])[0].strip()
        state = self.arduino_state(os.path.abspath(os.path.expanduser(sketchbook)) if sketchbook
                                   else icaro_arduino.find_sketchbook())
        state["rilevata"] = icaro_arduino.find_sketchbook()
        return state

    def field_arduino(self, query, body):
        """Installa per l'Arduino IDE: the platform icaro:sim in the sketchbook (that of the IDE
        if `sketchbook` is empty), with the paths of this computer (tools/arduino)."""
        sketchbook = body.get("sketchbook") or ""
        if not isinstance(sketchbook, str):
            raise UserError("sketchbook non valida")
        sketchbook = (os.path.abspath(os.path.expanduser(sketchbook.strip())) if sketchbook.strip()
                      else icaro_arduino.find_sketchbook())
        webots = self.require_webots()
        try:
            folder = icaro_arduino.install(sketchbook, flash.webots_home(webots), sys.executable, root=self.root)
        except icaro_arduino.InstallError as e:
            raise UserError(str(e))
        except OSError as e:
            raise UserError("non riesco a scrivere in %s: %s" % (sketchbook, e))
        state = self.arduino_state(sketchbook)
        state["message"] = ("Installata in %s. Riavvia l'Arduino IDE: scheda \"ICARO Sim · Teensy 4.1 (virtuale)\", "
                            "porta \"ICARO Sim · giallo 1\" (con il campo di prova aperto), poi Carica e Serial "
                            "Monitor." % folder)
        return state


ROUTES = {
    ("GET", "/api/campo"): "field_state",
    ("POST", "/api/campo/start"): "field_start",
    ("POST", "/api/campo/stop"): "field_stop",
    ("POST", "/api/campo/carica"): "field_load",
    ("POST", "/api/campo/riavvia"): "field_restart",
    ("POST", "/api/campo/svuota"): "field_empty",
    ("POST", "/api/campo/posto"): "field_place",
    ("GET", "/api/campo/serial"): "field_serial",
    ("GET", "/api/campo/live"): "field_live",
    ("POST", "/api/campo/serial"): "field_type",
    ("POST", "/api/campo/comando"): "field_control",
    ("POST", "/api/campo/monitor"): "field_monitor",
    ("POST", "/api/campo/platformio"): "field_platformio",
    ("GET", "/api/campo/arduino"): "field_arduino_state",
    ("POST", "/api/campo/arduino"): "field_arduino",
    ("POST", "/api/flash"): "flash_upload",  # /api/flash/<robot>: the robot comes in the query
}
RAW_BODY = ("/api/flash",)    # the program itself, not JSON
TOOL_ROUTES = ("/api/flash",)  # used by the editors' tools, not by the page
