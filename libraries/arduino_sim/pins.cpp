// Pin functions of the simulated core (docs/TEENSY_VIRTUALE.md §3.2-3.4): modes, digital and
// analog reads and writes, pulseIn, tone, Servo pulses and pin interrupts, on top of the
// PinBus of the robot (wired_robot.cpp in the simulator). Every call costs the CPU time of
// the board (boards.h). Never includes Webots.
#include <algorithm>
#include <vector>

#include "Arduino.h"
#include "Servo.h"
#include "arduino_sim/pin_bus.h"

namespace {

using arduinosim::kMaxPins;
using arduinosim::kNever;
using arduinosim::PinMode;
using arduinosim::PinOutput;

struct PinState {
  PinOutput out;
  void (*isr)() = nullptr;
  int isrMode = 0;
  int lastLevel = 0;
  bool pending = false;
  uint64_t toneEnd = kNever;
};

PinState pins[kMaxPins];
std::vector<int> watched;  // pins with an interrupt handler
std::vector<int> toning;   // pins with a timed tone()
unsigned readBits = 0, writeBits = 0, averaging = 0;

const arduinosim::BoardInfo &board() { return arduinosim::board(); }

bool valid(int pin) { return pin >= 0 && pin < board().digitalPins && pin < kMaxPins; }

void initResolutions() {
  if (readBits) return;
  readBits = static_cast<unsigned>(board().analogReadBits);
  writeBits = static_cast<unsigned>(board().analogWriteBits);
  averaging = static_cast<unsigned>(board().analogReadAveraging);
}

void notify(int pin) {
  if (arduinosim::PinBus *bus = arduinosim::pinBus()) bus->output(pin, pins[pin].out, arduinosim::nowNs());
}

int levelAt(int pin, uint64_t t) {
  const PinState &s = pins[pin];
  if (s.out.driving()) return s.out.duty >= 0 ? (s.out.duty >= 0.5 ? 1 : 0) : s.out.level;
  arduinosim::PinBus *bus = arduinosim::pinBus();
  const int v = bus ? bus->level(pin, t) : -1;
  if (v >= 0) return v;
  if (s.out.mode == PinMode::OutputOpenDrain || s.out.mode == PinMode::InputPullup) return 1;
  return 0;  // pull-down, or the keeper of a floating input
}

uint64_t nextChange(int pin, uint64_t t) {
  if (pins[pin].out.driving()) return kNever;
  arduinosim::PinBus *bus = arduinosim::pinBus();
  return bus ? bus->nextChange(pin, t) : kNever;
}

bool interruptMatches(int mode, int level) {
  switch (mode) {
    case CHANGE:
      return true;
    case RISING:
    case HIGH:
      return level == 1;
    case FALLING:
    case LOW:
      return level == 0;
    default:
      return false;
  }
}

void addTo(std::vector<int> &v, int pin) {
  if (std::find(v.begin(), v.end(), pin) == v.end()) v.push_back(pin);
}

void removeFrom(std::vector<int> &v, int pin) { v.erase(std::remove(v.begin(), v.end(), pin), v.end()); }

void setTone(int pin, double hz, uint64_t end) {
  PinState &s = pins[pin];
  s.out.toneHz = hz;
  s.toneEnd = end;
  if (hz > 0 && !s.out.driving()) s.out.mode = PinMode::Output;
  if (end != kNever) {
    addTo(toning, pin);
  } else {
    removeFrom(toning, pin);
  }
  notify(pin);
}

void write(int pin, int val, uint32_t cost) {
  if (!valid(pin)) return;
  PinState &s = pins[pin];
  if (s.out.driving() || s.out.mode == PinMode::OutputOpenDrain) {
    s.out.level = val ? 1 : 0;
    s.out.duty = -1;
  } else {
    // Teensy: writing an input switches its pull-up on (HIGH) or off (LOW).
    s.out.mode = val ? PinMode::InputPullup : PinMode::Input;
  }
  notify(pin);
  arduinosim::spendCall(cost);
}

int read(int pin, uint32_t cost) {
  if (!valid(pin)) return 0;
  const int v = levelAt(pin, arduinosim::nowNs());
  arduinosim::spendCall(cost);
  return v;
}

// Waits while the pin reads `level`, at most until `limit`; false if the time ran out.
bool waitWhile(int pin, int level, uint64_t limit) {
  for (;;) {
    const uint64_t now = arduinosim::nowNs();
    if (levelAt(pin, now) != level) return true;
    if (now >= limit) return false;
    // Inputs are known until the end of the simulation step: look again after it.
    uint64_t target = std::min(nextChange(pin, now), limit);
    target = std::min(target, now + arduinosim::untilStepNs());
    arduinosim::spend(target - now);
  }
}

uint32_t pulse(uint8_t pin, uint8_t state, uint32_t timeoutUs) {
  if (!valid(pin)) return 0;
  const int level = state ? 1 : 0;
  const uint64_t timeout = static_cast<uint64_t>(timeoutUs) * 1000;
  // As the Teensy 4 core: each of the three waits has its own timeout.
  if (!waitWhile(pin, level, arduinosim::nowNs() + timeout)) return 0;      // previous pulse ends
  if (!waitWhile(pin, 1 - level, arduinosim::nowNs() + timeout)) return 0;  // pulse starts
  const uint64_t start = arduinosim::nowNs();
  if (!waitWhile(pin, level, start + timeout)) return 0;  // pulse ends
  return static_cast<uint32_t>(arduinosim::nowNs() / 1000 - start / 1000);
}

}  // namespace

