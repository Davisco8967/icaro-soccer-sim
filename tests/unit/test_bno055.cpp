// Unit test of the BNO055 model (libraries/sim_models/bno055.h): reset values of the
// datasheet, start-up and reset times, modes and their switch times, output rates, units,
// Euler angles, quaternion, axis remap and placement, sensors of each mode. Built by `make unit`.
#include "sim_models/bno055.h"

#include <cassert>
#include <cmath>
#include <cstdio>
#include <initializer_list>

using simmodels::Bno055;
using simmodels::Bno055Motion;
namespace b = simmodels::bno055;

constexpr uint64_t kMs = 1000000;
constexpr double kPi = 3.14159265358979323846;

static void put(Bno055 &c, uint8_t reg, uint8_t v, uint64_t t) {
  const uint8_t d[2] = {reg, v};
  assert(c.write(d, 2, t) == 2);
}
static uint8_t get(Bno055 &c, uint8_t reg, uint64_t t) {
  c.write(&reg, 1, t);
  uint8_t v = 0;
  c.read(&v, 1, t);
  return v;
}
static int16_t get16(Bno055 &c, uint8_t reg, uint64_t t) {
  c.write(&reg, 1, t);
  uint8_t v[2] = {0, 0};
  c.read(v, 2, t);
  return static_cast<int16_t>(v[0] | (v[1] << 8));
}

// Robot rotated by `yaw` about z (CCW, radians), then the 3x3 `tilt`.
static Bno055Motion facing(double yaw, const double tilt[9] = nullptr) {
  Bno055Motion m;
  const double c = std::cos(yaw), s = std::sin(yaw);
  const double z[9] = {c, -s, 0, s, c, 0, 0, 0, 1};
  const double id[9] = {1, 0, 0, 0, 1, 0, 0, 0, 1};
  const double *t = tilt ? tilt : id;
  for (int i = 0; i < 3; i++)
    for (int j = 0; j < 3; j++) m.rot[3 * i + j] = z[3 * i] * t[j] + z[3 * i + 1] * t[3 + j] + z[3 * i + 2] * t[6 + j];
  // Specific force of gravity in the robot frame: R^T (0, 0, g).
  for (int i = 0; i < 3; i++) m.accel[i] = m.rot[6 + i] * b::kGravity;
  return m;
}

static bool near(double a, double c, double tol) { return std::fabs(a - c) <= tol; }

// A chip that has started (t = 400 ms) and runs `mode` from t = 500 ms.
static Bno055 running(int mode, const Bno055Motion &m, int placement = 1) {
  Bno055 c(placement, 0);
  c.setMotion(m, 0);
  put(c, b::OPR_MODE, static_cast<uint8_t>(mode), 500 * kMs);
  return c;
}

static void testStartupAndResetValues() {
  Bno055 c(1, 0);
  assert(!c.ack(0) && !c.ack(399 * kMs) && c.ack(400 * kMs));
  const uint64_t t = 400 * kMs;
  const uint8_t want[][2] = {{0x00, 0xA0}, {0x01, 0xFB}, {0x02, 0x32}, {0x03, 0x0F}, {0x04, 0x11}, {0x05, 0x03},
                             {0x06, 0x15}, {0x07, 0x00}, {0x35, 0x00}, {0x36, 0x0F}, {0x39, 0x00}, {0x3A, 0x00},
                             {0x3B, 0x80}, {0x3D, 0x10}, {0x3E, 0x00}, {0x3F, 0x00}, {0x40, 0x00}, {0x41, 0x24},
                             {0x42, 0x00}, {0x44, 0x40}, {0x4C, 0x40}, {0x54, 0x40}, {0x69, 0xE0}, {0x6A, 0x01}};
  for (const auto &w : want) assert(get(c, w[0], t) == w[1]);
  // Burst read with auto-increment: the four chip ids.
  uint8_t reg = 0, ids[4] = {};
  c.write(&reg, 1, t);
  c.read(ids, 4, t);
  assert(ids[0] == 0xA0 && ids[1] == 0xFB && ids[2] == 0x32 && ids[3] == 0x0F);
  // Page 1: sensor settings.
  put(c, b::PAGE_ID, 1, t);
  assert(get(c, 0x07, t) == 1 && get(c, 0x08, t) == 0x0D && get(c, 0x09, t) == 0x0B && get(c, 0x0A, t) == 0x38);
  assert(get(c, 0x16, t) == 0x0B && get(c, 0x1F, t) == 0x0A);
  put(c, 0x08, 0x0C, t);  // CONFIG mode: writable
  assert(get(c, 0x08, t) == 0x0C);
  put(c, b::PAGE_ID, 0, t);
  assert(get(c, 0x00, t) == 0xA0);
  // Data registers are zero in CONFIG mode.
  assert(get16(c, b::EUL_DATA, t) == 0 && get16(c, b::ACC_DATA + 4, t) == 0 && get(c, b::TEMP, t) == 0);
}

