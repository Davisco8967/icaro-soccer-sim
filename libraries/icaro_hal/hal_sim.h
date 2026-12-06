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

#endif
