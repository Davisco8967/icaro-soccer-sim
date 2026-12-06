// prova_bno055: the BNO055 of the default wiring (imu = bno055 i2c=0x28, on Wire: pins 18 and
// 19 of the Teensy 4.1) read through Wire and its registers, as a team's own driver would, and
// compared with icaro_hal.h (headingDeg, gyroZ). It is the sketch of worlds/test_bno055.wbt:
// only a test uses icaro_hal.h next to Wire.
//
// Each group of checks goes on the team radio for controllers/test_bno055: "ok <group>" or
// "bad <group>", "ndof <heading in 1/16 deg>", then "done <groups that failed>". The details
// of a failure are on Serial.
#include <Arduino.h>
#include <Wire.h>
#include <icaro_hal.h>

// ---- BNO055 (datasheet BST-BNO055-DS000, register map page 0) ----------------------------
const uint8_t BNO_ADDRESS = 0x28;
const uint8_t REG_CHIP_ID = 0x00, REG_ACC_DATA = 0x08, REG_MAG_DATA = 0x0E, REG_GYR_DATA = 0x14,
              REG_EUL_DATA = 0x1A, REG_CALIB_STAT = 0x35, REG_SYS_STATUS = 0x39, REG_OPR_MODE = 0x3D,
              REG_SYS_TRIGGER = 0x3F;
const uint8_t MODE_CONFIG = 0x00, MODE_IMU = 0x08, MODE_NDOF = 0x0C;

// ---- Test settings ----------------------------------------------------------------------
const uint32_t BOOT_MIN_MS = 395, BOOT_MAX_MS = 420;    // datasheet: 400 ms from off to CONFIG
const uint32_t RESET_MIN_MS = 645, RESET_MAX_MS = 665;  // 650 ms from RST_SYS to CONFIG
const int CENTER_READS = 25;            // readings at the start of a step, robot still
const uint32_t STILL_MS = 300;         // more readings, robot still
const float LSB_HALF = 1 / 32.0f;      // rounding of the registers (1/16 deg, 1/16 deg/s)
const float SAME_DEG = LSB_HALF + 0.02f;  // and of `center`: 25 readings, 5 standard deviations
const float SAME_DPS = LSB_HALF + 0.004f;
const float TURN_DUTY = 0.4f;
const uint32_t TURN_MS = 1000;
const float MIN_TURN_DEG = 60;

int failedGroups = 0;

void send(const char *text) { teamSend(text, static_cast<int>(strlen(text))); }

void report(const char *group, bool ok) {
  char text[kTeamMessageMax + 1];
  snprintf(text, sizeof text, "%s %s", ok ? "ok" : "bad", group);
  send(text);
  Serial.printf("prova_bno055: %s %s\n", group, ok ? "ok" : "SBAGLIATO");
  if (!ok) failedGroups++;
}

bool expect(bool ok, const char *what) {
  if (!ok) Serial.printf("  %s\n", what);
  return ok;
}

// ---- I2C --------------------------------------------------------------------------------
bool writeReg(uint8_t reg, uint8_t value) {
  Wire.beginTransmission(BNO_ADDRESS);
  Wire.write(reg);
  Wire.write(value);
  return Wire.endTransmission() == 0;
}

// Burst read of n registers from `reg` (repeated start between the two parts).
bool readRegs(uint8_t reg, uint8_t *out, uint8_t n) {
  Wire.beginTransmission(BNO_ADDRESS);
  Wire.write(reg);
  if (Wire.endTransmission(false) != 0) return false;
  if (Wire.requestFrom(BNO_ADDRESS, n) != n) return false;
  for (uint8_t k = 0; k < n; k++) out[k] = static_cast<uint8_t>(Wire.read());
  return true;
}

uint8_t readReg(uint8_t reg) {
  uint8_t v = 0xFF;
  readRegs(reg, &v, 1);
  return v;
}

int16_t s16(const uint8_t *p) { return static_cast<int16_t>(p[0] | (p[1] << 8)); }

