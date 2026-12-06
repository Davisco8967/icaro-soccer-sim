#!/usr/bin/env python3
"""CI job `platformio` (ROADMAP fase 14): the editors' way, with the real PlatformIO.

A PlatformIO project of a Teensy 4.1 robot with sketches/prova_flash as src/prova_flash.ino:
- the app links it ("Collega PlatformIO": [env:sim] in its platformio.ini) and opens the test
  field without a window;
- `pio run -e sim -t upload` builds it for the simulator and uploads it on giallo1;
- `pio device monitor -e sim` (on a pseudo terminal: it wants one) gets "pronto" when it
  opens the USB port, as on a Teensy;
- "g" typed on the port: the monitor gets "gira" and the robot turns in the simulation.
Prints PASS check_platformio and exits 0 when all is right. Needs Webots, Linux (`script` for
the pseudo terminal) and PlatformIO: python3 -m platformio, or the command in $ICARO_PIO.
"""

import math
import os
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "app"))

import flash_app  # noqa: E402
import icaro_app  # noqa: E402

PROJECT_INI = """[platformio]
default_envs = teensy41

[env:teensy41]
platform = teensy
board = teensy41
framework = arduino
"""
ROBOT = "giallo1"
TURN_MIN_DEG = 10  # prova_flash turns at 30 %: about 20 deg per second


def pio():
    return shlex.split(os.environ["ICARO_PIO"]) if os.environ.get("ICARO_PIO") else [sys.executable, "-m", "platformio"]


class Output:
    """The output of a process, read in a thread."""

    def __init__(self, proc):
        self.text, self.proc = "", proc
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for raw in iter(lambda: self.proc.stdout.read1(4096), b""):
            self.text += raw.decode("utf-8", "replace")

    def wait_for(self, what, timeout):
        end = time.monotonic() + timeout
        while what not in self.text and time.monotonic() < end:
            time.sleep(0.1)
        return what in self.text


def main():
    folder = tempfile.mkdtemp()
    project = os.path.join(folder, "robot_prova")
    os.makedirs(os.path.join(project, "src"))
    with open(os.path.join(project, "platformio.ini"), "w", encoding="utf-8") as f:
        f.write(PROJECT_INI)
    shutil.copy(os.path.join(ROOT, "sketches", "prova_flash", "prova_flash.ino"), os.path.join(project, "src"))
    env = dict(os.environ, ICARO_SIM_APP=os.path.join(folder, "app.json"))

    app = icaro_app.App()
    server = icaro_app.serve(app, port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    flash_app.write_contact(server.server_address[1], app.token, app.root, env["ICARO_SIM_APP"])
    client = icaro_app.Client(server, app)
    problems, monitor = [], None

    def check(ok, what):
        print(("ok    " if ok else "FAIL  ") + what, flush=True)
        if not ok:
            problems.append(what)
        return ok

    try:
        code, res = client.call("POST", "/api/campo/platformio", {"folder": project, "robot": ROBOT})
        check(code == 200, "Collega PlatformIO: %s" % (res.get("message") or res))
        client.call("POST", "/api/campo/start", {"fast": True})
        job = client.wait(quiet=True)
        if not check(job["state"] == "done", "test field on: %s" % (job.get("error") or job["state"])):
            return 1
        up = subprocess.run(pio() + ["run", "-e", "sim", "-t", "upload"], cwd=project, env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=900)
        out = up.stdout.decode("utf-8", "replace")
        if not check(up.returncode == 0 and "gira su %s" % ROBOT in out, "pio run -e sim -t upload"):
            print(out[-4000:])
            return 1
        robot = next(r for r in client.call("GET", "/api/campo")[1]["robot"] if r["robot"] == ROBOT)
        check(robot["programma"] == "robot_prova" and robot["acceso"], "%s runs %s" % (ROBOT, robot["programma"]))

        command = " ".join(shlex.quote(a) for a in pio() + ["device", "monitor", "-e", "sim"])
        monitor = subprocess.Popen(["script", "-qec", command, "/dev/null"], cwd=project, env=env,
                                   stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                   start_new_session=True)
        seen = Output(monitor)
        check(seen.wait_for("prova_flash: pronto a", 60), "pio device monitor: the program says hello")
        yaw0 = robot["posa"][2]
        client.call("POST", "/api/campo/serial", {"robot": ROBOT, "text": "g"})
        check(seen.wait_for("gira", 20), "pio device monitor: the answer to g")
        turned, end = 0.0, time.monotonic() + 20
        while turned <= TURN_MIN_DEG and time.monotonic() < end:
            time.sleep(0.5)
            pose = next(r for r in client.call("GET", "/api/campo")[1]["robot"] if r["robot"] == ROBOT)["posa"]
            turned = abs((pose[2] - yaw0 + 180) % 360 - 180)
        check(turned > TURN_MIN_DEG, "the robot turns: %.0f deg" % turned)
        if problems:
            print(seen.text[-3000:])
    finally:
        if monitor is not None and monitor.poll() is None:
            os.killpg(monitor.pid, signal.SIGTERM)
            monitor.wait(10)
        app.field_shutdown()
        server.shutdown()
        server.server_close()
        shutil.rmtree(folder, ignore_errors=True)
    if problems:
        print("FAIL check_platformio: %d problems" % len(problems))
        return 1
    print("PASS check_platformio")
    return 0


if __name__ == "__main__":
    sys.exit(main())
