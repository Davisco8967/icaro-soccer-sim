#!/usr/bin/env python3
"""CI job `arduino` and the Arduino step of the job `windows` (ROADMAP fase 15): the Arduino
IDE's way, with the real Arduino CLI (the IDE 2 runs it for every build, upload and monitor).

In a sketchbook and an Arduino data folder of its own:
- the app installs the platform icaro:sim ("Installa per l'Arduino IDE") and opens the test
  field without a window;
- `arduino-cli board listall` shows the boards ICARO Sim, `board list` the ports
  "ICARO Sim · giallo 1" ... (the discovery of the platform, protocol icaro);
- `arduino-cli compile --upload -p giallo1` builds sketches/prova_flash for the simulator and
  uploads it on giallo1, as the IDE's Upload button does;
- `arduino-cli monitor -p giallo1` (the IDE's Serial Monitor) gets "pronto" when it opens
  the port; "g" typed in it: the answer "gira", and the robot turns in the simulation;
- the Adafruit libraries of the team's BNO055 (pinned versions) installed with
  `arduino-cli lib install` build with the example tests/adafruit/esempio_bno055.
Prints PASS check_arduino and exits 0 when all is right. Needs Webots, the controllers of the
test field (make build) and Arduino CLI: arduino-cli on PATH, or the program in
$ICARO_ARDUINO_CLI. Linux, macOS and Windows.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "app"))

import flash_app  # noqa: E402
import icaro_app  # noqa: E402

FQBN = "icaro:sim:teensy41"
ROBOT = "giallo1"
ROBOTS = ("giallo1", "giallo2", "blu1", "blu2")
TURN_MIN_DEG = 10  # prova_flash turns at 30 %: about 20 deg per second
LIBRARIES = ("Adafruit BNO055@1.6.4", "Adafruit BusIO@1.17.4", "Adafruit Unified Sensor@1.1.15")  # as job adafruit


def cli():
    return [os.environ.get("ICARO_ARDUINO_CLI") or "arduino-cli"]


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


def ports_of(value):
    """Every {address, protocol, ...} in the JSON of `board list`, wherever it is."""
    if isinstance(value, dict):
        found = [value] if "address" in value and "protocol" in value else []
        for v in value.values():
            found += ports_of(v)
        return found
    if isinstance(value, list):
        return [p for v in value for p in ports_of(v)]
    return []


def main():
    # The output of Arduino CLI and of our tools may have any character; on Windows stdout is
    # cp1252 and printing one it cannot encode stopped the check.
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    folder = tempfile.mkdtemp()
    sketchbook = os.path.join(folder, "Arduino")
    env = dict(os.environ, ICARO_SIM_APP=os.path.join(folder, "app.json"),
               ARDUINO_DIRECTORIES_USER=sketchbook,
               ARDUINO_DIRECTORIES_DATA=os.path.join(folder, "Arduino15"),
               ARDUINO_DIRECTORIES_DOWNLOADS=os.path.join(folder, "Arduino15", "staging"))
    problems, monitor = [], None

    def check(ok, what):
        print(("ok    " if ok else "FAIL  ") + what, flush=True)
        if not ok:
            problems.append(what)
        return ok

    def run(args, timeout=900, show=False, stderr_apart=False):
        """(exit code, output); with stderr_apart only stdout (a --format json document)."""
        res = subprocess.run(cli() + args, env=env, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE if stderr_apart else subprocess.STDOUT,
                             stdin=subprocess.DEVNULL, timeout=timeout)
        out = res.stdout.decode("utf-8", "replace")
        err = res.stderr.decode("utf-8", "replace") if stderr_apart else ""
        if show or res.returncode != 0:
            print("$ arduino-cli %s  (exit %d)\n%s" % (" ".join(args), res.returncode, (out + err)[-6000:]),
                  flush=True)
        return res.returncode, out

    app = icaro_app.App()
    server = icaro_app.serve(app, port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    flash_app.write_contact(server.server_address[1], app.token, app.root, env["ICARO_SIM_APP"])
    client = icaro_app.Client(server, app)
    try:
        run(["version"], show=True)
        code, res = client.call("POST", "/api/campo/arduino", {"sketchbook": sketchbook})
        if not check(code == 200 and res.get("aggiornata"), "Installa per l'Arduino IDE: %s"
                     % (res.get("cartella") or res)):
            return 1
        # The index of the boards manager: the tools Arduino CLI itself needs (ctags, the
        # discoveries of serial ports), as the IDE downloads them at its first start.
        check(run(["core", "update-index"])[0] == 0, "arduino-cli core update-index")
        code, out = run(["board", "listall"], show=True)
        check(code == 0 and FQBN in out and "ICARO Sim · Teensy 4.1 (virtuale)" in out, "board listall: %s" % FQBN)

        client.call("POST", "/api/campo/start", {"fast": True})
        job = client.wait(quiet=True)
        if not check(job["state"] == "done", "test field on: %s" % (job.get("error") or job["state"])):
            return 1
        code, out = run(["board", "list", "--format", "json"])
        try:
            ports = {p["address"]: p for p in ports_of(json.loads(out)) if p.get("protocol") == "icaro"}
        except ValueError:
            ports = {}
        if not check(code == 0 and sorted(ports) == sorted(ROBOTS), "board list: ports %s" % sorted(ports)):
            print(out[-4000:])

        sketch = os.path.join(sketchbook, "prova_flash")
        os.makedirs(sketch)
        # sketches/prova_flash is a PlatformIO project: its main.cpp is a valid .ino too.
        shutil.copy(os.path.join(ROOT, "sketches", "prova_flash", "src", "main.cpp"),
                    os.path.join(sketch, "prova_flash.ino"))
        code, out = run(["compile", "--fqbn", FQBN, "--upload", "-p", ROBOT, sketch], show=True)
        if not check(code == 0 and "gira su %s" % ROBOT in out, "compile --upload -p %s" % ROBOT):
            return 1
        robot = next(r for r in client.call("GET", "/api/campo")[1]["robot"] if r["robot"] == ROBOT)
        check(robot["programma"] == "prova_flash" and robot["acceso"], "%s runs %s" % (ROBOT, robot["programma"]))

        # stdin stays open: Arduino CLI's monitor ends when its input does.
        monitor = subprocess.Popen(cli() + ["monitor", "-p", ROBOT, "--fqbn", FQBN], env=env,
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        seen = Output(monitor)
        check(seen.wait_for("prova_flash: pronto a", 60), "monitor: the program says hello")
        yaw0 = robot["posa"][2]
        monitor.stdin.write(b"g")
        monitor.stdin.flush()
        check(seen.wait_for("gira", 20), "monitor: the answer to g typed in it")
        turned, end = 0.0, time.monotonic() + 20
        while turned <= TURN_MIN_DEG and time.monotonic() < end:
            time.sleep(0.5)
            pose = next(r for r in client.call("GET", "/api/campo")[1]["robot"] if r["robot"] == ROBOT)["posa"]
            turned = abs((pose[2] - yaw0 + 180) % 360 - 180)
        check(turned > TURN_MIN_DEG, "the robot turns: %.0f deg" % turned)
        # The IDE closes its monitor; here its input ends (or, failing that, it is stopped).
        monitor.stdin.close()
        try:
            monitor.wait(15)
            how = "input closed"
        except subprocess.TimeoutExpired:
            monitor.kill()
            monitor.wait(10)
            how = "stopped"
        end = time.monotonic() + 15
        while True:
            port = next(r for r in client.call("GET", "/api/campo")[1]["robot"] if r["robot"] == ROBOT)["monitor"]
            if not port or time.monotonic() > end:
                break
            time.sleep(0.2)
        check(not port, "monitor %s: the port of %s is closed" % (how, ROBOT))
        if problems:
            print(seen.text[-3000:])

        check(run(["lib", "update-index"])[0] == 0, "arduino-cli lib update-index")
        check(run(["lib", "install", "--no-deps"] + list(LIBRARIES))[0] == 0, "lib install %s" % ", ".join(LIBRARIES))
        sketch = os.path.join(sketchbook, "esempio_bno055")
        os.makedirs(sketch)
        shutil.copy(os.path.join(ROOT, "tests", "adafruit", "esempio_bno055", "esempio_bno055.ino"), sketch)
        # The table "Used library" is printed only with --verbose or on errors (Arduino CLI 1.6.0,
        # internal/cli/compile/compile.go): the JSON result always lists the libraries.
        code, out = run(["compile", "--fqbn", FQBN, "--format", "json", sketch], stderr_apart=True)
        try:
            built = json.loads(out)
        except ValueError:
            built = {}
        used = [lib.get("name") for lib in (built.get("builder_result") or {}).get("used_libraries") or []]
        check(code == 0 and built.get("success") is True and "Adafruit BNO055" in used,
              "compile esempio_bno055 with the libraries of the sketchbook: %s" % used)
    finally:
        if monitor is not None and monitor.poll() is None:
            monitor.kill()
            monitor.wait(10)
        app.field_shutdown()
        server.shutdown()
        server.server_close()
        shutil.rmtree(folder, ignore_errors=True)
    if problems:
        print("FAIL check_arduino: %d problems" % len(problems))
        return 1
    print("PASS check_arduino")
    return 0


if __name__ == "__main__":
    sys.exit(main())
