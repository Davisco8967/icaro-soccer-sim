// Arduino core for the simulator (docs/SPEC.md §5, docs/TEENSY_VIRTUALE.md §3): the clock,
// interrupts and timers, String, Print/Stream, Serial and EEPROM. The pins are in pins.cpp,
// main() in arduino_main.cpp. On top of the icaro_hal time; never includes Webots.
#include "Arduino.h"

#include <algorithm>
#include <cctype>
#include <cstdarg>
#include <cstdio>
#include <cstring>
#include <deque>
#include <string>
#include <vector>

#include "EEPROM.h"
#include "arduino_sim/pin_bus.h"
#include "arduino_sim/time_debt.h"
#include "arduino_sim/usb_link.h"
#include "icaro_hal.h"
#include "sim_models/noise.h"
#include "sim_models/uart.h"

namespace {

arduinosim::TimeDebt debt;
simmodels::Rng rng(1);

// ---- Clock --------------------------------------------------------------------------
// halMicros() is 32 bits (71 minutes): extended to 64 bits here.
uint32_t lastHalUs = 0;
uint64_t halWraps = 0;
arduinosim::PinBus *bus = nullptr;

bool irqEnabled = true;
bool isrActive = false;
uint64_t isrSpentNs = 0;  // CPU time of the handlers, added after them

struct Timer {
  bool active = false;
  std::function<void()> callback;
  uint64_t periodNs = 0;
  uint64_t deadline = 0;
};
constexpr int kTimers = 4;  // PIT channels of the Teensy 4
Timer timers[kTimers];

uint64_t halNs() {
  const uint32_t us = halMicros();
  if (us < lastHalUs) halWraps += 1ULL << 32;
  lastHalUs = us;
  return (halWraps + us) * 1000ULL;
}

void usbService();

void stepSimulation() {
  halStep();
  const uint64_t t = halNs();
  if (bus) bus->step(t);
  arduinosim::pinsStepped(t);
  usbService();
}

void runIsr(const std::function<void()> &f) {
  isrActive = true;
  isrSpentNs += arduinosim::board().costs.interruptNs;
  f();
  isrActive = false;
}

uint64_t nextTimerNs() {
  uint64_t next = arduinosim::kNever;
  for (const Timer &t : timers)
    if (t.active && t.deadline < next) next = t.deadline;
  return next;
}

// Pin interrupts and due timers at time `now`.
void serviceInterrupts(uint64_t now) {
  arduinosim::pinsLatch(now);
  if (!irqEnabled) return;
  arduinosim::pinsRunPending([](void (*f)()) { runIsr(f); });
  for (Timer &t : timers) {
    if (!t.active || t.deadline > now) continue;
    // Late (interrupts were off): one call, as the hardware flag, then back on the period.
    while (t.deadline <= now) t.deadline += t.periodNs;
    const std::function<void()> callback = t.callback;  // end() inside it replaces t.callback
    runIsr(callback);
  }
}

std::string formatInteger(unsigned long long v, int base, bool negative) {
  if (base < 2 || base > 16) base = 10;
  std::string s;
  do {
    s.insert(s.begin(), "0123456789ABCDEF"[v % base]);
    v /= base;
  } while (v > 0);
  if (negative) s.insert(s.begin(), '-');
  return s;
}

std::string formatFloat(double v, int digits) {
  char buf[64];
  std::snprintf(buf, sizeof buf, "%.*f", digits < 0 ? 0 : digits, v);
  return buf;
}

}  // namespace

