#!/usr/bin/env python3
"""Uploads a program to a robot of the simulator, as an upload to a Teensy over USB
(docs/TEENSY_VIRTUALE.md §4-§5, ROADMAP fase 14). Common to the editors: PlatformIO
(tools/platformio/icaro_sim.py, upload_protocol = custom) and the Arduino IDE
(tools/arduino/icaro/sim/platform.txt, fase 15).

  python3 tools/icaro_upload.py --robot giallo1 .pio/build/sim/program

The program is the one the editor built for the simulator (the simulated core and the
controller library of Webots, not the .hex of a real Teensy). ICARO Sim must be open: this
tool finds it through its contact file (~/.icaro-sim/app.json, or $ICARO_SIM_APP) and sends
the program to POST /api/flash/<robot>; the app opens the test field if it is off and starts
the program on the robot, from setup(). Its Serial is on the robot's USB port, a TCP port
(PlatformIO: monitor_port = socket://localhost:8651 for giallo1).

Exit status 0 when the program runs on the robot, 1 otherwise, with a message that says what
to do. Python 3 standard library only.
"""

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

ROBOTS = ("giallo1", "giallo2", "blu1", "blu2")  # scripts/flash.py ROBOTS
CONTACT_ENV = "ICARO_SIM_APP"                    # app/flash_app.py CONTACT_ENV
TIMEOUT_S = 300  # the app may have to open Webots first


class UploadError(Exception):
    pass


def contact_path(env=None):
    env = os.environ if env is None else env
    return env.get(CONTACT_ENV) or os.path.join(os.path.expanduser("~"), ".icaro-sim", "app.json")


def read_contact(path):
    """The address and key of the open app (UploadError if it is not open)."""
    try:
        with open(path, encoding="utf-8") as f:
            info = json.load(f)
    except FileNotFoundError:
        raise UploadError("ICARO Sim non è aperta: aprila (doppio clic su ICARO Sim nella cartella del "
                          "simulatore) e ricarica il programma.")
    except (OSError, ValueError) as e:
        raise UploadError("non riesco a leggere %s (%s): riapri ICARO Sim." % (path, e))
    if not isinstance(info, dict) or not info.get("url") or not info.get("token"):
        raise UploadError("%s non è valido: riapri ICARO Sim." % path)
    return info


def upload(program, robot, label=None, contact=None, timeout=TIMEOUT_S):
    """Sends `program` to `robot`; returns the app's answer (robot, programma, porta)."""
    if robot not in ROBOTS:
        raise UploadError("robot sconosciuto: %r. Nella porta di upload scrivi uno di: %s."
                          % (robot, ", ".join(ROBOTS)))
    try:
        with open(program, "rb") as f:
            data = f.read()
    except OSError:
        raise UploadError("non trovo il programma %s: la compilazione è riuscita?" % program)
    info = read_contact(contact or contact_path())
    label = label or os.path.splitext(os.path.basename(program))[0]
    if label.endswith(".ino"):  # the Arduino IDE's build.project_name: sketch.ino
        label = label[:-len(".ino")]
    url = "%s/api/flash/%s?%s" % (info["url"], urllib.parse.quote(robot), urllib.parse.urlencode({"label": label}))
    port = urllib.parse.urlsplit(info["url"]).port
    req = urllib.request.Request(url, data=data, method="POST", headers={
        "X-Icaro-Token": info["token"], "Cookie": "icaro_%s=%s" % (port, info["token"]),
        "Content-Type": "application/octet-stream"})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # 127.0.0.1, never a proxy
    try:
        with opener.open(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            message = json.loads(e.read().decode("utf-8")).get("error")
        except (ValueError, AttributeError):
            message = None
        raise UploadError("ICARO Sim: %s" % (message or "errore %d" % e.code))
    except (urllib.error.URLError, OSError) as e:
        raise UploadError("ICARO Sim non risponde su %s (%s): è stata chiusa? Riaprila e ricarica."
                          % (info["url"], getattr(e, "reason", e)))


def main(argv=None):
    p = argparse.ArgumentParser(description="Carica un programma su un robot di ICARO Sim (come l'upload su un Teensy).")
    p.add_argument("program", help="il programma compilato per il simulatore")
    p.add_argument("--robot", default=ROBOTS[0], help="giallo1, giallo2, blu1 o blu2 (default giallo1)")
    p.add_argument("--label", help="nome del programma nell'app (default: il nome del file)")
    args = p.parse_args(argv)
    try:
        res = upload(args.program, args.robot, args.label)
    except UploadError as e:
        print("icaro_upload: %s" % e, file=sys.stderr)
        return 1
    print("icaro_upload: %s gira su %s%s. Serial Monitor: socket://localhost:%s"
          % (res.get("programma"), res.get("robot"), " (in partita)" if res.get("partita") else "", res.get("porta")))
    return 0


if __name__ == "__main__":
    # Arduino CLI hands our output to the IDE as UTF-8; on Windows a pipe would get cp1252
    # ("è" of the messages shown as a broken character).
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
