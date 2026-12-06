// BNO055 (Bosch absolute orientation sensor) seen from its I2C registers, for the virtual
// Teensy (docs/TEENSY_VIRTUALE.md §3.6). Datasheet BST-BNO055-DS000 rev 1.8: register map
// pages 0 and 1 with their reset values (§4.2), start-up and reset times (table 0-2),
// operating modes and their switch times (§3.3), output data rates (table 3-14, §3.5),
// units (UNIT_SEL, §3.6.1), axis remap (§3.4), Euler angles and quaternion (§3.6.5).
//
// Conventions (docs/SPEC.md §1 for the robot frame: +X forward, +Y left, +Z up):
// - Placement P1 (the default) puts the chip flat, top up, its +Y axis towards the robot's
//   front and +X to the robot's right. P0..P7 are the placements of datasheet §3.4: with the
//   matching AXIS_MAP_CONFIG/SIGN the outputs come back to the P1 frame.
// - Heading 0 when the +Y axis of the (remapped) chip points to magnetic north, growing
//   clockwise seen from above (Bosch: heading is aligned to +Y). Absolute modes (COMPASS,
//   NDOF_FMC_OFF, NDOF) refer to magnetic north (bno055::northDeg in the field); relative
//   ones (IMU, M4G) to the heading when the fusion started.
// - Quaternion: rotation from the chip frame to the reference (x magnetic east, y magnetic
//   north, z up). Euler: heading about z, then pitch about x (±180°), then roll about y
//   (±90°); Android pitch (the reset value of UNIT_SEL) is the right-hand angle about x,
//   Windows pitch its opposite (table 3-13).
// The fusion is ideal: the orientation is the robot's, with the yaw error (drift, noise) of
// the simulator's IMU (sim_models/imu.h), at the instants of the output data rate. Calibration is complete as soon as a mode uses a
// sensor. Not simulated: interrupts (INT pin), power modes, self-test, magnetic
// disturbances of the robot, noise on roll, pitch and the x/y axes. Pure C++.
#ifndef SIM_MODELS_BNO055_H
#define SIM_MODELS_BNO055_H

#include <stddef.h>
#include <stdint.h>

#include <cmath>
#include <cstring>

