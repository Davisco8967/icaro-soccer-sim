// Unit test for libraries/sim_models/battery.h (SPEC §4.2). Built by `make unit`.
#include "sim_models/battery.h"

#include <cassert>
#include <cmath>
#include <cstdio>

int main() {
  using simmodels::batteryVoltage;
  assert(batteryVoltage(12, 0, 600) == 12);
  assert(std::fabs(batteryVoltage(12.6, 0.1, 600) - 11.6) < 1e-12);  // 10 minutes at 0.1 V/min
  assert(batteryVoltage(1, 1, 3600) == 0);
  std::printf("PASS test_battery\n");
  return 0;
}
