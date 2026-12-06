"""test_flash: programs loaded on a robot while Webots runs (docs/ROADMAP.md fase 14).

The robot giallo1 has controller "<extern>". This supervisor loads programs on it with
scripts/flash.py, as the app does when the editor uploads, and talks to its USB port over TCP
as the editor's Serial Monitor does:
- prova_flash waits for a monitor (while (!Serial)): the robot stays still, nothing comes out;
- a monitor connects: "pronto", with millis() counted from the start of the program;
- a typed line comes back; "g" turns the robot;
- the empty Teensy loaded over it: the robot stops, the monitor stays connected;
- prova_flash again: it starts from setup() and says hello at once (the monitor is there).
Webots is never restarted. Python 3 standard library and the Webots controller module.
"""

import math
import os
import re
import socket
import sys
import traceback

from controller import Supervisor

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import flash  # noqa: E402

HELLO = re.compile(rb"prova_flash: pronto a (\d+) ms\n")  # printf: "\n" only, as on the Teensy
WAIT_S = 1.0          # the program waits for the monitor this long first
STILL_DEG = 0.5       # the robot does not turn while it waits
TURN_MIN_DEG = 10     # 1 s at 30 % on the four wheels turns it about 20 deg
STOPPED_RAD_S = 0.05  # after the empty Teensy is loaded

sup = Supervisor()
step = int(sup.getBasicTimeStep())
robot = sup.getFromDef("GIALLO1")
checks = 0
failures = []


def check(ok, what):
    global checks
    checks += 1
    print("test_flash: %s %s" % ("ok  " if ok else "FAIL", what), flush=True)
    if not ok:
        failures.append(what)


def program(name):
    """(argv, label, folder) of the program built in controllers/<name>/, for Board.flash."""
    exe = os.path.join(ROOT, "controllers", name, name + (".exe" if sys.platform == "win32" else ""))
    return [exe], name, os.path.dirname(exe)


def yaw_deg():
    m = robot.getOrientation()
    return math.degrees(math.atan2(m[3], m[0]))


def turned_deg(start):
    return abs((yaw_deg() - start + 180) % 360 - 180)


class Monitor:
    """The editor's Serial Monitor on the USB port of giallo1."""

    def __init__(self, number):
        self.sock = socket.create_connection(("127.0.0.1", number), timeout=5)
        self.sock.setblocking(False)
        self.data = b""
        self.closed = False

    def poll(self):
        try:
            got = self.sock.recv(4096)
        except BlockingIOError:
            return
        if got:
            self.data += got
        else:
            self.closed = True

    def take(self):
        data, self.data = self.data, b""
        return data


def run(seconds, until=lambda: False, monitor=None):
    """Simulates up to `seconds`; True as soon as until() is true."""
    end = sup.getTime() + seconds
    while sup.getTime() < end - 1e-9:
        if sup.step(step) == -1:
            sys.exit(1)
        if monitor is not None:
            monitor.poll()
        if until():
            return True
    return until()


def hello(monitor, seconds):
    run(seconds, lambda: HELLO.search(monitor.data) is not None, monitor)
    m = HELLO.search(monitor.data)
    monitor.take()
    return int(m.group(1)) if m else None


# WEBOTS_HOME: Webots sets it for its Python controllers (the controller module needs it).
board = flash.Board("giallo1", os.environ["WEBOTS_HOME"], flash.webots_port_of(),
                    cwd=os.path.join(ROOT, "controllers", "teensy_vuoto"), usb_number=0)
board.usb.listen()
try:
    first = board.flash(*program("prova_flash"))
    yaw0 = yaw_deg()
    run(WAIT_S)
    check(first.running, "prova_flash runs on giallo1")
    check(board.usb.read(0)[0] == b"", "nothing on the USB port before a monitor opens it")
    check(turned_deg(yaw0) < STILL_DEG, "the robot waits still (while (!Serial))")

    monitor = Monitor(board.usb.number)
    ms = hello(monitor, 0.5)
    check(ms is not None and WAIT_S * 1000 <= ms < WAIT_S * 1000 + 300,
          "hello when the monitor connects, millis() from the start of the program: %s ms" % ms)

    monitor.sock.sendall(b"eciao\n")
    check(run(0.5, lambda: b"eco ciao\r\n" in monitor.data, monitor), "typed line comes back")
    monitor.take()

    yaw0 = yaw_deg()
    monitor.sock.sendall(b"g")
    check(run(0.5, lambda: b"gira\r\n" in monitor.data, monitor), "command g answered")
    monitor.take()
    run(1.0, monitor=monitor)
    turned = turned_deg(yaw0)
    check(turned > TURN_MIN_DEG, "the robot turns: %.0f deg" % turned)

    board.flash(*program("teensy_vuoto"))
    check(not first.running, "the old program is stopped")
    run(1.0, monitor=monitor)
    spin = abs(robot.getVelocity()[5])
    check(spin < STOPPED_RAD_S, "the empty Teensy stops the robot: %.3f rad/s" % spin)
    check(not monitor.closed and board.usb.is_open and monitor.take() == b"",
          "the monitor stays connected and hears nothing")

    t = sup.getTime()
    board.flash(*program("prova_flash"))
    ms = hello(monitor, 0.5)
    check(ms is not None and 15 <= ms < 100,
          "prova_flash again starts from setup() and finds the monitor: %s ms" % ms)
    check(sup.getTime() > t and board.flashes == 3, "three programs loaded, the simulation went on")
    monitor.sock.close()
except Exception:  # a bug of the test: shown, and the world fails
    traceback.print_exc()
    failures.append("exception")

if failures:
    print("FAIL test_flash: %d of %d checks failed" % (len(failures), checks), flush=True)
else:
    print("PASS test_flash (%d checks, t=%.3f s)" % (checks, sup.getTime()), flush=True)
# stdout is a pipe that Webots reads while stepping, and the simulation steps only while giallo1
# has a program: step with one, then quit. Webots ends the program, as at half time: killed
# while Webots runs, it would leave Webots writing into its closed pipe (a warning on Windows).
if board.program is None or not board.program.running:
    board.flash(*program("teensy_vuoto"))
for _ in range(5):
    sup.step(step)
sup.simulationQuit(1 if failures else 0)
sup.step(step)
board.close()