namespace simmodels {

namespace bno055 {
// The Earth's field, WMM2025 at Naples (40.85 N, 14.27 E) in December 2026 (BGS calculator).
constexpr double magHorizontalUt = 25.2;  // [knob] uT, horizontal component of the Earth's field.
constexpr double magDownUt = 39.3;        // [knob] uT, vertical component (downwards).
constexpr double northDeg = 90;           // [knob] magnetic north on the field, degrees CCW from +X (90 = +Y).
constexpr double temperatureC = 25;       // [knob] degC, temperature of the chip (TEMP register).

constexpr double kGravity = 9.80665;
constexpr uint64_t kStartupNs = 400000000;   // table 0-2: from off to CONFIG mode (typ)
constexpr uint64_t kResetNs = 650000000;     // table 0-2: from reset (RST_SYS) to CONFIG mode (typ)
constexpr uint64_t kToConfigNs = 19000000;   // table 3-6: any mode to CONFIG
constexpr uint64_t kFromConfigNs = 7000000;  // table 3-6: CONFIG to any mode

// Registers of page 0 (table 4-2).
enum Reg : uint8_t {
  CHIP_ID = 0x00, ACC_ID = 0x01, MAG_ID = 0x02, GYR_ID = 0x03, SW_REV_LSB = 0x04, SW_REV_MSB = 0x05,
  BL_REV = 0x06, PAGE_ID = 0x07, ACC_DATA = 0x08, MAG_DATA = 0x0E, GYR_DATA = 0x14, EUL_DATA = 0x1A,
  QUA_DATA = 0x20, LIA_DATA = 0x28, GRV_DATA = 0x2E, TEMP = 0x34, CALIB_STAT = 0x35, ST_RESULT = 0x36,
  INT_STA = 0x37, SYS_CLK_STATUS = 0x38, SYS_STATUS = 0x39, SYS_ERR = 0x3A, UNIT_SEL = 0x3B,
  OPR_MODE = 0x3D, PWR_MODE = 0x3E, SYS_TRIGGER = 0x3F, TEMP_SOURCE = 0x40, AXIS_MAP_CONFIG = 0x41,
  AXIS_MAP_SIGN = 0x42, SIC_MATRIX = 0x43, ACC_OFFSET = 0x55, MAG_RADIUS_MSB = 0x6A
};
// Registers of page 1.
enum Reg1 : uint8_t { ACC_CONFIG = 0x08, MAG_CONFIG = 0x09, GYR_CONFIG_0 = 0x0A, INT_MSK = 0x0F, INT_EN = 0x10 };
enum Mode : uint8_t {
  CONFIG = 0, ACCONLY, MAGONLY, GYROONLY, ACCMAG, ACCGYRO, MAGGYRO, AMG, IMU, COMPASS, M4G, NDOF_FMC_OFF, NDOF
};

// AXIS_MAP_CONFIG and AXIS_MAP_SIGN of placement P0..P7 (datasheet §3.4).
constexpr uint8_t kPlacementConfig[8] = {0x21, 0x24, 0x24, 0x21, 0x24, 0x21, 0x21, 0x24};
constexpr uint8_t kPlacementSign[8] = {0x04, 0x00, 0x06, 0x02, 0x03, 0x01, 0x07, 0x05};
}  // namespace bno055

// The robot's motion at a simulation step, as the chip senses it.
struct Bno055Motion {
  double rot[9] = {1, 0, 0, 0, 1, 0, 0, 0, 1};      // robot frame -> world (ENU), row-major, yaw error included
  double gyro[3] = {0, 0, 0};                       // rad/s, robot frame
  double accel[3] = {0, 0, bno055::kGravity};       // m/s^2, robot frame, specific force (+g up at rest)
};

class Bno055 {
 public:
  // `placement`: P0..P7 (how the chip sits on the robot); `t`: power on (ns).
  Bno055(int placement, uint64_t t) {
    placement_ = placement >= 0 && placement < 8 ? placement : 1;
    reset(t, bno055::kStartupNs);
  }

  // The robot moves as `m` from `t` (the start of a simulation step) on. The outputs due before
  // `t` come from the previous motion: each output is the motion of the step it falls in.
  void setMotion(const Bno055Motion &m, uint64_t t) {
    if (t > 0) update(t - 1);
    motion_ = m;
  }

  // I2C (arduino_sim I2cDevice): no ACK while starting up or resetting.
  bool ack(uint64_t t) const { return t >= readyAt_; }

  size_t write(const uint8_t *data, size_t n, uint64_t t) {
    if (n == 0) return 0;
    update(t);
    pointer_ = data[0];
    for (size_t k = 1; k < n; k++) writeReg(pointer_++, data[k], t);
    return n;
  }

  // Burst reads see one consistent sample (datasheet §4.6: data registers are shadowed).
  void read(uint8_t *out, size_t n, uint64_t t) {
    update(t);
    for (size_t k = 0; k < n; k++) out[k] = regValue(pointer_++);
  }

  // Simulator and tests: a register as it reads now (does not move the pointer).
  uint8_t peek(int page, uint8_t addr, uint64_t t) {
    update(t);
    return page == 1 ? page1_[addr & 0x7F] : page0_[addr & 0x7F];
  }
  int mode() const { return page0_[bno055::OPR_MODE] & 0x0F; }

 private:
  static bool fusion(int m) { return m >= bno055::IMU; }
  static bool absolute(int m) { return m == bno055::COMPASS || m == bno055::NDOF_FMC_OFF || m == bno055::NDOF; }
  static bool usesAcc(int m) { return m == 1 || m == 4 || m == 5 || m == 7 || m >= bno055::IMU; }
  static bool usesMag(int m) { return m == 2 || m == 4 || m == 6 || m == 7 || (m >= bno055::COMPASS); }
  static bool usesGyr(int m) {
    return m == 3 || m == 5 || m == 6 || m == 7 || m == bno055::IMU || m == bno055::NDOF_FMC_OFF ||
           m == bno055::NDOF;
  }

