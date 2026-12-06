#!/usr/bin/env python3
"""The virtual Teensy in the Arduino IDE 2 and in Arduino CLI (docs/TEENSY_VIRTUALE.md §5,
ROADMAP fase 15): the platform icaro:sim in the sketchbook, and two small tools of its
recipes.

  python3 tools/arduino/icaro_arduino.py install [--sketchbook DIR] [--webots PATH]
  python3 tools/arduino/icaro_arduino.py where      # the sketchbook the IDE uses
  python3 tools/arduino/icaro_arduino.py size PROGRAM            (recipe.advanced_size.pattern)
  python3 tools/arduino/icaro_arduino.py run WEBOTS_HOME TOOL ...  (Windows: the compilers of Webots)

install writes <sketchbook>/hardware/icaro/sim/ (the Arduino platform specification: a
platform installed by hand in the sketchbook, FQBN icaro:sim:<board>):
- platform.txt, as in tools/arduino/icaro/sim/ (recipes, upload, ports, monitor);
- boards.txt, from libraries/arduino_sim/boards.h (scripts/boards.py);
- cores/icaro/, one file per source of the simulated core (libraries/arduino_sim/sketch.mk,
  the same list as PlatformIO), each including the source of the simulator folder;
- platform.local.txt, the paths of this computer: simulator, Python, compilers, Webots.
The app does the same (Campo di prova tab, "Installa per l'Arduino IDE"). Python 3 standard
library only.
"""

import argparse
import json
import ntpath
import os
import posixpath
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for _path in (os.path.join(ROOT, "scripts"), os.path.join(ROOT, "tools", "platformio")):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import boards  # noqa: E402
import icaro_sim  # noqa: E402  (core sources, Webots paths and the Windows toolchain: as PlatformIO)
import pluggable  # noqa: E402  (PROTOCOL of the ports, tools/arduino)

VENDOR, ARCH, CORE = "icaro", "sim", "icaro"
PLATFORM_SOURCE = os.path.join(ROOT, "tools", "arduino", VENDOR, ARCH)
MARK = "# ICARO Sim"  # first characters of every file it writes: a folder of ours
GENERATED = "Written by ICARO Sim (tools/arduino/icaro_arduino.py): install it again from the app, do not edit."


class InstallError(Exception):
    pass


def system(platform=sys.platform):
    return "linux" if platform.startswith("linux") else platform


def path_module(platform=sys.platform):
    return ntpath if system(platform) == "win32" else posixpath


# ---- The sketchbook ------------------------------------------------------------------------

def yaml_get(text, section, key):
    """`key` of the top-level `section` of a simple YAML file (arduino-cli.yaml), or None."""
    inside = False
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if not line[0].isspace():
            inside = stripped.split("#", 1)[0].strip() == section + ":"
            continue
        if inside and stripped.startswith(key + ":"):
            value = stripped[len(key) + 1:].strip()
            if value[:1] in "\"'" and value[-1:] == value[:1] and len(value) >= 2:
                value = value[1:-1]
            else:
                value = value.split(" #", 1)[0].strip()
            return value or None
    return None


def data_folder(platform=sys.platform, home=None):
    """directories.data of Arduino CLI by default (its configuration documentation)."""
    path, home = path_module(platform), home or os.path.expanduser("~")
    return {"win32": path.join(home, "AppData", "Local", "Arduino15"),
            "darwin": path.join(home, "Library", "Arduino15")}.get(system(platform), path.join(home, ".arduino15"))


def documents_folder(home):
    """The Documents folder of Windows (it may have moved, to OneDrive for example)."""
    try:
        import ctypes
        # FOLDERID_Documents {FDD39AD0-238F-46AF-ADB4-6C85480369C7}, as a GUID in memory.
        guid = (ctypes.c_ubyte * 16)(*bytes.fromhex("D09AD3FD8F23AF46ADB46C85480369C7"))
        out = ctypes.c_wchar_p()
        if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(out)) == 0:
            folder = out.value
            ctypes.windll.ole32.CoTaskMemFree(out)
            if folder:
                return folder
    except (ImportError, AttributeError, OSError, ValueError):
        pass
    return ntpath.join(home, "Documents")


