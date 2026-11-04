// test_taratura: sketches/prova_taratura (docs/TARATURA.md, ROADMAP fase 9) does its three
// trials in the simulator, as the real robot will:
// - trial 1: forward then back, ending close to the start;
// - trial 2: turns left then right on the spot, ending facing forward again;
// - trial 3: drives slowly to the ball 1.5 m ahead, touches it and stops (as soon as the
//   ball is in the mouth; the ball may roll on a little).
#include <cmath>
#include <cstdio>

#include "sim_models/imu.h"
#include "sim_test/sim_test.h"

using simtest::check;
using simtest::fieldOf;
using simtest::info;

int main() {
  webots::Supervisor sup;
  webots::Node *robot = sup.getFromDef("ROBOT");
  webots::Node *ball = sup.getFromDef("BALL");
  if (!check(robot && ball, "world needs ROBOT and BALL")) return simtest::finish(sup, "test_taratura");
  const double x0 = robot->getPosition()[0], R = fieldOf(robot, "bodyRadius")->getSFFloat();
  const double ball0 = ball->getPosition()[0];
  double maxX = x0, turned = 0, maxTurn = 0, lastYaw = simtest::yawOf(robot);
  double afterTrial1 = 0, afterTrial2 = 0;
  // Timeline of the sketch: start at 2 s, trial 1 until 5 s, trial 2 until 8.4 s.
  while (sup.getTime() < 18) {
    if (sup.step(simtest::stepMs(sup)) == -1) return 1;
    const double t = sup.getTime(), x = robot->getPosition()[0], yaw = simtest::yawOf(robot);
    turned += simmodels::angleDiffDeg(yaw * 57.29577951308232, lastYaw * 57.29577951308232);
    lastYaw = yaw;
    if (t < 5) maxX = std::fmax(maxX, x);
    if (t >= 5 && afterTrial1 == 0) afterTrial1 = x;
    if (t >= 5 && t < 8.4) maxTurn = std::fmax(maxTurn, turned);
    if (t >= 8.4 && afterTrial2 == 0) afterTrial2 = turned;
  }
  const double *b = ball->getPosition(), *p = robot->getPosition();
  const double gap = std::hypot(b[0] - p[0], b[1] - p[1]) - R - 0.0427 / 2;
  info("trial 1: forward %.2f m, back to %.3f m from the start", maxX - x0, afterTrial1 - x0);
  info("trial 2: turned up to %.0f deg, back to %.1f deg", maxTurn, afterTrial2);
  info("trial 3: robot at x=%.2f, ball at x=%.2f, gap to the hull circle %.3f m", p[0], b[0], gap);
  check(maxX - x0 > 0.4, "trial 1: the robot went only %.2f m forward", maxX - x0);
  check(std::fabs(afterTrial1 - x0) < 0.15, "trial 1: ended %.2f m from the start", afterTrial1 - x0);
  check(maxTurn > 90, "trial 2: turned only %.0f deg", maxTurn);
  check(std::fabs(afterTrial2) < 30, "trial 2: ended %.0f deg off", afterTrial2);
  check(b[0] - ball0 > 0.02, "trial 3: the robot did not touch the ball");
  check(gap < 0.05, "trial 3: the robot stopped %.3f m from the ball", gap);
  return simtest::finish(sup, "test_taratura");
}
