"""PlatformIO extra script of the environment [env:sim]: the robot's program built for the
simulator, and Upload on a robot of ICARO Sim (docs/TEENSY_VIRTUALE.md §5, ROADMAP fase 14).

The app (Campo di prova tab, "Collega PlatformIO") writes the environment into the project's
platformio.ini, see platformio_env() below:

  [env:sim]
  platform = native@1.2.1
  lib_compat_mode = off
  lib_ignore = Adafruit NeoPixel
  extra_scripts = pre:<simulator>/tools/platformio/icaro_sim.py
  custom_icaro_sim = <simulator>          the simulator folder
  custom_icaro_webots = <Webots folder>   WEBOTS_HOME of this computer
  custom_icaro_board = TEENSY41           the virtual board (libraries/arduino_sim/boards.h)
  upload_port = giallo1                   the robot: giallo1, giallo2, blu1 or blu2
  monitor_port = socket://localhost:8651  its USB port (scripts/flash.py USB_PORT_BASE)

The script adds the simulated core (the sources of libraries/arduino_sim/sketch.mk: the same
core as the sketches of the simulator), its include folders and the controller library of
Webots; .ino files are converted as the Arduino framework does. The native platform's Upload
runs the program on this computer: here it sends it to the app instead
(tools/icaro_upload.py), and the robot runs it from setup(). On Windows the compiler is the
g++ of Webots, as for `make build`. The lib_deps of the project build with the simulated
core (lib_compat_mode = off). Python 3 standard library and the SCons of PlatformIO.
"""

import glob
import ntpath
import os
import posixpath
import re
import sys

ENV_NAME = "sim"
NATIVE = "native@1.2.1"  # the version this script was tried with (CI job platformio)
ROBOTS = ("giallo1", "giallo2", "blu1", "blu2")  # scripts/flash.py ROBOTS
DEFAULT_BOARD = "TEENSY41"
ASSIGNMENT = re.compile(r"^CORE_SOURCES\s*=(.*)$")


def core_sources(root):
    """The sources of the simulated core, from libraries/arduino_sim/sketch.mk (CORE_SOURCES):
    one list for make and PlatformIO."""
    with open(os.path.join(root, "libraries", "arduino_sim", "sketch.mk"), encoding="utf-8") as f:
        lines = f.read().splitlines()
    text, inside = "", False
    for line in lines:
        m = ASSIGNMENT.match(line)
        if m or inside:
            part = m.group(1) if m else line
            inside = part.rstrip().endswith("\\")
            text += " " + part.rstrip().rstrip("\\")
            if not inside:
                break
    return [os.path.join(root, *t[len("$(ROOT)/"):].split("/")) for t in text.split()
            if t.startswith("$(ROOT)/") and t.endswith(".cpp")]


def platform_path(platform):
    """os.path of `platform`, from any computer (the tests ask for the three)."""
    return ntpath if platform == "win32" else posixpath


def webots_paths(home, platform=sys.platform):
    """(include folders, library folder, run-time folders) of the Webots controller library."""
    path = platform_path(platform)
    base = path.join(home, "Contents") if platform == "darwin" else home
    include = [path.join(base, "include", "controller", "c"), path.join(base, "include", "controller", "cpp")]
    lib = path.join(base, "lib", "controller")
    # macOS: libController's install name is @rpath/Contents/lib/controller/..., so the
    # run path is Webots.app itself (resources/Makefile.include of Webots).
    rpath = [home, lib] if platform == "darwin" else [lib]
    return include, lib, rpath


def include_folders(root):
    libs = os.path.join(root, "libraries")
    return [libs] + [os.path.join(libs, n) for n in ("arduino_sim", "icaro_hal", "icaro_common")]


def toolchain_path(home, platform=sys.platform):
    """Folders to put first on PATH so that gcc and g++ are those of Webots (Windows only)."""
    if platform != "win32":
        return []
    path = platform_path(platform)
    mingw = path.join(home, "msys64", "ucrt64", "bin")
    return [path.join(mingw, "cpp"), mingw, path.join(home, "msys64", "usr", "bin")]


def upload_command(root, label, python=None):
    """What Upload runs: tools/icaro_upload.py with the program, the robot and the name the
    app shows (the project's folder: the program is always .pio/build/sim/program)."""
    tool = os.path.join(root, "tools", "icaro_upload.py")
    return '"%s" "%s" --robot "$UPLOAD_PORT" --label "%s" "$SOURCE"' % (python or "$PYTHONEXE", tool,
                                                                         re.sub(r'["$`\\]', "", label))


