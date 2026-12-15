#!/usr/bin/env python3
"""The single package of ICARO Sim (ROADMAP fase 20): one zip for macOS and one for Windows
with Webots inside. Unzip it, double click ICARO Sim, nothing else to install (on macOS the
Command Line Tools of Apple, which cannot be shipped: the launcher asks for them).

  python3 scripts/package.py fetch --system mac|windows --dest DIR
      downloads the pinned Webots R2027a (and, for Windows, Python embeddable), SHA-256 checked
  python3 scripts/package.py build --system mac|windows --webots PATH [--python ZIP]
                                   [--version V] --out DIR
      after `make build`: writes DIR/ICARO-Sim-<V>-<system>.zip
  python3 scripts/package.py installer --system mac|windows --folder DIR/ICARO-Sim
                                       [--version V] --out DIR
      after build: DIR/ICARO-Sim-<V>-windows-setup.exe (Inno Setup, tools/windows/icaro_sim.iss)
      or DIR/ICARO-Sim-<V>-mac.dmg ("ICARO Sim.app", tools/macos/icaro-sim)
  python3 scripts/package.py list --system mac|windows
      the files of the project that go in the package

What is in ICARO-Sim/ (the workflow .github/workflows/package.yml makes both):
- the files of the repository (git ls-files) but .github/ and CLAUDE.md;
- build/wwi, the client of the 3D view, if app/webview.py fetch downloaded it;
- the controllers built (controllers/<name>/<name>, .exe on Windows); on macOS each also
  finds Webots inside the package (rpath @executable_path/../../webots/Webots.app);
- webots/: Webots.app on macOS, the installed Webots folder on Windows;
- python/ (Windows): Python embeddable, with the folders of the project in its ._pth file;
- pacchetto.json: version, system, Webots and Python of the package.
The launchers (ICARO Sim.command, ICARO Sim.cmd), make and match.find_webots() prefer the
Webots and the Python of the package when they are there. Python 3 standard library.
"""

import argparse
import hashlib
import json
import os
import posixpath
import re
import shutil
import stat
import subprocess
import sys
import time
import urllib.request
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACKAGE_DIR = "ICARO-Sim"     # the folder in the zip: no spaces (make and the recipes)
SYSTEMS = ("mac", "windows")
WEBOTS_VERSION = "R2027a"
WEBOTS_DIR = "webots"
PYTHON_DIR = "python"
MANIFEST = "pacchetto.json"
EXCLUDED = (".github/",)      # files of the repository that are not for the team
WEB_CLIENT_DIR = "build/wwi"  # the client of the 3D view (app/webview.py fetch): in, for no internet
EXCLUDED_NAMES = ("CLAUDE.md",)  # instructions for Claude, wherever they are, not for the team
# Downloads (url, SHA-256): the same Webots installer as the CI job `windows`.
WEBOTS_DOWNLOADS = {
    "mac": ("https://github.com/cyberbotics/webots/releases/download/R2027a/webots-R2027a.dmg",
            "869d8a21562c04dc26544b00738105f18d417d66c8fd9fdc7d225f9d9799156a"),
    "windows": ("https://github.com/cyberbotics/webots/releases/download/R2027a/webots-R2027a_setup.exe",
                "439aa7d95462597835356a1204dfed34885a9adfdce478f52fd24a507c59c72f"),
}
PYTHON_VERSION = "3.12.10"  # the last 3.12 with Windows binaries; the CI tests 3.12
PYTHON_DOWNLOAD = ("https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip",
                   "4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3")
# Python embeddable reads sys.path only from its ._pth file: no PYTHONPATH, no folder of the
# script. So the folders whose scripts run with it (the app, scripts, tools, Python
# controllers) are listed there, and the Python API of Webots, which Webots would give in
# PYTHONPATH. tests/unit/test_package.py checks that every such script is in one of them.
PYTHON_PATHS = ("app", "scripts", "tools", "tools/arduino", "controllers/campo_prova",
                "controllers/referee", "controllers/test_flash", "libraries/openmv_sim")
