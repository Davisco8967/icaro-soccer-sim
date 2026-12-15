// prova_taratura: the three recorded trials of docs/TARATURA.md (ROADMAP fase 9). The
// same file runs on the real robot and in the simulator; it only uses Arduino,
// icaro_hal.h and icaro_common.h.
//
// Setup: robot on flat carpet, ball 1.5 m straight ahead, nothing else around.
// After START_DELAY_MS it runs, with fixed duties (no feedback, so that the response of
// the robot shows):
//   trial 1  straight: forward at duty 0.4 for 0.8 s, stop 0.7 s, back for 0.8 s, stop 0.7 s
//   trial 2  turn: left at duty 0.15 for 1 s, stop 0.7 s, right for 1 s, stop 0.7 s
//   trial 3  ball: forward at duty 0.12 holding the heading, until the ball is in the
//            mouth or 8 s have passed
// Every PRINT_MS it prints one line "CSV,..." on Serial (header first, "CSV_END" at the
// end). Capture it (simulator: scripts/run_trial.py; robot: serial monitor to a file)
// and compare the two files with scripts/compare_runs.py.
#include <Arduino.h>
#include <icaro_common.h>
#include <icaro_hal.h>

const unsigned long START_DELAY_MS = 2000;
const unsigned long PRINT_MS = 10;
const float HEADING_GAIN = 0.01f;  // trial 3: turn per degree of heading error

struct Move {
  int trial;
  float vx, vy, turn, duty;  // omniMix direction and largest duty
  unsigned long ms;          // 0 = until the ball is in the mouth (trial 3)
};
const Move PLAN[] = {
    {1, 1, 0, 0, 0.4f, 800},  {1, 0, 0, 0, 0, 700}, {1, -1, 0, 0, 0.4f, 800}, {1, 0, 0, 0, 0, 700},
    {2, 0, 0, 1, 0.15f, 1000}, {2, 0, 0, 0, 0, 700}, {2, 0, 0, -1, 0.15f, 1000}, {2, 0, 0, 0, 0, 700},
    {3, 1, 0, 0, 0.12f, 0},
};
const int PLAN_SIZE = sizeof PLAN / sizeof PLAN[0];
const unsigned long TRIAL3_MAX_MS = 8000;

const int MAX_SENSORS = 32;
float motorAngles[MAX_SENSORS], irAngles[MAX_SENSORS];
float duties[MAX_SENSORS];
int step = -1;  // index in PLAN, -1 before the start
unsigned long stepStart = 0, lastPrint = 0;
bool done = false;

void setDuties(const Move &m, float heading) {
  const int n = min(motorCount(), MAX_SENSORS);
  float turn = m.turn;
  if (m.trial == 3) turn = constrain(-heading * HEADING_GAIN, -0.3f, 0.3f);  // straight to the ball
  icaro::omniMix(motorAngles, n, m.vx, m.vy, turn, m.duty, duties);
  if (m.duty == 0)
    for (int i = 0; i < n; i++) duties[i] = 0;
  for (int i = 0; i < n; i++) setMotor(i, duties[i]);
}

void printHeader() {
  Serial.print("CSV,t_ms,trial");
  for (int i = 0; i < motorCount(); i++) Serial.printf(",duty%d", i);
  for (int i = 0; i < motorCount(); i++) Serial.printf(",enc%d", i);
  Serial.print(",heading,gyro,ir_max,ir_angle,line_max");
  for (int i = 0; i < ultrasonicCount(); i++) Serial.printf(",us%d", i);
  Serial.println(",mouth,battery");
}

void printRow(int trial) {
  uint16_t ir[MAX_SENSORS];
  const int nIr = min(irCount(), MAX_SENSORS);
  for (int i = 0; i < nIr; i++) ir[i] = irPulseUs(i);
  const icaro::BallReading ball = icaro::ballFromPulses(ir, irAngles, nIr);
  int lineMax = 0;
  for (int i = 0; i < lineCount(); i++) lineMax = max(lineMax, (int)lineRead(i));
  Serial.printf("CSV,%lu,%d", millis(), trial);
  for (int i = 0; i < motorCount(); i++) Serial.printf(",%.3f", duties[i]);
  for (int i = 0; i < motorCount(); i++) Serial.printf(",%ld", (long)encoderCount(i));
  Serial.printf(",%.2f,%.2f,%.0f,%.1f,%d", headingDeg(), gyroZ(), ball.pulseUs, ball.seen ? ball.angleDeg : 0.0f,
                lineMax);
  for (int i = 0; i < ultrasonicCount(); i++) Serial.printf(",%.1f", ultrasonicCm(i));
  Serial.printf(",%d,%.2f\n", ballInMouth() ? 1 : 0, batteryVolts());
}

void setup() {
  halBegin();
  Serial.begin(115200);
  for (int i = 0; i < motorCount() && i < MAX_SENSORS; i++) motorAngles[i] = motorAngleDeg(i);
  for (int i = 0; i < irCount() && i < MAX_SENSORS; i++) irAngles[i] = irAngleDeg(i);
  resetHeading();
  printHeader();
}

void loop() {
  if (done) return;
  const unsigned long now = millis();
  const float heading = icaro::wrap180(headingDeg());
  if (step < 0) {
    if (now < START_DELAY_MS) return;
    step = 0;
    stepStart = now;
    setDuties(PLAN[0], heading);
  }
  const Move &m = PLAN[step];
  const unsigned long elapsed = now - stepStart;
  const bool finished = m.ms ? elapsed >= m.ms : (ballInMouth() || elapsed >= TRIAL3_MAX_MS);
  if (finished) {
    if (++step >= PLAN_SIZE) {
      for (int i = 0; i < motorCount(); i++) setMotor(i, 0);
      Serial.println("CSV_END");
      done = true;
      return;
    }
    stepStart = now;
  }
  setDuties(PLAN[step], heading);
  if (now - lastPrint >= PRINT_MS) {
    lastPrint = now;
    printRow(PLAN[step].trial);
  }
}