namespace arduinosim {

uint64_t nowNs() { return halNs() + debt.pendingNs(); }

void spend(uint64_t ns) {
  if (isrActive) {
    isrSpentNs += ns;
    return;
  }
  for (;;) {
    serviceInterrupts(nowNs());
    ns += isrSpentNs;
    isrSpentNs = 0;
    if (ns == 0) return;
    uint64_t chunk = std::min(ns, debt.untilStepNs());
    // Stop at the next pin change (its flag is latched even with interrupts off) or timer.
    const uint64_t now = nowNs();
    uint64_t next = pinsNextEventNs(now);
    if (irqEnabled) next = std::min(next, nextTimerNs());
    if (next > now && next - now < chunk) chunk = next - now;
    ns -= chunk;
    debt.addNs(chunk, stepSimulation);
  }
}

void spendCall(uint32_t ns) {
  if (ns > 0) spend(ns);
}

void stepNow() { stepSimulation(); }

uint64_t untilStepNs() { return debt.untilStepNs(); }

bool inInterrupt() { return isrActive; }

void setPinBus(PinBus *b) { bus = b; }

PinBus *pinBus() { return bus; }

void setStepUs(uint32_t us) { debt.setStepUs(us); }

#ifdef ARDUINO_SIM_TEENSY4
uint32_t cycleCount() { return static_cast<uint32_t>(nowNs() * (F_CPU / 1000000) / 1000); }

uint32_t &dummyRegister() {
  static uint32_t r = 0;
  return r;
}
#endif

}  // namespace arduinosim

// ---- Time ------------------------------------------------------------------------
unsigned long millis() {
  arduinosim::spendCall(arduinosim::board().costs.millisNs);
  return static_cast<unsigned long>(static_cast<uint32_t>(arduinosim::nowNs() / 1000000));
}

unsigned long micros() {
  arduinosim::spendCall(arduinosim::board().costs.microsNs);
  return static_cast<unsigned long>(static_cast<uint32_t>(arduinosim::nowNs() / 1000));
}

void delay(unsigned long ms) {
  if (arduinosim::board().real) {
    arduinosim::spend(static_cast<uint64_t>(ms) * 1000000);
    return;
  }
  // Generic board: whole simulation steps, as halDelayMs (short delays before count too).
  debt.flushInto(stepSimulation);
  const uint64_t stepUs = debt.stepUs();
  for (uint64_t i = 0; i < (static_cast<uint64_t>(ms) * 1000 + stepUs - 1) / stepUs; i++) stepSimulation();
}

void delayMicroseconds(unsigned int us) { arduinosim::spend(static_cast<uint64_t>(us) * 1000); }

void delayNanoseconds(uint32_t ns) { arduinosim::spend(ns); }

void yield() { arduinosim::spendCall(arduinosim::board().costs.yieldNs); }

void interrupts() {
  irqEnabled = true;
  if (!isrActive) arduinosim::spend(0);  // what came while they were off runs now
}

void noInterrupts() { irqEnabled = false; }

// ---- IntervalTimer ---------------------------------------------------------------
bool IntervalTimer::start(std::function<void()> callback, double periodUs) {
  end();
  if (!callback || !(periodUs > 0)) return false;
  for (int i = 0; i < kTimers; i++) {
    if (timers[i].active) continue;
    Timer &t = timers[i];
    t.callback = std::move(callback);
    t.periodNs = std::max<uint64_t>(1, static_cast<uint64_t>(periodUs * 1000 + 0.5));
    t.deadline = arduinosim::nowNs() + t.periodNs;
    t.active = true;
    slot_ = i;
    return true;
  }
  return false;  // all four in use
}

void IntervalTimer::change(double periodUs) {
  if (slot_ < 0 || !(periodUs > 0)) return;
  // As the Teensy: the new period starts after the current one.
  timers[slot_].periodNs = std::max<uint64_t>(1, static_cast<uint64_t>(periodUs * 1000 + 0.5));
}

void IntervalTimer::end() {
  if (slot_ < 0) return;
  timers[slot_] = Timer();
  slot_ = -1;
}

// ---- Math and random ----------------------------------------------------------------
#ifndef ARDUINO_SIM_TEENSY4  // the Teensy's map() is a template in Arduino.h
long map(long x, long inMin, long inMax, long outMin, long outMax) {
  if (inMax == inMin) return outMin;
  return (x - inMin) * (outMax - outMin) / (inMax - inMin) + outMin;
}
#endif

void randomSeed(unsigned long seed) { rng = simmodels::Rng(seed); }

long random(long howBig) { return howBig <= 0 ? 0 : static_cast<long>(rng.next() % static_cast<uint64_t>(howBig)); }

