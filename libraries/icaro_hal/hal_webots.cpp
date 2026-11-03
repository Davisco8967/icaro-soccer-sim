// icaro_hal for Webots (docs/SPEC.md §5): the only file of the robot code that
// talks to Webots. Robot parameters come from Robot.customData, written by
// protos/IcaroRobot.proto from its fields (no number is copied here).
//
// Motors: torque control with the DC motor model of SPEC §4.1, evaluated every
// step from the duty and the wheel speed measured by the PositionSensor.
#include "icaro_hal/icaro_hal.h"

#include <webots/Motor.hpp>
#include <webots/PositionSensor.hpp>
#include <webots/Robot.hpp>

#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <string>
#include <vector>

#include "icaro_hal/hal_webots.h"
#include "sim_models/dc_motor.h"
#include "sim_models/params.h"

namespace {

constexpr double kTwoPi = 6.283185307179586;

struct Wheel {
  webots::Motor *motor = nullptr;
  webots::PositionSensor *encoder = nullptr;
  double angleDeg = 0;
  double duty = 0;
  double position = 0;
  double lastPosition = NAN;
  double speed = 0;
  double torque = 0;
};

webots::Robot *robot = nullptr;
simmodels::Params params;
simmodels::DcMotorParams motor;
std::vector<Wheel> wheels;
int stepMs = 4;
double battery = 12;
double encoderCountsPerTurn = 0;

void fatal(const char *message) {
  std::fprintf(stderr, "icaro_hal: %s\n", message);
  std::exit(1);
}

void ensureBegun() {
  if (!robot) fatal("call halBegin() first");
}

void applyMotors() {
  for (Wheel &w : wheels) {
    w.torque = simmodels::dcMotorTorque(motor, w.duty, w.speed, battery);
    w.motor->setTorque(w.torque);
  }
}

void readEncoders() {
  const double dt = stepMs / 1000.0;
  for (Wheel &w : wheels) {
    w.position = w.encoder->getValue();
    w.speed = std::isnan(w.lastPosition) ? 0 : (w.position - w.lastPosition) / dt;
    w.lastPosition = w.position;
  }
}

}  // namespace

void halBegin() {
  if (robot) return;
  robot = new webots::Robot();
  stepMs = static_cast<int>(robot->getBasicTimeStep());
  params = simmodels::Params(robot->getCustomData());
  if (!params.has("wheels")) fatal("Robot.customData has no robot parameters: use protos/IcaroRobot.proto");
  motor.stallTorque = params.number("motor_stall_torque", motor.stallTorque);
  motor.noLoadSpeed = params.number("motor_no_load_speed", motor.noLoadSpeed);
  motor.nominalVoltage = params.number("motor_nominal_voltage", motor.nominalVoltage);
  motor.maxTorque = params.number("motor_max_torque", motor.maxTorque);
  motor.frictionTorque = params.number("motor_friction_torque", motor.frictionTorque);
  battery = params.number("battery_voltage", battery);
  encoderCountsPerTurn = params.number("encoder_counts_per_turn", 0);
  const std::vector<double> angles = params.numbers("wheels");
  for (size_t i = 0; i < angles.size(); i++) {
    Wheel w;
    const std::string n = std::to_string(i);
    w.motor = robot->getMotor("motor " + n);
    w.encoder = robot->getPositionSensor("encoder " + n);
    if (!w.motor || !w.encoder) fatal("missing motor or encoder device");
    w.angleDeg = angles[i];
    w.encoder->enable(stepMs);
    w.motor->setTorque(0);
    wheels.push_back(w);
  }
}

void halStep() {
  ensureBegun();
  applyMotors();
  if (robot->step(stepMs) == -1) {
    delete robot;
    std::exit(0);
  }
  readEncoders();
}

uint32_t halMicros() {
  ensureBegun();
  return static_cast<uint32_t>(static_cast<uint64_t>(std::llround(robot->getTime() * 1e6)));
}

uint32_t halMillis() { return halMicros() / 1000; }

void halDelayMs(uint32_t ms) {
  ensureBegun();
  const uint32_t steps = (ms + stepMs - 1) / stepMs;
  for (uint32_t i = 0; i < steps; i++) halStep();
}

int motorCount() { return static_cast<int>(wheels.size()); }

float motorAngleDeg(int i) { return i >= 0 && i < motorCount() ? static_cast<float>(wheels[i].angleDeg) : 0.0f; }

void setMotor(int i, float duty) {
  if (i >= 0 && i < motorCount()) wheels[i].duty = simmodels::clampUnit(duty);
}

int32_t encoderCount(int i) {
  if (i < 0 || i >= motorCount() || encoderCountsPerTurn <= 0) return 0;
  return static_cast<int32_t>(std::floor(wheels[i].position / kTwoPi * encoderCountsPerTurn));
}

float batteryVolts() { return static_cast<float>(battery); }

webots::Robot &halRobot() {
  ensureBegun();
  return *robot;
}

const simmodels::Params &halParams() { return params; }

double halMotorTorque(int i) { return i >= 0 && i < motorCount() ? wheels[i].torque : 0; }

double halWheelSpeed(int i) { return i >= 0 && i < motorCount() ? wheels[i].speed : 0; }
