#!/usr/bin/env python3
"""Sketches and their Webots controllers (README "Uno sketch nuovo", app/icaro_app.py).

  python3 scripts/sketches.py --sync            # a controller for every sketch that has none
  python3 scripts/sketches.py --new mio_sketch  # new sketch from the base template (or --from esempio_attaccante)

A sketch is sketches/<name>/<name>.ino. Webots runs it through controllers/<name>/, two
small files that only point at the sketch (libraries/arduino_sim/sketch.mk): this script
writes them, so nobody has to. `make build` runs --sync first.
Python 3 standard library only.
"""

import argparse
import os
import re
import shutil
import sys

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


def controller_files(name):
    """{file name: text} of the controller that runs sketch `name`."""
    return {
        "Makefile": "SKETCH = %s\ninclude ../../libraries/arduino_sim/sketch.mk\n" % name,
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
    """Writes controllers/<name>/ for sketch `name` if it has no Makefile yet; True if written."""
    folder = os.path.join(root, "controllers", name)
    if os.path.isfile(os.path.join(folder, "Makefile")):
        return False
    os.makedirs(folder, exist_ok=True)
    for file_name, text in controller_files(name).items():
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
    args = p.parse_args(argv)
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
