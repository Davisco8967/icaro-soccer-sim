"""Unit tests for controllers/referee/rcj_rules.py: one or more per rule (docs/SPEC.md §6,
ROADMAP fasi 7 e 18). No Webots needed."""

import math
import os
import random
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "controllers", "referee"))

import rcj_rules as rules  # noqa: E402
from rcj_rules import Ball, Match, Robot  # noqa: E402

R = 0.1085
FLAT = R * math.cos(math.radians(15))  # the 12-sided body faces the walls with a flat side


def new_match(**cfg):
    robots = [Robot("Y1", "yellow"), Robot("Y2", "yellow"), Robot("B1", "blue"), Robot("B2", "blue")]
    return Match(robots, **cfg)


def started(**cfg):
    """A match in play at t = 2 s, robots at the kick-off positions."""
    m = new_match(**cfg)
    apply(m, m.step(0.0, Ball())[1])
    m.step(1.5, Ball())
    assert m.phase == "play"
    return m


def apply(match, actions):
    """What the supervisor does with the robot actions."""
    for a in actions:
        if a["do"] == "place_robot":
            r = match.robots[a["robot"]]
            r.x, r.y, r.yaw = a["x"], a["y"], a["yaw"]


def park(match, *names):
    """Puts the other robots far from everything (in the middle of the own half, apart)."""
    spots = {"Y1": (-0.3, 0.6), "Y2": (-0.3, -0.6), "B1": (0.3, 0.6), "B2": (0.3, -0.6)}
    for name, r in match.robots.items():
        if name not in names:
            r.x, r.y = spots[name]


def events(result, kind):
    return [e for e in result[0] if e["event"] == kind]


class GeometryTest(unittest.TestCase):
    def test_area(self):
        self.assertLess(rules.area_sdf(0.95, 0.0, 1), 0)
        self.assertGreater(rules.area_sdf(0.80, 0.0, 1), 0)
        self.assertGreater(rules.area_sdf(-0.95, 0.0, 1), 0)
        self.assertLess(rules.area_sdf(-0.95, 0.0, -1), 0)
        self.assertGreater(rules.area_sdf(0.84, 0.39, 1), 0)  # rounded corner

    def test_robot_in_area(self):
        r = Robot("Y1", "yellow", x=-0.95, y=0.0, radius=R)
        self.assertTrue(r.fully_in_area(-1))
        r.x = -0.85  # front corners outside the line
        self.assertFalse(r.fully_in_area(-1))
        self.assertTrue(r.partly_in_area(-1))
        r.x = -0.6
        self.assertFalse(r.partly_in_area(-1))

    def test_wall(self):
        r = Robot("Y1", "yellow", x=0.0, y=rules.HY - FLAT + 0.002, radius=R)
        self.assertTrue(r.touches_wall())
        r.y = 0.5
        self.assertFalse(r.touches_wall())

    def test_shortcuts_give_the_same_answers(self):
        """Robot answers far robots without its corners and keeps the corners while the pose
        does not change (fase 23): the answers must be those of every corner, every time."""
        def corners(r):
            return [(r.x + r.radius * math.cos(r.yaw + math.radians(15 + 30 * k)),
                     r.y + r.radius * math.sin(r.yaw + math.radians(15 + 30 * k))) for k in range(12)]

        rng = random.Random(23)
        r = Robot("Y1", "yellow", radius=R)
        for _ in range(20000):
            # Most poses near an area or a wall, where the shortcuts could go wrong.
            r.x = rng.choice([rng.uniform(-1.3, 1.3), rng.choice([-1, 1]) * rng.uniform(0.6, 1.2)])
            r.y = rng.choice([rng.uniform(-1.0, 1.0), rng.choice([-1, 1]) * rng.uniform(0.6, 1.0)])
            r.yaw = rng.uniform(-math.pi, math.pi)
            c = corners(r)
            self.assertEqual(list(r.corners()), c)
            self.assertEqual(r.touches_wall(),
                             any(abs(x) > rules.HX - 0.001 or abs(y) > rules.HY - 0.001 for x, y in c))
            for side in (-1, 1):
                self.assertEqual(r.fully_in_area(side), all(rules.area_sdf(x, y, side) <= 0 for x, y in c))
                self.assertEqual(r.partly_in_area(side),
                                 any(rules.area_sdf(x, y, side) < 0 for x, y in c)
                                 or rules.area_sdf(r.x, r.y, side) < r.radius * math.cos(math.radians(15)))

    def test_area_sdf_beyond_a_back_corner(self):
        # Behind the goal line, beside the area: the distance to its square corner.
        self.assertAlmostEqual(rules.area_sdf(1.165, 0.49, 1), math.hypot(0.09, 0.09))
        self.assertFalse(Robot("Y1", "yellow", 1.165, 0.49).partly_in_area(1))

    def test_area_sdf_is_a_distance(self):
        """The shortcuts need |area_sdf(p) - area_sdf(q)| <= |p - q|."""
        rng = random.Random(7)
        for _ in range(20000):
            x, y = rng.uniform(-1.3, 1.3), rng.uniform(-1.0, 1.0)
            a = rng.uniform(-math.pi, math.pi)
            d = rng.uniform(0, 0.15)
            for side in (-1, 1):
                diff = abs(rules.area_sdf(x, y, side) - rules.area_sdf(x + d * math.cos(a), y + d * math.sin(a), side))
                self.assertLessEqual(diff, d + 1e-12)


class RefereeSpeedTest(unittest.TestCase):
    def test_poses_are_tracked(self):
        # The referee reads robots and ball every step from tracked poses (fase 23): getPose or
        # getPosition without tracking is a request to Webots, and the whole match waits for it.
        with open(os.path.join(ROOT, "controllers", "referee", "referee.py"), encoding="utf-8") as f:
            code = f.read()
        self.assertIn("node.enablePoseTracking(self.step_ms)", code)
        self.assertIn("list(self.nodes.values()) + [self.ball]", code)
        every_step = code[code.index("def update_positions"):code.index("def _view_following")]
        self.assertNotIn("getPosition", every_step)


class KickoffTest(unittest.TestCase):
    def test_first_kickoff_and_start(self):
        m = new_match()
        ev, ac = m.step(0.0, Ball(0.3, 0.2))
        self.assertEqual([e["event"] for e in ev], ["match_start", "kickoff"])
        self.assertIn({"do": "signal", "value": "stop"}, ac)
        self.assertIn({"do": "place_ball", "x": 0.0, "y": 0.0}, ac)
        apply(m, ac)
        for r in m.robots.values():
            side = m.defended_side(r.team)
            self.assertLess(side * -r.x, 0, "%s not in its own half" % r.name)  # own half
            self.assertAlmostEqual(r.yaw, 0.0 if side < 0 else math.pi)        # faces the opponent goal
            if r.team == "blue":  # not kicking off: outside the centre circle
                self.assertGreater(math.hypot(r.x, r.y) - R, rules.CIRCLE_R)
        self.assertEqual(m.step(0.5, Ball())[1], [])                 # still waiting
        self.assertEqual(m.step(1.0, Ball())[1], [{"do": "signal", "value": "start"}])

    def test_neutral_kickoff_everybody_outside(self):
        m = new_match()
        for team in rules.TEAMS:
            for x, y, _ in m.kickoff_positions(team, True, neutral=True):
                self.assertGreater(math.hypot(x, y) - R, rules.CIRCLE_R)


