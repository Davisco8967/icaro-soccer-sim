#!/usr/bin/env python3
"""Downloads Arduino CLI for the CI (job `arduino` on Linux, the Arduino step of `windows`):
the pinned version from downloads.arduino.cc, checked against its SHA-256 (from
https://downloads.arduino.cc/arduino-cli/1.6.0-checksums.txt), the program alone extracted.

  python3 tests/arduino/get_arduino_cli.py FOLDER      -> FOLDER/arduino-cli(.exe)

Arduino CLI is only for the CI: a team uses the Arduino IDE 2, which has its own. Python 3
standard library.
"""

import hashlib
import io
import os
import sys
import tarfile
import urllib.request
import zipfile

VERSION = "1.6.0"
BASE_URL = "https://downloads.arduino.cc/arduino-cli/"
ARCHIVES = {  # sys.platform -> (archive, SHA-256)
    "linux": ("arduino-cli_%s_Linux_64bit.tar.gz" % VERSION,
              "321ee249f44c78053234fec0f36101092bc6021bf24939e15e0cc2449c5ed250"),
    "win32": ("arduino-cli_%s_Windows_64bit.zip" % VERSION,
              "2769b9b282ce597db9679d8ec14d726d57004ca4205ef4d7a795bf36b6cdc9d8"),
}


def program(data, name):
    """The bytes of the program in the archive `name` (only that member is read)."""
    if name.endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            members = [m for m in z.namelist() if m.rsplit("/", 1)[-1] == "arduino-cli.exe"]
            if len(members) != 1:
                raise ValueError("no single arduino-cli.exe in %s: %s" % (name, z.namelist()))
            return z.read(members[0])
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as t:
        members = [m for m in t.getmembers() if m.isfile() and m.name.rsplit("/", 1)[-1] == "arduino-cli"]
        if len(members) != 1:
            raise ValueError("no single arduino-cli in %s: %s" % (name, t.getnames()))
        return t.extractfile(members[0]).read()


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        print("usage: get_arduino_cli.py FOLDER", file=sys.stderr)
        return 2
    platform = "linux" if sys.platform.startswith("linux") else sys.platform
    if platform not in ARCHIVES:
        print("get_arduino_cli: no pinned Arduino CLI for %s" % sys.platform, file=sys.stderr)
        return 1
    name, sha = ARCHIVES[platform]
    with urllib.request.urlopen(BASE_URL + name, timeout=120) as resp:
        data = resp.read()
    got = hashlib.sha256(data).hexdigest()
    if got != sha:
        print("get_arduino_cli: %s has SHA-256 %s, expected %s" % (name, got, sha), file=sys.stderr)
        return 1
    os.makedirs(argv[0], exist_ok=True)
    path = os.path.join(argv[0], "arduino-cli.exe" if platform == "win32" else "arduino-cli")
    with open(path, "wb") as f:
        f.write(program(data, name))
    os.chmod(path, 0o755)
    print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