WEBOTS_PYTHON_API = WEBOTS_DIR + "/lib/controller/python"
MAC_RPATH = "@executable_path/../../" + WEBOTS_DIR + "/Webots.app"  # controllers/<name>/<name>
CHUNK = 1 << 20
# The installers (docs/SVILUPPO.md "Gli installer").
APP_NAME = "ICARO Sim"
MAC_APP = APP_NAME + ".app"
MAC_PROGRAM = "icaro-sim"                     # Contents/MacOS/icaro-sim, from tools/macos/
MAC_BUNDLE_ID = "local.icaro.sim"
INNO_SCRIPT = os.path.join(ROOT, "tools", "windows", "icaro_sim.iss")
ISCC_PATHS = (r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe", r"C:\Program Files\Inno Setup 6\ISCC.exe")


class PackageError(Exception):
    pass


# ---- What goes in -----------------------------------------------------------------------------

def repo_files(root=ROOT, run=subprocess.run):
    """The files of the repository (relative, with /) that go in the package."""
    out = run(["git", "-C", root, "ls-files", "-z"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if out.returncode != 0:
        raise PackageError("git ls-files: %s" % out.stderr.decode("utf-8", "replace").strip())
    files = [f for f in out.stdout.decode("utf-8").split("\0") if f]
    return sorted(f for f in files if not f.startswith(EXCLUDED) and posixpath.basename(f) not in EXCLUDED_NAMES
                  and os.path.isfile(os.path.join(root, f)))


def program_name(controller, system):
    return controller + (".exe" if system == "windows" else "")


def controller_programs(root, system):
    """controllers/<name>/<name>[.exe] built by make build (relative, with /)."""
    found = []
    folder = os.path.join(root, "controllers")
    for name in sorted(os.listdir(folder)):
        if os.path.isfile(os.path.join(folder, name, "Makefile")):
            rel = "controllers/%s/%s" % (name, program_name(name, system))
            if os.path.isfile(os.path.join(root, *rel.split("/"))):
                found.append(rel)
    return found


def missing_programs(root, system):
    """Controllers with a Makefile and no program: make build was not run (or failed)."""
    folder = os.path.join(root, "controllers")
    return sorted(n for n in os.listdir(folder)
                  if os.path.isfile(os.path.join(folder, n, "Makefile"))
                  and not os.path.isfile(os.path.join(folder, n, program_name(n, system))))


def pth_text(pth_name, paths=PYTHON_PATHS):
    """The ._pth file of python/: the standard library, then the project's folders (relative
    to python/, as the file wants them)."""
    stdlib = pth_name[:-len("._pth")] + ".zip"
    lines = ["# %s" % stdlib, "# Written by scripts/package.py: the folders of ICARO Sim, then the Python API of Webots.",
             stdlib, "."]
    lines += ["..\\" + p.replace("/", "\\") for p in paths]
    lines.append("..\\" + WEBOTS_PYTHON_API.replace("/", "\\"))
    return "\n".join(lines) + "\n"


def manifest(version, system, python=None):
    return {"versione": version, "sistema": system, "webots": WEBOTS_VERSION, "python": python}


# ---- Downloads --------------------------------------------------------------------------------

def download(url, sha256, dest, opener=urllib.request.urlopen):
    """Downloads `url` into the folder `dest`; PackageError if its SHA-256 is not `sha256`."""
    os.makedirs(dest, exist_ok=True)
    path = os.path.join(dest, posixpath.basename(url))
    digest = hashlib.sha256()
    with opener(url, timeout=300) as resp, open(path + ".part", "wb") as f:
        for block in iter(lambda: resp.read(CHUNK), b""):
            digest.update(block)
            f.write(block)
    if digest.hexdigest() != sha256:
        os.remove(path + ".part")
        raise PackageError("%s: SHA-256 %s, atteso %s" % (url, digest.hexdigest(), sha256))
    os.replace(path + ".part", path)
    return path


def fetch(system, dest, opener=urllib.request.urlopen, webots=True):
    """The official Webots (not with webots=False: the Webots compiled by us comes from the
    workflow Webots ICARO) and, for Windows, Python embeddable."""
    paths = [download(*WEBOTS_DOWNLOADS[system], dest=dest, opener=opener)] if webots else []
    if system == "windows":
        paths.append(download(*PYTHON_DOWNLOAD, dest=dest, opener=opener))
    return paths


# ---- The package folder -----------------------------------------------------------------------

def copy_files(root, files, dest):
    for rel in files:
        target = os.path.join(dest, *rel.split("/"))
        os.makedirs(os.path.dirname(target), exist_ok=True)
        shutil.copy2(os.path.join(root, *rel.split("/")), target)


def add_python(zip_path, dest):
    """Python embeddable in dest/python, its ._pth with the folders of the project."""
    folder = os.path.join(dest, PYTHON_DIR)
    with zipfile.ZipFile(zip_path) as z:
        names = z.namelist()
        if any(n.startswith(("/", "\\")) or ".." in n.replace("\\", "/").split("/") for n in names):
            raise PackageError("%s: percorsi non validi nello zip" % zip_path)
        z.extractall(folder)
    pths = [n for n in names if n.endswith("._pth") and "/" not in n]
    if len(pths) != 1 or not os.path.isfile(os.path.join(folder, "python.exe")):
        raise PackageError("%s non sembra Python embeddable (python.exe e un file ._pth)" % zip_path)
    with open(os.path.join(folder, pths[0]), "w", encoding="utf-8", newline="\r\n") as f:
        f.write(pth_text(pths[0]))
    return folder


def relocate_mac_programs(dest, programs, run=subprocess.run):
    """macOS: each controller finds libController in the Webots of the package (an rpath next
    to the one of the computer that built it), signed again (ad hoc) after the change."""
    for rel in programs:
        path = os.path.join(dest, *rel.split("/"))
        for cmd in (["install_name_tool", "-add_rpath", MAC_RPATH, path], ["codesign", "--force", "--sign", "-", path]):
            if run(cmd).returncode != 0:
                # Programs linked before the Makefile asked for room for one more rpath.
                hint = ""
                if cmd[0] == "install_name_tool":
                    hint = " (se manca spazio per l'rpath: make clean, poi make build)"
                raise PackageError("%s non riuscito%s" % (" ".join(cmd), hint))


def stage(root, out, system, webots, python_zip=None, version="dev", run=subprocess.run):
    """Writes out/ICARO-Sim; returns its path."""
    if system not in SYSTEMS:
        raise PackageError("sistema sconosciuto: %s" % system)
    if system == "windows" and not python_zip:
        raise PackageError("per Windows serve Python embeddable (--python)")
    missing = missing_programs(root, system)
    if missing:
        raise PackageError("controller non compilati (prima make build): %s" % ", ".join(missing))
    dest = os.path.join(out, PACKAGE_DIR)
    if os.path.exists(dest):
        shutil.rmtree(dest)
    os.makedirs(dest)
    programs = controller_programs(root, system)
    copy_files(root, repo_files(root, run=run), dest)
    copy_files(root, programs, dest)
    web_client = os.path.join(root, *WEB_CLIENT_DIR.split("/"))
    if os.path.isdir(web_client):
        shutil.copytree(web_client, os.path.join(dest, *WEB_CLIENT_DIR.split("/")))
    if system == "mac":
        if not webots.rstrip("/").endswith(".app") or not os.path.isdir(webots):
            raise PackageError("--webots deve essere Webots.app")
        os.makedirs(os.path.join(dest, WEBOTS_DIR))
        # ditto keeps the symbolic links and the signature of Webots.app.
        if run(["ditto", webots, os.path.join(dest, WEBOTS_DIR, "Webots.app")]).returncode != 0:
            raise PackageError("ditto di Webots.app non riuscito")
        relocate_mac_programs(dest, programs, run=run)
    else:
        if not os.path.isfile(os.path.join(webots, "msys64", "ucrt64", "bin", "webots.exe")):
            raise PackageError("--webots deve essere la cartella di Webots (con msys64\\ucrt64\\bin\\webots.exe)")
        shutil.copytree(webots, os.path.join(dest, WEBOTS_DIR), symlinks=True)
    python = None
    if system == "windows":
        add_python(python_zip, dest)
        python = PYTHON_VERSION
    with open(os.path.join(dest, MANIFEST), "w", encoding="utf-8") as f:
        json.dump(manifest(version, system, python), f, indent=1)
    return dest


def longest_path(folder):
    """(characters, path) of the longest path in `folder`, its name first, as in the zip.
    Windows: "Extract All" of the Explorer stops at 259 characters, the folder the zip is
    unzipped in included (README: unzip in a short folder if Windows says the path is too long)."""
    base = os.path.dirname(folder)
    best = (0, "")
    for current, dirs, names in os.walk(folder):
        for name in dirs + names:
            rel = os.path.relpath(os.path.join(current, name), base)
            best = max(best, (len(rel), rel))
    return best


def zip_folder(folder, zip_path):
    """A zip of `folder` (its name as the first level), with Unix permissions and symbolic
    links, ZIP64 for the big ones."""
    base = os.path.dirname(folder)
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as z:
        for current, dirs, names in os.walk(folder):
            dirs.sort()
            for name in sorted(names) + [d for d in dirs if os.path.islink(os.path.join(current, d))]:
                path = os.path.join(current, name)
                arc = os.path.relpath(path, base).replace(os.sep, "/")
                st = os.lstat(path)
                if stat.S_ISLNK(st.st_mode):
                    info = zipfile.ZipInfo(arc, time.localtime(st.st_mtime)[:6])
                    info.create_system = 3
                    info.external_attr = (stat.S_IFLNK | 0o777) << 16
                    z.writestr(info, os.readlink(path))
                else:
                    z.write(path, arc)
            dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(current, d))]
    return zip_path


def archive(dest, out, system, version, run=subprocess.run):
    """out/ICARO-Sim-<version>-<system>.zip: on macOS with ditto (as the Finder makes it)."""
    zip_path = os.path.join(out, base_name(version, system) + ".zip")
    if os.path.exists(zip_path):
        os.remove(zip_path)
    if system == "mac" and sys.platform == "darwin":
        if run(["ditto", "-c", "-k", "--keepParent", dest, zip_path]).returncode != 0:
            raise PackageError("ditto -c non riuscito")
        return zip_path
    return zip_folder(dest, zip_path)


# ---- The installers -----------------------------------------------------------------------------

def numeric_version(version):
    """The version as four numbers for Windows (VersionInfoVersion): v1.2 -> 1.2.0.0,
    dev-37 -> 0.0.0.37, anything else -> 0.0.0.0."""
    m = re.match(r"^v(\d+(?:\.\d+){0,3})$", version)
    if m:
        parts = m.group(1).split(".")
    else:
        m = re.match(r"^dev-(\d+)$", version)
        parts = ["0", "0", "0", m.group(1)] if m else []
    parts = [str(min(int(n), 65535)) for n in parts]
    return ".".join(parts + ["0"] * (4 - len(parts)))


def base_name(version, system):
    return "%s-%s-%s" % (PACKAGE_DIR, version.replace("/", "-"), system)


def info_plist(version):
    """Info.plist of ICARO Sim.app."""
    entries = [("CFBundleName", APP_NAME), ("CFBundleDisplayName", APP_NAME),
               ("CFBundleIdentifier", MAC_BUNDLE_ID), ("CFBundleExecutable", MAC_PROGRAM),
               ("CFBundlePackageType", "APPL"), ("CFBundleShortVersionString", version),
               ("CFBundleVersion", numeric_version(version)), ("LSMinimumSystemVersion", "11.0")]
    body = "".join("  <key>%s</key>\n  <string>%s</string>\n" % (k, xml_escape(v)) for k, v in entries)
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
            '<plist version="1.0">\n<dict>\n' + body + '</dict>\n</plist>\n')


