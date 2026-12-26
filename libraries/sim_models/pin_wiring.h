// Wiring of the simulated robot: which device is on which pin of the board
// (docs/TEENSY_VIRTUALE.md §3.2). One line per device, from the IcaroRobot field `wiring`:
//
//   ir 0-15 = 24 25 26 ...                          TSSP outputs, one pin each
//   line 0-15 = mux s0=20 s1=21 s2=22 s3=23 sig=A0  behind a multiplexer
//   ultrasonic 0 = trig=10 echo=11                  (or "= 10": one pin for both)
//   motor 0 = pwm=2 dir=6 [invert]                  or in1= in2=, or pwm= in1= in2=
//   encoder 0 = a=30 b=31 [invert]
//   kicker = 17
//   dribbler = pwm=12 [dir=]                        or in1= in2=, or servo=12 [min= max=]
//   ball = A2 [present=1023 absent=0] [active=high]
//   button = 44 [switch|start] [active=low]
//   led 0 = 13
//   buzzer = 43
//   battery = A1 ratio=0.2
//   imu = bno055 i2c=0x28 [sda=18 scl=19] [mount=p1] on the pins of an I2C bus (default
//                                                   Wire); mount: placement P0..P7 (sim_models/bno055.h)
//   sensor = cmps12 i2c=0x60 [sda= scl=]            a chip described by its registers: a component
//                                                   of componenti/ (sim_models/i2c_table.h)
//   display = ssd1306 i2c=0x3c [height=64] [sda= scl=]   OLED of 128x64 or 128x32
//   switch 0 = 30 [on] [active=low]                 a switch to GND, "on" at the start;
//   push 0 = 31 [active=low]                        a push button to GND;
//   pot 0 = A3 [value=0.5]                          a potentiometer, 0..1: moved from the app
//   strip 0 = 5 count=16 [rgbw]                     addressable LEDs (WS2812, SK6812 with rgbw)
//
// A pin is a number or A<n>; '#' starts a comment. scripts/robots.py checks the same
// syntax for the app (check_wiring). Pure C++.
#ifndef SIM_MODELS_PIN_WIRING_H
#define SIM_MODELS_PIN_WIRING_H

#include <cctype>
#include <cstdlib>
#include <functional>
#include <map>
#include <set>
#include <sstream>
#include <string>
#include <vector>

namespace simmodels {

struct WiringItem {
  std::string kind;                      // ir, line, ultrasonic, motor, encoder, led, kicker, ...
  int index = -1;                        // device index, -1 for the devices the robot has one of
  int pin = -1;                          // the device's own pin, or the signal pin of its mux
  int mux = -1;                          // Wiring::muxes index, -1 = on its own pin
  int channel = -1;                      // mux channel
  std::map<std::string, int> pins;       // named pins: pwm, dir, in1, in2, trig, echo, a, b, servo, sda, scl
  std::map<std::string, double> values;  // ratio, present, absent, min, max, i2c, mount
  std::set<std::string> flags;           // invert, start, switch, active_low, active_high, bno055, on, rgbw
  std::string name;                      // sensor: the component
  int line = 0;                          // line of the wiring text, for messages

