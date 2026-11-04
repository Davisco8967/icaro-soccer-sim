"""The OpenMV MicroPython modules a script imports (sensor, time, pyb, machine, omv...),
simulated on top of a runtime (runner.Runtime): virtual time, frames, UART, prints.

Only what a camera script for a soccer robot uses; anything else raises an error that says
it is not simulated, so a script never silently does something different.
"""
import gc as _gc
import json as _json
import math
import random as _random
import struct as _struct
import types

import image
import models

# ---- Sensor --------------------------------------------------------------------------------


class SensorState:
    def __init__(self):
        self.ready = False
        self.pixformat = image.RGB565
        self.framesize = "QVGA"
        self.window = None  # (x, y, w, h) inside the frame size
        self.auto_gain, self.gain_db, self.gain_ceiling = True, None, None
        self.auto_exposure, self.exposure_us = True, None
        self.auto_wb, self.rgb_gain_db = True, None
        self.brightness = self.contrast = self.saturation = 0
        self.hmirror = self.vflip = False
        self.framerate = None
        # Reported by the last frame.
        self.last = {"exposure": 10000.0, "gain": 0.0, "rgb": (0.0, 0.0, 0.0)}


def _framesize_names():
    return {name: i for i, name in enumerate(models.FRAMESIZES)}