long random(long howSmall, long howBig) { return howBig <= howSmall ? howSmall : howSmall + random(howBig - howSmall); }

// ---- String ----------------------------------------------------------------------
String::String(unsigned char v, unsigned char base) : s_(formatInteger(v, base, false)) {}
String::String(int v, unsigned char base)
    : s_(formatInteger(v < 0 && base == DEC ? 0ULL - static_cast<unsigned long long>(v)
                                            : static_cast<unsigned int>(v),
                       base, v < 0 && base == DEC)) {}
String::String(unsigned int v, unsigned char base) : s_(formatInteger(v, base, false)) {}
String::String(long v, unsigned char base)
    : s_(formatInteger(v < 0 && base == DEC ? 0ULL - static_cast<unsigned long long>(v)
                                            : static_cast<unsigned long>(v),
                       base, v < 0 && base == DEC)) {}
String::String(unsigned long v, unsigned char base) : s_(formatInteger(v, base, false)) {}
String::String(long long v, unsigned char base)
    : s_(formatInteger(v < 0 && base == DEC ? 0ULL - static_cast<unsigned long long>(v)
                                            : static_cast<unsigned long long>(v),
                       base, v < 0 && base == DEC)) {}
String::String(unsigned long long v, unsigned char base) : s_(formatInteger(v, base, false)) {}
String::String(float v, unsigned char digits) : s_(formatFloat(v, digits)) {}
String::String(double v, unsigned char digits) : s_(formatFloat(v, digits)) {}

bool String::equalsIgnoreCase(const String &o) const {
  if (s_.size() != o.s_.size()) return false;
  for (size_t i = 0; i < s_.size(); i++)
    if (std::tolower(static_cast<unsigned char>(s_[i])) != std::tolower(static_cast<unsigned char>(o.s_[i])))
      return false;
  return true;
}

void String::getBytes(unsigned char *buf, unsigned int size, unsigned int index) const {
  if (!buf || size == 0) return;
  unsigned int n = 0;
  for (; index + n < s_.size() && n + 1 < size; n++) buf[n] = static_cast<unsigned char>(s_[index + n]);
  buf[n] = 0;
}

String String::substring(unsigned int from, unsigned int to) const {
  if (from > to) std::swap(from, to);
  if (from >= s_.size()) return String();
  return String(s_.substr(from, std::min<size_t>(to, s_.size()) - from));
}

void String::replace(const String &find, const String &with) {
  if (find.s_.empty()) return;
  for (size_t pos = s_.find(find.s_); pos != std::string::npos; pos = s_.find(find.s_, pos + with.s_.size()))
    s_.replace(pos, find.s_.size(), with.s_);
}

void String::toLowerCase() {
  for (char &c : s_) c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
}

void String::toUpperCase() {
  for (char &c : s_) c = static_cast<char>(std::toupper(static_cast<unsigned char>(c)));
}

void String::trim() {
  const size_t a = s_.find_first_not_of(" \t\r\n\f\v");
  if (a == std::string::npos) {
    s_.clear();
    return;
  }
  s_ = s_.substr(a, s_.find_last_not_of(" \t\r\n\f\v") - a + 1);
}

// ---- Print and Stream --------------------------------------------------------------
size_t Print::print(long v, int base) {
  const unsigned long long magnitude = v < 0 ? 0ULL - static_cast<unsigned long long>(v) : static_cast<unsigned long long>(v);
  // Arduino: a negative number in another base is printed as its unsigned bits, 32 of
  // them as on the board (long is 64 bits on most computers).
  if (base != DEC && v < 0)
    return v >= INT32_MIN ? print(static_cast<unsigned long>(static_cast<uint32_t>(v)), base)
                          : print(static_cast<unsigned long long>(v), base);
  return print(formatInteger(magnitude, base, v < 0).c_str());
}

size_t Print::print(unsigned long v, int base) { return print(formatInteger(v, base, false).c_str()); }

size_t Print::print(long long v, int base) {
  if (base != DEC && v < 0) return print(static_cast<unsigned long long>(v), base);
  const unsigned long long magnitude = v < 0 ? 0ULL - static_cast<unsigned long long>(v) : static_cast<unsigned long long>(v);
  return print(formatInteger(magnitude, base, v < 0).c_str());
}