def xml_escape(text):
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def mac_app(folder, out, version, root=ROOT, run=subprocess.run):
    """out/ICARO Sim.app: the package folder in Contents/Resources/ICARO-Sim, the program
    tools/macos/icaro-sim that opens a copy of it (see there why)."""
    if not os.path.isdir(os.path.join(folder, WEBOTS_DIR, "Webots.app")):
        raise PackageError("%s non è un pacchetto per Mac (manca webots/Webots.app)" % folder)
    app = os.path.join(out, MAC_APP)
    if os.path.exists(app):
        shutil.rmtree(app)
    contents = os.path.join(app, "Contents")
    os.makedirs(os.path.join(contents, "MacOS"))
    os.makedirs(os.path.join(contents, "Resources"))
    with open(os.path.join(contents, "Info.plist"), "w", encoding="utf-8") as f:
        f.write(info_plist(version))
    program = os.path.join(contents, "MacOS", MAC_PROGRAM)
    shutil.copyfile(os.path.join(root, "tools", "macos", MAC_PROGRAM), program)
    os.chmod(program, 0o755)
    # ditto keeps the symbolic links and the signatures of Webots.app and of the controllers.
    if run(["ditto", folder, os.path.join(contents, "Resources", PACKAGE_DIR)]).returncode != 0:
        raise PackageError("ditto del pacchetto in %s non riuscito" % MAC_APP)
    return app


