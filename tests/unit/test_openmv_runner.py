"""The OpenMV runner (libraries/openmv_sim/runner.py): offline mode on photos, errors like
the camera's, and the lockstep protocol with a fake robot controller (virtual time,
frames, UART both ways, determinism). Also: camera models agree with the PROTO choices."""
import os
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LIB = os.path.join(ROOT, "libraries", "openmv_sim")
sys.path.insert(0, LIB)

import image  # noqa: E402
import models  # noqa: E402
import protocol  # noqa: E402

RUNNER = os.path.join(LIB, "runner.py")
ENV = dict(os.environ, PYTHONHASHSEED="0")

BALL_SCRIPT = """
import sensor, time
from pyb import UART
import ustruct
sensor.reset()
sensor.set_pixformat(sensor.RGB565)
sensor.set_framesize(sensor.QQVGA)
sensor.skip_frames(n=2)
uart = UART(3, 115200)
clock = time.clock()
while True:
    clock.tick()
    img = sensor.snapshot()
    blobs = img.find_blobs([(30, 80, 20, 80, 20, 80)], pixels_threshold=4, area_threshold=4)
    if blobs:
        b = max(blobs, key=lambda b: b.pixels())
        img.draw_rectangle(b.rect(), color=(255, 0, 0))
        uart.write(ustruct.pack("<Bhh", 0xAA, b.cx(), b.cy()))
    print("fps %.0f" % clock.fps())
"""


def scene(w, h, x, y):
    img = image.Image(w, h, image.RGB565)
    img.draw_rectangle(0, 0, w, h, color=(30, 110, 40), fill=True)
    img.draw_circle(x, y, 4, color=(255, 110, 20), fill=True)
    return img


