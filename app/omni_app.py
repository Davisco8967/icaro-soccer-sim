"""The omni camera in the app (docs/CAMERA_OMNI.md, docs/SPEC.md §4.5): OpenMV scripts, preview
of what the camera sees, scripts run on photos, threshold editor, the camera live in Webots,
photos. app/icaro_app.py mixes OmniMixin into its App and adds ROUTES to its own.

OmniMixin uses these App members: root, fields, robots_folder, jobs, build(), run_process(),
require_webots(), check_sketch(), log_path(), logs(). Python 3 standard library only; the
image functions are those of the simulated OpenMV (libraries/openmv_sim/image.py), so a
threshold tuned here works the same in the script and on the real camera.
"""

import base64
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import threading
import time

APP_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(APP_DIR)
for _path in (os.path.join(ROOT, "scripts"), os.path.join(ROOT, "libraries", "openmv_sim")):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import files  # noqa: E402
import match  # noqa: E402
import openmv_scripts  # noqa: E402
import robots  # noqa: E402
from sketches import UserError  # noqa: E402

RUNNER = os.path.join(ROOT, "libraries", "openmv_sim", "runner.py")
PREVIEW_WORLD = "omni_preview.wbt"
PREVIEW_ROBOT = "PREVIEW"          # DEF of the robot of worlds/omni_preview.wbt
PREVIEW_SECONDS = "1.2"            # simulated: the automatic exposure settles in 0.5 s
PREVIEW_KEEP = 20                  # previews kept in logs/omni_preview/
LIVE_WORLD = "striker_demo.wbt"
LIVE_ROBOT = "striker"             # name of the robot of worlds/striker_demo.wbt: logs/omni_striker.*
LIVE_SKETCH = "esempio_camera"
PHOTO_EXT = (".bmp", ".ppm", ".pgm")
OFFLINE_TIMEOUT_S = 120
DEFAULT_FRAMES = 150               # the examples skip 0.6 s of frames (90 at 150 fps) before working
MAX_FRAMES = 600
MAX_PRINTS = 400
SNAP_WAIT_S = 10.0
PACKET_LEN = 21                    # openmv/icaro_base and openmv/polare
TARGETS = ("ball", "yellow", "blue", "obstacle")
FIELD_X, FIELD_Y = 1.1, 0.8        # m: robot and ball inside the walls (243 x 182 cm, SPEC §2)
UNSAFE = re.compile(r"[^A-Za-z0-9_-]")


# ---- Helpers (tested in tests/unit/test_app.py) ------------------------------------------

def file_safe(name):
    """The robot name as the camera writes it in its files (libraries/icaro_hal/omni_camera.cpp):
    every character but letters, digits, - and _ becomes _."""
    return UNSAFE.sub("_", str(name))


def photo_name(name):
    """Safe file name for an uploaded photo: basename, plain characters, always .bmp (the page
    sends every photo as a 24 bit BMP)."""
    base = os.path.basename(str(name or "").replace("\\", "/"))
    stem = re.sub(r"\.[A-Za-z0-9]{1,5}$", "", base)
    stem = re.sub(r"[^A-Za-z0-9_-]", "_", stem).strip("_-") or "foto"
    return stem[:60] + ".bmp"


def is_photo(data):
    """True if `data` starts like a BMP, PPM or PGM file (what the image library reads)."""
    return data[:2] in (b"BM", b"P5", b"P6")


def decode_packets(data):
    """The packets of openmv/icaro_base (and openmv/polare) in `data`, in order: A5 5A, seq,
    flags (bit 0 ball, 1 yellow goal, 2 blue goal, 3 obstacle), 4 x (i16 angle in 0.1 deg,
    u16 distance in mm), checksum (sum of bytes 2..19 & 255). Bytes that do not form a packet
    with a good checksum are skipped. -> [{seq, ball: {seen, angle, cm}, yellow, blue, obstacle}]"""
    out, i = [], 0
    while True:
        i = data.find(b"\xa5\x5a", i)
        if i < 0 or i + PACKET_LEN > len(data):
            return out
        p = data[i:i + PACKET_LEN]
        if sum(p[2:20]) & 255 != p[20]:
            i += 1
            continue
        seq, flags, *v = struct.unpack("<BBhHhHhHhH", p[2:20])
        packet = {"seq": seq}
        for k, name in enumerate(TARGETS):
            packet[name] = {"seen": bool(flags >> k & 1), "angle": v[2 * k] / 10, "cm": v[2 * k + 1] / 10}
        out.append(packet)
        i += PACKET_LEN