  void reset(uint64_t t, uint64_t bootNs) {
    using namespace bno055;
    std::memset(page0_, 0, sizeof page0_);
    std::memset(page1_, 0, sizeof page1_);
    const uint8_t p0[][2] = {{CHIP_ID, 0xA0}, {ACC_ID, 0xFB}, {MAG_ID, 0x32}, {GYR_ID, 0x0F},
                             {SW_REV_LSB, 0x11}, {SW_REV_MSB, 0x03}, {BL_REV, 0x15}, {ST_RESULT, 0x0F},
                             {UNIT_SEL, 0x80}, {OPR_MODE, 0x10}, {AXIS_MAP_CONFIG, 0x24},
                             {SIC_MATRIX + 1, 0x40}, {SIC_MATRIX + 9, 0x40}, {SIC_MATRIX + 17, 0x40},
                             {MAG_RADIUS_MSB - 1, 0xE0}, {MAG_RADIUS_MSB, 0x01}};
    for (const auto &r : p0) page0_[r[0]] = r[1];
    const uint8_t p1[][2] = {{ACC_CONFIG, 0x0D}, {MAG_CONFIG, 0x0B}, {GYR_CONFIG_0, 0x38}, {0x11, 0x14},
                             {0x12, 0x03}, {0x13, 0x0F}, {0x14, 0xC0}, {0x15, 0x0A}, {0x16, 0x0B},
                             {0x18, 0x01}, {0x19, 0x19}, {0x1A, 0x01}, {0x1B, 0x19}, {0x1C, 0x01},
                             {0x1D, 0x19}, {0x1E, 0x04}, {0x1F, 0x0A}};
    for (const auto &r : p1) page1_[r[0]] = r[1];
    for (int k = 0; k < 16; k++) page1_[0x50 + k] = static_cast<uint8_t>(0xB0 + k);  // UNIQUE_ID
    page1_[PAGE_ID] = 1;
    page_ = 0;
    pointer_ = 0;
    readyAt_ = t + bootNs;
    activeMode_ = CONFIG;
    pending_ = false;
    for (uint64_t &n : next_) n = ~0ULL;
  }

  // ---- Writes ------------------------------------------------------------------------
  void writeReg(uint8_t addr, uint8_t v, uint64_t t) {
    using namespace bno055;
    addr &= 0x7F;
    if (addr == PAGE_ID) {
      page_ = v & 1;
      return;
    }
    const bool config = (page0_[OPR_MODE] & 0x0F) == CONFIG;
    if (page_ == 1) {
      // Sensor settings: in CONFIG mode only, but the interrupt registers always.
      if ((config && addr >= 0x08 && addr <= 0x1F && addr != 0x0E) || addr == INT_MSK || addr == INT_EN)
        page1_[addr] = v;
      return;
    }
    switch (addr) {
      case OPR_MODE:
        setMode(v & 0x0F, t);
        return;
      case SYS_TRIGGER:
        if (v & 0x20) {  // RST_SYS
          reset(t, kResetNs);
          return;
        }
        page0_[SYS_TRIGGER] = v & 0x80;  // CLK_SEL stays; RST_INT and Self_Test are one-shot
        return;
      case AXIS_MAP_CONFIG:
        if (config && validRemap(v)) page0_[AXIS_MAP_CONFIG] = v & 0x3F;  // invalid: the previous one stays
        return;
      default:
        break;
    }
    const bool writable = addr == UNIT_SEL || addr == PWR_MODE || addr == TEMP_SOURCE || addr == AXIS_MAP_SIGN ||
                          (addr >= SIC_MATRIX && addr <= MAG_RADIUS_MSB);
    if (config && writable) page0_[addr] = v;
  }

  static bool validRemap(uint8_t v) {
    const int x = v & 3, y = (v >> 2) & 3, z = (v >> 4) & 3;
    return x != 3 && y != 3 && z != 3 && x != y && y != z && x != z;
  }

  void setMode(int m, uint64_t t) {
    using namespace bno055;
    if (m > NDOF) m = CONFIG;  // reserved values
    const int from = page0_[OPR_MODE] & 0x0F;
    page0_[OPR_MODE] = static_cast<uint8_t>(0x10 | m);
    if (m == from) return;
    pending_ = true;
    switchAt_ = t + (m == CONFIG ? kToConfigNs : kFromConfigNs);
  }

