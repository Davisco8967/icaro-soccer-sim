// What scripts/parts.py computes must reach the physics engine (docs/ROADMAP.md fase 37). Two robots
// in free fall get the same torque about the vertical: they differ only in the izz of the body,
// so torque * time / spin differs by exactly that. The centre of mass of the whole robot
// is read back from Webots. Two more robots lean and are let go.
#include <webots/Supervisor.hpp>

#include <cmath>

#include "sim_test/sim_test.h"

using simtest::check;
using simtest::fieldOf;
using simtest::info;

int main() {
  webots::Supervisor sup;
  const int step = static_cast<int>(sup.getBasicTimeStep());
  webots::Node *bots[2] = {sup.getFromDef("LIGHT"), sup.getFromDef("HEAVY")};
  sup.step(step);
  const double *com = bots[0]->getCenterOfMass();
  const double *at = bots[0]->getPosition();
  const double x = com[0] - at[0], y = com[1] - at[1];
  const double torque[3] = {0, 0, 0.05};
  // The first torque acts one step late: the spin is measured from the step `from` on.
  const int from = 5, n = 30;
  double start[2] = {0, 0};
  for (int i = 0; i < n; i++) {
    if (i == from)
      for (int k = 0; k < 2; k++) start[k] = bots[k]->getVelocity()[5];
    for (webots::Node *b : bots) b->addTorque(torque, false);
    sup.step(step);
  }
  double izz[2];
  for (int i = 0; i < 2; i++) izz[i] = torque[2] * (n - from) * step / 1000.0 / (bots[i]->getVelocity()[5] - start[i]);
  const double want = fieldOf(bots[1], "bodyInertia")->getMFFloat(2) - fieldOf(bots[0], "bodyInertia")->getMFFloat(2);
  info("centre of mass %.4f %.4f m; izz of the whole robots %.5f and %.5f kg m^2", x, y, izz[0], izz[1]);
  check(std::fabs(izz[1] - izz[0] - want) < 0.05 * want, "izz differs by %.5f, expected %.5f", izz[1] - izz[0], want);
  // The body has most of the mass; wheels, kicker and dribbler pull towards their own places.
  check(x > 0.01 && x < 0.03 && y < -0.005 && y > -0.012, "centre of mass at %.4f %.4f m", x, y);

  // Let go leaning by 55 degrees: with the high centre of mass the edge of the body tips at about
  // 43, so that robot falls over; the low one comes back.
  while (sup.getTime() < 2 && sup.step(step) != -1) {
  }
  const double tall = sup.getFromDef("TALL")->getOrientation()[8], low = sup.getFromDef("LOW")->getOrientation()[8];
  info("upright (1 = standing): high centre of mass %.2f, low %.2f", tall, low);
  check(tall < 0.5, "the robot with the high centre of mass did not fall over: %.2f", tall);
  check(low > 0.98, "the robot with the low centre of mass does not stand: %.2f", low);
  return simtest::finish(sup, "test_parts");
}