def default_sketchbook(platform=sys.platform, home=None, documents=None):
    """directories.user of Arduino CLI by default: ~/Arduino on Linux, Documents/Arduino on
    macOS and Windows."""
    path, home = path_module(platform), home or os.path.expanduser("~")
    if system(platform) == "win32":
        return path.join(documents or documents_folder(home), "Arduino")
    if system(platform) == "darwin":
        return path.join(home, "Documents", "Arduino")
    return path.join(home, "Arduino")


def config_files(platform=sys.platform, home=None, env=None):
    """The configurations that may name the sketchbook, in order: the Arduino IDE 2's own
    (~/.arduinoIDE/arduino-cli.yaml, its "Sketchbook location"), then that of Arduino CLI."""
    path, home = path_module(platform), home or os.path.expanduser("~")
    env = os.environ if env is None else env
    files = [path.join(home, ".arduinoIDE", "arduino-cli.yaml")]
    if env.get("ARDUINO_CONFIG_FILE"):
        files.append(env["ARDUINO_CONFIG_FILE"])
    files.append(path.join(env.get("ARDUINO_DIRECTORIES_DATA") or data_folder(platform, home), "arduino-cli.yaml"))
    return files


def find_sketchbook(platform=sys.platform, home=None, env=None, documents=None, read=None):
    """The sketchbook the Arduino IDE (or Arduino CLI) of this computer uses."""
    env = os.environ if env is None else env

    def read_file(p):
        try:
            with open(p, encoding="utf-8") as f:
                return f.read()
        except OSError:
            return None

    read = read or read_file
    for config in config_files(platform, home, env):
        text = read(config)
        user = yaml_get(text, "directories", "user") if text else None
        if user:
            return user
    if env.get("ARDUINO_DIRECTORIES_USER"):
        return env["ARDUINO_DIRECTORIES_USER"]
    return default_sketchbook(platform, home, documents)


def platform_folder(sketchbook):
    return os.path.join(sketchbook, "hardware", VENDOR, ARCH)


# ---- The platform's files ---------------------------------------------------------------------

def slash(p):
    """A path for a recipe: forward slashes (Windows takes them too), no characters the
    recipes would read as quotes or as {property}."""
    p = p.replace("\\", "/")
    if any(c in p for c in '"{}'):
        raise InstallError("il percorso %s ha caratteri che l'Arduino IDE non accetta (\" { }): spostalo" % p)
    return p


def quote(p):
    return '"%s"' % slash(p)


def boards_txt():
    lines = [MARK + " boards: " + GENERATED,
             "# The boards of libraries/arduino_sim/boards.h, built for this computer and run in the simulator.", ""]
    for b in boards.boards():
        i = b["id"]
        lines += ["%s.name=ICARO Sim · %s (virtuale)" % (i, b["title"]),
                  "%s.build.core=%s" % (i, CORE),
                  "%s.build.board=ICARO_SIM_%s" % (i, b["macro"]),
                  "%s.build.icaro_board=%s" % (i, b["macro"]),
                  "%s.upload.tool=icaro_upload" % i,
                  "%s.upload.tool.default=icaro_upload" % i,
                  "%s.upload.tool.icaro=icaro_upload" % i,
                  # Without upload.protocol Arduino CLI asks for a programmer ("A programmer
                  # is required to upload", commands/service_upload.go of 1.6.0).
                  "%s.upload.protocol=%s" % (i, pluggable.PROTOCOL),
                  ""]
    return "\n".join(lines)