class GoalTest(unittest.TestCase):
    def test_goal_in_blue_goal_scores_for_yellow_first_half(self):
        m = started()
        park(m, "Y1")
        m.robots["Y1"].x, m.robots["Y1"].y = 0.5, 0.0
        m.step(4.0, Ball(0.5 + R + 0.01, 0.0))  # Y1 touches the ball
        res = m.step(5.0, Ball(rules.GOAL_BACK - rules.BALL_R, 0.1))
        goal = events(res, "goal")
        self.assertEqual(len(goal), 1)
        self.assertEqual(goal[0]["team"], "yellow")
        self.assertEqual(goal[0]["last_touch"], "Y1")
        self.assertEqual(m.score, {"yellow": 1, "blue": 0})
        kick = events(res, "kickoff")
        self.assertEqual(kick[0]["team"], "blue")  # the team that conceded kicks off

    def test_ball_beside_the_goal_is_no_goal(self):
        m = started()
        self.assertEqual(events(m.step(5.0, Ball(rules.GOAL_BACK - rules.BALL_R, 0.35)), "goal"), [])

    def test_ball_in_mouth_not_touching_back_is_no_goal(self):
        m = started()
        self.assertEqual(events(m.step(5.0, Ball(rules.GOAL_MOUTH + 0.01, 0.0)), "goal"), [])


class OutOfBoundsTest(unittest.TestCase):
    def test_wall(self):
        m = started()
        park(m, "Y1")
        m.robots["Y1"].x, m.robots["Y1"].y = 0.0, rules.HY - FLAT + 0.002
        res = m.step(5.0, Ball(0.5, 0.0))
        oob = events(res, "out_of_bounds")
        self.assertEqual(len(oob), 1)
        self.assertEqual((oob[0]["robot"], oob[0]["reason"]), ("Y1", "wall"))
        self.assertIn({"do": "remove_robot", "robot": "Y1"}, res[1])
        self.assertNotIn("Y1", [r.name for r in m.on_field()])

    def test_fully_in_penalty_area(self):
        m = started()
        park(m, "B1")
        m.robots["B1"].x, m.robots["B1"].y = 0.95, 0.0
        oob = events(m.step(5.0, Ball(0.0, 0.0)), "out_of_bounds")
        self.assertEqual((oob[0]["robot"], oob[0]["reason"]), ("B1", "penalty_area"))
        # First half: blue defends +X, so this is its own area; the log says where.
        self.assertEqual((oob[0]["area"], oob[0]["x"], oob[0]["y"]), ("own", 0.95, 0.0))

    def test_pushed_out_by_opponent_is_waived(self):
        m = started()
        park(m, "B1", "Y1")
        m.robots["B1"].x, m.robots["B1"].y = 0.95, 0.0                 # fully in the area...
        m.robots["Y1"].x, m.robots["Y1"].y = 0.95 - 2 * R - 0.005, 0.0  # ...pushed by Y1
        res = m.step(5.0, Ball(0.0, 0.0))
        self.assertEqual(events(res, "out_of_bounds"), [])
        pushed = events(res, "pushed_out")
        self.assertEqual((pushed[0]["robot"], pushed[0]["by"]), ("B1", "Y1"))
        self.assertIn("B1", [r.name for r in m.on_field()])
        self.assertLess(m.robots["B1"].x, 0.95)  # nudged towards the centre

    def test_partly_in_area_is_fine(self):
        m = started()
        park(m, "B1")
        m.robots["B1"].x = 0.85
        m.robots["B1"].y = 0.0
        self.assertEqual(events(m.step(5.0, Ball(0.0, 0.0)), "out_of_bounds"), [])

    def out(self, m, name="Y1", t=5.0, ball=None):
        """`name` touches a wall at t."""
        m.robots[name].x, m.robots[name].y = 0.0, rules.HY - FLAT + 0.002
        res = m.step(t, ball or Ball(0.6, 0.35))
        self.assertIn(name, [e["robot"] for e in events(res, "out_of_bounds")])

    def test_back_in_a_corner_at_the_first_interruption_after_the_minute(self):
        m = started(damage_still=False, lack_of_progress=False)
        park(m, "Y1")
        self.out(m)
        for t in (64.9, 65.0, 90.0):  # the minute is over, but nothing interrupts the game
            self.assertEqual(events(m.step(t, Ball(0.6, 0.35)), "robot_return"), [], t)
        res = m.step(91.0, Ball(0.0, rules.HY + 0.2))  # ball out of the field
        self.assertEqual([e["robot"] for e in events(res, "robot_return")], ["Y1"])
        place = [a for a in res[1] if a["do"] == "place_robot"][0]
        robot = m.robots["Y1"]
        self.assertEqual((robot.x, robot.y, robot.yaw), (place["x"], place["y"], place["yaw"]))
        # A corner of its own half (yellow defends -X), off the white lines and the area.
        self.assertLess(robot.x, -0.85)
        self.assertGreater(abs(robot.y), 0.55)
        for x, y in robot.corners():
            self.assertLess(abs(x), rules.GOAL_MOUTH)     # inner edges of the boundary line
            self.assertLess(abs(y), 0.77)
        self.assertFalse(robot.partly_in_area(-1))
        # Facing its own goal: straight ahead there is the middle of the mouth.
        goal = math.atan2(-robot.y, -rules.GOAL_MOUTH - robot.x)
        self.assertAlmostEqual(robot.yaw, goal)

    def test_an_interruption_within_the_minute_does_not_bring_it_back(self):
        m = started(damage_still=False)
        park(m, "Y1")
        self.out(m)
        self.assertEqual(events(m.step(50.0, Ball(0.0, rules.HY + 0.2)), "robot_return"), [])
        self.assertIn("Y1", m.penalties)

    def test_two_robots_back_together_take_a_corner_each(self):
        m = started(damage_still=False, lack_of_progress=False)
        park(m, "Y1", "Y2")
        self.out(m, "Y1")
        self.out(m, "Y2", 6.0)
        res = m.step(80.0, Ball(0.0, rules.HY + 0.2))
        self.assertEqual(len(events(res, "robot_return")), 2)
        a, b = m.robots["Y1"], m.robots["Y2"]
        self.assertAlmostEqual(a.x, b.x)
        self.assertAlmostEqual(a.y, -b.y)

    def test_corners_taken_by_opponents(self):
        m = started(damage_still=False, lack_of_progress=False)
        park(m, "Y1")
        self.out(m)
        m.robots["B1"].x, m.robots["B1"].y = -0.93, 0.62
        m.robots["B2"].x, m.robots["B2"].y = -0.93, -0.62
        m.step(80.0, Ball(0.0, rules.HY + 0.2))
        for name in ("B1", "B2"):
            self.assertGreater(m.robots["Y1"].distance(m.robots[name].x, m.robots[name].y), 2 * R)
        self.assertLess(m.robots["Y1"].x, 0)

    def test_back_when_the_referee_resumes_the_game(self):
        m = started(damage_still=False, lack_of_progress=False)
        park(m, "Y1")
        self.out(m)
        m.step(70.0, Ball(0.6, 0.35))
        m.pause(71.0)
        m.resume(75.0)
        self.assertEqual(len(events(m.step(75.1, Ball(0.6, 0.35)), "robot_return")), 1)

    def test_everybody_out_is_a_neutral_kickoff(self):
        m = started()
        park(m)
        for k, name in enumerate(("Y1", "Y2", "B1", "B2")):
            r = m.robots[name]
            r.x, r.y = 0.35 * k - 0.5, rules.HY - FLAT + 0.002
        res = m.step(5.0, Ball(0.0, 0.0))
        self.assertEqual(len(events(res, "out_of_bounds")), 4)
        self.assertIsNone(events(res, "kickoff")[0]["team"])
        self.assertEqual(m.phase, "kickoff")
        self.assertEqual(m.penalties, {})  # a kick-off: everybody back at once
        apply(m, res[1])
        for r in m.robots.values():
            self.assertGreater(r.distance(0.0, 0.0), rules.CIRCLE_R)
        # Three out: play goes on.
        m = started()
        park(m)
        for k, name in enumerate(("Y1", "Y2", "B1")):
            m.robots[name].x, m.robots[name].y = 0.35 * k - 0.5, rules.HY - FLAT + 0.002
        self.assertEqual(events(m.step(5.0, Ball(0.0, 0.0)), "kickoff"), [])

    def test_back_early_at_kickoff(self):
        m = started()
        park(m, "Y1")
        m.robots["Y1"].x, m.robots["Y1"].y = 0.0, rules.HY - FLAT + 0.002
        m.step(5.0, Ball(0.5, 0.0))
        res = m.step(6.0, Ball(rules.GOAL_BACK - rules.BALL_R, 0.0))  # goal: kick-off
        self.assertEqual(events(res, "robots_return")[0]["robots"], ["Y1"])
        self.assertEqual(m.penalties, {})


