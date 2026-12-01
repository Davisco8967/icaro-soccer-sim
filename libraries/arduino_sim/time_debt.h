// Time the sketch spends between two simulation steps (delayMicroseconds, the CPU time of
// the core calls with a real board): it adds up here, in nanoseconds, and advances the
// simulation one step each time it reaches a whole step. micros() adds the pending part,
// so time still moves forward. Pure C++.
#ifndef ARDUINO_SIM_TIME_DEBT_H
#define ARDUINO_SIM_TIME_DEBT_H

#include <stdint.h>

namespace arduinosim {

class TimeDebt {
 public:
  void setStepUs(uint32_t us) { stepNs_ = static_cast<uint64_t>(us > 0 ? us : 1) * 1000; }
  uint32_t stepUs() const { return static_cast<uint32_t>(stepNs_ / 1000); }
  uint64_t stepNs() const { return stepNs_; }
  uint32_t pendingUs() const { return static_cast<uint32_t>(pendingNs_ / 1000); }
  uint64_t pendingNs() const { return pendingNs_; }
  // Time left before the next step.
  uint64_t untilStepNs() const { return stepNs_ - pendingNs_; }

  // Adds `us`; calls step() once per whole simulation step accumulated.
  template <typename Step>
  void add(uint32_t us, Step step) {
    addNs(static_cast<uint64_t>(us) * 1000, step);
  }

  template <typename Step>
  void addNs(uint64_t ns, Step step) {
    pendingNs_ += ns;
    while (pendingNs_ >= stepNs_) {
      pendingNs_ -= stepNs_;
      step();
    }
  }

  // Before a long delay: a pending part becomes one more step.
  template <typename Step>
  void flushInto(Step step) {
    if (pendingNs_ > 0) {
      pendingNs_ = 0;
      step();
    }
  }

 private:
  uint64_t stepNs_ = 4000000;
  uint64_t pendingNs_ = 0;
};

}  // namespace arduinosim

#endif