def build_sensor(rt):
    m = rt.m
    st = rt.sensor_state = SensorState()
    mod = types.ModuleType("sensor")
    names = _framesize_names()
    for name, i in names.items():
        setattr(mod, name, i)
    sizes = {i: models.FRAMESIZES[n] for n, i in names.items()}
    index_name = {i: n for n, i in names.items()}
    mod.BINARY, mod.GRAYSCALE, mod.RGB565, mod.BAYER, mod.YUV422, mod.JPEG = (
        image.BINARY, image.GRAYSCALE, image.RGB565, image.BAYER, image.YUV422, image.JPEG)
    mod.OV7725, mod.OV5640, mod.OV2640, mod.OV9650, mod.MT9V034 = 0x77, 0x5640, 0x26, 0x96, 0x13
    native_w, native_h = m["sensor_info"]["native"]

    def need_reset():
        if not st.ready:
            raise RuntimeError("Sensor not initialized: chiama sensor.reset() all'inizio dello script")

    def reset():
        rt.sensor_state.__init__()
        st.ready = True
        rt.charge(m["reset_s"])

    def set_pixformat(fmt):
        need_reset()
        if fmt not in (image.RGB565, image.GRAYSCALE):
            raise ValueError("pixformat non simulato: usa sensor.RGB565 o sensor.GRAYSCALE")
        st.pixformat = fmt

    def set_framesize(fs):
        need_reset()
        if fs not in sizes:
            raise ValueError("Invalid framesize")
        w, h = sizes[fs]
        if w > native_w or h > native_h:
            raise ValueError("Frame size %dx%d not supported by the %s" % (w, h, m["sensor"]))
        st.framesize = index_name[fs]
        st.window = None

    def frame_wh():
        return models.FRAMESIZES[st.framesize]

    def set_windowing(roi, *rest):
        need_reset()
        if rest:
            roi = (roi,) + rest
        fw, fh = frame_wh()
        if len(roi) == 2:
            w, h = int(roi[0]), int(roi[1])
            x, y = (fw - w) // 2, (fh - h) // 2
        else:
            x, y, w, h = (int(v) for v in roi[:4])
        if w <= 0 or h <= 0 or x < 0 or y < 0 or x + w > fw or y + h > fh:
            raise ValueError("Invalid ROI dimensions!")
        st.window = (x, y, w, h)

    def get_windowing():
        fw, fh = frame_wh()
        return st.window or (0, 0, fw, fh)

    def width():
        return get_windowing()[2]

    def height():
        return get_windowing()[3]

    def settings():
        fw, fh = frame_wh()
        fps = models.frame_rate(m, fw, fh)
        period = 1.0 / (min(fps, st.framerate) if st.framerate else fps)
        nan = float("nan")
        return {
            "w": fw, "h": fh, "win": list(st.window) if st.window else [0, 0, 0, 0],
            "gray": st.pixformat == image.GRAYSCALE, "period": period, "readout": 1.0 / fps,
            "ae": st.auto_exposure, "agc": st.auto_gain, "awb": st.auto_wb,
            "gain": nan if st.gain_db is None else float(st.gain_db),
            "exposure": nan if st.exposure_us is None else float(st.exposure_us),
            "rgb": [nan] * 3 if st.rgb_gain_db is None else [float(v) for v in st.rgb_gain_db],
            "ceiling": nan if st.gain_ceiling is None else float(st.gain_ceiling),
            "brightness": st.brightness, "contrast": st.contrast, "saturation": st.saturation,
            "hmirror": st.hmirror, "vflip": st.vflip,
        }

    def snapshot():
        need_reset()
        rt.publish_framebuffer()
        img, info = rt.link.snap(rt, settings())
        st.last = info
        rt.framebuffer = img
        rt.frames += 1
        rt.charge_op("snapshot", 1)
        rt.charge_op("copy", img.width() * img.height() * 0.1)
        return img

    def skip_frames(n=None, time=None):
        need_reset()
        if n is None and time is None:
            time = 300
        if n is not None:
            for _ in range(int(n)):
                snapshot()
        else:
            end = rt.now + time / 1000.0
            while rt.now < end:
                snapshot()

    def set_auto_gain(enable, gain_db=None, gain_db_ceiling=None):
        st.auto_gain = bool(enable)
        st.gain_db = None if enable else (gain_db if gain_db is not None else st.last["gain"])
        if gain_db_ceiling is not None:
            st.gain_ceiling = float(gain_db_ceiling)

    def set_auto_exposure(enable, exposure_us=None):
        st.auto_exposure = bool(enable)
        st.exposure_us = None if enable else (exposure_us if exposure_us is not None else st.last["exposure"])

    def set_auto_whitebal(enable, rgb_gain_db=None):
        st.auto_wb = bool(enable)
        st.rgb_gain_db = None if enable else tuple(rgb_gain_db if rgb_gain_db is not None else st.last["rgb"])

    def clamp3(v):
        v = int(v)
        if not -3 <= v <= 3:
            raise ValueError("valore tra -3 e 3")
        return v

    def set_brightness(v):
        st.brightness = clamp3(v)

    def set_contrast(v):
        st.contrast = clamp3(v)

    def set_saturation(v):
        st.saturation = clamp3(v)

    def set_gainceiling(v):
        st.gain_ceiling = 20 * math.log10(max(2, int(v)))

    def set_hmirror(b):
        st.hmirror = bool(b)

    def set_vflip(b):
        st.vflip = bool(b)

    def set_framerate(fps):
        st.framerate = max(1, int(fps))

    def alloc_extra_fb(w, h, fmt):
        return image.Image(int(w), int(h), fmt)

    mod.reset = reset
    mod.sleep = lambda enable: None
    mod.shutdown = lambda enable: None
    mod.flush = lambda: None
    mod.set_pixformat = set_pixformat
    mod.get_pixformat = lambda: st.pixformat
    mod.set_framesize = set_framesize
    mod.get_framesize = lambda: names[st.framesize]
    mod.set_windowing = set_windowing
    mod.get_windowing = get_windowing
    mod.width, mod.height = width, height
    mod.snapshot = snapshot
    mod.skip_frames = skip_frames
    mod.get_fb = lambda: rt.framebuffer
    mod.get_id = lambda: m["sensor_info"]["id"]
    mod.set_auto_gain = set_auto_gain
    mod.set_auto_exposure = set_auto_exposure
    mod.set_auto_whitebal = set_auto_whitebal
    mod.get_gain_db = lambda: st.last["gain"]
    mod.get_exposure_us = lambda: int(st.last["exposure"])
    mod.get_rgb_gain_db = lambda: tuple(st.last["rgb"])
    mod.set_brightness, mod.set_contrast, mod.set_saturation = set_brightness, set_contrast, set_saturation
    mod.set_gainceiling = set_gainceiling
    mod.set_quality = lambda q: None
    mod.set_colorbar = lambda b: None
    mod.set_hmirror, mod.get_hmirror = set_hmirror, lambda: st.hmirror
    mod.set_vflip, mod.get_vflip = set_vflip, lambda: st.vflip
    mod.set_transpose = lambda b: None
    mod.set_auto_rotation = lambda b: None
    mod.set_framerate = set_framerate
    mod.get_framerate = lambda: st.framerate or 0
    mod.set_framebuffers = lambda n: None
    mod.disable_full_flush = lambda b=True: None
    mod.set_lens_correction = lambda *a: None
    mod.alloc_extra_fb = alloc_extra_fb
    mod.dealloc_extra_fb = lambda: None
    mod.ioctl = lambda *a: None
    return mod


