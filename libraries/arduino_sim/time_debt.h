// Short delays (delayMicroseconds) are shorter than a simulation step: they add up
// here and advance the simulation one step each time they reach a whole step.
// micros() adds the pending part, so time still moves forward. Pure C++.
#ifndef ARDUINO_SIM_TIME_DEBT_H
#define ARDUINO_SIM_TIME_DEBT_H

#include <stdint.h>

namespace arduinosim {

class TimeDebt {
 public:
  void setStepUs(uint32_t us) { step_ = us > 0 ? us : 1; }
  uint32_t stepUs() const { return step_; }
  uint32_t pendingUs() const { return pending_; }

  // Adds `us`; calls step() once per whole simulation step accumulated.
  template <typename Step>
  void add(uint32_t us, Step step) {
    pending_ += us;
    while (pending_ >= step_) {
      pending_ -= step_;
      step();
    }
  }

  // Before a long delay: a pending part becomes one more step.
  template <typename Step>
  void flushInto(Step step) {
    if (pending_ > 0) {
      pending_ = 0;
      step();
    }
  }

 private:
  uint32_t step_ = 4000;
  uint32_t pending_ = 0;
};

}  // namespace arduinosim

#endif