class MultipleDefenseTest(unittest.TestCase):
    def test_furthest_from_ball_moves(self):
        m = started()
        park(m, "Y1", "Y2")
        m.robots["Y1"].x, m.robots["Y1"].y = -0.85, 0.2
        m.robots["Y2"].x, m.robots["Y2"].y = -0.85, -0.25
        res = m.step(5.0, Ball(-0.6, 0.3))
        md = events(res, "multiple_defense")
        self.assertEqual(len(md), 1)
        self.assertEqual(md[0]["robot"], "Y2")
        self.assertFalse(m.robots["Y2"].partly_in_area(-1))

    def test_one_robot_in_area_is_fine(self):
        m = started()
        park(m, "Y1")
        m.robots["Y1"].x, m.robots["Y1"].y = -0.85, 0.0
        self.assertEqual(events(m.step(5.0, Ball(0.0, 0.0)), "multiple_defense"), [])


class PushingTest(unittest.TestCase):
    def setUp(self):
        self.m = started()
        park(self.m, "Y1", "B1")
        self.m.robots["Y1"].x, self.m.robots["Y1"].y = -0.86, 0.0   # defender, over its pushing line
        self.m.robots["B1"].x, self.m.robots["B1"].y = -0.86 + 2 * R + 0.005, 0.0  # attacker touching
        reach = R + rules.BALL_R                                       # ball touching the defender
        self.ball = Ball(-0.86 + reach * math.cos(math.radians(60)), reach * math.sin(math.radians(60)))

    def test_ball_to_furthest_spot(self):
        res = self.m.step(5.0, self.ball)
        p = events(res, "pushing")
        self.assertEqual(p[0]["robots"], ["B1", "Y1"])
        self.assertIn({"do": "place_ball", "x": 0.645, "y": -0.40}, res[1])

    def test_pushing_before_multiple_defense(self):
        self.m.robots["Y2"].x, self.m.robots["Y2"].y = -0.86, -0.35  # second defender in the area
        names = [e["event"] for e in self.m.step(5.0, self.ball)[0]]
        self.assertLess(names.index("pushing"), names.index("multiple_defense"))

    def test_contact_without_the_ball_is_called_once(self):
        away = Ball(0.5, 0.5)
        self.assertEqual(len(events(self.m.step(5.0, away), "pushing")), 1)
        for k in range(1, 30):  # still in contact: the ball has already been moved
            self.assertEqual(events(self.m.step(5.0 + 0.1 * k, away), "pushing"), [])
        # The ball between them again: a new pushing.
        self.assertEqual(len(events(self.m.step(8.0, self.ball), "pushing")), 1)
        # Apart for more than pushing_again, then in contact again: another one.
        x = self.m.robots["B1"].x
        self.m.robots["B1"].x = x + 0.1
        self.m.step(8.1, away)
        self.m.robots["B1"].x = x
        self.assertEqual(len(events(self.m.step(9.6, away), "pushing")), 1)

    def test_only_a_defender_on_the_line(self):
        def place(name, x):
            self.m.robots[name].x = x
        # Reaching into the area but not the line, 5 cm inside its edge: no pushing.
        place("Y1", -0.825 - 0.04 + R)
        place("B1", -0.825 - 0.04 + 3 * R + 0.005)
        self.assertTrue(self.m.robots["Y1"].partly_in_area(-1))
        self.assertEqual(events(self.m.step(5.0, Ball(0.5, 0.5)), "pushing"), [])
        place("Y1", -0.825 - 0.06 + FLAT)
        place("B1", -0.825 - 0.06 + FLAT + 2 * R + 0.005)
        self.assertEqual(len(events(self.m.step(5.1, Ball(0.5, 0.5)), "pushing")), 1)
        # In the other area the robots swap roles: yellow on the line attacks, blue defends outside.
        m = started()
        park(m, "Y1", "B1")
        m.robots["Y1"].x, m.robots["Y1"].y = 0.86, 0.0
        m.robots["B1"].x, m.robots["B1"].y = 0.86 - 2 * R - 0.005, 0.0
        self.assertEqual(events(m.step(5.0, Ball(-0.5, 0.5)), "pushing"), [])

    def test_robot_ball_robot(self):
        gap = 2 * (R + rules.BALL_R) + 0.005  # apart, the ball between them
        self.m.robots["B1"].x = -0.86 + gap
        res = self.m.step(5.0, Ball(-0.86 + gap / 2, 0.0))
        self.assertEqual(events(res, "pushing")[0]["robots"], ["B1", "Y1"])

    def test_line_as_drawn(self):
        # 5 cm inside the outer edge of the area line, following its shape (field drawing 2027).
        sdf = rules.area_sdf
        for x, y in ((0.875, 0.0), (1.0, 0.35), (0.975 - 0.10 * math.cos(0.8), 0.25 + 0.10 * math.sin(0.8))):
            self.assertAlmostEqual(sdf(x, y, 1, rules.PUSH_LINE), 0.0)
            self.assertAlmostEqual(sdf(x, y, 1), -0.05)


class LackOfProgressTest(unittest.TestCase):
    def test_ball_still_moves_to_nearest_free_spot(self):
        m = started(lop_time=10.0)
        park(m)
        ball = Ball(0.5, 0.45)
        for k in range(100):
            res = m.step(2.0 + 0.1 * k, ball)
            self.assertEqual(events(res, "lack_of_progress"), [])
        res = m.step(12.1, ball)
        lop = events(res, "lack_of_progress")
        self.assertEqual(tuple(lop[0]["spot"]), (0.645, 0.40))
        # Again, with the ball on that spot: a different spot.
        on_spot = Ball(0.645, 0.40)
        m.step(12.2, on_spot)
        res = m.step(22.3, on_spot)
        self.assertNotEqual(tuple(events(res, "lack_of_progress")[0]["spot"]), (0.645, 0.40))

    def test_robots_out_come_back_before_the_ball_is_moved(self):
        m = started(penalty_time=5.0, damage_still=False)
        park(m)
        ball = Ball(0.5, 0.45)
        m.robots["Y1"].x, m.robots["Y1"].y = 0.0, rules.HY - FLAT + 0.002
        m.step(3.0, ball)
        res = m.step(13.1, ball)
        self.assertEqual(events(res, "lack_of_progress")[0]["returned"], ["Y1"])
        self.assertEqual(events(res, "robot_return")[0]["robot"], "Y1")
        self.assertFalse(any(a["do"] == "place_ball" for a in res[1]))
        # Not enough: another lop_time, and the ball is moved.
        self.assertEqual(events(m.step(23.0, ball), "lack_of_progress"), [])
        res = m.step(23.2, ball)
        self.assertEqual(tuple(events(res, "lack_of_progress")[0]["spot"]), (0.645, 0.40))
        self.assertTrue(any(a["do"] == "place_ball" for a in res[1]))

    def test_moving_ball_is_progress(self):
        m = started(lop_time=10.0)
        park(m)
        for k in range(200):
            x = 0.3 * math.sin(k / 10.0)
            self.assertEqual(events(m.step(2.0 + 0.1 * k, Ball(x, 0.0)), "lack_of_progress"), [])


