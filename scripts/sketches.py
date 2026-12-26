#!/usr/bin/env python3
"""Sketches and their Webots controllers (README "Uno sketch nuovo", app/icaro_app.py).

  python3 scripts/sketches.py --sync            # a controller for every sketch that has none
  python3 scripts/sketches.py --new mio_sketch  # new sketch from the base template (or --from esempio_attaccante)

A sketch is a folder sketches/<name>/ in one of two layouts (docs/SVILUPPO.md "Progetti
PlatformIO"):
- a PlatformIO project (the team's way, VS Code): platformio.ini, the sources in src/
  (every .cpp and .c, subfolders too), headers in include/, private libraries in lib/;
- an Arduino sketch: <name>.ino (with other .cpp and .h next to it).
Webots runs it through controllers/<name>/ (libraries/arduino_sim/sketch.mk): a Makefile,
plus for an .ino a .cpp that includes it. This script writes them, so nobody has to.
`make build` runs --sync first.

The board of a sketch (docs/TEENSY_VIRTUALE.md §3.1): for a PlatformIO project `board =`
of its platformio.ini (the environment of default_envs, or the first with a board); for an
.ino, sketches/<name>/sketch.yaml, the Arduino CLI project file
(`default_fqbn: teensy:avr:teensy41`). Without one, the generic core of the icaro_hal
examples. The -D of build_flags of that environment are given to the simulator's build too.

Arduino libraries (docs/TEENSY_VIRTUALE.md §3.7) go in librerie/ (and the folders of
ICARO_LIBRERIE); a PlatformIO project also finds its lib/ and the lib_deps that PlatformIO
downloaded in .pio/libdeps/<environment>/. The ones a sketch includes are built with it:
sketch.mk asks `--libraries <name>`, make unit asks `--flags`.
Python 3 standard library only.
"""

import argparse
import configparser
import os
import re
import shutil
import sys

import boards

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATE = os.path.join(ROOT, "scripts", "templates", "sketch_base.cpp")
BASE = "base"  # template name of TEMPLATE; any other template name is an existing sketch
NAME = re.compile(r"^[a-z][a-z0-9_]{0,30}$")


class UserError(ValueError):
    """A request that cannot be done; the message is for the team (Italian)."""


def check_name(name):
    if not isinstance(name, str) or not NAME.match(name):
        raise UserError("nome non valido: solo lettere minuscole, cifre e _, inizia con una lettera "
                          "(massimo 31 caratteri)")
    return name


PLATFORMIO_INI = "platformio.ini"
WORKING_COPY = ".icaro_tune"  # file in a sketch that only lives during a search of scripts/tune.py
SRC, INCLUDE, LIB = "src", "include", "lib"  # the folders of a PlatformIO project
MAIN = "main.cpp"
SIM_ENV = "sim"                              # [env:sim] of tools/platformio/icaro_sim.py
SKIP_DIRS = (".pio", ".vscode", ".git", "test")  # never part of the program (test/: PlatformIO's unit tests)


def sketch_dir(name, root=ROOT):
    return os.path.join(root, "sketches", name)


def is_platformio(name, root=ROOT):
    """True if sketches/<name>/ is a PlatformIO project (platformio.ini and src/)."""
    folder = sketch_dir(name, root)
    return os.path.isfile(os.path.join(folder, PLATFORMIO_INI)) and os.path.isdir(os.path.join(folder, SRC))


def project_sources(name, root=ROOT):
    """Sources of sketch `name` that the build compiles: of a PlatformIO project every .cpp and
    .c under src/; of an .ino sketch the .cpp and .c next to the .ino (the .ino itself is
    included by the controller)."""
    folder = sketch_dir(name, root)
    if is_platformio(name, root):
        return _sources_in(os.path.join(folder, SRC), True)
    return _sources_in(folder, False)


def project_include_dirs(name, root=ROOT):
    """Folders of the headers of sketch `name` itself: include/ and src/ of a PlatformIO
    project (as PlatformIO gives them), the sketch folder of an .ino."""
    folder = sketch_dir(name, root)
    if is_platformio(name, root):
        return [os.path.join(folder, d) for d in (INCLUDE, SRC) if os.path.isdir(os.path.join(folder, d))]
    return [folder]


