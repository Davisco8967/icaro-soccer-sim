// A striker sketch plays alone on an empty field, from several starts (test_striker,
// test_omni_striker). From each start it must score in the blue goal (+X) within a time:
// - goal: the ball touches the back of the goal (docs/SPEC.md §2, §6);
// - never out of bounds (2026 rules): the robot must not touch a wall nor be completely
//   inside a penalty area (all corners of its 12-sided body inside);
// - no own goal.
// STRIKER_TRACE=1 in the environment prints robot and ball every 0.5 s.
#ifndef SIM_TEST_STRIKER_TRIAL_H
#define SIM_TEST_STRIKER_TRIAL_H

#include <cmath>
#include <cstdio>
#include <cstdlib>

#include "sim_test/sim_test.h"

namespace simtest {

// docs/SPEC.md §2 and §3.
constexpr double kFieldHX = 2.43 / 2, kFieldHY = 1.82 / 2;  // inner faces of the walls
constexpr double kGoalMouth = 1.075, kGoalBack = 1.075 + 0.074, kGoalHalfW = 0.30;
constexpr double kAreaFront = 0.825, kAreaHalfW = 0.40, kAreaR = 0.15;
constexpr double kBallRadius = 0.0427 / 2;

// Signed distance from (u, y) to the penalty area in front of the goal at +u (rounded front
// corners), negative inside.
inline double areaSdf(double u, double y) {
  const double ay = std::fabs(y);
  const double cornerU = kAreaFront + kAreaR, cornerY = kAreaHalfW - kAreaR;
  double d = std::fmax(std::fmax(kAreaFront - u, u - kGoalMouth), ay - kAreaHalfW);
  if (u < cornerU && ay > cornerY) d = std::fmax(d, std::hypot(u - cornerU, ay - cornerY) - kAreaR);
  return d;
}

// The body is a 12-sided prism with its corners on the circle of radius R (IcaroRobot): it
// is completely inside the area when all 12 corners are (the area is convex).
inline bool fullyInArea(webots::Node *robot, double R, int side) {
  const double *p = robot->getPosition();
  const double yaw = yawOf(robot);
  for (int k = 0; k < 12; k++) {
    const double a = yaw + (15 + 30 * k) * 3.14159265358979323846 / 180;
    if (areaSdf(side * (p[0] + R * std::cos(a)), p[1] + R * std::sin(a)) > 0) return false;
  }
  return true;
}

// A foul of the robot (2026 rules), or nullptr: touching a wall, or completely inside a
// penalty area ("blue" at +X, "yellow" at -X).
inline const char *foul(webots::Node *robot, double R) {
  const double *p = robot->getPosition();
  if (std::fabs(p[0]) + R > kFieldHX - 0.0005 || std::fabs(p[1]) + R > kFieldHY - 0.0005) return "touches a wall";
  if (fullyInArea(robot, R, 1)) return "completely inside the blue penalty area";
  if (fullyInArea(robot, R, -1)) return "completely inside the yellow penalty area";
  return nullptr;
}

// The ball touches the back of the goal at `side` (+1: blue, +X; -1: yellow, -X).
inline bool inGoal(webots::Node *ball, int side) {
  const double *b = ball->getPosition();
  return std::fabs(b[1]) < kGoalHalfW && side * b[0] >= kGoalBack - kBallRadius - 0.002;
}

struct StrikerStart {
  double rx, ry, bx, by;  // robot (facing +X) and ball
};

// Plays every start (the robot's controller restarts each time) and checks it; returns the
// number of goals.
inline int strikerTrial(webots::Supervisor &sup, webots::Node *robot, webots::Node *ball, const StrikerStart *starts,
                        int n, double timeLimit) {
  const double R = fieldOf(robot, "bodyRadius")->getSFFloat();
  int goals = 0;
  for (int i = 0; i < n; i++) {
    const StrikerStart &s = starts[i];
    place(ball, s.bx, s.by, kBallRadius);
    place(robot, s.rx, s.ry, 0, 0);
    robot->restartController();
    const double t0 = sup.getTime();
    bool scored = false, out = false, own = false;
    while (sup.getTime() - t0 < timeLimit && !scored && !out && !own) {
      if (sup.step(stepMs(sup)) == -1) return goals;
      const double *p = robot->getPosition();
      const double *b = ball->getPosition();
      if (const char *why = foul(robot, R)) {
        out = true;
        check(false, "start (%.2f, %.2f): robot %s at (%.3f, %.3f), t=%.1f s", s.rx, s.ry, why, p[0], p[1],
              sup.getTime() - t0);
      }
      if (std::getenv("STRIKER_TRACE") && std::fmod(sup.getTime() - t0, 0.5) < 0.002)
        info("  t=%4.1f robot (%.2f, %.2f, %4.0f deg) ball (%.2f, %.2f)", sup.getTime() - t0, p[0], p[1],
             yawOf(robot) * 57.3, b[0], b[1]);
      if (inGoal(ball, 1)) scored = true;
      if (inGoal(ball, -1)) {
        own = true;
        check(false, "start (%.2f, %.2f): own goal", s.rx, s.ry);
      }
    }
    info("start robot (%.2f, %.2f) ball (%.2f, %.2f): %s after %.1f s", s.rx, s.ry, s.bx, s.by,
         scored ? "goal" : (out ? "out of bounds" : (own ? "own goal" : "no goal")), sup.getTime() - t0);
    check(scored, "start (%.2f, %.2f): no goal within %.0f s", s.rx, s.ry, timeLimit);
    goals += scored;
  }
  info("%d goals out of %d", goals, n);
  return goals;
}

}  // namespace simtest

#endif
