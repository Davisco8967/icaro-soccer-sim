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

Arduino libraries (docs/TEENSY_VIRTUALE.md §3.7) go in librerie/ (and the folders of
ICARO_LIBRERIE); the ones a sketch includes are built with it: sketch.mk asks
`--libraries <name>`, make unit asks `--flags`.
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
        # A microcontroller of componenti/ has its own FQBN (e.g. arduino:avr:nano).
        fqbn = boards.board(board_id).get("fqbn") or "teensy:avr:%s" % board_id
        text = (YAML_HEADER + "default_fqbn: %s\n" % fqbn + text).strip("\n")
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


# ---- Arduino libraries (docs/TEENSY_VIRTUALE.md §3.7) -------------------------------------
LIBRARIES = "librerie"            # the project's libraries folder, as the Arduino sketchbook's
LIBRARIES_ENV = "ICARO_LIBRERIE"  # more folders of libraries, separated by os.pathsep
# Headers of the simulated core and of the project, in the compiler's order: they win over
# any library (a Wire library in librerie/ could not run here: the core's Wire.h is used).
CORE_DIRS = ("libraries", "libraries/arduino_sim", "libraries/icaro_hal", "libraries/icaro_common")
SOURCE_EXTENSIONS = (".cpp", ".c")
LIBRARY_ERROR = "ICARO_LIBRARY_ERROR"  # --libraries: make stops when it reads this word
LIBRARY_OUTPUT = "ICARO_LIBRARIES"     # --libraries: first word of a good answer
INCLUDE_LINE = re.compile(r'^[ \t]*#[ \t]*include[ \t]*([<"])([^>"\n]+)[>"]', re.MULTILINE)
COMMENT_OR_LITERAL = re.compile(r'"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'|//[^\n]*|/\*.*?\*/', re.DOTALL)
# Characters make cannot take in a file name of a source list or vpath.
MAKE_UNSAFE = re.compile(r'[\s#$%:;=&()\'"\\]')


def includes_of(path):
    """(quoted, header) of each #include of a C/C++ file; commented-out lines do not count."""
    with open(path, encoding="utf-8", errors="replace") as f:
        text = f.read()
    text = COMMENT_OR_LITERAL.sub(lambda m: m.group(0) if m.group(0)[0] in "\"'" else
                                  "\n" * m.group(0).count("\n") or " ", text)
    return [(m.group(1) == '"', m.group(2).strip()) for m in INCLUDE_LINE.finditer(text)]


def _sources_in(folder, recursive):
    found = []
    if not os.path.isdir(folder):
        return found
    for entry in sorted(os.listdir(folder)):
        path = os.path.join(folder, entry)
        if entry.startswith("."):
            continue
        if os.path.isdir(path):
            if recursive:
                found += _sources_in(path, True)
        elif entry.endswith(SOURCE_EXTENSIONS):
            found.append(path)
    return found


class Library:
    """A folder of Arduino library: with library.properties and src/ (the 1.5 layout) its
    headers are in src/ and every source under src/ is compiled; otherwise (1.0) the
    headers and sources are in the folder, plus the sources of utility/. examples/ and
    extras/ never are."""

    def __init__(self, folder):
        self.folder = folder
        self.name = os.path.basename(folder)
        src = os.path.join(folder, "src")
        if os.path.isfile(os.path.join(folder, "library.properties")) and os.path.isdir(src):
            self.include = src
            self.sources = _sources_in(src, True)
        else:
            self.include = folder
            self.sources = _sources_in(folder, False) + _sources_in(os.path.join(folder, "utility"), False)

    def __repr__(self):
        return "Library(%r)" % self.folder


def library_dirs(root=ROOT, env=None):
    """Folders of libraries, in order: librerie/, then those of ICARO_LIBRERIE."""
    env = os.environ if env is None else env
    return [os.path.join(root, LIBRARIES)] + [d for d in env.get(LIBRARIES_ENV, "").split(os.pathsep) if d.strip()]


def find_libraries(root=ROOT, env=None):
    """Every library of the library folders, in search order."""
    found = []
    for folder in library_dirs(root, env):
        if os.path.isdir(folder):
            for entry in sorted(os.listdir(folder)):
                if not entry.startswith(".") and os.path.isdir(os.path.join(folder, entry)):
                    found.append(Library(os.path.join(folder, entry)))
    return found


def _pick_library(header, candidates, notes):
    having = [lib for lib in candidates if os.path.isfile(os.path.join(lib.include, header))]
    if not having:
        return None
    stem = os.path.splitext(os.path.basename(header))[0]
    best = next((lib for lib in having if lib.name == stem), having[0])
    if len(having) > 1 and notes is not None:
        notes.append("%s è in più librerie (%s): uso %s" % (header, ", ".join(lib.folder for lib in having),
                                                            best.folder))
    return best


def sketch_libraries(name, root=ROOT, env=None, notes=None):
    """Libraries that sketch `name` uses, as the Arduino IDE finds them: the #include lines
    of the sketch's sources, of the headers they reach and of the sources of each library
    found, until nothing new. A header of the sketch's folder or of the core is never a
    library's; for a header in more libraries the one named like it wins, otherwise the
    first in search order (a line in `notes`). No preprocessor: an #include inside an #if
    counts too, and a header found nowhere is left to the compiler."""
    sketch_dir = os.path.join(root, "sketches", name)
    fixed = [sketch_dir] + [os.path.join(root, d) for d in CORE_DIRS]
    core = [os.path.normcase(os.path.abspath(os.path.join(root, d))) + os.sep for d in CORE_DIRS]
    available = find_libraries(root, env)
    used = []
    todo = [os.path.join(sketch_dir, f) for f in sorted(os.listdir(sketch_dir))
            if f.endswith((".ino",) + SOURCE_EXTENSIONS)]
    seen = set()
    while todo:
        path = todo.pop(0)
        key = os.path.normcase(os.path.abspath(path))
        if key in seen or any(key.startswith(c) for c in core):  # the core never includes a library
            continue
        seen.add(key)
        for quoted, header in includes_of(path):
            folders = ([os.path.dirname(path)] if quoted else []) + fixed + [lib.include for lib in used]
            found = next((os.path.join(d, header) for d in folders if os.path.isfile(os.path.join(d, header))), None)
            if found is None:
                lib = _pick_library(header, [lib for lib in available if lib not in used], notes)
                if lib is None:
                    continue
                used.append(lib)
                todo += lib.sources
                found = os.path.join(lib.include, header)
            todo.append(found)
    return used


def _make_path(path, base, lib):
    """`path` relative to `base` with / separators, as make and the compiler take it."""
    try:
        rel = os.path.relpath(path, base).replace(os.sep, "/")
    except ValueError:  # another drive (Windows)
        rel = path
    if MAKE_UNSAFE.search(rel):
        raise UserError("la libreria %s è in un percorso che make non gestisce (spazi, simboli o un altro "
                        "disco): copiala in %s/" % (lib.folder, LIBRARIES))
    return rel


def library_build(name, root=ROOT, env=None, base=None, notes=None):
    """(include folders, sources) of the libraries of sketch `name`, relative to `base` (the
    current folder by default: controllers/<name>/ for sketch.mk)."""
    if name not in list_sketches(root):
        raise UserError("sketch sconosciuto: %s" % name)
    base = os.getcwd() if base is None else base
    includes, sources = [], []
    for lib in sketch_libraries(name, root, env, notes):
        includes.append(_make_path(lib.include, base, lib))
        sources += [_make_path(s, base, lib) for s in lib.sources]
    return includes, sources


def sketch_flags(name, root=ROOT, env=None, base=None, notes=None):
    """Compiler flags of sketch `name` without Webots (make unit): its board and the include
    folders of its libraries (-isystem: their warnings are not the team's)."""
    includes, _ = library_build(name, root, env, base, notes)
    return " ".join(([board_flags(name, root)] if board_flags(name, root) else []) +
                    ["-isystem " + d for d in includes])


def main(argv=None):
    p = argparse.ArgumentParser(description="Sketches and their Webots controllers.")
    p.add_argument("--sync", action="store_true", help="write the missing controllers")
    p.add_argument("--new", metavar="NAME", help="new sketch")
    p.add_argument("--from", dest="template", default=BASE, help="template: base or an existing sketch")
    p.add_argument("--flags", metavar="INO", help="print the compiler flags of a sketch (.ino path or name): "
                   "board and libraries")
    p.add_argument("--libraries", metavar="NAME", help="print for sketch.mk the include folders and sources of "
                   "the libraries of a sketch, relative to the current folder")
    args = p.parse_args(argv)
    notes = []
    if args.flags or args.libraries:
        try:
            if args.flags:
                out = sketch_flags(os.path.splitext(os.path.basename(args.flags))[0], notes=notes)
            else:
                includes, sources = library_build(args.libraries, notes=notes)
                out = " ".join([LIBRARY_OUTPUT] + ["-I" + d for d in includes] + sources)
        except UserError as e:
            sys.stderr.write("%s\n" % e)
            if args.libraries:
                print(LIBRARY_ERROR)
            return 1
        for line in notes:
            sys.stderr.write("nota: %s\n" % line)
        print(out)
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
