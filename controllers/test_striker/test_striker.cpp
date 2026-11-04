// test_striker: sketches/esempio_attaccante, built with the Arduino layer, plays
// alone against an empty field (docs/ROADMAP.md fase 5). From each start it must
// score in the blue goal (+X) within 30 s:
// - goal: the ball touches the back of the goal (docs/SPEC.md §2, §6);
// - never out of bounds (2026 rules): the robot must not touch a wall nor be
//   completely inside a penalty area (all corners of its 12-sided body inside);
// - no own goal.
// STRIKER_TRACE=1 in the environment prints robot and ball every 0.5 s.
#include <cmath>
#include <cstdio>
#include <cstdlib>

#include "sim_test/sim_test.h"

using simtest::check;
using simtest::fieldOf;
using simtest::info;
using webots::Node;
using webots::Supervisor;

namespace {

// docs/SPEC.md §2 and §3.
constexpr double kHX = 2.43 / 2, kHY = 1.82 / 2;  // inner faces of the walls
constexpr double kGoalMouth = 1.075, kGoalBack = 1.075 + 0.074, kGoalHalfW = 0.30;
constexpr double kAreaFront = 0.825, kAreaHalfW = 0.40, kAreaR = 0.15;
constexpr double kBallR = 0.0427 / 2;
constexpr double kTimeLimit = 30;

// Signed distance from (u, y) to the penalty area in front of the goal at +u
// (rounded front corners), negative inside.
double areaSdf(double u, double y) {
  const double ay = std::fabs(y);
  const double cornerU = kAreaFront + kAreaR, cornerY = kAreaHalfW - kAreaR;
  double d = std::fmax(std::fmax(kAreaFront - u, u - kGoalMouth), ay - kAreaHalfW);
  if (u < cornerU && ay > cornerY) d = std::fmax(d, std::hypot(u - cornerU, ay - cornerY) - kAreaR);
  return d;
}

// The body is a 12-sided prism with its corners on the circle of radius R (IcaroRobot):
// it is completely inside the area when all 12 corners are (the area is convex).
bool fullyInArea(Node *robot, double R, int side) {
  const double *p = robot->getPosition();
  const double yaw = simtest::yawOf(robot);
  for (int k = 0; k < 12; k++) {
    const double a = yaw + (15 + 30 * k) * 3.14159265358979323846 / 180;
    if (areaSdf(side * (p[0] + R * std::cos(a)), p[1] + R * std::sin(a)) > 0) return false;
  }
  return true;
}

}  // namespace

int main() {
  Supervisor sup;
  Node *robot = sup.getFromDef("STRIKER");
  Node *ball = sup.getFromDef("BALL");
  if (!check(robot && ball, "world needs STRIKER and BALL")) return simtest::finish(sup, "test_striker");
  const double R = fieldOf(robot, "bodyRadius")->getSFFloat();
  struct Start {
    double rx, ry, bx, by;
  };
  // The 3 starts of the roadmap (kick-off, ball behind, ball on the far side), then the
  // ball right behind the robot, just in front of its own penalty area.
  const Start starts[] = {{-0.5, 0.0, 0.0, 0.0}, {0.3, 0.45, -0.25, -0.3}, {-0.7, -0.5, 0.5, 0.45},
                          {0.5, 0.0, -0.6, 0.0}};
  int goals = 0;
  for (const Start &s : starts) {
    simtest::place(ball, s.bx, s.by, kBallR);
    simtest::place(robot, s.rx, s.ry, 0, 0);
    robot->restartController();
    const double t0 = sup.getTime();
    bool scored = false, out = false, own = false;
    while (sup.getTime() - t0 < kTimeLimit && !scored && !out && !own) {
      if (sup.step(simtest::stepMs(sup)) == -1) return 1;
      const double *p = robot->getPosition();
      const double *b = ball->getPosition();
      if (std::fabs(p[0]) + R > kHX - 0.0005 || std::fabs(p[1]) + R > kHY - 0.0005) {
        out = true;
        check(false, "start (%.2f, %.2f): robot touches a wall at (%.3f, %.3f), t=%.1f s", s.rx, s.ry, p[0], p[1],
              sup.getTime() - t0);
      }
      for (int side : {-1, 1})
        if (!out && fullyInArea(robot, R, side)) {
          out = true;
          check(false, "start (%.2f, %.2f): robot completely inside the %s penalty area at (%.3f, %.3f)", s.rx, s.ry,
                side > 0 ? "blue" : "yellow", p[0], p[1]);
        }
      if (std::getenv("STRIKER_TRACE") && std::fmod(sup.getTime() - t0, 0.5) < 0.002)
        info("  t=%4.1f robot (%.2f, %.2f, %4.0f deg) ball (%.2f, %.2f)", sup.getTime() - t0, p[0], p[1],
             simtest::yawOf(robot) * 57.3, b[0], b[1]);
      if (std::fabs(b[1]) < kGoalHalfW && b[0] >= kGoalBack - kBallR - 0.002) scored = true;
      if (std::fabs(b[1]) < kGoalHalfW && b[0] <= -(kGoalBack - kBallR - 0.002)) {
        own = true;
        check(false, "start (%.2f, %.2f): own goal", s.rx, s.ry);
      }
    }
    info("start robot (%.2f, %.2f) ball (%.2f, %.2f): %s after %.1f s", s.rx, s.ry, s.bx, s.by,
         scored ? "goal" : (out ? "out of bounds" : (own ? "own goal" : "no goal")), sup.getTime() - t0);
    check(scored, "start (%.2f, %.2f): no goal within %.0f s", s.rx, s.ry, kTimeLimit);
    goals += scored;
  }
  info("%d goals out of %zu", goals, sizeof starts / sizeof starts[0]);
  return simtest::finish(sup, "test_striker");
}