class HalfTimeTest(unittest.TestCase):
    def test_sides_swap_and_robots_restart(self):
        m = started(half_length=30.0)
        self.assertEqual(m.defended_side("yellow"), -1)
        res = m.step(30.0, Ball())
        self.assertEqual(events(res, "half_time")[0]["score"], {"yellow": 0, "blue": 0})
        self.assertEqual(res[1][0], {"do": "restart_controllers"})
        self.assertEqual(m.defended_side("yellow"), 1)
        self.assertEqual(events(res, "kickoff")[0]["team"], "blue")  # the other team kicks off
        apply(m, res[1])
        self.assertGreater(m.robots["Y1"].x, 0)  # yellow now in the +X half

    def test_end_and_score_cap(self):
        m = started(half_length=30.0)
        m.step(30.0, Ball())
        m.step(31.5, Ball())
        m.score = {"yellow": 14, "blue": 2}
        res = m.step(60.0, Ball())
        self.assertEqual(events(res, "match_end")[0]["score"], {"yellow": 12, "blue": 2})
        self.assertIn({"do": "end"}, res[1])
        self.assertEqual(m.step(61.0, Ball()), ([], []))


class BallOutTest(unittest.TestCase):
    def test_ball_over_the_wall_damages_last_robot(self):
        m = started()
        park(m, "B2")
        m.robots["B2"].x, m.robots["B2"].y = 0.5, 0.5
        m.step(5.0, Ball(0.5 + R + 0.01, 0.5))        # B2 touches the ball
        res = m.step(5.1, Ball(0.8, rules.HY + 0.1))   # ball out of the field
        out = events(res, "ball_out")
        self.assertEqual(out[0]["robot"], "B2")
        self.assertEqual(events(res, "damaged")[0]["robot"], "B2")
        self.assertTrue(any(a["do"] == "place_ball" for a in res[1]))


class ParkedRobotTest(unittest.TestCase):
    def test_drifted(self):
        self.assertFalse(rules.drifted(0.5, 1.31, 0.0, 0.5, 1.31, 0.0))
        self.assertFalse(rules.drifted(0.505, 1.315, 0.1, 0.5, 1.31, 0.0))
        self.assertTrue(rules.drifted(0.52, 1.31, 0.0, 0.5, 1.31, 0.0))   # moved 2 cm
        self.assertTrue(rules.drifted(0.5, 1.31, 0.3, 0.5, 1.31, 0.0))    # turned 17 degrees
        self.assertFalse(rules.drifted(0.5, 1.31, 2 * math.pi - 0.05, 0.5, 1.31, 0.0))  # angles wrap


class DescribeTest(unittest.TestCase):
    def test_overlay_texts(self):
        # In Italian as the app (fase 22): the 3D view and live.json show these.
        self.assertEqual(rules.describe({"event": "goal", "team": "yellow"}), "GOL DEI GIALLI")
        self.assertEqual(rules.describe({"event": "out_of_bounds", "robot": "B1", "reason": "penalty_area"}),
                         "FUORI B1 (area di rigore)")
        self.assertEqual(rules.describe({"event": "out_of_bounds", "robot": "B1", "reason": "wall"}), "FUORI B1 (muro)")
        self.assertEqual(rules.describe({"event": "kickoff", "team": None}), "CALCIO D'INIZIO NEUTRO")
        self.assertEqual(rules.describe({"event": "kickoff", "team": "blue"}), "CALCIO D'INIZIO BLU")
        self.assertEqual(rules.describe({"event": "pushing", "robots": ["B1", "Y1"]}), "SPINTA B1 / Y1")
        self.assertIsNone(rules.describe({"event": "play"}))
        self.assertEqual(rules.describe({"event": "damaged", "robot": "Y2", "reason": "flipped"}),
                         "Y2 DANNEGGIATO (ribaltato)")
        self.assertEqual(rules.describe({"event": "damaged", "robot": "Y2"}), "Y2 DANNEGGIATO")
        self.assertEqual(rules.describe({"event": "damaged", "robot": "Y2", "reason": "nuovo_motivo"}),
                         "Y2 DANNEGGIATO (nuovo_motivo)")
        self.assertEqual(rules.describe({"event": "team_damaged", "team": "blue", "every": 30}),
                         "BLU TUTTI DANNEGGIATI: 1 GOL OGNI 30 s")
        self.assertEqual(rules.describe({"event": "unstuck", "robots": ["Y1", "B1"]}), "STACCATI Y1 / B1")
        self.assertEqual(rules.describe({"event": "paused"}), "PAUSA")
        self.assertEqual(rules.describe({"event": "match_end"}), "FINE DELLA PARTITA")

    def test_every_damage_reason_has_a_text(self):
        # Every reason the rules give a damaged robot reads in Italian, as in the app (DAMAGE_TEXT
        # of app/ui/app.js has the same keys).
        import re
        with open(os.path.join(ROOT, "controllers", "referee", "rcj_rules.py"), encoding="utf-8") as f:
            code = f.read()
        with open(os.path.join(ROOT, "app", "ui", "app.js"), encoding="utf-8") as f:
            app_js = f.read()
        app_keys = set(re.findall(r"(\w+): \"", app_js[app_js.index("const DAMAGE_TEXT"):app_js.index("};", app_js.index("const DAMAGE_TEXT"))]))
        self.assertEqual(set(rules.DAMAGE_TEXT), app_keys)
        reasons = re.findall(r'self\._damage\(t, [\w.\[\]]+, "(\w+)"\)', code)
        self.assertGreaterEqual(len(reasons), 5)
        reasons += ["repeated_" + foul for foul in re.findall(r'self\._repeated\(t, [\w.\[\]]+, "(\w+)"\)', code)]
        for reason in reasons:
            self.assertIn(reason, rules.DAMAGE_TEXT)


def wiggle(match, t, *names):
    """Moves the robots `names` by 3 cm, back and forth: they are not still."""
    for name in names:
        match.robots[name].x += 0.03 if int(round(t * 10)) % 2 else -0.03


