// esempio_bno055: the BNO055 of the default wiring read with the Adafruit libraries
// (Adafruit BNO055 1.6.4, Adafruit BusIO 1.17.4, Adafruit Unified Sensor 1.1.15) in IMU mode
// (OPERATION_MODE_IMUPLUS), as a team does on the real robot: its heading must follow
// headingDeg(). The CI copies this sketch into sketches/ and the libraries into librerie/,
// then runs worlds/test_bno055.wbt with ICARO_ADAFRUIT=1 (docs/ROADMAP.md fase 13). Only a
// test uses icaro_hal.h next to the libraries.
//
// On the team radio for controllers/test_bno055: "ok adafruit" or "bad adafruit", then
// "done <groups that failed>". The details of a failure are on Serial.
#include <Adafruit_BNO055.h>
#include <Adafruit_Sensor.h>
#include <Wire.h>
#include <icaro_hal.h>

Adafruit_BNO055 bno(55, 0x28, &Wire);

const int CENTER_READS = 25;               // readings at the start of a step, robot still
const int HISTORY = 4;                     // an output is at most 10 ms old: one of the last four 4 ms steps
const float SAME_DEG = 1 / 16.0f + 0.002f;  // two values rounded to the register (1/16 deg)
const float TURN_DUTY = 0.4f;
const uint32_t TURN_MS = 1000, STILL_MS = 300;
const float MIN_TURN_DEG = 60;

float halHeading[HISTORY];
int halCount = 0;

void send(const char *text) { teamSend(text, static_cast<int>(strlen(text))); }

bool expect(bool ok, const char *what) {
  if (!ok) Serial.printf("  %s\n", what);
  return ok;
}

float wrap180(float deg) {
  while (deg > 180) deg -= 360;
  while (deg <= -180) deg += 360;
  return deg;
}

// The chip's heading (clockwise) read at the start of the next step, with headingDeg()
// (counter-clockwise) of the last steps: for the step of the chip's output their sum is
// always the same. False when the reading did not fit in the step (the history restarts).
bool readAtStepStart(float *chip) {
  const uint32_t before = halMicros();
  while (halMicros() == before) delayMicroseconds(20);
  const uint32_t step = halMicros();
  sensors_event_t event;
  bno.getEvent(&event);  // one burst of the Euler registers
  *chip = event.orientation.x;
  for (int k = HISTORY - 1; k > 0; k--) halHeading[k] = halHeading[k - 1];
  halHeading[0] = headingDeg();
  halCount = halMicros() == step ? halCount + 1 : 0;
  return halCount > 0;
}

// True if the chip's heading plus headingDeg() of one of the last steps is `center`.
bool matches(float chip, float center) {
  for (int k = 0; k < HISTORY; k++)
    if (fabsf(wrap180(chip + halHeading[k] - center)) <= SAME_DEG) return true;
  return false;
}

// With the robot still, the sum that every reading has for one of its last steps (the
// noise of headingDeg() makes the other steps' sums differ). NAN if there is none.
float findCenter() {
  float candidates[HISTORY];
  int count[HISTORY] = {}, reads = 0, tries = 0;
  float chip = 0;
  while (reads < CENTER_READS && tries++ < 3 * CENTER_READS) {
    if (!readAtStepStart(&chip) || halCount < HISTORY) continue;
    if (reads++ == 0)
      for (int c = 0; c < HISTORY; c++) candidates[c] = wrap180(chip + halHeading[c]);
    for (int c = 0; c < HISTORY; c++)
      if (matches(chip, candidates[c])) count[c]++;
  }
  for (int c = 0; c < HISTORY; c++)
    if (reads == CENTER_READS && count[c] == reads) return candidates[c];
  return NAN;
}

// Readings at every step for `ms`; false if one does not match `center`. `turned`: degrees.
bool follow(uint32_t ms, float center, float *turned) {
  int total = 0, bad = 0;
  float chip = 0, last = headingDeg();
  const uint32_t t0 = millis();
  while (millis() - t0 < ms) {
    const bool fit = readAtStepStart(&chip);
    *turned += wrap180(headingDeg() - last);
    last = headingDeg();
    if (!fit || halCount < HISTORY) continue;
    total++;
    if (matches(chip, center)) continue;
    if (bad++ < 5)
      Serial.printf("  chip %.3f deg; headingDeg() %.3f %.3f %.3f %.3f\n", chip, halHeading[0], halHeading[1],
                    halHeading[2], halHeading[3]);
  }
  Serial.printf("  %d readings, %d that do not follow headingDeg()\n", total, bad);
  return total > 0 && bad == 0;
}

bool check() {
  if (!expect(bno.begin(OPERATION_MODE_IMUPLUS), "begin(OPERATION_MODE_IMUPLUS)")) return false;
  uint8_t status = 0, selfTest = 0, error = 0;
  bno.getSystemStatus(&status, &selfTest, &error);
  Serial.printf("  status %d, self test 0x%02X, error %d\n", status, selfTest, error);
  bool ok = expect(status == 5 && selfTest == 0x0F && error == 0, "getSystemStatus()");
  ok = expect(bno.isFullyCalibrated(), "isFullyCalibrated()") && ok;
  const float center = findCenter();
  Serial.printf("  chip heading + headingDeg() = %.3f deg\n", center);
  if (!expect(!isnan(center), "no constant sum of the chip heading and headingDeg()")) return false;
  float turned = 0;
  for (int i = 0; i < motorCount(); i++) setMotor(i, TURN_DUTY);
  ok = expect(follow(TURN_MS, center, &turned), "while turning") && ok;
  for (int i = 0; i < motorCount(); i++) setMotor(i, 0);
  Serial.printf("  turned %.0f deg\n", turned);
  ok = expect(fabsf(turned) >= MIN_TURN_DEG, "the robot did not turn") && ok;
  return expect(follow(STILL_MS, center, &turned), "stopping") && ok;
}

void setup() {
  Serial.begin(115200);
  const bool ok = check();
  send(ok ? "ok adafruit" : "bad adafruit");
  Serial.printf("esempio_bno055: adafruit %s\n", ok ? "ok" : "SBAGLIATO");
  send(ok ? "done 0" : "done 1");
}

void loop() { delay(100); }