def mac_dmg(app, out, version, run=subprocess.run):
    """out/ICARO-Sim-<version>-mac.dmg: ICARO Sim.app and a link to Applications, to drag it there."""
    staging = os.path.join(out, "dmg")
    if os.path.exists(staging):
        shutil.rmtree(staging)
    os.makedirs(staging)
    if run(["ditto", app, os.path.join(staging, MAC_APP)]).returncode != 0:
        raise PackageError("ditto di %s non riuscito" % MAC_APP)
    os.symlink("/Applications", os.path.join(staging, "Applications"))
    dmg = os.path.join(out, base_name(version, "mac") + ".dmg")
    if os.path.exists(dmg):
        os.remove(dmg)
    cmd = ["hdiutil", "create", "-volname", APP_NAME, "-srcfolder", staging, "-fs", "HFS+",
           "-format", "UDZO", "-ov", dmg]
    if run(cmd).returncode != 0:
        raise PackageError("hdiutil create non riuscito")
    shutil.rmtree(staging)
    return dmg


def find_iscc(which=shutil.which, isfile=os.path.isfile):
    found = which("iscc") or which("ISCC.exe")
    if found:
        return found
    for path in ISCC_PATHS:
        if isfile(path):
            return path
    raise PackageError("Inno Setup 6 non trovato (ISCC.exe): installalo da jrsoftware.org")


