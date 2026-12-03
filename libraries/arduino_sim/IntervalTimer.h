// IntervalTimer of the Teensy core (docs/TEENSY_VIRTUALE.md §3.4): calls a function every
// `period` microseconds of simulated time, as an interrupt. Four timers at most, as the
// PIT of the Teensy 4. Implemented in arduino_sim.cpp. Never includes Webots.
#ifndef ARDUINO_SIM_INTERVAL_TIMER_H
#define ARDUINO_SIM_INTERVAL_TIMER_H

#include <stdint.h>

#include <functional>
#include <type_traits>

class IntervalTimer {
 public:
  IntervalTimer() {}
  ~IntervalTimer() { end(); }
  IntervalTimer(const IntervalTimer &) = delete;
  IntervalTimer &operator=(const IntervalTimer &) = delete;

  template <typename P, typename = typename std::enable_if<std::is_arithmetic<P>::value>::type>
  bool begin(std::function<void()> callback, P periodUs) {
    return start(std::move(callback), static_cast<double>(periodUs));
  }
  template <typename P, typename = typename std::enable_if<std::is_arithmetic<P>::value>::type>
  void update(P periodUs) {
    change(static_cast<double>(periodUs));
  }
  void end();
  void priority(uint8_t) {}

 private:
  bool start(std::function<void()> callback, double periodUs);
  void change(double periodUs);
  int slot_ = -1;
};

#endif
