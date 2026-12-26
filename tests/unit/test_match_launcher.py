"""Unit tests for scripts/match.py (no Webots needed): the temporary world gets the chosen
sketches, robot configurations and referee options, the log summary reads the final score,
and every match keeps its files in logs/match_<date>/."""

import json
import math
import os
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import match  # noqa: E402


def compiled(root, sketch, program=True):
    """An (empty) controller of `sketch` in root, with its program unless it was never built."""
    folder = os.path.join(root, "controllers", sketch)
    for name in ["Makefile"] + ([sketch + (".exe" if os.name == "nt" else "")] if program else []):
        open(os.path.join(folder, name), "w", encoding="utf-8").close()


class BrokenProgramsTest(unittest.TestCase):
    """fase 48: a match says when a program is missing or ended by itself, and never hangs."""

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        os.makedirs(os.path.join(self.root, "controllers", "a"))
        os.makedirs(os.path.join(self.root, "worlds"))

    def test_not_compiled_or_half_out_of_range(self):
        compiled(self.root, "a", program=False)
        with self.assertRaisesRegex(RuntimeError, "not compiled"):
            match.play("a", "a", webots="webots", root=self.root)
        with self.assertRaisesRegex(RuntimeError, "Durata di un tempo"):
            match.play("a", "a", half=3, webots="webots", root=self.root)

    def test_controller_end(self):
        self.assertEqual(match.controller_end("WARNING: 'x' controller crashed.")[0], "x")
        self.assertIn("ciclo", match.controller_end("WARNING: 'x' controller exited with status: 3.")[1])
        self.assertIsNone(match.controller_end("INFO: 'x' controller exited with status: 0."))
        self.assertIsNone(match.controller_end("INFO: x: Starting controller: x"))

    def test_a_dead_referee_ends_the_match(self):
        compiled(self.root, "a")
        code = ("import time; print(\"WARNING: 'referee' controller exited with status: 1.\", flush=True); "
                "time.sleep(60)")
        start = time.monotonic()
        with mock.patch.object(match, "webots_command", return_value=[sys.executable, "-c", code]):
            info = match.play("a", "a", 60, fast=True, webots="webots", root=self.root,
                              base_world=match.BASE_WORLD, stamp="1")
        self.assertLess(time.monotonic() - start, 30)
        self.assertEqual((info["state"], info["problems"][0][0]), ("stopped", "referee"))


