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

void HardwareSerial::flush() { std::fflush(stdout); }

size_t HardwareSerial::print(const char *s) {
  const size_t n = std::fputs(s, stdout) >= 0 ? std::strlen(s) : 0;
  if (std::strchr(s, '\n')) std::fflush(stdout);
  return n;
}

size_t HardwareSerial::print(char c) {
  std::fputc(c, stdout);
  if (c == '\n') std::fflush(stdout);
  return 1;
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
