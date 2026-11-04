"""Unit tests for controllers/referee/rcj_rules.py: one or more per rule (docs/SPEC.md §6,
ROADMAP fase 7). No Webots needed."""

import math
import os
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

    def test_return_after_one_minute_at_furthest_spot_facing_own_goal(self):
        m = started()
        park(m, "Y1")
        m.robots["Y1"].x, m.robots["Y1"].y = 0.0, rules.HY - FLAT + 0.002
        m.step(5.0, Ball(0.6, 0.35))
        self.assertEqual(events(m.step(64.9, Ball(0.6, 0.35)), "robot_return"), [])
        res = m.step(65.0, Ball(0.6, 0.35))
        back = events(res, "robot_return")
        self.assertEqual(back[0]["robot"], "Y1")
        self.assertEqual(tuple(back[0]["spot"]), (-0.645, -0.40))  # furthest from the ball
        place = [a for a in res[1] if a["do"] == "place_robot"][0]
        self.assertAlmostEqual(place["yaw"], math.pi)  # yellow defends -X: faces it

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
        self.m.robots["Y1"].x, self.m.robots["Y1"].y = -0.86, 0.0   # defender, partly in its area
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

    def test_no_pushing_without_ball(self):
        self.assertEqual(events(self.m.step(5.0, Ball(0.5, 0.5)), "pushing"), [])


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
        self.assertEqual(rules.describe({"event": "goal", "team": "yellow"}), "GOAL YELLOW")
        self.assertEqual(rules.describe({"event": "out_of_bounds", "robot": "B1", "reason": "penalty_area"}),
                         "OUT B1 (penalty area)")
        self.assertEqual(rules.describe({"event": "kickoff", "team": None}), "KICK-OFF NEUTRAL")
        self.assertEqual(rules.describe({"event": "pushing", "robots": ["B1", "Y1"]}), "PUSHING B1 / Y1")
        self.assertIsNone(rules.describe({"event": "play"}))


class ConfigTest(unittest.TestCase):
    def test_unknown_setting(self):
        with self.assertRaises(ValueError):
            new_match(halflength=10)


if __name__ == "__main__":
    unittest.main()