def core_files(root=ROOT):
    """{cores/icaro/<name>.cpp: text}: each includes a source of the simulated core, so that
    the platform follows the simulator folder (the include folders are in icaro.cflags)."""
    out = {}
    libraries = os.path.join(root, "libraries")
    for source in icaro_sim.core_sources(root):
        rel = os.path.relpath(source, libraries).replace("\\", "/")
        name = "cores/%s/%s" % (CORE, os.path.basename(source))
        if name in out:
            raise InstallError("due sorgenti del core con lo stesso nome: %s" % name)
        out[name] = "// %s\n// %s\n#include \"%s\"\n" % (MARK[2:], GENERATED, rel)
    return out


def python_command(python):
    """Python for the recipes: python.exe rather than pythonw.exe next to it (Windows), the
    console interpreter, for tools whose output the IDE reads."""
    folder, name = os.path.split(python)
    if name.lower() == "pythonw.exe" and os.path.isfile(os.path.join(folder, "python.exe")):
        return os.path.join(folder, "python.exe")
    return python


def local_properties(root, webots_home, python, platform=sys.platform):
    """{property: value} of platform.local.txt for this computer."""
    sysname = system(platform)
    include, lib, rpath = icaro_sim.webots_paths(webots_home, sysname)
    py = quote(python_command(python))
    if sysname == "win32":
        tool = "%s %s run %s" % (py, quote(os.path.join(root, "tools", "arduino", "icaro_arduino.py")), quote(webots_home))
        cc, cxx, ar = tool + " gcc", tool + " g++", tool + " ar"
    elif sysname == "darwin":
        cc, cxx, ar = "cc", "c++", "ar"
    else:
        cc, cxx, ar = "gcc", "g++", "ar"
    cflags = [quote("-I" + f) for f in icaro_sim.include_folders(root) + include]
    ldflags = [quote("-L" + lib), "-lCppController", "-lController"]
    if sysname != "win32":
        ldflags += [quote("-Wl,-rpath," + p) for p in rpath]
    if sysname == "linux":
        ldflags.append("-lm")
    return {
        "icaro.sim": slash(root),
        "icaro.webots": slash(webots_home),
        "icaro.python": py,
        "icaro.cc": cc,
        "icaro.cxx": cxx,
        "icaro.ar": ar,
        "icaro.cflags": " ".join(cflags),
        "icaro.ldflags": " ".join(ldflags),
        "icaro.exe": ".exe" if sysname == "win32" else "",
    }


def platform_local_txt(props):
    lines = [MARK + " platform.local: " + GENERATED, "# The paths of this computer (see platform.txt)."]
    return "\n".join(lines + ["%s=%s" % kv for kv in props.items()]) + "\n"


def platform_files(root, webots_home, python, platform=sys.platform, source=ROOT):
    """{relative path: text} of the platform folder for a computer where the simulator is in
    `root` (read from `source`, this folder: the same, but for the tests)."""
    with open(os.path.join(source, "tools", "arduino", VENDOR, ARCH, "platform.txt"), encoding="utf-8") as f:
        files = {"platform.txt": f.read()}
    files["boards.txt"] = boards_txt()
    files.update(core_files(source))
    files["platform.local.txt"] = platform_local_txt(local_properties(root, webots_home, python, platform))
    return files


def ours(folder):
    """The folder is empty or holds a platform this module wrote."""
    if not os.path.isdir(folder) or not os.listdir(folder):
        return True
    try:
        with open(os.path.join(folder, "platform.local.txt"), encoding="utf-8") as f:
            return f.read(len(MARK)) == MARK
    except OSError:
        return False


