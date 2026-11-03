// I.C.A.RO hardware abstraction layer (docs/SPEC.md §5): the only interface between
// the robot strategy and the hardware. The simulator implements it in
// hal_webots.cpp; the real robot implements the same functions in its own repo
// (e.g. hal_teensy.cpp).
//
// Never include Webots headers here: this file must compile for the microcontroller.
//
// Conventions (SPEC §1): robot frame +X forward, +Y left; angles in degrees,
// counter-clockwise positive, 0 = forward.
#ifndef ICARO_HAL_H
#define ICARO_HAL_H

#include <stdint.h>

// ---- Lifecycle -------------------------------------------------------------
// Call once before anything else (Arduino: at the start of setup()).
void halBegin();
// Simulator: runs one control period (basicTimeStep, default 4 ms) and updates the
// sensors; ends the process when the simulation stops. Robot: may do nothing.
void halStep();

// ---- Time ------------------------------------------------------------------
uint32_t halMicros();
uint32_t halMillis();
// Simulator: advances the simulation by at least `ms` (whole control periods).
void halDelayMs(uint32_t ms);

// ---- Drive (omni wheels, SPEC §4.1) ----------------------------------------
int motorCount();
// Mounting angle of wheel i around the centre (degrees, CCW from forward).
float motorAngleDeg(int i);
// PWM duty -1..1 (clamped). Positive turns wheel i so that it pushes the robot
// counter-clockwise: all motors at +d turn the robot left on the spot.
void setMotor(int i, float duty);
// Encoder counts of wheel i (counts per wheel turn: robot parameter), positive
// in the same direction as a positive duty.
int32_t encoderCount(int i);

// ---- Power -----------------------------------------------------------------
float batteryVolts();

#endif
