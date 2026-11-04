// test_ir: IR ring of IcaroRobot with the IR ball (docs/ROADMAP.md fase 4,
// docs/SPEC.md §3, §4.2). The robot runs controllers/hal_probe and reports
// irPulseUs() of every sensor.
// - ball at 8 known bearings around the robot: the sensor(s) with the longest pulse
//   face the ball (±1 sensor);
// - ball straight ahead farther and farther: the pulse gets shorter, and none at all
//   beyond the IR range;
// - another robot between the ball and the robot: no signal on any sensor.
#include <cmath>
#include <cstdio>
#include <vector>

#include "sim_test/probe.h"
#include "sim_test/sim_test.h"

using simtest::check;
using simtest::fieldOf;
using simtest::info;
using webots::Node;
using webots::Supervisor;

namespace {

constexpr double kPi = 3.14159265358979323846;
constexpr double kBallZ = 0.0427 / 2;
constexpr double kRobotYaw = 0.35;  // rad, any heading works

Supervisor *sup;
simtest::Probe *probe;
Node *robot, *ball, *blocker;

// Mean pulse of every sensor over `steps` steps.
std::vector<double> meanPulses(int steps) {
  std::vector<double> sum;
  int n = 0;
  for (int k = 0; k < steps; k++) {
    probe->run(sup->getBasicTimeStep() / 1000);
    const std::vector<double> v = probe->list("ir");
    if (sum.empty()) sum.assign(v.size(), 0);
    if (v.size() != sum.size()) continue;
    for (size_t i = 0; i < v.size(); i++) sum[i] += v[i];
    n++;
  }
  for (double &x : sum) x /= n ? n : 1;
  return sum;
}

// Ball at `distance` from the robot centre, `bearing` rad CCW from its heading.
void putBall(double distance, double bearing) {
  const double a = kRobotYaw + bearing;
  simtest::place(ball, distance * std::cos(a), distance * std::sin(a), kBallZ);
  probe->run(0.05);  // let the old packets go
}

int circularDistance(int a, int b, int n) {
  const int d = std::abs(a - b) % n;
  return std::min(d, n - d);
}

void checkBearings(const std::vector<double> &angles) {
  const int n = static_cast<int>(angles.size());
  for (int k = 0; k < 8; k++) {
    const double bearingDeg = 45.0 * k;
    putBall(0.5, bearingDeg * kPi / 180);
    const std::vector<double> p = meanPulses(10);
    if (!check(static_cast<int>(p.size()) == n, "telemetry has %zu IR values, robot has %d sensors", p.size(), n))
      return;
    int expected = 0;
    for (int i = 1; i < n; i++)
      if (std::fabs(std::remainder(angles[i] - bearingDeg, 360)) <
          std::fabs(std::remainder(angles[expected] - bearingDeg, 360)))
        expected = i;
    double best = 0;
    for (double v : p) best = std::fmax(best, v);
    int worst = 0;
    for (int i = 0; i < n; i++)
      if (p[i] == best) worst = std::max(worst, circularDistance(i, expected, n));
    info("ball at %3.0f deg: max %.0f us at sensor(s) within %d of sensor %d", bearingDeg, best, worst, expected);
    check(best > 0, "ball at %.0f deg: no IR signal", bearingDeg);
    check(worst <= 1, "ball at %.0f deg: longest pulse %d sensors away from sensor %d", bearingDeg, worst, expected);
  }
}

void checkDistance() {
  const double d[] = {0.25, 0.5, 1.0, 2.0, 3.0};
  double last = 1e9;
  for (double dist : d) {
    putBall(dist, 0);
    const double us = meanPulses(25)[0];
    info("ball straight ahead at %.2f m: sensor 0 pulse %.1f us", dist, us);
    check(us < last - 20, "pulse at %.2f m (%.1f us) is not shorter than closer (%.1f us)", dist, us, last);
    last = us;
  }
  const double range = fieldOf(robot, "irRange")->getSFFloat();
  putBall(range * 1.5 + 0.09, 0);
  double total = 0;
  for (double v : meanPulses(10)) total += v;
  check(total == 0, "ball at 1.5 x irRange: IR still seen (%.1f us in total)", total);
}

void checkOcclusion() {
  putBall(0.7, 0);
  const double a = kRobotYaw;
  simtest::place(blocker, 0.35 * std::cos(a), 0.35 * std::sin(a), 0, a);
  probe->run(0.05);
  double total = 0;
  for (double v : meanPulses(10)) total += v;
  info("robot between ball and receiver: %.1f us in total", total);
  check(total == 0, "robot between ball and receiver: IR still seen (%.1f us in total)", total);
  simtest::place(blocker, 0, -3, 0);
  probe->run(0.05);
  total = 0;
  for (double v : meanPulses(10)) total += v;
  check(total > 0, "blocker moved away: IR not seen again");
}

}  // namespace

int main() {
  Supervisor supervisor;
  sup = &supervisor;
  simtest::Probe p(supervisor, 1);
  probe = &p;
  robot = sup->getFromDef("ROBOT");
  ball = sup->getFromDef("BALL");
  blocker = sup->getFromDef("BLOCKER");
  if (!check(robot && ball && blocker, "world needs ROBOT, BALL and BLOCKER")) return simtest::finish(*sup, "test_ir");
  simtest::place(robot, 0, 0, 0, kRobotYaw);
  probe->run(0.3);
  check(probe->received() > 0, "no telemetry from the robot");
  webots::Field *af = fieldOf(robot, "irSensorAngles");
  std::vector<double> angles;
  for (int i = 0; i < af->getCount(); i++) angles.push_back(af->getMFFloat(i));

  checkBearings(angles);
  checkDistance();
  checkOcclusion();
  return simtest::finish(*sup, "test_ir");
}
