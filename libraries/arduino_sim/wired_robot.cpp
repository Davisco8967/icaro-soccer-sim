// WiredRobot (wired_robot.h): signals of docs/TEENSY_VIRTUALE.md §3.3. Never includes Webots.
#include "arduino_sim/wired_robot.h"

#include <algorithm>
#include <cmath>
#include <cstdlib>
#include <map>

#include "arduino_sim/boards.h"
#include "sim_models/live_json.h"

namespace arduinosim {

namespace {

bool activeLow(const simmodels::WiringItem &item, bool fallback) {
  if (item.flags.count("active_low")) return true;
  if (item.flags.count("active_high")) return false;
  return fallback;
}

}  // namespace

WiredRobot::WiredRobot(RobotIo &io, const std::string &wiring, uint64_t t, uint64_t stepNs, const std::string &i2cDevices)
    : io_(io), stepStart_(t), stepNs_(stepNs > 0 ? stepNs : 1) {
  const BoardInfo &b = board();
  wiring_ = simmodels::parseWiring(wiring, [](int n) { return analogInputPin(n); }, std::min(b.digitalPins, kMaxPins),
                                   b.title, i2cWireOf);
  problems_ = wiring_.errors;
  std::map<std::string, simmodels::I2cTable> tables;
  for (size_t from = 0; from < i2cDevices.size();) {
    const size_t end = std::min(i2cDevices.find_first_of("|\n", from), i2cDevices.size());
    const simmodels::I2cTable table = simmodels::parseI2cTable(i2cDevices.substr(from, end - from));
    if (table.error.empty()) {
      tables[table.name] = table;
    } else {
      problems_.push_back(table.error);
    }
    from = end + 1;
  }
  controls_.assign(wiring_.items.size(), 0);
  muxChannels_.resize(wiring_.muxes.size());
  for (size_t m = 0; m < wiring_.muxes.size(); m++) {
    muxChannels_[m].resize(static_cast<size_t>(1) << wiring_.muxes[m].select.size());
    inputs_[wiring_.muxes[m].sig] = {Source::Mux, static_cast<int>(m)};
  }
  auto count = [&](const std::string &kind) {
    if (kind == "ir") return io_.irCount();
    if (kind == "line") return io_.lineCount();
    if (kind == "ultrasonic") return io_.ultrasonicCount();
    if (kind == "motor" || kind == "encoder") return io_.motorCount();
    if (kind == "led") return io_.ledCount();
    return kMaxPins;  // devices that are only in the wiring
  };
  encoders_.resize(static_cast<size_t>(std::max(0, io_.motorCount())));
  sonars_.resize(static_cast<size_t>(std::max(0, io_.ultrasonicCount())));
  for (size_t i = 0; i < wiring_.items.size(); i++) {
    const simmodels::WiringItem &it = wiring_.items[i];
    const int n = static_cast<int>(i);
    if (it.index >= count(it.kind)) {
      problems_.push_back("wiring line " + std::to_string(it.line) + ": the robot has no " + it.kind + " " +
                          std::to_string(it.index) + " (it has " + std::to_string(count(it.kind)) + ")");
      continue;
    }
    Input in;
    in.item = n;
    if (it.kind == "ir") in.source = Source::Ir;
    if (it.kind == "line") in.source = Source::Line;
    if (it.kind == "ball") in.source = Source::Ball;
    if (it.kind == "button") in.source = Source::Button;
    if (it.kind == "battery") in.source = Source::Battery;
    if (it.kind == "switch" || it.kind == "push") in.source = Source::Switch;
    if (it.kind == "pot") in.source = Source::Pot;
    controls_[i] = controlValue(it);
    if (in.source != Source::None) {
      if (it.mux >= 0) {
        muxChannels_[it.mux][it.channel] = in;
      } else {
        inputs_[it.pin] = in;
      }
    }
    if (it.kind == "ultrasonic") {
      inputs_[it.pinOf("echo")] = {Source::Echo, n};
      actuatorsOf_[it.pinOf("trig")].push_back(n);
    }
    if (it.kind == "encoder") {
      inputs_[it.pinOf("a")] = {Source::EncoderA, n};
      inputs_[it.pinOf("b")] = {Source::EncoderB, n};
    }
    if (it.kind == "motor" || it.kind == "dribbler")
      for (const auto &kv : it.pins) actuatorsOf_[kv.second].push_back(n);
    if (it.kind == "kicker" || it.kind == "led" || it.kind == "buzzer") actuatorsOf_[it.pin].push_back(n);
    if (it.kind == "strip") {
      Strip &s = strips_[it.pin];
      s.item = n;
      s.data.assign(static_cast<size_t>(it.value("count", 0)) * (it.flags.count("rgbw") ? 4 : 3), 0);
    }
    if (it.kind == "imu" || it.kind == "sensor" || it.kind == "display") {  // powered with the board
      I2cSlot slot;
      slot.sda = it.pinOf("sda");
      slot.scl = it.pinOf("scl");
      slot.address = static_cast<uint8_t>(it.value("i2c", 0));
      if (it.kind == "imu") {
        slot.name = "bno055";
        auto d = std::make_unique<Bno055Device>(static_cast<int>(it.value("mount", 1)), t);
        slot.bno = d.get();
        slot.device = std::move(d);
      } else if (it.kind == "display") {
        slot.name = "ssd1306";
        auto d = std::make_unique<DisplayDevice>(static_cast<int>(it.value("height", 64)));
        slot.display = d.get();
        slot.device = std::move(d);
      } else {
        slot.name = it.name;
        auto table = tables.find(it.name);
        if (table == tables.end()) {
          problems_.push_back("wiring line " + std::to_string(it.line) + ": no I2C device \"" + it.name +
                              "\" in the robot's i2cDevices");
          continue;
        }
        bool have = true;
        for (const simmodels::I2cRegister &r : table->second.registers) {
          const std::string kind = r.quantity == "distanza" ? "ultrasonic" : r.quantity == "linea" ? "line"
                                                       : r.quantity == "encoder"               ? "encoder"
                                                                                               : "ir";
          if (r.fixed || !simmodels::i2cQuantities().at(r.quantity) || (r.index >= 0 && r.index < count(kind))) continue;
          problems_.push_back("I2C device " + it.name + ": the robot has no " + kind + " " + std::to_string(r.index));
          have = false;
        }
        if (!have) continue;
        auto d = std::make_unique<TableDevice>(table->second, t);
        slot.table = d.get();
        slot.device = std::move(d);
      }
      i2cDevices_.push_back(std::move(slot));
    }
  }
  // What is on each pin, for the test field of the app.
  auto use = [&](int pin, const std::string &what) {
    if (pin < 0 || pin >= kMaxPins) return;
    uses_[pin] += (uses_[pin].empty() ? "" : ", ") + what;
  };
  for (size_t m = 0; m < wiring_.muxes.size(); m++) {
    use(wiring_.muxes[m].sig, "mux " + std::to_string(m));
    for (size_t k = 0; k < wiring_.muxes[m].select.size(); k++)
      use(wiring_.muxes[m].select[k], "mux " + std::to_string(m) + " S" + std::to_string(k));
  }
  for (const simmodels::WiringItem &it : wiring_.items) {
    const std::string name = it.kind + (it.index >= 0 ? " " + std::to_string(it.index) : "");
    if (it.mux < 0) use(it.pin, name);
    std::map<int, std::string> named;  // one pin for two roles: "ultrasonic 0 echo/trig"
    for (const auto &kv : it.pins) named[kv.second] += (named[kv.second].empty() ? "" : "/") + kv.first;
    for (const auto &kv : named) use(kv.first, name + " " + kv.second);
  }
  readSensors(t);
  for (Encoder &e : encoders_) e.from = e.to;
  // The sketch starts with every actuator off.
  for (int p = 0; p < kMaxPins; p++)
    if (!actuatorsOf_[p].empty()) updateActuators(p, t);
}

void WiredRobot::readSensors(uint64_t t) {
  ir_.resize(static_cast<size_t>(std::max(0, io_.irCount())));
  for (size_t i = 0; i < ir_.size(); i++) ir_[i] = io_.irPulseUs(static_cast<int>(i));
  line_.resize(static_cast<size_t>(std::max(0, io_.lineCount())));
  for (size_t i = 0; i < line_.size(); i++) line_[i] = io_.lineRead(static_cast<int>(i));
  for (size_t i = 0; i < encoders_.size(); i++) {
    encoders_[i].from = encoders_[i].to;
    encoders_[i].to = io_.encoderCount(static_cast<int>(i));
  }
  ball_ = io_.ballInMouth();
  battery_ = io_.batteryVolts();
  if (!i2cDevices_.empty()) {
    simmodels::Bno055Motion motion;
    io_.imuMotion(&motion);
    for (I2cSlot &d : i2cDevices_) {
      if (d.bno) d.bno->chip.setMotion(motion, t);
      if (d.table)
        d.table->chip.update([&](const std::string &name, int index) { return quantity(name, index, motion, t); }, t);
    }
  }
  for (size_t i = 0; i < wiring_.items.size(); i++) controls_[i] = controlValue(wiring_.items[i]);
  const bool start = io_.startSignal();
  if (start && !start_) pressEnd_ = t + static_cast<uint64_t>(kButtonPressS * 1e9);
  start_ = start;
}

I2cDevice *WiredRobot::i2c(int sda, int scl, uint8_t address) {
  for (I2cSlot &d : i2cDevices_)
    if (d.sda == sda && d.scl == scl && d.address == address) {
      d.uses++;
      return d.device.get();
    }
  if (sda >= 0 && scl >= 0) i2cMisses_[sda << 16 | scl << 8 | address]++;
  return nullptr;
}

double WiredRobot::controlValue(const simmodels::WiringItem &item) const {
  if (item.kind != "switch" && item.kind != "push" && item.kind != "pot") return 0;
  double v = item.kind == "pot" ? item.value("value", 0) : (item.kind == "switch" && item.flags.count("on") ? 1 : 0);
  io_.control(item.kind, item.index, &v);
  if (item.kind == "pot") return std::min(1.0, std::max(0.0, v));
  return v >= 0.5 ? 1 : 0;
}

// The quantities of sim_models/i2c_table.h (i2cQuantities()).
double WiredRobot::quantity(const std::string &name, int index, const simmodels::Bno055Motion &m, uint64_t t) {
  using namespace simmodels::bno055;
  const double deg = 180 / std::acos(-1.0);
  const auto turn = [](double a) { return a - 360 * std::floor(a / 360); };  // 0..360
  const double yaw = std::atan2(m.rot[3], m.rot[0]) * deg;
  if (name == "direzione_oraria") return turn(northDeg - yaw);
  if (name == "direzione_antioraria") return turn(yaw - northDeg);
  if (name == "beccheggio") return std::asin(std::min(1.0, std::max(-1.0, m.rot[6]))) * deg;
  if (name == "rollio") return std::atan2(m.rot[7], m.rot[8]) * deg;
  if (name.compare(0, 5, "giro_") == 0) return m.gyro[name[5] - 'x'] * deg;
  if (name.compare(0, 4, "acc_") == 0) return m.accel[name[4] - 'x'] / kGravity;
  if (name.compare(0, 4, "mag_") == 0) {
    const double field[3] = {magHorizontalUt * std::cos(northDeg / deg), magHorizontalUt * std::sin(northDeg / deg), -magDownUt};
    const int k = name[4] - 'x';
    return m.rot[k] * field[0] + m.rot[3 + k] * field[1] + m.rot[6 + k] * field[2];
  }
  if (name == "batteria") return io_.batteryVolts();
  if (name == "corrente") return io_.batteryCurrent();
  if (name == "palla") return io_.ballInMouth() ? 1 : 0;
  if (name == "tempo") return static_cast<double>(t) / 1e6;
  if (name == "distanza") return io_.ultrasonicCm(index);
  if (name == "ir") return io_.irPulseUs(index);
  if (name == "linea") return io_.lineRead(index);
  if (name == "encoder") return io_.encoderCount(index);
  return 0;
}

void WiredRobot::strip(int pin, const uint8_t *data, size_t n) {
  auto it = strips_.find(pin);
  if (it == strips_.end()) return;
  // The first LEDs take their bytes; the ones the data does not reach keep their colour.
  std::copy(data, data + std::min(n, it->second.data.size()), it->second.data.begin());
  it->second.sent = true;
}

std::string WiredRobot::panelJson() const {
  static const char *const kHex = "0123456789abcdef";
  const auto list = [](const std::vector<std::string> &v) {
    std::string out = "[";
    for (size_t i = 0; i < v.size(); i++) out += (i ? "," : "") + v[i];
    return out + "]";
  };
  std::vector<std::string> controls, displays, strips, i2c;
  for (size_t i = 0; i < wiring_.items.size(); i++) {
    const simmodels::WiringItem &it = wiring_.items[i];
    if (it.kind != "switch" && it.kind != "push" && it.kind != "pot") continue;
    simmodels::JsonObject o;
    controls.push_back(o.string("kind", it.kind).number("n", it.index).number("pin", it.pin).number("value", controls_[i], 3).str());
  }
  for (const I2cSlot &d : i2cDevices_) {
    simmodels::JsonObject o;
    o.string("name", d.name).number("address", d.address).number("sda", d.sda).number("scl", d.scl);
    i2c.push_back(o.number("uses", static_cast<double>(d.uses), 15).str());
    if (!d.display) continue;
    simmodels::JsonObject s;
    const simmodels::Ssd1306 &c = d.display->chip;
    s.number("address", d.address).number("width", c.kWidth).number("height", c.height()).boolean("on", c.on());
    displays.push_back(s.boolean("pump", c.pump()).string("rows", c.hex()).str());
  }
  for (const auto &kv : i2cMisses_) {
    simmodels::JsonObject o;
    o.string("name", "").number("address", kv.first & 0xFF).number("sda", kv.first >> 16).number("scl", (kv.first >> 8) & 0xFF);
    i2c.push_back(o.number("uses", static_cast<double>(kv.second), 15).str());
  }
  for (const auto &kv : strips_) {
    const simmodels::WiringItem &it = wiring_.items[kv.second.item];
    const std::vector<uint8_t> &d = kv.second.data;
    const size_t bytes = it.flags.count("rgbw") ? 4 : 3;
    std::string colors;
    for (size_t k = 0; k + bytes <= d.size(); k += bytes)
      for (const size_t c : {size_t{1}, size_t{0}, size_t{2}}) {  // green first on the wire; white adds to the three
        const int v = std::min(255, d[k + c] + (bytes == 4 ? d[k + 3] : 0));
        colors += kHex[v >> 4];
        colors += kHex[v & 15];
      }
    simmodels::JsonObject o;
    strips.push_back(o.number("n", it.index).number("pin", kv.first).boolean("sent", kv.second.sent).string("colors", colors).str());
  }
  simmodels::JsonObject all;
  return all.raw("controls", list(controls)).raw("displays", list(displays)).raw("strips", list(strips)).raw("i2c", list(i2c)).str();
}

void WiredRobot::step(uint64_t t) {
  if (t > stepStart_) stepNs_ = t - stepStart_;
  stepStart_ = t;
  readSensors(t);
}

// ---- Inputs ---------------------------------------------------------------------
WiredRobot::Input WiredRobot::channelInput(int mux, uint64_t) const {
  const simmodels::WiringMux &m = wiring_.muxes[mux];
  size_t channel = 0;
  for (size_t k = 0; k < m.select.size(); k++)
    if (driven(m.select[k]) == 1) channel |= static_cast<size_t>(1) << k;
  return muxChannels_[mux][channel];
}

int32_t WiredRobot::encoderAt(int index, uint64_t t) const {
  const Encoder &e = encoders_[index];
  const int64_t d = static_cast<int64_t>(e.to) - e.from;
  if (d == 0) return e.to;
  // Counts of the last step spread evenly over this one: the edges come one step late,
  // but evenly spaced, as from a turning wheel.
  const uint64_t into = std::min(t > stepStart_ ? t - stepStart_ : 0, stepNs_);
  const uint64_t done = static_cast<uint64_t>(std::llabs(d)) * into / stepNs_;
  return e.from + static_cast<int32_t>(d > 0 ? static_cast<int64_t>(done) : -static_cast<int64_t>(done));
}

bool WiredRobot::buttonPressed(uint64_t t) const {
  for (const simmodels::WiringItem &it : wiring_.items)
    if (it.kind == "button") return it.flags.count("switch") ? start_ : t < pressEnd_;
  return false;
}

int WiredRobot::inputLevel(const Input &in, uint64_t t) {
  if (in.source == Source::None) return -1;
  if (in.source == Source::Mux) return inputLevel(channelInput(in.item, t), t);
  const simmodels::WiringItem &it = wiring_.items[in.item];
  switch (in.source) {
    case Source::Ir: {
      // TSSP output, active low: LOW for the pulse at the start of every period of the ball.
      const double w = ir_[it.index];
      if (w <= 0) return 1;
      return (t % kIrPeriodNs) < static_cast<uint64_t>(w * 1000) ? 0 : 1;
    }
    case Source::Echo: {
      const Sonar &s = sonars_[it.index];
      return t >= s.echoStart && t < s.echoEnd ? 1 : 0;
    }
    case Source::EncoderA:
    case Source::EncoderB: {
      // Quadrature: A leads B for positive counts (invert swaps them).
      const int32_t c = encoderAt(it.index, t);
      const int phase = static_cast<int>(((c % 4) + 4) % 4);
      const bool a = phase == 1 || phase == 2, b = phase >= 2;
      const bool wantA = (in.source == Source::EncoderA) != (it.flags.count("invert") > 0);
      return (wantA ? a : b) ? 1 : 0;
    }
    case Source::Ball:
      return ball_ != activeLow(it, false) ? 1 : 0;
    case Source::Button:
      return buttonPressed(t) ? (activeLow(it, true) ? 0 : 1) : -1;
    case Source::Switch:  // open: only the pull-up or the pull-down of the pin
      return controls_[in.item] > 0 ? (activeLow(it, true) ? 0 : 1) : -1;
    default: {
      const double v = inputAnalog(in, t);
      return v < 0 ? -1 : (v >= 0.5 ? 1 : 0);
    }
  }
}

double WiredRobot::inputAnalog(const Input &in, uint64_t t) {
  if (in.source == Source::None) return -1;
  if (in.source == Source::Mux) return inputAnalog(channelInput(in.item, t), t);
  const simmodels::WiringItem &it = wiring_.items[in.item];
  switch (in.source) {
    case Source::Ir:  // through an RC filter: the mean of the output
      return 1.0 - std::min(1.0, std::max(0.0, ir_[it.index] * 1000.0 / static_cast<double>(kIrPeriodNs)));
    case Source::Line:
      return std::min(1.0, std::max(0.0, line_[it.index] / 1023.0));
    case Source::Battery:
      return std::min(1.0, std::max(0.0, it.value("ratio", 1) * battery_ / board().vref));
    case Source::Pot:
      return controls_[in.item];
    case Source::Ball:
      if (it.values.count("present") || it.values.count("absent"))
        return std::min(1.0, std::max(0.0, (ball_ ? it.value("present", 1023) : it.value("absent", 0)) / 1023.0));
      return inputLevel(in, t);
    default: {
      const int l = inputLevel(in, t);
      return l < 0 ? -1.0 : l;
    }
  }
}

uint64_t WiredRobot::inputNextChange(const Input &in, uint64_t t) {
  if (in.source == Source::Mux) return inputNextChange(channelInput(in.item, t), t);
  if (in.source == Source::None) return kNever;
  const simmodels::WiringItem &it = wiring_.items[in.item];
  switch (in.source) {
    case Source::Ir: {
      const uint64_t w = static_cast<uint64_t>(ir_[it.index] * 1000);
      if (w == 0) return kNever;
      const uint64_t phase = t % kIrPeriodNs;
      return phase < w ? t + (w - phase) : t + (kIrPeriodNs - phase);
    }
    case Source::Echo: {
      const Sonar &s = sonars_[it.index];
      if (t < s.echoStart) return s.echoStart;
      if (t < s.echoEnd) return s.echoEnd;
      return kNever;
    }
    case Source::EncoderA:
    case Source::EncoderB: {
      const Encoder &e = encoders_[it.index];
      const uint64_t d = static_cast<uint64_t>(std::llabs(static_cast<int64_t>(e.to) - e.from));
      if (d == 0) return kNever;
      const uint64_t into = t > stepStart_ ? t - stepStart_ : 0;
      const uint64_t done = d * std::min(into, stepNs_) / stepNs_;
      if (done >= d) return kNever;
      // Next count (each count changes A or B).
      return stepStart_ + (stepNs_ * (done + 1) + d - 1) / d;
    }
    case Source::Button:
      if (!it.flags.count("switch") && t < pressEnd_) return pressEnd_;
      return kNever;
    default:
      return kNever;
  }
}

int WiredRobot::level(int pin, uint64_t t) {
  return pin >= 0 && pin < kMaxPins ? inputLevel(inputs_[pin], t) : -1;
}

double WiredRobot::analog(int pin, uint64_t t) {
  return pin >= 0 && pin < kMaxPins ? inputAnalog(inputs_[pin], t) : -1;
}

uint64_t WiredRobot::nextChange(int pin, uint64_t t) {
  return pin >= 0 && pin < kMaxPins ? inputNextChange(inputs_[pin], t) : kNever;
}

// ---- Outputs --------------------------------------------------------------------
double WiredRobot::mean(int pin) const { return pin >= 0 && outs_[pin].driving() ? outs_[pin].mean() : 0.0; }

int WiredRobot::driven(int pin) const { return pin >= 0 && outs_[pin].driving() && outs_[pin].mean() >= 0.5 ? 1 : 0; }

void WiredRobot::output(int pin, const PinOutput &out, uint64_t t) {
  if (pin < 0 || pin >= kMaxPins) return;
  outs_[pin] = out;
  updateActuators(pin, t);
}

std::string WiredRobot::pinsJson(uint64_t t) {
  static const char *const kModes[] = {"in", "out", "in_pullup", "in_pulldown", "out_od", "off"};
  std::string out = "[";
  for (int p = 0; p < kMaxPins; p++) {
    const PinOutput &o = outs_[p];
    const bool set = o.mode != PinMode::Input || o.level || o.duty >= 0 || o.servoUs || o.toneHz > 0;
    if (uses_[p].empty() && !set) continue;
    simmodels::JsonObject pin;
    pin.number("pin", p).string("use", uses_[p]).string("mode", kModes[static_cast<int>(o.mode)]);
    if (o.driving()) {
      pin.number("out", o.mean(), 3);
      if (o.servoUs) pin.number("servo_us", o.servoUs);
      if (o.toneHz > 0) pin.number("tone_hz", o.toneHz);
    } else if (level(p, t) >= 0) {
      pin.number("in", level(p, t)).number("analog", analog(p, t), 3);
    } else {  // nothing drives it: digitalRead gives the pull-up or LOW
      const bool pullUp = o.mode == PinMode::InputPullup || (o.mode == PinMode::Input && o.level);
      pin.number("in", pullUp ? 1 : 0).boolean("free", true);
    }
    out += (out.size() > 1 ? "," : "") + pin.str();
  }
  return out + "]";
}

void WiredRobot::updateActuators(int pin, uint64_t t) {
  for (int n : actuatorsOf_[pin]) {
    const simmodels::WiringItem &it = wiring_.items[n];
    if (it.kind == "motor" || it.kind == "dribbler") {
      double duty = 0;
      if (it.has("servo")) {
        // ESC: 1000-2000 µs (min=, max=) is stopped..full speed.
        const int us = outs_[it.pinOf("servo")].servoUs;
        const double lo = it.value("min", 1000), hi = it.value("max", 2000);
        duty = us > 0 && hi > lo ? std::min(1.0, std::max(0.0, (us - lo) / (hi - lo))) : 0;
      } else if (it.has("pwm") && it.has("in1")) {
        duty = mean(it.pinOf("pwm")) * (driven(it.pinOf("in1")) - driven(it.pinOf("in2")));
      } else if (it.has("in1")) {
        duty = mean(it.pinOf("in1")) - mean(it.pinOf("in2"));
      } else {
        duty = mean(it.pinOf("pwm")) * (!it.has("dir") || driven(it.pinOf("dir")) ? 1 : -1);
      }
      if (it.flags.count("invert")) duty = -duty;
      if (it.kind == "motor") {
        io_.setMotor(it.index, duty);
      } else {
        io_.setDribbler(duty);
      }
    } else if (it.kind == "kicker") {
      // A rising edge fires the solenoid.
      const bool high = mean(it.pin) > 0;
      if (high && !kickerHigh_) io_.kick(1);
      kickerHigh_ = high;
    } else if (it.kind == "led") {
      io_.setLed(it.index, mean(it.pin) > 0);
    } else if (it.kind == "buzzer") {
      const double hz = outs_[it.pin].toneHz > 0 ? outs_[it.pin].toneHz : (mean(it.pin) > 0 ? 1 : 0);
      if (hz != buzzerHz_) io_.tone(hz);
      buzzerHz_ = hz;
    } else if (it.kind == "ultrasonic") {
      // Falling edge of the trigger: the echo comes back after the burst.
      Sonar &s = sonars_[it.index];
      const int lvl = outs_[pin].driving() ? outs_[pin].level : 0;
      if (s.trigLevel == 1 && lvl == 0 && outs_[pin].driving()) {
        const double cm = std::max(0.0, io_.ultrasonicCm(it.index));
        s.echoStart = t + static_cast<uint64_t>(kSonarEchoDelayUs * 1000);
        s.echoEnd = s.echoStart + static_cast<uint64_t>(cm * kSonarUsPerCm * 1000);
      }
      s.trigLevel = lvl;
    }
  }
}

}  // namespace arduinosim
