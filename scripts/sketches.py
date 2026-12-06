#!/usr/bin/env python3
"""Sketches and their Webots controllers (README "Uno sketch nuovo", app/icaro_app.py).

  python3 scripts/sketches.py --sync            # a controller for every sketch that has none
  python3 scripts/sketches.py --new mio_sketch  # new sketch from the base template (or --from esempio_attaccante)

A sketch is sketches/<name>/<name>.ino. Webots runs it through controllers/<name>/, two
small files that only point at the sketch (libraries/arduino_sim/sketch.mk): this script
writes them, so nobody has to. `make build` runs --sync first.

The board of a sketch (docs/TEENSY_VIRTUALE.md §3.1) is in sketches/<name>/sketch.yaml,
the Arduino CLI project file: `default_fqbn: teensy:avr:teensy41`. Without it, the generic
core of the icaro_hal examples.
Python 3 standard library only.
"""

import argparse
import os
import re
import shutil
import sys

import boards

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATE = os.path.join(ROOT, "scripts", "templates", "sketch_base.ino")
BASE = "base"  # template name of TEMPLATE; any other template name is an existing sketch
NAME = re.compile(r"^[a-z][a-z0-9_]{0,30}$")


class UserError(ValueError):
    """A request that cannot be done; the message is for the team (Italian)."""


def check_name(name):
    if not isinstance(name, str) or not NAME.match(name):
        raise UserError("nome non valido: solo lettere minuscole, cifre e _, inizia con una lettera "
                          "(massimo 31 caratteri)")
    return name


def sketch_path(name, root=ROOT):
    return os.path.join(root, "sketches", name, name + ".ino")


def list_sketches(root=ROOT):
    """Names of the sketches (folders of sketches/ with an .ino of the same name), sorted."""
    folder = os.path.join(root, "sketches")
    if not os.path.isdir(folder):
        return []
    return sorted(n for n in os.listdir(folder) if NAME.match(n) and os.path.isfile(sketch_path(n, root)))


SKETCH_YAML = "sketch.yaml"
FQBN_LINE = re.compile(r"^default_fqbn:\s*(\S*)\s*$", re.MULTILINE)
YAML_HEADER = "# Board of the sketch (Arduino CLI format, docs/TEENSY_VIRTUALE.md 3.1).\n"


def sketch_board(name, root=ROOT):
    """Board id of sketch `name` (e.g. "teensy41") from its sketch.yaml; None = generic."""
    path = os.path.join(root, "sketches", name, SKETCH_YAML)
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as f:
        m = FQBN_LINE.search(f.read())
    return boards.board_of_fqbn(m.group(1)) if m else None


def set_board(name, board_id, root=ROOT):
    """Board of sketch `name` (a board id of boards.h, or None/"generic"), written into its
    sketch.yaml; its controller follows."""
    if name not in list_sketches(root):
        raise UserError("sketch sconosciuto: %s" % name)
    if board_id in (None, "", boards.GENERIC):
        board_id = None
    elif boards.board(board_id) is None:
        raise UserError("scheda sconosciuta: %s" % board_id)
    path = os.path.join(root, "sketches", name, SKETCH_YAML)
    text = ""
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as f:
            text = f.read()
    # What the file holds besides the board (e.g. Arduino CLI profiles) stays as it is.
    text = FQBN_LINE.sub("", text.replace(YAML_HEADER, "")).strip("\n")
    if board_id:
        text = (YAML_HEADER + "default_fqbn: teensy:avr:%s\n" % board_id + text).strip("\n")
    if text:
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text + "\n")
    elif os.path.isfile(path):
        os.remove(path)
    ensure_controller(name, root)
    return board_id or boards.GENERIC


def board_flags(name, root=ROOT):
    """Compiler flags of the board of sketch `name` ("" for the generic core)."""
    b = boards.board(sketch_board(name, root) or "")
    return "-DARDUINO_SIM_BOARD_%s" % b["macro"] if b else ""