# ---- Time ----------------------------------------------------------------------------------


class Clock:
    def __init__(self, rt):
        self._rt = rt
        self._t0 = rt.now
        self._fps = 0.0

    def tick(self):
        self._t0 = self._rt.now

    def fps(self):
        dt = self._rt.now - self._t0
        # Smoothed like the firmware's (frames per second over the last ticks).
        now = 1.0 / dt if dt > 0 else 0.0
        self._fps = now if self._fps == 0 else 0.8 * self._fps + 0.2 * now
        return self._fps

    def avg(self):
        return (self._rt.now - self._t0) * 1000.0

    def reset(self):
        self._t0 = self._rt.now

    def __repr__(self):
        return "<Clock fps=%.1f>" % self._fps


def build_time(rt):
    mod = types.ModuleType("time")
    base = 1767225600  # 2026-01-01, for time.time()
    mod.ticks_ms = lambda: int(rt.now * 1000)
    mod.ticks_us = lambda: int(rt.now * 1e6)
    mod.ticks_cpu = lambda: int(rt.now * 1e6)
    mod.ticks_diff = lambda new, old: new - old
    mod.ticks_add = lambda t, d: t + d

    def sleep(s):
        rt.charge(max(0.0, float(s)))

    mod.sleep = sleep
    mod.sleep_ms = lambda ms: sleep(ms / 1000.0)
    mod.sleep_us = lambda us: sleep(us / 1e6)
    mod.time = lambda: base + int(rt.now)
    mod.time_ns = lambda: int((base + rt.now) * 1e9)
    mod.localtime = lambda secs=None: (2026, 1, 1, 0, 0, int(rt.now) % 60, 3, 1)
    mod.mktime = lambda tup: base
    mod.clock = lambda: Clock(rt)
    mod.Clock = lambda: Clock(rt)
    return mod


# ---- UART, LED, pins (pyb and machine) ---------------------------------------------------


class UART:
    """Camera UART. Only the bus wired to the robot (models.py "wired_uart") is connected."""

    _warned = set()

    def __init__(self, rt, bus, baudrate=9600, bits=8, parity=None, stop=1, timeout=0, timeout_char=0,
                 read_buf_len=64, rxbuf=None, **kwargs):
        self._rt, self._bus = rt, bus
        if bus not in rt.m["uarts"]:
            raise ValueError("UART(%r) doesn't exist" % (bus,))
        self.init(baudrate, bits, parity, stop, timeout=timeout, timeout_char=timeout_char,
                  read_buf_len=rxbuf if rxbuf is not None else read_buf_len)

    def init(self, baudrate=9600, bits=8, parity=None, stop=1, timeout=0, timeout_char=0, read_buf_len=64,
             **kwargs):
        self._baud = int(baudrate)
        self._timeout = timeout / 1000.0
        self._rx_len = max(1, int(kwargs.get("rxbuf", read_buf_len)))
        self._wired = self._bus == self._rt.m["wired_uart"]
        if not self._wired and self._bus not in UART._warned:
            UART._warned.add(self._bus)
            self._rt.console("UART(%d) non è collegata al robot: il cavo è su UART(%d)" % (
                self._bus, self._rt.m["wired_uart"]))
        if self._wired:
            self._rt.uart_baud = self._baud
            self._rt.emit_uart(b"")  # tells the robot side the baud rate (no data)

    def deinit(self):
        pass

    def _byte_time(self):
        return 10.0 / self._baud

    def write(self, buf):
        if isinstance(buf, str):
            buf = buf.encode()
        data = bytes(buf)
        if self._wired:
            self._rt.uart_baud = self._baud
            self._rt.emit_uart(data)
        # Blocking write: returns when the bytes have been shifted out.
        self._rt.charge(len(data) * self._byte_time())
        return len(data)

    def writechar(self, c):
        self.write(bytes([c & 255]))

    def _wait(self, n=1):
        """Waits up to the timeout for n bytes."""
        rt = self._rt
        end = rt.now + self._timeout
        while self.any() < n and rt.now < end:
            rt.charge(min(0.0005, end - rt.now) or 0.0005)

    def any(self):
        return self._rt.uart_available(self._rx_len) if self._wired else 0

    def read(self, n=None):
        if not self._wired:
            return None
        self._wait(1 if n is None else max(1, n))
        data = self._rt.uart_read(n, self._rx_len)
        return data or None

    def readinto(self, buf, n=None):
        data = self.read(len(buf) if n is None else n)
        if not data:
            return None
        buf[:len(data)] = data
        return len(data)

    def readline(self):
        if not self._wired:
            return None
        self._wait(1)
        out = b""
        while True:
            c = self._rt.uart_read(1, self._rx_len)
            if not c:
                break
            out += c
            if c == b"\n":
                break
        return out or None

    def readchar(self):
        c = self.read(1)
        return c[0] if c else -1

    def sendbreak(self):
        pass