def sketch_path(name, root=ROOT):
    """The main file of sketch `name`: src/main.cpp of a PlatformIO project (or its first
    source if it has no main.cpp), <name>.ino otherwise."""
    folder = sketch_dir(name, root)
    if is_platformio(name, root):
        main = os.path.join(folder, SRC, MAIN)
        sources = project_sources(name, root)
        return main if os.path.isfile(main) or not sources else sources[0]
    return os.path.join(folder, name + ".ino")


def list_sketches(root=ROOT, copies=False):
    """Names of the sketches (folders of sketches/ with a PlatformIO project that has sources,
    or an .ino of the same name), sorted; with `copies` also the working copies of scripts/tune.py."""
    folder = os.path.join(root, "sketches")
    if not os.path.isdir(folder):
        return []
    return sorted(n for n in os.listdir(folder) if NAME.match(n) and (
        copies or not os.path.exists(os.path.join(folder, n, WORKING_COPY))) and (
        project_sources(n, root) if is_platformio(n, root) else os.path.isfile(sketch_path(n, root))))


SKETCH_YAML = "sketch.yaml"
FQBN_LINE = re.compile(r"^default_fqbn:\s*(\S*)\s*$", re.MULTILINE)
YAML_HEADER = "# Board of the sketch (Arduino CLI format, docs/TEENSY_VIRTUALE.md 3.1).\n"


def read_platformio_ini(path):
    """configparser of a platformio.ini (; and # comments, values on more lines)."""
    ini = configparser.ConfigParser(interpolation=None, strict=False, inline_comment_prefixes=(";",),
                                    comment_prefixes=(";", "#"))
    ini.optionxform = str
    with open(path, encoding="utf-8", errors="replace") as f:  # an accent saved by an old editor
        try:
            ini.read_string(f.read(), source=path)
        except configparser.Error as e:
            raise UserError("%s non si legge: %s" % (path, str(e).splitlines()[0]))
    return ini


def _ini_list(value):
    return [v for v in re.split(r"[\s,]+", value or "") if v]


VARIABLE = re.compile(r"\$\{([^}.]+)\.([^}]+)\}")


def _expand(ini, value, section, depth=0):
    """`value` with PlatformIO's ${section.option} (${env.x}, ${this.x}, ${sysenv.X}) replaced;
    an unknown one becomes empty, as in PlatformIO."""
    def one(m):
        where, option = m.group(1), m.group(2)
        if where == "sysenv":
            return os.environ.get(option, "")
        where = section if where == "this" else where
        if depth > 10 or not ini.has_option(where, option):
            return ""
        return _expand(ini, ini.get(where, option), where, depth + 1)
    return VARIABLE.sub(one, value or "")


def platformio_env(name, root=ROOT):
    """(environment name, {option: value}) of the robot of PlatformIO sketch `name`: the first
    of default_envs, otherwise the first [env:...] with a board, never [env:sim]; options of
    [env] are inherited, as in PlatformIO. (None, {}) if there is none."""
    ini = read_platformio_ini(os.path.join(sketch_dir(name, root), PLATFORMIO_INI))
    envs = [s[len("env:"):] for s in ini.sections() if s.startswith("env:") and s != "env:" + SIM_ENV]
    common = dict(ini.items("env")) if ini.has_section("env") else {}

    def options(env):
        merged = dict(common, **dict(ini.items("env:" + env)))
        return {k: _expand(ini, v, "env:" + env) for k, v in merged.items()}
    defaults = _ini_list(ini.get("platformio", "default_envs", fallback=""))
    chosen = next((e for e in defaults if e in envs), None)
    if chosen is None:
        chosen = next((e for e in envs if options(e).get("board")), envs[0] if envs else None)
    return (chosen, options(chosen)) if chosen else (None, {})


# A -D of build_flags that make and the shell take as one word (no spaces, quotes or $).
DEFINE_FLAG = re.compile(r"^-D[A-Za-z_]\w*(=[^\s\"'\\$`;&|<>()]*)?$")