def controller_files(name, root=ROOT):
    """{file name: text} of the controller that runs sketch `name`."""
    b = boards.board(sketch_board(name, root) or "")
    board_line = "BOARD = %s\n" % b["macro"] if b else ""
    return {
        "Makefile": "SKETCH = %s\n%sinclude ../../libraries/arduino_sim/sketch.mk\n" % (name, board_line),
        name + ".cpp": ("// Runs sketches/%s in Webots (libraries/arduino_sim/sketch.mk).\n"
                        "#include \"Arduino.h\"\n"
                        "#include \"../../sketches/%s/%s.ino\"\n") % (name, name, name),
    }


def is_sketch_controller(name, root=ROOT):
    makefile = os.path.join(root, "controllers", name, "Makefile")
    if not os.path.isfile(makefile):
        return False
    with open(makefile, encoding="utf-8") as f:
        return "SKETCH = %s\n" % name in f.read()


def ensure_controller(name, root=ROOT):
    """Writes controllers/<name>/ for sketch `name` if it has no Makefile yet, or if its
    board changed (the old objects are removed: they were built for the other board);
    True if written."""
    folder = os.path.join(root, "controllers", name)
    makefile = os.path.join(folder, "Makefile")
    files = controller_files(name, root)
    if os.path.isfile(makefile):
        if not is_sketch_controller(name, root):
            return False
        with open(makefile, encoding="utf-8") as f:
            if f.read() == files["Makefile"]:
                return False
        shutil.rmtree(os.path.join(folder, "build"), ignore_errors=True)
    os.makedirs(folder, exist_ok=True)
    for file_name, text in files.items():
        with open(os.path.join(folder, file_name), "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    return True


def sync(root=ROOT):
    """A controller for every sketch; the names of the ones written."""
    return [n for n in list_sketches(root) if ensure_controller(n, root)]


def template_names(root=ROOT):
    """Templates for a new sketch: the base one, then every existing sketch."""
    return [BASE] + list_sketches(root)


def create_sketch(name, template=BASE, root=ROOT, template_file=TEMPLATE):
    """New sketch `name`, a copy of `template` (BASE or an existing sketch) with its name
    replaced, and its controller. Returns the path of the .ino."""
    check_name(name)
    if os.path.exists(os.path.join(root, "sketches", name)):
        raise UserError("esiste già uno sketch '%s'" % name)
    if os.path.exists(os.path.join(root, "controllers", name)):
        raise UserError("'%s' è il nome di un controller del simulatore: scegline un altro" % name)
    if template == BASE:
        with open(template_file, encoding="utf-8") as f:
            text = f.read().replace("SKETCH_NAME", name)
    elif template in list_sketches(root):
        with open(sketch_path(template, root), encoding="utf-8") as f:
            text = f.read().replace(template, name)
    else:
        raise UserError("modello sconosciuto: '%s'" % template)
    os.makedirs(os.path.join(root, "sketches", name))
    path = sketch_path(name, root)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    if template != BASE:  # other files of the sketch (.h, .cpp) come along
        source = os.path.join(root, "sketches", template)
        for other in os.listdir(source):
            if other != template + ".ino" and os.path.isfile(os.path.join(source, other)):
                shutil.copy2(os.path.join(source, other), os.path.join(root, "sketches", name, other))
    ensure_controller(name, root)
    return path


def main(argv=None):
    p = argparse.ArgumentParser(description="Sketches and their Webots controllers.")
    p.add_argument("--sync", action="store_true", help="write the missing controllers")
    p.add_argument("--new", metavar="NAME", help="new sketch")
    p.add_argument("--from", dest="template", default=BASE, help="template: base or an existing sketch")
    p.add_argument("--flags", metavar="INO", help="print the board flags of a sketch (.ino path or name)")
    args = p.parse_args(argv)
    if args.flags:
        print(board_flags(os.path.splitext(os.path.basename(args.flags))[0]))
        return 0
    if args.new:
        try:
            path = create_sketch(args.new, args.template)
        except UserError as e:
            sys.exit(str(e))
        print("new sketch: %s" % os.path.relpath(path, ROOT))
    if args.sync or not args.new:
        for name in sync():
            print("controller written: controllers/%s/" % name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
