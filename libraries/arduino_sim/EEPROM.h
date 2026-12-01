// EEPROM library (Arduino/Teensy API). The bytes stay in a file of the robot
// (logs/eeprom_<robot>.bin), from one run to the next, as on the real board; the size is
// the board's (Teensy 4.1: 4284 bytes). Implemented in arduino_sim.cpp. Never includes Webots.
#ifndef ARDUINO_SIM_EEPROM_H
#define ARDUINO_SIM_EEPROM_H

#include <stdint.h>
#include <string.h>

namespace arduinosim {
uint8_t eepromRead(int index);
void eepromWrite(int index, uint8_t value);
int eepromLength();
}  // namespace arduinosim

struct EERef {
  explicit EERef(int index) : index(index) {}
  uint8_t operator*() const { return arduinosim::eepromRead(index); }
  operator uint8_t() const { return **this; }
  EERef &operator=(uint8_t v) {
    arduinosim::eepromWrite(index, v);
    return *this;
  }
  EERef &operator=(const EERef &ref) { return *this = *ref; }
  EERef &operator+=(uint8_t v) { return *this = static_cast<uint8_t>(**this + v); }
  EERef &operator-=(uint8_t v) { return *this = static_cast<uint8_t>(**this - v); }
  EERef &operator|=(uint8_t v) { return *this = static_cast<uint8_t>(**this | v); }
  EERef &operator&=(uint8_t v) { return *this = static_cast<uint8_t>(**this & v); }
  EERef &operator++() { return *this += 1; }
  EERef &operator--() { return *this -= 1; }
  EERef &update(uint8_t v) { return v != **this ? *this = v : *this; }
  int index;
};

class EEPROMClass {
 public:
  uint8_t read(int index) { return arduinosim::eepromRead(index); }
  void write(int index, uint8_t value) { arduinosim::eepromWrite(index, value); }
  void update(int index, uint8_t value) {
    if (read(index) != value) write(index, value);
  }
  EERef operator[](int index) { return EERef(index); }
  uint16_t length() { return static_cast<uint16_t>(arduinosim::eepromLength()); }
  template <typename T>
  T &get(int index, T &t) {
    uint8_t *p = reinterpret_cast<uint8_t *>(&t);
    for (size_t i = 0; i < sizeof(T); i++) p[i] = read(index + static_cast<int>(i));
    return t;
  }
  template <typename T>
  const T &put(int index, const T &t) {
    const uint8_t *p = reinterpret_cast<const uint8_t *>(&t);
    for (size_t i = 0; i < sizeof(T); i++) update(index + static_cast<int>(i), p[i]);
    return t;
  }
  // ESP-style calls some shared code uses: no-ops on the Teensy.
  void begin(size_t = 0) {}
  bool commit() { return true; }
};

static EEPROMClass EEPROM __attribute__((unused));

#endif