def platformio_defines(name, root=ROOT, notes=None):
    """The -D of build_flags of the robot's environment of PlatformIO sketch `name`: the same
    macros in the simulator. Other flags (-O2, -Wall...) are for the compiler of the Teensy
    and are left out; a -D the build cannot take as one word too (a line in `notes`)."""
    if not is_platformio(name, root):
        return []
    _, options = platformio_env(name, root)
    flags, words = [], (options.get("build_flags") or "").split()
    i = 0
    while i < len(words):
        word = words[i]
        if word == "-D" and i + 1 < len(words):  # "-D NAME" as two words
            i += 1
            word = "-D" + words[i]
        if word.startswith("-D"):
            if DEFINE_FLAG.match(word):
                flags.append(word)
            elif notes is not None:
                notes.append("build_flags: %s non si può passare al simulatore (spazi, virgolette o simboli): "
                             "ignorato" % word)
        i += 1
    return flags


def platformio_libdeps(name, root=ROOT):
    """.pio/libdeps/<environment>/ of PlatformIO sketch `name`: where PlatformIO put the
    lib_deps of the robot's environment after its first build (None if not there)."""
    env, _ = platformio_env(name, root)
    folder = os.path.join(sketch_dir(name, root), ".pio", "libdeps", env) if env else None
    return folder if folder and os.path.isdir(folder) else None


def sketch_board(name, root=ROOT):
    """Board id of sketch `name` (e.g. "teensy41") from `board =` of its platformio.ini or from
    its sketch.yaml; None = generic."""
    if is_platformio(name, root):
        return boards.board_of_fqbn(platformio_env(name, root)[1].get("board", ""))
    path = os.path.join(root, "sketches", name, SKETCH_YAML)
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8", errors="replace") as f:
        m = FQBN_LINE.search(f.read())
    return boards.board_of_fqbn(m.group(1)) if m else None


def set_board(name, board_id, root=ROOT):
    """Board of sketch `name` (a board id of boards.h, or None/"generic"), written into its
    sketch.yaml; its controller follows. A PlatformIO project has its board in platformio.ini,
    as for the real robot: UserError."""
    if name not in list_sketches(root):
        raise UserError("sketch sconosciuto: %s" % name)
    if is_platformio(name, root):
        raise UserError("%s è un progetto PlatformIO: la scheda è board = ... del suo platformio.ini "
                        "(la stessa del robot vero), cambiala lì" % name)
    if board_id in (None, "", boards.GENERIC):
        board_id = None
    elif boards.board(board_id) is None:
        raise UserError("scheda sconosciuta: %s" % board_id)
    path = os.path.join(root, "sketches", name, SKETCH_YAML)
    text = ""
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as f:
            try:
                text = f.read()
            except UnicodeDecodeError:  # rewriting it would lose its accents
                raise UserError("%s non è in UTF-8: salvalo di nuovo in UTF-8 dal tuo editor" % path)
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


GENERATED = "// Runs sketches/"  # first words of the .cpp that controller_files() writes for an .ino


