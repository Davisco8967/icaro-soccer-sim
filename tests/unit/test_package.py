"""Unit tests of the single package (scripts/package.py, ROADMAP fase 20): the files that go in,
the paths of Python embeddable, the layout of the package folder and of the zip, and the
launchers, make and find_webots() that prefer the Webots and the Python of the package. The
workflow .github/workflows/package.yml makes the real zips and tests them."""

import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "app"))

import icaro_app  # noqa: E402
import match  # noqa: E402
import package  # noqa: E402
import webview  # noqa: E402

# Python files run by something else than the package's Python: PlatformIO's own Python, and
# the scripts of the OpenMV camera (the runner executes them).
# tools/fusion: runs inside Autodesk Fusion, with Fusion's own Python.
NOT_OUR_PYTHON = ("tests/", "openmv/", "tools/platformio/", "libraries/openmv_sim/scripts/", "tools/fusion/")


def git_available():
    try:
        return subprocess.run(["git", "-C", ROOT, "rev-parse"], stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL).returncode == 0
    except OSError:
        return False


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


class FakeRun:
    """subprocess.run for the commands of package.py: git ls-files answered from a list, ditto
    copies (as on macOS), the others recorded."""

    def __init__(self, files):
        self.files, self.calls = files, []

    def __call__(self, cmd, **kwargs):
        self.calls.append(cmd)
        if cmd[0] == "git":
            return subprocess.CompletedProcess(cmd, 0, ("\0".join(self.files) + "\0").encode("utf-8"), b"")
        if cmd[0] == "ditto" and len(cmd) == 3:
            shutil.copytree(cmd[1], cmd[2], symlinks=True)
        return subprocess.CompletedProcess(cmd, 0, b"", b"")


class RepoFilesTest(unittest.TestCase):
    @unittest.skipUnless(git_available(), "needs the git repository")
    def test_the_project_goes_in_not_the_ci(self):
        files = package.repo_files(ROOT)
        for rel in ("ICARO Sim.command", "ICARO Sim.cmd", "make.cmd", "Makefile", "app/icaro_app.py",
                    "app/ui/index.html", "scripts/match.py", "controllers/referee/referee.py",
                    "worlds/match_2v2.wbt", "protos/IcaroRobot.proto", "tools/arduino/icaro/sim/platform.txt",
                    "README.md"):
            self.assertIn(rel, files)
        self.assertFalse([f for f in files if f.startswith(".github/")])
        self.assertNotIn("CLAUDE.md", files)
        self.assertFalse([f for f in files if f.endswith("/CLAUDE.md")])
        self.assertFalse([f for f in files if f.startswith(("logs/", "webots/", "python/", "dist/"))])

    def test_programs_of_the_controllers(self):
        with tempfile.TemporaryDirectory() as root:
            for name, program in (("a", "a"), ("b", None), ("c", "c.exe")):
                os.makedirs(os.path.join(root, "controllers", name))
                with open(os.path.join(root, "controllers", name, "Makefile"), "w", encoding="utf-8") as f:
                    f.write("include x\n")
                if program:
                    open(os.path.join(root, "controllers", name, program), "w", encoding="utf-8").close()
            os.makedirs(os.path.join(root, "controllers", "referee"))  # Python: no Makefile, no program
            self.assertEqual(package.controller_programs(root, "mac"), ["controllers/a/a"])
            self.assertEqual(package.controller_programs(root, "windows"), ["controllers/c/c.exe"])
            self.assertEqual(package.missing_programs(root, "mac"), ["b", "c"])
            self.assertEqual(package.missing_programs(root, "windows"), ["a", "b"])