class DamagedTest(unittest.TestCase):
    """Fase 18: turned over, not moving, repeated fouls; back only once repaired."""

    def test_turned_over(self):
        m = started()
        park(m)
        m.robots["Y1"].tilt = math.radians(60)
        self.assertEqual(events(m.step(5.0, Ball()), "damaged"), [])
        self.assertEqual(events(m.step(5.9, Ball()), "damaged"), [])
        res = m.step(6.0, Ball())
        self.assertEqual([(e["robot"], e["reason"]) for e in events(res, "damaged")], [("Y1", "flipped")])
        self.assertIn({"do": "remove_robot", "robot": "Y1"}, res[1])

    def test_leaning_for_a_moment_is_fine(self):
        m = started()
        park(m)
        m.robots["Y1"].tilt = math.radians(60)
        m.step(5.0, Ball())
        m.robots["Y1"].tilt = math.radians(10)  # back on its wheels: the count starts again
        m.step(5.5, Ball())
        m.robots["Y1"].tilt = math.radians(50)
        self.assertEqual(events(m.step(6.1, Ball()), "damaged"), [])  # over again since 6.1
        self.assertEqual(events(m.step(6.9, Ball()), "damaged"), [])
        self.assertEqual(events(m.step(7.1, Ball()), "damaged")[0]["reason"], "flipped")

    def test_not_moving(self):
        m = started()
        park(m)
        for k in range(200):
            t = 2.0 + 0.1 * k
            wiggle(m, t, "Y2", "B1", "B2")
            self.assertEqual(events(m.step(t, Ball(0.2 * math.sin(k), 0.0)), "damaged"), [], t)
        res = m.step(22.0, Ball())
        self.assertEqual([(e["robot"], e["reason"]) for e in events(res, "damaged")], [("Y1", "still")])

    def test_turning_is_moving(self):
        m = started()
        park(m)
        for k in range(250):
            t = 2.0 + 0.1 * k
            wiggle(m, t, "Y2", "B1", "B2")
            m.robots["Y1"].yaw = 0.3 * k  # spins in place
            self.assertEqual(events(m.step(t, Ball(0.2 * math.sin(k), 0.0)), "damaged"), [])

    def test_stuck_to_a_robot_is_not_damaged(self):
        m = started()
        park(m, "Y1", "B1")
        m.robots["Y1"].x, m.robots["Y1"].y = 0.0, 0.5
        m.robots["B1"].x, m.robots["B1"].y = 2 * R + 0.005, 0.5
        ball = Ball(0.1, 0.5 - R - rules.BALL_R)  # disputed: the referee does not part them
        for k in range(250):
            t = 2.0 + 0.1 * k
            wiggle(m, t, "Y2", "B2")
            self.assertEqual(events(m.step(t, ball), "damaged"), [])

    def test_repeated_out_of_bounds(self):
        m = started(penalty_time=5.0)
        park(m)
        wall = rules.HY - FLAT + 0.002
        for t in (5.0, 11.0):
            m.robots["Y1"].x, m.robots["Y1"].y = 0.0, wall
            res = m.step(t, Ball(0.5, 0.0))
            self.assertEqual(events(res, "damaged"), [])
            apply(m, m.step(t + 5.0, Ball(0.0, rules.HY + 0.2))[1])  # back after the penalty (ball out)
        m.robots["Y1"].x, m.robots["Y1"].y = 0.0, wall
        res = m.step(20.0, Ball(0.5, 0.0))
        self.assertEqual(len(events(res, "out_of_bounds")), 1)
        self.assertEqual(events(res, "damaged")[0]["reason"], "repeated_out_of_bounds")
        # Damaged: not back at the next kick-off (being repaired), unlike out of bounds.
        res = m.step(21.0, Ball(rules.GOAL_BACK - rules.BALL_R, 0.0))
        self.assertEqual(events(res, "robots_return"), [])
        self.assertIn("Y1", m.penalties)

    def test_out_of_bounds_now_and_then_is_not_damaged(self):
        m = started(penalty_time=5.0, still_time=1000.0)
        park(m)
        for t in (5.0, 35.0, 65.0):  # three, but not within 60 s
            m.robots["Y1"].x, m.robots["Y1"].y = 0.0, rules.HY - FLAT + 0.002
            res = m.step(t, Ball(0.5, 0.0))
            self.assertEqual(len(events(res, "out_of_bounds")), 1)
            self.assertEqual(events(res, "damaged"), [])
            apply(m, m.step(t + 5.0, Ball(0.0, rules.HY + 0.2))[1])

    def test_repeated_multiple_defense(self):
        m = started()
        park(m, "Y1", "Y2")
        for t in (5.0, 6.0, 7.0):
            m.robots["Y1"].x, m.robots["Y1"].y = -0.85, 0.2
            m.robots["Y2"].x, m.robots["Y2"].y = -0.85, -0.25
            res = m.step(t, Ball(-0.6, 0.3))
            self.assertEqual(events(res, "multiple_defense")[0]["robot"], "Y2")
        self.assertEqual(events(res, "damaged")[0]["reason"], "repeated_multiple_defense")
        self.assertIn({"do": "remove_robot", "robot": "Y2"}, res[1])
        self.assertIn("Y2", m.penalties)

    def test_back_at_kickoff_once_repaired(self):
        m = started(repair_time=10.0)
        park(m)
        m.robots["Y1"].tilt = math.radians(90)
        m.step(5.0, Ball())
        m.step(6.0, Ball())
        self.assertIn("Y1", m.damaged)
        goal = Ball(rules.GOAL_BACK - rules.BALL_R, 0.0)
        self.assertEqual(events(m.step(8.0, goal), "robots_return"), [])     # repair not done
        m.step(9.5, Ball())
        res = m.step(17.0, goal)                                             # repaired at 16
        self.assertEqual(events(res, "robots_return")[0]["robots"], ["Y1"])
        self.assertNotIn("Y1", m.damaged)

    def test_back_after_the_minute_like_out_of_bounds(self):
        m = started(still_time=1000.0)
        park(m)
        m.robots["B2"].tilt = math.radians(90)
        m.step(5.0, Ball())
        m.step(6.0, Ball())
        m.robots["B2"].tilt = 0.0
        res = m.step(66.0, Ball(-0.6, 0.35))
        self.assertEqual(events(res, "robot_return")[0]["robot"], "B2")
        self.assertEqual(m.damaged, {})

    def test_referee_deems_damaged(self):
        m = started()
        ev, ac = m.deem_damaged(5.0, "B1")
        self.assertEqual((ev[0]["event"], ev[0]["robot"], ev[0]["reason"]), ("damaged", "B1", "referee"))
        self.assertEqual(ac, [{"do": "remove_robot", "robot": "B1"}])
        self.assertEqual(m.deem_damaged(5.1, "B1"), ([], []))  # already out
        self.assertEqual(m.deem_damaged(5.1, "X9"), ([], []))


class EarlyStartTest(unittest.TestCase):
    def kickoff(self):
        m = new_match()
        apply(m, m.step(0.0, Ball())[1])
        return m

    def test_moving_before_the_start(self):
        m = self.kickoff()
        m.robots["B1"].x -= 0.10
        res = m.step(0.5, Ball())
        self.assertEqual([(e["robot"], e["reason"]) for e in events(res, "damaged")], [("B1", "early_start")])
        self.assertIn({"do": "remove_robot", "robot": "B1"}, res[1])
        res = m.step(1.0, Ball())
        self.assertEqual(events(res, "damaged"), [])
        self.assertIn({"do": "signal", "value": "start"}, res[1])

    def test_turning_before_the_start(self):
        m = self.kickoff()
        m.robots["Y2"].yaw += math.radians(40)
        self.assertEqual(events(m.step(0.5, Ball()), "damaged")[0]["robot"], "Y2")

    def test_settling_is_fine(self):
        m = self.kickoff()
        for r in m.robots.values():
            r.x += 0.01
            r.yaw += math.radians(3)
        self.assertEqual(events(m.step(0.5, Ball()), "damaged"), [])


class GoalRoofTest(unittest.TestCase):
    def test_ball_on_the_roof_is_no_goal(self):
        m = started()
        roof = rules.GOAL_H + 0.01 + rules.BALL_R
        self.assertEqual(events(m.step(5.0, Ball(rules.GOAL_BACK - rules.BALL_R, 0.0, roof)), "goal"), [])
        self.assertEqual(len(events(m.step(5.1, Ball(rules.GOAL_BACK - rules.BALL_R, 0.0)), "goal")), 1)


class CoinTossTest(unittest.TestCase):
    def test_first_kickoff_from_the_seed(self):
        self.assertEqual(new_match().first_kickoff, "yellow")  # no seed: as before
        teams = [Match([], seed=s).first_kickoff for s in range(20)]
        self.assertEqual(set(teams), {"yellow", "blue"})
        self.assertEqual(teams, [Match([], seed=s).first_kickoff for s in range(20)])
        blue = teams.index("blue")
        m = Match([Robot("Y1", "yellow"), Robot("B1", "blue")], seed=blue, half_length=30.0)
        ev, _ = m.step(0.0, Ball())
        self.assertEqual(ev[0]["first_kickoff"], "blue")
        self.assertEqual(events((ev, []), "kickoff")[0]["team"], "blue")
        m.step(1.0, Ball())
        self.assertEqual(events(m.step(30.0, Ball()), "kickoff")[0]["team"], "yellow")  # second half


