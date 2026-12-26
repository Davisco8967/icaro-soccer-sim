// Simulator-only functions for the virtual Teensy (docs/TEENSY_VIRTUALE.md §3.2): what the
// simulated core needs from the robot beyond icaro_hal.h. Not part of the robot interface:
// sketches never include this file. Implemented in hal_webots.cpp; never includes Webots.
#ifndef ICARO_HAL_SIM_H
#define ICARO_HAL_SIM_H

#include <stdint.h>

#include <string>

// Simulation step (basicTimeStep) in microseconds.
uint32_t halSimStepUs();
// Name of the robot node (e.g. "Y1"), for the files the robot keeps (EEPROM).
const char *halSimRobotName();
// The IcaroRobot field `wiring`: one device per line, lines separated by '|'.
const char *halSimWiring();
// The IcaroRobot field `i2cDevices`: the chips of the wiring lines "sensor"
// (sim_models/i2c_table.h), one per line, lines separated by '|'.
const char *halSimI2cDevices();
// Current from the battery at the last step, A.
double halSimBatteryCurrent();
// Where the app's test field put a control of the robot (switch, push, pot; 0..1): from the
// file the environment variable ICARO_CONTROLS names, one "<kind> <index> <value>" per line,
// read again a few times a second. False if it says nothing about it.
bool halSimControl(const std::string &kind, int index, double *value);
// Folder for the robot's files (logs/ at the top of the project), with a final '/'.
const char *halSimDataDir();
// Buzzer frequency for the telemetry (0 = silent, 1 = on without tone()).
void halSimTone(float hz);
// The robot for an I2C IMU (BNO055) of the virtual Teensy, at the last step: rotation from
// the robot frame to the world (ENU, row-major 3x3) with the yaw error of headingDeg()
// (drift and noise), angular rate in rad/s (z with the noise of gyroZ()) and specific force
// in m/s^2 (+9.81 up at rest), both in the robot frame.
void halSimImu(double rot[9], double gyro[3], double accel[3]);
// The pins of the virtual Teensy for the live view of the app's test field: `provider`
// returns them as a JSON array (WiredRobot::pinsJson), called only when the HAL writes the
// live file (ICARO_LIVE).
void halSimLivePins(std::string (*provider)());
// The same for the controls, displays, LED strips and I2C buses (WiredRobot::panelJson).
void halSimLivePanel(std::string (*provider)());

#endif