class PythonPathsTest(unittest.TestCase):
    """Python embeddable has no folder of the script and no PYTHONPATH: every script that runs
    with it must be in a folder of its ._pth file."""

    def test_pth_file(self):
        text = package.pth_text("python312._pth")
        lines = [line for line in text.splitlines() if line and not line.startswith("#")]
        self.assertEqual(lines[:2], ["python312.zip", "."])
        self.assertIn("..\\app", lines)
        self.assertIn("..\\tools\\arduino", lines)
        self.assertEqual(lines[-1], "..\\webots\\lib\\controller\\python")
        self.assertNotIn("import site", lines)

    def test_folders_exist(self):
        for rel in package.PYTHON_PATHS:
            self.assertTrue(os.path.isdir(os.path.join(ROOT, rel)), rel)

    @unittest.skipUnless(git_available(), "needs the git repository")
    def test_every_script_of_ours_can_import_its_neighbours(self):
        scripts = [f for f in package.repo_files(ROOT) if f.endswith(".py") and not f.startswith(NOT_OUR_PYTHON)]
        self.assertIn("app/icaro_app.py", scripts)
        for rel in scripts:
            self.assertIn(os.path.dirname(rel), package.PYTHON_PATHS, "%s: add its folder to PYTHON_PATHS" % rel)

    def test_no_module_twice_and_none_hides_the_standard_library(self):
        seen = {}
        stdlib = set(getattr(sys, "stdlib_module_names", ())) | {"site", "sitecustomize", "usercustomize"}
        for rel in package.PYTHON_PATHS:
            for name in os.listdir(os.path.join(ROOT, rel)):
                if name.endswith(".py"):
                    module = name[:-3]
                    self.assertNotIn(module, seen, "%s in %s and %s" % (module, rel, seen.get(module)))
                    self.assertNotIn(module, stdlib, "%s/%s hides the standard library" % (rel, name))
                    seen[module] = rel


class DownloadTest(unittest.TestCase):
    def opener(self, data):
        class Resp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False
        return lambda url, timeout: Resp(data)

    def test_pinned(self):
        for url, sha in list(package.WEBOTS_DOWNLOADS.values()) + [package.PYTHON_DOWNLOAD]:
            self.assertTrue(url.startswith("https://"), url)
            self.assertRegex(sha, "^[0-9a-f]{64}$")
        self.assertIn("/R2027a/", package.WEBOTS_DOWNLOADS["mac"][0])
        self.assertIn(package.PYTHON_VERSION, package.PYTHON_DOWNLOAD[0])
        # The Windows installer is the one the CI job `windows` checks.
        self.assertIn(package.WEBOTS_DOWNLOADS["windows"][1], read(".github/workflows/ci.yml"))

    def test_sha_is_checked(self):
        data = b"webots"
        with tempfile.TemporaryDirectory() as d:
            path = package.download("https://x/webots.dmg", hashlib.sha256(data).hexdigest(), d, self.opener(data))
            with open(path, "rb") as f:
                self.assertEqual(f.read(), data)
            with self.assertRaises(package.PackageError):
                package.download("https://x/other.dmg", "0" * 64, d, self.opener(data))
            self.assertEqual(sorted(os.listdir(d)), ["webots.dmg"])  # nothing left of the bad one

    def test_fetch_without_webots(self):
        """With the Webots compiled by us only Python embeddable is downloaded (Windows)."""
        urls = []

        def opener(url, timeout):
            urls.append(url)
            raise OSError("no network in the test")
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(package.fetch("mac", d, opener, webots=False), [])
            with self.assertRaises(OSError):
                package.fetch("windows", d, opener, webots=False)
        self.assertEqual(urls, [package.PYTHON_DOWNLOAD[0]])