def uart_text(data):
    """Last lines of `data` if it is text (e.g. openmv/linee_posizione), else ''."""
    try:
        text = data.decode("ascii")
    except UnicodeDecodeError:
        return ""
    if any(c < " " and c not in "\n\r\t" for c in text):
        return ""
    return "\n".join(text.splitlines()[-20:])


def hall_options(body, light_choices):
    """{light, flicker, audience} of a request (match.set_hall), checked. Missing = as the world."""
    light = body.get("light") or None
    if light is not None and light not in light_choices:
        raise UserError("luce sconosciuta: %r (%s)" % (light, ", ".join(light_choices)))
    flicker = body.get("flicker")
    flicker = None if flicker is None or flicker == "" else match.check_flicker(flicker)
    return {"light": light, "flicker": flicker, "audience": bool(body.get("audience"))}


def numbers(value, count, default, what):
    """`count` finite numbers from a JSON list (or `default` if missing); UserError otherwise."""
    if value is None:
        return list(default)
    if (not isinstance(value, list) or len(value) != count
            or not all(isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and abs(v) < 1e6
                       for v in value)):
        raise UserError("%s: servono %d numeri" % (what, count))
    return [float(v) for v in value]


def inside_field(x, y, what):
    if abs(x) > FIELD_X or abs(y) > FIELD_Y:
        raise UserError("%s fuori dal campo: x tra -%g e %g m, y tra -%g e %g m" % (what, FIELD_X, FIELD_X, FIELD_Y, FIELD_Y))


def set_controller_args(world, def_name, args):
    """World text with `controllerArgs [args]` in the top level node DEF `def_name` (which must
    not have any)."""
    if any('"' in a or "\\" in a or "\n" in a for a in args):
        raise UserError("percorso non valido per Webots: %r" % (args,))
    start = re.compile(r"^DEF %s \w+ \{(\s*#.*)?$" % re.escape(def_name))
    lines = world.split("\n")
    for i, line in enumerate(lines):
        if start.match(line):
            lines[i + 1:i + 1] = ["  controllerArgs ["] + ['    "%s"' % a for a in args] + ["  ]"]
            return "\n".join(lines)
    raise UserError("nel mondo non c'è il robot %s" % def_name)


def photo_files(logs):
    """[{file, label, kind, size, mtime}] of the photos the Camera tab can use, newest first:
    kind "foto" (logs/omni_photos/: uploaded or saved from the camera), "camera" (last frame
    without drawings, logs/omni_<robot>_raw.bmp) and "anteprima" (logs/omni_preview/)."""
    found = []

    def add(path, label, kind):
        try:
            st = os.stat(path)
        except OSError:  # removed meanwhile (old previews pruned, a snapshot replaced)
            return
        found.append({"file": os.path.relpath(path, logs).replace(os.sep, "/"), "label": label, "kind": kind,
                      "size": st.st_size, "mtime": st.st_mtime})

    for folder, kind in (("omni_photos", "foto"), ("omni_preview", "anteprima")):
        path = os.path.join(logs, folder)
        for name in sorted(os.listdir(path)) if os.path.isdir(path) else []:
            if name.lower().endswith(PHOTO_EXT) and os.path.isfile(os.path.join(path, name)):
                label = ("Anteprima " + name[:-4]) if kind == "anteprima" else name
                add(os.path.join(path, name), label, kind)
    for name in sorted(os.listdir(logs)) if os.path.isdir(logs) else []:
        if name.startswith("omni_") and name.endswith("_raw.bmp"):
            add(os.path.join(logs, name), "Camera di %s (ultima foto)" % name[5:-8].replace("_", " "), "camera")
    return sorted(found, key=lambda f: -f["mtime"])