static void testModeSwitch() {
  Bno055 c(1, 0);
  c.setMotion(facing(kPi / 2), 0);
  const uint64_t t0 = 500 * kMs;
  put(c, b::OPR_MODE, b::NDOF, t0);
  assert(get(c, b::OPR_MODE, t0) == 0x1C);  // written at once...
  assert(get(c, b::SYS_STATUS, t0 + 6 * kMs) == 0 && get16(c, b::ACC_DATA + 4, t0 + 6 * kMs) == 0);
  // ... running after 7 ms: fusion, calibrated, data.
  assert(get(c, b::SYS_STATUS, t0 + 7 * kMs) == 5);
  assert(get(c, b::CALIB_STAT, t0 + 7 * kMs) == 0xFF);
  assert(get16(c, b::ACC_DATA + 4, t0 + 7 * kMs) == 981);  // 9.80665 m/s^2, 100 LSB per m/s^2
  assert(get(c, b::TEMP, t0 + 7 * kMs) == 25);
  // Settings are read-only outside CONFIG mode (OPR_MODE and PAGE_ID are not).
  put(c, b::UNIT_SEL, 0x81, t0 + 8 * kMs);
  assert(get(c, b::UNIT_SEL, t0 + 8 * kMs) == 0x80);
  // Back to CONFIG: 19 ms, then outputs at zero.
  const uint64_t t1 = 600 * kMs;
  put(c, b::OPR_MODE, b::CONFIG, t1);
  assert(get16(c, b::ACC_DATA + 4, t1 + 18 * kMs) == 981);
  assert(get16(c, b::ACC_DATA + 4, t1 + 19 * kMs) == 0 && get(c, b::SYS_STATUS, t1 + 19 * kMs) == 0);
  assert(get(c, b::CALIB_STAT, t1 + 19 * kMs) == 0);
  // IMU mode: relative fusion, no magnetometer, no system calibration.
  put(c, b::OPR_MODE, b::IMU, 700 * kMs);
  assert(get(c, b::CALIB_STAT, 707 * kMs) == 0x3C);
  assert(get16(c, b::MAG_DATA + 2, 707 * kMs) == 0);
  // A non-fusion mode: data of its sensors only, no fusion data.
  put(c, b::OPR_MODE, b::CONFIG, 800 * kMs);
  put(c, b::OPR_MODE, b::ACCONLY, 820 * kMs);
  assert(get(c, b::SYS_STATUS, 827 * kMs) == 6);
  assert(get16(c, b::ACC_DATA + 4, 827 * kMs) == 981 && get16(c, b::GRV_DATA + 4, 827 * kMs) == 0);
  assert(get16(c, b::QUA_DATA, 827 * kMs) == 0);
}