def controller_files(name, root=ROOT):
    """{file name: text} of the controller that runs sketch `name`: the Makefile, and for an
    .ino a .cpp that includes it (a PlatformIO project's sources are compiled as they are)."""
    b = boards.board(sketch_board(name, root) or "")
    board_line = "BOARD = %s\n" % b["macro"] if b else ""
    if is_platformio(name, root):
        return {"Makefile": "SKETCH = %s\nPROJECT = platformio\n%sinclude ../../libraries/arduino_sim/sketch.mk\n"
                % (name, board_line)}
    return {
        "Makefile": "SKETCH = %s\n%sinclude ../../libraries/arduino_sim/sketch.mk\n" % (name, board_line),
        name + ".cpp": (GENERATED + "%s in Webots (libraries/arduino_sim/sketch.mk).\n"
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
    board or layout changed (the old objects are removed: they were built for the other board;
    the .cpp of an .ino that became a PlatformIO project too); True if written."""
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
        old = os.path.join(folder, name + ".cpp")
        if name + ".cpp" not in files and os.path.isfile(old):
            with open(old, encoding="utf-8", errors="replace") as f:
                generated = f.read().startswith(GENERATED)
            if generated:
                os.remove(old)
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


BASE_INI = """; SKETCH_NAME: progetto PlatformIO di ICARO Sim (docs/SVILUPPO.md "Progetti PlatformIO").
; Il codice usa icaro_hal.h: gira nel simulatore con la scheda generica. Per il robot vero
; scrivi il codice con i pin del Teensy (come sketches/esempio_teensy) e aggiungi qui
; l'ambiente della scheda: il simulatore usa la stessa scheda e i -D di build_flags.
;
; [env:teensy41]
; platform = teensy
; board = teensy41
; framework = arduino
[platformio]
"""


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def _read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def _ignore_skipped(folder, names):
    return [n for n in names if n in SKIP_DIRS]


def _check_new(name, root):
    check_name(name)
    if os.path.exists(os.path.join(root, "sketches", name)):
        raise UserError("esiste già uno sketch '%s'" % name)
    if os.path.exists(os.path.join(root, "controllers", name)):
        raise UserError("'%s' è il nome di un controller del simulatore: scegline un altro" % name)


def create_sketch(name, template=BASE, root=ROOT, template_file=TEMPLATE):
    """New sketch `name`, a copy of `template` with its name replaced, and its controller.
    BASE: a PlatformIO project (platformio.ini, src/main.cpp from template_file, include/,
    lib/). An existing PlatformIO project is copied without .pio/ and .vscode/ (the name is
    replaced in its main file and platformio.ini); an .ino sketch stays an .ino sketch.
    Returns the path of the main file."""
    _check_new(name, root)
    folder = sketch_dir(name, root)
    if template == BASE:
        _write(os.path.join(folder, SRC, MAIN), _read(template_file).replace("SKETCH_NAME", name))
        _write(os.path.join(folder, PLATFORMIO_INI), BASE_INI.replace("SKETCH_NAME", name))
        for d in (INCLUDE, LIB):
            os.makedirs(os.path.join(folder, d), exist_ok=True)
    elif template in list_sketches(root) and is_platformio(template, root):
        shutil.copytree(sketch_dir(template, root), folder, ignore=_ignore_skipped)
        main = os.path.join(folder, os.path.relpath(sketch_path(template, root), sketch_dir(template, root)))
        for path in (main, os.path.join(folder, PLATFORMIO_INI)):
            _write(path, _read(path).replace(template, name))
    elif template in list_sketches(root):
        text = _read(sketch_path(template, root)).replace(template, name)
        os.makedirs(folder)
        _write(sketch_path(name, root), text)
        source = sketch_dir(template, root)  # other files of the sketch (.h, .cpp) come along
        for other in os.listdir(source):
            if other != template + ".ino" and os.path.isfile(os.path.join(source, other)):
                shutil.copy2(os.path.join(source, other), os.path.join(folder, other))
    else:
        raise UserError("modello sconosciuto: '%s'" % template)
    ensure_controller(name, root)
    return sketch_path(name, root)


def import_project(name, project, root=ROOT, replace=False):
    """Copies the PlatformIO project in folder `project` (the robot's, opened in VS Code) into
    sketches/<name>/, so that matches and series can play it: platformio.ini, src/, include/,
    lib/ and the lib_deps already downloaded (.pio/libdeps/); not the builds, .vscode/, test/
    or anything else. Its OpenMV scripts (openmv/) go to the simulator's openmv/
    (import_camera_scripts).
    With `replace`, sketch `name` (a PlatformIO project) is updated from it. Returns the path
    of the main file."""
    check_name(name)
    project = os.path.abspath(os.path.expanduser(str(project or "").strip()))
    if not (os.path.isfile(os.path.join(project, PLATFORMIO_INI)) and os.path.isdir(os.path.join(project, SRC))):
        raise UserError("%s non è un progetto PlatformIO: ci vogliono platformio.ini e la cartella src" % project)
    folder = sketch_dir(name, root)
    if os.path.normcase(os.path.abspath(folder)) == os.path.normcase(project):
        raise UserError("il progetto è già sketches/%s" % name)
    update = replace and name in list_sketches(root)
    if update:
        if not is_platformio(name, root):
            raise UserError("%s è uno sketch .ino: importa il progetto con un altro nome" % name)
    else:
        _check_new(name, root)
    # Every check before anything is written: a failed update leaves the sketch as it was.
    if not _sources_in(os.path.join(project, SRC), True):
        raise UserError("nessun file .cpp o .c in %s" % os.path.join(project, SRC))
    for script in camera_script_names(name, project):
        target = os.path.join(root, OPENMV, script)
        if os.path.exists(target) and not os.path.isfile(os.path.join(target, IMPORTED)):
            raise UserError("c'è già uno script della camera openmv/%s: importa il progetto con un altro nome" % script)
    # Copied next to the sketch first, then swapped in: an error while copying (a file in
    # use on Windows, a full disk) does not leave half a project.
    staging = folder + ".importa"
    shutil.rmtree(staging, ignore_errors=True)
    try:
        os.makedirs(staging)
        shutil.copy2(os.path.join(project, PLATFORMIO_INI), os.path.join(staging, PLATFORMIO_INI))
        for d in (SRC, INCLUDE, LIB, os.path.join(".pio", "libdeps")):
            if os.path.isdir(os.path.join(project, d)):
                shutil.copytree(os.path.join(project, d), os.path.join(staging, d), ignore=_ignore_skipped)
    except OSError as e:
        shutil.rmtree(staging, ignore_errors=True)
        raise UserError("copia del progetto non riuscita: %s" % e)
    os.makedirs(folder, exist_ok=True)
    for d in (SRC, INCLUDE, LIB, os.path.join(".pio", "libdeps")):
        shutil.rmtree(os.path.join(folder, d), ignore_errors=True)
    os.replace(os.path.join(staging, PLATFORMIO_INI), os.path.join(folder, PLATFORMIO_INI))
    for d in (SRC, INCLUDE, LIB, os.path.join(".pio", "libdeps")):
        if os.path.isdir(os.path.join(staging, d)):
            os.makedirs(os.path.dirname(os.path.join(folder, d)), exist_ok=True)
            os.replace(os.path.join(staging, d), os.path.join(folder, d))
    shutil.rmtree(staging, ignore_errors=True)
    ensure_controller(name, root)
    import_camera_scripts(name, project, root)
    return sketch_path(name, root)  # the camera scripts: camera_script_names(name, project)


OPENMV = "openmv"
IMPORTED = ".importato"  # in openmv/<script>/: the project the script was copied from


def project_camera_scripts(project):
    """The OpenMV scripts of a robot's project: openmv/main.py, and openmv/<x>/main.py of
    each subfolder, as {suffix: folder} ("" for openmv/ itself)."""
    top = os.path.join(project, OPENMV)
    found = {}
    if os.path.isfile(os.path.join(top, "main.py")):
        found[""] = top
    if os.path.isdir(top):
        for entry in sorted(os.listdir(top)):
            sub = os.path.join(top, entry)
            if not entry.startswith(".") and os.path.isfile(os.path.join(sub, "main.py")):
                found[re.sub(r"[^a-z0-9_]", "_", entry.lower())] = sub
    return found


def camera_script_names(name, project):
    """Names the camera scripts of `project` get in the simulator's openmv/: <name>, or
    <name>_<subfolder> (at most 31 characters, as a sketch name)."""
    return {(name + "_" + suffix if suffix else name)[:31]: folder
            for suffix, folder in project_camera_scripts(project).items()}


def import_camera_scripts(name, project, root=ROOT):
    """Copies the OpenMV scripts of the robot's project (its openmv/ folder) into the
    simulator's openmv/<name>/ (or openmv/<name>_<x>/), where the simulated camera runs them
    (scripts/openmv_scripts.py): the robot reads the camera on its serial port as on the real
    robot. Only .py files. Returns the names of the scripts written."""
    written = []
    for script, source in camera_script_names(name, project).items():
        target = os.path.join(root, OPENMV, script)
        if os.path.exists(target) and not os.path.isfile(os.path.join(target, IMPORTED)):
            raise UserError("c'è già uno script della camera openmv/%s che non viene da un progetto importato: "
                            "importa con un altro nome" % script)
        shutil.rmtree(target, ignore_errors=True)
        os.makedirs(target)
        with open(os.path.join(target, IMPORTED), "w", encoding="utf-8", newline="\n") as f:
            f.write("%s\n" % os.path.join(source, "main.py"))
        for entry in sorted(os.listdir(source)):
            if entry.endswith(".py") and os.path.isfile(os.path.join(source, entry)):
                shutil.copy2(os.path.join(source, entry), os.path.join(target, entry))
        written.append(script)
    return written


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
    extras/ never are. A PlatformIO library (library.json, or any library of a project's lib/
    or .pio/libdeps/, `platformio`) with src/ has its headers in include/ and src/, as
    PlatformIO builds it."""

    def __init__(self, folder, platformio=False):
        self.folder = folder
        self.platformio = platformio
        self.name = os.path.basename(folder)
        src = os.path.join(folder, "src")
        manifest = any(os.path.isfile(os.path.join(folder, m)) for m in ("library.properties", "library.json"))
        if os.path.isdir(src) and (manifest or platformio):
            include = os.path.join(folder, "include")
            self.includes = ([include] if (platformio or os.path.isfile(os.path.join(folder, "library.json")))
                             and os.path.isdir(include) else []) + [src]
            self.sources = _sources_in(src, True)
        else:
            self.includes = [folder]
            self.sources = _sources_in(folder, False) + _sources_in(os.path.join(folder, "utility"), False)
        self.include = self.includes[-1]

    def has(self, header):
        return any(os.path.isfile(os.path.join(d, header)) for d in self.includes)

    def __repr__(self):
        return "Library(%r)" % self.folder


def library_dirs(root=ROOT, env=None):
    """Folders of libraries, in order: librerie/, then those of ICARO_LIBRERIE."""
    env = os.environ if env is None else env
    return [os.path.join(root, LIBRARIES)] + [d for d in env.get(LIBRARIES_ENV, "").split(os.pathsep) if d.strip()]


def _libraries_in(folder, platformio=False):
    if not os.path.isdir(folder):
        return []
    return [Library(os.path.join(folder, entry), platformio) for entry in sorted(os.listdir(folder))
            if not entry.startswith(".") and os.path.isdir(os.path.join(folder, entry))]


def find_libraries(root=ROOT, env=None, name=None):
    """Every library of the library folders, in search order; for PlatformIO sketch `name`,
    first those of its lib/ and of its .pio/libdeps/<environment>/, as PlatformIO finds them."""
    found = []
    if name is not None and is_platformio(name, root):
        found += _libraries_in(os.path.join(sketch_dir(name, root), LIB), True)
        libdeps = platformio_libdeps(name, root)
        if libdeps:
            found += _libraries_in(libdeps, True)
    for folder in library_dirs(root, env):
        found += _libraries_in(folder)
    return found


def _pick_library(header, candidates, notes):
    having = [lib for lib in candidates if lib.has(header)]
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
    fixed = project_include_dirs(name, root) + [os.path.join(root, d) for d in CORE_DIRS]
    core = [os.path.normcase(os.path.abspath(os.path.join(root, d))) + os.sep for d in CORE_DIRS]
    available = find_libraries(root, env, name)
    used = []
    todo = ([] if is_platformio(name, root) else [sketch_path(name, root)]) + project_sources(name, root)
    seen = set()
    while todo:
        path = todo.pop(0)
        key = os.path.normcase(os.path.abspath(path))
        if key in seen or any(key.startswith(c) for c in core):  # the core never includes a library
            continue
        seen.add(key)
        for quoted, header in includes_of(path):
            folders = ([os.path.dirname(path)] if quoted else []) + fixed + [d for lib in used for d in lib.includes]
            found = next((os.path.join(d, header) for d in folders if os.path.isfile(os.path.join(d, header))), None)
            if found is None:
                lib = _pick_library(header, [lib for lib in available if lib not in used], notes)
                if lib is None:
                    continue
                used.append(lib)
                todo += lib.sources
                found = next(os.path.join(d, header) for d in lib.includes if os.path.isfile(os.path.join(d, header)))
            todo.append(found)
    return used


def _make_path(path, base, folder):
    """`path` relative to `base` with / separators, as make and the compiler take it (`folder`:
    the library or sketch it belongs to, for the message)."""
    try:
        rel = os.path.relpath(path, base).replace(os.sep, "/")
    except ValueError:  # another drive (Windows)
        rel = path
    if MAKE_UNSAFE.search(rel):
        raise UserError("%s è in un percorso che make non gestisce (spazi, simboli o un altro disco): "
                        "rinomina il file o copia la libreria in %s/" % (folder, LIBRARIES))
    return rel


MIRROR = os.path.join("build", "librerie")  # under the controller's folder (or the root, make unit)


def _make_safe(lib, base):
    """`lib`, or a copy of it in <base>/build/librerie/ if make cannot take its path: PlatformIO
    names the folders of lib_deps after the library ("Adafruit BNO055"), and a library can be on
    another drive. The copy keeps the times of the files, so make rebuilds only what changed."""
    try:
        rel = os.path.relpath(lib.folder, base)
    except ValueError:  # another drive (Windows)
        rel = lib.folder
    if not MAKE_UNSAFE.search(rel.replace(os.sep, "/")):
        return lib
    mirror = os.path.join(base, MIRROR, re.sub(r"[^A-Za-z0-9_.-]", "_", lib.name))
    shutil.rmtree(mirror, ignore_errors=True)
    shutil.copytree(lib.folder, mirror, ignore=lambda folder, names: [n for n in names if n in SKIP_DIRS + (
        "examples", "extras")])
    copy = Library(mirror, lib.platformio)
    copy.name = lib.name
    return copy


def library_build(name, root=ROOT, env=None, base=None, notes=None):
    """(include folders, sources) of the libraries of sketch `name`, relative to `base` (the
    current folder by default: controllers/<name>/ for sketch.mk)."""
    if name not in list_sketches(root, copies=True):
        raise UserError("sketch sconosciuto: %s" % name)
    base = os.getcwd() if base is None else base
    includes, sources = [], []
    for lib in sketch_libraries(name, root, env, notes):
        lib = _make_safe(lib, base)
        includes += [_make_path(d, base, "la libreria " + lib.folder) for d in lib.includes]
        sources += [_make_path(s, base, "la libreria " + lib.folder) for s in lib.sources]
    return includes, sources


CORE_SOURCES_LINE = re.compile(r"^CORE_SOURCES\s*=(.*)$")
WRAPPERS = os.path.join("build", "sorgenti")  # under the controller's folder


def core_source_names(root=ROOT):
    """File names (without extension) of the simulated core, from CORE_SOURCES of sketch.mk."""
    path = os.path.join(root, "libraries", "arduino_sim", "sketch.mk")
    with open(path if os.path.isfile(path) else os.path.join(ROOT, "libraries", "arduino_sim", "sketch.mk"),
              encoding="utf-8") as f:
        lines = f.read().splitlines()
    text, inside = "", False
    for line in lines:
        m = CORE_SOURCES_LINE.match(line)
        if m or inside:
            part = m.group(1) if m else line
            inside = part.rstrip().endswith("\\")
            text += " " + part.rstrip().rstrip("\\")
            if not inside:
                break
    return {os.path.splitext(os.path.basename(t))[0] for t in text.split() if t.endswith((".cpp", ".c"))}


def _unique_sources(sources, base, taken, folder_of):
    """`sources` (paths relative to `base`) where a file name already used by another source
    or by the core (`taken`) is replaced by a wrapper in <base>/build/sorgenti/ that #includes
    it: Webots builds every object into one folder by file name, and a project can have
    src/motori/pins.cpp next to the core's pins.cpp. Quoted includes of the wrapped file still
    start from its own folder, and the compiler's messages name it."""
    out, seen = [], set(taken)
    for rel in sources:
        stem, ext = os.path.splitext(os.path.basename(rel))
        if stem not in seen:
            seen.add(stem)
            out.append(rel)
            continue
        flat = re.sub(r"[^A-Za-z0-9_]", "_", os.path.splitext(folder_of(rel))[0]).strip("_")
        stem = flat or stem
        while stem in seen:
            stem += "_"
        seen.add(stem)
        wrapper = os.path.join(base, WRAPPERS, stem + ext)
        target = os.path.relpath(os.path.join(base, rel), os.path.dirname(wrapper)).replace(os.sep, "/")
        text = "// %s: a copy of its name is in the build (scripts/sketches.py _unique_sources)\n#include \"%s\"\n" % (
            folder_of(rel), target)
        os.makedirs(os.path.dirname(wrapper), exist_ok=True)
        old = None
        if os.path.isfile(wrapper):
            with open(wrapper, encoding="utf-8") as f:
                old = f.read()
        if old != text:  # rewritten only when it changes: make keeps the object otherwise
            with open(wrapper, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
        out.append(_make_path(wrapper, base, folder_of(rel)))
    return out


def project_build(name, root=ROOT, env=None, base=None, notes=None):
    """(own include folders, library include folders, sources, defines) that sketch.mk adds
    for PlatformIO sketch `name`: its include/ and src/ (searched before the core, as in
    PlatformIO, so a header of the project like line.h wins), the folders of its libraries
    (after the core), every source under src/ and of its libraries (wrapped when two have the
    same file name, _unique_sources), the -D of its build_flags; relative to `base`."""
    lib_includes, lib_sources = library_build(name, root, env, base, notes)
    base = os.getcwd() if base is None else base
    where = "sketches/%s" % name
    folder = sketch_dir(name, root)
    own = [_make_path(s, base, s) for s in project_sources(name, root)]

    def folder_of(rel):
        full = os.path.normpath(os.path.join(base, rel))
        try:
            inside = os.path.relpath(full, folder)
        except ValueError:
            return rel
        return inside.replace(os.sep, "/") if not inside.startswith("..") else rel
    sources = _unique_sources(own + lib_sources, base, core_source_names(root), folder_of)
    return ([_make_path(d, base, where) for d in project_include_dirs(name, root)], lib_includes, sources,
            platformio_defines(name, root, notes))


def sketch_of_path(path):
    """Name of the sketch that file `path` belongs to (sketches/<name>/..., as make unit gives
    it); a bare name (or <name>.ino) is that sketch."""
    parts = re.split(r"[\\/]+", os.path.normpath(path))
    if len(parts) > 1 and "sketches" in parts[:-1]:
        return parts[len(parts) - 1 - parts[::-1].index("sketches") + 1]
    return os.path.splitext(parts[-1])[0]


def sketch_flags(name, root=ROOT, env=None, base=None, notes=None):
    """Compiler flags of sketch `name` without Webots (make unit): its board, for a PlatformIO
    project the -D of build_flags and its include/ and src/, and the include folders of its
    libraries (-isystem: their warnings are not the team's)."""
    includes, _ = library_build(name, root, env, base, notes)
    own = []
    if is_platformio(name, root):
        base_dir = os.getcwd() if base is None else base
        own = platformio_defines(name, root, notes) + [
            "-I" + _make_path(d, base_dir, "sketches/%s" % name) for d in project_include_dirs(name, root)]
    return " ".join(([board_flags(name, root)] if board_flags(name, root) else []) + own +
                    ["-isystem " + d for d in includes])


def main(argv=None):
    p = argparse.ArgumentParser(description="Sketches and their Webots controllers.")
    p.add_argument("--sync", action="store_true", help="write the missing controllers")
    p.add_argument("--new", metavar="NAME", help="new sketch")
    p.add_argument("--from", dest="template", default=BASE, help="template: base or an existing sketch")
    p.add_argument("--import", dest="project", metavar="FOLDER", help="with --new NAME: copy the PlatformIO "
                   "project in FOLDER into sketches/NAME (--update: over the sketch NAME)")
    p.add_argument("--update", action="store_true", help="with --import: replace the sketch's sources")
    p.add_argument("--flags", metavar="FILE", help="print the compiler flags of a sketch (a file of it, or its "
                   "name): board, defines, include folders and libraries")
    p.add_argument("--libraries", metavar="NAME", help="print for sketch.mk the include folders and sources of "
                   "the libraries of a sketch (of a PlatformIO project also its own, and its defines), "
                   "relative to the current folder")
    args = p.parse_args(argv)
    notes = []
    if args.flags or args.libraries:
        try:
            if args.flags:
                out = sketch_flags(sketch_of_path(args.flags), notes=notes)
            elif is_platformio(args.libraries):
                own, includes, sources, defines = project_build(args.libraries, notes=notes)
                out = " ".join([LIBRARY_OUTPUT] + ["-I" + d for d in own] + ["-isystem" + d for d in includes] +
                               defines + sources)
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
    if args.project and not args.new:
        p.error("--import needs --new NAME")
    if args.new:
        try:
            path = (import_project(args.new, args.project, replace=args.update) if args.project
                    else create_sketch(args.new, args.template))
        except UserError as e:
            sys.exit(str(e))
        print("%s: %s" % ("updated" if args.update else "new sketch", os.path.relpath(path, ROOT)))
    if args.sync or not args.new:
        for name in sync():
            print("controller written: controllers/%s/" % name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