def platformio_env(root, webots_home, robot, usb_port, board=DEFAULT_BOARD):
    """The [env:sim] section the app writes into platformio.ini (forward slashes: PlatformIO
    reads them on Windows too)."""
    if robot not in ROBOTS:
        raise ValueError("robot sconosciuto: %r" % (robot,))
    slash = lambda p: p.replace("\\", "/")  # noqa: E731
    return "\n".join([
        "[env:%s]" % ENV_NAME,
        "; ICARO Sim: Upload carica il programma sul robot simulato, Monitor apre la sua porta USB.",
        "; Scritto dall'app (scheda Campo di prova, Collega PlatformIO): si può riscrivere da lì.",
        "platform = %s" % NATIVE,
        "lib_compat_mode = off",
        "lib_ignore = Adafruit NeoPixel",  # writes on the chip's registers: the simulated core has its own
        "extra_scripts = pre:%s" % slash(os.path.join(root, "tools", "platformio", "icaro_sim.py")),
        "custom_icaro_sim = %s" % slash(root),
        "custom_icaro_webots = %s" % slash(webots_home),
        "custom_icaro_board = %s" % board,
        "upload_port = %s" % robot,
        "monitor_port = socket://localhost:%d" % usb_port,
        "",
    ])


SECTION = re.compile(r"^\s*\[([^\]]*)\]")


def set_env(ini_text, section):
    """platformio.ini with [env:sim] replaced by `section` (or added at the end); the rest of
    the file stays as it is."""
    out, skipping, done = [], False, False
    for line in ini_text.splitlines(keepends=True):
        m = SECTION.match(line)
        if m:
            skipping = m.group(1).strip() == "env:" + ENV_NAME
            if skipping and not done:
                out.append(section if section.endswith("\n") else section + "\n")
                done = True
        if not skipping:
            out.append(line)
    if not done:
        if out and not out[-1].endswith("\n"):
            out.append("\n")
        if out and out[-1].strip():
            out.append("\n")
        out.append(section)
    return "".join(out)


def configure(env):
    """The SCons part: the core, the flags, the compiler and Upload (see the docstring)."""
    root = env.GetProjectOption("custom_icaro_sim")
    home = env.GetProjectOption("custom_icaro_webots")
    board = env.GetProjectOption("custom_icaro_board", DEFAULT_BOARD)
    for name, path in (("custom_icaro_sim", root), ("custom_icaro_webots", home)):
        if not os.path.isdir(path):
            sys.stderr.write("ICARO Sim: %s = %s non è una cartella: ricollega PlatformIO dall'app.\n" % (name, path))
            env.Exit(1)
    if board not in ("TEENSY41", "TEENSY40"):
        # A microcontroller of componenti/: its table goes into boards_custom.h, as in sketch.mk.
        sys.path.insert(0, os.path.join(root, "scripts"))
        import components
        components.write_header(os.path.join(root, "componenti"),
                                os.path.join(root, "libraries", "arduino_sim", "boards_custom.h"))
    include, lib, rpath = webots_paths(home)
    path = toolchain_path(home)
    if path:  # Windows: the native builder looks for gcc and g++ on PATH
        env["ENV"]["PATH"] = os.pathsep.join(path + [env["ENV"].get("PATH", "")])
    env.Append(
        CPPPATH=include_folders(root) + include,
        CPPDEFINES=["ARDUINO_SIM_BOARD_" + board],
        CCFLAGS=["-include", os.path.join(root, "libraries", "arduino_sim", "core_macros.h")],
        CXXFLAGS=["-std=c++17"],
        LIBPATH=[lib],
        LIBS=["CppController", "Controller"],
        LINKFLAGS=["-Wl,-rpath," + p for p in rpath] if sys.platform != "win32" else [],
    )
    libraries = os.path.join(root, "libraries")
    env.BuildSources(os.path.join("$BUILD_DIR", "icaro_sim"), libraries,
                     ["-<*>"] + ["+<%s>" % os.path.relpath(s, libraries).replace("\\", "/") for s in core_sources(root)])
    if glob.glob(os.path.join(env.subst("$PROJECT_SRC_DIR"), "*.ino")):
        env.ConvertInoToCpp()  # as the Arduino framework does (the native platform has none)

    command = upload_command(root, os.path.basename(env.subst("$PROJECT_DIR")))

    def alias(env, target, source=None, action=None, **kw):
        # The native platform's Upload runs the program here: the robot runs it instead.
        if action is not None and target == "upload":
            action = env.VerboseAction(command, "Uploading $SOURCE to ICARO Sim ($UPLOAD_PORT)")
        return type(env).Alias(env, target, source, action, **kw)

    env.AddMethod(alias, "Alias")
    if not env.subst("$UPLOAD_PORT"):
        env.Replace(UPLOAD_PORT=ROBOTS[0])


try:
    Import("env")  # noqa: F821  (SCons: PlatformIO runs this file as a pre: extra script)
except NameError:  # imported by the tests and by the app
    pass
else:
    configure(env)  # noqa: F821
