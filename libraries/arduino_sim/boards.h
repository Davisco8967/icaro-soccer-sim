// Boards the simulated Arduino core can be (docs/TEENSY_VIRTUALE.md §3.1). The board is a
// build choice, as on the real hardware: -DARDUINO_SIM_BOARD_TEENSY41 (or _TEENSY40)
// selects the macros of the real build (core_macros.h: TEENSYDUINO, ARDUINO_TEENSY41,
// __IMXRT1062__, F_CPU), the pin names (A0...) and the table of the board: pins, resolutions, serial ports, EEPROM
// and the CPU time of every core call. With a real board loop() runs continuously and the
// calls cost time; without one, the "generic" core of the icaro_hal examples: calls cost
// nothing and loop() runs once per simulation step.
// A new board = one more table here and its macros, or a microcontroller of componenti/
// (scripts/components.py writes its table into boards_custom.h). Pure C++, never includes Webots.
#ifndef ARDUINO_SIM_BOARDS_H
#define ARDUINO_SIM_BOARDS_H

#include <stdint.h>

#include <initializer_list>

#include "core_macros.h"

#ifdef ARDUINO_SIM_TEENSY4
#define F_CPU_ACTUAL F_CPU
#define F_BUS_ACTUAL 150000000
#endif

#if defined(ARDUINO_SIM_CUSTOM_BOARD)
// NUM_DIGITAL_PINS, NUM_ANALOG_INPUTS and PIN_A<n> come from boards_custom.h.
#elif defined(ARDUINO_SIM_BOARD_TEENSY41)
#define NUM_DIGITAL_PINS 55
#define NUM_ANALOG_INPUTS 18
#elif defined(ARDUINO_SIM_BOARD_TEENSY40)
#define NUM_DIGITAL_PINS 40
#define NUM_ANALOG_INPUTS 14
#else
#define NUM_DIGITAL_PINS 64
#define NUM_ANALOG_INPUTS 16
#endif
#define CORE_NUM_DIGITAL NUM_DIGITAL_PINS
#define CORE_NUM_INTERRUPT NUM_DIGITAL_PINS
#define CORE_NUM_ANALOG NUM_ANALOG_INPUTS
#ifdef ARDUINO_SIM_CUSTOM_BOARD
#define LED_BUILTIN ARDUINO_SIM_LED_BUILTIN
#define CORE_LED0_PIN ARDUINO_SIM_LED_BUILTIN
#else
#define LED_BUILTIN 13
#define CORE_LED0_PIN 13
#endif

// Analog pin names: A0-A13 are pins 14-27 on every board here; A14-A17 are 38-41 on the
// Teensy 4.1; the generic board goes on with 28, 29. A microcontroller of componenti/ has
// its own (boards_custom.h).
#ifdef ARDUINO_SIM_CUSTOM_BOARD
ARDUINO_SIM_CUSTOM_ANALOG_NAMES
#else
#define PIN_A0 (14)
#define PIN_A1 (15)
#define PIN_A2 (16)
#define PIN_A3 (17)
#define PIN_A4 (18)
#define PIN_A5 (19)
#define PIN_A6 (20)
#define PIN_A7 (21)
#define PIN_A8 (22)
#define PIN_A9 (23)
#define PIN_A10 (24)
#define PIN_A11 (25)
#define PIN_A12 (26)
#define PIN_A13 (27)
#if defined(ARDUINO_SIM_BOARD_TEENSY41)
#define PIN_A14 (38)
#define PIN_A15 (39)
#define PIN_A16 (40)
#define PIN_A17 (41)
#elif !defined(ARDUINO_SIM_BOARD_TEENSY40)
#define PIN_A14 (28)
#define PIN_A15 (29)
#endif

static const uint8_t A0 = PIN_A0, A1 = PIN_A1, A2 = PIN_A2, A3 = PIN_A3, A4 = PIN_A4, A5 = PIN_A5, A6 = PIN_A6,
                     A7 = PIN_A7, A8 = PIN_A8, A9 = PIN_A9, A10 = PIN_A10, A11 = PIN_A11, A12 = PIN_A12,
                     A13 = PIN_A13;
#ifdef PIN_A14
static const uint8_t A14 = PIN_A14, A15 = PIN_A15;
#endif
#ifdef PIN_A16
static const uint8_t A16 = PIN_A16, A17 = PIN_A17;
#endif
#endif  // ARDUINO_SIM_CUSTOM_BOARD