  // ---- Outputs -----------------------------------------------------------------------
  // Output data rate (Hz) of sensor k (0 acc, 1 mag, 2 gyro, 3 fusion) in mode m.
  double rate(int k, int m) const {
    using namespace bno055;
    if (fusion(m)) {
      static const double r[5][4] = {{100, 0, 100, 100}, {20, 20, 0, 20}, {50, 50, 0, 50}, {100, 20, 100, 100},
                                     {100, 20, 100, 100}};  // table 3-14: IMU, COMPASS, M4G, NDOF_FMC_OFF, NDOF
      return r[m - IMU][k];
    }
    if (k == 0) return usesAcc(m) ? 2 * 7.8125 * (1 << ((page1_[ACC_CONFIG] >> 2) & 7)) : 0;  // ODR = 2 x bandwidth
    if (k == 1) {
      static const double odr[8] = {2, 6, 8, 10, 15, 20, 25, 30};  // table 3-10
      return usesMag(m) ? odr[page1_[MAG_CONFIG] & 7] : 0;
    }
    if (k == 2) {
      static const double odr[8] = {2000, 2000, 1000, 400, 200, 100, 200, 100};  // BMG160 rate of each bandwidth
      return usesGyr(m) ? odr[(page1_[GYR_CONFIG_0] >> 3) & 7] : 0;
    }
    return 0;
  }

  // Brings the registers to time t: mode switches that completed, new output data.
  void update(uint64_t t) {
    using namespace bno055;
    if (t < readyAt_) return;
    if (pending_ && t >= switchAt_) {
      pending_ = false;
      activeMode_ = page0_[OPR_MODE] & 0x0F;
      std::memset(page0_ + ACC_DATA, 0, TEMP + 1 - ACC_DATA);  // CONFIG mode: outputs reset to zero
      for (int k = 0; k < 4; k++) {
        const double hz = rate(k, activeMode_);
        next_[k] = hz > 0 ? switchAt_ : ~0ULL;
      }
      referenceSet_ = false;
      page0_[SYS_STATUS] = activeMode_ == CONFIG ? 0 : (fusion(activeMode_) ? 5 : 6);
      uint8_t calib = 0;
      if (fusion(activeMode_)) {
        calib = static_cast<uint8_t>((usesGyr(activeMode_) ? 0x30 : 0) | (usesAcc(activeMode_) ? 0x0C : 0) |
                                     (usesMag(activeMode_) ? 0x03 : 0) | (absolute(activeMode_) ? 0xC0 : 0));
      }
      page0_[CALIB_STAT] = calib;
    }
    if (activeMode_ == CONFIG) return;
    bool due[4] = {false, false, false, false};
    bool any = false;
    for (int k = 0; k < 4; k++) {
      if (next_[k] == ~0ULL || t < next_[k]) continue;
      const uint64_t period = static_cast<uint64_t>(1e9 / rate(k, activeMode_));
      next_[k] += ((t - next_[k]) / period + 1) * period;
      due[k] = any = true;
    }
    if (any) compute(due);
  }

  static void mul(const double a[9], const double b[9], double out[9]) {
    for (int i = 0; i < 3; i++)
      for (int j = 0; j < 3; j++) out[3 * i + j] = a[3 * i] * b[j] + a[3 * i + 1] * b[3 + j] + a[3 * i + 2] * b[6 + j];
  }
  static void apply(const double m[9], const double v[3], double out[3]) {
    for (int i = 0; i < 3; i++) out[i] = m[3 * i] * v[0] + m[3 * i + 1] * v[1] + m[3 * i + 2] * v[2];
  }
  static void applyT(const double m[9], const double v[3], double out[3]) {
    for (int i = 0; i < 3; i++) out[i] = m[i] * v[0] + m[3 + i] * v[1] + m[6 + i] * v[2];
  }
  static void rotZ(double a, double out[9]) {
    const double c = std::cos(a), s = std::sin(a);
    const double m[9] = {c, -s, 0, s, c, 0, 0, 0, 1};
    std::memcpy(out, m, sizeof m);
  }
  // Remap matrix of AXIS_MAP_CONFIG/SIGN: remapped = M x chip.
  static void remap(uint8_t config, uint8_t sign, double out[9]) {
    std::memset(out, 0, 9 * sizeof(double));
    for (int i = 0; i < 3; i++) out[3 * i + ((config >> (2 * i)) & 3)] = (sign >> (2 - i)) & 1 ? -1 : 1;
  }

