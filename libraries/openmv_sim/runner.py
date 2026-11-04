#!/usr/bin/env python3
"""Runs an OpenMV camera script (MicroPython) in CPython against the simulated camera.

  runner.py --script openmv/icaro_base/main.py [--model "OpenMV H7"] [--seed 1]
            [--framebuffer logs/omni_fb.bmp]
      In lockstep with the robot controller over stdin/stdout (protocol.py): the script's
      time is simulation time; it advances by the processor time of what the script does
      (a cost per image function and per line of Python, models.py), never by the speed of
      this computer. Same seed and same scene, same bytes on the UART.

  runner.py --offline PHOTO_OR_FOLDER... --script main.py [--frames 20] [--out DIR [--last-frame]]
      The same script on saved photos (BMP/PPM/PGM: simulated or taken with the real
      camera), without Webots. One JSON object per line on stdout: print, uart, frame,
      error, done. --out saves the framebuffer of every frame, --last-frame only the last
      one (saving takes longer than the script itself).

Python 3 standard library only. The script sees the OpenMV modules (openmv_modules.py)
instead of CPython's time, random and struct.
"""
import argparse
import builtins
import io
import json
import os
import sys
import time as _wall
import traceback
from array import array
from collections import deque

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import image  # noqa: E402
import models  # noqa: E402
import openmv_modules  # noqa: E402
import protocol  # noqa: E402


class ScriptStopped(Exception):
    """The controller asked to stop, or the offline photos are over."""


class Runtime:
    """What the simulated modules share: virtual time, frames, UART, console."""

    def __init__(self, model, link, seed=1, framebuffer=None):
        self.m = model
        self.link = link
        self.seed = seed
        self.now = 0.0
        self.t_end = 0.0
        self.out = []  # records (kind, t, bytes) not yet sent
        self.rx = deque()  # (arrival time, byte) on the wired UART
        self.rx_dropped = 0
        self.uart_baud = 115200
        self.frames = 0
        self.framebuffer = None
        self.framebuffer_path = framebuffer
        self._fb_wall = 0.0
        self._leds = {}
        self.line_s = models.op_cost(model, "line", 1)
        self.sensor_state = None

    # Time.
    def charge(self, seconds):
        self.now += seconds
        while self.now > self.t_end:
            self.link.wait(self)

    def charge_op(self, op, amount):
        self.charge(models.op_cost(self.m, op, amount))

    # Output.
    def emit(self, kind, data):
        self.out.append((kind, self.now, data))

    def emit_uart(self, data):
        self.out.append((protocol.UART_TX, self.now, bytes([self.uart_baud >> 24 & 255, self.uart_baud >> 16 & 255,
                                                            self.uart_baud >> 8 & 255, self.uart_baud & 255]) + data))

    def emit_led(self, n, on):
        self.emit(protocol.LED, bytes([int(n) & 255, 1 if on else 0]))

    def console(self, text):
        self.emit(protocol.PRINT, text.encode("utf-8", "replace"))

    def take_output(self):
        out, self.out = self.out, []
        return out

    def led(self, n):
        if n not in self._leds:
            self._leds[n] = openmv_modules.LED(self, n)
        return self._leds[n]

    # UART reception (bytes from the robot, with their arrival times).
    def add_rx(self, t, data, buffer_len=None):
        for b in data:
            self.rx.append((t, b))

    def _arrived(self, limit):
        n = 0
        for t, _ in self.rx:
            if t > self.now:
                break
            n += 1
        if n > limit:  # the receive buffer was full: the bytes that came later are lost
            items = list(self.rx)
            self.rx = deque(items[:limit] + items[n:])
            self.rx_dropped += n - limit
            n = limit
        return n

    def uart_available(self, limit):
        return self._arrived(limit)

    def uart_read(self, n, limit):
        k = self._arrived(limit)
        if n is not None:
            k = min(k, n)
        return bytes(self.rx.popleft()[1] for _ in range(k))

    # Framebuffer preview (what the IDE shows: the last frame with the script's drawings).
    def publish_framebuffer(self, force=False):
        if not self.framebuffer_path or self.framebuffer is None:
            return
        now = _wall.monotonic()
        if not force and now - self._fb_wall < 0.2:
            return
        self._fb_wall = now
        tmp = self.framebuffer_path + ".tmp"
        try:
            self.framebuffer.save(tmp)
            os.replace(tmp, self.framebuffer_path)
        except OSError:
            pass


