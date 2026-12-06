"""What the discovery and the monitor of ICARO Sim share (Arduino CLI's pluggable discovery and
pluggable monitor specifications, protocol version 1): commands as text lines on stdin,
answers as JSON on stdout, and where the app and the robots are. Python 3 standard library.
"""

import json
import os
import socket
import sys
import threading
import urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for _path in (os.path.join(ROOT, "scripts"), os.path.join(ROOT, "tools")):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import flash  # noqa: E402  (ROBOTS, usb_port)
import icaro_upload  # noqa: E402  (the contact file of the app)

PROTOCOL = "icaro"
PROTOCOL_VERSION = 1
CONNECT_TIMEOUT_S = 0.5


class Channel:
    """JSON messages on a text stream, one per line, from any thread."""

    def __init__(self, out):
        self.out = out
        self.lock = threading.Lock()

    def send(self, message):
        with self.lock:
            self.out.write(json.dumps(message) + "\n")
            self.out.flush()


def split_command(line):
    """("HELLO", ['1', '"arduino-cli 1.6.0"']): the command and the rest, split once."""
    parts = line.strip().split(" ", 1)
    return parts[0], parts[1] if len(parts) > 1 else ""


def hello(rest):
    """The answer to HELLO <version> "<user agent>"."""
    try:
        version = int(rest.split(" ", 1)[0])
    except ValueError:
        return {"eventType": "hello", "error": True, "message": "invalid HELLO: %s" % rest}
    return {"eventType": "hello", "protocolVersion": min(version, PROTOCOL_VERSION), "message": "OK"}


def app_url(contact=None):
    """http://127.0.0.1:<port> of the open app, from its contact file, or None."""
    try:
        return icaro_upload.read_contact(contact or icaro_upload.contact_path())["url"]
    except icaro_upload.UploadError:
        return None


def answers(address, timeout=CONNECT_TIMEOUT_S):
    """Something accepts connections at (host, port)."""
    try:
        socket.create_connection(address, timeout=timeout).close()
        return True
    except OSError:
        return False


def app_open(contact=None):
    """ICARO Sim is open: its contact file names an address that answers."""
    url = app_url(contact)
    if not url:
        return False
    parts = urllib.parse.urlsplit(url)
    return answers((parts.hostname or "127.0.0.1", parts.port or 80))


def robot_label(robot):
    """giallo1 -> "giallo 1"."""
    return robot[:-1] + " " + robot[-1] if robot[-1:].isdigit() else robot


def port(robot):
    """The port of `robot` as the discovery reports it."""
    return {"address": robot, "label": "ICARO Sim · %s" % robot_label(robot), "protocol": PROTOCOL,
            "protocolLabel": "ICARO Sim (robot simulato)", "hardwareId": "icaro-sim-" + robot,
            "properties": {"robot": robot, "usb": str(flash.usb_port(robot))}}
