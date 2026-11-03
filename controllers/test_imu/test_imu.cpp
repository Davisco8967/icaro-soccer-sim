// test_imu: IMU of IcaroRobot (docs/ROADMAP.md fase 4, docs/SPEC.md §1, §4.2).
// The robot runs controllers/hal_probe and reports headingDeg() and gyroZ().
// - after resetHeading() the heading reads 0;
// - turning left by about 90 deg reads +90 (counter-clockwise positive), turning
//   back reads 0 again: error below 2 deg against the true rotation;
// - while turning, gyroZ() matches the true turn rate.
#include <cmath>
#include <cstdio>

#include "sim_models/imu.h"
#include "sim_test/probe.h"
#include "sim_test/sim_test.h"

using simtest::check;
using simtest::info;
using webots::Node;
using webots::Supervisor;

namespace {

constexpr double kPi = 3.14159265358979323846;
constexpr double kMaxError = 2.0;  // deg

Supervisor *sup;
simtest::Probe *probe;
Node *robot;
double turned = 0, lastYaw = 0;  // true rotation since the heading reset, deg

void track() {
  const double yaw = simtest::yawOf(robot);
  turned += simmodels::angleDiffDeg(yaw * 180 / kPi, lastYaw * 180 / kPi);
  lastYaw = yaw;
}

void stepTracked() {
  probe->run(sup->getBasicTimeStep() / 1000);
  track();
}

// Turns at duty `duty` (sign = direction) until the true rotation reaches `target`,
// then stops and lets the robot settle. Checks the gyro at mid turn.
void turnTo(double target, double duty) {
  char cmd[64];
  std::snprintf(cmd, sizeof cmd, "mix 0 0 %g %g", duty > 0 ? 1.0 : -1.0, std::fabs(duty));
  probe->send(cmd);
  const double start = turned;
  bool gyroChecked = false;
  const double deadline = sup->getTime() + 5;
  while ((duty > 0 ? turned < target : turned > target) && sup->getTime() < deadline) {
    const double before = turned;
    stepTracked();
    const double rate = (turned - before) / (sup->getBasicTimeStep() / 1000);
    if (!gyroChecked && std::fabs(turned - start) > std::fabs(target - start) / 2) {
      const double gyro = probe->value("gyro");
      info("mid turn: gyroZ %.1f deg/s, true %.1f deg/s", gyro, rate);
      check(std::fabs(gyro - rate) < 0.1 * std::fabs(rate) + 3, "gyroZ %.1f deg/s, true turn rate %.1f deg/s", gyro,
            rate);
      gyroChecked = true;
    }
  }
  probe->send("duty 0 0 0 0 0 0 0 0");
  for (int i = 0; i < 125; i++) stepTracked();  // 0.5 s
}

void checkHeading(const char *what) {
  const double heading = probe->value("heading", -1);
  const double err = simmodels::angleDiffDeg(heading, simmodels::wrap360(turned));
  info("%s: true rotation %.2f deg, headingDeg %.2f, error %.2f deg", what, turned, heading, err);
  check(heading >= 0 && heading < 360, "%s: heading %.2f outside [0, 360)", what, heading);
  check(std::fabs(err) < kMaxError, "%s: heading %.2f deg, true %.2f deg (error %.2f)", what, heading,
        simmodels::wrap360(turned), err);
}

}  // namespace

int main() {
  Supervisor supervisor;
  sup = &supervisor;
  simtest::Probe p(supervisor, 1);
  probe = &p;
  robot = sup->getFromDef("ROBOT");
  if (!check(robot != nullptr, "no DEF ROBOT")) return simtest::finish(*sup, "test_imu");
  simtest::place(robot, 0, 0, 0, 0.3);
  probe->run(0.3);
  probe->send("reset heading");
  probe->run(0.1);
  lastYaw = simtest::yawOf(robot);
  turned = 0;
  probe->run(0.1);
  track();
  checkHeading("after reset");

  turnTo(90, 0.15);
  check(std::fabs(turned - 90) < 15, "left turn ended at %.1f deg, wanted about 90", turned);
  checkHeading("after turning left");
  turnTo(0, -0.15);
  checkHeading("after turning back right");
  turnTo(-90, -0.15);
  checkHeading("after turning right");
  return simtest::finish(*sup, "test_imu");
}