def write(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


class OfflineTest(unittest.TestCase):
    def run_offline(self, script_text, photos, frames=6, model=None, extra=()):
        with tempfile.TemporaryDirectory() as d:
            script = os.path.join(d, "main.py")
            write(script, script_text)
            paths = []
            for i, (x, y) in enumerate(photos):
                p = os.path.join(d, "p%d.bmp" % i)
                scene(160, 120, x, y).save(p)
                paths.append(p)
            cmd = [sys.executable, RUNNER, "--offline"] + paths + ["--script", script, "--frames", str(frames),
                                                                   "--out", os.path.join(d, "out")]
            if model:
                cmd += ["--model", model]
            r = subprocess.run(cmd + list(extra), capture_output=True, text=True, timeout=60, env=ENV)
            frames_saved = sorted(os.listdir(os.path.join(d, "out"))) if os.path.isdir(os.path.join(d, "out")) else []
        lines = [__import__("json").loads(line) for line in r.stdout.splitlines() if line.strip()]
        return r, lines, frames_saved

    def test_ball_script(self):
        r, lines, saved = self.run_offline(BALL_SCRIPT, [(100, 40), (60, 90)])
        self.assertEqual(r.returncode, 0, r.stderr)
        uart = [ln["hex"] for ln in lines if ln["kind"] == "uart"]
        self.assertEqual(uart[:2], ["aa64002800", "aa3c005a00"])  # cx, cy of the two photos
        done = lines[-1]
        self.assertEqual(done["kind"], "done")
        self.assertAlmostEqual(done["fps"], 150, delta=10)  # QQVGA: the sensor's 150 fps
        self.assertEqual(len(saved), 6)
        # Deterministic: same photos, same output.
        _, again, _ = self.run_offline(BALL_SCRIPT, [(100, 40), (60, 90)])
        strip = lambda ls: [{k: v for k, v in ln.items() if k != "file"} for ln in ls]  # noqa: E731
        self.assertEqual(strip(lines), strip(again))

    def test_last_frame_only(self):
        r, lines, saved = self.run_offline(BALL_SCRIPT, [(100, 40), (60, 90)], extra=["--last-frame"])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(saved, ["frame_005.bmp"])  # the 6th and last frame, with its drawings
        frames = [ln for ln in lines if ln["kind"] == "frame"]
        self.assertEqual([f["index"] for f in frames], [5])
        _, every, _ = self.run_offline(BALL_SCRIPT, [(100, 40), (60, 90)])
        same = lambda ls: [ln for ln in ls if ln["kind"] in ("uart", "print", "done")]  # noqa: E731
        self.assertEqual(same(lines), same(every))  # saving changes nothing else

    def test_error_like_the_camera(self):
        text = "import sensor\nsensor.reset()\nx = 1\ny = undefined_name + x\n"
        r, lines, _ = self.run_offline(text, [(10, 10)])
        self.assertEqual(r.returncode, 1)
        err = [ln["text"] for ln in lines if ln["kind"] == "error"][0]
        self.assertIn('File "main.py", line 4', err)
        self.assertIn("NameError", err)
        self.assertNotIn("runner.py", err)

    def test_snapshot_needs_reset(self):
        r, lines, _ = self.run_offline("import sensor\nsensor.snapshot()\n", [(10, 10)])
        self.assertIn("sensor.reset()", [ln for ln in lines if ln["kind"] == "error"][0]["text"])

    def test_slow_script_lowers_fps(self):
        slow = BALL_SCRIPT.replace("    print(", "    for i in range(10000):\n        pass\n    print(")
        _, lines, _ = self.run_offline(slow, [(100, 40)], frames=5)
        self.assertLess(lines[-1]["fps"], 75)  # 20000 lines per frame cost about 20 ms

    def test_unwired_uart_and_models(self):
        text = "from pyb import UART\nu = UART(1, 115200)\nu.write(b'x')\nimport sensor\nsensor.reset()\n" \
               "sensor.set_framesize(sensor.QQVGA)\nsensor.snapshot()\n"
        _, lines, _ = self.run_offline(text, [(10, 10)], frames=1)
        self.assertTrue(any("UART(1)" in ln.get("text", "") for ln in lines if ln["kind"] == "print"))
        self.assertFalse(any(ln["kind"] == "uart" for ln in lines))
        _, lines, _ = self.run_offline("import pyb\n", [(10, 10)], frames=1, model="OpenMV_RT1062")
        self.assertIn("ImportError", [ln for ln in lines if ln["kind"] == "error"][0]["text"])


class FakeController:
    """Plays the robot controller: 4 ms steps, frames at the sensor's rate, UART echo."""

    def __init__(self, script, dt=0.004):
        self.dt = dt
        self.p = subprocess.Popen([sys.executable, RUNNER, "--script", script], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, env=ENV)
        tag, self.hello, _ = protocol.read_message(self.p.stdout)
        assert tag == "HELO", tag

    def run(self, steps, rx_at=None):
        """Returns all records the runner sent, and the times of the frames it asked for."""
        records, snaps, waits = [], [], []
        self.ahead = []  # output stamped later than the time the runner had been given
        t, pending, last_ready = 0.0, None, -1.0
        budget = t + self.dt
        protocol.write_message(self.p.stdin, "STEP", {"t": budget, "start": t})
        for step in range(steps):
            if pending is None:
                tag, ctl, data = protocol.read_message(self.p.stdout)
                assert tag in ("WAIT", "SNAP", "DONE"), tag
                got = protocol.decode_records(data)
                self.ahead += [r for r in got if r[1] > budget + 1e-6]
                records += got
                if tag == "DONE":
                    break
                if tag == "WAIT":
                    waits.append(float(ctl["t"]))
                if tag == "SNAP":
                    period = float(ctl["period"])
                    want = float(ctl["t"])
                    k = max(int(want / period) + 1, int(last_ready / period + 1e-9) + 1)
                    pending = (ctl, k * period)
                    snaps.append(want)
            t += self.dt
            rx = []
            if rx_at is not None and abs(t - rx_at) < self.dt / 2:
                rx = [(protocol.UART_RX, t, b"\x05\x06")]
            if pending is not None and pending[1] <= t + self.dt:
                ctl, ready = pending
                w, h = int(ctl["w"]), int(ctl["h"])
                img = scene(w, h, 20 + int(ready * 1000) % 100, 60)
                budget = max(t + self.dt, ready)
                protocol.write_message(self.p.stdin, "STEP", {"t": t + self.dt}, protocol.encode_records(rx))
                protocol.write_message(self.p.stdin, "FRAM", {"t": t + self.dt, "ready": ready, "w": w, "h": h,
                                                              "gray": 0, "exposure": 8000, "gain": 3, "rgb": "0,0,0",
                                                              "start": ready - 0.01}, img._px.tobytes())
                last_ready, pending = ready, None
            elif pending is None:
                budget = t + self.dt
                protocol.write_message(self.p.stdin, "STEP", {"t": budget}, protocol.encode_records(rx))
        protocol.write_message(self.p.stdin, "QUIT")
        self.p.stdin.close()
        self.p.wait(timeout=20)
        self.p.stdout.close()
        return records, snaps, waits


class LockstepTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)

    def script(self, text):
        path = os.path.join(self.dir.name, "main.py")
        write(path, text)
        return path

    def test_frames_time_and_determinism(self):
        path = self.script(BALL_SCRIPT)
        fc = FakeController(path)
        self.assertEqual(fc.hello["sensor"], "OV7725")
        self.assertEqual(fc.hello["native"], "640,480")
        records, snaps, waits = fc.run(150)
        uart = [(t, d) for k, t, d in records if k == protocol.UART_TX and len(d) > 4]
        self.assertGreater(len(uart), 10)
        # After reset (0.2 s) and two skipped frames, packets come at the frame rate.
        self.assertGreater(uart[0][0], 0.2)
        gaps = [b[0] - a[0] for a, b in zip(uart, uart[1:])]
        self.assertAlmostEqual(sum(gaps) / len(gaps), 1 / 150, delta=0.0015)
        # The script never runs ahead of the time it was given.
        for a, b in zip(waits, waits[1:]):
            self.assertGreaterEqual(b, a)
        # Same run, same bytes.
        again, _, _ = FakeController(path).run(150)
        self.assertEqual(records, again)

    def test_never_ahead_of_the_simulation(self):
        # After sensor.reset() (0.2 s) the next lines run only once the robot is at 0.2 s.
        path = self.script("import sensor, time\nsensor.reset()\nprint('t', time.ticks_ms())\n")
        fc = FakeController(path)
        records, _, _ = fc.run(80)
        printed = [(t, d) for k, t, d in records if k == protocol.PRINT]
        self.assertTrue(printed and printed[0][0] >= 0.2, printed)
        self.assertEqual(fc.ahead, [])

    def test_script_inside_the_library_folder(self):
        # The preview script lives in libraries/openmv_sim/scripts/: the runner's own files are
        # never charged as script lines (that nested the waits and broke the protocol).
        fc = FakeController(os.path.join(LIB, "scripts", "anteprima.py"))
        _, snaps, waits = fc.run(250)
        self.assertGreater(len(snaps), 10)
        self.assertEqual(waits, sorted(waits))
        self.assertEqual(fc.ahead, [])

    def test_uart_from_the_robot(self):
        path = self.script("""
from pyb import UART
import time
u = UART(3, 115200, timeout=50)
data = u.read(2)
t = time.ticks_ms()
u.write(bytes([data[0] + 1, data[1] + 1]) if data else b'none')
print('got', data, t)
""")
        records, _, _ = FakeController(path).run(40, rx_at=0.02)
        uart = [d for k, t, d in records if k == protocol.UART_TX]
        self.assertEqual(uart[0], (115200).to_bytes(4, "big"))  # opened: baud rate, no data
        self.assertEqual(uart[1][4:], b"\x06\x07")  # 4 bytes of baud rate, then the data
        printed = [d.decode() for k, t, d in records if k == protocol.PRINT]
        self.assertTrue(printed and re.match(r"got b'\\x05\\x06' (19|2\d)", printed[0]), printed)