static void testReset() {
  Bno055 c(1, 0);
  put(c, b::OPR_MODE, b::NDOF, 500 * kMs);
  put(c, b::SYS_TRIGGER, 0x20, 600 * kMs);  // RST_SYS
  assert(!c.ack(600 * kMs) && !c.ack(1249 * kMs) && c.ack(1250 * kMs));
  assert(get(c, b::OPR_MODE, 1250 * kMs) == 0x10 && get(c, b::SYS_TRIGGER, 1250 * kMs) == 0);
}

static void testHeadingAbsolute() {
  // Magnetic north is +Y (bno055::northDeg = 90): facing +Y is heading 0, +X (east) 90,
  // -Y 180; clockwise grows.
  const double yaws[][2] = {{kPi / 2, 0}, {0, 90}, {-kPi / 2, 180}, {kPi, 270}, {kPi / 2 - 0.5, 28.6479}};
  for (const auto &y : yaws) {
    Bno055 c = running(b::NDOF, facing(y[0]));
    const double h = get16(c, b::EUL_DATA, 510 * kMs) / 16.0;
    assert(near(h, y[1], 0.07) || near(h, y[1] + 360, 0.07));
    assert(get16(c, b::EUL_DATA + 2, 510 * kMs) == 0 && get16(c, b::EUL_DATA + 4, 510 * kMs) == 0);
  }
  // Facing north, flat: the quaternion is the identity, the field is (0, H, -Z) uT.
  Bno055 c = running(b::NDOF, facing(kPi / 2));
  assert(get16(c, b::QUA_DATA, 510 * kMs) == 16384 && get16(c, b::QUA_DATA + 6, 510 * kMs) == 0);
  assert(get16(c, b::MAG_DATA, 510 * kMs) == 0);
  assert(get16(c, b::MAG_DATA + 2, 510 * kMs) == static_cast<int16_t>(std::lround(b::magHorizontalUt * 16)));
  assert(get16(c, b::MAG_DATA + 4, 510 * kMs) == static_cast<int16_t>(std::lround(-b::magDownUt * 16)));
  // Facing east: heading 90, the quaternion turns -90 deg about z.
  Bno055 e = running(b::NDOF, facing(0));
  const double w = get16(e, b::QUA_DATA, 510 * kMs) / 16384.0, z = get16(e, b::QUA_DATA + 6, 510 * kMs) / 16384.0;
  assert(near(w, std::cos(kPi / 4), 1e-3) && near(z, -std::sin(kPi / 4), 1e-3));
}

static void testHeadingRelative() {
  // IMU mode: heading 0 when the fusion starts, whatever the direction.
  Bno055 c = running(b::IMU, facing(1.0));
  assert(get16(c, b::EUL_DATA, 507 * kMs) == 0);
  // Turning 30 deg counter-clockwise: heading 330.
  c.setMotion(facing(1.0 + 30 / 57.29577951308232), 510 * kMs);
  assert(get16(c, b::EUL_DATA, 517 * kMs) == 330 * 16);
  // The reference stays until the next mode switch.
  put(c, b::OPR_MODE, b::CONFIG, 600 * kMs);
  put(c, b::OPR_MODE, b::IMU, 620 * kMs);
  assert(get16(c, b::EUL_DATA, 627 * kMs) == 0);
}

