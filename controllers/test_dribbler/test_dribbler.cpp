// test_dribbler: dribbler of IcaroRobot (docs/ROADMAP.md fase 6, docs/SPEC.md §4.3).
// The robot runs controllers/hal_probe ("dribbler <duty>", "mix ...").
// - the robot drives slowly onto the ball; with the dribbler on it then turns 180 deg
//   on the spot (turn command ramped up to about 1 rad/s) and keeps the ball;
// - all along, the ball never enters the robot's convex hull by more than 15 mm (rules:
//   ball-capturing zone) and keeps turning (backspin: held by the roller, not trapped);
// - with the dribbler off, the same turn loses the ball (the dribbler is what holds it).
#include <cmath>
#include <cstdio>

#include "sim_models/imu.h"
#include "sim_test/probe.h"
#include "sim_test/sim_test.h"

using simtest::check;
using simtest::fieldOf;
using simtest::info;
using webots::Node;
using webots::Supervisor;

namespace {

constexpr double kPi = 3.14159265358979323846;
constexpr double kBallR = 0.0427 / 2;
constexpr double kCaptureZone = 0.015;  // rules 2026
constexpr double kLostAhead = 0.01;     // ball more than 1 cm in front of the hull = lost
constexpr double kTurnDuty = 0.05;      // about 1 rad/s
constexpr double kRamp = 0.8;           // s to reach it

Supervisor *sup;
simtest::Probe *probe;
Node *robot, *ball;
double hull, plateX, halfMouth;

struct Hold {
  bool kept = true;     // ball never lost during the turn
  double deepest = 0;   // largest depth of the ball inside the hull (m)
  double meanSpin = 0;  // mean ball angular speed (rad/s)
  double turned = 0;    // deg
};

// Ball centre in the robot frame.
void ballInRobot(double *x, double *y) {
  const double *p = robot->getPosition(), *b = ball->getPosition(), *m = robot->getOrientation();
  const double dx = b[0] - p[0], dy = b[1] - p[1], dz = b[2] - p[2];
  *x = m[0] * dx + m[3] * dy + m[6] * dz;
  *y = m[1] * dx + m[4] * dy + m[7] * dz;
}

Hold turnWithBall(double dribblerDuty) {
  char cmd[64];
  std::snprintf(cmd, sizeof cmd, "dribbler %g", dribblerDuty);
  probe->send("duty 0 0 0 0 0 0 0 0");
  probe->send(cmd);
  // The robot drives slowly onto the ball, as in a match, and stops with it in the mouth.
  simtest::place(robot, -0.2, 0.0, 0, 0);
  simtest::place(ball, plateX + kBallR + 0.02 - 0.2, 0.0, kBallR);
  probe->run(0.3);  // the roller spins up
  probe->send("mix 1 0 0 0.08");
  probe->run(0.5);
  probe->send("duty 0 0 0 0 0 0 0 0");
  probe->run(0.3);

  Hold h;
  double lastYaw = simtest::yawOf(robot), spinSum = 0;
  int samples = 0;
  // Turn command ramped up over kRamp seconds, as a robot carrying the ball would do.
  const double start = sup->getTime(), end = start + 10;
  while (h.turned < 180 && sup->getTime() < end) {
    const double duty = kTurnDuty * std::fmin(1.0, (sup->getTime() - start) / kRamp);
    std::snprintf(cmd, sizeof cmd, "mix 0 0 1 %.4f", duty);
    probe->send(cmd);
    probe->run(sup->getBasicTimeStep() / 1000);
    const double yaw = simtest::yawOf(robot);
    h.turned += simmodels::angleDiffDeg(yaw * 180 / kPi, lastYaw * 180 / kPi);
    lastYaw = yaw;
    double x, y;
    ballInRobot(&x, &y);
    const double depth = hull - (x - kBallR);  // how far the ball reaches inside the hull
    if (depth < -kLostAhead || std::fabs(y) > halfMouth + kBallR) h.kept = false;
    if (h.kept) h.deepest = std::fmax(h.deepest, depth);
    const double *v = ball->getVelocity();
    spinSum += std::sqrt(v[3] * v[3] + v[4] * v[4] + v[5] * v[5]);
    samples++;
  }
  probe->send("duty 0 0 0 0 0 0 0 0");
  probe->send("dribbler 0");
  h.meanSpin = samples ? spinSum / samples : 0;
  return h;
}

}  // namespace

int main() {
  Supervisor supervisor;
  sup = &supervisor;
  simtest::Probe p(supervisor, 1);
  probe = &p;
  robot = sup->getFromDef("ROBOT");
  ball = sup->getFromDef("BALL");
  if (!check(robot && ball, "world needs ROBOT and BALL")) return simtest::finish(*sup, "test_dribbler");
  const double R = fieldOf(robot, "bodyRadius")->getSFFloat();
  hull = R * std::cos(kPi / 12);
  plateX = hull - fieldOf(robot, "mouthDepth")->getSFFloat();
  halfMouth = R * std::sin(kPi / 12);
  probe->run(0.2);

  const Hold on = turnWithBall(1.0);
  info("dribbler on: turned %.0f deg, ball %s, deepest %.1f mm inside the hull, ball spin %.1f rad/s", on.turned,
       on.kept ? "kept" : "lost", on.deepest * 1000, on.meanSpin);
  check(on.turned >= 180, "robot turned only %.0f deg", on.turned);
  check(on.kept, "dribbler on: ball lost during the 180 deg turn");
  check(on.deepest <= kCaptureZone + 0.0005, "ball %.1f mm inside the hull, rules allow 15 mm", on.deepest * 1000);
  check(on.meanSpin > 10, "ball spin %.1f rad/s: held without turning (trapped?)", on.meanSpin);

  const Hold off = turnWithBall(0.0);
  info("dribbler off: turned %.0f deg, ball %s", off.turned, off.kept ? "kept" : "lost");
  check(!off.kept, "dribbler off: the ball is kept anyway, so the test does not show the dribbler");
  return simtest::finish(*sup, "test_dribbler");
}