size_t Print::print(unsigned long long v, int base) { return print(formatInteger(v, base, false).c_str()); }

size_t Print::print(double v, int digits) {
  if (std::isnan(v)) return print("nan");
  if (std::isinf(v)) return print("inf");
  return print(formatFloat(v, digits).c_str());
}

size_t Print::printf(const char *fmt, ...) {
  char buf[512];
  std::va_list args;
  va_start(args, fmt);
  const int n = std::vsnprintf(buf, sizeof buf, fmt, args);
  va_end(args);
  print(buf);
  return n < 0 ? 0 : static_cast<size_t>(n);
}

namespace {

// Waiting for a byte: the generic board waits whole milliseconds (as before), a real
// board polls every microsecond.
void waitForByte() {
  if (arduinosim::board().real) {
    arduinosim::spend(1000);
  } else {
    delay(1);
  }
}

}  // namespace

int Stream::timedRead() {
  const unsigned long start = millis();
  do {
    const int c = read();
    if (c >= 0) return c;
    waitForByte();
  } while (millis() - start < timeoutMs_);
  return -1;
}

int Stream::timedPeek() {
  const unsigned long start = millis();
  do {
    const int c = peek();
    if (c >= 0) return c;
    waitForByte();
  } while (millis() - start < timeoutMs_);
  return -1;
}

bool Stream::findUntil(const char *target, const char *terminator) {
  if (!target || !*target) return true;
  const size_t len = strlen(target), termLen = terminator ? strlen(terminator) : 0;
  size_t matched = 0, termMatched = 0;
  for (int c = timedRead(); c >= 0; c = timedRead()) {
    matched = c == target[matched] ? matched + 1 : (c == target[0] ? 1 : 0);
    if (matched == len) return true;
    if (termLen) {
      termMatched = c == terminator[termMatched] ? termMatched + 1 : (c == terminator[0] ? 1 : 0);
      if (termMatched == termLen) return false;
    }
  }
  return false;
}

long Stream::parseInt() {
  int c = timedPeek();
  while (c >= 0 && c != '-' && !std::isdigit(c)) {
    read();
    c = timedPeek();
  }
  if (c < 0) return 0;
  bool negative = false;
  long v = 0;
  if (c == '-') {
    negative = true;
    read();
    c = timedPeek();
  }
  while (c >= 0 && std::isdigit(c)) {
    v = v * 10 + (c - '0');
    read();
    c = timedPeek();
  }
  return negative ? -v : v;
}

float Stream::parseFloat() {
  int c = timedPeek();
  while (c >= 0 && c != '-' && c != '.' && !std::isdigit(c)) {
    read();
    c = timedPeek();
  }
  if (c < 0) return 0;
  std::string s;
  bool dot = false;
  if (c == '-') {
    s += '-';
    read();
    c = timedPeek();
  }
  while (c >= 0 && (std::isdigit(c) || (c == '.' && !dot))) {
    dot = dot || c == '.';
    s += static_cast<char>(c);
    read();
    c = timedPeek();
  }
  return static_cast<float>(atof(s.c_str()));
}

size_t Stream::readBytes(char *buf, size_t n) {
  size_t count = 0;
  while (count < n) {
    const int c = timedRead();
    if (c < 0) break;
    buf[count++] = static_cast<char>(c);
  }
  return count;
}

size_t Stream::readBytesUntil(char terminator, char *buf, size_t n) {
  size_t count = 0;
  while (count < n) {
    const int c = timedRead();
    if (c < 0 || c == terminator) break;
    buf[count++] = static_cast<char>(c);
  }
  return count;
}

String Stream::readString() {
  std::string s;
  for (int c = timedRead(); c >= 0; c = timedRead()) s += static_cast<char>(c);
  return String(s);
}

String Stream::readStringUntil(char terminator) {
  std::string s;
  for (int c = timedRead(); c >= 0 && c != terminator; c = timedRead()) s += static_cast<char>(c);
  return String(s);
}