  void put16(uint8_t addr, double v) {
    const double r = std::round(v);
    const int16_t s = static_cast<int16_t>(r > 32767 ? 32767 : (r < -32768 ? -32768 : r));
    page0_[addr] = static_cast<uint8_t>(s & 0xFF);
    page0_[addr + 1] = static_cast<uint8_t>((s >> 8) & 0xFF);
  }
  void put3(uint8_t addr, const double v[3], double scale) {
    for (int i = 0; i < 3; i++) put16(static_cast<uint8_t>(addr + 2 * i), v[i] * scale);
  }

  void compute(const bool due[4]) {
    using namespace bno055;
    const double kDeg = 57.29577951308232;
    const int m = activeMode_;
    const uint8_t unit = page0_[UNIT_SEL];
    // Chip frame -> robot frame: the P1 frame (x right, y forward, z up) times the placement.
    const double p1[9] = {0, 1, 0, -1, 0, 0, 0, 0, 1};
    double place[9], chipToRobot[9], chipToWorld[9], out[9], outToWorld[9];
    remap(kPlacementConfig[placement_], kPlacementSign[placement_], place);
    mul(p1, place, chipToRobot);
    mul(motion_.rot, chipToRobot, chipToWorld);
    // Outputs are in the remapped frame: chip = M^T x remapped.
    remap(page0_[AXIS_MAP_CONFIG], page0_[AXIS_MAP_SIGN], out);
    double outT[9] = {out[0], out[3], out[6], out[1], out[4], out[7], out[2], out[5], out[8]};
    mul(chipToWorld, outT, outToWorld);
    double outToRobot[9];
    mul(chipToRobot, outT, outToRobot);

    const double accScale = unit & 0x01 ? 1000 / kGravity : 100;  // mg or m/s^2 (1 m/s^2 = 100 LSB)
    double acc[3];
    applyT(outToRobot, motion_.accel, acc);
    if (due[0]) {
      const double range = fusion(m) ? 4 : static_cast<double>(2 << (page1_[ACC_CONFIG] & 3));  // g
      double clipped[3];
      for (int i = 0; i < 3; i++) clipped[i] = std::fmax(-range * kGravity, std::fmin(range * kGravity, acc[i]));
      put3(ACC_DATA, clipped, accScale);
    }
    if (due[1]) {
      // Earth's field in the world, seen by the chip (1 uT = 16 LSB).
      const double north = northDeg / kDeg;
      const double field[3] = {magHorizontalUt * std::cos(north), magHorizontalUt * std::sin(north), -magDownUt};
      double b[3];
      applyT(outToWorld, field, b);
      put3(MAG_DATA, b, 16);
    }
    if (due[2]) {
      static const double ranges[8] = {2000, 1000, 500, 250, 125, 125, 125, 125};
      const double range = fusion(m) ? 2000 : ranges[page1_[GYR_CONFIG_0] & 7];  // dps
      double g[3];
      applyT(outToRobot, motion_.gyro, g);
      for (int i = 0; i < 3; i++) g[i] = std::fmax(-range, std::fmin(range, g[i] * kDeg));
      put3(GYR_DATA, g, unit & 0x02 ? 900 / kDeg : 16);  // rps (900 LSB) or dps (16 LSB)
    }
    if (due[3] && fusion(m)) {
      // Reference frame: magnetic east, north, up; relative modes turn it so that the
      // heading is 0 when the fusion starts.
      double toRef[9], q[9];
      rotZ(-(northDeg - 90) / kDeg, toRef);
      mul(toRef, outToWorld, q);
      if (!absolute(m)) {
        if (!referenceSet_) {
          headingRef_ = std::atan2(q[1], q[4]);
          referenceSet_ = true;
        }
        double turn[9], rel[9];
        rotZ(headingRef_, turn);
        mul(turn, q, rel);
        std::memcpy(q, rel, sizeof rel);
      }
      euler(q, unit);
      quaternion(q);
      // Gravity in the chip (specific force of gravity: +g up), linear = accel - gravity.
      const double up[3] = {0, 0, kGravity};
      double grav[3], lin[3];
      applyT(q, up, grav);
      for (int i = 0; i < 3; i++) lin[i] = acc[i] - grav[i];
      put3(GRV_DATA, grav, accScale);
      put3(LIA_DATA, lin, accScale);
    }
    const double c = temperatureC;
    page0_[TEMP] = static_cast<uint8_t>(static_cast<int8_t>(std::lround(unit & 0x10 ? (c * 9 / 5 + 32) / 2 : c)));
  }