static void testOutputRates() {
  // NDOF: fusion and accelerometer every 10 ms, magnetometer every 50 ms.
  Bno055 c = running(b::NDOF, facing(kPi / 2));  // first output at 507 ms
  assert(get16(c, b::EUL_DATA, 507 * kMs) == 0);
  c.setMotion(facing(0), 510 * kMs);
  assert(get16(c, b::EUL_DATA, 516 * kMs) == 0);         // still the output of 507 ms
  assert(get16(c, b::EUL_DATA, 517 * kMs) == 90 * 16);   // new output at 517 ms
  assert(get16(c, b::MAG_DATA, 517 * kMs) == 0);         // magnetometer: 20 Hz, next at 557 ms
  assert(get16(c, b::MAG_DATA, 556 * kMs) == 0);
  assert(get16(c, b::MAG_DATA, 557 * kMs) != 0);
  // Non-fusion modes follow the sensor settings: accelerometer bandwidth 7.81 Hz, 15.6 Hz data.
  Bno055 a(1, 0);
  a.setMotion(facing(0), 0);
  put(a, b::PAGE_ID, 1, 400 * kMs);
  put(a, 0x08, 0x01, 400 * kMs);  // 4 g, 7.81 Hz
  put(a, b::PAGE_ID, 0, 400 * kMs);
  put(a, b::OPR_MODE, b::ACCONLY, 500 * kMs);
  assert(get16(a, b::ACC_DATA + 4, 507 * kMs) == 981);
  Bno055Motion up = facing(0);
  up.accel[2] = 2 * b::kGravity;
  a.setMotion(up, 510 * kMs);
  assert(get16(a, b::ACC_DATA + 4, 570 * kMs) == 981 && get16(a, b::ACC_DATA + 4, 571 * kMs) == 1961);
}

// Each output is the motion of the step its instant falls in, however late it is read
// (steps of 4 ms; IMU outputs every 10 ms from 507 ms).
static void testOutputInstants() {
  Bno055 c = running(b::IMU, facing(1.0));
  c.setMotion(facing(1.0 - 10 / 57.29577951308232), 508 * kMs);
  c.setMotion(facing(1.0 - 20 / 57.29577951308232), 512 * kMs);
  c.setMotion(facing(1.0 - 30 / 57.29577951308232), 516 * kMs);  // the output of 517 ms
  c.setMotion(facing(1.0 - 40 / 57.29577951308232), 520 * kMs);
  c.setMotion(facing(1.0 - 50 / 57.29577951308232), 524 * kMs);
  assert(get16(c, b::EUL_DATA, 526 * kMs) == 30 * 16);  // the first read since 507 ms
  assert(get16(c, b::EUL_DATA, 527 * kMs) == 50 * 16);  // 527 ms, in the step of 524 ms
  // A read in the step of an output instant sees the motion of that step.
  c.setMotion(facing(1.0 - 60 / 57.29577951308232), 536 * kMs);
  assert(get16(c, b::EUL_DATA, 537 * kMs) == 60 * 16);
}

static void testUnitsAndSensors() {
  Bno055Motion m = facing(kPi / 2);
  m.gyro[2] = 1.0;    // rad/s counter-clockwise
  m.accel[0] = 1.0;   // forward
  // P1: chip y = robot forward, chip z = up.
  Bno055 c = running(b::NDOF, m);
  assert(get16(c, b::GYR_DATA + 4, 510 * kMs) == std::lround(57.29577951308232 * 16));
  assert(get16(c, b::ACC_DATA + 2, 510 * kMs) == 100 && get16(c, b::ACC_DATA, 510 * kMs) == 0);
  assert(get16(c, b::LIA_DATA + 2, 510 * kMs) == 100 && get16(c, b::LIA_DATA + 4, 510 * kMs) == 0);
  assert(get16(c, b::GRV_DATA + 4, 510 * kMs) == 981);
  // UNIT_SEL in CONFIG mode: mg, rps, radians, Windows.
  put(c, b::OPR_MODE, b::CONFIG, 600 * kMs);
  put(c, b::UNIT_SEL, 0x07, 620 * kMs);
  put(c, b::OPR_MODE, b::NDOF, 620 * kMs);
  assert(get16(c, b::GYR_DATA + 4, 630 * kMs) == 900);
  assert(get16(c, b::ACC_DATA + 4, 630 * kMs) == 1000);
  // Heading 0 facing north: 0 rad; facing east: pi/2 rad = 1414 LSB.
  c.setMotion(facing(0), 635 * kMs);
  assert(get16(c, b::EUL_DATA, 640 * kMs) == std::lround(kPi / 2 * 900));
  // The gyroscope saturates at 2000 dps in the fusion modes.
  Bno055Motion fast = facing(kPi / 2);
  fast.gyro[2] = 50;
  Bno055 f = running(b::IMU, fast);
  assert(get16(f, b::GYR_DATA + 4, 510 * kMs) == 32000);
}