def complete_bmp(path):
    """True if `path` is a whole BMP file (its header gives its size): a file being written is not."""
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        return False
    return len(data) > 54 and data[:2] == b"BM" and int.from_bytes(data[2:6], "little") == len(data)


def prune(folder, keep, suffixes):
    """Removes the oldest files of `folder` with these suffixes, keeping the newest `keep` stems."""
    if not os.path.isdir(folder):
        return
    stems = sorted({n.rsplit(".", 1)[0] for n in os.listdir(folder) if n.endswith(suffixes)})
    for stem in stems[:-keep] if len(stems) > keep else []:
        for s in suffixes:
            try:
                os.remove(os.path.join(folder, stem + s))
            except OSError:
                pass


def _image():
    """The simulated OpenMV image module, imported when first needed (it builds its tables)."""
    import image
    return image


def load_photo(path):
    """image.Image of a photo; UserError if the image library cannot read it."""
    try:
        return _image().Image(path)
    except (OSError, ValueError, struct.error, IndexError) as e:
        raise UserError("la foto non si legge (serve BMP, PPM o PGM): %s" % e)


def lab_planes(img):
    """{w, h, gray, L, A, B} of an image: L 0..100, A and B + 128, one byte per pixel in base64,
    with the conversion of the camera (RGB565 -> LAB tables of the library). Grayscale: G."""
    image = _image()
    out = {"w": img.width(), "h": img.height(), "gray": img.format() == image.GRAYSCALE}
    enc = lambda b: base64.b64encode(b).decode("ascii")  # noqa: E731
    if out["gray"]:
        out["G"] = enc(bytes(img._px))
    else:
        px = img._px
        out["L"], out["A"], out["B"] = (enc(bytes(map(t.__getitem__, px))) for t in (image._LT, image._AT, image._BT))
    return out


def thresholds_of(value, gray):
    """LAB (or grayscale) thresholds of a request: 1 to 8 lists of 2..6 numbers."""
    size = 2 if gray else 6
    if not isinstance(value, list) or not 1 <= len(value) <= 8:
        raise UserError("servono da 1 a 8 soglie")
    out = []
    for t in value:
        if (not isinstance(t, list) or not 2 <= len(t) <= size
                or not all(isinstance(v, (int, float)) and not isinstance(v, bool) and abs(v) <= 255 for v in t)):
            raise UserError("una soglia è una lista di %d numeri (L min, L max, A min, A max, B min, B max)" % size
                            if size == 6 else "una soglia di grigio è (min, max)")
        out.append(tuple(int(round(v)) for v in t))
    return out


def find_blobs(img, thresholds, pixels_threshold=10, area_threshold=10, roi=None, merge=False, invert=False):
    """find_blobs of the library as a script calls it: [{x, y, w, h, cx, cy, pixels, code}],
    biggest first (at most 50), and how many there are."""
    blobs = img.find_blobs(thresholds, invert=invert, roi=roi, pixels_threshold=pixels_threshold,
                           area_threshold=area_threshold, merge=merge)
    blobs = sorted(blobs, key=lambda b: -b.pixels())
    return {"count": len(blobs), "blobs": [{"x": b.x(), "y": b.y(), "w": b.w(), "h": b.h(), "cx": b.cx(), "cy": b.cy(),
                                            "pixels": b.pixels(), "code": b.code()} for b in blobs[:50]]}


def parse_offline(lines):
    """What the runner printed in offline mode (one JSON object per line) for the page."""
    out = {"prints": [], "errors": [], "frames": 0, "fps": None, "frame": None, "uart_bytes": 0}
    data = bytearray()
    for line in lines:
        try:
            m = json.loads(line)
        except ValueError:
            continue
        kind = m.get("kind")
        if kind == "print" and len(out["prints"]) < MAX_PRINTS:
            out["prints"].append({"t": m.get("t"), "text": m.get("text", "")})
        elif kind == "uart":
            data += bytes.fromhex(m.get("hex", ""))
        elif kind == "error":
            out["errors"].append(m.get("text", ""))
        elif kind == "frame":
            out["frame"] = m.get("file")
        elif kind == "done":
            out["frames"], out["fps"] = m.get("frames", 0), m.get("fps")
    packets = decode_packets(bytes(data))
    out.update(uart_bytes=len(data), uart_hex=bytes(data[-64:]).hex(), uart_text=uart_text(bytes(data)),
               packets=packets[-30:], packets_total=len(packets))
    return out


