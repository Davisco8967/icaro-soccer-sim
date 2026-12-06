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

// Simulator: the functions live in the namespace icarohal, and the using-directive at the
// end lets a sketch that includes this file call them as usual. A sketch written only with
// pins for a virtual board (docs/TEENSY_VIRTUALE.md) does not include it and may have its
// own setMotor(), kick(), resetHeading()...: as on the real robot, they do not clash with
// the simulator's at link time. On the microcontroller (ARDUINO without ARDUINO_SIM) the
// functions are global, as the robot's own implementation defines them.
#if !defined(ARDUINO) || defined(ARDUINO_SIM)
#define ICARO_HAL_NAMESPACE 1
namespace icarohal {
#endif

// ---- Lifecycle -------------------------------------------------------------
// Call once before anything else (Arduino: at the start of setup()).
void halBegin();
// Simulator: runs one control period (basicTimeStep, default 4 ms) and updates the
// sensors; ends the process when the simulation stops. Robot: may do nothing.
void halStep();

// ---- Time ------------------------------------------------------------------
// Since halBegin(), as the clock of a board since it booted: a program the app loads on a
// robot while the simulation runs starts from 0 (simulator), like millis() after a reset.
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

// ---- IR ring (SPEC §3, §4.2) -----------------------------------------------
int irCount();
// Direction sensor i faces (degrees, CCW from forward).
float irAngleDeg(int i);
// Length of the last TSSP pulse of sensor i, in microseconds: 0 = no ball, about
// 200 far away, up to about 500 very close (a step function of the distance).
uint16_t irPulseUs(int i);

// ---- Line sensors (SPEC §4.2) ----------------------------------------------
int lineCount();
// Position of line sensor i under the robot: angle (degrees, CCW from forward)
// and distance from the centre (m).
float lineAngleDeg(int i);
float lineRadius();
// analogRead-like value 0..1023: high on the white line, low on the green carpet.
uint16_t lineRead(int i);

// ---- IMU (SPEC §4.2) -------------------------------------------------------
// Heading in degrees [0, 360), counter-clockwise positive, 0 = the heading at
// halBegin() or at the last resetHeading().
float headingDeg();
void resetHeading();
// Turn rate in degrees per second, counter-clockwise positive.
float gyroZ();

// ---- Ultrasonic sensors (SPEC §4.2) ----------------------------------------
int ultrasonicCount();
float ultrasonicAngleDeg(int i);
// Distance of the nearest echo in cm (maximum range if nothing answers).
float ultrasonicCm(int i);

// ---- Ball in the mouth (SPEC §4.2) -----------------------------------------
bool ballInMouth();

// ---- Kicker and dribbler (SPEC §4.3) ---------------------------------------
// True when the kicker is charged and can kick.
bool kickerReady();
// Kicks with power 0..1 (clamped) if the kicker is ready; returns whether it kicked.
bool kick(float power);
// Dribbler duty -1..1 (clamped): positive spins the ball backwards, towards the robot.
void setDribbler(float duty);

// ---- Match (SPEC §6) -------------------------------------------------------
// Start/stop from the referee, like the official Communication Module: true = play.
// True when there is no referee (worlds with a single robot).
bool startSignal();
// Radio to the other robot of the team, at most kTeamMessageMax bytes per message.
static const int kTeamMessageMax = 32;
bool teamSend(const void *data, int length);
// Oldest message received from the team mate copied into buf; its length, or 0 if none.
int teamReceive(void *buf, int maxLength);
// Which robot of the team this is: 1 or 2, so that one sketch can play two roles (on the
// real robot a switch or a jumper; in the simulator the match sets it).
int robotNumber();

// ---- LEDs (SPEC §5) ----------------------------------------------------------
// LEDs on the robot, to show what the sketch is doing (robot parameter: how many and
// their colours). Out-of-range indexes are ignored.
int ledCount();
void setLed(int i, bool on);

// ---- Camera (optional, ROADMAP fase 8) -------------------------------------
// Size of the camera image in pixels; 0 if the robot has no camera.
int cameraWidth();
int cameraHeight();
// Colour of pixel (x, y) of the last image as 0xRRGGBB; 0 outside or without camera.
uint32_t cameraPixel(int x, int y);

// ---- Power -----------------------------------------------------------------
float batteryVolts();

#ifdef ICARO_HAL_NAMESPACE
}  // namespace icarohal
using namespace icarohal;
#endif

#endif