namespace arduinosim {

// CPU time of the calls to the core, in nanoseconds. Estimates from the PJRC documentation
// and forum measurements; sketches/misura_tempi measures them on the real Teensy and
// docs/TARATURA.md "Tempi del Teensy" says how to copy them here.
struct CpuCosts {
  uint32_t pinModeNs, digitalReadNs, digitalWriteNs, fastPinNs, analogReadNs, analogWriteNs, microsNs, millisNs,
      serialByteNs, yieldNs, interruptNs;
};

namespace imxrt1062 {  // Teensy 4.0 and 4.1 at 600 MHz
constexpr uint32_t pinModeNs = 100;       // [knob] pinMode().
constexpr uint32_t digitalReadNs = 20;    // [knob] digitalRead() with a pin known only at run time.
constexpr uint32_t digitalWriteNs = 20;   // [knob] digitalWrite() with a pin known only at run time.
constexpr uint32_t fastPinNs = 5;         // [knob] digitalReadFast()/digitalWriteFast() with a constant pin.
constexpr uint32_t analogReadNs = 5000;   // [knob] analogRead() at the default resolution and averaging.
constexpr uint32_t analogWriteNs = 500;   // [knob] analogWrite().
constexpr uint32_t microsNs = 30;         // [knob] micros().
constexpr uint32_t millisNs = 10;         // [knob] millis().
constexpr uint32_t serialByteNs = 50;     // [knob] one byte printed on Serial (USB) or SerialN.
constexpr uint32_t yieldNs = 100;         // [knob] yield(), also run after every loop().
constexpr uint32_t interruptNs = 150;     // [knob] entering and leaving an interrupt handler.
}  // namespace imxrt1062

// SDA/SCL pins of an I2C bus: Wire (wire 0), Wire1, Wire2. The first pair of a bus is the
// one begin() uses; the others are the alternatives of setSDA()/setSCL(). From the Wire
// library of Teensyduino (WireIMXRT.cpp).
struct I2cPins {
  int wire, sda, scl;
};

struct BoardInfo {
  const char *id;     // as in the FQBN: "teensy41"
  const char *title;  // "Teensy 4.1"
  bool real;          // CPU time and loop() run continuously
  int digitalPins;
  const uint8_t *analogPins;  // A0, A1... as pin numbers
  int analogCount;
  uint64_t pwmPins;  // bit p: pin p has PWM
  int analogReadBits, analogWriteBits, analogReadAveraging;
  double vref;  // volts at full scale of analogRead
  int serialPorts;
  int eepromBytes;
  CpuCosts costs;
  const I2cPins *i2c;
  int i2cCount;
};

namespace boarddetail {
constexpr uint64_t bits(std::initializer_list<int> pins) {
  uint64_t m = 0;
  for (int p : pins) m |= 1ULL << p;
  return m;
}
constexpr uint64_t range(int a, int b) {
  uint64_t m = 0;
  for (int p = a; p <= b; p++) m |= 1ULL << p;
  return m;
}
constexpr CpuCosts kImxrt1062 = {imxrt1062::pinModeNs,     imxrt1062::digitalReadNs, imxrt1062::digitalWriteNs,
                                 imxrt1062::fastPinNs,     imxrt1062::analogReadNs,  imxrt1062::analogWriteNs,
                                 imxrt1062::microsNs,      imxrt1062::millisNs,      imxrt1062::serialByteNs,
                                 imxrt1062::yieldNs,       imxrt1062::interruptNs};
constexpr CpuCosts kFree = {0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0};
}  // namespace boarddetail

// The board this program is built for.
inline const BoardInfo &board() {
  using namespace boarddetail;
#if defined(ARDUINO_SIM_CUSTOM_BOARD)
  ARDUINO_SIM_CUSTOM_BOARD_TABLE
#elif defined(ARDUINO_SIM_BOARD_TEENSY41)
  static const uint8_t analog[] = {14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 38, 39, 40, 41};
  static const I2cPins i2c[] = {{0, 18, 19}, {1, 17, 16}, {1, 44, 45}, {2, 25, 24}};
  static const BoardInfo b = {"teensy41", "Teensy 4.1", true, 55, analog, 18,
                              range(0, 15) | bits({18, 19, 22, 23, 24, 25, 28, 29, 33, 36, 37, 51, 54}) | range(42, 47),
                              10, 8, 4, 3.3, 8, 4284, kImxrt1062, i2c, 4};
#elif defined(ARDUINO_SIM_BOARD_TEENSY40)
  static const uint8_t analog[] = {14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27};
  static const I2cPins i2c[] = {{0, 18, 19}, {1, 17, 16}, {1, 36, 37}, {2, 25, 24}};
  static const BoardInfo b = {"teensy40", "Teensy 4.0", true, 40, analog, 14,
                              range(0, 15) | bits({18, 19, 22, 23, 24, 25, 28, 29, 33}) | range(34, 39),
                              10, 8, 4, 3.3, 7, 1080, kImxrt1062, i2c, 4};
#else
  static const uint8_t analog[] = {14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29};
  static const I2cPins i2c[] = {{0, 18, 19}, {1, 17, 16}, {2, 25, 24}};
  static const BoardInfo b = {"generic", "generica", false, 64, analog, 16, ~0ULL, 10, 8, 1, 3.3, 8, 4096, kFree, i2c, 3};
#endif
  return b;
}

// Wire bus (0 = Wire, 1 = Wire1...) whose SDA/SCL can be these two pins, or -1.
inline int i2cWireOf(int sda, int scl) {
  for (int k = 0; k < board().i2cCount; k++)
    if (board().i2c[k].sda == sda && board().i2c[k].scl == scl) return board().i2c[k].wire;
  return -1;
}

// Pin of analog input n (A<n>), or -1.
inline int analogInputPin(int n) { return n >= 0 && n < board().analogCount ? board().analogPins[n] : -1; }

// Analog input number of a pin (A<n> -> n), or -1 if the pin has no analog input.
inline int pinAnalogInput(int pin) {
  for (int n = 0; n < board().analogCount; n++)
    if (board().analogPins[n] == pin) return n;
  return -1;
}

}  // namespace arduinosim

#define digitalPinToInterrupt(p) (((p) >= 0 && (p) < NUM_DIGITAL_PINS) ? (p) : -1)
#define digitalPinHasPWM(p) ((p) >= 0 && (p) < 64 && ((::arduinosim::board().pwmPins >> (p)) & 1))
#define analogInputToDigitalPin(n) (::arduinosim::analogInputPin(n))

#endif