class StageTest(unittest.TestCase):
    """The package folder and its zip, from a small fake project."""

    FILES = ["ICARO Sim.cmd", "ICARO Sim.command", "app/icaro_app.py", "controllers/drive/Makefile",
             "controllers/drive/drive.cpp", "controllers/referee/referee.py"]

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root = os.path.join(self.tmp, "repo")
        for rel in self.FILES + ["logs/match_1/events.jsonl"]:
            path = os.path.join(self.root, *rel.split("/"))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                f.write(rel + "\n")
        self.out = os.path.join(self.tmp, "dist")

    def program(self, name):
        with open(os.path.join(self.root, "controllers", "drive", name), "wb") as f:
            f.write(b"\x7fprogram")

    def python_zip(self):
        path = os.path.join(self.tmp, "python-embed.zip")
        with zipfile.ZipFile(path, "w") as z:
            for name in ("python.exe", "python312.dll", "python312.zip"):
                z.writestr(name, b"x")
            z.writestr("python312._pth", "python312.zip\n.\n\n# Uncomment to run site.main() automatically\n#import site\n")
        return path

    def test_windows(self):
        webots = os.path.join(self.tmp, "Webots")
        os.makedirs(os.path.join(webots, "msys64", "ucrt64", "bin"))
        open(os.path.join(webots, "msys64", "ucrt64", "bin", "webots.exe"), "w", encoding="utf-8").close()
        run = FakeRun(self.FILES)
        with self.assertRaises(package.PackageError):  # make build first
            package.stage(self.root, self.out, "windows", webots, self.python_zip(), run=run)
        self.program("drive.exe")
        with self.assertRaises(package.PackageError):  # Python embeddable is needed
            package.stage(self.root, self.out, "windows", webots, None, run=run)
        dest = package.stage(self.root, self.out, "windows", webots, self.python_zip(), version="v1.0", run=run)
        self.assertEqual(os.path.basename(dest), "ICARO-Sim")
        for rel in self.FILES + ["controllers/drive/drive.exe", "webots/msys64/ucrt64/bin/webots.exe",
                                 "python/python.exe", "python/python312._pth", "pacchetto.json"]:
            self.assertTrue(os.path.isfile(os.path.join(dest, *rel.split("/"))), rel)
        self.assertFalse(os.path.exists(os.path.join(dest, "logs")))
        with open(os.path.join(dest, "python", "python312._pth"), encoding="utf-8") as f:
            self.assertEqual(f.read(), package.pth_text("python312._pth"))
        with open(os.path.join(dest, "pacchetto.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f), {"versione": "v1.0", "sistema": "windows", "webots": "R2027a",
                                            "python": package.PYTHON_VERSION})
        self.assertEqual(icaro_app.package_info(dest)["versione"], "v1.0")
        self.assertEqual(package.longest_path(dest),
                         (len(os.path.join("ICARO-Sim", "webots", "msys64", "ucrt64", "bin", "webots.exe")),
                          os.path.join("ICARO-Sim", "webots", "msys64", "ucrt64", "bin", "webots.exe")))
        zip_path = package.archive(dest, self.out, "windows", "v1.0")
        self.assertEqual(os.path.basename(zip_path), "ICARO-Sim-v1.0-windows.zip")
        with zipfile.ZipFile(zip_path) as z:
            names = z.namelist()
        self.assertIn("ICARO-Sim/ICARO Sim.cmd", names)
        self.assertIn("ICARO-Sim/webots/msys64/ucrt64/bin/webots.exe", names)
        self.assertTrue(all(n.startswith("ICARO-Sim/") for n in names))
        # Again: the old folder goes.
        dest = package.stage(self.root, self.out, "windows", webots, self.python_zip(), run=run)
        self.assertTrue(os.path.isfile(os.path.join(dest, "pacchetto.json")))

    def test_web_client_of_the_3d_view(self):
        """build/wwi (app/webview.py fetch) goes in: the 3D view works without internet."""
        webots = os.path.join(self.tmp, "Webots")
        os.makedirs(os.path.join(webots, "msys64", "ucrt64", "bin"))
        open(os.path.join(webots, "msys64", "ucrt64", "bin", "webots.exe"), "w", encoding="utf-8").close()
        self.program("drive.exe")
        client = os.path.join(self.root, "build", "wwi", "R2027a")
        os.makedirs(client)
        with open(os.path.join(client, "WebotsView.js"), "w", encoding="utf-8") as f:
            f.write("export {}\n")
        dest = package.stage(self.root, self.out, "windows", webots, self.python_zip(), run=FakeRun(self.FILES))
        self.assertTrue(os.path.isfile(os.path.join(dest, "build", "wwi", "R2027a", "WebotsView.js")))
        self.assertTrue(webview.CACHE.startswith(os.path.join(ROOT, *package.WEB_CLIENT_DIR.split("/"))))

    def test_mac(self):
        app = os.path.join(self.tmp, "Webots.app")
        os.makedirs(os.path.join(app, "Contents", "MacOS"))
        open(os.path.join(app, "Contents", "MacOS", "webots"), "w", encoding="utf-8").close()
        self.program("drive")
        run = FakeRun(self.FILES)
        with self.assertRaises(package.PackageError):
            package.stage(self.root, self.out, "mac", os.path.join(self.tmp, "Webots"), run=run)
        dest = package.stage(self.root, self.out, "mac", app, run=run)
        self.assertTrue(os.path.isfile(os.path.join(dest, "webots", "Webots.app", "Contents", "MacOS", "webots")))
        self.assertFalse(os.path.exists(os.path.join(dest, "python")))
        program = os.path.join(dest, "controllers", "drive", "drive")
        self.assertIn(["install_name_tool", "-add_rpath", "@executable_path/../../webots/Webots.app", program],
                      run.calls)
        self.assertIn(["codesign", "--force", "--sign", "-", program], run.calls)
        # The rpath goes from controllers/<name>/ to the package folder.
        self.assertEqual(os.path.normpath(os.path.join(os.path.dirname(program), "../../webots/Webots.app")),
                         os.path.join(dest, "webots", "Webots.app"))

    @unittest.skipIf(os.name == "nt", "symbolic links")
    def test_zip_keeps_links_and_permissions(self):
        folder = os.path.join(self.tmp, "ICARO-Sim")
        os.makedirs(os.path.join(folder, "Versions", "A"))
        with open(os.path.join(folder, "Versions", "A", "tool"), "w", encoding="utf-8") as f:
            f.write("#!/bin/sh\n")
        os.chmod(os.path.join(folder, "Versions", "A", "tool"), 0o755)
        os.symlink("A", os.path.join(folder, "Versions", "Current"))
        path = package.zip_folder(folder, os.path.join(self.tmp, "p.zip"))
        with zipfile.ZipFile(path) as z:
            info = {i.filename: i for i in z.infolist()}
            link = info["ICARO-Sim/Versions/Current"]
            self.assertEqual((link.external_attr >> 16) & 0o170000, 0o120000)
            self.assertEqual(z.read(link), b"A")
            self.assertEqual((info["ICARO-Sim/Versions/A/tool"].external_attr >> 16) & 0o777, 0o755)


