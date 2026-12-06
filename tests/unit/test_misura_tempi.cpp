// sketches/misura_tempi on the virtual Teensy 4.1 (docs/TARATURA.md "Tempi del Teensy"): the
// sketch that measures the cost of the core calls on the real Teensy must measure, in the
// simulator, the very table of boards.h (imxrt1062::*Ns). So the CPU time model and the
// measuring sketch check each other. A fake icaro_hal clock instead of Webots; no robot
// behind the pins. Built by `make unit`.
#define ARDUINO_SIM_BOARD_TEENSY41 1
#include "arduino_sim/arduino_sim.cpp"
#include "arduino_sim/pins.cpp"

#include <cassert>
#include <cmath>
#include <cstdio>
#include <cstring>

static uint32_t fakeUs = 0;
namespace icarohal {  // the namespace of icaro_hal.h in the simulator
void halStep() { fakeUs += 4000; }
uint32_t halMicros() { return fakeUs; }
}  // namespace icarohal

#include "../../sketches/misura_tempi/misura_tempi.ino"

int main() {
  setup();
  const arduinosim::CpuCosts &c = arduinosim::board().costs;
  const struct {
    const char *knob;
    uint32_t ns;
  } expected[] = {{"pinModeNs", c.pinModeNs},       {"digitalReadNs", c.digitalReadNs}, {"digitalWriteNs", c.digitalWriteNs},
                  {"fastPinNs", c.fastPinNs},       {"analogReadNs", c.analogReadNs},   {"analogWriteNs", c.analogWriteNs},
                  {"microsNs", c.microsNs},         {"millisNs", c.millisNs},           {"serialByteNs", c.serialByteNs},
                  {"yieldNs", c.yieldNs},           {"interruptNs", c.interruptNs}};
  const int n = static_cast<int>(sizeof expected / sizeof expected[0]);
  assert(resultCount == n);
  for (int i = 0; i < n; i++) {
    assert(std::strcmp(results[i].knob, expected[i].knob) == 0);
    // A cycle of the counter is 1.7 ns; over 2000 calls that is far below 0.5 ns.
    if (std::fabs(results[i].ns - expected[i].ns) > 0.5)
      std::fprintf(stderr, "%s: measured %.2f ns, boards.h says %u\n", results[i].knob, results[i].ns, expected[i].ns);
    assert(std::fabs(results[i].ns - expected[i].ns) <= 0.5);
  }
  std::printf("PASS test_misura_tempi\n");
  return 0;
}