class MakeWorldTest(unittest.TestCase):
    def setUp(self):
        with open(match.BASE_WORLD, encoding="utf-8") as f:
            self.base = f.read()

    def test_sketches_and_referee_args(self):
        world = match.make_world(self.base, "mio_sketch", "altro", ["--half", "120", "--quit-at-end"])
        for robot, sketch in (("Y1", "mio_sketch"), ("Y2", "mio_sketch"), ("B1", "altro"), ("B2", "altro")):
            block = world[world.index("DEF %s IcaroRobot" % robot):]
            block = block[:block.index("\n}")]
            self.assertIn('controller "%s"' % sketch, block)
        self.assertIn('controller "referee"\n  controllerArgs [\n    "--half"\n    "120"\n    "--quit-at-end"\n  ]', world)
        self.assertEqual(world.count('controller "esempio_attaccante"'), 0)
        # Nothing else changes.
        self.assertEqual(len(world.splitlines()), len(self.base.splitlines()) + 1)

    def test_team_with_extern_robots(self):
        world = match.make_world(self.base, match.EXTERN, "altro", [])
        self.assertEqual(world.count('controller "<extern>"'), 2)
        for code, name in match.ROBOT_NAMES.items():  # the names Webots announces (app/flash_app.py)
            block = world[world.index("DEF %s IcaroRobot" % code):]
            self.assertIn('\n  name "%s"\n' % name, block[:block.index("\n}")])

    def test_missing_robot(self):
        with self.assertRaises(ValueError):
            match.set_controller("Robot {\n}\n", "Y1", "x")

    def test_first_robot_without_def(self):
        world = 'IcaroRobot {\n  name "a"\n  controller "old"\n}\nIcaroRobot {\n  controller "old"\n}\n'
        self.assertEqual(match.set_controller(world, None, "new").count('controller "new"'), 1)

    def test_prepare_match(self):
        folder = os.path.join("x", "logs", "match_1")
        world = match.prepare_match(self.base, "a", "b", 60, folder, record=True, telemetry=True,
                                    robots={"yellow": {"mass": 1.2}, "blue": {}})
        for robot in ("Y1", "Y2"):
            block = world[world.index("DEF %s IcaroRobot" % robot):]
            self.assertIn("  mass 1.2", block[:block.index("\n}")])
        for robot in ("B1", "B2"):
            block = world[world.index("DEF %s IcaroRobot" % robot):]
            self.assertNotIn("mass", block[:block.index("\n}")])
        self.assertEqual(world.count("  telemetry TRUE"), 4)
        self.assertIn('"%s"' % match.world_path(os.path.join(folder, "events.jsonl")), world)
        self.assertIn('"%s"' % match.world_path(os.path.join(folder, "replay.html")), world)
        self.assertIn('"--poses"\n    "%s"' % match.world_path(os.path.join(folder, "poses.csv")), world)
        # Fase 18: the human referee's commands; no coin toss without a seed.
        self.assertIn('"--control"\n    "%s"' % match.world_path(os.path.join(folder, "control.json")), world)
        self.assertNotIn('"--seed"', world)
        # Fase 19: the state of the match for the app's 2D view.
        self.assertIn('"--live"\n    "%s"' % match.world_path(os.path.join(folder, "live.json")), world)

    def test_rules(self):
        """Arbitro personalizzabile: the rules go to rules.json in the match folder and the
        referee reads them (--rules); wrong rules are refused before Webots starts."""
        folder = tempfile.mkdtemp()
        try:
            self.assertNotIn('"--rules"', match.prepare_match(self.base, "a", "b", 60, folder))
            rules = {"preset": "allenamento", "lop_time": 15}
            world = match.prepare_match(self.base, "a", "b", 60, folder, rules=rules)
            path = os.path.join(folder, match.RULES_FILE)
            self.assertIn('"--rules"\n    "%s"' % match.world_path(path), world)
            self.assertEqual(match.load_rules(path), rules)
            with open(path, "w", encoding="utf-8") as f:
                f.write('{"lop_time": "dieci"}')
            with self.assertRaises(RuntimeError):
                match.load_rules(path)
            with self.assertRaises(RuntimeError):
                match.play("a", "b", rules={"preset": "nessuno"}, webots="none")
        finally:
            shutil.rmtree(folder)

    def test_seed(self):
        """Fase 17: --seed N gives the robots the noise seeds 10 N + 1 .. 4; without it, those of
        the world (1 .. 4, as seed 0)."""
        def seeds(world):
            return [int(node(world, "DEF %s IcaroRobot" % r).split("noiseSeed ")[1].split()[0])
                    for r in ("Y1", "Y2", "B1", "B2")]
        self.assertEqual(seeds(self.base), [1, 2, 3, 4])
        self.assertEqual(seeds(match.prepare_match(self.base, "a", "b", 60, "f")), [1, 2, 3, 4])
        self.assertEqual(seeds(match.prepare_match(self.base, "a", "b", 60, "f", seed=0)), [1, 2, 3, 4])
        world = match.prepare_match(self.base, "a", "b", 60, "f", seed=7)
        self.assertEqual(seeds(world), [71, 72, 73, 74])
        self.assertIn('"--seed"\n    "7"', world)  # fase 18: the coin toss of the first kick-off
        self.assertEqual(world.count("noiseSeed"), 4)
        self.assertEqual(match.parser().parse_args(["--seed", "3"]).seed, 3)
        self.assertIsNone(match.parser().parse_args([]).seed)


def node(world, start):
    """Text of the top level node of `world` whose first line starts with `start`."""
    block = world[world.index("\n" + start) + 1:]
    return block[:block.index("\n}") + 2]


