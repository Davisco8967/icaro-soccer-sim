#!/usr/bin/env python3
"""Programs on the robots of the virtual Teensy (docs/TEENSY_VIRTUALE.md §4, ROADMAP fase 14).

A robot with controller "<extern>" is a board on a USB cable: flashing it stops the program it
runs and starts another one, while Webots goes on (the simulation waits, without moving, until
the new program is connected). The USB port of each robot is a TCP server on 127.0.0.1 that
the editors' Serial Monitor connects to (PlatformIO: monitor_port = socket://localhost:<port>);
the program sees it on its stdin and stdout (libraries/arduino_sim/usb_link.h). The port stays
when the program changes, as the editor keeps the port of a Teensy across uploads.

Used by the app (app/flash_app.py) and by the world test_flash. Python 3 standard library only.
"""

import collections
import ntpath
import os
import posixpath
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.parse

USB_PORT_BASE = 8650  # [knob] TCP port of the USB port of robot n: USB_PORT_BASE + n (giallo1 = 8651).
ROBOTS = ("giallo1", "giallo2", "blu1", "blu2")
# app -> program framing (usb_link.h): 0xFF starts a command.
ESCAPE = b"\xff"
PORT_OPEN = b"\xff\x01"
PORT_CLOSED = b"\xff\x00"
HISTORY = 64 * 1024   # bytes of output kept for the app's Serial view
STDERR_LINES = 200    # lines of the program's stderr kept for the app
SEND_TIMEOUT_S = 2.0  # a Serial Monitor that does not read for this long is dropped
# Webots --extern-urls, for each "<extern>" robot waiting for a program (at the start, and
# again when its program ended or the referee restarted it): its port and the robot name,
# URL-encoded ("ipc://1234/yellow%201"). On stdout with or without a window; the INFO line
# that says the same may go only to the console of the window.
EXTERN_URL = re.compile(r"^ipc://(\d+)/(.+?)\s*$")
DEFAULT_WEBOTS_PORT = 1234
USB_ENV = "ICARO_USB_SERIAL"  # "stdio": Serial is the USB port on stdin and stdout (usb_link.cpp)
CONTROLS_ENV = "ICARO_CONTROLS"  # file with the switches, buttons and potentiometers moved in the app
LIVE_ENV = "ICARO_LIVE"  # file the HAL rewrites with sensors, actuators and pins (hal_webots.cpp)


def usb_port(robot, base=USB_PORT_BASE):
    """TCP port of the USB port of `robot` (one of ROBOTS)."""
    return base + 1 + ROBOTS.index(robot)


def escape(data):
    """Bytes typed in a Serial Monitor, as the program reads them (0xFF doubled)."""
    return data.replace(ESCAPE, ESCAPE + ESCAPE)


def webots_home(webots, env=None):
    """Installation folder of Webots from the path of its executable (WEBOTS_HOME first):
    Webots.app on macOS, the folder above msys64 on Windows, the folder of `webots` on Linux."""
    env = os.environ if env is None else env
    if env.get("WEBOTS_HOME"):
        return env["WEBOTS_HOME"]
    path = webots.replace("\\", "/")
    lower = path.lower().split("/")
    if lower[-3:-1] == ["contents", "macos"]:
        up = 3
    elif lower[-4:-1] == ["msys64", "ucrt64", "bin"]:
        up = 4
    else:
        up = 1
    for _ in range(up):
        path = posixpath.dirname(path)
    return path.replace("/", "\\") if "\\" in webots else path


def controller_lib(home, platform=sys.platform):
    """Folder of the controller libraries of Webots (libController, CppController, python/)."""
    path = ntpath if platform == "win32" else posixpath  # that platform's paths, from any computer
    if platform == "darwin":
        return path.join(home, "Contents", "lib", "controller")
    return path.join(home, "lib", "controller")