// Milliseconds until the chip answers its address.
uint32_t waitForChip(uint32_t timeoutMs) {
  const uint32_t t0 = millis();
  for (;;) {
    Wire.beginTransmission(BNO_ADDRESS);
    if (Wire.endTransmission() == 0) return millis() - t0;
    if (millis() - t0 > timeoutMs) return timeoutMs + 1;
    delay(1);
  }
}

// ---- Steps ------------------------------------------------------------------------------
// Waits for the start of the next simulation step: icaro_hal values hold for a whole step.
void nextStep() {
  const uint32_t step = halMicros();
  while (halMicros() == step) delayMicroseconds(20);
}

float wrap180(float deg) {
  while (deg > 180) deg -= 360;
  while (deg <= -180) deg += 360;
  return deg;
}

// The chip turns with the yaw, drift and noise of the simulated IMU, and computes its outputs
// every 10 ms (IMU mode) from the step each instant falls in: its relative heading
// (clockwise) plus headingDeg() (counter-clockwise) of that step is always the same number,
// and its gyroscope z is gyroZ() of that step. An output is at most 10 ms old, so read at the
// start of a step it comes from one of the last four steps (4 ms each).
const int HISTORY = 4;
float halHeading[HISTORY], halGyro[HISTORY];
int halCount = 0;
float center = 0;  // chip heading + headingDeg(), found with the robot still

struct Reading {
  float chipHeading, chipGyro;
  bool ok;
};

Reading readAtStepStart() {
  Reading r = {0, 0, false};
  for (int attempt = 0; attempt < 3 && !r.ok; attempt++) {
    nextStep();
    const uint32_t step = halMicros();
    // GYR_DATA (0x14) and EUL_DATA (0x1A) are adjacent: one burst gives both from the same
    // output (two reads could straddle a new one).
    uint8_t d[12] = {};
    const bool read = readRegs(REG_GYR_DATA, d, 12);
    r.chipGyro = s16(d + 4) / 16.0f;
    r.chipHeading = s16(d + 6) / 16.0f;
    for (int k = HISTORY - 1; k > 0; k--) {
      halHeading[k] = halHeading[k - 1];
      halGyro[k] = halGyro[k - 1];
    }
    halHeading[0] = headingDeg();
    halGyro[0] = gyroZ();
    halCount = attempt == 0 ? halCount + 1 : 1;  // a step was missed: the history starts again
    r.ok = read && halMicros() == step;
  }
  return r;
}

// The step of the last four whose heading and gyroscope the chip shows; -1 if none.
int sameStep(const Reading &r) {
  for (int k = 0; k < HISTORY && k < halCount; k++)
    if (fabsf(wrap180(r.chipHeading + halHeading[k] - center)) <= SAME_DEG &&
        fabsf(r.chipGyro - halGyro[k]) <= SAME_DPS)
      return k;
  return -1;
}

// With the robot still: in every reading the gyroscope of the chip is gyroZ() of one of the
// last four steps. When only one step matches (the noise of gyroZ() makes two rare), chip
// heading + headingDeg() of that step is the constant; `center` is the mean of CENTER_READS of
// them. With noise of its own on the chip no step would match.
bool findCenter() {
  float first = 0, sum = 0, lo = 0, hi = 0;
  int found = 0, none = 0, twice = 0;
  bool ok = true;
  for (int reads = 0; found < CENTER_READS && reads < 3 * CENTER_READS; reads++) {
    const Reading r = readAtStepStart();
    ok = expect(r.ok, "a reading did not fit in one step") && ok;
    if (!r.ok || halCount < HISTORY) continue;
    int matches = 0;
    float v = 0;
    for (int k = 0; k < HISTORY; k++) {
      if (fabsf(r.chipGyro - halGyro[k]) > SAME_DPS) continue;
      matches++;
      v = wrap180(r.chipHeading + halHeading[k]);
    }
    if (matches == 0) none++;
    if (matches > 1) twice++;
    if (matches != 1) continue;
    if (found == 0) first = v;
    const float d = wrap180(v - first);
    sum += d;
    lo = fminf(lo, d);
    hi = fmaxf(hi, d);
    found++;
  }
  center = found ? wrap180(first + sum / found) : 0;
  Serial.printf("  chip heading + headingDeg() = %.3f deg (spread %.3f) in %d readings; %d with two steps, %d with none\n",
                center, hi - lo, found, twice, none);
  return expect(found == CENTER_READS && none == 0 && hi - lo <= 2 * LSB_HALF + 0.001f,
                "no constant sum of the chip heading and headingDeg()") &&
         ok;
}