class CameraAndHallTest(unittest.TestCase):
    """--yellow-camera/--blue-camera and the hall (--light, --flicker, --audience)."""

    def setUp(self):
        with open(match.BASE_WORLD, encoding="utf-8") as f:
            self.base = f.read()

    def test_camera_script_on_one_team(self):
        world = match.prepare_match(self.base, "a", "b", 60, "f", cameras={"yellow": "icaro_base", "blue": None},
                                    robots={"yellow": {"mass": 1.4}})
        for robot in ("Y1", "Y2"):
            block = node(world, "DEF %s IcaroRobot" % robot)
            self.assertIn("  omniCamera TRUE", block)
            self.assertIn('  omniScript "icaro_base"', block)
            self.assertIn("  mass 1.4", block)  # the configuration stays
        for robot in ("B1", "B2"):
            self.assertNotIn("omni", node(world, "DEF %s IcaroRobot" % robot))
        # A configuration with the camera already on: one line per field.
        world = match.prepare_match(self.base, "a", "b", 60, "f", cameras={"blue": "polare"},
                                    robots={"blue": {"omniCamera": True}})
        block = node(world, "DEF B1 IcaroRobot")
        self.assertEqual((block.count("omniCamera"), block.count("omniScript")), (1, 1))

    def test_light_and_flicker(self):
        self.assertEqual(match.light_choices(), ["normale", "scarsa", "forte", "finestra"])
        world = match.set_hall(self.base, "scarsa", 0.1)
        self.assertEqual(node(world, "RCJHall"), 'RCJHall {\n  light "scarsa"\n  flicker 0.1\n}')
        world = match.set_hall(world, flicker=0.3)
        self.assertEqual(node(world, "RCJHall"), 'RCJHall {\n  flicker 0.3\n  light "scarsa"\n}')
        self.assertEqual(match.set_hall(self.base), self.base)  # nothing asked, nothing changed
        world = match.prepare_match(self.base, "a", "b", 60, "f", hall={"light": "finestra", "flicker": 0.05})
        self.assertIn('  light "finestra"\n  flicker 0.05', node(world, "RCJHall"))

    def test_hall_values_checked(self):
        for light, flicker in (("buio", None), (None, 1.5), (None, -0.1), (None, True), (None, "0.1")):
            with self.assertRaises(match.robot_configs.UserError, msg=(light, flicker)):
                match.set_hall(self.base, light, flicker)

    def test_audience(self):
        world = match.set_hall(self.base, audience=True)
        lines = world.split("\n")
        proto = lines.index(match.AUDIENCE_PROTO)
        self.assertEqual(lines[proto - 1], 'EXTERNPROTO "../protos/IcaroRobot.proto"')  # after the last one
        self.assertIn("RCJHall {\n}\nRCJAudience {\n}\nRCJInfraredField {", world)
        self.assertEqual(match.set_hall(world, audience=True), world)  # only once
        with self.assertRaises(ValueError):
            match.add_audience('EXTERNPROTO "x.proto"\nBackground {\n}\n')
        # The hall of the omni camera worlds has a comment and fields.
        with open(os.path.join(ROOT, "worlds", "test_omni_openmv.wbt"), encoding="utf-8") as f:
            world = match.set_hall(f.read(), "forte", audience=True)
        hall = node(world, "RCJHall")
        self.assertIn('  light "forte"', hall)
        self.assertIn("  mainsHz 60", hall)
        self.assertEqual(world.count("RCJAudience {"), 1)

    def test_unknown_camera_script_before_webots(self):
        root = tempfile.mkdtemp()
        try:
            os.makedirs(os.path.join(root, "controllers", "a"))
            compiled(root, "a")
            with self.assertRaises(RuntimeError) as e:
                match.play("a", "a", webots=os.path.join(root, "webots"), root=root, cameras={"blue": "nessuno"})
            self.assertIn("nessuno", str(e.exception))
            self.assertFalse(os.path.isdir(os.path.join(root, "logs")))  # nothing started
        finally:
            shutil.rmtree(root)


