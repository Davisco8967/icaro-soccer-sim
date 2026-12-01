// Servo library (Arduino API): the pulse width goes to the pin, where the wiring decides
// what it drives (e.g. "dribbler = servo=36" for the ESC of the dribbler motor).
// Never includes Webots.
#ifndef ARDUINO_SIM_SERVO_H
#define ARDUINO_SIM_SERVO_H

#include <stdint.h>

#define MIN_PULSE_WIDTH 544
#define MAX_PULSE_WIDTH 2400
#define DEFAULT_PULSE_WIDTH 1500
#define REFRESH_INTERVAL 20000
#define INVALID_SERVO 255

namespace arduinosim {
void servoPulse(int pin, int us);  // 0 = no pulses (pins.cpp)
}

class Servo {
 public:
  uint8_t attach(int pin) { return attach(pin, MIN_PULSE_WIDTH, MAX_PULSE_WIDTH); }
  uint8_t attach(int pin, int minUs, int maxUs) {
    if (pin < 0) return INVALID_SERVO;
    if (pin_ >= 0 && pin_ != pin) detach();
    pin_ = pin;
    min_ = minUs;
    max_ = maxUs > minUs ? maxUs : minUs + 1;
    arduinosim::servoPulse(pin_, us_);
    return static_cast<uint8_t>(pin);
  }
  void detach() {
    if (pin_ >= 0) arduinosim::servoPulse(pin_, 0);
    pin_ = -1;
  }
  // Below MIN_PULSE_WIDTH an angle 0-180, otherwise microseconds (as the Arduino library).
  void write(int value) {
    if (value < MIN_PULSE_WIDTH) {
      if (value < 0) value = 0;
      if (value > 180) value = 180;
      value = min_ + static_cast<int>((static_cast<long>(max_ - min_) * value + 90) / 180);
    }
    writeMicroseconds(value);
  }
  void writeMicroseconds(int us) {
    us_ = us < min_ ? min_ : (us > max_ ? max_ : us);
    if (pin_ >= 0) arduinosim::servoPulse(pin_, us_);
  }
  int read() const { return static_cast<int>((static_cast<long>(us_ - min_) * 180 + (max_ - min_) / 2) / (max_ - min_)); }
  int readMicroseconds() const { return us_; }
  bool attached() const { return pin_ >= 0; }

 private:
  int pin_ = -1, min_ = MIN_PULSE_WIDTH, max_ = MAX_PULSE_WIDTH, us_ = DEFAULT_PULSE_WIDTH;
};

#endif
