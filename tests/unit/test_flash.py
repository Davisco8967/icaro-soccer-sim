"""Unit tests of scripts/flash.py: USB ports of the robots over TCP, programs on extern robots
(docs/TEENSY_VIRTUALE.md §4). Real sockets on 127.0.0.1 and real child processes (Python)."""

import os
import socket
import sys
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                                "scripts"))

import flash  # noqa: E402


def wait_for(check, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        if check():
            return True
        time.sleep(0.01)
    return check()


class FakeProgram:
    def __init__(self):
        self.got = b""

    def send(self, data):
        self.got += data


class HelpersTest(unittest.TestCase):
    def test_ports_and_escape(self):
        self.assertEqual([flash.usb_port(r) for r in flash.ROBOTS], [8651, 8652, 8653, 8654])
        self.assertEqual(flash.usb_port("blu1", base=9000), 9003)
        self.assertEqual(flash.escape(b"a\xffb\xff\xff"), b"a\xff\xffb\xff\xff\xff\xff")

    def test_webots_home(self):
        self.assertEqual(flash.webots_home("/Applications/Webots.app/Contents/MacOS/webots", env={}),
                         "/Applications/Webots.app")
        self.assertEqual(flash.webots_home("C:\\Program Files\\Webots\\msys64\\mingw64\\bin\\webots.exe", env={}),
                         "C:\\Program Files\\Webots")
        self.assertEqual(flash.webots_home("/usr/local/webots/webots", env={}), "/usr/local/webots")
        self.assertEqual(flash.webots_home("/usr/local/webots/webots", env={"WEBOTS_HOME": "/opt/w"}), "/opt/w")

    def test_controller_env(self):
        base = {"PATH": "/usr/bin", "WEBOTS_ROBOT_NAME": "test_flash", "WEBOTS_INSTANCE_PATH": "/tmp/webots/u/1234/",
                "LD_LIBRARY_PATH": "/x", "HOME": "/home/u"}
        env = flash.controller_env("/usr/local/webots", 1250, "giallo1", base=base, platform="linux")
        self.assertEqual(env["WEBOTS_CONTROLLER_URL"], "ipc://1250/giallo1")
        self.assertEqual(env["WEBOTS_HOME"], "/usr/local/webots")
        self.assertEqual(env["ICARO_USB_SERIAL"], "stdio")
        self.assertEqual(env["LD_LIBRARY_PATH"], "/usr/local/webots/lib/controller:/x")
        self.assertEqual(env["PYTHONPATH"], "/usr/local/webots/lib/controller/python")
        self.assertNotIn("WEBOTS_ROBOT_NAME", env)  # the caller's robot is not the program's
        self.assertNotIn("WEBOTS_INSTANCE_PATH", env)
        self.assertEqual(env["HOME"], "/home/u")
        mac = flash.controller_env("/Applications/Webots.app", 1234, "blu2", base={}, platform="darwin")
        self.assertEqual(mac["DYLD_LIBRARY_PATH"], "/Applications/Webots.app/Contents/lib/controller")
        win = flash.controller_env("C:\\W", 1234, "blu1", base={"PATH": "C:\\Windows"}, platform="win32")
        parts = win["PATH"].split(";")
        self.assertEqual(len(parts), 3)
        self.assertTrue(parts[0].endswith("controller") and "mingw64" in parts[1] and parts[2] == "C:\\Windows")
        self.assertNotIn("LD_LIBRARY_PATH", win)

    def test_webots_port_of(self):
        self.assertEqual(flash.webots_port_of({"WEBOTS_INSTANCE_PATH": "/tmp/webots/claude/12346/"}), 12346)
        self.assertEqual(flash.webots_port_of({"WEBOTS_INSTANCE_PATH": "C:\\Temp\\webots\\u\\1240\\"}), 1240)
        self.assertEqual(flash.webots_port_of({}), 1234)

    def test_extern_announced(self):
        # Webots --extern-urls (R2025a, worlds/campo_prova.wbt), and its INFO line.
        self.assertEqual(flash.extern_announced("ipc://1290/giallo1"), (1290, "giallo1"))
        self.assertEqual(flash.extern_announced("ipc://1234/yellow 1\r"), (1234, "yellow 1"))
        self.assertIsNone(flash.extern_announced("tcp://<ip_address>:1290/giallo1"))
        self.assertEqual(flash.extern_announced("INFO: 'giallo1' extern controller: Waiting for local or remote "
                                                "connection on port 1251 targeting robot named 'giallo1'."),
                         (1251, "giallo1"))
        self.assertEqual(flash.extern_announced("INFO: 'yellow 1' extern controller: Waiting for local or remote "
                                                "connection on port 1234 targeting robot named 'yellow 1' (yellow%201)."),
                         (1234, "yellow 1"))
        self.assertIsNone(flash.extern_announced("INFO: ir_ball: Starting controller"))


class UsbPortTest(unittest.TestCase):
    def setUp(self):
        self.port = flash.UsbPort(0, history=16)
        self.port.listen()
        self.program = FakeProgram()
        self.port.attach(self.program)

    def tearDown(self):
        self.port.close()

    def connect(self):
        c = socket.create_connection(("127.0.0.1", self.port.number), timeout=5)
        self.addCleanup(c.close)
        return c

    def test_monitor_opens_and_closes_the_port(self):
        self.assertNotEqual(self.port.number, 0)
        self.assertEqual(self.program.got, b"")  # a board boots with the port closed
        a = self.connect()
        self.assertTrue(wait_for(lambda: self.program.got == flash.PORT_OPEN))
        b = self.connect()  # a second monitor: still open, no news
        self.assertTrue(wait_for(lambda: len(self.port.clients) == 2))
        a.sendall(b"go\xff\n")
        self.assertTrue(wait_for(lambda: self.program.got == flash.PORT_OPEN + b"go\xff\xff\n"))
        self.port.output(b"hello\r\n")
        self.assertEqual(a.recv(100), b"hello\r\n")
        self.assertEqual(b.recv(100), b"hello\r\n")
        a.close()
        self.assertTrue(wait_for(lambda: len(self.port.clients) == 1))
        self.assertEqual(self.program.got, flash.PORT_OPEN + b"go\xff\xff\n")
        b.close()
        self.assertTrue(wait_for(lambda: self.program.got.endswith(flash.PORT_CLOSED)))

    def test_new_program_hears_the_open_port(self):
        self.connect()
        self.assertTrue(wait_for(lambda: self.port.is_open))
        other = FakeProgram()
        self.port.attach(other)
        self.assertEqual(other.got, flash.PORT_OPEN)

    def test_app_view_and_history(self):
        self.port.set_monitor(True)
        self.assertEqual(self.program.got, flash.PORT_OPEN)
        self.port.output(b"0123456789")
        data, offset = self.port.read(0)
        self.assertEqual((data, offset), (b"0123456789", 10))
        self.port.output(b"abcdefghij")  # 20 bytes written, 16 kept
        data, offset = self.port.read(10)
        self.assertEqual((data, offset), (b"abcdefghij", 20))
        self.assertEqual(self.port.read(0), (b"456789abcdefghij", 20))
        self.assertEqual(self.port.read(20), (b"", 20))
        self.port.type(b"x")
        self.port.set_monitor(False)
        self.assertEqual(self.program.got, flash.PORT_OPEN + b"x" + flash.PORT_CLOSED)


ECHO = r"""
import os, sys
sys.stdout.write(os.environ.get("WEBOTS_CONTROLLER_URL", "") + " " + os.environ.get("ICARO_USB_SERIAL", "") + "\n")
sys.stdout.flush()
sys.stderr.write("wiring: no such pin\n")
sys.stderr.flush()
while True:
    data = sys.stdin.buffer.read1(100)
    if not data:
        break
    sys.stdout.buffer.write(b"<" + data + b">")
    sys.stdout.flush()
"""


class ProgramTest(unittest.TestCase):
    def test_board_flash_echo_and_stop(self):
        board = flash.Board("giallo2", "/opt/webots", 1250, cwd=os.getcwd(), usb_number=0)
        self.addCleanup(board.close)
        p1 = board.flash([sys.executable, "-c", ECHO], label="eco")
        self.assertTrue(wait_for(lambda: b"\n" in board.usb.read(0)[0]))
        self.assertEqual(board.usb.read(0)[0], b"ipc://1250/giallo2 stdio\n")
        board.usb.type(b"a\xff")
        self.assertTrue(wait_for(lambda: board.usb.read(0)[0].endswith(b"<a\xff\xff>")))
        self.assertTrue(wait_for(lambda: list(p1.errors) == ["wiring: no such pin"]))
        state = board.state()
        self.assertEqual((state["programma"], state["acceso"], state["caricamenti"]), ("eco", True, 1))
        # Flash again: the old program is stopped, the new one starts.
        p2 = board.flash([sys.executable, "-c", "print('due')"], label="due")
        self.assertFalse(p1.running)
        p2.wait_output(5)
        self.assertTrue(wait_for(lambda: not p2.running))
        self.assertTrue(board.usb.read(0)[0].endswith(b"due\n"))
        state = board.state()
        self.assertEqual((state["programma"], state["acceso"], state["uscita"], state["caricamenti"]),
                         ("due", False, 0, 2))

    def test_stop_kills_a_program_that_ignores_terminate(self):
        code = "import signal, time\nsignal.signal(signal.SIGTERM, signal.SIG_IGN)\nprint('ok', flush=True)\ntime.sleep(60)"
        usb = flash.UsbPort(0)
        p = flash.Program([sys.executable, "-c", code], dict(os.environ), os.getcwd(), usb=usb)
        self.assertTrue(wait_for(lambda: usb.read(0)[0] == b"ok\n" or usb.read(0)[0] == b"ok\r\n"))
        start = time.time()
        p.stop(timeout=0.5)
        self.assertFalse(p.running)
        self.assertLess(time.time() - start, 10)


if __name__ == "__main__":
    unittest.main()