class TwoRobotsTest(unittest.TestCase):
    """Fase 16: each robot of a team with its own sketch, configuration and camera script."""

    def setUp(self):
        with open(match.BASE_WORLD, encoding="utf-8") as f:
            self.base = f.read()

    def test_per_robot(self):
        self.assertEqual(match.per_robot("a"), ("a", "a"))
        self.assertEqual(match.per_robot(None), (None, None))
        self.assertEqual(match.per_robot(["a", "b"]), ("a", "b"))
        with self.assertRaises(ValueError):
            match.per_robot(("a",))
        self.assertEqual(match.team_text(("a", "a")), "a")
        self.assertEqual(match.team_text(("a", "b")), "a / b")
        self.assertEqual(match.team_text(("icaro_base", None)), "icaro_base / -")
        self.assertIsNone(match.team_text(None))

    def test_world_per_robot(self):
        world = match.prepare_match(self.base, ("esempio_attaccante", "esempio_portiere"), "esempio_squadra", 60, "f",
                                    robots={"yellow": ({"mass": 1.2}, {})}, cameras={"yellow": ("icaro_base", None)})
        y1, y2 = node(world, "DEF Y1 IcaroRobot"), node(world, "DEF Y2 IcaroRobot")
        self.assertIn('controller "esempio_attaccante"', y1)
        self.assertIn('controller "esempio_portiere"', y2)
        self.assertIn("  mass 1.2", y1)
        self.assertNotIn("mass", y2)
        self.assertIn('  omniScript "icaro_base"', y1)
        self.assertNotIn("omni", y2)
        self.assertIn("  robotNumber 2", y2)  # robotNumber() tells the roles apart
        self.assertNotIn("robotNumber", y1)
        for robot in ("B1", "B2"):
            self.assertIn('controller "esempio_squadra"', node(world, "DEF %s IcaroRobot" % robot))

    def test_command_line(self):
        args = match.parser().parse_args(["--yellow2", "esempio_portiere", "--yellow2-robot", "tre_ruote",
                                          "--blue", "esempio_camera", "--blue-camera", "icaro_base",
                                          "--blue2-camera", "none"])
        sketches, names, cameras = match.robot_settings(vars(args))
        self.assertEqual(sketches, {"yellow": ("esempio_attaccante", "esempio_portiere"),
                                    "blue": ("esempio_camera", "esempio_camera")})
        self.assertEqual(names, {"yellow": ("standard", "tre_ruote"), "blue": ("standard", "standard")})
        self.assertEqual(cameras, {"yellow": (None, None), "blue": ("icaro_base", None)})
        # Nothing about robot 2: as robot 1.
        sketches, names, cameras = match.robot_settings(vars(match.parser().parse_args(
            ["--yellow-camera", "polare", "--yellow-robot", "tre_ruote"])))
        self.assertEqual(sketches["yellow"], ("esempio_attaccante", "esempio_attaccante"))
        self.assertEqual(names["yellow"], ("tre_ruote", "tre_ruote"))
        self.assertEqual(cameras["yellow"], ("polare", "polare"))

    def test_info_lists_both_robots(self):
        root = tempfile.mkdtemp()
        try:
            for sketch in ("esempio_attaccante", "esempio_portiere"):
                os.makedirs(os.path.join(root, "controllers", sketch))
                compiled(root, sketch)
            os.makedirs(os.path.join(root, "worlds"))
            # Python instead of Webots: it refuses the Webots options and the match stops at once.
            info = match.play(("esempio_attaccante", "esempio_portiere"), "esempio_attaccante", 60, fast=True,
                              robot_names={"yellow": ("standard", "tre_ruote")}, webots=sys.executable, root=root,
                              base_world=match.BASE_WORLD, stamp="1")
            with open(os.path.join(root, "logs", "match_1", "info.json"), encoding="utf-8") as f:
                saved = json.load(f)
            for data in (info, saved):
                self.assertEqual(data["state"], "stopped")
                yellow, blue = data["yellow"], data["blue"]
                self.assertEqual(yellow["sketch"], "esempio_attaccante / esempio_portiere")
                self.assertEqual(yellow["robot"], "standard / tre_ruote")
                self.assertEqual(yellow["robots"], [
                    {"sketch": "esempio_attaccante", "robot": "standard", "camera": None},
                    {"sketch": "esempio_portiere", "robot": "tre_ruote", "camera": None}])
                self.assertEqual(blue["sketch"], "esempio_attaccante")
                self.assertEqual([r["sketch"] for r in blue["robots"]], ["esempio_attaccante"] * 2)
        finally:
            shutil.rmtree(root)


class CommandTest(unittest.TestCase):
    def test_fast_is_headless(self):
        cmd = match.webots_command("/opt/webots", "w.wbt", fast=True)
        self.assertIn("--no-rendering", cmd)
        self.assertEqual(cmd[-1], "w.wbt")
        self.assertIn("--mode=realtime", match.webots_command("/opt/webots", "w.wbt", fast=False))

    def test_window_is_clean(self):
        """Fase 19: a window without blocking dialogs; field only: the 3D view in full screen."""
        cmd = match.webots_command("/opt/webots", "w.wbt", fast=False)
        self.assertIn("--batch", cmd)
        self.assertNotIn("--fullscreen", cmd)
        cmd = match.webots_command("/opt/webots", "w.wbt", fast=False, field_only=True)
        self.assertEqual(cmd[-1], "w.wbt")
        self.assertIn("--fullscreen", cmd)
        self.assertNotIn("--fullscreen", match.webots_command("/opt/webots", "w.wbt", fast=True, field_only=True))

    def test_stream_has_no_window(self):
        """Fase 27a: the 3D view inside the app; Webots streams it, minimized, in real time."""
        cmd = match.webots_command("/opt/webots", "w.wbt", fast=False, field_only=True, stream=True)
        for option in ("--batch", "--mode=realtime", "--minimize", "--stream=w3d", "--port=%d" % match.STREAM_PORT):
            self.assertIn(option, cmd)
        self.assertNotIn("--fullscreen", cmd)
        self.assertEqual(cmd[-1], "w.wbt")
        self.assertNotIn("--stream=w3d", match.webots_command("/opt/webots", "w.wbt", fast=False))
        self.assertNotIn("--stream=w3d", match.webots_command("/opt/webots", "w.wbt", fast=True))

    def test_stream_port(self):
        self.assertEqual(match.stream_port("INFO: Streaming server listening on port 1235."), 1235)
        self.assertIsNone(match.stream_port("ipc://1234/yellow 1"))
        self.assertTrue(match.parser().parse_args(["--stream"]).stream)


