// SKETCH_NAME: new sketch (a PlatformIO project), made from scripts/templates/sketch_base.cpp.
// The same code runs on the real robot and in the simulator: only use Arduino functions,
// <icaro_hal.h> and <icaro_common.h> (docs/SPEC.md section 5). Heading 0 = towards the
// opponent goal at the start.
//
// What it does: goes to the ball (IR ring), keeps facing the opponent goal (IMU) and
// moves away from the white line (line sensors). A starting point to change.
#include <Arduino.h>
#include <icaro_common.h>
#include <icaro_hal.h>

const float SPEED = 0.5f;            // duty -1..1 of the fastest wheel
const float TURN_GAIN = 0.01f;       // turn per degree away from the goal direction
const uint16_t LINE_WHITE = 512;     // lineRead() above this = white line

const int MAX_SENSORS = 32;
float irAngles[MAX_SENSORS], lineAngles[MAX_SENSORS], motorAngles[MAX_SENSORS];
uint16_t pulses[MAX_SENSORS], lines[MAX_SENSORS];

// Moves towards `directionDeg` (robot frame) at `duty`, turning by `turn` at the same time.
void drive(float directionDeg, float duty, float turn) {
  float d[MAX_SENSORS];
  const float a = directionDeg * icaro::kDegToRad;
  icaro::omniMix(motorAngles, motorCount(), cosf(a), sinf(a), turn, duty, d);
  for (int i = 0; i < motorCount(); i++) setMotor(i, d[i]);
}

void setup() {
  halBegin();
  Serial.begin(115200);
  for (int i = 0; i < irCount() && i < MAX_SENSORS; i++) irAngles[i] = irAngleDeg(i);
  for (int i = 0; i < lineCount() && i < MAX_SENSORS; i++) lineAngles[i] = lineAngleDeg(i);
  for (int i = 0; i < motorCount() && i < MAX_SENSORS; i++) motorAngles[i] = motorAngleDeg(i);
  resetHeading();
  Serial.println("SKETCH_NAME: ready");
}

void loop() {
  // Keep facing the opponent goal: heading 0.
  const float turn = constrain(-icaro::wrap180(headingDeg()) * TURN_GAIN, -0.3f, 0.3f);

  // White line under the robot: move the other way first.
  for (int i = 0; i < lineCount() && i < MAX_SENSORS; i++) lines[i] = lineRead(i);
  float escapeDeg;
  if (icaro::lineEscape(lines, lineAngles, min(lineCount(), MAX_SENSORS), LINE_WHITE, &escapeDeg)) {
    drive(escapeDeg, SPEED, turn);
    return;
  }

  // Go to the ball; without it, only turn towards the goal and wait.
  for (int i = 0; i < irCount() && i < MAX_SENSORS; i++) pulses[i] = irPulseUs(i);
  const icaro::BallReading ball = icaro::ballFromPulses(pulses, irAngles, min(irCount(), MAX_SENSORS));
  if (ball.seen)
    drive(ball.angleDeg, SPEED, turn);
  else
    for (int i = 0; i < motorCount(); i++) setMotor(i, turn);  // all motors +d = turn left
}