// ---- Modes, digital --------------------------------------------------------------
void pinMode(uint8_t pin, uint8_t mode) {
  if (!valid(pin)) return;
  PinState &s = pins[pin];
  switch (mode) {
    case OUTPUT:
      s.out.mode = PinMode::Output;
      break;
    case INPUT_PULLUP:
      s.out.mode = PinMode::InputPullup;
      break;
    case INPUT_PULLDOWN:
      s.out.mode = PinMode::InputPulldown;
      break;
    case OUTPUT_OPENDRAIN:
      s.out.mode = PinMode::OutputOpenDrain;
      break;
    case INPUT_DISABLE:
      s.out.mode = PinMode::Disabled;
      break;
    default:
      s.out.mode = PinMode::Input;
  }
  if (s.out.mode != PinMode::Output) {
    s.out.duty = -1;
    s.out.servoUs = 0;
  }
  notify(pin);
  arduinosim::spendCall(board().costs.pinModeNs);
}

void digitalWrite(uint8_t pin, uint8_t val) { write(pin, val, board().costs.digitalWriteNs); }

int digitalRead(uint8_t pin) { return read(pin, board().costs.digitalReadNs); }

void digitalToggle(uint8_t pin) {
  if (valid(pin)) write(pin, pins[pin].out.level ? 0 : 1, board().costs.digitalWriteNs);
}

void digitalWriteFast(uint8_t pin, uint8_t val) { write(pin, val, board().costs.fastPinNs); }

uint8_t digitalReadFast(uint8_t pin) { return static_cast<uint8_t>(read(pin, board().costs.fastPinNs)); }

void digitalToggleFast(uint8_t pin) {
  if (valid(pin)) write(pin, pins[pin].out.level ? 0 : 1, board().costs.fastPinNs);
}

// ---- Analog ----------------------------------------------------------------------
int analogRead(uint8_t pin) {
  initResolutions();
  int p = pin;
  // Teensy: analogRead(0) is A0, as on the Arduino boards.
  if (arduinosim::pinAnalogInput(p) < 0) p = arduinosim::analogInputPin(p);
  if (p < 0 || !valid(p)) return 0;
  const PinState &s = pins[p];
  double v = -1;
  if (s.out.driving()) {
    v = s.out.mean();
  } else if (arduinosim::PinBus *bus = arduinosim::pinBus()) {
    v = bus->analog(p, arduinosim::nowNs());
  }
  if (v < 0) v = s.out.mode == PinMode::InputPullup ? 1 : 0;
  v = std::min(1.0, std::max(0.0, v));
  const long top = (1L << readBits) - 1;
  const int raw = static_cast<int>(v * top + 0.5);
  const unsigned base = std::max(1, board().analogReadAveraging);
  arduinosim::spendCall(static_cast<uint32_t>(static_cast<uint64_t>(board().costs.analogReadNs) * averaging / base));
  return raw;
}

void analogReadResolution(unsigned int bits) {
  initResolutions();
  readBits = std::min(std::max(bits, 1u), board().real ? 12u : 16u);
}

void analogReadAveraging(unsigned int num) {
  initResolutions();
  averaging = std::max(num, 1u);
}

void analogReference(uint8_t) {}