class TracerTest(unittest.TestCase):
    """The per-line clock of runner.py, with a stub runtime."""

    class Rt:
        def __init__(self):
            self.now, self.t_end, self.line_s, self.waits = 1.0, 0.5, 1e-6, 0
            self.link = self

        def wait(self, rt):
            self.waits += 1
            self.t_end += 0.1

    def test_a_line_waits_until_the_simulation_gets_there(self):
        import runner
        rt = self.Rt()
        local = runner._tracer(rt, os.path.dirname(os.path.abspath(__file__)) + os.sep)(
            sys._getframe(), "call", None)
        local(sys._getframe(), "line", None)
        self.assertGreaterEqual(rt.t_end, rt.now)
        self.assertGreater(rt.waits, 1)  # one STEP was not enough

    def test_the_library_is_never_charged(self):
        import types
        import runner
        glob = runner._tracer(self.Rt(), LIB + os.sep)  # a script right in the library folder
        frame = lambda path: types.SimpleNamespace(f_code=types.SimpleNamespace(co_filename=path))  # noqa: E731
        self.assertIsNone(glob(frame(os.path.join(LIB, "runner.py")), "call", None))
        self.assertIsNotNone(glob(frame(os.path.join(LIB, "scripts", "main.py")), "call", None))


class ModelsTest(unittest.TestCase):
    def test_proto_choices_exist(self):
        with open(os.path.join(ROOT, "protos", "IcaroRobot.proto"), encoding="utf-8") as f:
            text = f.read()
        choices = re.search(r'SFString\{([^}]*)\}\s+omniCameraModel', text).group(1)
        names = re.findall(r'"([^"]+)"', choices)
        self.assertEqual(sorted(names), sorted(models.MODELS))
        for name in names:
            m = models.model(name)
            self.assertIn(m["wired_uart"], m["uarts"])
            self.assertGreater(models.frame_rate(m, 320, 240), 10)


if __name__ == "__main__":
    unittest.main()