def controller_env(home, webots_port, robot, base=None, platform=sys.platform):
    """Environment of a program that drives `robot` (controller "<extern>") of the Webots on
    `webots_port`, as webots-controller would set it, with the app's USB port. The WEBOTS_*
    variables of the caller go: a controller started by Webots (test_flash) has its own
    robot name there."""
    base = os.environ if base is None else base
    env = {k: v for k, v in base.items() if not k.upper().startswith("WEBOTS_")}
    lib = controller_lib(home, platform)
    sep = ";" if platform == "win32" else ":"

    def prepend(name, *folders):
        old = env.get(name)
        env[name] = sep.join(list(folders) + ([old] if old else []))

    env["WEBOTS_HOME"] = home
    env["WEBOTS_CONTROLLER_URL"] = "ipc://%d/%s" % (webots_port, robot)
    env[USB_ENV] = "stdio"
    env["PYTHONIOENCODING"] = "UTF-8"
    path = ntpath if platform == "win32" else posixpath
    prepend("PYTHONPATH", path.join(lib, "python"))
    if platform == "win32":
        # As webots-controller of R2027a (src/controller/launcher/webots_controller.c): the
        # runtime DLLs of g++ (libstdc++-6.dll ...) are in ucrt64\bin\cpp, without them the
        # program exits at once with 0xC0000135 (DLL not found).
        mingw = path.join(home, "msys64", "ucrt64", "bin")
        prepend("PATH", lib, mingw, path.join(mingw, "cpp"))
    elif platform == "darwin":
        prepend("DYLD_LIBRARY_PATH", lib)
    else:
        prepend("LD_LIBRARY_PATH", lib)
    return env


def extern_announced(line):
    """(Webots port, robot name) if Webots waits for a program on that robot, else None."""
    m = EXTERN_URL.match(line)
    return (int(m.group(1)), urllib.parse.unquote(m.group(2))) if m else None


def webots_port_of(env=None):
    """Port of the Webots that started this controller (WEBOTS_INSTANCE_PATH ends with it)."""
    env = os.environ if env is None else env
    parts = [p for p in re.split(r"[\\/]", env.get("WEBOTS_INSTANCE_PATH", "")) if p]
    if parts and parts[-1].isdigit():
        return int(parts[-1])
    return DEFAULT_WEBOTS_PORT


def no_window():
    """Popen options: no console window for each program on Windows."""
    if sys.platform == "win32":
        return {"creationflags": subprocess.CREATE_NO_WINDOW}
    return {}


class UsbPort:
    """USB port of one robot: TCP server on 127.0.0.1:`number` for the Serial Monitors, the
    last output for the app, and the state of the port (open while a monitor is connected)."""

    def __init__(self, number, history=HISTORY):
        self.number = number
        self.lock = threading.RLock()
        self.clients = []
        self.monitors = 0  # the app's own Serial view, when it is open
        self.history = bytearray()
        self.keep = history
        self.written = 0  # bytes ever written: offsets for read()
        self.program = None
        self.server = None

    def listen(self):
        """Opens the TCP port (OSError if another program has it; 0: any free port)."""
        self.server = socket.create_server(("127.0.0.1", self.number))
        self.number = self.server.getsockname()[1]
        threading.Thread(target=self._accept, args=(self.server,), daemon=True).start()

    def close(self):
        with self.lock:
            server, self.server = self.server, None
            clients, self.clients = self.clients, []
        for s in [server] + clients:
            if s is not None:
                try:
                    s.close()
                except OSError:
                    pass

    @property
    def is_open(self):
        return bool(self.clients) or self.monitors > 0

    def attach(self, program):
        """`program` is now on the port: it starts with the port closed, as a board that
        boots, and hears at once if a monitor is connected."""
        with self.lock:
            self.program = program
            if self.is_open:
                program.send(PORT_OPEN)

    def set_monitor(self, opened):
        """The app's Serial view opened (True) or closed (False)."""
        with self.lock:
            was = self.is_open
            self.monitors = max(0, self.monitors + (1 if opened else -1))
            self._changed(was)

    def type(self, data):
        """Bytes typed in a Serial Monitor (or in the app) go to the program."""
        with self.lock:
            if self.program is not None and data:
                self.program.send(escape(data))

    def output(self, data):
        """Bytes the program wrote: to every monitor, and kept for the app."""
        with self.lock:
            self.history += data
            if len(self.history) > self.keep:
                del self.history[:len(self.history) - self.keep]
            self.written += len(data)
            for conn in list(self.clients):
                try:
                    conn.sendall(data)
                except OSError:  # the monitor is gone or stuck: its reader removes it
                    self._drop(conn)

    def read(self, since=0):
        """(bytes written after offset `since`, new offset): what the app's view adds."""
        with self.lock:
            first = self.written - len(self.history)
            start = max(since, first) - first
            return bytes(self.history[start:]), self.written

    def _changed(self, was):
        if was != self.is_open and self.program is not None:
            self.program.send(PORT_OPEN if self.is_open else PORT_CLOSED)

    def _drop(self, conn):
        with self.lock:
            was = self.is_open
            if conn in self.clients:
                self.clients.remove(conn)
            self._changed(was)
        try:
            conn.close()
        except OSError:
            pass

    def _accept(self, server):
        while True:
            try:
                conn, _ = server.accept()
            except OSError:
                return  # closed
            conn.settimeout(SEND_TIMEOUT_S)
            with self.lock:
                if self.server is not server:
                    conn.close()
                    return
                was = self.is_open
                self.clients.append(conn)
                self._changed(was)
            threading.Thread(target=self._client, args=(conn,), daemon=True).start()

    def _client(self, conn):
        try:
            while True:
                try:
                    data = conn.recv(4096)
                except socket.timeout:
                    continue
                if not data:
                    break
                self.type(data)
        except OSError:
            pass
        self._drop(conn)


