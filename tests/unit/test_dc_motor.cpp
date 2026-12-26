// Unit test for libraries/sim_models/dc_motor.h (SPEC §4.1). Built by `make unit`.
#include "sim_models/dc_motor.h"
#include "sim_models/motor_gains.h"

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

static void testCurrent() {
  DcMotorParams p;
  assert(simmodels::dcMotorCurrent(p, 1, 0, 12) == 0);  // no stall current: not modelled
  p.stallCurrent = 4.9;
  assert(near(simmodels::dcMotorCurrent(p, 1, 0, 12), 4.9));
  assert(near(simmodels::dcMotorCurrent(p, 1, 76.4, 12), 0));
  // Half duty at rest: half the current in the motor, a quarter from the battery.
  assert(near(simmodels::dcMotorCurrent(p, -0.5, 0, 12), -2.45));
  assert(near(simmodels::dcMotorBatteryCurrent(p, -0.5, 0, 12), 1.225));
  DcMotorParams limited = p;
  limited.maxTorque = 0.098;
  assert(near(simmodels::dcMotorCurrent(limited, 1, 0, 12), 2.45));
}

static void testGains() {
  const DcMotorParams weak = simmodels::dcMotorWithGain(DcMotorParams(), 0.9);
  assert(near(dcMotorTorque(weak, 1, 0, 12), 0.9 * 0.196));
  assert(near(dcMotorFreeSpeed(weak, 1, 12), 0.9 * 76.4));
  using simmodels::motorGains;
  assert(motorGains(4, {}, 0, 1) == std::vector<double>(4, 1.0));
  assert((motorGains(3, {0.9, 1.1}, 0, 1) == std::vector<double>{0.9, 1.1, 1.0}));
  const std::vector<double> a = motorGains(4, {}, 0.05, 7);
  assert(a == motorGains(4, {}, 0.05, 7) && a != motorGains(4, {}, 0.05, 8));
  for (double g : a) assert(g != 1 && std::fabs(g - 1) <= 0.15);
}

int main() {
  testCurrent();
  testGains();
  testStallAndNoLoad();
  testBatteryAndClamp();
  testFriction();
  std::printf("PASS test_dc_motor\n");
  return 0;
}
