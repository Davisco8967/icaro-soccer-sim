// A generic I2C device described only by a table of registers (docs/ROADMAP.md fase 39): the
// component "dispositivo_i2c" of componenti/ (scripts/components.py), written in one line of
// text for the IcaroRobot field `i2cDevices`:
//
//   cmps12 width=1 bit7=0 period=0 boot=0 0x01=direzione_oraria:u8:0.7083:0:0 0x1e=255:u8:1:0:0:rw
//
// width: bytes per register address (1, or 2 for chips of 16-bit registers such as the INA219);
// bit7=1: bit 7 of the register address only asks for the auto-increment (ST chips);
// period: s between two updates of the measures (0: every simulation step); boot: s from the
// power on to the first acknowledge. Then <register>=<source>:<format>:<scale>:<zero>:<shift>[:rw],
// where the source is a number or a quantity of the simulated robot (i2cQuantities()) and the
// register holds round(value * scale + zero), kept within the format, shifted left by `shift`.
//
// The first byte written sets the register pointer, the next ones are written from there on
// (only where a register is "rw": the others keep their value); reads go on from the
// pointer. Both auto-increment. A register that is not in the table reads 0. Pure C++.
#ifndef SIM_MODELS_I2C_TABLE_H
#define SIM_MODELS_I2C_TABLE_H

#include <stddef.h>
#include <stdint.h>

#include <cmath>
#include <cstdlib>
#include <cstring>
#include <functional>
#include <map>
#include <sstream>
#include <string>
#include <vector>

namespace simmodels {

// Quantities a register can hold; true: one for each sensor, "distanza.2" is the third.
inline const std::map<std::string, bool> &i2cQuantities() {
  static const std::map<std::string, bool> q = {
      {"direzione_oraria", false},      // deg 0..360 from magnetic north, clockwise (a compass)
      {"direzione_antioraria", false},  // deg 0..360 from magnetic north, counter-clockwise
      {"beccheggio", false},            // deg, nose up positive
      {"rollio", false},                // deg, left side up positive
      {"giro_x", false},                // deg/s, robot frame (x forward, y left, z up)
      {"giro_y", false},
      {"giro_z", false},
      {"acc_x", false},                 // g, robot frame, +1 on z at rest
      {"acc_y", false},
      {"acc_z", false},
      {"mag_x", false},                 // uT, Earth's field (sim_models/bno055.h), robot frame
      {"mag_y", false},
      {"mag_z", false},
      {"batteria", false},              // V
      {"corrente", false},              // A from the battery
      {"palla", false},                 // 1 with the ball in the mouth
      {"tempo", false},                 // ms from the power on
      {"distanza", true},               // cm, ultrasonic sensor
      {"ir", true},                     // us, pulse of an IR sensor
      {"linea", true},                  // 0..1023, line sensor
      {"encoder", true},                // counts
  };
  return q;
}

struct I2cFormat {
  int bytes = 1;
  bool isSigned = false, big = false;
};

inline bool i2cFormat(const std::string &name, I2cFormat *out) {
  static const std::map<std::string, I2cFormat> f = {
      {"u8", {1, false, false}},    {"i8", {1, true, false}},     {"u16le", {2, false, false}}, {"u16be", {2, false, true}},
      {"i16le", {2, true, false}},  {"i16be", {2, true, true}},   {"u24le", {3, false, false}}, {"u24be", {3, false, true}},
      {"i24le", {3, true, false}},  {"i24be", {3, true, true}},   {"u32le", {4, false, false}}, {"u32be", {4, false, true}},
      {"i32le", {4, true, false}},  {"i32be", {4, true, true}}};
  auto it = f.find(name);
  if (it == f.end()) return false;
  *out = it->second;
  return true;
}

// `value` in the format, saturated, then shifted left.
inline void i2cEncode(double value, const I2cFormat &f, int shift, uint8_t *out) {
  const int bits = 8 * f.bytes;
  const double lo = f.isSigned ? -std::ldexp(1.0, bits - 1) : 0, hi = std::ldexp(1.0, f.isSigned ? bits - 1 : bits) - 1;
  double v = std::isfinite(value) ? std::floor(value + 0.5) : 0;
  v = std::floor((v < lo ? lo : v > hi ? hi : v));
  // A shifted value must fit too: the top of the range is what the field can hold.
  const double top = std::floor(hi / std::ldexp(1.0, shift)), bottom = std::ceil(lo / std::ldexp(1.0, shift));
  v = v > top ? top : v < bottom ? bottom : v;
  const uint64_t raw = static_cast<uint64_t>(static_cast<int64_t>(v) * (static_cast<int64_t>(1) << shift));
  for (int k = 0; k < f.bytes; k++) out[f.big ? f.bytes - 1 - k : k] = static_cast<uint8_t>(raw >> (8 * k));
}

struct I2cRegister {
  int address = 0;       // register address
  bool fixed = true;
  double number = 0;     // fixed: its value at the power on
  std::string quantity;  // otherwise the quantity and its sensor
  int index = 0;
  I2cFormat format;
  double scale = 1, zero = 0;
  int shift = 0;
  bool writable = false;
};

struct I2cTable {
  std::string name;
  int width = 1;
  bool bit7 = false;
  double period = 0, boot = 0;
  std::vector<I2cRegister> registers;
  std::string error;  // what is wrong with the text, "" if nothing
};

inline I2cTable parseI2cTable(const std::string &text) {
  I2cTable t;
  std::istringstream in(text);
  in >> t.name;
  if (t.name.empty()) {
    t.error = "empty I2C device";
    return t;
  }
  auto fail = [&](const std::string &why) { t.error = "I2C device " + t.name + ": " + why; };
  auto num = [](const std::string &s, double *out) {
    char *end = nullptr;
    *out = std::strtod(s.c_str(), &end);
    return !s.empty() && end && *end == '\0' && std::isfinite(*out);
  };
  for (std::string token; in >> token && t.error.empty();) {
    const size_t eq = token.find('=');
    if (eq == std::string::npos) {
      fail("\"" + token + "\" is not name=value");
      break;
    }
    const std::string key = token.substr(0, eq), value = token.substr(eq + 1);
    double v = 0;
    if (key == "width" || key == "bit7" || key == "period" || key == "boot") {
      if (!num(value, &v) || v < 0 || (key == "width" && v != 1 && v != 2)) fail("bad " + key);
      if (key == "width") t.width = static_cast<int>(v);
      if (key == "bit7") t.bit7 = v != 0;
      if (key == "period") t.period = v;
      if (key == "boot") t.boot = v;
      continue;
    }
    I2cRegister r;
    char *end = nullptr;
    const long address = std::strtol(key.c_str(), &end, 0);
    std::vector<std::string> part;
    std::istringstream spec(value);
    for (std::string p; std::getline(spec, p, ':');) part.push_back(p);
    if (key.empty() || !end || *end != '\0' || address < 0 || address > 255 || part.size() < 5 || part.size() > 6 ||
        !i2cFormat(part[1], &r.format) || !num(part[2], &r.scale) || !num(part[3], &r.zero) || !num(part[4], &v) || v < 0 ||
        v >= 8 * r.format.bytes || (part.size() == 6 && part[5] != "rw")) {
      fail("bad register \"" + token + "\"");
      break;
    }
    r.address = static_cast<int>(address);
    r.shift = static_cast<int>(v);
    r.writable = part.size() == 6;
    if (!num(part[0], &r.number)) {
      const size_t dot = part[0].find('.');
      r.fixed = false;
      r.quantity = part[0].substr(0, dot);
      if (dot != std::string::npos) r.index = std::atoi(part[0].c_str() + dot + 1);
      auto it = i2cQuantities().find(r.quantity);
      if (it == i2cQuantities().end() || it->second != (dot != std::string::npos)) fail("unknown quantity \"" + part[0] + "\"");
    }
    t.registers.push_back(r);
  }
  if (t.error.empty() && t.registers.empty()) fail("no registers");
  return t;
}

class I2cTableChip {
 public:
  // `quantity(name, index)`: the robot's value now. `t`: power on (ns).
  I2cTableChip(const I2cTable &table, uint64_t t) : table_(table), bootNs_(t + static_cast<uint64_t>(table.boot * 1e9)) {
    memory_.assign(static_cast<size_t>(256 * table_.width), 0);
    writable_.assign(memory_.size(), false);
    for (const I2cRegister &r : table_.registers) {
      if (r.fixed) put(r, r.number);
      if (r.writable)
        for (int k = 0; k < r.format.bytes; k++) writable_[at(r, k)] = true;
    }
  }