  bool has(const std::string &name) const { return pins.count(name) > 0; }
  int pinOf(const std::string &name) const {
    auto it = pins.find(name);
    return it == pins.end() ? -1 : it->second;
  }
  double value(const std::string &name, double fallback) const {
    auto it = values.find(name);
    return it == values.end() ? fallback : it->second;
  }
};

struct WiringMux {
  std::vector<int> select;  // S0, S1... pins
  int sig = -1;
};

struct Wiring {
  std::vector<WiringItem> items;
  std::vector<WiringMux> muxes;
  std::vector<std::string> errors;
};

namespace wiringdetail {

inline std::string lower(std::string s) {
  for (char &c : s) c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
  return s;
}

inline bool integer(const std::string &s, long *out) {
  if (s.empty()) return false;
  char *end = nullptr;
  const long v = std::strtol(s.c_str(), &end, 0);  // 0x28 too
  if (!end || *end != '\0') return false;
  *out = v;
  return true;
}

inline bool number(const std::string &s, double *out) {
  if (s.empty()) return false;
  char *end = nullptr;
  const double v = std::strtod(s.c_str(), &end);
  if (!end || *end != '\0') return false;
  *out = v;
  return true;
}

}  // namespace wiringdetail

// Kinds of device, and whether they have an index ("ir 3") or are single ("kicker").
inline const std::set<std::string> &wiringIndexedKinds() {
  static const std::set<std::string> k = {"ir",  "line",   "ultrasonic", "motor", "encoder",
                                          "led", "switch", "push",       "pot",   "strip"};
  return k;
}
inline const std::set<std::string> &wiringSingleKinds() {
  static const std::set<std::string> k = {"kicker",  "dribbler", "ball", "button", "buzzer",
                                          "battery", "imu",      "sensor", "display"};
  return k;
}

// I2C devices and their addresses (7 bits).
inline bool wiringI2cAddressOk(const std::string &kind, long address) {
  if (kind == "sensor") return address >= 0x08 && address <= 0x77;  // the others are reserved by I2C
  if (kind == "display") return address == 0x3C || address == 0x3D;  // SSD1306: SA0 low or high
  return kind == "imu" && (address == 0x28 || address == 0x29);      // BNO055: COM3 low or high
}
constexpr int kWiringMaxStrip = 300;  // LEDs of a strip
constexpr int kWiringDefaultSda = 18, kWiringDefaultScl = 19;  // Wire on the Teensy 4

// Parses the wiring. `analogPin(n)` is the pin of A<n> on the board (-1 if none) and
// `pinCount` the number of digital pins; `boardName` is used in the messages.
// `i2cBus(sda, scl)` is the I2C bus (0 Wire, 1 Wire1...) on those pins, -1 if none; without
// it any pair is accepted as bus 0.
inline Wiring parseWiring(const std::string &text, const std::function<int(int)> &analogPin, int pinCount,
                          const std::string &boardName = "the board",
                          const std::function<int(int, int)> &i2cBus = nullptr) {
  using namespace wiringdetail;
  Wiring w;
  std::vector<std::string> lines;
  {
    std::string cur;
    for (char c : text) {
      if (c == '\n' || c == '|') {
        lines.push_back(cur);
        cur.clear();
      } else {
        cur += c;
      }
    }
    lines.push_back(cur);
  }
  std::map<int, std::string> used;  // pin -> what uses it
  for (size_t n = 0; n < lines.size(); n++) {
    const int lineNo = static_cast<int>(n) + 1;
    std::string line = lines[n];
    const size_t hash = line.find('#');
    if (hash != std::string::npos) line = line.substr(0, hash);
    for (char &c : line)
      if (c == ',' || c == '\t' || c == '\r') c = ' ';
    const size_t eq = line.find('=');
    std::istringstream headStream(line.substr(0, eq == std::string::npos ? line.size() : eq));
    std::vector<std::string> head;
    for (std::string t; headStream >> t;) head.push_back(lower(t));
    if (head.empty() && eq == std::string::npos) continue;  // blank line
    auto error = [&](const std::string &msg) {
      w.errors.push_back("wiring line " + std::to_string(lineNo) + " (" + lines[n] + "): " + msg);
    };
    if (eq == std::string::npos || head.empty()) {
      error("expected \"<device> [index] = <pins>\"");
      continue;
    }
    const std::string kind = head[0];
    const bool indexed = wiringIndexedKinds().count(kind) > 0;
    if (!indexed && !wiringSingleKinds().count(kind)) {
      error("unknown device \"" + kind + "\"");
      continue;
    }
    long first = -1, last = -1;
    if (indexed) {
      if (head.size() != 2) {
        error("\"" + kind + "\" needs an index or a range, e.g. " + kind + " 0 or " + kind + " 0-3");
        continue;
      }
      const size_t dash = head[1].find('-');
      if (dash == std::string::npos) {
        if (!integer(head[1], &first) || first < 0) {
          error("bad index \"" + head[1] + "\"");
          continue;
        }
        last = first;
      } else if (!integer(head[1].substr(0, dash), &first) || !integer(head[1].substr(dash + 1), &last) ||
                 first < 0 || last < first) {
        error("bad range \"" + head[1] + "\"");
        continue;
      }
    } else if (head.size() != 1) {
      error("\"" + kind + "\" takes no index");
      continue;
    }
    const long count = last - first + 1;

    // Right side: bare words (pins, flags) and name=value pairs.
    std::vector<std::string> bare;
    std::vector<std::pair<std::string, std::string>> named;
    {
      std::string rhs = line.substr(eq + 1);
      // "trig = 10" written with spaces: glue "name = value" back together.
      std::string glued;
      for (size_t i = 0; i < rhs.size(); i++) {
        if (rhs[i] == ' ') {
          size_t j = i;
          while (j < rhs.size() && rhs[j] == ' ') j++;
          if (j < rhs.size() && rhs[j] == '=') {
            i = j - 1;
            continue;
          }
          if (!glued.empty() && glued.back() == '=') continue;
        }
        glued += rhs[i];
      }
      std::istringstream rs(glued);
      for (std::string t; rs >> t;) {
        const size_t e = t.find('=');
        if (e == std::string::npos) {
          bare.push_back(t);
        } else {
          named.emplace_back(lower(t.substr(0, e)), t.substr(e + 1));
        }
      }
    }
    bool ok = true;
    auto pinOf = [&](const std::string &token, int *out) {
      long v = -1;
      if (!token.empty() && (token[0] == 'A' || token[0] == 'a')) {
        long a = -1;
        if (!integer(token.substr(1), &a) || a < 0) {
          error("bad pin \"" + token + "\"");
          return false;
        }
        v = analogPin(static_cast<int>(a));
        if (v < 0) {
          error(token + " does not exist on " + boardName);
          return false;
        }
      } else if (!integer(token, &v) || v < 0) {
        error("bad pin \"" + token + "\"");
        return false;
      }
      if (v >= pinCount) {
        error("pin " + std::to_string(v) + " does not exist on " + boardName);
        return false;
      }
      *out = static_cast<int>(v);
      return true;
    };
    auto claim = [&](int pin, const std::string &what) {
      auto it = used.find(pin);
      if (it != used.end() && it->second != what) {
        error("pin " + std::to_string(pin) + " is already used by " + it->second);
        ok = false;
        return;
      }
      used[pin] = what;
    };
    auto deviceName = [&](long i) { return indexed ? kind + " " + std::to_string(i) : kind; };

    WiringItem base;
    base.kind = kind;
    base.line = lineNo;
    std::map<std::string, int> namedPins;
    const std::set<std::string> pinNames = {"pwm", "dir", "in1", "in2", "trig", "echo", "a",  "b",
                                            "servo", "sig", "s0", "s1", "s2", "s3", "pin", "sda", "scl"};
    const std::set<std::string> valueNames = {"ratio", "present", "absent", "min", "max",
                                              "ch",    "i2c",     "mount",  "count", "height", "value"};
    for (const auto &kv : named) {
      if (pinNames.count(kv.first)) {
        int p = -1;
        if (!pinOf(kv.second, &p)) {
          ok = false;
          continue;
        }
        namedPins[kv.first] = p;
      } else if (valueNames.count(kv.first)) {
        double v = 0;
        long iv = 0;
        // mount=p3 (the datasheet's name) or mount=3.
        const bool placement = kv.first == "mount" && !kv.second.empty() && (kv.second[0] == 'p' || kv.second[0] == 'P');
        if (placement && integer(kv.second.substr(1), &iv)) {
          v = static_cast<double>(iv);
        } else if (integer(kv.second, &iv)) {
          v = static_cast<double>(iv);
        } else if (!number(kv.second, &v)) {
          error("bad value \"" + kv.second + "\" for " + kv.first);
          ok = false;
          continue;
        }
        base.values[kv.first] = v;
      } else if (kv.first == "active") {
        const std::string a = lower(kv.second);
        if (a != "low" && a != "high") {
          error("active must be low or high");
          ok = false;
          continue;
        }
        base.flags.insert("active_" + a);
      } else {
        error("unknown option \"" + kv.first + "\"");
        ok = false;
      }
    }
    // Bare words: pins, or flags.
    const std::set<std::string> flagNames = {"invert", "start", "switch", "mux", "bno055", "ssd1306", "on", "rgbw"};
    std::vector<int> barePins;
    for (const std::string &t : bare) {
      if (kind == "sensor" && base.name.empty()) {
        base.name = lower(t);
        continue;
      }
      if (flagNames.count(lower(t))) {
        base.flags.insert(lower(t));
        continue;
      }
      int p = -1;
      if (pinOf(t, &p)) {
        barePins.push_back(p);
      } else {
        ok = false;
      }
    }
    if (!ok) continue;

    auto onlyPins = [&](std::initializer_list<const char *> allowed) {
      for (const auto &kv : namedPins) {
        bool found = false;
        for (const char *a : allowed) found = found || kv.first == a;
        if (!found) {
          error("\"" + kv.first + "=\" is not an option of " + kind);
          return false;
        }
      }
      return true;
    };

    if (kind == "ir" || kind == "line") {
      if (base.flags.count("mux")) {
        if (!onlyPins({"s0", "s1", "s2", "s3", "sig"}) || !barePins.empty()) continue;
        WiringMux mux;
        for (const char *s : {"s0", "s1", "s2", "s3"}) {
          auto it = namedPins.find(s);
          if (it == namedPins.end()) break;
          mux.select.push_back(it->second);
        }
        if (!namedPins.count("sig") || mux.select.empty() ||
            namedPins.size() != mux.select.size() + 1) {
          error("a mux needs sig= and s0=, s1=... in order");
          continue;
        }
        mux.sig = namedPins["sig"];
        const long ch0 = static_cast<long>(base.value("ch", 0));
        if (ch0 < 0 || ch0 + count > (1L << mux.select.size())) {
          error("the mux has " + std::to_string(1L << mux.select.size()) + " channels");
          continue;
        }
        // Several groups may share the select pins; each mux has its own signal pin.
        int muxIndex = -1;
        for (size_t m = 0; m < w.muxes.size(); m++)
          if (w.muxes[m].sig == mux.sig && w.muxes[m].select == mux.select) muxIndex = static_cast<int>(m);
        if (muxIndex < 0) {
          claim(mux.sig, "mux sig " + std::to_string(w.muxes.size()));
          for (int s : mux.select) {
            auto it = used.find(s);
            if (it == used.end() || it->second.compare(0, 10, "mux select") != 0) claim(s, "mux select");
          }
          if (!ok) continue;
          w.muxes.push_back(mux);
          muxIndex = static_cast<int>(w.muxes.size()) - 1;
        }
        for (long i = first; i <= last; i++) {
          WiringItem it = base;
          it.index = static_cast<int>(i);
          it.pin = mux.sig;
          it.mux = muxIndex;
          it.channel = static_cast<int>(ch0 + (i - first));
          w.items.push_back(it);
        }
      } else {
        if (!onlyPins({}) || static_cast<long>(barePins.size()) != count) {
          if (ok) error(std::to_string(count) + " pins expected, " + std::to_string(barePins.size()) + " given");
          continue;
        }
        for (long i = first; i <= last; i++) claim(barePins[i - first], deviceName(i));
        if (!ok) continue;
        for (long i = first; i <= last; i++) {
          WiringItem it = base;
          it.index = static_cast<int>(i);
          it.pin = barePins[i - first];
          w.items.push_back(it);
        }
      }
      continue;
    }

    if (count > 1) {
      error("one " + kind + " per line");
      continue;
    }
    WiringItem it = base;
    it.index = indexed ? static_cast<int>(first) : -1;
    it.pins = namedPins;
    const std::string name = deviceName(first);
    if (kind == "ultrasonic") {
      if (!onlyPins({"trig", "echo"})) continue;
      if (barePins.size() == 1 && namedPins.empty()) {
        it.pins["trig"] = it.pins["echo"] = barePins[0];
      } else if (!barePins.empty() || !it.has("trig") || !it.has("echo")) {
        error("ultrasonic needs trig= and echo=, or one pin");
        continue;
      }
    } else if (kind == "motor" || kind == "dribbler") {
      if (!onlyPins({"pwm", "dir", "in1", "in2", "servo"})) continue;
      if (kind == "dribbler" && barePins.size() == 1 && namedPins.empty()) it.pins["pwm"] = barePins[0];
      const bool pwmDir = it.has("pwm") && !it.has("in1") && !it.has("in2");
      const bool inputs = it.has("in1") && it.has("in2") && !it.has("dir");
      const bool servo = kind == "dribbler" && it.has("servo") && it.pins.size() == 1;
      if ((!pwmDir && !inputs && !servo) || (it.has("servo") && !servo) ||
          (!barePins.empty() && !(kind == "dribbler" && namedPins.empty() && barePins.size() == 1))) {
        error(kind + " needs pwm= [dir=], in1= in2=, or pwm= in1= in2=" +
              std::string(kind == "dribbler" ? ", or servo=" : ""));
        continue;
      }
    } else if (kind == "encoder") {
      if (!onlyPins({"a", "b"}) || !barePins.empty() || !it.has("a") || !it.has("b")) {
        if (ok) error("encoder needs a= and b=");
        continue;
      }
    } else if (kind == "imu" || kind == "sensor" || kind == "display") {
      const bool named = kind == "sensor" ? !base.name.empty() : base.flags.count(kind == "imu" ? "bno055" : "ssd1306") > 0;
      if (!named || !base.values.count("i2c") || !barePins.empty()) {
        error(kind == "imu" ? "imu needs \"bno055 i2c=0x28\" (or 0x29)"
                            : (kind == "display" ? "display needs \"ssd1306 i2c=0x3c\" (or 0x3d)"
                                                 : "sensor needs the name of its component and i2c=, e.g. cmps12 i2c=0x60"));
        continue;
      }
      if (!onlyPins({"sda", "scl"})) continue;
      const double address = it.value("i2c", -1);
      if (!wiringI2cAddressOk(kind, static_cast<long>(address)) || address != static_cast<long>(address)) {
        error(kind == "imu" ? "the BNO055 answers at i2c=0x28 or i2c=0x29"
                            : (kind == "display" ? "the SSD1306 answers at i2c=0x3c or i2c=0x3d"
                                                 : "an I2C address goes from 0x08 to 0x77"));
        continue;
      }
      const double height = it.value("height", 64);
      if (height != 64 && height != 32) {
        error("height= is 64 or 32");
        continue;
      }
      const double mount = it.value("mount", 1);
      if (mount < 0 || mount > 7 || mount != static_cast<int>(mount)) {
        error("mount is the placement of the chip, p0..p7");
        continue;
      }
      if (it.has("sda") != it.has("scl")) {
        error("sda= and scl= go together");
        continue;
      }
      if (!it.has("sda")) {
        it.pins["sda"] = kWiringDefaultSda;
        it.pins["scl"] = kWiringDefaultScl;
      }
      const int sda = it.pinOf("sda"), scl = it.pinOf("scl");
      const int bus = i2cBus ? i2cBus(sda, scl) : 0;
      if (bus < 0) {
        error("sda=" + std::to_string(sda) + " scl=" + std::to_string(scl) + " are not the pins of an I2C bus of " +
              boardName);
        continue;
      }
      bool taken = false;
      for (const WiringItem &other : w.items)
        taken = taken || (other.pinOf("sda") == sda && other.pinOf("scl") == scl &&
                          other.value("i2c", -1) == address);
      if (taken) {
        error("another device answers at this address on these pins");
        continue;
      }
      // Devices on the same bus share its pins.
      const std::string wire = bus == 0 ? "Wire" : "Wire" + std::to_string(bus);
      claim(sda, wire + " SDA");
      claim(scl, wire + " SCL");
      if (!ok) continue;
      w.items.push_back(it);
      continue;
    } else {
      // One pin: kicker, ball, button, buzzer, battery, led, switch, push, pot, strip.
      if (!namedPins.empty() || barePins.size() != 1) {
        error(kind + " needs one pin");
        continue;
      }
      it.pin = barePins[0];
      if (kind == "battery" && !(it.value("ratio", 0) > 0 && it.value("ratio", 0) <= 1)) {
        error("battery needs ratio= (0..1], the voltage divider: V_pin = ratio x V_battery");
        continue;
      }
      const double value = it.value("value", 0), leds = it.value("count", 0);
      if (kind == "pot" && !(value >= 0 && value <= 1)) {
        error("value= goes from 0 to 1");
        continue;
      }
      if (kind == "strip" && !(leds >= 1 && leds <= kWiringMaxStrip && leds == static_cast<int>(leds))) {
        error("strip needs count=, its LEDs (1 to " + std::to_string(kWiringMaxStrip) + ")");
        continue;
      }
    }
    if (it.pin >= 0) claim(it.pin, name);
    for (const auto &kv : it.pins)
      if (!(kind == "ultrasonic" && kv.first == "echo" && kv.second == it.pinOf("trig"))) claim(kv.second, name);
    if (!ok) continue;
    w.items.push_back(it);
  }
  return w;
}

}  // namespace simmodels

#endif