class TeamDamagedTest(unittest.TestCase):
    """Both robots of a team damaged at a kick-off: a goal to the others every 30 s."""

    def test_goal_every_30_s_until_one_is_back(self):
        m = started()
        m.deem_damaged(5.0, "Y1")
        m.deem_damaged(5.0, "Y2")
        ev, ac = m.neutral_kickoff(6.0)
        self.assertEqual(events((ev, ac), "team_damaged")[0]["team"], "yellow")
        self.assertEqual(m.phase, "waiting")
        self.assertIn({"do": "signal", "value": "stop"}, ac)
        self.assertEqual(events(m.step(35.9, Ball()), "goal"), [])
        goal = events(m.step(36.0, Ball()), "goal")
        self.assertEqual((goal[0]["team"], goal[0]["reason"], m.score["blue"]), ("blue", "team_damaged", 1))
        self.assertEqual(events(m.step(50.0, Ball()), "goal"), [])
        res = m.step(65.0, Ball())  # repaired: the kick-off, with both back
        self.assertEqual(events(res, "robots_return")[0]["robots"], ["Y1", "Y2"])
        self.assertEqual((m.phase, m.score), ("kickoff", {"yellow": 0, "blue": 1}))

    def test_short_penalty_still_waits_for_the_repair(self):
        # match.py --penalty 10 (repair 60 s): no kick-off on every step, the goals come.
        m = started(penalty_time=10.0)
        m.deem_damaged(5.0, "Y1")
        m.deem_damaged(5.0, "Y2")
        m.neutral_kickoff(6.0)
        kickoffs = sum(len(events(m.step(6.0 + 0.032 * k, Ball()), "kickoff")) for k in range(1, 1000))
        self.assertEqual(kickoffs, 0)
        self.assertEqual(m.phase, "waiting")
        self.assertEqual(m.score["blue"], 1)  # at 36 s

    def test_one_robot_left_plays(self):
        m = started()
        m.deem_damaged(5.0, "Y1")
        m.neutral_kickoff(6.0)
        self.assertEqual(m.phase, "kickoff")

    def test_both_teams_damaged_no_goals(self):
        m = started()
        for name in ("Y1", "Y2", "B1", "B2"):
            m.deem_damaged(5.0, name)
        ev, _ = m.neutral_kickoff(6.0)
        self.assertEqual(len(events((ev, []), "team_damaged")), 2)
        self.assertEqual(events(m.step(50.0, Ball()), "goal"), [])
        res = m.step(65.0, Ball())  # the first repaired: yellow and blue were both out until now
        self.assertEqual(events(res, "goal"), [])

    def test_goals_count_from_the_first_team_back(self):
        m = started(repair_time=60.0)
        for name, t in (("Y1", 5.0), ("Y2", 5.0), ("B1", 50.0), ("B2", 50.0)):
            m.deem_damaged(t, name)
        m.neutral_kickoff(51.0)
        for k in range(14):  # both teams out, until yellow is repaired at 65
            self.assertEqual(events(m.step(51.5 + k, Ball()), "goal"), [])
        self.assertIn("Y1", events(m.step(65.0, Ball()), "robots_return")[0]["robots"])
        self.assertEqual(events(m.step(94.0, Ball()), "goal"), [])
        self.assertEqual([g["team"] for g in events(m.step(95.0, Ball()), "goal")], ["yellow"])


class UnstickTest(unittest.TestCase):
    def setUp(self):
        self.m = started()
        park(self.m, "Y1", "B1")
        self.m.robots["Y1"].x, self.m.robots["Y1"].y = 0.0, 0.5
        self.m.robots["B1"].x, self.m.robots["B1"].y = 2 * R + 0.005, 0.5

    def test_parted_when_the_ball_is_far(self):
        for k in range(50):
            self.assertEqual(events(self.m.step(2.0 + 0.1 * k, Ball(-0.6, -0.4)), "unstuck"), [])
        res = self.m.step(7.0, Ball(-0.6, -0.4))
        self.assertEqual(events(res, "unstuck")[0]["robots"], ["Y1", "B1"])
        y1, b1 = self.m.robots["Y1"], self.m.robots["B1"]
        self.assertGreater(y1.distance(b1.x, b1.y), 2 * R + 0.01 + 0.02 - 1e-9)
        self.assertLess(y1.x, 0.0)  # each moved away from the other
        self.assertEqual(len([a for a in res[1] if a["do"] == "place_robot"]), 2)

    def test_not_while_the_ball_is_disputed(self):
        for k in range(100):
            ball = Ball(0.12, 0.5 - R - rules.BALL_R)
            self.assertEqual(events(self.m.step(2.0 + 0.1 * k, ball), "unstuck"), [])


class HumanRefereeTest(unittest.TestCase):
    def test_pause_stops_the_clock(self):
        m = started(half_length=30.0)
        ev, ac = m.pause(10.0)
        self.assertEqual((ev, ac), ([{"event": "paused"}], [{"do": "signal", "value": "stop"}]))
        self.assertEqual(m.step(50.0, Ball()), ([], []))
        self.assertEqual(m.pause(51.0), ([], []))  # already paused
        ev, ac = m.resume(50.0)
        self.assertEqual((ev, ac), ([{"event": "resumed"}], [{"do": "signal", "value": "start"}]))
        self.assertEqual(events(m.step(69.9, Ball(0.3, 0.0)), "half_time"), [])
        self.assertEqual(len(events(m.step(70.0, Ball()), "half_time")), 1)  # 30 s of play

    def test_penalty_waits_during_the_pause(self):
        m = started()
        park(m)
        m.robots["Y1"].x, m.robots["Y1"].y = 0.0, rules.HY - FLAT + 0.002
        m.step(5.0, Ball(0.5, 0.0))
        m.pause(10.0)
        m.resume(30.0)
        out = Ball(0.0, rules.HY + 0.2)  # an interruption
        self.assertEqual(events(m.step(70.0, out), "robot_return"), [])
        self.assertEqual(len(events(m.step(85.0, out), "robot_return")), 1)

    def test_neutral_kickoff(self):
        m = started()
        m.pause(10.0)
        ev, ac = m.neutral_kickoff(12.0)
        self.assertEqual(events((ev, ac), "kickoff")[0]["team"], None)
        self.assertEqual(m.phase, "kickoff")
        apply(m, ac)
        for r in m.robots.values():
            self.assertGreater(math.hypot(r.x, r.y) - R, rules.CIRCLE_R)
        self.assertEqual(m.step(13.0, Ball())[1], [{"do": "signal", "value": "start"}])

    def test_resume_a_kickoff_waits_for_the_start(self):
        m = new_match()
        apply(m, m.step(0.0, Ball())[1])
        m.pause(0.5)
        ev, ac = m.resume(5.0)
        self.assertEqual(ac, [])  # still the kick-off: the start signal comes at 5.5
        self.assertEqual(m.step(5.4, Ball())[1], [])
        self.assertEqual(m.step(5.5, Ball())[1], [{"do": "signal", "value": "start"}])


class LiveViewTest(unittest.TestCase):
    """What the app draws while a match runs (referee.py --live, ROADMAP fase 19)."""

    def test_clock(self):
        m = new_match(half_length=60.0)
        self.assertEqual(m.clock(0.0), 60.0)
        apply(m, m.step(0.0, Ball())[1])
        m.step(1.5, Ball())
        self.assertAlmostEqual(m.clock(11.5), 48.5)
        m.pause(11.5)
        self.assertAlmostEqual(m.clock(20.0), 48.5)  # stopped during a pause
        m.resume(20.0)
        self.assertAlmostEqual(m.clock(21.0), 47.5)
        self.assertEqual(m.clock(500.0), 0.0)

    def test_snapshot(self):
        m = started(still_time=1000.0)
        m.robots["Y1"].x, m.robots["Y1"].y = 0.5, -0.25
        m.deem_damaged(3.0, "B2")
        snap = m.snapshot(3.0, Ball(0.1, 0.2))
        self.assertEqual((snap["t"], snap["half"], snap["phase"]), (3.0, 1, "play"))
        self.assertEqual(snap["ball"], [0.1, 0.2])
        self.assertEqual(snap["score"], {"yellow": 0, "blue": 0})
        robots = {r["name"]: r for r in snap["robots"]}
        self.assertEqual(sorted(robots), ["B1", "B2", "Y1", "Y2"])
        self.assertEqual((robots["Y1"]["x"], robots["Y1"]["y"], robots["Y1"]["team"]), (0.5, -0.25, "yellow"))
        self.assertTrue(robots["B2"]["out"] and robots["B2"]["damaged"])
        self.assertFalse(robots["Y1"]["out"] or robots["Y1"]["damaged"])
        self.assertEqual(robots["Y1"]["radius"], R)

    def test_field_geometry(self):
        g = rules.field_geometry()
        self.assertEqual((g["hx"], g["hy"]), (rules.HX, rules.HY))
        self.assertLess(g["goal_mouth"], g["goal_back"])
        self.assertLess(g["goal_back"], g["hx"])
        self.assertEqual(len(g["neutral_spots"]), 5)


