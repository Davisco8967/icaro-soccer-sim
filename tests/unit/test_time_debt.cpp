// Unit test for libraries/arduino_sim/time_debt.h (delayMicroseconds). Built by `make unit`.
#include "arduino_sim/time_debt.h"

#include <cassert>
#include <cstdio>

int main() {
  arduinosim::TimeDebt d;
  d.setStepUs(4000);
  int steps = 0;
  auto step = [&steps]() { steps++; };
  for (int i = 0; i < 39; i++) d.add(100, step);  // 3.9 ms: no step yet
  assert(steps == 0 && d.pendingUs() == 3900);
  d.add(100, step);
  assert(steps == 1 && d.pendingUs() == 0);
  d.add(9000, step);  // two steps and 1 ms pending
  assert(steps == 3 && d.pendingUs() == 1000);
  d.flushInto(step);  // a long delay starts on a fresh step
  assert(steps == 4 && d.pendingUs() == 0);
  d.flushInto(step);
  assert(steps == 4);
  // Nanoseconds: 200000 calls of 20 ns are one step.
  for (int i = 0; i < 199999; i++) d.addNs(20, step);
  assert(steps == 4 && d.pendingNs() == 3999980 && d.untilStepNs() == 20);
  d.addNs(20, step);
  assert(steps == 5 && d.pendingNs() == 0);
  std::printf("PASS test_time_debt\n");
  return 0;
}
