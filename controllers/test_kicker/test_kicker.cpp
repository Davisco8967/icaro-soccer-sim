// test_kicker: kicker of IcaroRobot (docs/ROADMAP.md fase 6, docs/SPEC.md §4.3).
// The robot runs controllers/hal_probe ("kick <power>").
// - more power, faster ball;
// - after a kick kickerReady() is false and a new kick does nothing until the
//   recharge time has passed;
// - kicker power test of the 2027 rules (appendix): the robot on its back with the kicker
//   facing up, the ball in the capture zone, a vertical kick; passed if the ball does not
//   go above 100 cm. It must pass at low power and fail at full power.
#include <cmath>
#include <cstdio>
#include <string>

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
constexpr double kMaxHeight = 1.0;  // rules 2027, appendix: height of the ball in the kicker test
constexpr double kLowPower = 0.3;

Supervisor *sup;
simtest::Probe *probe;
Node *robot, *ball;
double plateX;  // robot frame, front of the kicker plate

// Robot at (x, y) facing +X, ball against the kicker plate, then let them settle.
// `wait` first, so that the kicker has recharged.
void setUp(double x, double y, double wait = 0) {
  probe->send("dribbler 0");
  simtest::place(robot, x, y, 0, 0);
  simtest::place(ball, 0, 1.7, kBallR);  // out of the way (outside the walls)
  probe->run(wait);
  simtest::place(robot, x, y, 0, 0);
  simtest::place(ball, x + plateX + kBallR + 0.0005, y, kBallR);
  probe->run(0.1);
}

double kickSpeed(double power) {
  setUp(-0.5, 0.0, 2.1);
  char cmd[32];
  std::snprintf(cmd, sizeof cmd, "kick %g", power);
  probe->send(cmd);
  double best = 0;
  for (int i = 0; i < 50; i++) {
    probe->run(sup->getBasicTimeStep() / 1000);
    const double *v = ball->getVelocity();
    best = std::fmax(best, std::hypot(v[0], v[1]));
  }
  return best;
}

// 2027 kicker power test: height reached by the ball (its centre above the floor, m).
double kickHeight(double power) {
  probe->send("dribbler 0");
  const double hull = fieldOf(robot, "bodyRadius")->getSFFloat() * std::cos(kPi / 12);
  simtest::place(ball, 0, 1.7, kBallR);
  probe->run(2.1);  // recharge
  // On its back: the robot's +X (the kicker) up, its floor side towards the world's +X.
  const double up[4] = {0, 1, 0, -kPi / 2}, centre[3] = {0, 0, hull + 0.001};
  fieldOf(robot, "translation")->setSFVec3f(centre);
  fieldOf(robot, "rotation")->setSFRotation(up);
  robot->resetPhysics();
  probe->run(0.3);
  // The ball on the plate, held there until the kick.
  const double *p = robot->getPosition();
  simtest::place(ball, p[0] - kBallR, p[1], p[2] + plateX + kBallR + 0.0005);
  char cmd[32];
  std::snprintf(cmd, sizeof cmd, "kick %g", power);
  probe->send(cmd);
  double best = 0;
  const double end = sup->getTime() + 1.0;  // 100 cm: 0.45 s to go up
  while (sup->getTime() < end) {
    probe->run(sup->getBasicTimeStep() / 1000);
    best = std::fmax(best, ball->getPosition()[2]);
  }
  info("kicker test at power %.2f: the ball goes up to %.0f cm (rules: at most %.0f)", power, 100 * best,
       100 * kMaxHeight);
  return best;
}

}  // namespace

int main() {
  Supervisor supervisor;
  sup = &supervisor;
  simtest::Probe p(supervisor, 1);
  probe = &p;
  robot = sup->getFromDef("ROBOT");
  ball = sup->getFromDef("BALL");
  if (!check(robot && ball, "world needs ROBOT and BALL")) return simtest::finish(*sup, "test_kicker");
  const double R = fieldOf(robot, "bodyRadius")->getSFFloat();
  plateX = R * std::cos(kPi / 12) - fieldOf(robot, "mouthDepth")->getSFFloat();

  // Power.
  const double powers[] = {kLowPower, 0.6, 1.0};
  double last = 0;
  for (double pw : powers) {
    const double v = kickSpeed(pw);
    info("kick at power %.1f: ball at %.2f m/s", pw, v);
    check(v > last + 0.2, "kick at power %.1f: %.2f m/s, not faster than at lower power (%.2f m/s)", pw, v, last);
    last = v;
  }

  // Recharge.
  setUp(-0.5, 0.0, 2.1);
  check(probe->value("ready", -1) == 1, "kickerReady() false after the recharge time");
  probe->send("kick 0.5");
  probe->run(0.1);
  check(probe->value("ready", -1) == 0, "kickerReady() true right after a kick");
  setUp(-0.5, 0.0);
  probe->send("kick 1");
  probe->run(0.3);
  const double *v = ball->getVelocity();
  check(std::hypot(v[0], v[1]) < 0.05, "kick fired before the kicker had recharged");
  const double recharge = fieldOf(robot, "kickerRecharge")->getSFFloat();
  probe->run(recharge);
  check(probe->value("ready", -1) == 1, "kickerReady() still false after %.1f s", recharge);

  // 2027 kicker power test.
  const double low = kickHeight(kLowPower);
  check(low <= kMaxHeight, "kicker test at power %.1f should pass", kLowPower);
  check(low > 0.3, "at power %.1f the ball goes up only %.2f m: no kick?", kLowPower, low);
  check(kickHeight(1.0) > kMaxHeight, "kicker test at full power should fail");
  return simtest::finish(*sup, "test_kicker");
}