static void testTilt() {
  // Nose up 0.3 rad: Android pitch +0.3 rad, Windows -0.3 rad; right side down 0.2 rad: roll +0.2.
  const double c3 = std::cos(-0.3), s3 = std::sin(-0.3);
  const double noseUp[9] = {c3, 0, s3, 0, 1, 0, -s3, 0, c3};
  Bno055 c = running(b::NDOF, facing(kPi / 2, noseUp));
  assert(near(get16(c, b::EUL_DATA + 4, 510 * kMs), 0.3 * 57.29577951308232 * 16, 1));
  assert(get16(c, b::EUL_DATA + 2, 510 * kMs) == 0 && get16(c, b::EUL_DATA, 510 * kMs) == 0);
  put(c, b::OPR_MODE, b::CONFIG, 600 * kMs);
  put(c, b::UNIT_SEL, 0x00, 620 * kMs);
  put(c, b::OPR_MODE, b::NDOF, 620 * kMs);
  assert(near(get16(c, b::EUL_DATA + 4, 630 * kMs), -0.3 * 57.29577951308232 * 16, 1));
  const double c2 = std::cos(0.2), s2 = std::sin(0.2);
  const double rollRight[9] = {1, 0, 0, 0, c2, -s2, 0, s2, c2};
  Bno055 r = running(b::NDOF, facing(kPi / 2, rollRight));
  assert(near(get16(r, b::EUL_DATA + 2, 510 * kMs), 0.2 * 57.29577951308232 * 16, 1));
  assert(get16(r, b::EUL_DATA + 4, 510 * kMs) == 0);
  // Gravity follows the tilt: nose up, the chip's y axis (forward) points a little up.
  assert(near(get16(c, b::GRV_DATA + 2, 630 * kMs), b::kGravity * std::sin(0.3) * 100, 1));
}

static void testRemapAndPlacement() {
  Bno055Motion m = facing(kPi / 2);
  m.accel[0] = 1.0;  // forward: chip +y with P1
  Bno055 c(1, 0);
  c.setMotion(m, 0);
  put(c, b::AXIS_MAP_CONFIG, 0x00, 400 * kMs);  // x, y, z all from x: invalid, the old value stays
  assert(get(c, b::AXIS_MAP_CONFIG, 400 * kMs) == 0x24);
  put(c, b::AXIS_MAP_CONFIG, 0x21, 400 * kMs);  // swap x and y
  put(c, b::OPR_MODE, b::AMG, 500 * kMs);
  assert(get16(c, b::ACC_DATA, 510 * kMs) == 100 && get16(c, b::ACC_DATA + 2, 510 * kMs) == 0);
  put(c, b::AXIS_MAP_CONFIG, 0x24, 520 * kMs);  // not in CONFIG mode: ignored
  assert(get(c, b::AXIS_MAP_CONFIG, 520 * kMs) == 0x21);
  // Every placement, with its remap values, gives the outputs of P1.
  Bno055Motion turn = facing(0.7);
  turn.gyro[2] = 0.5;
  turn.accel[0] = 2.0;
  for (int p = 0; p < 8; p++) {
    Bno055 chip(p, 0);
    chip.setMotion(turn, 0);
    put(chip, b::AXIS_MAP_CONFIG, b::kPlacementConfig[p], 400 * kMs);
    put(chip, b::AXIS_MAP_SIGN, b::kPlacementSign[p], 400 * kMs);
    put(chip, b::OPR_MODE, b::NDOF, 500 * kMs);
    Bno055 ref = running(b::NDOF, turn);
    for (uint8_t reg = b::ACC_DATA; reg < b::TEMP; reg = static_cast<uint8_t>(reg + 2))
      assert(near(get16(chip, reg, 510 * kMs), get16(ref, reg, 510 * kMs), 1));
  }
  // A chip upside down (P4) without remap: heading turns the other way, z sees -g.
  Bno055 down(4, 0);
  down.setMotion(facing(kPi / 2 + 0.5), 0);
  put(down, b::OPR_MODE, b::NDOF, 500 * kMs);
  assert(get16(down, b::ACC_DATA + 4, 510 * kMs) == -981);
  // Upside down facing north (180 deg about the chip's x): heading 0, roll 0, pitch 180.
  Bno055 flat(4, 0);
  flat.setMotion(facing(kPi / 2), 0);
  put(flat, b::OPR_MODE, b::NDOF, 500 * kMs);
  assert(get16(flat, b::EUL_DATA, 510 * kMs) == 0 && get16(flat, b::EUL_DATA + 2, 510 * kMs) == 0);
  assert(std::abs(get16(flat, b::EUL_DATA + 4, 510 * kMs)) == 180 * 16);
}