  // Heading (z, clockwise), pitch (x), roll (y): R = Rz(-h) Rx(p) Ry(r), roll in [-90, 90].
  void euler(const double r[9], uint8_t unit) {
    using namespace bno055;
    double h, p, ro;
    const double k = std::sqrt(r[6] * r[6] + r[8] * r[8]);
    if (k < 1e-9) {  // pitch +-90: heading and roll on the same axis
      ro = 0;
      p = r[7] > 0 ? kHalfPi : -kHalfPi;
      h = std::atan2(-r[3], r[0]);
    } else {
      const double s = r[8] < 0 ? -1 : 1;  // sign of cos(pitch)
      ro = std::atan2(-r[6] * s, r[8] * s);
      p = std::atan2(r[7], s * k);
      h = std::atan2(r[1] * s, r[4] * s);
    }
    if (h < 0) h += 2 * kPi;
    if (!(unit & 0x80)) p = -p;  // Windows: clockwise increases
    const double scale = unit & 0x04 ? 900 : 16 * 57.29577951308232;  // rad (900 LSB) or deg (16 LSB)
    put16(EUL_DATA, h * scale);
    put16(EUL_DATA + 2, ro * scale);
    put16(EUL_DATA + 4, p * scale);
  }

  void quaternion(const double r[9]) {
    using namespace bno055;
    double w, x, y, z;
    const double tr = r[0] + r[4] + r[8];
    if (tr > 0) {
      const double s = std::sqrt(tr + 1) * 2;
      w = s / 4, x = (r[7] - r[5]) / s, y = (r[2] - r[6]) / s, z = (r[3] - r[1]) / s;
    } else if (r[0] > r[4] && r[0] > r[8]) {
      const double s = std::sqrt(1 + r[0] - r[4] - r[8]) * 2;
      w = (r[7] - r[5]) / s, x = s / 4, y = (r[1] + r[3]) / s, z = (r[2] + r[6]) / s;
    } else if (r[4] > r[8]) {
      const double s = std::sqrt(1 + r[4] - r[0] - r[8]) * 2;
      w = (r[2] - r[6]) / s, x = (r[1] + r[3]) / s, y = s / 4, z = (r[5] + r[7]) / s;
    } else {
      const double s = std::sqrt(1 + r[8] - r[0] - r[4]) * 2;
      w = (r[3] - r[1]) / s, x = (r[2] + r[6]) / s, y = (r[5] + r[7]) / s, z = s / 4;
    }
    if (w < 0) w = -w, x = -x, y = -y, z = -z;
    const double q[4] = {w, x, y, z};
    for (int i = 0; i < 4; i++) put16(static_cast<uint8_t>(QUA_DATA + 2 * i), q[i] * 16384);
  }

  // The register at the pointer of the selected page (data registers are already up to date).
  uint8_t regValue(uint8_t addr) const { return page_ == 1 ? page1_[addr & 0x7F] : page0_[addr & 0x7F]; }

  static constexpr double kPi = 3.14159265358979323846;
  static constexpr double kHalfPi = kPi / 2;

  int placement_ = 1;
  Bno055Motion motion_;
  uint8_t page0_[128] = {}, page1_[128] = {};
  uint8_t page_ = 0, pointer_ = 0;
  uint64_t readyAt_ = 0;
  int activeMode_ = bno055::CONFIG;
  bool pending_ = false;
  uint64_t switchAt_ = 0;
  uint64_t next_[4] = {~0ULL, ~0ULL, ~0ULL, ~0ULL};
  bool referenceSet_ = false;
  double headingRef_ = 0;
};

}  // namespace simmodels

#endif