class ViewTest(unittest.TestCase):
    """Fase 22: the shot of the 3D view goes into the Viewpoint of the world."""

    def setUp(self):
        with open(match.BASE_WORLD, encoding="utf-8") as f:
            self.base = f.read()

    def viewpoint(self, world):
        start = world.index("\nViewpoint {\n") + 1
        lines = world[start:world.index("\n}\n", start)].split("\n")[1:]
        return dict(line.strip().split(" ", 1) for line in lines)

    def test_stand_is_the_world(self):
        self.assertEqual(match.set_view(self.base, "tribuna"), self.base)

    def test_from_above_and_following_the_ball(self):
        above = self.viewpoint(match.set_view(self.base, "alto"))
        self.assertEqual(above, {"position": "0 0 4.8", "orientation": "-0.57735 0.57735 0.57735 2.0944"})
        ball = self.viewpoint(match.set_view(self.base, "palla"))
        self.assertEqual(ball["follow"], '"ball"')
        self.assertEqual(ball["followType"], '"Tracking Shot"')
        self.assertIn('DEF BALL IRBall {', self.base)  # its name field is "ball" (IRBall.proto)
        # Everything else in the world stays as it was.
        world = match.set_view(self.base, "palla")
        self.assertEqual(world.replace(world[world.index("Viewpoint {"):world.index("Background {")], ""),
                         self.base.replace(self.base[self.base.index("Viewpoint {"):self.base.index("Background {")], ""))

    def test_orientations_look_where_they_should(self):
        # Rotation of the camera: Webots looks along its local +X with +Z up.
        def rotate(axis_angle, v):
            x, y, z, a = (float(n) for n in axis_angle.split())
            n = (x * x + y * y + z * z) ** 0.5
            k = (x / n, y / n, z / n)
            c, s = math.cos(a), math.sin(a)
            dot = sum(ki * vi for ki, vi in zip(k, v))
            cross = (k[1] * v[2] - k[2] * v[1], k[2] * v[0] - k[0] * v[2], k[0] * v[1] - k[1] * v[0])
            return [v[i] * c + cross[i] * s + k[i] * dot * (1 - c) for i in range(3)]

        above = match.VIEWS["alto"]["orientation"]
        for got, want in ((rotate(above, (1, 0, 0)), (0, 0, -1)),   # straight down
                          (rotate(above, (0, 0, 1)), (0, 1, 0)),    # +Y at the top of the picture
                          (rotate(above, (0, 1, 0)), (-1, 0, 0))):  # +X (blue goal) on the right
            for g, w in zip(got, want):
                self.assertAlmostEqual(g, w, places=3)
        ball = match.VIEWS["palla"]
        position = [float(n) for n in ball["position"].split()]
        ahead = rotate(ball["orientation"], (1, 0, 0))
        # From its start it looks at the ball on the centre spot (0, 0, 2 cm).
        t = -position[1] / ahead[1]
        self.assertAlmostEqual(position[0] + t * ahead[0], 0, places=2)
        self.assertAlmostEqual(position[2] + t * ahead[2], 0.02, places=2)

    def test_unknown_view_and_command_line(self):
        with self.assertRaises(ValueError):
            match.set_view(self.base, "panoramica")
        self.assertEqual(match.parser().parse_args([]).view, "tribuna")
        self.assertEqual(match.parser().parse_args(["--view", "palla"]).view, "palla")