class ConfigTest(unittest.TestCase):
    def test_unknown_setting(self):
        with self.assertRaises(ValueError):
            new_match(halflength=10)


class AccuracyTest(unittest.TestCase):
    """Arbitro personalizzabile: a more accurate and fairer referee."""

    def test_ball_bouncing_off_the_back_between_two_steps_is_a_goal(self):
        m = started()
        park(m)
        m.step(4.0, Ball(1.05, 0.0))
        m.step(4.008, Ball(1.09, 0.0))   # fast towards the back: it reaches it within the next step
        res = m.step(4.016, Ball(1.07, 0.0))  # and comes back
        self.assertEqual([g["team"] for g in events(res, "goal")], ["yellow"])

    def test_ball_turning_back_in_the_mouth_is_no_goal(self):
        m = started()
        park(m)
        for k, x in enumerate((1.07, 1.08, 1.07)):  # slow: it never reaches the back
            self.assertEqual(events(m.step(4.0 + 0.008 * k, Ball(x, 0.0)), "goal"), [])

    def test_ball_lobbed_inside_the_field_is_in_play(self):
        m = started()
        park(m)
        self.assertEqual(events(m.step(5.0, Ball(0.0, 0.3, 0.5)), "ball_out"), [])

    def test_ball_over_a_wall_is_out(self):
        m = started()
        park(m)
        self.assertEqual(len(events(m.step(5.0, Ball(0.0, rules.HY - 0.01, 0.30)), "ball_out")), 1)

    def test_goal_from_pushing_is_not_granted(self):
        m = started()
        park(m, "Y1", "B1")
        ball = Ball(rules.GOAL_BACK - rules.BALL_R, 0.0)
        m.robots["B1"].x, m.robots["B1"].y = ball.x - R - rules.BALL_R, 0.0  # defender on the ball
        m.robots["Y1"].x, m.robots["Y1"].y = m.robots["B1"].x - 2 * R - 0.005, 0.0  # pushing it
        res = m.step(5.0, ball)
        self.assertEqual(events(res, "goal"), [])
        no = events(res, "goal_disallowed")
        self.assertEqual((no[0]["team"], no[0]["reason"]), ("yellow", "pushing"))
        self.assertEqual(m.score, {"yellow": 0, "blue": 0})
        self.assertTrue(any(a["do"] == "place_ball" for a in res[1]))

    GOAL = (rules.GOAL_BACK - rules.BALL_R, 0.0)

    def pushes_it_in(self, **cfg):
        """Y1 fully inside the blue area, on the ball: out of bounds while it pushes it in."""
        m = started(**cfg)
        park(m, "Y1")
        m.robots["Y1"].x, m.robots["Y1"].y = 0.95, 0.0
        return m, Ball(0.95 + R + rules.BALL_R, 0.0)

    def test_goal_of_a_robot_out_of_bounds_is_not_granted(self):
        m, ball = self.pushes_it_in()
        self.assertEqual(events(m.step(5.0, ball), "out_of_bounds")[0]["robot"], "Y1")
        res = m.step(5.1, Ball(*self.GOAL))  # taken off the field; the ball rolls in
        self.assertEqual(events(res, "goal_disallowed")[0]["reason"], "out_of_bounds")
        self.assertEqual(m.score["yellow"], 0)
        # Switched off: the goal stands.
        m, ball = self.pushes_it_in(disallow_goals=False)
        m.step(5.0, ball)
        self.assertEqual(len(events(m.step(5.1, Ball(*self.GOAL)), "goal")), 1)

    def test_goals_that_stand_with_a_robot_out_of_bounds(self):
        # A teammate of the scorer is out: the goal counts.
        m = started()
        park(m, "Y2")
        m.robots["Y2"].x, m.robots["Y2"].y = -0.3, rules.HY - FLAT + 0.002
        self.assertEqual(len(events(m.step(5.0, Ball(*self.GOAL)), "goal")), 1)
        # Somebody touched the ball after the robot out of bounds.
        m, ball = self.pushes_it_in()
        m.step(5.0, ball)
        m.robots["Y2"].x, m.robots["Y2"].y = 0.7, 0.0
        m.step(5.1, Ball(0.7 + R + rules.BALL_R, 0.0))
        self.assertEqual(len(events(m.step(5.5, Ball(*self.GOAL)), "goal")), 1)
        # Kicked before going out: the ball had already left the robot.
        m = started()
        park(m, "Y1")
        m.robots["Y1"].x, m.robots["Y1"].y = 0.7, 0.0
        m.step(5.0, Ball(0.7 + R + rules.BALL_R, 0.0))
        m.robots["Y1"].x = 0.95
        self.assertEqual(len(events(m.step(5.2, Ball(0.6, 0.6)), "out_of_bounds")), 1)
        self.assertEqual(len(events(m.step(5.3, Ball(*self.GOAL)), "goal")), 1)

    def test_own_goal_of_a_robot_out_of_bounds_counts(self):
        m = started()
        park(m, "B1")
        m.robots["B1"].x, m.robots["B1"].y = 0.95, 0.0  # blue, fully in its own area
        m.step(5.0, Ball(0.95 + R + rules.BALL_R, 0.0))
        self.assertIn("B1", m.penalties)
        self.assertEqual(events(m.step(5.1, Ball(*self.GOAL)), "goal")[0]["team"], "yellow")

    def test_opponent_beside_does_not_push_out(self):
        m = started()
        park(m, "Y1", "B1")
        y = rules.HY - FLAT + 0.002
        m.robots["B1"].x, m.robots["B1"].y = 0.3, y               # drives itself into the wall...
        m.robots["Y1"].x, m.robots["Y1"].y = 0.3 - 2 * R - 0.005, y  # ...with an opponent beside it
        res = m.step(5.0, Ball(0.0, 0.0))
        self.assertEqual(events(res, "pushed_out"), [])
        self.assertIn("B1", [e["robot"] for e in events(res, "out_of_bounds")])

    def test_pushed_against_the_wall_is_waived_and_moved_away_from_it(self):
        m = started()
        park(m, "Y1", "B1")
        y = rules.HY - FLAT + 0.002
        m.robots["B1"].x, m.robots["B1"].y = 0.3, y
        m.robots["Y1"].x, m.robots["Y1"].y = 0.3, y - 2 * R - 0.005  # pushing it from the field
        res = m.step(5.0, Ball(0.0, 0.0))
        self.assertEqual(events(res, "pushed_out")[0]["by"], "Y1")
        self.assertLess(m.robots["B1"].y, y - 0.03)
        self.assertFalse(m.robots["B1"].touches_wall())
        # Not into the robot that pushed it (Webots crawls with two bodies one into the other).
        self.assertGreater(m.robots["B1"].distance(m.robots["Y1"].x, m.robots["Y1"].y), 2 * R)
        # The opponent gone from the way in: straight away from the wall.
        m = started()
        park(m, "Y1", "B1")
        x, y = 0.6, rules.HY - FLAT + 0.002
        m.robots["B1"].x, m.robots["B1"].y = x, y
        m.robots["Y1"].x, m.robots["Y1"].y = x - 0.2 * R, y - 2 * R + 0.002
        place = m._clear_place(m.robots["B1"], 0.0, 0.3, Ball(0.0, -0.3))
        self.assertEqual(place, (0.0, 0.3))

    def test_a_robot_moved_by_the_referee_never_lands_on_another(self):
        rng = random.Random(27)
        limit_x, limit_y = rules.HX - R - 0.01, rules.HY - R - 0.01
        for _ in range(300):
            m = started()
            spots = []
            while len(spots) < 4:  # four robots anywhere, not overlapping
                p = rng.uniform(-limit_x, limit_x), rng.uniform(-limit_y, limit_y)
                if all(math.hypot(p[0] - q[0], p[1] - q[1]) > 2 * R for q in spots):
                    spots.append(p)
            for r, (x, y) in zip(m.robots.values(), spots):
                r.x, r.y = x, y
            ball = Ball(rng.uniform(-1.1, 1.1), rng.uniform(-0.8, 0.8))
            robot = m.robots["B1"]
            x, y = m._clear_place(robot, robot.x + rng.uniform(-0.12, 0.12), robot.y + rng.uniform(-0.12, 0.12), ball)
            self.assertLessEqual(abs(x), limit_x + 1e-9)
            self.assertLessEqual(abs(y), limit_y + 1e-9)
            for o in m.robots.values():
                if o is not robot:
                    self.assertGreaterEqual(o.distance(x, y), 2 * R + 0.02)
            self.assertGreater(math.hypot(x - ball.x, y - ball.y), R + rules.BALL_R)

    def test_turned_over_by_an_opponent_is_righted(self):
        m = started()
        park(m, "Y1", "B1")
        m.robots["Y1"].x, m.robots["Y1"].y = 0.0, 0.5
        m.robots["B1"].x, m.robots["B1"].y = 2 * R + 0.005, 0.5
        m.step(5.0, Ball(0.6, -0.6))                    # in contact
        m.robots["B1"].x = 0.5                          # it drives away...
        m.robots["Y1"].tilt = math.radians(90)          # ...and Y1 is on its side
        m.step(5.5, Ball(0.6, -0.6))
        res = m.step(6.5, Ball(0.6, -0.6))
        self.assertEqual(events(res, "damaged"), [])
        self.assertEqual(events(res, "righted")[0]["robot"], "Y1")
        self.assertIn("Y1", [r.name for r in m.on_field()])

    def test_turned_over_by_an_opponent_can_still_damage(self):
        m = started(flipped_by_opponent="damage")
        park(m, "Y1", "B1")
        m.robots["Y1"].x, m.robots["Y1"].y = 0.0, 0.5
        m.robots["B1"].x, m.robots["B1"].y = 2 * R + 0.005, 0.5
        m.step(5.0, Ball(0.6, -0.6))
        m.robots["Y1"].tilt = math.radians(90)
        m.step(5.5, Ball(0.6, -0.6))
        res = m.step(6.5, Ball(0.6, -0.6))
        self.assertEqual(events(res, "damaged")[0]["reason"], "flipped")