  // New measures, at most every `period`.
  void update(const std::function<double(const std::string &, int)> &quantity, uint64_t t) {
    if (updated_ && t < nextNs_) return;
    // On a grid, so that a period that is not a whole number of steps keeps its mean rate.
    const uint64_t period = static_cast<uint64_t>(table_.period * 1e9);
    nextNs_ = !updated_ || nextNs_ + period < t ? t + period : nextNs_ + period;
    updated_ = true;
    for (const I2cRegister &r : table_.registers)
      if (!r.fixed) put(r, quantity(r.quantity, r.index));
  }

  bool ack(uint64_t t) const { return t >= bootNs_; }

  size_t write(const uint8_t *data, size_t n) {
    if (n == 0) return 0;
    pointer_ = static_cast<size_t>(table_.bit7 ? data[0] & 0x7F : data[0]) * static_cast<size_t>(table_.width);
    for (size_t k = 1; k < n; k++) {
      if (writable_[pointer_]) memory_[pointer_] = data[k];
      pointer_ = (pointer_ + 1) % memory_.size();
    }
    return n;
  }

  void read(uint8_t *out, size_t n) {
    for (size_t k = 0; k < n; k++) {
      out[k] = memory_[pointer_];
      pointer_ = (pointer_ + 1) % memory_.size();
    }
  }

 private:
  size_t at(const I2cRegister &r, int k) const {
    return (static_cast<size_t>(r.address) * static_cast<size_t>(table_.width) + static_cast<size_t>(k)) % memory_.size();
  }
  void put(const I2cRegister &r, double value) {
    uint8_t b[4];
    i2cEncode(r.fixed ? value : value * r.scale + r.zero, r.format, r.shift, b);
    for (int k = 0; k < r.format.bytes; k++) memory_[at(r, k)] = b[k];
  }

  I2cTable table_;
  std::vector<uint8_t> memory_;
  std::vector<bool> writable_;
  size_t pointer_ = 0;
  uint64_t bootNs_ = 0, nextNs_ = 0;
  bool updated_ = false;
};

}  // namespace simmodels

#endif