void analogWrite(uint8_t pin, int val) {
  initResolutions();
  if (!valid(pin)) return;
  PinState &s = pins[pin];
  const long full = 1L << writeBits;
  if (!digitalPinHasPWM(pin)) {
    // No PWM on this pin: the Teensy core writes HIGH above half scale.
    s.out.mode = PinMode::Output;
    write(pin, val > full / 2 ? 1 : 0, board().costs.analogWriteNs);
    return;
  }
  s.out.mode = PinMode::Output;
  // Teensy: duty = val / 2^bits (256 is fully on at 8 bits); the AVR way on the generic board.
  const double duty = static_cast<double>(val) / static_cast<double>(board().real ? full : full - 1);
  s.out.duty = std::min(1.0, std::max(0.0, duty));
  s.out.level = s.out.duty >= 1 ? 1 : 0;
  notify(pin);
  arduinosim::spendCall(board().costs.analogWriteNs);
}

uint32_t analogWriteResolution(uint32_t bits) {
  initResolutions();
  const uint32_t previous = writeBits;
  writeBits = std::min<uint32_t>(std::max<uint32_t>(bits, 1), 16);
  return previous;
}

void analogWriteFrequency(uint8_t pin, float frequency) {
  if (!valid(pin)) return;
  pins[pin].out.pwmHz = frequency;
  notify(pin);
}

// ---- Pulses, shift registers, tone ---------------------------------------------------
uint32_t pulseIn(uint8_t pin, uint8_t state, uint32_t timeout) { return pulse(pin, state, timeout); }

uint32_t pulseInLong(uint8_t pin, uint8_t state, uint32_t timeout) { return pulse(pin, state, timeout); }

void shiftOut(uint8_t dataPin, uint8_t clockPin, uint8_t bitOrder, uint8_t value) {
  for (int i = 0; i < 8; i++) {
    const int b = bitOrder == LSBFIRST ? i : 7 - i;
    digitalWrite(dataPin, (value >> b) & 1);
    digitalWrite(clockPin, HIGH);
    digitalWrite(clockPin, LOW);
  }
}

uint8_t shiftIn(uint8_t dataPin, uint8_t clockPin, uint8_t bitOrder) {
  uint8_t value = 0;
  for (int i = 0; i < 8; i++) {
    digitalWrite(clockPin, HIGH);
    const int b = bitOrder == LSBFIRST ? i : 7 - i;
    value |= static_cast<uint8_t>(digitalRead(dataPin) << b);
    digitalWrite(clockPin, LOW);
  }
  return value;
}

void tone(uint8_t pin, uint16_t frequency, uint32_t duration) {
  if (!valid(pin)) return;
  setTone(pin, frequency, duration ? arduinosim::nowNs() + static_cast<uint64_t>(duration) * 1000000 : kNever);
}

void noTone(uint8_t pin) {
  if (valid(pin)) setTone(pin, 0, kNever);
}

void arduinosim::servoPulse(int pin, int us) {
  if (!valid(pin)) return;
  pins[pin].out.servoUs = us > 0 ? us : 0;
  if (us > 0) pins[pin].out.mode = PinMode::Output;
  notify(pin);
}

// ---- Interrupts --------------------------------------------------------------------
void attachInterrupt(uint8_t pin, void (*function)(void), int mode) {
  if (!valid(pin) || !function) return;
  PinState &s = pins[pin];
  s.isr = function;
  s.isrMode = mode;
  s.lastLevel = levelAt(pin, arduinosim::nowNs());
  s.pending = (mode == LOW && s.lastLevel == 0) || (mode == HIGH && s.lastLevel == 1);
  addTo(watched, pin);
}

void detachInterrupt(uint8_t pin) {
  if (!valid(pin)) return;
  pins[pin].isr = nullptr;
  pins[pin].pending = false;
  removeFrom(watched, pin);
}

namespace arduinosim {

uint64_t pinsNextEventNs(uint64_t now) {
  uint64_t next = kNever;
  for (int p : watched) next = std::min(next, nextChange(p, now));
  for (int p : toning) next = std::min(next, pins[p].toneEnd);
  return next;
}

void pinsLatch(uint64_t now) {
  for (size_t i = 0; i < toning.size();) {
    const int p = toning[i];
    if (pins[p].toneEnd <= now) {
      setTone(p, 0, kNever);  // removes it from `toning`
    } else {
      i++;
    }
  }
  for (int p : watched) {
    PinState &s = pins[p];
    const int level = levelAt(p, now);
    if (level == s.lastLevel) continue;
    s.lastLevel = level;
    if (interruptMatches(s.isrMode, level)) s.pending = true;
  }
}

void pinsRunPending(const std::function<void(void (*)())> &run) {
  for (size_t i = 0; i < watched.size(); i++) {
    PinState &s = pins[watched[i]];
    if (!s.pending || !s.isr) continue;
    s.pending = false;
    run(s.isr);
  }
}

void pinsStepped(uint64_t) {}

}  // namespace arduinosim