class InstallerTest(unittest.TestCase):
    """The installers made from the package folder: Inno Setup on Windows, ICARO Sim.app in a
    dmg on macOS (scripts/package.py installer). The workflow installs and tests them."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.out = os.path.join(self.tmp, "dist")
        self.folder = os.path.join(self.out, "ICARO-Sim")
        os.makedirs(self.folder)
        with open(os.path.join(self.folder, package.MANIFEST), "w", encoding="utf-8") as f:
            json.dump(package.manifest("v1.0", "mac"), f)

    def test_numeric_version(self):
        self.assertEqual(package.numeric_version("v1.0"), "1.0.0.0")
        self.assertEqual(package.numeric_version("v2.1.3"), "2.1.3.0")
        self.assertEqual(package.numeric_version("dev-37"), "0.0.0.37")
        self.assertEqual(package.numeric_version("dev"), "0.0.0.0")

    def test_inno_script(self):
        iss = read("tools/windows/icaro_sim.iss")
        cmd = package.iscc_command("ISCC.exe", self.folder, self.out, "v1.0")
        self.assertEqual(cmd[-1], package.INNO_SCRIPT)
        defines = dict(a[2:].split("=", 1) for a in cmd if a.startswith("/D"))
        self.assertEqual(defines["OutputBase"], "ICARO-Sim-v1.0-windows-setup")
        self.assertEqual(defines["NumVersion"], "1.0.0.0")
        for name in defines:  # every define is used by the script
            self.assertIn("{#%s}" % name, iss)
        # The same AppId forever: a new version updates the old one.
        self.assertIn("AppId={{CC5C2F7A-6606-4670-B322-585DDDDBD36B}", iss)
        # Per user and writable (ICARO Sim writes in its folder), no spaces (make).
        self.assertIn("PrivilegesRequired=lowest", iss)
        self.assertIn("DefaultDirName={autopf}\\ICARO-Sim", iss)
        self.assertIn('Filename: "{app}\\ICARO Sim.cmd"', iss)
        self.assertIn('Name: "{app}\\webots"', iss)  # an older Webots goes whole
        self.assertIn("Italian.isl", iss)

    def test_windows_needs_a_windows_package(self):
        run = FakeRun([])
        with self.assertRaises(package.PackageError):
            package.installer("windows", self.folder, self.out, "v1.0", run=run)
        with self.assertRaises(package.PackageError):  # not a package folder
            package.installer("windows", self.tmp, self.out, "v1.0", run=run)
        self.assertEqual(run.calls, [])

    def test_find_iscc(self):
        self.assertEqual(package.find_iscc(which=lambda n: None, isfile=lambda p: p == package.ISCC_PATHS[0]),
                         package.ISCC_PATHS[0])
        with self.assertRaises(package.PackageError):
            package.find_iscc(which=lambda n: None, isfile=lambda p: False)

    @unittest.skipIf(os.name == "nt", "symbolic links")
    def test_mac(self):
        os.makedirs(os.path.join(self.folder, "webots", "Webots.app", "Contents"))
        run = FakeRun([])
        dmg = package.installer("mac", self.folder, self.out, "v1.0", run=run)
        self.assertEqual(dmg, os.path.join(self.out, "ICARO-Sim-v1.0-mac.dmg"))
        hdiutil = [c for c in run.calls if c[0] == "hdiutil"]
        self.assertEqual(len(hdiutil), 1)
        self.assertEqual(hdiutil[0][hdiutil[0].index("-volname") + 1], "ICARO Sim")
        self.assertEqual(hdiutil[0][-1], dmg)
        # What went in the disk image, before hdiutil: the app, then the app alone in out/.
        staged = os.path.join(self.out, "dmg")
        self.assertFalse(os.path.exists(staged))
        self.assertFalse(os.path.exists(os.path.join(self.out, "ICARO Sim.app")))
        app = package.mac_app(self.folder, self.out, "v1.0", run=FakeRun([]))
        import plistlib
        with open(os.path.join(app, "Contents", "Info.plist"), "rb") as f:
            info = plistlib.load(f)
        self.assertEqual(info["CFBundleExecutable"], "icaro-sim")
        self.assertEqual(info["CFBundleShortVersionString"], "v1.0")
        program = os.path.join(app, "Contents", "MacOS", "icaro-sim")
        self.assertTrue(os.access(program, os.X_OK))
        self.assertTrue(os.path.isfile(os.path.join(app, "Contents", "Resources", "ICARO-Sim", "pacchetto.json")))
        # The dmg has a link to Applications, to drag the app there.
        run = FakeRun([])
        seen = []
        real = run.__call__

        def record(cmd, **kwargs):
            if cmd[0] == "hdiutil":
                src = cmd[cmd.index("-srcfolder") + 1]
                seen.append((os.readlink(os.path.join(src, "Applications")), sorted(os.listdir(src))))
            return real(cmd, **kwargs)
        package.mac_dmg(app, self.out, "v1.0", run=record)
        self.assertEqual(seen, [("/Applications", ["Applications", "ICARO Sim.app"])])

    def test_mac_program(self):
        text = read("tools/macos/icaro-sim")
        self.assertTrue(text.startswith("#!/bin/sh\n"))
        if os.name != "nt":
            self.assertTrue(os.access(os.path.join(ROOT, "tools", "macos", "icaro-sim"), os.X_OK))
        # A copy outside the app, without spaces (make), made again when the version changes.
        self.assertIn('home_dir=${ICARO_SIM_HOME:-"$HOME/Library/ICARO-Sim"}', text)
        self.assertNotIn(" ", "Library/ICARO-Sim")
        self.assertIn('cmp -s "$here/pacchetto.json" "$home_dir/pacchetto.json"', text)
        self.assertLess(text.index('rm -rf "$home_dir/webots"'), text.index("ditto --noqtn"))
        self.assertIn("xattr -r -d com.apple.quarantine", text)
        self.assertIn('exec "$home_dir/ICARO Sim.command" "$@"', text)  # the workflow's --selftest
        self.assertIn('open -a Terminal "$home_dir/ICARO Sim.command"', text)


class PreferThePackageTest(unittest.TestCase):
    def test_find_webots(self):
        package_exe = os.path.join(ROOT, "webots", "msys64", "ucrt64", "bin", "webots.exe")
        mine = os.path.join(r"D:\Webots", "msys64", "ucrt64", "bin", "webots.exe")
        found = match.find_webots(env={"WEBOTS_HOME": r"D:\Webots"}, isfile=lambda p: p in {package_exe, mine},
                                  which=lambda name: None)
        self.assertEqual(found, package_exe)
        mac = os.path.join(ROOT, "webots", "Webots.app", "Contents", "MacOS", "webots")
        self.assertEqual(match.find_webots(env={}, isfile=lambda p: p == mac, which=lambda n: None), mac)

    def test_launchers_and_make(self):
        cmd = read("ICARO Sim.cmd")
        self.assertIn('if exist "%~dp0python\\python.exe" set "PATH=%~dp0python;%PATH%"', cmd)
        self.assertIn('set "WEBOTS_HOME=%~dp0webots"', cmd)
        self.assertLess(cmd.index("%~dp0python"), cmd.index("python -c"))  # before Python is looked for
        self.assertIn("exit /b %status%", cmd)  # the workflow's --selftest fails if the app fails
        self.assertIn(b"\r\n", open(os.path.join(ROOT, "ICARO Sim.cmd"), "rb").read())
        command = read("ICARO Sim.command")
        self.assertIn("xattr -r -d com.apple.quarantine", command)
        self.assertIn('WEBOTS_HOME="$PWD/webots/Webots.app"', command)
        self.assertIn("xcode-select --install", command)
        self.assertLess(command.index("xcode-select -p"), command.index("python3 app/icaro_app.py"))
        make_cmd = read("make.cmd")
        self.assertIn('set "WEBOTS_HOME=%~dp0webots"', make_cmd)
        self.assertLess(make_cmd.index("%~dp0webots"), make_cmd.index("%ProgramFiles%"))
        self.assertRegex(read("Makefile"), r"wildcard webots/Webots\.app/Contents/MacOS/webots\)")
        self.assertTrue(re.search(r"^/webots/$", read(".gitignore"), re.M))

    def test_install_command_line_tools(self):
        calls = []
        icaro_app.install_command_line_tools("darwin", popen=lambda cmd, **k: calls.append(cmd))
        self.assertEqual(calls, [["xcode-select", "--install"]])
        with self.assertRaises(icaro_app.UserError):
            icaro_app.install_command_line_tools("win32", popen=lambda cmd, **k: calls.append(cmd))

    def test_package_info(self):
        self.assertIsNone(icaro_app.package_info(os.path.join(ROOT, "docs")))


@unittest.skipIf(os.name == "nt" or not shutil.which("make"), "make and a POSIX shell")
class MacLinkTest(unittest.TestCase):
    """On a Mac the controllers are linked with room for one more rpath, the one that
    relocate_mac_programs adds (without it install_name_tool fails: "larger updated load
    commands do not fit"). Checked with a uname that says Darwin."""

    def lflags(self, system):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "bin"))
            uname = os.path.join(tmp, "bin", "uname")
            with open(uname, "w", encoding="utf-8") as f:
                f.write("#!/bin/sh\necho %s\n" % system)
            os.chmod(uname, 0o755)
            show = os.path.join(tmp, "show.mk")
            with open(show, "w", encoding="utf-8") as f:
                f.write('show:\n\t@echo "LFLAGS=$$LFLAGS"\n')  # as the sub-make of a controller sees it
            skip = ("LFLAGS", "MAKEFLAGS", "MFLAGS")
            env = {k: v for k, v in os.environ.items() if k not in skip}
            env["PATH"] = os.path.join(tmp, "bin") + os.pathsep + env.get("PATH", "")
            res = subprocess.run(["make", "-s", "-f", "Makefile", "-f", show, "show"], cwd=ROOT, env=env,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
            self.assertEqual(res.returncode, 0, res.stderr)
            return res.stdout.strip()

    def test_headerpad_on_mac_only(self):
        self.assertEqual(self.lflags("Darwin"), "LFLAGS=-Wl,-headerpad_max_install_names")
        self.assertEqual(self.lflags("Linux"), "LFLAGS=")


class WorkflowTest(unittest.TestCase):
    def test_package_workflow(self):
        text = read(".github/workflows/package.yml")
        self.assertIn("workflow_dispatch", text)
        self.assertRegex(text, r"tags:\s*\[\s*\"v\*\"\s*\]")
        for system in package.SYSTEMS:
            for cmd in ("fetch", "build"):
                self.assertRegex(text, r"scripts[/\\]package\.py %s --system %s" % (cmd, system))
        # The zips are tested through the launchers, with no other Webots and (Windows) no other Python.
        self.assertIn('./"ICARO Sim.command" --selftest', text)
        self.assertIn('call "ICARO Sim.cmd" --selftest', text)
        self.assertIn("mv webots ", text)
        self.assertIn("Rename-Item 'C:\\Program Files\\Webots'", text)
        self.assertIn('set "PATH=%SystemRoot%\\System32;%SystemRoot%"\n', text)
        self.assertIn("python-%s-embed-amd64.zip" % package.PYTHON_VERSION, text)

    def test_release_by_hand(self):
        """A release also from the site (Run workflow with the version): checked first (v1.0, from
        main, a new tag), made only if both zips passed, tagged on the commit that was tested."""
        text = read(".github/workflows/package.yml")
        self.assertRegex(text, r"workflow_dispatch:\s*\n\s*inputs:\s*\n\s*release:")
        self.assertIn("inputs.release ||", text)  # the version of the zips
        self.assertIn("^v[0-9]+(\\.[0-9]+)*$", text)
        self.assertIn("refs/heads/main", text)
        self.assertIn("git/ref/tags/$VERSION", text)
        self.assertEqual(text.count("needs: [version, webots]"), 2)  # mac and windows wait for the check
        self.assertIn("needs: [mac, windows]", text)
        self.assertIn('gh release create "$VERSION"', text)
        for name in ("*.zip", "*.exe", "*.dmg"):
            self.assertIn("dist/ICARO-Sim-%s" % name, text)

    def test_release_has_our_webots(self):
        """Fase 26: a release has the Webots compiled by us and the client of the 3D view."""
        text = read(".github/workflows/package.yml")
        self.assertIn("uses: ./.github/workflows/webots.yml", text)
        self.assertIn("github.ref_type == 'tag' || inputs.release != '' || inputs.webots == 'icaro'", text)
        for name in ("webots-icaro-mac", "webots-icaro-windows"):
            self.assertIn("name: %s" % name, text)
            self.assertIn("name: %s" % name, read(".github/workflows/webots.yml"))
        self.assertIn("--no-webots", text)
        self.assertEqual(len(re.findall(r"app[/\\]webview\.py fetch", text)), 2)
        self.assertIn("pattern: ICARO-Sim-*", text)  # not the Webots installers in the release
        self.assertIn("workflow_call:", read(".github/workflows/webots.yml"))

    def test_installers(self):
        """Both installers are made from the package folder, installed as the team does and
        tested with --selftest."""
        text = read(".github/workflows/package.yml")
        for system in package.SYSTEMS:
            self.assertRegex(text, r"scripts[/\\]package\.py installer --system %s" % system)
        self.assertIn("windows-setup.exe", text)
        self.assertIn('LOCALAPPDATA%\\Programs\\ICARO-Sim', text)
        self.assertIn("unins000.exe", text)
        self.assertIn("Contents/MacOS/icaro-sim\" --selftest", text)
        self.assertIn("ICARO_SIM_HOME", text)
        self.assertIn('--target "$GITHUB_SHA"', text)


if __name__ == "__main__":
    unittest.main()