# ---- The routes ---------------------------------------------------------------------------

class OmniMixin:
    """Camera routes of the app (see the module docstring for what it needs from App)."""

    _offline_lock = threading.Lock()

    def light_choices(self):
        return match.light_choices()

    def camera_configs(self):
        """Names of the robot configurations with the omni camera on."""
        out = []
        for name in robots.list_configs(self.robots_folder):
            try:
                if robots.load_config(name, self.fields, self.robots_folder).get("omniCamera"):
                    out.append(name)
            except UserError:
                continue
        return out

    def omni_status(self):
        """What the pages need to show the camera choices (part of /api/status)."""
        return {"scripts": [s["name"] for s in openmv_scripts.list_scripts(self.root)],
                "default": openmv_scripts.DEFAULT, "lights": self.light_choices(), "cameras": self.camera_configs(),
                "live_robot": LIVE_ROBOT, "live_sketch": LIVE_SKETCH}

    def check_camera_script(self, name):
        return openmv_scripts.check_script(name, self.root)

    # -- scripts
    def omni_scripts(self, query, body):
        return {"scripts": openmv_scripts.list_scripts(self.root), "default": openmv_scripts.DEFAULT}

    def omni_script_new(self, query, body):
        path = openmv_scripts.create_script(body.get("name"), body.get("template") or openmv_scripts.DEFAULT, self.root)
        return {"name": body.get("name"), "path": path}

    def omni_script_folder(self, query, body):
        name = self.check_camera_script(body.get("name"))
        self.open_folder(os.path.join(self.root, "openmv", name))
        return {"opened": name}

    # -- photos
    def omni_photos(self, query, body):
        return {"photos": photo_files(self.logs())}

    def upload_photo(self, name, data):
        """An uploaded photo (the page converts JPG and PNG to BMP) into logs/omni_photos/."""
        if not is_photo(data):
            raise UserError("la foto deve essere BMP, PPM o PGM (la pagina converte JPG e PNG)")
        folder = os.path.join(self.logs(), "omni_photos")
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, photo_name(name))
        with open(path, "wb") as f:
            f.write(data)
        try:
            load_photo(path)
        except UserError:
            os.remove(path)
            raise
        return {"file": os.path.relpath(path, self.logs()).replace(os.sep, "/")}

    def photo_path(self, rel):
        path = self.log_path(rel)
        if not os.path.isfile(path) or not path.lower().endswith(PHOTO_EXT):
            raise UserError("foto non trovata: %s" % rel)
        return path

    def omni_lab(self, query, body):
        return lab_planes(load_photo(self.photo_path((query.get("photo") or [""])[0])))

    def omni_blobs(self, query, body):
        img = load_photo(self.photo_path(body.get("photo")))
        gray = img.format() == _image().GRAYSCALE
        roi = body.get("roi")
        if roi is not None:
            roi = [int(v) for v in numbers(roi, 4, None, "riquadro")]
        try:
            return find_blobs(img, thresholds_of(body.get("thresholds"), gray),
                              int(numbers([body.get("pixels_threshold", 10)], 1, None, "pixel minimi")[0]),
                              int(numbers([body.get("area_threshold", 10)], 1, None, "area minima")[0]),
                              roi, bool(body.get("merge")), bool(body.get("invert")))
        except ValueError as e:  # a ROI outside the image
            raise UserError(str(e))

    def omni_snap(self, query, body):
        """Photo of what the camera of a running robot sees, without the drawings of its script:
        the camera saves logs/omni_<robot>_raw.bmp when logs/omni_<robot>.snap appears."""
        robot = body.get("robot") or LIVE_ROBOT
        base = os.path.join(self.logs(), "omni_" + file_safe(robot))
        raw = base + "_raw.bmp"
        try:
            os.remove(raw)
        except OSError:
            pass
        with open(base + ".snap", "w", encoding="utf-8") as f:
            f.write("snap\n")
        end = time.monotonic() + SNAP_WAIT_S
        while time.monotonic() < end:
            if complete_bmp(raw):
                folder = os.path.join(self.logs(), "omni_photos")
                os.makedirs(folder, exist_ok=True)
                target = os.path.join(folder, "%s_%s.bmp" % (file_safe(robot), match.new_stamp()))
                shutil.copyfile(raw, target)
                return {"file": os.path.relpath(target, self.logs()).replace(os.sep, "/")}
            time.sleep(0.1)
        try:
            os.remove(base + ".snap")
        except OSError:
            pass
        raise UserError("la camera di %s non ha risposto: Webots è aperto e la simulazione va?" % robot)

    # -- the script on photos, without Webots (not a job: it works during a match too)
    def omni_offline(self, query, body):
        script = openmv_scripts.script_path(self.check_camera_script(body.get("script") or openmv_scripts.DEFAULT),
                                            self.root)
        photos = body.get("photos")
        if not isinstance(photos, list) or not 1 <= len(photos) <= 50:
            raise UserError("scegli da 1 a 50 foto")
        paths = [self.photo_path(p) for p in photos]
        frames = int(numbers([body.get("frames", DEFAULT_FRAMES)], 1, None, "fotogrammi")[0])
        if not 1 <= frames <= MAX_FRAMES:
            raise UserError("i fotogrammi vanno da 1 a %d" % MAX_FRAMES)
        model = body.get("model") or "OpenMV H7"
        choices = next((f.get("choices") for f in self.fields if f["name"] == "omniCameraModel"), None) or [model]
        if model not in choices:
            raise UserError("modello OpenMV sconosciuto: %r" % (model,))
        out_dir = os.path.join(self.logs(), "omni_offline")
        if not self._offline_lock.acquire(blocking=False):
            raise UserError("aspetta: lo script sta già girando su una foto")
        try:
            shutil.rmtree(out_dir, ignore_errors=True)
            os.makedirs(out_dir, exist_ok=True)
            cmd = [sys.executable, RUNNER, "--offline"] + paths + ["--script", script, "--frames", str(frames),
                                                                   "--model", model, "--out", out_dir, "--last-frame"]
            try:
                r = subprocess.run(cmd, cwd=self.root, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   timeout=OFFLINE_TIMEOUT_S, env=dict(os.environ, PYTHONHASHSEED="0"))
            except subprocess.TimeoutExpired:
                raise UserError("lo script non ha finito in %d s: ha un ciclo senza sensor.snapshot()?"
                                % OFFLINE_TIMEOUT_S)
            out = parse_offline(r.stdout.decode("utf-8", "replace").splitlines())
            if out["frame"]:
                out["frame"] = os.path.relpath(os.path.abspath(out["frame"]), self.logs()).replace(os.sep, "/")
            stderr = r.stderr.decode("utf-8", "replace").strip()
            if r.returncode not in (0, 1) and not out["errors"]:
                out["errors"].append(stderr or "il simulatore della camera si è fermato (codice %d)" % r.returncode)
            out["status"] = r.returncode
            return out
        finally:
            self._offline_lock.release()

    # -- jobs with Webots
    def omni_preview(self, query, body):
        """What the camera of a robot configuration (also not saved) sees from a pose: job that
        runs worlds/omni_preview.wbt fast; the result has the image and its numbers."""
        config = body.get("config")
        if config is None:
            config = robots.load_config(body.get("robot") or robots.STANDARD, self.fields, self.robots_folder)
        values = dict(robots.check_config(config, self.fields), omniCamera=True)
        x, y, heading = numbers(body.get("pose"), 3, (-0.2, 0.0, 0.0), "posa del robot")
        bx, by = numbers(body.get("ball"), 2, (0.45, 0.25), "posizione della palla")
        inside_field(x, y, "il robot")
        inside_field(bx, by, "la palla")
        hall = hall_options(body, self.light_choices())
        webots = self.require_webots()

        def work(job):
            self.build(job, ["omni_preview"])
            folder = os.path.join(self.logs(), "omni_preview")
            os.makedirs(folder, exist_ok=True)
            out = os.path.join(folder, "%s_%d" % (match.new_stamp(), job.id))
            with open(os.path.join(self.root, "worlds", PREVIEW_WORLD), encoding="utf-8") as f:
                world = f.read()
            world = robots.set_fields(world, values, self.fields, PREVIEW_ROBOT)
            args = [match.world_path(out), PREVIEW_SECONDS] + ["%g" % v for v in (x, y, heading, bx, by)]
            world = match.set_hall(set_controller_args(world, PREVIEW_ROBOT, args), **hall)
            path = match.temporary_world(world, "preview", self.root)
            job.log("== anteprima della camera: robot in (%g, %g) a %g°, palla in (%g, %g)" % (x, y, heading, bx, by))
            try:
                status = self.run_process(job, match.webots_command(webots, path, fast=True))
            finally:
                match.remove_world(path)
            try:
                with open(out + ".json", encoding="utf-8") as f:
                    info = files.load_json(f)
            except (OSError, ValueError):
                raise UserError("l'anteprima non è riuscita: guarda la console")
            prune(folder, PREVIEW_KEEP, (".bmp", ".json"))
            return {"image": os.path.relpath(out + ".bmp", self.logs()).replace(os.sep, "/"), "info": info,
                    "status": status}

        return self.jobs.start("preview", "Anteprima della camera", work)

    def omni_live(self, query, body):
        """The camera live: a sketch alone on the field (striker_demo) with the omni camera and a
        script, in Webots with its window; the page shows logs/omni_striker.bmp and .json."""
        sketch = self.check_sketch(body.get("sketch") or LIVE_SKETCH)
        robot = body.get("robot") or robots.STANDARD
        config = robots.load_config(robot, self.fields, self.robots_folder)
        script = self.check_camera_script(body.get("script") or openmv_scripts.DEFAULT)
        hall = hall_options(body, self.light_choices())
        webots = self.require_webots()

        def work(job):
            self.build(job, [sketch])
            with open(os.path.join(self.root, "worlds", LIVE_WORLD), encoding="utf-8") as f:
                world = match.set_controller(f.read(), None, sketch)
            world = robots.set_fields(world, dict(config, omniCamera=True, omniScript=script), self.fields)
            world = match.set_hall(world, **hall)
            base = os.path.join(self.logs(), "omni_" + file_safe(LIVE_ROBOT))
            for ext in (".bmp", ".json", "_raw.bmp", ".snap"):  # nothing old on the page
                try:
                    os.remove(base + ext)
                except OSError:
                    pass
            path = match.temporary_world(world, "live", self.root)
            job.log("== camera in campo: %s con lo script %s (robot %s): chiudi Webots per finire"
                    % (sketch, script, robot))
            try:
                status = self.run_process(job, match.webots_command(webots, path, fast=False))
            finally:
                match.remove_world(path)
            return {"status": status, "robot": LIVE_ROBOT}

        snap = self.jobs.start("live", "Camera in campo (%s)" % script, work).snapshot()
        snap["robot"] = LIVE_ROBOT
        return snap


ROUTES = {
    ("GET", "/api/omni/scripts"): "omni_scripts",
    ("POST", "/api/omni/script/new"): "omni_script_new",
    ("POST", "/api/omni/script/folder"): "omni_script_folder",
    ("GET", "/api/omni/photos"): "omni_photos",
    ("GET", "/api/omni/lab"): "omni_lab",
    ("POST", "/api/omni/blobs"): "omni_blobs",
    ("POST", "/api/omni/snap"): "omni_snap",
    ("POST", "/api/omni/offline"): "omni_offline",
    ("POST", "/api/omni/preview"): "omni_preview",
    ("POST", "/api/omni/live"): "omni_live",
}