class Program:
    """A program running on a robot: stdout goes to the USB port (or to on_output(bytes)),
    stdin comes from it, the last lines of stderr are kept (wiring errors, crashes)."""

    def __init__(self, argv, env, cwd, usb=None, label="", on_output=None):
        self.argv = list(argv)
        self.label = label or os.path.basename(argv[-1])
        self.usb = usb
        self.on_output = on_output
        self.started = time.time()
        self.errors = collections.deque(maxlen=STDERR_LINES)
        self.lock = threading.Lock()
        self.proc = subprocess.Popen(self.argv, env=env, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, **no_window())
        self.threads = [threading.Thread(target=self._pump_out, daemon=True),
                        threading.Thread(target=self._pump_err, daemon=True)]
        for t in self.threads:
            t.start()

    def send(self, data):
        with self.lock:
            try:
                self.proc.stdin.write(data)
                self.proc.stdin.flush()
            except (OSError, ValueError):  # exited, or stopped
                pass

    @property
    def running(self):
        return self.proc.poll() is None

    @property
    def exit_code(self):
        return self.proc.poll()

    def stop(self, timeout=3.0):
        """Ends the program (killed if it does not end in `timeout` s) and waits for it."""
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        with self.lock:
            try:
                self.proc.stdin.close()
            except OSError:
                pass
        for t in self.threads:
            t.join(timeout)
        for pipe in (self.proc.stdout, self.proc.stderr):
            try:
                pipe.close()
            except OSError:
                pass

    def wait_output(self, timeout):
        """Waits until stdout and stderr are read to the end (the program has exited)."""
        for t in self.threads:
            t.join(timeout)

    def _pump_out(self):
        out = self.proc.stdout
        while True:
            try:
                data = out.read1(4096)
            except (OSError, ValueError):
                break
            if not data:
                break
            if self.usb is not None:
                self.usb.output(data)
            if self.on_output is not None:
                self.on_output(data)

    def _pump_err(self):
        for raw in iter(self.proc.stderr.readline, b""):
            self.errors.append(raw.decode("utf-8", "replace").rstrip("\r\n"))


class Board:
    """One robot of a Webots with "<extern>" robots: its USB port and the program it runs.
    `usb`: a UsbPort the board shares (the app's, which outlives a Webots); otherwise its own
    on `usb_number` (usb_port(robot) by default), closed with the board."""

    def __init__(self, robot, home, webots_port, cwd, usb_number=None, usb=None):
        self.robot = robot
        self.home = home
        self.webots_port = webots_port
        self.cwd = cwd
        self.own_usb = usb is None
        self.usb = UsbPort(usb_port(robot) if usb_number is None else usb_number) if usb is None else usb
        self.program = None
        self.flashes = 0
        self.live = None  # file of the live state for the app (LIVE_ENV); None: not written
        self.controls = None  # file of the controls moved in the app (CONTROLS_ENV)

    def flash(self, argv, label="", cwd=None, env=None):
        """Stops the program the robot runs and starts `argv` on it, from setup()."""
        self.stop()
        full = controller_env(self.home, self.webots_port, self.robot, base=env)
        for name, path in ((LIVE_ENV, self.live), (CONTROLS_ENV, self.controls)):
            full.pop(name, None)
            if path:
                full[name] = path
        self.program = Program(argv, full, cwd or self.cwd, usb=self.usb, label=label)
        self.usb.attach(self.program)
        self.flashes += 1
        return self.program

    def stop(self):
        old, self.program = self.program, None
        if old is not None:
            old.stop()

    def close(self):
        self.stop()
        if self.own_usb:
            self.usb.close()

    def state(self):
        p = self.program
        return {
            "robot": self.robot,
            "porta": self.usb.number,
            "monitor": self.usb.is_open,
            "programma": p.label if p else None,
            "acceso": bool(p and p.running),
            "uscita": None if p is None or p.running else p.exit_code,
            "da": round(time.time() - p.started, 1) if p else None,
            "caricamenti": self.flashes,
            "errori": list(p.errors)[-20:] if p else [],
        }
