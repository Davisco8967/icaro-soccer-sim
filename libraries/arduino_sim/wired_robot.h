// The simulated robot seen from the pins of the board (docs/TEENSY_VIRTUALE.md §3.2-3.3):
// WiredRobot turns the wiring (sim_models/pin_wiring.h) into signals on the pins, from the
// robot's sensors, and turns what the sketch drives on the pins into commands. It talks to
// the robot only through RobotIo: in the simulator the icaro_hal functions
// (hal_robot_io.h), in the unit tests a fake. Pure C++, never includes Webots.
#ifndef ARDUINO_SIM_WIRED_ROBOT_H
#define ARDUINO_SIM_WIRED_ROBOT_H

#include <stdint.h>

#include <string>
#include <vector>

#include "arduino_sim/pin_bus.h"
#include "sim_models/pin_wiring.h"

namespace arduinosim {

// Signal models. The IR period is the ball's (SPEC §3: modulation 1.2 kHz, 833 µs).
constexpr uint64_t kIrPeriodNs = 833333;
constexpr double kSonarEchoDelayUs = 450;  // [knob] HC-SR04: end of the trigger pulse to the start of the echo.
constexpr double kSonarUsPerCm = 58.3;     // echo length per cm of distance (sound at 343 m/s, there and back).
constexpr double kButtonPressS = 0.2;      // [knob] how long the "start" button is pressed at each start.

// What the wiring needs from the robot (the icaro_hal.h functions, SPEC §5).
class RobotIo {
 public:
  virtual ~RobotIo() {}
  virtual int irCount() = 0;
  virtual double irPulseUs(int i) = 0;
  virtual int lineCount() = 0;
  virtual double lineRead(int i) = 0;  // 0..1023
  virtual int ultrasonicCount() = 0;
  virtual double ultrasonicCm(int i) = 0;
  virtual int motorCount() = 0;
  virtual void setMotor(int i, double duty) = 0;
  virtual int32_t encoderCount(int i) = 0;
  virtual bool ballInMouth() = 0;
  virtual double batteryVolts() = 0;
  virtual bool startSignal() = 0;
  virtual void kick(double power) = 0;
  virtual void setDribbler(double duty) = 0;
  virtual int ledCount() = 0;
  virtual void setLed(int i, bool on) = 0;
  virtual void tone(double hz) = 0;  // buzzer: tone() frequency, 1 = on without tone(), 0 = off
};

class WiredRobot : public PinBus {
 public:
  // `wiring`: lines separated by '\n' or '|'; `t`: simulated time now; `stepNs`: the
  // simulation step.
  WiredRobot(RobotIo &io, const std::string &wiring, uint64_t t, uint64_t stepNs);

  // Wiring errors and devices the robot does not have, one message each.
  const std::vector<std::string> &problems() const { return problems_; }
  const simmodels::Wiring &wiring() const { return wiring_; }

  int level(int pin, uint64_t t) override;
  double analog(int pin, uint64_t t) override;
  uint64_t nextChange(int pin, uint64_t t) override;
  void output(int pin, const PinOutput &out, uint64_t t) override;
  void step(uint64_t t) override;

 private:
  enum class Source : uint8_t { None, Ir, Line, Echo, EncoderA, EncoderB, Ball, Button, Battery, Mux };
  struct Input {
    Source source = Source::None;
    int item = -1;  // wiring_.items index (Mux: wiring_.muxes index)
  };
  struct Encoder {
    int32_t from = 0, to = 0;  // counts at the start and the end of the current step
  };
  struct Sonar {
    uint64_t echoStart = kNever, echoEnd = kNever;
    int trigLevel = 0;
  };

  Input channelInput(int mux, uint64_t t) const;
  int inputLevel(const Input &in, uint64_t t);
  double inputAnalog(const Input &in, uint64_t t);
  uint64_t inputNextChange(const Input &in, uint64_t t);
  int32_t encoderAt(int index, uint64_t t) const;
  bool buttonPressed(uint64_t t) const;
  double mean(int pin) const;
  int driven(int pin) const;
  void updateActuators(int pin, uint64_t t);
  void readSensors(uint64_t t);

  RobotIo &io_;
  simmodels::Wiring wiring_;
  std::vector<std::string> problems_;
  Input inputs_[kMaxPins];
  std::vector<std::vector<Input>> muxChannels_;
  PinOutput outs_[kMaxPins];
  std::vector<int> actuatorsOf_[kMaxPins];  // wiring_.items driven by each pin

  uint64_t stepStart_ = 0, stepNs_ = 1;
  std::vector<double> ir_, line_;
  std::vector<Encoder> encoders_;
  std::vector<Sonar> sonars_;
  bool ball_ = false, start_ = false;
  double battery_ = 0;
  uint64_t pressEnd_ = 0;
  bool kickerHigh_ = false;
  double buzzerHz_ = -1;
};

}  // namespace arduinosim

#endif