class LED:
    def __init__(self, rt, n):
        self._rt, self._n = rt, n
        self._on = False

    def on(self):
        self._set(True)

    def off(self):
        self._set(False)

    def toggle(self):
        self._set(not self._on)

    def value(self, v=None):
        if v is None:
            return int(self._on)
        self._set(bool(v))

    def intensity(self, v=None):
        if v is None:
            return 255 if self._on else 0
        self._set(v > 0)

    def _set(self, on):
        if on != self._on:
            self._on = on
            self._rt.emit_led(self._n, on)


class Pin:
    IN, OUT, OUT_PP, OUT_OD, AF_PP, ANALOG = 0, 1, 1, 2, 3, 4
    PULL_NONE, PULL_UP, PULL_DOWN = 0, 1, 2
    IRQ_RISING, IRQ_FALLING = 1, 2

    def __init__(self, name, mode=0, pull=0, *args, **kwargs):
        self._name, self._v = name, 0

    def value(self, v=None):
        if v is None:
            return self._v
        self._v = 1 if v else 0

    def on(self):
        self._v = 1

    def off(self):
        self._v = 0

    high, low = on, off

    def irq(self, *a, **k):
        return None

    def init(self, *a, **k):
        pass

    def name(self):
        return str(self._name)


class _NotSimulated:
    def __init__(self, name):
        self._name = name

    def __call__(self, *a, **k):
        raise image.NotSimulatedError(self._name + " non è simulato (solo UART verso il robot)")


def build_pyb(rt):
    mod = types.ModuleType("pyb")
    mod.UART = lambda bus, baudrate=9600, *a, **k: UART(rt, bus, baudrate, *a, **k)
    mod.LED = lambda n: rt.led(n)
    mod.Pin = Pin
    mod.delay = lambda ms: rt.charge(ms / 1000.0)
    mod.udelay = lambda us: rt.charge(us / 1e6)
    mod.millis = lambda: int(rt.now * 1000)
    mod.micros = lambda: int(rt.now * 1e6)
    mod.elapsed_millis = lambda start: int(rt.now * 1000) - start
    mod.elapsed_micros = lambda start: int(rt.now * 1e6) - start
    mod.freq = lambda *a: (480000000, 240000000, 120000000, 120000000)
    mod.hard_reset = mod.soft_reset = lambda: (_ for _ in ()).throw(SystemExit())
    mod.wfi = lambda: rt.charge(0.0001)
    mod.disable_irq = lambda: True
    mod.enable_irq = lambda state=True: None
    mod.unique_id = lambda: b"\x00" * 12
    mod.I2C = _NotSimulated("pyb.I2C")
    mod.SPI = _NotSimulated("pyb.SPI")
    mod.CAN = _NotSimulated("pyb.CAN")
    mod.Timer = _NotSimulated("pyb.Timer")
    mod.ExtInt = _NotSimulated("pyb.ExtInt")
    mod.Servo = _NotSimulated("pyb.Servo")
    mod.ADC = _NotSimulated("pyb.ADC")
    mod.USB_VCP = _NotSimulated("pyb.USB_VCP")
    return mod


