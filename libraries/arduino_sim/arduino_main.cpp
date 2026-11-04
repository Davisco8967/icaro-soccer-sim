// main() of a sketch in the simulator (docs/SPEC.md §5): halBegin(), setup() once,
// then loop() over and over. A loop() that does not advance time itself (delay,
// halStep) takes one simulation step, so the sketch runs once per basicTimeStep at
// most.
#include "Arduino.h"
#include "icaro_hal.h"

namespace arduinosim {
void setStepUs(uint32_t us);
}

int main() {
  halBegin();
  arduinosim::setStepUs(halMicros() > 0 ? halMicros() : 4000);  // halBegin() ran exactly one step
  setup();
  for (;;) {
    const uint32_t before = halMicros();
    loop();
    if (halMicros() == before) halStep();
  }
}