class CustomRulesTest(unittest.TestCase):
    """Arbitro personalizzabile: settings, presets and switches."""

    def test_every_setting_is_described(self):
        self.assertEqual(set(rules.SETTINGS), set(rules.DEFAULTS))
        for key, value in rules.DEFAULTS.items():
            self.assertEqual(rules.check_setting(key, value), value, key)
        info = rules.describe_settings()
        self.assertEqual([s["key"] for s in info["settings"]], list(rules.SETTINGS))
        self.assertIn("ufficiale", info["presets"])
        for key, switch in rules.REQUIRES.items():
            self.assertIn(key, rules.SETTINGS)
            self.assertEqual(rules.SETTINGS[switch][2], "bool", switch)

    def test_presets_are_valid(self):
        for name in rules.PRESETS:
            cfg = rules.resolve({"preset": name})
            self.assertEqual(set(cfg), set(rules.DEFAULTS))
        self.assertEqual(rules.resolve({}), rules.DEFAULTS)
        cfg = rules.resolve({"preset": "allenamento", "lop_time": 15})
        self.assertEqual((cfg["penalty_time"], cfg["lop_time"]), (15.0, 15.0))
        self.assertEqual(rules.changed(cfg)["lop_time"], 15.0)
        self.assertEqual(rules.changed(rules.DEFAULTS), {})

    def test_bad_settings(self):
        for bad in ({"preset": "nessuno"}, {"lop_tme": 3}, {"lop_time": -1}, {"lop_time": "10"},
                    {"pushing": 1}, {"repeat_count": 2.5}, {"multiple_defense_area": "all"}):
            with self.assertRaises(ValueError, msg=bad):
                rules.resolve(bad)
        with self.assertRaises(ValueError):
            new_match(lop_time=-1.0)
        # The test worlds switch a rule off with a long time (test_referee_2027: --lop-time 1000).
        self.assertEqual(new_match(lop_time=1000.0, still_time=1000.0, unstick_time=1000.0).cfg["lop_time"], 1000.0)

    def test_switched_off_rules(self):
        m = started(out_of_bounds=False)
        park(m, "Y1")
        m.robots["Y1"].x, m.robots["Y1"].y = 0.0, rules.HY - FLAT + 0.002
        self.assertEqual(events(m.step(5.0, Ball(0.5, 0.0)), "out_of_bounds"), [])
        m = started(lack_of_progress=False)
        park(m)
        m.step(2.0, Ball(0.5, 0.45))
        self.assertEqual(events(m.step(30.0, Ball(0.5, 0.45)), "lack_of_progress"), [])
        m = started(damage_flipped=False, flipped_by_opponent="damage")
        park(m)
        m.robots["Y1"].tilt = math.radians(90)
        m.step(5.0, Ball())
        self.assertEqual(events(m.step(7.0, Ball()), "damaged"), [])

    def test_multiple_defense_only_in_own_area(self):
        m = started()
        park(m, "Y1", "Y2")
        m.robots["Y1"].x, m.robots["Y1"].y = 0.85, 0.2    # both in the blue area (first half)
        m.robots["Y2"].x, m.robots["Y2"].y = 0.85, -0.25
        self.assertEqual(events(m.step(5.0, Ball(0.6, 0.3)), "multiple_defense"), [])
        m.robots["Y1"].x, m.robots["Y2"].x = -0.85, -0.85  # now in their own
        self.assertEqual(len(events(m.step(5.1, Ball(-0.6, 0.3)), "multiple_defense")), 1)
        m = started(multiple_defense_area="any")
        park(m, "Y1", "Y2")
        m.robots["Y1"].x, m.robots["Y1"].y = 0.85, 0.2
        m.robots["Y2"].x, m.robots["Y2"].y = 0.85, -0.25
        self.assertEqual(len(events(m.step(5.0, Ball(0.6, 0.3)), "multiple_defense")), 1)

    def test_no_score_cap(self):
        m = started(half_length=30.0, max_goal_difference=0)
        m.step(30.0, Ball())
        m.step(31.5, Ball())
        m.score = {"yellow": 14, "blue": 2}
        self.assertEqual(events(m.step(60.0, Ball()), "match_end")[0]["score"], {"yellow": 14, "blue": 2})

    def test_new_texts(self):
        self.assertEqual(rules.describe({"event": "goal_disallowed", "team": "blue", "reason": "pushing"}),
                         "GOL ANNULLATO AI BLU (spinta in area)")
        self.assertEqual(rules.describe({"event": "righted", "robot": "Y1"}), "Y1 RIMESSO IN PIEDI")


if __name__ == "__main__":
    unittest.main()
