// <util/delay.h> of avr-libc: libraries made for several boards (Adafruit_SSD1306) include it
// on the chips they do not know. The delays take the time of the simulation.
#ifndef ARDUINO_SIM_UTIL_DELAY_H
#define ARDUINO_SIM_UTIL_DELAY_H

#include "Arduino.h"

inline void _delay_us(double us) {
  if (us > 0) delayMicroseconds(static_cast<uint32_t>(us + 0.5));
}
inline void _delay_ms(double ms) { _delay_us(ms * 1000); }

#endif
