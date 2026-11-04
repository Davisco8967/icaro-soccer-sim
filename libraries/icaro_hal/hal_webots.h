// Simulator-only access to the Webots robot behind icaro_hal (test controllers,
// tools). Sketches never include this file.
#ifndef ICARO_HAL_WEBOTS_H
#define ICARO_HAL_WEBOTS_H

#include <webots/Robot.hpp>

#include "sim_models/params.h"

// The Webots robot created by halBegin().
webots::Robot &halRobot();
// Robot parameters written by the PROTO in Robot.customData.
const simmodels::Params &halParams();
// Torque applied to wheel i during the last step (N m), for tests and telemetry.
double halMotorTorque(int i);
// Wheel i speed (rad/s) measured over the last step.
double halWheelSpeed(int i);
// Dribbler roller speed (rad/s) measured over the last step.
double halDribblerSpeed();

#endif