class MacConnectFixTest(unittest.TestCase):
    """macOS 15.8, 26.7 and later: Webots starts with tools/macos/connect_fix.c in
    DYLD_INSERT_LIBRARIES, built once with the compiler of the Command Line Tools."""

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        self.source = os.path.join(self.root, match.MAC_CONNECT_FIX_SOURCE)
        os.makedirs(os.path.dirname(self.source))
        with open(self.source, "w", encoding="utf-8") as f:
            f.write("/* fix */\n")
        self.calls = []
        self.envs = []

    def fake_cc(self, code=0):
        def run(cmd, **kwargs):
            self.calls.append(cmd)
            self.envs.append(kwargs.get("env"))
            if code == 0:
                with open(cmd[cmd.index("-o") + 1], "w", encoding="utf-8") as f:
                    f.write("dylib")
            return mock.Mock(returncode=code)
        return run

    def test_built_once_then_reused(self):
        library = match.mac_connect_fix(self.root, self.fake_cc())
        self.assertEqual(library, os.path.join(self.root, match.MAC_CONNECT_FIX))
        self.assertTrue(os.path.isfile(library))
        cmd = self.calls[0]
        self.assertEqual(cmd[:2], ["cc", "-dynamiclib"])
        self.assertIn("arm64", cmd)  # universal, as Webots
        self.assertIn("x86_64", cmd)
        self.assertEqual(cmd[-1], self.source)
        self.assertEqual(match.mac_connect_fix(self.root, self.fake_cc()), library)
        self.assertEqual(len(self.calls), 1)
        later = os.path.getmtime(library) + 10
        os.utime(self.source, (later, later))  # source changed: built again
        match.mac_connect_fix(self.root, self.fake_cc())
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(os.listdir(os.path.dirname(library)), [os.path.basename(library)])

    def test_built_with_command_line_tools(self):
        # Xcode older than the Command Line Tools: "tapi error: unknown architecture".
        real_exists = os.path.exists
        clt_ld = os.path.join(match.MAC_CLT, "usr", "bin", "ld")
        with mock.patch.dict(os.environ, {}, clear=False), \
                mock.patch("os.path.exists", lambda p: p == clt_ld or real_exists(p)):
            os.environ.pop("DEVELOPER_DIR", None)
            match.mac_connect_fix(self.root, self.fake_cc())
        self.assertEqual(self.envs[0]["DEVELOPER_DIR"], match.MAC_CLT)

    def test_no_compiler(self):
        def missing(cmd, **kwargs):
            raise FileNotFoundError(cmd[0])
        with mock.patch("sys.stderr"):
            self.assertIsNone(match.mac_connect_fix(self.root, self.fake_cc(code=1)))
            self.assertIsNone(match.mac_connect_fix(self.root, missing))
        self.assertEqual(os.listdir(os.path.dirname(os.path.join(self.root, match.MAC_CONNECT_FIX))), [])

    def test_prefix_on_mac_only(self):
        prefix = match.mac_prefix("darwin", self.root, self.fake_cc())
        self.assertEqual(prefix, ["/usr/bin/env", "DYLD_INSERT_LIBRARIES=" + os.path.join(self.root, match.MAC_CONNECT_FIX)])
        self.assertEqual(match.mac_prefix("linux", self.root, self.fake_cc()), [])
        self.assertEqual(match.mac_prefix("win32", self.root, self.fake_cc()), [])
        os.remove(os.path.join(self.root, match.MAC_CONNECT_FIX))
        with mock.patch("sys.stderr"):
            self.assertEqual(match.mac_prefix("darwin", self.root, self.fake_cc(code=1)), [])

    def test_every_webots_command_has_it(self):
        with mock.patch.object(match, "mac_connect_fix", return_value="/x/fix.dylib"), \
                mock.patch.object(match, "headless_prefix", return_value=[]):  # a Mac has a display
            for fast in (True, False):
                cmd = match.webots_command("/Applications/Webots.app/Contents/MacOS/webots", "w.wbt", fast=fast,
                                           platform="darwin")
                self.assertEqual(cmd[:3], ["/usr/bin/env", "DYLD_INSERT_LIBRARIES=/x/fix.dylib",
                                           "/Applications/Webots.app/Contents/MacOS/webots"])
                self.assertEqual(cmd[-1], "w.wbt")
            self.assertEqual(match.webots_command("/opt/webots", "w.wbt", fast=False, platform="linux")[0],
                             "/opt/webots")

    def test_source_reads_so_error(self):
        with open(os.path.join(ROOT, match.MAC_CONNECT_FIX_SOURCE), encoding="utf-8") as f:
            text = f.read()
        for needed in ("EISCONN", "SO_ERROR", "getpeername", "__DATA,__interpose"):
            self.assertIn(needed, text)
        # Only in Webots: what Webots starts (otool is arm64e, the library is not) must not get it.
        self.assertIn("__attribute__((constructor))", text)
        self.assertIn('unsetenv("DYLD_INSERT_LIBRARIES")', text)

    def test_minimized_webots_gets_its_preferences(self):
        """On macOS a minimized Webots never loads the world unless its window is saved as
        maximized: every fast command prepares that (scripts/webots_prefs.py)."""
        calls = []
        with mock.patch.object(match.webots_prefs, "prepare",
                               lambda w, minimized=False: calls.append((w, minimized))), \
                mock.patch.object(match, "mac_prefix", return_value=[]):
            fast = match.webots_command("/W/webots", "w.wbt", fast=True)
            match.webots_command("/W/webots", "w.wbt", fast=False)
        self.assertIn("--minimize", fast)
        self.assertEqual(calls, [("/W/webots", True), ("/W/webots", False)])


