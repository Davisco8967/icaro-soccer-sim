"""The test field of the virtual Teensy in the app (docs/TEENSY_VIRTUALE.md §4, ROADMAP fase 14).

Webots runs worlds/campo_prova.wbt, whose four robots have controller "<extern>": each one is
a board on a USB cable. The app gives each one a program: the empty Teensy at first, then the
sketch a team loads from the page (Campo tab) or the program an editor uploads with
tools/icaro_upload.py (POST /api/flash/<robot>). Their USB ports are TCP ports
(scripts/flash.py) for the Serial Monitor of the editors and for the page. The supervisor
"campo" (controllers/campo_prova) puts ball and robots back in place and says where they are.
A program that ends by itself (a crash, a wiring error) leaves the empty Teensy on its robot,
so the simulation goes on, and the page shows why it ended.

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
for _path in (os.path.join(ROOT, "scripts"), os.path.join(ROOT, "tools", "platformio")):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import boards  # noqa: E402
import flash  # noqa: E402
import icaro_sim  # noqa: E402  (tools/platformio: the [env:sim] of PlatformIO)
import match  # noqa: E402
import run_trial  # noqa: E402
from sketches import UserError  # noqa: E402

FIELD_WORLD = "campo_prova.wbt"
FIELD_ROBOT = "campo"              # the supervisor robot of the world
EMPTY = "teensy_vuoto"             # controllers/teensy_vuoto: the board with no program
PROGRAMS = os.path.join("campo", "programmi")  # in logs/: copies of the programs loaded
KEEP_PROGRAMS = 4                  # copies kept per robot (the running one among them)
WEBOTS_LINES = 300                 # lines of Webots output kept for the page
GUARD_S = 0.25                     # how often the field checks its programs
START_TIMEOUT_S = 180              # Webots opens the world and announces its robots
CONNECT_TIMEOUT_S = 180            # a flash waits this long for a field being opened
FLASH_CHECK_S = 1.0                # a program that ends this soon after a flash is reported
EMPTY_RETRIES = 3                  # the empty Teensy dying this often in a row: something is broken
EMPTY_SANE_S = 5.0                 # ... each time within this many seconds of its start
CONTACT_ENV = "ICARO_SIM_APP"      # path of the contact file, if not the usual one
LABEL = re.compile(r"[^A-Za-z0-9._ -]")
INI_BOARD = re.compile(r"^\s*board\s*=\s*(\S+)", re.M)
PIO_BACKUP = ".prima_di_icaro"     # platformio.ini as it was before the app first wrote [env:sim]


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
            mine = json.load(f).get("pid") == os.getpid()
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


class Field:
    """One Webots with the test field: the boards of its robots, their programs, the
    supervisor and what they say. `cmd`: Webots; `empty`: argv of the empty Teensy;
    `supervisor`: argv of controllers/campo_prova; `usb_numbers`: robot -> TCP port (0: any
    free port, for the tests), flash.usb_port() otherwise."""

    def __init__(self, cmd, home, root, empty, supervisor, usb_numbers=None):
        self.cmd, self.home, self.root = list(cmd), home, root
        self.empty_argv, self.supervisor_argv = list(empty), list(supervisor)
        self.empty_cwd = os.path.dirname(empty[-1])
        usb_numbers = usb_numbers or {}
        self.boards = {r: flash.Board(r, home, None, cwd=self.empty_cwd, usb_number=usb_numbers.get(r))
                       for r in flash.ROBOTS}
        self.lock = threading.RLock()
        self.changed = threading.Condition(self.lock)
        self.lines = collections.deque(maxlen=WEBOTS_LINES)
        self.loaded = {}     # robot -> (argv, label, cwd) the team loaded last (riavvia loads it again)
        self.ended = {}      # robot -> the last program that ended by itself: label, exit code, errors
        self.failures = {}   # robot -> times in a row the empty Teensy ended by itself
        self.supervisor = None
        self.supervisor_port = None
        self.supervisor_errors = collections.deque(maxlen=50)
        self.supervisor_failures = 0
        self.world = {}      # the last state of the supervisor: t, palla, robot
        self.buffer = b""
        self.proc = None
        self.started = None
        self.stopped = False
        self.end = None      # why the field is off

    # -- life
    def start(self):
        """Opens the USB ports and Webots (UserError if a port is taken)."""
        opened = []
        try:
            for board in self.boards.values():
                board.usb.listen()
                opened.append(board)
        except OSError:
            for b in opened:
                b.usb.close()
            raise UserError("la porta USB %d di %s è già in uso: c'è un'altra ICARO Sim aperta?"
                            % (board.usb.number, board.robot))
        self.started = time.time()
        try:
            self.proc = subprocess.Popen(self.cmd, cwd=self.root, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                         stderr=subprocess.STDOUT, start_new_session=True)
        except OSError as e:
            self.close()
            raise UserError("Webots non parte: %s" % e)
        threading.Thread(target=self._read_webots, daemon=True).start()
        threading.Thread(target=self._guard, daemon=True).start()

    @property
    def running(self):
        return not self.stopped and self.proc is not None and self.proc.poll() is None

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
        """Ends the programs, the supervisor and Webots; closes the USB ports."""
        with self.lock:
            if self.stopped:
                return
            self.stopped = True
            self.end = self.end or why
            self.changed.notify_all()
        for board in self.boards.values():
            board.stop()
        if self.supervisor is not None:
            self.supervisor.stop()
        if self.proc is not None:
            run_trial.stop(self.proc)
        self.close()

    def close(self):
        for board in self.boards.values():
            board.close()

    # -- programs
    def board(self, robot):
        if robot not in self.boards:
            raise UserError("robot sconosciuto: %r (sono %s)" % (robot, ", ".join(flash.ROBOTS)))
        return self.boards[robot]

    def flash(self, robot, argv, label, cwd=None, timeout=CONNECT_TIMEOUT_S):
        """Loads `argv` on `robot` (from setup()), once Webots has announced it; returns the
        Program. UserError if the field is off or the program cannot start."""
        board = self.board(robot)
        with self.changed:
            end = time.monotonic() + timeout
            while board.webots_port is None and self.running and time.monotonic() < end:
                self.changed.wait(0.5)
            if not self.running:
                raise UserError("il campo di prova è spento")
            if board.webots_port is None:
                raise UserError("Webots non ha ancora aperto %s: riprova tra poco" % robot)
            try:
                program = board.flash(argv, label=label, cwd=cwd or self.empty_cwd)
            except OSError as e:
                raise UserError("%s non parte su questo computer: %s" % (label, e))
            self.loaded[robot] = (list(argv), label, cwd)
            self.ended.pop(robot, None)
            self.failures.pop(robot, None)
            return program

    def restart(self, robot):
        """The reset button of the board: the program the team loaded starts again."""
        argv, label, cwd = self.loaded.get(robot) or (self.empty_argv, EMPTY, None)
        return self.flash(robot, argv, label, cwd)

    def empty(self, robot):
        """The empty Teensy on `robot`: it stops."""
        program = self.flash(robot, self.empty_argv, EMPTY)
        self.loaded.pop(robot, None)
        return program

    def place(self, command):
        """A command for the supervisor ({"palla": [x, y]}, {"robot": name}, {"tutto": true})."""
        with self.lock:
            if self.supervisor is None or not self.supervisor.running:
                raise UserError("il campo di prova non è pronto")
            self.supervisor.send((json.dumps(command) + "\n").encode("utf-8"))

    # -- state
    def state(self):
        with self.lock:
            robots = []
            for name, board in self.boards.items():
                info = board.state()
                info.update({"collegato": board.webots_port is not None, "fine": self.ended.get(name),
                             "caricato": (self.loaded.get(name) or (None, None))[1],
                             "posa": (self.world.get("robot") or {}).get(name)})
                robots.append(info)
            return {"acceso": self.running, "pronto": self.ready and self.running, "fine": self.end,
                    "da": round(time.time() - self.started, 1) if self.started else None,
                    "t": self.world.get("t"), "palla": self.world.get("palla"), "robot": robots,
                    "supervisore": list(self.supervisor_errors)[-10:], "webots": list(self.lines)[-40:]}

    # -- threads
    def _read_webots(self):
        for raw in self.proc.stdout:
            line = raw.decode("utf-8", "replace").rstrip()
            announced = flash.extern_announced(line)
            with self.lock:
                self.lines.append(line)
                if announced:
                    self._announced(announced[1], announced[0])
                self.changed.notify_all()
        self.proc.stdout.close()
        self.proc.wait()
        with self.lock:
            if not self.stopped:
                self.end = "Webots è stato chiuso"
        self.stop()

    def _announced(self, robot, port):
        """Webots waits for a program on `robot`: the empty Teensy (or the supervisor) goes."""
        if robot in self.boards:
            board = self.boards[robot]
            first = board.webots_port is None
            board.webots_port = port
            if first and board.program is None:
                self._load_empty(board)
        elif robot == FIELD_ROBOT and self.supervisor_port is None:
            self.supervisor_port = port
            self._start_supervisor()

    def _load_empty(self, board):
        try:
            board.flash(self.empty_argv, label=EMPTY, cwd=self.empty_cwd)
        except OSError as e:
            self.ended[board.robot] = {"programma": EMPTY, "uscita": None, "errori": [str(e)]}
            self.failures[board.robot] = EMPTY_RETRIES

    def _start_supervisor(self):
        env = flash.controller_env(self.home, self.supervisor_port, FIELD_ROBOT)
        env.pop(flash.USB_ENV, None)  # its stdout is the JSON state, not a Serial port
        self.buffer = b""
        try:
            self.supervisor = flash.Program(self.supervisor_argv, env, os.path.dirname(self.supervisor_argv[-1]),
                                            label=FIELD_ROBOT, on_output=self._supervisor_output)
        except OSError as e:
            self.supervisor_errors.append(str(e))
            self.supervisor_failures = EMPTY_RETRIES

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
        """A program that ended by itself leaves the empty Teensy on its robot (the
        simulation waits for every "<extern>" robot); the supervisor starts again."""
        while True:
            time.sleep(GUARD_S)
            dead = None
            with self.lock:
                if self.stopped:
                    return
                for name, board in self.boards.items():
                    p = board.program
                    if board.webots_port is None or (p is not None and p.running):
                        continue
                    if self.failures.get(name, 0) >= EMPTY_RETRIES:
                        continue  # the empty Teensy does not start: the robot waits for a flash
                    if p is not None and p.label == EMPTY:
                        quick = time.time() - p.started < EMPTY_SANE_S
                        self.failures[name] = self.failures.get(name, 0) + 1 if quick else 1
                    if p is not None and (p.label != EMPTY or self.failures.get(name, 0) >= EMPTY_RETRIES):
                        self.ended[name] = {"programma": p.label, "uscita": p.exit_code, "errori": list(p.errors)[-20:],
                                            "dopo": round(time.time() - p.started, 1)}
                    if self.failures.get(name, 0) < EMPTY_RETRIES:
                        self._load_empty(board)
                s = self.supervisor
                if s is not None and not s.running and self.supervisor_failures < EMPTY_RETRIES:
                    quick = time.time() - s.started < EMPTY_SANE_S
                    self.supervisor_failures = self.supervisor_failures + 1 if quick else 1
                    self.supervisor_errors.extend(list(s.errors)[-10:])
                    if self.supervisor_failures < EMPTY_RETRIES:
                        dead = s
                        self._start_supervisor()
            if dead is not None:
                dead.stop()  # its pipes; outside the lock, which its output thread may want


class FieldMixin:
    """Routes of the test field and of the flash (see the module docstring)."""

    field = None
    _field_lock = threading.Lock()
    _field_monitors = None

    def field_programs(self, windows=None):
        """argv of the empty Teensy and of the supervisor (UserError if not built)."""
        windows = self.windows if windows is None else windows
        empty = os.path.join(self.root, "controllers", EMPTY, exe_name(EMPTY, windows))
        supervisor = os.path.join(self.root, "controllers", "campo_prova", "campo_prova.py")
        if not os.path.isfile(empty):
            raise UserError("manca il Teensy vuoto (controllers/%s): premi Compila tutto e riprova" % EMPTY)
        return [empty], [sys.executable, supervisor]

    def new_field(self, fast=False):
        webots = self.require_webots()
        empty, supervisor = self.field_programs()
        cmd = match.webots_command(webots, os.path.join(self.root, "worlds", FIELD_WORLD), fast)
        cmd[-1:-1] = ["--extern-urls"]  # the robots waiting for a program, on stdout
        return Field(cmd, flash.webots_home(webots), self.root, empty, supervisor)

    def field_on(self):
        field = self.field
        if field is None or not field.running:
            raise UserError("il campo di prova è spento: accendilo dalla scheda Campo")
        return field

    def open_field(self, fast=False):
        """Starts a test field if none is on; returns it (not yet ready)."""
        with self._field_lock:
            if self.field is not None and self.field.running:
                return self.field
            field = self.new_field(fast)
            field.start()
            self.field, self._field_monitors = field, set()
            return field

    def field_shutdown(self):
        field = self.field
        if field is not None:
            field.stop()

    # -- routes
    def field_state(self, query, body):
        if self.field is None:
            return {"acceso": False, "fine": None, "robot": [], "porte": {r: flash.usb_port(r) for r in flash.ROBOTS}}
        return self.field.state()

    def field_start(self, query, body):
        fast = bool(body.get("fast"))

        def work(job):
            self.build(job, [EMPTY])
            job.log("== campo di prova: Webots apre %s" % FIELD_WORLD)
            field = self.open_field(fast)
            job.attach(field.proc)
            if not field.wait_ready(START_TIMEOUT_S, on_line=job.log):
                if not job.stopping:
                    field.stop("non si è acceso")
                raise UserError("il campo di prova non si è acceso: %s" % (field.end or "Webots non ha aperto i robot"))
            for board in field.boards.values():
                job.log("%s: porta USB %d" % (board.robot, board.usb.number))
            return field.state()

        return self.jobs.start("campo", "Campo di prova", work)

    def field_stop(self, query, body):
        self.field_on().stop()
        return {"acceso": False}

    def field_robot(self, body):
        robot = body.get("robot")
        if robot not in flash.ROBOTS:
            raise UserError("robot sconosciuto: %r" % (robot,))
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
        for n in numbers[:max(0, len(numbers) + 1 - KEEP_PROGRAMS)]:
            try:
                os.remove(os.path.join(folder, exe_name(prefix + str(n), self.windows)))
            except OSError:  # still running (Windows), or gone
                pass
        return path

    def checked_flash(self, field, robot, argv, label, cwd=None):
        """Flashes and waits FLASH_CHECK_S: a program that ends at once is reported."""
        program = field.flash(robot, argv, label, cwd)
        end = time.monotonic() + FLASH_CHECK_S
        while program.running and time.monotonic() < end:
            time.sleep(0.05)
        if not program.running:
            program.wait_output(1)
            errors = list(program.errors)[-8:]
            raise UserError("%s è uscito subito (codice %s)%s" % (label, program.exit_code,
                                                                    ": " + " | ".join(errors) if errors else ""))
        return {"robot": robot, "programma": label, "porta": field.boards[robot].usb.number}

    def field_load(self, query, body):
        """A sketch of the project on a robot of the field (job: build, then flash)."""
        robot = self.field_robot(body)
        name = self.check_sketch(body.get("sketch"))
        field = self.field_on()

        def work(job):
            self.build(job, [name])
            exe = os.path.join(self.root, "controllers", name, exe_name(name, self.windows))
            copy = self.keep_program(robot, source=exe)
            job.log("== %s su %s" % (name, robot))
            return self.checked_flash(field, robot, [copy], name, os.path.dirname(exe))

        return self.jobs.start("carica", "Carica %s su %s" % (name, robot), work)

    def flash_upload(self, query, data):
        """POST /api/flash/<robot>: the program an editor built (tools/icaro_upload.py). The
        field opens if it is off; the program starts from setup() on the robot."""
        robot = (query.get("robot") or [""])[0]
        if robot not in flash.ROBOTS:
            raise UserError("robot sconosciuto: %r (sono %s)" % (robot, ", ".join(flash.ROBOTS)))
        if not data:
            raise UserError("il programma è vuoto")
        label = clean_label((query.get("label") or [""])[0], "programma")
        field = self.open_field()
        path = self.keep_program(robot, data=data)
        return self.checked_flash(field, robot, [path], label)

    def field_restart(self, query, body):
        robot = self.field_robot(body)
        program = self.field_on().restart(robot)
        return {"robot": robot, "programma": program.label}

    def field_empty(self, query, body):
        robot = self.field_robot(body)
        self.field_on().empty(robot)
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
        """What the program of a robot wrote on its USB port after offset `since`."""
        robot = self.field_robot({"robot": (query.get("robot") or [""])[0]})
        try:
            since = int((query.get("since") or ["0"])[0])
        except ValueError:
            raise UserError("since non valido")
        board = self.field_on().board(robot)
        data, offset = board.usb.read(since)
        return {"robot": robot, "text": data.decode("utf-8", "replace"), "next": offset, "monitor": board.usb.is_open}

    def field_type(self, query, body):
        robot = self.field_robot(body)
        text = body.get("text")
        if not isinstance(text, str):
            raise UserError("testo non valido")
        self.field_on().board(robot).usb.type(text.encode("utf-8"))
        return {"robot": robot, "sent": len(text)}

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
        field = self.field
        port = field.boards[robot].usb.number if field is not None and field.running else flash.usb_port(robot)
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

    def field_monitor(self, query, body):
        """The page's Serial view of a robot opens (open: true) or closes the port, like a
        Serial Monitor: while (!Serial) goes on."""
        robot = self.field_robot(body)
        field = self.field_on()
        opened = bool(body.get("open"))
        with self._field_lock:
            if opened != (robot in self._field_monitors):
                field.board(robot).usb.set_monitor(opened)
                (self._field_monitors.add if opened else self._field_monitors.discard)(robot)
        return {"robot": robot, "monitor": field.board(robot).usb.is_open}


ROUTES = {
    ("GET", "/api/campo"): "field_state",
    ("POST", "/api/campo/start"): "field_start",
    ("POST", "/api/campo/stop"): "field_stop",
    ("POST", "/api/campo/carica"): "field_load",
    ("POST", "/api/campo/riavvia"): "field_restart",
    ("POST", "/api/campo/svuota"): "field_empty",
    ("POST", "/api/campo/posto"): "field_place",
    ("GET", "/api/campo/serial"): "field_serial",
    ("POST", "/api/campo/serial"): "field_type",
    ("POST", "/api/campo/monitor"): "field_monitor",
    ("POST", "/api/campo/platformio"): "field_platformio",
    ("POST", "/api/flash"): "flash_upload",  # /api/flash/<robot>: the robot comes in the query
}
RAW_BODY = ("/api/flash",)    # the program itself, not JSON
TOOL_ROUTES = ("/api/flash",)  # used by the editors' tools, not by the page