def build_machine(rt):
    mod = types.ModuleType("machine")
    mod.UART = lambda bus, baudrate=9600, *a, **k: UART(rt, bus, baudrate, *a, **k)
    mod.Pin = Pin
    leds = {"LED_RED": 1, "LED_GREEN": 2, "LED_BLUE": 3, "LED_IR": 4}
    mod.LED = lambda name: rt.led(leds.get(name, name))
    mod.freq = lambda *a: 480000000
    mod.reset = mod.soft_reset = lambda: (_ for _ in ()).throw(SystemExit())
    mod.unique_id = lambda: b"\x00" * 12
    mod.idle = lambda: rt.charge(0.0001)
    mod.lightsleep = mod.deepsleep = lambda ms=0: rt.charge(ms / 1000.0)
    mod.disable_irq = lambda: True
    mod.enable_irq = lambda state=True: None
    mod.I2C = _NotSimulated("machine.I2C")
    mod.SoftI2C = _NotSimulated("machine.SoftI2C")
    mod.SPI = _NotSimulated("machine.SPI")
    mod.Timer = _NotSimulated("machine.Timer")
    mod.PWM = _NotSimulated("machine.PWM")
    mod.ADC = _NotSimulated("machine.ADC")
    return mod


def build_misc(rt):
    """omv, micropython, gc, ustruct, ujson, urandom, utime..."""
    m = rt.m
    omv = types.ModuleType("omv")
    omv.version_string = lambda: "4.5.0"
    omv.version_major, omv.version_minor, omv.version_patch = (lambda: 4), (lambda: 5), (lambda: 0)
    omv.arch = lambda: m["arch"]
    omv.board_type = lambda: m["board"]
    omv.board_id = lambda: "0" * 24
    omv.disable_fb = lambda disable=None: False
    omv.enable_fb = lambda enable=None: True

    mp = types.ModuleType("micropython")
    mp.const = lambda x: x
    mp.opt_level = lambda *a: 0
    mp.mem_info = lambda *a: None
    mp.qstr_info = lambda *a: None
    mp.stack_use = lambda: 1024
    mp.heap_lock = lambda: None
    mp.heap_unlock = lambda: 0
    mp.alloc_emergency_exception_buf = lambda n: None
    mp.schedule = lambda f, arg: f(arg)
    mp.kbd_intr = lambda c: None
    mp.native = mp.viper = lambda f: f

    gc = types.ModuleType("gc")
    gc.collect = lambda: rt.charge(0.0005)
    gc.mem_free = lambda: 240 * 1024
    gc.mem_alloc = lambda: 16 * 1024
    gc.enable, gc.disable = _gc.enable, (lambda: None)
    gc.isenabled = _gc.isenabled
    gc.threshold = lambda *a: -1

    rnd = types.ModuleType("random")
    gen = _random.Random(rt.seed)
    for name in ("random", "randint", "randrange", "uniform", "choice", "seed", "getrandbits", "shuffle"):
        setattr(rnd, name, getattr(gen, name))

    return {"omv": omv, "micropython": mp, "gc": gc, "random": rnd, "urandom": rnd,
            "ustruct": _struct, "struct": _struct, "ujson": _json, "json": _json}


def build_all(rt):
    """name -> module object for sys.modules, before the script runs."""
    mods = {"sensor": build_sensor(rt), "image": image}
    t = build_time(rt)
    mods["time"] = mods["utime"] = t
    mods["machine"] = build_machine(rt)
    if rt.m["has_pyb"]:
        mods["pyb"] = build_pyb(rt)
    mods.update(build_misc(rt))
    return mods


def blocked_modules(m):
    """Modules that exist on CPython but not on this camera: importing them is an error."""
    names = ["socket", "threading", "subprocess", "multiprocessing", "asyncio", "tkinter", "numpy", "cv2"]
    if not m["has_pyb"]:
        names.append("pyb")
    return names