# ---- Links: where frames come from and where time goes --------------------------------------


def frame_from_bytes(w, h, gray, data):
    if gray:
        return image.Image._wrap(w, h, image.GRAYSCALE, bytearray(data[:w * h]))
    px = array("H")
    px.frombytes(data[:2 * w * h])
    if sys.byteorder != "little":
        px.byteswap()
    return image.Image._wrap(w, h, image.RGB565, px)


class PipeLink:
    """Lockstep with the robot controller (protocol.py)."""

    def __init__(self, rin, wout):
        self.rin, self.wout = rin, wout

    def hello(self, rt):
        s = rt.m["sensor_info"]
        protocol.write_message(self.wout, "HELO", {
            "model": rt.m["name"].replace(" ", "_"), "sensor": rt.m["sensor"], "native": list(s["native"]),
            "pitch": s["pixel_pitch"], "full_well": s["full_well"], "read_noise": s["read_noise"],
            "wired_uart": rt.m["wired_uart"]})
        tag, ctl, data = protocol.read_message(self.rin)
        self._handle(rt, tag, ctl, data)
        rt.now = float(ctl.get("start", 0.0))

    def _handle(self, rt, tag, ctl, data):
        if tag == "QUIT":
            raise ScriptStopped()
        if tag in ("STEP", "FRAM"):
            rt.t_end = float(ctl.get("t", rt.t_end))
        if tag == "STEP":
            for kind, t, payload in protocol.decode_records(data):
                if kind == protocol.UART_RX:
                    rt.add_rx(t, payload)

    def wait(self, rt):
        protocol.write_message(self.wout, "WAIT", {"t": rt.now}, protocol.encode_records(rt.take_output()))
        while True:
            tag, ctl, data = protocol.read_message(self.rin)
            self._handle(rt, tag, ctl, data)
            if tag == "STEP":
                return

    def snap(self, rt, settings):
        settings = dict(settings, t=rt.now)
        protocol.write_message(self.wout, "SNAP", settings, protocol.encode_records(rt.take_output()))
        while True:
            tag, ctl, data = protocol.read_message(self.rin)
            self._handle(rt, tag, ctl, data)
            if tag == "FRAM":
                break
        w, h, gray = int(ctl["w"]), int(ctl["h"]), ctl.get("gray") == "1"
        rt.now = max(rt.now, float(ctl["ready"]))
        info = {"exposure": float(ctl.get("exposure", 0)), "gain": float(ctl.get("gain", 0)),
                "rgb": tuple(float(v) for v in ctl.get("rgb", "0,0,0").split(",")),
                "start": float(ctl.get("start", rt.now))}
        return frame_from_bytes(w, h, gray, data), info

    def done(self, rt, error=None):
        if error:
            rt.emit(protocol.ERROR, error.encode("utf-8", "replace"))
        try:
            protocol.write_message(self.wout, "DONE", {"t": rt.now}, protocol.encode_records(rt.take_output()))
        except (OSError, ValueError):
            pass