class FindWebotsTest(unittest.TestCase):
    WIN_ALL = os.path.join(r"C:\Program Files", "Webots", "msys64", "ucrt64", "bin", "webots.exe")
    WIN_USER = os.path.join(r"C:\Users\team\AppData\Local", "Programs", "Webots", "msys64", "ucrt64", "bin",
                            "webots.exe")

    def find(self, env, existing):
        # Not on PATH: the result must not depend on the machine running the test.
        return match.find_webots(env=env, isfile=lambda p: p in existing, which=lambda name: None)

    def test_windows_install_folders(self):
        env = {"ProgramFiles": r"C:\Program Files", "LOCALAPPDATA": r"C:\Users\team\AppData\Local"}
        self.assertEqual(self.find(env, {self.WIN_ALL}), self.WIN_ALL)  # installed for all users
        self.assertEqual(self.find(env, {self.WIN_USER}), self.WIN_USER)  # only for the current user

    def test_webots_home_first(self):
        env = {"WEBOTS_HOME": r"D:\Webots", "ProgramFiles": r"C:\Program Files"}
        mine = os.path.join(r"D:\Webots", "msys64", "ucrt64", "bin", "webots.exe")
        self.assertEqual(self.find(env, {self.WIN_ALL, mine}), mine)

    def test_macos_and_linux_defaults(self):
        linux = os.path.join("/usr/local/webots", "webots")
        self.assertEqual(self.find({}, {linux}), linux)
        mac = os.path.join("/Applications/Webots.app", "Contents", "MacOS", "webots")
        self.assertEqual(self.find({}, {mac}), mac)
        self.assertIsNone(self.find({}, set()))

    def test_explicit_path_wins(self):
        self.assertEqual(match.find_webots("/opt/w/webots", env={}, isfile=lambda p: True), "/opt/w/webots")


class WorldPathTest(unittest.TestCase):
    def test_windows_path_has_no_backslash(self):
        # A backslash starts an escape in a Webots string: the referee would get a wrong path.
        self.assertEqual(match.world_path(r"C:\Users\team\icaro\logs\match_1.jsonl"),
                         "C:/Users/team/icaro/logs/match_1.jsonl")
        self.assertEqual(match.world_path("/home/team/logs/m.jsonl"), "/home/team/logs/m.jsonl")


class SummaryTest(unittest.TestCase):
    def test_score_and_events(self):
        events = [{"t": 0.0, "half": 1, "event": "match_start"},
                  {"t": 12.5, "half": 1, "event": "goal", "team": "yellow", "score": {"yellow": 1, "blue": 0}},
                  {"t": 40.0, "half": 2, "event": "match_end", "score": {"yellow": 1, "blue": 0}}]
        with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False) as f:
            f.write("".join(json.dumps(e) + "\n" for e in events))
        try:
            lines, score, sim_end = match.summary(f.name)
        finally:
            os.remove(f.name)
        self.assertEqual(score, {"yellow": 1, "blue": 0})
        self.assertEqual(sim_end, 40.0)
        self.assertEqual(len(lines), 1)
        self.assertIn("goal", lines[0])


class EventsTest(unittest.TestCase):
    def test_half_written_line_is_skipped(self):
        with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False, encoding="utf-8") as f:
            f.write('{"t": 1, "event": "kickoff"}\n{"t": 2, "ev')
        try:
            self.assertEqual(match.read_events(f.name), [{"t": 1, "event": "kickoff"}])
        finally:
            os.remove(f.name)
        self.assertEqual(match.read_events(f.name), [])


class FolderTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.root, "logs"))

    def tearDown(self):
        shutil.rmtree(self.root)

    def test_drills_do_not_hide_the_matches(self):
        for n in range(6):
            folder = os.path.join(self.root, "logs", "match_20260101_00000%d" % n)
            os.makedirs(folder)
            match.write_info(folder, dict({"stamp": str(n), "yellow": {"sketch": "a"}, "blue": {"sketch": "b"}},
                                         **({"drill": {"nome": "x"}} if n > 0 else {})))
        found = match.list_matches(self.root, limit=2)
        self.assertEqual([(m["stamp"], "drill" in m) for m in found], [("5", True), ("4", True), ("0", False)])

    def test_list_matches_newest_first(self):
        for stamp in ("20260101_100000", "20260102_100000"):
            folder = match.match_folder(stamp, self.root)
            os.makedirs(folder)
            match.write_info(folder, {"stamp": stamp, "score": {"yellow": 1, "blue": 0},
                                      "yellow": {"sketch": "a"}, "blue": {"sketch": "b"}})
            open(os.path.join(folder, "events.jsonl"), "w", encoding="utf-8").close()
        os.makedirs(match.match_folder("20260103_100000", self.root))  # no info.json: not a match
        found = match.list_matches(self.root)
        self.assertEqual([m["id"] for m in found], ["match_20260102_100000", "match_20260101_100000"])
        self.assertEqual(found[0]["files"], ["events.jsonl"])

    def test_gather_telemetry(self):
        old = os.path.join(self.root, "logs", "telemetry_old.csv")
        open(old, "w", encoding="utf-8").close()
        os.utime(old, (1, 1))
        since = time.time()
        open(os.path.join(self.root, "logs", "telemetry_yellow_1.csv"), "w", encoding="utf-8").close()
        folder = match.match_folder("1", self.root)
        os.makedirs(folder)
        self.assertEqual(match.gather_telemetry(folder, since, self.root), ["telemetry_yellow_1.csv"])
        self.assertTrue(os.path.isfile(os.path.join(folder, "telemetry_yellow_1.csv")))
        self.assertTrue(os.path.isfile(old))

    def test_temporary_world(self):
        os.makedirs(os.path.join(self.root, "worlds"))
        path = match.temporary_world("text", "match", self.root)
        self.assertEqual(os.path.dirname(path), os.path.join(self.root, "worlds"))
        self.assertTrue(os.path.basename(path).startswith(".match_"))
        # Matches at the same time in one process (a series) get one world each.
        self.assertNotEqual(match.temporary_world("other", "match", self.root), path)

    def test_reserve_stamp(self):
        """Fase 17: matches started in the same second get a folder each."""
        import datetime
        now = datetime.datetime(2026, 12, 6, 10, 15, 0)
        stamps = [match.reserve_stamp(self.root, now) for _ in range(3)]
        self.assertEqual(stamps, ["20261206_101500", "20261206_101500_2", "20261206_101500_3"])
        for stamp in stamps:
            self.assertTrue(os.path.isdir(match.match_folder(stamp, self.root)))
        self.assertEqual(match.reserve_stamp(self.root, now, prefix="series_"), "20261206_101500")


