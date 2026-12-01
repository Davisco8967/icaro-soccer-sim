// What is behind the pins of the simulated board (docs/TEENSY_VIRTUALE.md §3.2). The pin
// functions of the core (pins.cpp) ask a PinBus what the inputs see and tell it what the
// sketch drives; the simulator's bus is WiredRobot (wired_robot.h), unit tests may use
// their own. Times are nanoseconds of simulated time. Pure C++, never includes Webots.
#ifndef ARDUINO_SIM_PIN_BUS_H
#define ARDUINO_SIM_PIN_BUS_H

#include <stdint.h>

#include <functional>
#include <string>

namespace arduinosim {

constexpr uint64_t kNever = ~0ULL;
constexpr int kMaxPins = 64;

enum class PinMode : uint8_t { Input, Output, InputPullup, InputPulldown, OutputOpenDrain, Disabled };

// What the sketch does with a pin.
struct PinOutput {
  PinMode mode = PinMode::Input;
  int level = 0;      // last digitalWrite (an input: the pull-up it switched on)
  double duty = -1;   // analogWrite duty 0..1; -1 when the pin is driven by digitalWrite
  double pwmHz = 0;   // analogWriteFrequency
  int servoUs = 0;    // Servo pulse width, 0 = no pulses
  double toneHz = 0;  // tone(), 0 = silent

  bool driving() const { return mode == PinMode::Output || (mode == PinMode::OutputOpenDrain && level == 0); }
  // Mean level 0..1 the pin drives (PWM duty or digital level).
  double mean() const { return duty >= 0 ? duty : (level ? 1.0 : 0.0); }
};

class PinBus {
 public:
  virtual ~PinBus() {}
  // Level (0/1) something outside drives on the pin at time t; -1 if nothing does (the
  // pin then reads its pull-up or pull-down, LOW without one).
  virtual int level(int pin, uint64_t t) = 0;
  // Voltage on the pin as a fraction of the analog reference (0..1); <0 if nothing drives it.
  virtual double analog(int pin, uint64_t t) = 0;
  // First time after t when level() may change; kNever if not before the next step.
  virtual uint64_t nextChange(int pin, uint64_t t) = 0;
  // The sketch changed what it does with the pin (mode, level, PWM, servo, tone) at time t.
  virtual void output(int pin, const PinOutput &out, uint64_t t) = 0;
  // A simulation step has ended at time t: new sensor values, the next step starts.
  virtual void step(uint64_t t) = 0;
};

// ---- The core's own clock and interrupts (arduino_sim.cpp, pins.cpp) ----------------
// Simulated time now (ns): the last simulation step plus the time spent since.
uint64_t nowNs();
// The program spends `ns` (CPU time of a call, a delay, a wait): interrupts and timers
// that fall inside run on time, and the simulation steps when a whole step has passed.
void spend(uint64_t ns);
// CPU time of a core call on the board (nothing on the generic board).
void spendCall(uint32_t ns);
// One simulation step now; the time already spent stays pending (generic board: a loop()
// that did not advance time takes one step).
void stepNow();
// Time left before the next simulation step (inputs may change then).
uint64_t untilStepNs();
void setStepUs(uint32_t us);
bool inInterrupt();
void setPinBus(PinBus *bus);
PinBus *pinBus();
// File that keeps the EEPROM bytes ("" = only in memory).
void setEepromFile(const std::string &path);

// Pin interrupts and tones, for the clock (pins.cpp).
uint64_t pinsNextEventNs(uint64_t now);
void pinsLatch(uint64_t now);
void pinsRunPending(const std::function<void(void (*)())> &run);
void pinsStepped(uint64_t now);

}  // namespace arduinosim

#endif
