// test_electrics: battery and motors that are not ideal (docs/ROADMAP.md fase 35, SPEC §4.2).
// Three robots get the same command (controllers/hal_probe), then drive forward for 1.2 s:
// - IDEAL: the defaults;
// - WEAK: batteryResistance: pushing off from rest its voltage falls by R * I (stall current of
//   the motors at that duty), so it covers less ground, and the voltage comes back at speed;
// - UNEVEN: motorGains with one weaker wheel: it turns away, the ideal one goes straight.
// The numbers it prints are the reference of tests/unit/test_design.py (fase 36).
#include <webots/Emitter.hpp>

#include <cmath>
#include <vector>

#include "sim_test/probe.h"
#include "sim_test/sim_test.h"

using simtest::check;
using simtest::fieldOf;
using simtest::info;
using webots::Node;

namespace {

double yawDeg(Node *n) {
  const double *m = n->getOrientation();
  return std::atan2(m[3], m[0]) * 180 / 3.14159265358979323846;
}

}  // namespace

int main() {
  webots::Supervisor sup;
  Node *ideal = sup.getFromDef("IDEAL"), *weak = sup.getFromDef("WEAK"), *uneven = sup.getFromDef("UNEVEN");
  if (!check(ideal && weak && uneven, "robots missing")) return simtest::finish(sup, "test_electrics");
  simtest::Probe probe(sup, 0);  // channel 0: heard by nobody; the weak robot reports its battery
  probe.run(0.3);
  check(probe.received() > 0, "no report from the weak robot");
  const double open = probe.value("battery"), full = fieldOf(weak, "batteryVoltage")->getSFFloat();
  check(std::fabs(open - full) < 0.01, "at rest %.3f V, expected %.3f V", open, full);

  const std::vector<Node *> robots = {ideal, weak, uneven};
  double x0[3];
  for (int i = 0; i < 3; i++) x0[i] = robots[i]->getPosition()[0];
  const char cmd[] = "mix 1 0 0 0.8";
  webots::Emitter *tx = sup.getEmitter("command emitter");
  for (int ch = 1; ch <= 3; ch++) {
    tx->setChannel(ch);
    tx->send(cmd, sizeof cmd);
  }
  double lowest = full;
  const double t0 = sup.getTime();
  while (sup.getTime() < t0 + 1.2) {
    if (!probe.run(sup.getBasicTimeStep() / 1000)) break;
    lowest = std::fmin(lowest, probe.value("battery"));
  }
  const double atSpeed = probe.value("battery");
  double run[3];
  for (int i = 0; i < 3; i++) run[i] = robots[i]->getPosition()[0] - x0[i];
  // At rest each of the 4 motors is a resistor: V_nom / I_stall, seen by the battery / duty^2.
  const double R = fieldOf(weak, "batteryResistance")->getSFFloat();
  const double load = 4 * 0.8 * 0.8 * fieldOf(weak, "motorStallCurrent")->getSFFloat() /
                      fieldOf(weak, "motorNominalVoltage")->getSFFloat();
  const double want = full / (1 + R * load);
  info("weak battery: %.2f V at rest, %.2f V pushing off (Ohm: %.2f V), %.2f V at speed", open, lowest, want, atSpeed);
  info("forward: ideal %.3f m, weak battery %.3f m, uneven %.3f m; turned %.1f and %.1f deg", run[0], run[1], run[2],
       yawDeg(ideal), yawDeg(uneven));
  check(std::fabs(lowest - want) < 0.25, "pushing off: %.2f V, Ohm's law gives %.2f V", lowest, want);
  check(atSpeed > lowest + 0.5, "the voltage does not come back at speed: %.2f V", atSpeed);
  check(run[0] > 1.0 && run[1] < 0.98 * run[0], "the weak battery does not slow the robot: %.3f m against %.3f m",
        run[1], run[0]);
  check(std::fabs(yawDeg(ideal)) < 2, "the ideal robot turned %.1f deg", yawDeg(ideal));
  check(std::fabs(yawDeg(uneven)) > 5, "the uneven robot goes straight (%.1f deg)", yawDeg(uneven));

  // Braking with full reverse duty, from the speed reached: scripts/design.py promises it.
  const double before = ideal->getPosition()[0], speed = ideal->getVelocity()[0];
  const char back[] = "mix -1 0 0 1";
  tx->setChannel(1);
  tx->send(back, sizeof back);
  while (ideal->getVelocity()[0] > 0 && sup.getTime() < t0 + 3)
    if (!probe.run(sup.getBasicTimeStep() / 1000)) break;
  const double brake = ideal->getPosition()[0] - before;
  info("ideal robot brakes from %.3f m/s in %.3f m", speed, brake);
  check(speed > 1.9 && brake > 0.30 && brake < 0.45, "brakes from %.3f m/s in %.3f m", speed, brake);
  return simtest::finish(sup, "test_electrics");
}