def install(sketchbook, webots_home, python=None, root=ROOT, platform=sys.platform):
    """Writes the platform in <sketchbook>/hardware/icaro/sim (what was there goes, if ours);
    returns the folder."""
    files = platform_files(root, webots_home, python or sys.executable, platform, source=root)
    folder = platform_folder(sketchbook)
    if not ours(folder):
        raise InstallError("%s c'è già e non l'ha scritta ICARO Sim: spostala e riprova" % folder)
    if os.path.isdir(folder):
        shutil.rmtree(folder)
    for rel, text in files.items():
        path = os.path.join(folder, *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    return folder


def installed(sketchbook):
    """The simulator folder of the platform installed in `sketchbook`, or None."""
    try:
        with open(os.path.join(platform_folder(sketchbook), "platform.local.txt"), encoding="utf-8") as f:
            for line in f:
                if line.startswith("icaro.sim="):
                    return line.split("=", 1)[1].strip()
    except OSError:
        pass
    return None


# ---- Tools of the recipes -------------------------------------------------------------------

def size_report(program):
    """recipe.advanced_size.pattern: what the IDE prints after a build."""
    try:
        size = os.path.getsize(program)
    except OSError:
        return {"output": "", "severity": "error", "error": "il programma %s non c'è" % program, "sections": []}
    return {"output": "Programma per ICARO Sim: %d byte. Gira su un robot del simulatore, non su un Teensy: "
                      "carica (Upload) con una porta \"ICARO Sim\"." % size,
            "severity": "info", "sections": []}


def run_tool(webots_home, tool, args, environ=None):
    """Windows: a compiler of Webots (MinGW, msys64/mingw64/bin) with its folders on PATH, as
    make.cmd and PlatformIO do: cc1plus and the linker find their DLLs only there."""
    env = dict(os.environ if environ is None else environ)
    path = icaro_sim.toolchain_path(webots_home, "win32")
    env["PATH"] = os.pathsep.join(path + [env.get("PATH", "")])
    exe = os.path.join(webots_home, "msys64", "mingw64", "bin", tool + ".exe")
    return subprocess.call([exe] + list(args), env=env)


def find_webots_home(explicit=None):
    import flash
    import match
    webots = match.find_webots(explicit)
    if not webots:
        raise InstallError("non trovo Webots R2025a: installalo, oppure indica dove con --webots")
    return flash.webots_home(webots)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv[:1] == ["run"] and len(argv) >= 3:  # the compiler's arguments as they are
        return run_tool(argv[1], argv[2], argv[3:])
    p = argparse.ArgumentParser(description="ICARO Sim nell'Arduino IDE (piattaforma icaro:sim)")
    sub = p.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("install", help="installa la piattaforma nella sketchbook")
    i.add_argument("--sketchbook", help="cartella della sketchbook (default: quella dell'Arduino IDE)")
    i.add_argument("--webots", help="l'eseguibile di Webots (default: come l'app)")
    sub.add_parser("where", help="la sketchbook che usa l'Arduino IDE")
    s = sub.add_parser("size", help="(ricetta) dimensione del programma")
    s.add_argument("program")
    sub.add_parser("run", help="(ricetta, Windows) un compilatore di Webots: run WEBOTS_HOME TOOL ARGOMENTI...")
    args = p.parse_args(argv)
    if args.cmd == "size":
        print(json.dumps(size_report(args.program)))
        return 0
    if args.cmd == "run":
        p.error("run WEBOTS_HOME TOOL ARGOMENTI...")
    if args.cmd == "where":
        sketchbook = find_sketchbook()
        print("sketchbook: %s\npiattaforma: %s (%s)" % (sketchbook, platform_folder(sketchbook),
                                                      "installata" if installed(sketchbook) else "non installata"))
        return 0
    try:
        folder = install(args.sketchbook or find_sketchbook(), find_webots_home(args.webots))
    except InstallError as e:
        print("icaro_arduino: %s" % e, file=sys.stderr)
        return 1
    print("installata in %s\nRiapri l'Arduino IDE: scheda \"ICARO Sim · Teensy 4.1 (virtuale)\", porta \"ICARO Sim · "
          "giallo 1\" (con l'app aperta), poi Carica e Serial Monitor." % folder)
    return 0


if __name__ == "__main__":
    # Arduino CLI hands our output to the IDE as UTF-8; on Windows a pipe would get cp1252
    # ("è" of the messages shown as a broken character).
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
