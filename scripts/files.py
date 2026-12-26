"""Files written whole or not at all. A disk that fills up or a power cut in the middle of a
save must leave the old file, never half of the new one: the robots, components, drills and
series of the team go through here. Python 3 standard library only."""

import errno
import json
import os
import threading
import time


def parse_json(text):
    """json.loads for text that a person or a cut save can have ruined: whatever is wrong is a
    ValueError. Python raises RecursionError for thousands of open brackets, at a depth that
    changes with its version."""
    try:
        return json.loads(text)
    except RecursionError:
        raise ValueError("troppe parentesi una dentro l'altra")


def load_json(f):
    """parse_json of an open file."""
    return parse_json(f.read())


def replace(tmp, path, attempts=20):
    """os.replace; on Windows it fails while a reader has the file open: try again."""
    for attempt in range(attempts):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if attempt == attempts - 1:
                raise
            time.sleep(0.05)


def write_whole(path, text, attempts=20, errors="strict", newline="\n"):
    """Writes `text` (UTF-8) in `path`: a temporary file beside it, then the replace."""
    tmp = "%s.%d_%d.tmp" % (path, os.getpid(), threading.get_ident())
    try:
        with open(tmp, "w", encoding="utf-8", errors=errors, newline=newline) as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())  # on the disk before the old file goes
        replace(tmp, path, attempts)
    except BaseException:
        remove(tmp)
        raise


def remove(path):
    """os.remove for a file that may be gone or still held by a program (Windows)."""
    try:
        os.remove(path)
    except OSError:
        pass


def problem(e):
    """What an OSError means to the person at the computer, in Italian; None: nothing special."""
    where = ": %s" % e.filename if getattr(e, "filename", None) else ""
    if e.errno in (errno.ENOSPC, getattr(errno, "EDQUOT", None)) or getattr(e, "winerror", None) in (39, 112):
        return "il disco è pieno: libera spazio (per esempio le partite vecchie in logs/) e riprova"
    if isinstance(e, PermissionError) or e.errno == errno.EROFS:
        return "non ho il permesso di scrivere o leggere%s. Il file è aperto in un altro programma, o la cartella è protetta?" % where
    if isinstance(e, (FileNotFoundError, NotADirectoryError)):
        return "un file che serviva non c'è più%s. Ricarica la pagina e riprova" % where
    return None