// The quaternion is the rotation of the Euler angles (w >= 0), in any direction and tilt,
// with the chip top up or upside down (placements without their remap).
static void testQuaternionMatchesEuler() {
  const double deg = 57.29577951308232;
  for (int placement : {1, 4, 5, 6})
  for (double yaw = -3.0; yaw < 3.2; yaw += 0.7) {
    for (double tilt = -0.6; tilt < 0.7; tilt += 0.4) {
      const double c = std::cos(tilt), s = std::sin(tilt), c2 = std::cos(tilt / 2), s2 = std::sin(tilt / 2);
      // Tilt about x, then about y: neither angle is zero.
      const double t[9] = {c2, 0, s2, s * s2, c, -s * c2, -c * s2, s, c * c2};
      Bno055 chip = running(b::NDOF, facing(yaw, t), placement);
      const double h = get16(chip, b::EUL_DATA, 510 * kMs) / 16.0 / deg;
      const double r = get16(chip, b::EUL_DATA + 2, 510 * kMs) / 16.0 / deg;
      const double p = get16(chip, b::EUL_DATA + 4, 510 * kMs) / 16.0 / deg;  // Android: right-hand about x
      double q[4];
      for (int i = 0; i < 4; i++) q[i] = get16(chip, static_cast<uint8_t>(b::QUA_DATA + 2 * i), 510 * kMs) / 16384.0;
      assert(q[0] >= 0 && std::fabs(r) <= kPi / 2 + 1e-3);  // roll in [-90, 90], pitch takes the rest
      // Rotation of the quaternion applied to the chip's y axis, against Rz(-h) Rx(p) Ry(r) y.
      const double w = q[0], x = q[1], y = q[2], z = q[3];
      const double qy[3] = {2 * (x * y - w * z), 1 - 2 * (x * x + z * z), 2 * (y * z + w * x)};
      const double ey[3] = {std::sin(h) * std::cos(p), std::cos(h) * std::cos(p), std::sin(p)};
      const double qx[3] = {1 - 2 * (y * y + z * z), 2 * (x * y + w * z), 2 * (x * z - w * y)};
      const double ex[3] = {std::cos(h) * std::cos(r) + std::sin(h) * std::sin(p) * std::sin(r),
                            -std::sin(h) * std::cos(r) + std::cos(h) * std::sin(p) * std::sin(r),
                            -std::cos(p) * std::sin(r)};
      for (int i = 0; i < 3; i++) assert(near(qy[i], ey[i], 0.003) && near(qx[i], ex[i], 0.003));
    }
  }
}

int main() {
  testStartupAndResetValues();
  testModeSwitch();
  testReset();
  testHeadingAbsolute();
  testHeadingRelative();
  testOutputRates();
  testOutputInstants();
  testUnitsAndSensors();
  testTilt();
  testRemapAndPlacement();
  testQuaternionMatchesEuler();
  std::printf("PASS test_bno055\n");
  return 0;
}
