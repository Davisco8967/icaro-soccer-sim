#!/usr/bin/env python3
"""Pluggable discovery of ICARO Sim (Arduino CLI's pluggable discovery specification, protocol
1; docs/TEENSY_VIRTUALE.md §5, ROADMAP fase 15): the ports "ICARO Sim · giallo 1" ... "blu 2"
in the Arduino IDE's port menu and in `arduino-cli board list`, one per robot of the app,
while ICARO Sim is open. No driver: the address is the robot (giallo1...), the protocol
"icaro"; Upload and the Serial Monitor of the platform icaro:sim use it.

platform.txt starts it: pluggable_discovery.icaro.pattern=... icaro_discovery.py
Commands on stdin: HELLO, START, LIST, START_SYNC, STOP, QUIT. Python 3 standard library.
"""

import sys
import threading

import pluggable

POLL_S = 1.0  # [knob] how often, in events mode, the discovery looks whether the app is open


class Discovery:
    """The state machine of the specification. `is_open()`: the app is there (pluggable.app_open)."""

    def __init__(self, out, is_open=pluggable.app_open, poll=POLL_S):
        self.channel = pluggable.Channel(out)
        self.is_open = is_open
        self.poll = poll
        self.started = False
        self.sync = None  # threading.Event that stops the events thread
        self.reported = set()
        self.lock = threading.Lock()  # events mode: the thread's updates and STOP, one at a time

    def ports(self):
        return [pluggable.port(r) for r in pluggable.flash.ROBOTS] if self.is_open() else []

    def command(self, line):
        """Runs one command; False after QUIT."""
        cmd, rest = pluggable.split_command(line)
        send = self.channel.send
        if not cmd:
            return True
        if cmd == "HELLO":
            send(pluggable.hello(rest))
        elif cmd == "START":
            self.started = True
            send({"eventType": "start", "message": "OK"})
        elif cmd == "LIST":
            if not self.started:
                send({"eventType": "list", "error": True, "message": "call START first"})
            else:
                send({"eventType": "list", "ports": self.ports()})
        elif cmd == "START_SYNC":
            if self.sync is None:
                send({"eventType": "start_sync", "message": "OK"})
                self.sync = threading.Event()
                self.update()  # the first burst, before START_SYNC returns to the reader
                threading.Thread(target=self._watch, args=(self.sync,), daemon=True).start()
            else:
                send({"eventType": "start_sync", "error": True, "message": "already in events mode"})
        elif cmd == "STOP":
            self.stop_sync()
            self.started = False
            send({"eventType": "stop", "message": "OK"})
        elif cmd == "QUIT":
            self.stop_sync()
            send({"eventType": "quit", "message": "OK"})
            return False
        else:
            send({"eventType": "command_error", "error": True, "message": "Unknown command %s" % cmd})
        return True

    def update(self, stop=None):
        """add and remove events for what changed since the last report (none once `stop`)."""
        with self.lock:
            if stop is not None and stop.is_set():
                return
            now = {p["address"]: p for p in self.ports()}
            for address in sorted(self.reported - set(now)):
                self.channel.send({"eventType": "remove", "port": {"address": address, "protocol": pluggable.PROTOCOL}})
            for address in pluggable.flash.ROBOTS:
                if address in now and address not in self.reported:
                    self.channel.send({"eventType": "add", "port": now[address]})
            self.reported = set(now)

    def _watch(self, stop):
        while not stop.wait(self.poll):
            self.update(stop)

    def stop_sync(self):
        with self.lock:
            if self.sync is not None:
                self.sync.set()
                self.sync = None
            self.reported = set()


def main(stdin=None, stdout=None):
    discovery = Discovery(stdout or sys.stdout)
    for line in stdin or sys.stdin:
        if not discovery.command(line):
            break
    discovery.stop_sync()
    return 0


if __name__ == "__main__":
    sys.exit(main())