// Readings at every step for `ms`: each shows the heading and the gyroscope of one of the
// last four steps. `turned`: degrees the robot turned meanwhile (headingDeg()).
bool readingsMatch(uint32_t ms, float *turned) {
  int total = 0, bad = 0, late = 0;
  float last = headingDeg();
  const uint32_t t0 = millis();
  while (millis() - t0 < ms) {
    const Reading r = readAtStepStart();
    *turned += wrap180(headingDeg() - last);
    last = headingDeg();
    if (!r.ok) late++;
    if (!r.ok || halCount < HISTORY) continue;
    total++;
    if (sameStep(r) >= 0) continue;
    if (bad++ >= 5) continue;
    Serial.printf("  chip %.3f deg %.3f dps; steps back:", r.chipHeading, r.chipGyro);
    for (int k = 0; k < HISTORY; k++) Serial.printf(" %.3f deg %.3f dps,", halHeading[k], halGyro[k]);
    Serial.printf(" center %.3f\n", center);
  }
  Serial.printf("  %d readings, %d not from one of the last four steps\n", total, bad);
  return expect(late == 0, "a reading did not fit in one step") &&
         expect(total > 0 && bad == 0, "the chip does not show headingDeg() and gyroZ() of a recent step");
}

// ---- Groups -----------------------------------------------------------------------------
bool checkBoot() {
  // The chip is silent while it starts: 400 ms from power on, with the board.
  Wire.beginTransmission(BNO_ADDRESS);
  const bool silent = Wire.endTransmission() == 2;
  waitForChip(1000);
  const uint32_t at = millis();
  Serial.printf("  answers at %lu ms\n", static_cast<unsigned long>(at));
  return expect(silent, "it answered while starting") && expect(at >= BOOT_MIN_MS && at <= BOOT_MAX_MS, "start-up time");
}

bool checkIds() {
  uint8_t id[7] = {};
  const bool read = readRegs(REG_CHIP_ID, id, 7);
  return expect(read && id[0] == 0xA0 && id[1] == 0xFB && id[2] == 0x32 && id[3] == 0x0F && id[4] == 0x11 &&
                    id[5] == 0x03 && id[6] == 0x15,
                "chip, accelerometer, magnetometer, gyroscope, software and bootloader ids");
}

bool checkBus() {
  // A burst of 6 data bytes after a repeated start: 19 + 65 bits of the clock.
  uint8_t d[6];
  bool ok = true;
  const uint32_t clocks[] = {100000, 400000};
  const uint32_t want[] = {840, 210};
  for (int k = 0; k < 2; k++) {
    Wire.setClock(clocks[k]);
    const uint32_t t0 = micros();
    readRegs(REG_ACC_DATA, d, 6);
    const uint32_t us = micros() - t0;
    Serial.printf("  6 bytes at %lu Hz: %lu us\n", static_cast<unsigned long>(clocks[k]), static_cast<unsigned long>(us));
    ok = expect(us >= want[k] && us <= want[k] + 2, "time of a burst read on the bus") && ok;
  }
  return ok;
}

bool checkMode() {
  bool ok = expect(writeReg(REG_OPR_MODE, MODE_IMU), "write OPR_MODE");
  ok = expect(readReg(REG_SYS_STATUS) == 0, "fusion running before the 7 ms of the switch") && ok;
  delay(8);
  ok = expect(readReg(REG_OPR_MODE) == (0x10 | MODE_IMU), "OPR_MODE") && ok;
  ok = expect(readReg(REG_SYS_STATUS) == 5, "SYS_STATUS: fusion running") && ok;
  ok = expect(readReg(REG_CALIB_STAT) == 0x3C, "CALIB_STAT: gyroscope and accelerometer calibrated") && ok;
  return ok;
}

