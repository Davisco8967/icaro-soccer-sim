// test_kicker: kicker of IcaroRobot (docs/ROADMAP.md fase 6, docs/SPEC.md §4.3).
// The robot runs controllers/hal_probe ("kick <power>").
// - more power, faster ball;
// - after a kick kickerReady() is false and a new kick does nothing until the
//   recharge time has passed;
// - kicker power test of the 2026 rules (appendix): robot at its own goal, kick into
//   the opposite goal; passed if, after bouncing off the opposite goal, the ball does
//   not come back to the back wall of the kicker's goal. It must pass at low power and
//   fail at full power. The goal is 10 cm high and the robot taller, so the robot
//   stands against the front of the goal (as deep as it fits); it is taken away once
//   the ball has left, as a referee would.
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
constexpr double kGoalMouth = 1.075, kGoalBack = 1.075 + 0.074, kGoalHalfW = 0.30;  // SPEC §2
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

// 2026 kicker power test; returns true if passed. *reached: ball touched the far goal.
bool powerTest(double power, bool *reached) {
  const double hull = fieldOf(robot, "bodyRadius")->getSFFloat() * std::cos(kPi / 12);
  setUp(-kGoalMouth + hull + 0.003, 0.0, 2.1);
  char cmd[32];
  std::snprintf(cmd, sizeof cmd, "kick %g", power);
  probe->send(cmd);
  probe->run(0.4);
  simtest::place(robot, 0, 1.6, 0, 0);  // the referee takes the robot away (outside the walls)
  *reached = false;
  bool back = false;
  double still = 0;
  const double end = sup->getTime() + 25;
  while (sup->getTime() < end && still < 0.5) {
    probe->run(sup->getBasicTimeStep() / 1000);
    // A fast ball moves up to 2.5 cm per step and bounces within the step: allow it.
    const double *p = ball->getPosition();
    if (std::fabs(p[1]) < kGoalHalfW && p[0] >= kGoalBack - kBallR - 0.025) *reached = true;
    if (*reached && std::fabs(p[1]) < kGoalHalfW && p[0] <= -(kGoalBack - kBallR - 0.01)) back = true;
    const double *v = ball->getVelocity();
    still = std::hypot(v[0], v[1]) < 0.002 ? still + sup->getBasicTimeStep() / 1000 : 0;
  }
  info("kicker test at power %.2f: %s the far goal, %s to the kicker's goal back wall (ball stopped at x=%.2f)",
       power, *reached ? "reached" : "did not reach", back ? "came back" : "did not come back", ball->getPosition()[0]);
  return *reached && !back;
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

  // 2026 kicker power test.
  bool reached = false;
  check(powerTest(kLowPower, &reached), "kicker test at power %.1f should pass", kLowPower);
  check(reached, "at power %.1f the ball does not even reach the far goal", kLowPower);
  check(!powerTest(1.0, &reached), "kicker test at full power should fail");
  check(reached, "at full power the ball does not reach the far goal");
  return simtest::finish(*sup, "test_kicker");
}
