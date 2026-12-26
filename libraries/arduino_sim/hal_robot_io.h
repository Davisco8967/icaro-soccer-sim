// RobotIo of the simulator: the wiring reads and drives the robot through the icaro_hal.h
// functions (and hal_sim.h). Used by arduino_main.cpp; never includes Webots.
#ifndef ARDUINO_SIM_HAL_ROBOT_IO_H
#define ARDUINO_SIM_HAL_ROBOT_IO_H

#include "arduino_sim/wired_robot.h"
#include "icaro_hal.h"
#include "icaro_hal/hal_sim.h"

namespace arduinosim {

class HalRobotIo : public RobotIo {
 public:
  int irCount() override { return icarohal::irCount(); }
  double irPulseUs(int i) override { return icarohal::irPulseUs(i); }
  int lineCount() override { return icarohal::lineCount(); }
  double lineRead(int i) override { return icarohal::lineRead(i); }
  int ultrasonicCount() override { return icarohal::ultrasonicCount(); }
  double ultrasonicCm(int i) override { return icarohal::ultrasonicCm(i); }
  int motorCount() override { return icarohal::motorCount(); }
  void setMotor(int i, double duty) override { icarohal::setMotor(i, static_cast<float>(duty)); }
  int32_t encoderCount(int i) override { return icarohal::encoderCount(i); }
  bool ballInMouth() override { return icarohal::ballInMouth(); }
  double batteryVolts() override { return icarohal::batteryVolts(); }
  bool startSignal() override { return icarohal::startSignal(); }
  void kick(double power) override { icarohal::kick(static_cast<float>(power)); }
  void setDribbler(double duty) override { icarohal::setDribbler(static_cast<float>(duty)); }
  int ledCount() override { return icarohal::ledCount(); }
  void setLed(int i, bool on) override { icarohal::setLed(i, on); }
  void tone(double hz) override { halSimTone(static_cast<float>(hz)); }
  bool imuMotion(simmodels::Bno055Motion *out) override {
    halSimImu(out->rot, out->gyro, out->accel);
    return true;
  }
  double batteryCurrent() override { return halSimBatteryCurrent(); }
  bool control(const std::string &kind, int index, double *value) override { return halSimControl(kind, index, value); }
};

}  // namespace arduinosim

#endif