class OfflineLink:
    """Saved photos instead of the simulation: frames at the sensor's rate, no robot."""

    def __init__(self, photos, frames, out_dir, emit_line, every_frame=True):
        self.photos = photos
        self.frames = frames
        self.out_dir = out_dir
        self.every_frame = every_frame
        self.emit_line = emit_line
        self.index = 0
        self.saved = -1
        self.next_ready = 0.0
        self.first_ready = None
        self.warned = False

    def hello(self, rt):
        rt.now, rt.t_end = 0.0, float("inf")

    def flush(self, rt):
        for kind, t, data in rt.take_output():
            if kind == protocol.PRINT:
                self.emit_line({"kind": "print", "t": round(t, 6), "text": data.decode("utf-8", "replace")})
            elif kind == protocol.UART_TX and len(data) > 4:  # 4 bytes only: the port was opened
                self.emit_line({"kind": "uart", "t": round(t, 6), "hex": data[4:].hex(),
                                "baud": int.from_bytes(data[:4], "big")})
            elif kind == protocol.ERROR:
                self.emit_line({"kind": "error", "t": round(t, 6), "text": data.decode("utf-8", "replace")})

    def wait(self, rt):
        pass

    def snap(self, rt, settings):
        self.flush(rt)
        if self.index > 0 and self.out_dir and self.every_frame and rt.framebuffer is not None:
            path = os.path.join(self.out_dir, "frame_%03d.bmp" % (self.index - 1))
            rt.framebuffer.save(path)
            self.saved = self.index - 1
            self.emit_line({"kind": "frame", "index": self.index - 1, "file": path, "t": round(rt.now, 6)})
        if self.index >= self.frames:
            raise ScriptStopped()
        img = image.Image(self.photos[self.index % len(self.photos)])
        self.index += 1
        w, h = settings["w"], settings["h"]
        if (img.width(), img.height()) != (w, h):
            if not self.warned:
                self.warned = True
                rt.console("foto %dx%d ridimensionata a %dx%d (set_framesize dello script)" % (
                    img.width(), img.height(), w, h))
            img = img.copy(x_scale=w / img.width(), y_scale=h / img.height())
            img._w, img._h = w, h
        x, y, ww, hh = settings["win"]
        if ww and hh:
            img = img.copy(roi=(x, y, ww, hh))
        if settings["gray"] and img.format() != image.GRAYSCALE:
            img.to_grayscale()
        elif not settings["gray"] and img.format() != image.RGB565:
            img.to_rgb565()
        if settings["hmirror"] or settings["vflip"]:
            img = _flip(img, settings["hmirror"], settings["vflip"])
        ready = max(rt.now, self.next_ready)
        self.next_ready = ready + settings["period"]
        rt.now = ready
        if self.first_ready is None:
            self.first_ready = ready
        self.last_ready = ready
        return img, {"exposure": 10000.0, "gain": 0.0, "rgb": (0.0, 0.0, 0.0), "start": ready}

    def done(self, rt, error=None):
        if error:
            rt.emit(protocol.ERROR, error.encode("utf-8", "replace"))
        self.flush(rt)
        span = (self.last_ready - self.first_ready) if self.first_ready is not None else 0
        self.emit_line({"kind": "done", "t": round(rt.now, 6), "frames": rt.frames,
                        "fps": round((rt.frames - 1) / span, 2) if span > 0 else 0})


def _flip(img, h, v):
    w, hh = img.width(), img.height()
    src = img._px
    rows = range(hh - 1, -1, -1) if v else range(hh)
    out = []
    for y in rows:
        row = list(src[y * w:(y + 1) * w])
        out.extend(reversed(row) if h else row)
    img._px = bytearray(out) if img.format() == image.GRAYSCALE else array("H", out)
    return img


# ---- Running the script ---------------------------------------------------------------------


def _user_traceback(exc, user_dir):
    """MicroPython-like traceback with the script's frames only."""
    frames = [f for f in traceback.extract_tb(exc.__traceback__) if os.path.abspath(f.filename).startswith(user_dir)]
    lines = ["Traceback (most recent call last):"]
    for f in frames:
        lines.append('  File "%s", line %d, in %s' % (os.path.relpath(f.filename, user_dir), f.lineno, f.name))
    lines.append("%s: %s" % (type(exc).__name__, exc) if str(exc) else type(exc).__name__)
    return "\n".join(lines)


_LIB_DIR = os.path.dirname(os.path.abspath(__file__))


def _tracer(rt, user_dir):
    """Charges the time of every line of the script's own files (never this library's)."""
    cache = {}

    def local(frame, event, arg):
        if event == "line":
            rt.now += rt.line_s
            while rt.now > rt.t_end:  # the line runs only once the simulation has got there
                rt.link.wait(rt)
        return local

    def glob(frame, event, arg):
        fn = frame.f_code.co_filename
        mine = cache.get(fn)
        if mine is None:
            path = os.path.abspath(fn)
            mine = cache[fn] = path.startswith(user_dir) and os.path.dirname(path) != _LIB_DIR
        return local if mine else None

    return glob


class _Console(io.TextIOBase):
    """sys.stdout of the script: text goes to the controller's console, not to the pipe."""

    def __init__(self, rt):
        self.rt = rt
        self.buf = ""

    def writable(self):
        return True

    def write(self, s):
        self.buf += s
        while "\n" in self.buf:
            line, self.buf = self.buf.split("\n", 1)
            self.rt.console(line)
        return len(s)

    def flush(self):
        if self.buf:
            self.rt.console(self.buf)
            self.buf = ""


