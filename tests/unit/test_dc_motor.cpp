// Unit test for libraries/sim_models/dc_motor.h (SPEC §4.1). Built by `make unit`.
#include "sim_models/dc_motor.h"

#include <cassert>
#include <cmath>
#include <cstdio>

using simmodels::DcMotorParams;
using simmodels::dcMotorFreeSpeed;
using simmodels::dcMotorTorque;

static bool near(double a, double b, double tol = 1e-9) { return std::fabs(a - b) <= tol; }

static void testStallAndNoLoad() {
  const DcMotorParams p;  // ServoCity 638260 defaults
  assert(near(dcMotorTorque(p, 1, 0, 12), 0.196));
  assert(near(dcMotorTorque(p, -1, 0, 12), -0.196));
  assert(near(dcMotorTorque(p, 1, 76.4, 12), 0));
  assert(near(dcMotorTorque(p, 0.5, 0, 12), 0.098));
  assert(near(dcMotorTorque(p, 0.5, 38.2, 12), 0));
  // Back-EMF brakes a spinning wheel at duty 0.
  assert(dcMotorTorque(p, 0, 20, 12) < 0);
  assert(near(dcMotorTorque(p, 0, 20, 12), -0.196 / 76.4 * 20));
}

static void testBatteryAndClamp() {
  const DcMotorParams p;
  assert(near(dcMotorTorque(p, 1, 0, 6), 0.098));       // half voltage, half torque
  assert(near(dcMotorTorque(p, 2, 0, 12), 0.196));      // duty clamped to 1
  assert(near(dcMotorTorque(p, -3, 0, 12), -0.196));
  // Reversing at full speed: 2 x stall, cut by the driver limit.
  DcMotorParams limited = p;
  limited.maxTorque = 0.3;
  assert(near(dcMotorTorque(limited, -1, 76.4, 12), -0.3));
  assert(near(dcMotorTorque(limited, 1, -76.4, 12), 0.3));
}

static void testFriction() {
  DcMotorParams p;
  p.frictionTorque = 0.01;
  assert(near(dcMotorTorque(p, 0.04, 0, 12), 0));              // 0.00784 < friction: stays still
  assert(near(dcMotorTorque(p, 0.5, 0, 12), 0.098 - 0.01));    // starts, minus friction
  assert(near(dcMotorTorque(p, 0, 10, 12), -0.196 / 76.4 * 10 - 0.01));
  assert(near(dcMotorTorque(p, 0, -10, 12), 0.196 / 76.4 * 10 + 0.01));
  // Free speed is where the torque is zero.
  const double w = dcMotorFreeSpeed(p, 0.5, 12);
  assert(near(dcMotorTorque(p, 0.5, w, 12), 0, 1e-12));
  assert(near(dcMotorFreeSpeed(p, 0.04, 12), 0));
  assert(near(dcMotorFreeSpeed(DcMotorParams(), -0.5, 12), -38.2));
}

int main() {
  testStallAndNoLoad();
  testBatteryAndClamp();
  testFriction();
  std::printf("PASS test_dc_motor\n");
  return 0;
}
