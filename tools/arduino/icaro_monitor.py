#!/usr/bin/env python3
"""Pluggable monitor of ICARO Sim (Arduino CLI's pluggable monitor specification, protocol 1;
docs/TEENSY_VIRTUALE.md §5, ROADMAP fase 15): the Serial Monitor of the Arduino IDE and
`arduino-cli monitor` on a port "ICARO Sim · <robot>". OPEN connects to the robot's USB port in
the app (127.0.0.1:flash.usb_port(robot), the same one PlatformIO's monitor uses) and relays
the bytes both ways through the TCP address Arduino CLI gives. As on a Teensy, the baud rate
is not used: the program sees the port open (DTR) and closed, not a speed.

platform.txt starts it: pluggable_monitor.pattern.icaro=... icaro_monitor.py
Commands on stdin: HELLO, DESCRIBE, CONFIGURE, OPEN, CLOSE, QUIT. Python 3 standard library.
"""

import socket
import sys
import threading

import pluggable

BAUDRATES = ("300", "600", "750", "1200", "2400", "4800", "9600", "19200", "31250", "38400", "57600",
             "74880", "115200", "230400", "250000", "460800", "500000", "921600", "1000000", "2000000")
DEFAULT_BAUDRATE = "115200"
CHUNK = 4096
NOT_OPEN = "ICARO Sim non è aperto: apri l'app (make app) e riprova"


def connect(address, timeout=pluggable.CONNECT_TIMEOUT_S * 4):
    """A TCP connection to (host, port), blocking after it is made."""
    conn = socket.create_connection(address, timeout=timeout)
    conn.settimeout(None)
    return conn


def split_address(text):
    """"127.0.0.1:41235" -> ("127.0.0.1", 41235); "[::1]:41235" -> ("::1", 41235)."""
    host, _, port = text.strip().rpartition(":")
    return host.strip("[]") or "127.0.0.1", int(port)


class Session:
    """One OPEN: the robot's USB port and Arduino CLI's socket, bytes copied both ways."""

    def __init__(self, board, client, on_closed):
        self.board = board
        self.client = client
        self.on_closed = on_closed  # called once, with True if the board side went away
        self.lock = threading.Lock()
        self.closed = False

    def start(self):
        threading.Thread(target=self._copy, args=(self.board, self.client, True), daemon=True).start()
        threading.Thread(target=self._copy, args=(self.client, self.board, False), daemon=True).start()

    def _copy(self, src, dst, from_board):
        try:
            while True:
                data = src.recv(CHUNK)
                if not data:
                    break
                dst.sendall(data)
        except OSError:
            pass
        self.close(by_board=from_board)

    def close(self, by_board=None):
        """Closes both sides; on_closed(by_board) unless it was CLOSE (by_board None)."""
        with self.lock:
            if self.closed:
                return
            self.closed = True
        for conn in (self.board, self.client):
            try:
                conn.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                conn.close()
            except OSError:
                pass
        if by_board is not None:
            self.on_closed(by_board)


class Monitor:
    """The state machine of the specification. `connect((host, port))` makes a connection."""

    def __init__(self, out, connect=connect, usb_port=pluggable.flash.usb_port):
        self.channel = pluggable.Channel(out)
        self.connect = connect
        self.usb_port = usb_port
        self.baudrate = DEFAULT_BAUDRATE
        self.session = None

    def describe(self):
        return {"eventType": "describe", "message": "OK", "port_description": {
            "protocol": pluggable.PROTOCOL,
            "configuration_parameters": {"baudrate": {
                "label": "Baudrate", "type": "enum", "value": list(BAUDRATES), "selected": self.baudrate}}}}

    def command(self, line):
        """Runs one command; False after QUIT."""
        cmd, rest = pluggable.split_command(line)
        send = self.channel.send
        if not cmd:
            return True
        if cmd == "HELLO":
            send(pluggable.hello(rest))
        elif cmd == "DESCRIBE":
            send(self.describe())
        elif cmd == "CONFIGURE":
            send(self.configure(rest))
        elif cmd == "OPEN":
            send(self.open(rest))
        elif cmd == "CLOSE":
            send(self.close())
        elif cmd == "QUIT":
            if self.session is not None:
                self.session.close()
                self.session = None
            send({"eventType": "quit", "message": "OK"})
            return False
        else:
            send({"eventType": "command_error", "error": True, "message": "Command %s not supported" % cmd})
        return True

    def configure(self, rest):
        name, _, value = rest.strip().partition(" ")
        value = value.strip()
        if name != "baudrate":
            return {"eventType": "configure", "error": True, "message": "invalid parameter %s" % name}
        if value not in BAUDRATES:
            return {"eventType": "configure", "error": True,
                    "message": "invalid value for parameter baudrate: %s" % value}
        self.baudrate = value
        return {"eventType": "configure", "message": "OK"}

    def open(self, rest):
        if self.session is not None and not self.session.closed:
            return {"eventType": "open", "error": True, "message": "port already opened"}
        client_address, _, robot = rest.strip().partition(" ")
        robot = robot.strip()
        if robot not in pluggable.flash.ROBOTS:
            return {"eventType": "open", "error": True, "message": "unknown port %s" % robot}
        try:
            board = self.connect(("127.0.0.1", self.usb_port(robot)))
        except OSError:
            return {"eventType": "open", "error": True, "message": NOT_OPEN}
        try:
            client = self.connect(split_address(client_address))
        except (OSError, ValueError) as e:
            board.close()
            return {"eventType": "open", "error": True, "message": "cannot connect to %s: %s" % (client_address, e)}
        self.session = Session(board, client, self._closed)
        self.session.start()
        return {"eventType": "open", "message": "OK"}

    def close(self):
        if self.session is None:
            return {"eventType": "close", "error": True, "message": "port already closed"}
        self.session.close()
        self.session = None
        return {"eventType": "close", "message": "OK"}

    def _closed(self, by_board):
        """The session ended by itself: the next CLOSE still answers OK, OPEN opens again."""
        if by_board:
            self.channel.send({"eventType": "port_closed", "message": "ICARO Sim è stato chiuso"})


def main(stdin=None, stdout=None):
    monitor = Monitor(stdout or sys.stdout)
    for line in stdin or sys.stdin:
        if not monitor.command(line):
            break
    if monitor.session is not None:
        monitor.session.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