class RefereeCommandTest(unittest.TestCase):
    """Fase 18: the human referee's commands in control.json."""

    def setUp(self):
        self.folder = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.folder)

    def read(self):
        with open(os.path.join(self.folder, "control.json"), encoding="utf-8") as f:
            return json.load(f)["commands"]

    def test_commands_add_up(self):
        self.assertEqual(match.referee_command(self.folder, "pause"), {"id": 1, "do": "pause"})
        self.assertEqual(match.referee_command(self.folder, "damaged", "B2"), {"id": 2, "do": "damaged", "robot": "B2"})
        match.referee_command(self.folder, "resume", "B2")  # a robot only for "damaged"
        self.assertEqual(self.read(), [{"id": 1, "do": "pause"}, {"id": 2, "do": "damaged", "robot": "B2"},
                                       {"id": 3, "do": "resume"}])
        self.assertFalse(os.path.exists(os.path.join(self.folder, "control.json.tmp")))

    def test_bad_commands(self):
        self.assertRaises(ValueError, match.referee_command, self.folder, "kick")
        self.assertRaises(ValueError, match.referee_command, self.folder, "damaged", "X9")
        self.assertRaises(ValueError, match.referee_command, self.folder, "damaged")
        self.assertFalse(os.path.exists(os.path.join(self.folder, "control.json")))

    def test_read_live(self):
        """Fase 19: the app reads live.json of the match folder; None if missing or broken."""
        self.assertIsNone(match.read_live(self.folder))
        path = os.path.join(self.folder, "live.json")
        with open(path, "w", encoding="utf-8") as f:
            f.write('{"t": 1.5, "ball": [0, 0]')
        self.assertIsNone(match.read_live(self.folder))
        with open(path, "w", encoding="utf-8") as f:
            f.write('{"t": 1.5, "ball": [0, 0]}')
        self.assertEqual(match.read_live(self.folder), {"t": 1.5, "ball": [0, 0]})

    def test_broken_file_starts_again(self):
        with open(os.path.join(self.folder, "control.json"), "w", encoding="utf-8") as f:
            f.write("{not json")
        self.assertEqual(match.referee_command(self.folder, "neutral_kickoff")["id"], 1)

    def test_write_while_read(self):
        """On Windows the file cannot be replaced while the referee has it open: try again."""
        real, failures = os.replace, []

        def replace(src, dst):
            if len(failures) < 2:
                failures.append(dst)
                raise PermissionError(13, "in use", dst)
            real(src, dst)

        os.replace = replace
        try:
            match.write_json(os.path.join(self.folder, "x.json"), {"a": 1})
        finally:
            os.replace = real
        self.assertEqual(len(failures), 2)
        with open(os.path.join(self.folder, "x.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f), {"a": 1})


class SpeedTest(unittest.TestCase):
    def test_factor_and_warning(self):
        self.assertIn("2.00x real time", match.speed_text(120, 60))
        self.assertNotIn("slower", match.speed_text(120, 60))
        self.assertIn("slower than real time", match.speed_text(120, 150))
        self.assertIn("unknown", match.speed_text(120, 0))


if __name__ == "__main__":
    unittest.main()