def iscc_command(iscc, folder, out, version, script=INNO_SCRIPT):
    return [iscc, "/Qp", "/DSourceDir=" + os.path.abspath(folder), "/DAppVersion=" + version,
            "/DNumVersion=" + numeric_version(version), "/DOutputDir=" + os.path.abspath(out),
            "/DOutputBase=" + base_name(version, "windows") + "-setup", script]


def windows_installer(folder, out, version, iscc=None, run=subprocess.run):
    """out/ICARO-Sim-<version>-windows-setup.exe, with Inno Setup (tools/windows/icaro_sim.iss)."""
    if not os.path.isfile(os.path.join(folder, WEBOTS_DIR, "msys64", "ucrt64", "bin", "webots.exe")):
        raise PackageError("%s non è un pacchetto per Windows (manca webots\\msys64\\ucrt64\\bin\\webots.exe)" % folder)
    os.makedirs(out, exist_ok=True)
    if run(iscc_command(iscc or find_iscc(), folder, out, version)).returncode != 0:
        raise PackageError("Inno Setup (ISCC) non riuscito")
    return os.path.join(out, base_name(version, "windows") + "-setup.exe")


def installer(system, folder, out, version, run=subprocess.run):
    if not os.path.isfile(os.path.join(folder, MANIFEST)):
        raise PackageError("%s non è la cartella di un pacchetto (manca %s): prima package.py build" % (folder, MANIFEST))
    if system == "mac":
        app = mac_app(folder, out, version, run=run)
        dmg = mac_dmg(app, out, version, run=run)
        shutil.rmtree(app)
        return dmg
    return windows_installer(folder, out, version, run=run)


def main(argv=None):
    p = argparse.ArgumentParser(description="Il pacchetto unico di ICARO Sim (Webots dentro)")
    sub = p.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch", help="scarica Webots (e per Windows Python embeddable), SHA-256 controllato")
    f.add_argument("--system", choices=SYSTEMS, required=True)
    f.add_argument("--dest", required=True)
    f.add_argument("--no-webots", action="store_true", help="senza Webots (si usa quello compilato da noi)")
    b = sub.add_parser("build", help="dopo make build: scrive lo zip del pacchetto")
    b.add_argument("--system", choices=SYSTEMS, required=True)
    b.add_argument("--webots", required=True, help="Webots.app (macOS) o la cartella di Webots (Windows)")
    b.add_argument("--python", help="lo zip di Python embeddable (Windows)")
    b.add_argument("--version", default="dev")
    b.add_argument("--out", required=True)
    b.add_argument("--no-zip", action="store_true", help="solo la cartella ICARO-Sim")
    i = sub.add_parser("installer", help="dopo build: l'installer (.exe con Inno Setup, .dmg sul Mac)")
    i.add_argument("--system", choices=SYSTEMS, required=True)
    i.add_argument("--folder", required=True, help="la cartella ICARO-Sim fatta da build")
    i.add_argument("--version", default="dev")
    i.add_argument("--out", required=True)
    ls = sub.add_parser("list", help="i file del progetto che vanno nel pacchetto")
    ls.add_argument("--system", choices=SYSTEMS, required=True)
    args = p.parse_args(argv)
    try:
        if args.cmd == "fetch":
            for path in fetch(args.system, args.dest, webots=not args.no_webots):
                print(path)
        elif args.cmd == "installer":
            print(installer(args.system, args.folder, args.out, args.version))
        elif args.cmd == "list":
            for rel in repo_files() + controller_programs(ROOT, args.system):
                print(rel)
        else:
            dest = stage(ROOT, args.out, args.system, args.webots, args.python, args.version)
            length, rel = longest_path(dest)
            print("package: longest path %d characters: %s" % (length, rel), file=sys.stderr)
            print(dest if args.no_zip else archive(dest, args.out, args.system, args.version))
    except PackageError as e:
        print("package: %s" % e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
