// Arduino core for the simulator (docs/SPEC.md §5), on top of icaro_hal time.
// main() is in arduino_main.cpp.
#include "Arduino.h"

#include <cstdarg>
#include <cstdio>
#include <cstring>
#include <string>

#include "arduino_sim/time_debt.h"
#include "icaro_hal.h"
#include "sim_models/noise.h"
#include "sim_models/uart.h"

namespace {

arduinosim::TimeDebt debt;
simmodels::Rng rng(1);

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

unsigned long millis() { return micros() / 1000; }

unsigned long micros() { return static_cast<unsigned long>(halMicros() + debt.pendingUs()); }

void delay(unsigned long ms) {
  debt.flushInto(halStep);  // short delays before this one count too
  halDelayMs(static_cast<uint32_t>(ms));
}

void delayMicroseconds(unsigned int us) { debt.add(us, halStep); }

void yield() {}

long map(long x, long inMin, long inMax, long outMin, long outMax) {
  if (inMax == inMin) return outMin;
  return (x - inMin) * (outMax - outMin) / (inMax - inMin) + outMin;
}

void randomSeed(unsigned long seed) { rng = simmodels::Rng(seed); }

long random(long howBig) { return howBig <= 0 ? 0 : static_cast<long>(rng.next() % static_cast<uint64_t>(howBig)); }

long random(long howSmall, long howBig) { return howBig <= howSmall ? howSmall : howSmall + random(howBig - howSmall); }

String::String(int v, int base) : s_(formatInteger(static_cast<unsigned long>(v < 0 ? -static_cast<long>(v) : v), base, v < 0)) {}
String::String(unsigned int v, int base) : s_(formatInteger(v, base, false)) {}
String::String(long v, int base) : s_(formatInteger(static_cast<unsigned long>(v < 0 ? -v : v), base, v < 0)) {}
String::String(unsigned long v, int base) : s_(formatInteger(v, base, false)) {}
String::String(long long v, int base)
    : s_(formatInteger(v < 0 ? 0ULL - static_cast<unsigned long long>(v) : static_cast<unsigned long long>(v), base,
                       v < 0)) {}
String::String(unsigned long long v, int base) : s_(formatInteger(v, base, false)) {}
String::String(float v, int digits) : s_(formatFloat(v, digits)) {}
String::String(double v, int digits) : s_(formatFloat(v, digits)) {}

HardwareSerial Serial;
HardwareSerial Serial1(1), Serial2(2), Serial3(3), Serial4(4), Serial5(5), Serial6(6), Serial7(7), Serial8(8);

namespace {

constexpr size_t kTxBuffer = 64;  // bytes the core queues before write() waits (AVR, Teensy)

double nowSeconds() { return micros() * 1e-6; }

}  // namespace

void HardwareSerial::begin(unsigned long baud) {
  if (port_ == 0) return;
  simmodels::serialPort(port_).toSketch.setRxBaud(static_cast<double>(baud), nowSeconds());
  simmodels::serialPort(port_).fromSketch.setTxBaud(static_cast<double>(baud));
}

void HardwareSerial::end() { begin(0); }

int HardwareSerial::available() {
  return port_ == 0 ? 0 : static_cast<int>(simmodels::serialPort(port_).toSketch.available(nowSeconds()));
}

int HardwareSerial::read() { return port_ == 0 ? -1 : simmodels::serialPort(port_).toSketch.read(nowSeconds()); }

int HardwareSerial::peek() { return port_ == 0 ? -1 : simmodels::serialPort(port_).toSketch.peek(nowSeconds()); }

int HardwareSerial::availableForWrite() {
  if (port_ == 0) return static_cast<int>(kTxBuffer);
  const size_t queued = simmodels::serialPort(port_).fromSketch.pendingTx(nowSeconds());
  return queued >= kTxBuffer ? 0 : static_cast<int>(kTxBuffer - queued);
}

void HardwareSerial::flush() {
  if (port_ == 0) {
    std::fflush(stdout);
    return;
  }
  while (simmodels::serialPort(port_).fromSketch.pendingTx(nowSeconds()) > 0) delayMicroseconds(50);
}

size_t HardwareSerial::write(uint8_t c) {
  if (port_ == 0) {
    std::fputc(c, stdout);
    if (c == '\n') std::fflush(stdout);
    return 1;
  }
  simmodels::UartLine &line = simmodels::serialPort(port_).fromSketch;
  if (line.txBaud() <= 0) return 0;  // port not opened with begin()
  while (line.pendingTx(nowSeconds()) >= kTxBuffer) delayMicroseconds(50);  // full queue: wait
  line.write(nowSeconds(), &c, 1);
  return 1;
}

int HardwareSerial::timedRead() {
  const unsigned long start = millis();
  do {
    const int c = read();
    if (c >= 0) return c;
    delay(1);
  } while (millis() - start < timeoutMs_);
  return -1;
}

size_t HardwareSerial::readBytes(char *buf, size_t n) {
  size_t count = 0;
  while (count < n) {
    const int c = timedRead();
    if (c < 0) break;
    buf[count++] = static_cast<char>(c);
  }
  return count;
}

size_t HardwareSerial::readBytesUntil(char terminator, char *buf, size_t n) {
  size_t count = 0;
  while (count < n) {
    const int c = timedRead();
    if (c < 0 || c == terminator) break;
    buf[count++] = static_cast<char>(c);
  }
  return count;
}

String HardwareSerial::readStringUntil(char terminator) {
  std::string s;
  for (int c = timedRead(); c >= 0 && c != terminator; c = timedRead()) s += static_cast<char>(c);
  return String(s.c_str());
}

size_t HardwareSerial::print(const char *s) {
  size_t n = 0;
  for (; *s; s++) n += write(static_cast<uint8_t>(*s));
  return n;
}

size_t HardwareSerial::print(long v, int base) {
  return print(formatInteger(static_cast<unsigned long>(v < 0 ? -v : v), base, v < 0 && base == DEC).c_str());
}

size_t HardwareSerial::print(unsigned long v, int base) { return print(formatInteger(v, base, false).c_str()); }

size_t HardwareSerial::print(long long v, int base) {
  const unsigned long long magnitude = v < 0 ? 0ULL - static_cast<unsigned long long>(v) : static_cast<unsigned long long>(v);
  return print(formatInteger(magnitude, base, v < 0 && base == DEC).c_str());
}

size_t HardwareSerial::print(unsigned long long v, int base) { return print(formatInteger(v, base, false).c_str()); }

size_t HardwareSerial::print(double v, int digits) { return print(formatFloat(v, digits).c_str()); }

size_t HardwareSerial::printf(const char *fmt, ...) {
  char buf[512];
  std::va_list args;
  va_start(args, fmt);
  const int n = std::vsnprintf(buf, sizeof buf, fmt, args);
  va_end(args);
  print(buf);
  return n < 0 ? 0 : static_cast<size_t>(n);
}

namespace arduinosim {

void setStepUs(uint32_t us) { debt.setStepUs(us); }

}  // namespace arduinosim