class _Blocker:
    """Import hook: modules that do not exist on the camera."""

    def __init__(self, names):
        self.names = list(names)

    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] in self.names:
            raise ImportError("no module named '%s'" % name)
        return None


def run(script, rt):
    """Runs the script to its end (or until stopped). Returns the error text or None."""
    script = os.path.abspath(script)
    user_dir = os.path.dirname(script) + os.sep
    with open(script, encoding="utf-8") as f:
        source = f.read()
    console = _Console(rt)
    mods = openmv_modules.build_all(rt)
    blocked = _Blocker(openmv_modules.blocked_modules(rt.m))
    saved = {name: sys.modules.get(name) for name in mods}
    sys.modules.update({k: v for k, v in mods.items() if v is not None})
    sys.meta_path.insert(0, blocked)  # their import fails, as on the camera
    sys.path.insert(0, os.path.dirname(script))
    old_stdout, old_print = sys.stdout, builtins.print
    sys.stdout = console
    error = None
    try:
        code = compile(source, script, "exec")
        g = {"__name__": "__main__", "__file__": os.path.basename(script), "__builtins__": builtins}
        sys.settrace(_tracer(rt, user_dir))
        try:
            exec(code, g)
        finally:
            sys.settrace(None)
    except ScriptStopped:
        pass
    except SystemExit:
        pass
    except EOFError:
        raise
    except BaseException as exc:  # noqa: BLE001 - the script's error, reported like on the camera
        error = _user_traceback(exc, user_dir)
    finally:
        console.flush()
        sys.stdout, builtins.print = old_stdout, old_print
        sys.meta_path.remove(blocked)
        for name in mods:
            sys.modules.pop(name, None)
        for name, mod in saved.items():
            if mod is not None:
                sys.modules[name] = mod
        sys.path.remove(os.path.dirname(script))
    return error


def _photos(paths):
    out = []
    for p in paths:
        if os.path.isdir(p):
            out += [os.path.join(p, n) for n in sorted(os.listdir(p))
                    if n.lower().endswith((".bmp", ".ppm", ".pgm"))]
        else:
            out.append(p)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="OpenMV script runner (docs/SPEC.md §4.5)")
    ap.add_argument("--script", required=True)
    ap.add_argument("--model", default=models.DEFAULT_MODEL)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--framebuffer", default=None)
    ap.add_argument("--offline", nargs="+", default=None, metavar="PHOTO")
    ap.add_argument("--frames", type=int, default=20)
    ap.add_argument("--out", default=None)
    ap.add_argument("--last-frame", action="store_true", help="with --out: save only the last frame")
    args = ap.parse_args(argv)
    model = models.model(args.model.replace("_", " "))

    if args.offline is not None:
        photos = _photos(args.offline)
        if not photos:
            print(json.dumps({"kind": "error", "text": "nessuna foto (BMP, PPM o PGM)"}))
            return 2
        if args.out:
            os.makedirs(args.out, exist_ok=True)
        real_out = sys.stdout
        emit = lambda obj: (real_out.write(json.dumps(obj) + "\n"), real_out.flush())  # noqa: E731
        link = OfflineLink(photos, args.frames, args.out, emit, every_frame=not args.last_frame)
        rt = Runtime(model, link, args.seed)
        link.hello(rt)
        error = run(args.script, rt)
        if args.out and rt.framebuffer is not None and link.saved < link.index - 1:
            path = os.path.join(args.out, "frame_%03d.bmp" % max(0, link.index - 1))
            rt.framebuffer.save(path)
            emit({"kind": "frame", "index": max(0, link.index - 1), "file": path, "t": round(rt.now, 6)})
        link.done(rt, error)
        return 1 if error else 0

    # Lockstep: the pipes are ours; nothing else may write to stdout.
    rin, wout = sys.stdin.buffer, sys.stdout.buffer
    sys.stdin = io.StringIO("")
    sys.stdout = sys.stderr
    link = PipeLink(rin, wout)
    rt = Runtime(model, link, args.seed, args.framebuffer)
    try:
        link.hello(rt)
        error = run(args.script, rt)
    except (EOFError, ScriptStopped, BrokenPipeError):
        return 0
    rt.publish_framebuffer(force=True)  # the robot controller prints the error (ERROR record)
    link.done(rt, error)
    return 0


if __name__ == "__main__":
    sys.exit(main())
