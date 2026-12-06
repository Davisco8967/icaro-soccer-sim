// test_sensors: ultrasonic sensors, ball-in-mouth barrier, encoders and battery of
// IcaroRobot (docs/SPEC.md §4.1, §4.2). The robot runs controllers/hal_probe.
// - each ultrasonic sensor reads the distance to the wall it faces (±3 cm);
// - ballInMouth() is true with the ball against the kicker plate, false a few cm away;
// - spinning on the spot, every encoder counts up by wheel turns x counts per turn
//   (±10%);
// - batteryVolts() reads the batteryVoltage field;
// - robotNumber() reads the robotNumber field (2 in this world, 1 by default).
#include <cmath>
#include <cstdio>
#include <vector>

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
constexpr double kHX = 2.43 / 2, kHY = 1.82 / 2;  // inner faces of the walls (SPEC §2)
constexpr double kBallR = 0.0427 / 2;

double number(Node *n, const char *f) { return fieldOf(n, f)->getSFFloat(); }

std::vector<double> mfFloat(Node *n, const char *f) {
  std::vector<double> v;
  webots::Field *field = fieldOf(n, f);
  for (int i = 0; i < field->getCount(); i++) v.push_back(field->getMFFloat(i));
  return v;
}

// Distance from (x, y) along direction a (rad) to the nearest wall.
double wallDistance(double x, double y, double a) {
  const double c = std::cos(a), s = std::sin(a);
  double t = 1e9;
  if (c > 1e-9) t = std::fmin(t, (kHX - x) / c);
  if (c < -1e-9) t = std::fmin(t, (-kHX - x) / c);
  if (s > 1e-9) t = std::fmin(t, (kHY - y) / s);
  if (s < -1e-9) t = std::fmin(t, (-kHY - y) / s);
  return t;
}

}  // namespace

int main() {
  Supervisor sup;
  simtest::Probe probe(sup, 1);
  Node *robot = sup.getFromDef("ROBOT");
  Node *ball = sup.getFromDef("BALL");
  if (!check(robot && ball, "world needs ROBOT and BALL")) return simtest::finish(sup, "test_sensors");
  const double R = number(robot, "bodyRadius");
  const double rx = 0, ry = 0.6;  // rays along X pass beside the goals
  simtest::place(ball, -0.9, -0.6, kBallR);
  simtest::place(robot, rx, ry, 0, 0);
  probe.run(0.5);

  // Ultrasonic: mean over 25 steps.
  const std::vector<double> usAngles = mfFloat(robot, "ultrasonicAngles");
  std::vector<double> mean(usAngles.size(), 0);
  for (int k = 0; k < 25; k++) {
    probe.run(sup.getBasicTimeStep() / 1000);
    const std::vector<double> v = probe.list("us");
    for (size_t i = 0; i < v.size() && i < mean.size(); i++) mean[i] += v[i] / 25;
  }
  for (size_t i = 0; i < usAngles.size(); i++) {
    const double a = usAngles[i] * kPi / 180;
    const double sx = rx + (R + 0.002) * std::cos(a), sy = ry + (R + 0.002) * std::sin(a);
    const double want = wallDistance(sx, sy, a) * 100;
    info("ultrasonic %zu (%.0f deg): %.1f cm, wall at %.1f cm", i, usAngles[i], mean[i], want);
    check(std::fabs(mean[i] - want) < 3, "ultrasonic %zu (%.0f deg): %.1f cm, wall at %.1f cm", i, usAngles[i],
          mean[i], want);
  }

  // Ball in the mouth: the hull closes the mouth at the tips of the 12-sided body,
  // R cos 15 deg; the kicker plate is mouthDepth behind.
  const double hull = R * std::cos(kPi / 12), plateX = hull - number(robot, "mouthDepth");
  check(probe.value("mouth", -1) == 0, "ballInMouth() true with the ball far away");
  simtest::place(ball, rx + plateX + kBallR + 0.001, ry, kBallR);
  probe.run(0.1);
  check(probe.value("mouth", -1) == 1, "ballInMouth() false with the ball against the kicker plate");
  simtest::place(ball, rx + hull + 0.03 + kBallR, ry, kBallR);
  probe.run(0.1);
  check(probe.value("mouth", -1) == 0, "ballInMouth() true with the ball 3 cm in front of the mouth");
  simtest::place(ball, -0.9, -0.6, kBallR);

  // Encoders: spin left; each wheel turns by yaw * L / r.
  const std::vector<double> enc0 = probe.list("enc");
  double turned = 0, lastYaw = simtest::yawOf(robot);
  probe.send("duty 0.3 0.3 0.3 0.3 0.3 0.3 0.3 0.3");
  for (int k = 0; k < 150; k++) {
    probe.run(sup.getBasicTimeStep() / 1000);
    const double yaw = simtest::yawOf(robot);
    turned += simmodels::angleDiffDeg(yaw * 180 / kPi, lastYaw * 180 / kPi) * kPi / 180;
    lastYaw = yaw;
  }
  probe.send("duty 0 0 0 0 0 0 0 0");
  const std::vector<double> enc1 = probe.list("enc");
  const double want = turned * number(robot, "wheelDistance") / number(robot, "wheelRadius") / (2 * kPi) *
                      number(robot, "encoderCountsPerTurn");
  check(enc0.size() == enc1.size() && !enc1.empty(), "no encoder values");
  for (size_t i = 0; i < enc1.size() && i < enc0.size(); i++) {
    const double counts = enc1[i] - enc0[i];
    info("encoder %zu: %+.0f counts, expected %+.0f", i, counts, want);
    check(std::fabs(counts - want) < 0.1 * std::fabs(want), "encoder %zu: %.0f counts, expected %.0f", i, counts,
          want);
  }

  const double battery = probe.value("battery");
  check(std::fabs(battery - number(robot, "batteryVoltage")) < 0.01, "batteryVolts() %.3f V, field %.3f V", battery,
        number(robot, "batteryVoltage"));

  const double robotNumber = probe.value("number");
  check(robotNumber == fieldOf(robot, "robotNumber")->getSFInt32() && robotNumber == 2,
        "robotNumber() %.0f, field %d", robotNumber, fieldOf(robot, "robotNumber")->getSFInt32());
  return simtest::finish(sup, "test_sensors");
}