bool checkRest() {
  uint8_t a[6] = {}, e[6] = {};
  bool ok = readRegs(REG_ACC_DATA, a, 6) && readRegs(REG_EUL_DATA, e, 6);
  const float az = s16(a + 4) / 100.0f;  // m/s^2
  Serial.printf("  accelerometer z %.2f m/s^2, roll %.2f, pitch %.2f deg\n", az, s16(e + 2) / 16.0f, s16(e + 4) / 16.0f);
  ok = expect(az > 9.6f && az < 10.0f && abs(s16(a)) < 20 && abs(s16(a + 2)) < 20, "gravity on the accelerometer") && ok;
  ok = expect(abs(s16(e + 2)) <= 16 && abs(s16(e + 4)) <= 16, "roll and pitch of a flat robot") && ok;
  float turned = 0;
  ok = findCenter() && ok;
  return readingsMatch(STILL_MS, &turned) && ok;
}

bool checkTurn() {
  for (int i = 0; i < motorCount(); i++) setMotor(i, TURN_DUTY);
  float turned = 0;
  bool ok = readingsMatch(TURN_MS, &turned);
  for (int i = 0; i < motorCount(); i++) setMotor(i, 0);
  Serial.printf("  turned %.0f deg\n", turned);
  ok = expect(fabsf(turned) >= MIN_TURN_DEG, "the robot did not turn") && ok;
  return readingsMatch(STILL_MS, &turned) && ok;  // stopping
}

bool checkNdof() {
  bool ok = expect(writeReg(REG_OPR_MODE, MODE_CONFIG), "write OPR_MODE");
  delay(20);
  ok = expect(writeReg(REG_OPR_MODE, MODE_NDOF), "write OPR_MODE") && ok;
  delay(30);
  uint8_t h[2] = {}, m[6] = {};
  ok = expect(readRegs(REG_EUL_DATA, h, 2) && readRegs(REG_MAG_DATA, m, 6), "read heading and magnetometer") && ok;
  ok = expect(readReg(REG_CALIB_STAT) == 0xFF, "CALIB_STAT: all calibrated") && ok;
  const float field = sqrtf(sq(s16(m) / 16.0f) + sq(s16(m + 2) / 16.0f) + sq(s16(m + 4) / 16.0f));
  Serial.printf("  absolute heading %.2f deg, field %.1f uT\n", s16(h) / 16.0f, field);
  ok = expect(field > 45 && field < 48.5f, "Earth's field on the magnetometer (46.7 uT)") && ok;
  char text[kTeamMessageMax + 1];
  snprintf(text, sizeof text, "ndof %d", s16(h));
  send(text);
  return ok;
}

bool checkReset() {
  bool ok = expect(writeReg(REG_SYS_TRIGGER, 0x20), "write SYS_TRIGGER");
  const uint32_t t0 = millis();
  waitForChip(2000);
  const uint32_t ms = millis() - t0;
  Serial.printf("  back after %lu ms\n", static_cast<unsigned long>(ms));
  ok = expect(ms >= RESET_MIN_MS && ms <= RESET_MAX_MS, "reset time") && ok;
  ok = expect(readReg(REG_OPR_MODE) == 0x10, "CONFIG mode after the reset") && ok;
  return ok;
}

void setup() {
  Serial.begin(115200);
  Wire.begin();
  report("boot", checkBoot());
  report("ids", checkIds());
  report("bus", checkBus());
  report("mode", checkMode());
  report("rest", checkRest());
  report("turn", checkTurn());
  report("ndof", checkNdof());
  report("reset", checkReset());
  char text[kTeamMessageMax + 1];
  snprintf(text, sizeof text, "done %d", failedGroups);
  send(text);
  Serial.printf("prova_bno055: fine, %d gruppi sbagliati\n", failedGroups);
}

void loop() { delay(100); }