// ---- Serial ----------------------------------------------------------------------
HardwareSerial Serial;
HardwareSerial Serial1(1), Serial2(2), Serial3(3), Serial4(4), Serial5(5), Serial6(6), Serial7(7), Serial8(8);

namespace {

constexpr size_t kTxBuffer = 64;  // bytes the core queues before write() waits (AVR, Teensy)
std::deque<uint8_t> usbRx;        // bytes from the host on the USB port

// USB port (usb_link.h): nullptr is the Webots console, always open.
arduinosim::UsbHost *usbHost = nullptr;
arduinosim::UsbFrameDecoder usbDecoder;
bool usbOpen = false;        // DTR: a Serial Monitor has the port open
uint64_t usbChangedNs = 0;  // when DTR last changed
// Teensy 4 core: Serial is true 15 ms after the host raises DTR (usb_serial.h).
constexpr uint64_t kUsbOpenDelayNs = 15000000;

double nowSeconds() { return static_cast<double>(arduinosim::nowNs()) * 1e-9; }

// At every simulation step: what the sketch wrote goes out, what the host sent comes in.
void usbService() {
  if (!usbHost) return;
  usbHost->flush();
  uint8_t buf[512];
  for (size_t n; (n = usbHost->read(buf, sizeof buf)) > 0;) {
    usbDecoder.feed(
        buf, n, [](uint8_t c) { usbRx.push_back(c); },
        [](bool open) {
          if (open == usbOpen) return;
          usbOpen = open;
          usbChangedNs = halNs();
        });
  }
}

// Waiting on the USB port (Serial false, nothing to read): the Teensy core runs yield(). The
// generic board spends no time there, so with the app's port it moves on by one step: the
// sketch would otherwise wait for ever with the simulation stopped.
void usbWait() {
  if (arduinosim::board().real) {
    yield();
  } else if (usbHost) {
    debt.flushInto(stepSimulation);
    stepSimulation();
  }
}

// A sketch that waits on a serial port (while (!Serial1.available()) {}) spends no simulated
// time, since those calls cost nothing: the bytes it waits for would never come and Webots
// would hang. After kSpinCalls empty calls with the clock standing still, time moves on:
// on a real board as much as those calls take on the hardware, on the generic one a step.
constexpr int kSpinCalls = 1000;
constexpr uint64_t kSpinNs = 50000;  // kSpinCalls calls of about 50 ns
void serialSpin() {
  static uint64_t at = arduinosim::kNever;
  static int calls = 0;
  const uint64_t now = arduinosim::nowNs();
  if (now != at) {
    at = now;
    calls = 0;
  }
  if (++calls < kSpinCalls) return;
  calls = 0;
  if (arduinosim::board().real) {
    arduinosim::spend(kSpinNs);
  } else {
    debt.flushInto(stepSimulation);
    stepSimulation();
  }
}

}  // namespace

void arduinosim::usbSerialInput(const uint8_t *data, size_t n) { usbRx.insert(usbRx.end(), data, data + n); }

void arduinosim::setUsbHost(UsbHost *host) {
  usbHost = host;
  usbOpen = false;
  usbChangedNs = 0;
  usbDecoder = UsbFrameDecoder();
}

void HardwareSerial::begin(unsigned long baud) {
  baud_ = static_cast<uint32_t>(baud);
  if (port_ == 0) return;
  simmodels::serialPort(port_).toSketch.setRxBaud(static_cast<double>(baud), nowSeconds());
  simmodels::serialPort(port_).fromSketch.setTxBaud(static_cast<double>(baud));
}

void HardwareSerial::end() { begin(0); }

HardwareSerial::operator bool() const {
  if (port_ != 0 || !usbHost) return true;
  const bool ready = usbOpen && arduinosim::nowNs() - usbChangedNs >= kUsbOpenDelayNs;
  if (!ready) usbWait();
  return ready;
}

bool HardwareSerial::dtr() const { return port_ != 0 || !usbHost || usbOpen; }

int HardwareSerial::available() {
  if (port_ == 0) {
    if (usbRx.empty()) usbHost ? usbWait() : serialSpin();
    return static_cast<int>(usbRx.size());
  }
  const int n = static_cast<int>(simmodels::serialPort(port_).toSketch.available(nowSeconds()));
  if (n == 0) serialSpin();
  return n;
}

