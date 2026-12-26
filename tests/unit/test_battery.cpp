// Unit test for libraries/sim_models/battery.h (SPEC §4.2). Built by `make unit`.
#include "sim_models/battery.h"

#include <cassert>
#include <cmath>
#include <cstdio>
#include <initializer_list>

using simmodels::BatteryParams;
using simmodels::loadedVoltage;
using simmodels::openCircuitVoltage;

static bool near(double a, double b, double tol = 1e-9) { return std::fabs(a - b) <= tol; }

static void testCharge() {
  BatteryParams p;
  p.startVolts = 12.6;
  assert(openCircuitVoltage(p, 600, 5) == 12.6);  // no capacity: the charge does not count
  p.capacityAh = 2;
  assert(openCircuitVoltage(p, 0, 1) == 12.6);  // no empty voltage: flat until used up...
  assert(openCircuitVoltage(p, 0, 2) == 0);     // ...then nothing
  p.emptyVolts = 9.6;
  assert(near(openCircuitVoltage(p, 0, 1), 11.1));
  p.dropPerMinute = 0.1;
  assert(near(openCircuitVoltage(p, 600, 1), 10.1));
}

static void testSag() {
  const auto constant = [](double) { return 10.0; };
  assert(loadedVoltage(12, 0, constant) == 12);          // exactly: the defaults change nothing
  assert(near(loadedVoltage(12, 0.05, constant), 11.5, 1e-6));
  assert(near(loadedVoltage(12, 5, constant), 0, 1e-6));  // it cannot give that current
  // A 2 ohm load: a voltage divider, for any battery resistance.
  const auto resistor = [](double v) { return v / 2; };
  for (double r : {0.01, 0.5, 2.0, 20.0}) assert(near(loadedVoltage(12, r, resistor), 12 * 2 / (2 + r), 1e-6));
}

int main() {
  testCharge();
  testSag();
  using simmodels::batteryVoltage;
  assert(batteryVoltage(12, 0, 600) == 12);
  assert(std::fabs(batteryVoltage(12.6, 0.1, 600) - 11.6) < 1e-12);  // 10 minutes at 0.1 V/min
  assert(batteryVoltage(1, 1, 3600) == 0);
  std::printf("PASS test_battery\n");
  return 0;
}
