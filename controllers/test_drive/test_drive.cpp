// test_drive: omni drive against ideal kinematics (docs/ROADMAP.md fase 3).
// Two IcaroRobot (4 wheels at 45/135/225/315 deg, 3 wheels at 60/180/300 deg) run
// controllers/drive_probe, which drives through icaro_hal + icaro_common/omni.h.
// For forward, left and rotation commands with largest duty 0.5:
// - steady speed within ±10% of the ideal kinematics: wheel surface speed
//   d * omega_0 * (V_batt / V_nom) * r, combined with the wheel angles;
// - heading drift below 5 deg over 1 m, direction of travel within 5 deg;
// - spinning on the spot keeps the centre still.
// The ideal values are computed here from the robot PROTO fields, not with the
// code under test.
#include <webots/Emitter.hpp>

#include <cmath>
#include <cstdio>
#include <string>
#include <vector>

#include "sim_test/sim_test.h"

using simtest::check;
using simtest::fieldOf;
using simtest::info;
using webots::Node;
using webots::Supervisor;

namespace {

constexpr double kPi = 3.14159265358979323846;
constexpr double kDuty = 0.5;
constexpr double kTol = 0.10;     // ±10% of the ideal speed
constexpr double kDriftDeg = 5;   // over 1 m
constexpr double kAccel = 1.0;    // s before measuring (time constant about 0.25 s)
constexpr double kMeasure = 0.5;  // s of measurement

struct Bot {
  const char *def;
  int channel;
  double x0, y0;
  Node *node = nullptr;
  std::vector<double> angles;  // deg
  double r = 0, L = 0, surface = 0;  // surface: wheel surface speed at duty kDuty, m/s
};

Supervisor *sup;
webots::Emitter *tx;

double yawOf(Node *n) {
  const double *m = n->getOrientation();
  return std::atan2(m[3], m[0]);
}

double wrap(double a) {
  while (a > kPi) a -= 2 * kPi;
  while (a < -kPi) a += 2 * kPi;
  return a;
}

double number(Node *n, const char *name) { return fieldOf(n, name)->getSFFloat(); }

void send(const Bot &b, const std::string &cmd) {
  tx->setChannel(b.channel);
  tx->send(cmd.c_str(), static_cast<int>(cmd.size()) + 1);
}

bool load(Bot &b) {
  b.node = sup->getFromDef(b.def);
  if (!check(b.node != nullptr, "no DEF %s", b.def)) return false;
  webots::Field *a = fieldOf(b.node, "wheelAngles");
  for (int i = 0; i < a->getCount(); i++) b.angles.push_back(a->getMFFloat(i));
  b.r = number(b.node, "wheelRadius");
  b.L = number(b.node, "wheelDistance");
  b.surface = kDuty * number(b.node, "motorNoLoadSpeed") * number(b.node, "batteryVoltage") /
              number(b.node, "motorNominalVoltage") * b.r;
  return true;
}

void place(Bot &b) {
  send(b, "duty 0 0 0 0 0 0 0 0");
  const double t[3] = {b.x0, b.y0, 0};
  const double r[4] = {0, 0, 1, 0};
  fieldOf(b.node, "translation")->setSFVec3f(t);
  fieldOf(b.node, "rotation")->setSFRotation(r);
  b.node->resetPhysics();
}

struct Motion {
  double vx = 0, vy = 0, w = 0;  // robot frame of the start pose
  double maxDrift = 0;           // deg, largest heading change until 1 m travelled
  double travelled = 0;          // m at the end
  double centreMove = 0;         // m, during the measurement
};

// Runs `cmd` on all robots at once from their start poses.
std::vector<Motion> run(std::vector<Bot> &bots, const std::string &cmd, bool spin) {
  for (Bot &b : bots) place(b);
  simtest::stepFor(*sup, 0.3);  // settle on the wheels
  const size_t n = bots.size();
  std::vector<Motion> out(n);
  std::vector<double> yaw0(n), lastYaw(n), turned(n, 0), px(n), py(n), turnedAtStart(n);
  for (size_t i = 0; i < n; i++) {
    yaw0[i] = lastYaw[i] = yawOf(bots[i].node);
    send(bots[i], cmd);
  }
  const double t0 = sup->getTime();
  bool measuring = false;
  while (sup->getTime() < t0 + kAccel + kMeasure - 1e-9) {
    sup->step(simtest::stepMs(*sup));
    const double t = sup->getTime() - t0;
    for (size_t i = 0; i < n; i++) {
      const double *p = bots[i].node->getPosition();
      const double yaw = yawOf(bots[i].node);
      turned[i] += wrap(yaw - lastYaw[i]);  // unwrapped heading change
      lastYaw[i] = yaw;
      const double travelled = simtest::norm2(p[0] - bots[i].x0, p[1] - bots[i].y0);
      if (!spin && travelled <= 1.0) out[i].maxDrift = std::fmax(out[i].maxDrift, std::fabs(turned[i]) * 180 / kPi);
      out[i].travelled = travelled;
    }
    if (!measuring && t >= kAccel - 1e-9) {
      measuring = true;
      for (size_t i = 0; i < n; i++) {
        const double *p = bots[i].node->getPosition();
        px[i] = p[0];
        py[i] = p[1];
        turnedAtStart[i] = turned[i];
      }
    }
  }
  for (size_t i = 0; i < n; i++) {
    const double *p = bots[i].node->getPosition();
    const double dx = p[0] - px[i], dy = p[1] - py[i];
    const double c = std::cos(yaw0[i]), s = std::sin(yaw0[i]);
    out[i].vx = (c * dx + s * dy) / kMeasure;
    out[i].vy = (-s * dx + c * dy) / kMeasure;
    out[i].w = (turned[i] - turnedAtStart[i]) / kMeasure;
    out[i].centreMove = simtest::norm2(dx, dy);
    send(bots[i], "duty 0 0 0 0 0 0 0 0");
  }
  return out;
}

double largest(const std::vector<double> &angles, double (*fn)(double)) {
  double m = 0;
  for (double a : angles) m = std::fmax(m, std::fabs(fn(a * kPi / 180)));
  return m;
}

void checkTranslation(std::vector<Bot> &bots, const char *what, double ux, double uy) {
  char cmd[64];
  std::snprintf(cmd, sizeof cmd, "mix %g %g 0 %g", ux, uy, kDuty);
  const std::vector<Motion> m = run(bots, cmd, false);
  for (size_t i = 0; i < bots.size(); i++) {
    const Bot &b = bots[i];
    // Ideal: the wheel with the largest share of the motion turns at duty kDuty.
    const double share = ux != 0 ? largest(b.angles, std::sin) : largest(b.angles, std::cos);
    const double want = b.surface / share;
    const double along = m[i].vx * ux + m[i].vy * uy;
    const double across = -m[i].vx * uy + m[i].vy * ux;
    const double dirDeg = std::atan2(across, along) * 180 / kPi;
    info("%s %s: %.3f m/s (ideal %.3f), direction off %.2f deg, drift %.2f deg over %.2f m", b.def, what, along,
         want, dirDeg, m[i].maxDrift, std::fmin(m[i].travelled, 1.0));
    check(std::fabs(along - want) <= kTol * want, "%s %s: speed %.3f m/s, ideal %.3f m/s +-10%%", b.def, what,
          along, want);
    check(std::fabs(dirDeg) < kDriftDeg, "%s %s: moves %.2f deg off the command", b.def, what, dirDeg);
    check(m[i].travelled >= 1.0, "%s %s: travelled only %.2f m, drift needs 1 m", b.def, what, m[i].travelled);
    check(m[i].maxDrift < kDriftDeg, "%s %s: heading drift %.2f deg over 1 m", b.def, what, m[i].maxDrift);
  }
}

void checkRotation(std::vector<Bot> &bots) {
  const std::vector<Motion> m = run(bots, "mix 0 0 1 0.5", true);
  for (size_t i = 0; i < bots.size(); i++) {
    const Bot &b = bots[i];
    const double want = b.surface / b.L;
    info("%s rotation: %.2f rad/s (ideal %.2f), centre moved %.4f m", b.def, m[i].w, want, m[i].centreMove);
    check(std::fabs(m[i].w - want) <= kTol * want, "%s rotation: %.2f rad/s, ideal %.2f rad/s +-10%%", b.def,
          m[i].w, want);
    check(m[i].centreMove < 0.02, "%s rotation: centre moved %.3f m", b.def, m[i].centreMove);
  }
}

}  // namespace

int main() {
  Supervisor supervisor;
  sup = &supervisor;
  tx = sup->getEmitter("command emitter");
  std::vector<Bot> bots = {{"ROBOT4", 4, -1.0, -2.0}, {"ROBOT3", 3, -1.0, 2.0}};
  for (Bot &b : bots)
    if (!load(b)) return simtest::finish(*sup, "test_drive");
  check(bots[0].angles.size() == 4 && bots[1].angles.size() == 3, "robots must have 4 and 3 wheels");

  checkTranslation(bots, "forward", 1, 0);
  checkTranslation(bots, "left", 0, 1);
  checkTranslation(bots, "backward", -1, 0);
  checkRotation(bots);
  return simtest::finish(*sup, "test_drive");
}