int HardwareSerial::read() {
  if (port_ == 0) {
    if (usbRx.empty()) {
      serialSpin();
      return -1;
    }
    const int c = usbRx.front();
    usbRx.pop_front();
    return c;
  }
  const int c = simmodels::serialPort(port_).toSketch.read(nowSeconds());
  if (c < 0) serialSpin();
  return c;
}

int HardwareSerial::peek() {
  const int c = port_ == 0 ? (usbRx.empty() ? -1 : usbRx.front()) : simmodels::serialPort(port_).toSketch.peek(nowSeconds());
  if (c < 0) serialSpin();
  return c;
}

void HardwareSerial::clear() {
  if (port_ == 0) usbRx.clear();
  while (port_ != 0 && read() >= 0) {
  }
}

int HardwareSerial::availableForWrite() {
  if (port_ == 0) return static_cast<int>(kTxBuffer);
  const size_t queued = simmodels::serialPort(port_).fromSketch.pendingTx(nowSeconds());
  return queued >= kTxBuffer ? 0 : static_cast<int>(kTxBuffer - queued);
}

void HardwareSerial::flush() {
  if (port_ == 0) {
    if (usbHost)
      usbHost->flush();
    else
      std::fflush(stdout);
    return;
  }
  while (simmodels::serialPort(port_).fromSketch.pendingTx(nowSeconds()) > 0) delayMicroseconds(50);
}

size_t HardwareSerial::write(uint8_t c) {
  arduinosim::spendCall(arduinosim::board().costs.serialByteNs);
  if (port_ == 0) {
    if (usbHost) {  // the app's port: the bytes as they are
      usbHost->write(&c, 1);
      return 1;
    }
    // The console shows lines: println's '\r' is left out there.
    if (c != '\r') std::fputc(c, stdout);
    if (c == '\n') std::fflush(stdout);
    return 1;
  }
  simmodels::UartLine &line = simmodels::serialPort(port_).fromSketch;
  if (line.txBaud() <= 0) return 0;  // port not opened with begin()
  while (line.pendingTx(nowSeconds()) >= kTxBuffer) delayMicroseconds(50);  // full queue: wait
  line.write(nowSeconds(), &c, 1);
  return 1;
}

size_t HardwareSerial::write(const uint8_t *buf, size_t n) {
  size_t done = 0;
  for (size_t i = 0; i < n; i++) done += write(buf[i]);
  return done;
}

// ---- EEPROM ----------------------------------------------------------------------
namespace {

std::string eepromPath;
std::vector<uint8_t> eepromBytes;
bool eepromLoaded = false;

void eepromLoad() {
  if (eepromLoaded) return;
  eepromLoaded = true;
  eepromBytes.assign(static_cast<size_t>(arduinosim::board().eepromBytes), 0xFF);  // erased flash
  if (eepromPath.empty()) return;
  if (FILE *f = std::fopen(eepromPath.c_str(), "rb")) {
    const size_t n = std::fread(eepromBytes.data(), 1, eepromBytes.size(), f);
    (void)n;
    std::fclose(f);
  }
}

}  // namespace

namespace arduinosim {

void setEepromFile(const std::string &path) {
  eepromPath = path;
  eepromLoaded = false;
}

uint8_t eepromRead(int index) {
  eepromLoad();
  return index >= 0 && index < static_cast<int>(eepromBytes.size()) ? eepromBytes[index] : 0;
}

void eepromWrite(int index, uint8_t value) {
  eepromLoad();
  if (index < 0 || index >= static_cast<int>(eepromBytes.size()) || eepromBytes[index] == value) return;
  eepromBytes[index] = value;
  if (eepromPath.empty()) return;
  if (FILE *f = std::fopen(eepromPath.c_str(), "wb")) {
    std::fwrite(eepromBytes.data(), 1, eepromBytes.size(), f);
    std::fclose(f);
  }
}

int eepromLength() { return board().eepromBytes; }

}  // namespace arduinosim
