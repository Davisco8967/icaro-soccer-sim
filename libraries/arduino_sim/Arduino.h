// Minimal Arduino core for sketches running in the simulator (docs/SPEC.md §5).
// Only what the sketches need: time (delay advances the simulation), Serial on
// stdout, math helpers, random, a small String. No pin emulation: hardware goes
// through icaro_hal.h. Never includes Webots headers.
#ifndef ARDUINO_SIM_ARDUINO_H
#define ARDUINO_SIM_ARDUINO_H

#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include <cmath>
#include <cstdlib>
#include <string>
#include <type_traits>

#define ARDUINO_SIM 1

typedef uint8_t byte;
typedef bool boolean;
typedef uint16_t word;

#define HIGH 1
#define LOW 0
#define DEC 10
#define HEX 16
#define OCT 8
#define BIN 2

#ifndef PI
#define PI 3.1415926535897932384626433832795
#endif
#define HALF_PI 1.5707963267948966192313216916398
#define TWO_PI 6.283185307179586476925286766559
#define DEG_TO_RAD 0.017453292519943295769236907684886
#define RAD_TO_DEG 57.295779513082320876798154814105

// ---- Flash strings and bits ----------------------------------------------------
// AVR habits that real sketches use: in the simulator flash is ordinary memory.
#define PROGMEM
#define F(s) (s)
#define PSTR(s) (s)
#define pgm_read_byte(addr) (*reinterpret_cast<const uint8_t *>(addr))
#define pgm_read_word(addr) (*reinterpret_cast<const uint16_t *>(addr))
#define pgm_read_dword(addr) (*reinterpret_cast<const uint32_t *>(addr))
#define pgm_read_float(addr) (*reinterpret_cast<const float *>(addr))
#define bit(b) (1UL << (b))
#define bitRead(value, b) (((value) >> (b)) & 0x01)
#define bitSet(value, b) ((value) |= (1UL << (b)))
#define bitClear(value, b) ((value) &= ~(1UL << (b)))
#define bitWrite(value, b, bitvalue) ((bitvalue) ? bitSet(value, b) : bitClear(value, b))
#define lowByte(w) (static_cast<uint8_t>((w) & 0xff))
#define highByte(w) (static_cast<uint8_t>((w) >> 8))

// ---- Time: simulated time, delay() advances the simulation -------------------
unsigned long millis();
unsigned long micros();
void delay(unsigned long ms);
// Short delays add up and advance the simulation once they reach a time step.
void delayMicroseconds(unsigned int us);
void yield();

// ---- Math ------------------------------------------------------------------
template <typename T, typename L, typename H>
inline T constrain(T x, L lo, H hi) {
  return x < static_cast<T>(lo) ? static_cast<T>(lo) : (x > static_cast<T>(hi) ? static_cast<T>(hi) : x);
}
template <typename A, typename B>
inline typename std::common_type<A, B>::type min(A a, B b) {
  return a < b ? a : b;
}
template <typename A, typename B>
inline typename std::common_type<A, B>::type max(A a, B b) {
  return a > b ? a : b;
}
long map(long x, long inMin, long inMax, long outMin, long outMax);
template <typename T>
inline T sq(T x) {
  return x * x;
}
inline double radians(double deg) { return deg * DEG_TO_RAD; }
inline double degrees(double rad) { return rad * RAD_TO_DEG; }

// ---- Random (deterministic: same seed, same sequence) -------------------------
void randomSeed(unsigned long seed);
long random(long howBig);
long random(long howSmall, long howBig);

// ---- String (subset) -------------------------------------------------------
class String {
 public:
  String(const char *s = "") : s_(s ? s : "") {}
  String(const std::string &s) : s_(s) {}
  String(char c) : s_(1, c) {}
  String(int v, int base = DEC);
  String(unsigned int v, int base = DEC);
  String(long v, int base = DEC);
  String(unsigned long v, int base = DEC);
  String(long long v, int base = DEC);
  String(unsigned long long v, int base = DEC);
  String(float v, int digits = 2);
  String(double v, int digits = 2);
  const char *c_str() const { return s_.c_str(); }
  unsigned int length() const { return static_cast<unsigned int>(s_.size()); }
  String &operator+=(const String &o) {
    s_ += o.s_;
    return *this;
  }
  friend String operator+(const String &a, const String &b) { return String(a.s_ + b.s_); }
  bool operator==(const String &o) const { return s_ == o.s_; }
  bool operator!=(const String &o) const { return s_ != o.s_; }
  char operator[](unsigned int i) const { return i < s_.size() ? s_[i] : 0; }
  int toInt() const { return atoi(s_.c_str()); }
  float toFloat() const { return static_cast<float>(atof(s_.c_str())); }

 private:
  std::string s_;
};

// ---- Serial: Serial prints on the Webots console (stdout); Serial1..Serial8 are UART
// ports with baud-rate timing and a 64-byte receive buffer (sim_models/uart.h), wired to
// what the robot has on them (e.g. the omni camera, IcaroRobot omniUartPort).
class HardwareSerial {
 public:
  explicit HardwareSerial(int port = 0) : port_(port) {}
  void begin(unsigned long baud);
  void begin(unsigned long baud, int /*config*/) { begin(baud); }
  void end();
  int available();
  int read();
  int peek();
  int availableForWrite();
  void flush();
  void setTimeout(unsigned long ms) { timeoutMs_ = ms; }
  size_t readBytes(char *buf, size_t n);
  size_t readBytes(uint8_t *buf, size_t n) { return readBytes(reinterpret_cast<char *>(buf), n); }
  size_t readBytesUntil(char terminator, char *buf, size_t n);
  String readStringUntil(char terminator);
  explicit operator bool() const { return true; }

  size_t print(const char *s);
  size_t print(const String &s) { return print(s.c_str()); }
  size_t print(char c) { return write(static_cast<uint8_t>(c)); }
  size_t print(int v, int base = DEC) { return print(static_cast<long>(v), base); }
  size_t print(unsigned int v, int base = DEC) { return print(static_cast<unsigned long>(v), base); }
  size_t print(long v, int base = DEC);
  size_t print(unsigned long v, int base = DEC);
  // int64_t is long long on macOS: without these, printing it would not compile there.
  size_t print(long long v, int base = DEC);
  size_t print(unsigned long long v, int base = DEC);
  size_t print(double v, int digits = 2);
  size_t println() { return print("\n"); }
  template <typename T>
  size_t println(T v) {
    const size_t n = print(v);
    return n + println();
  }
  template <typename T>
  size_t println(T v, int format) {
    const size_t n = print(v, format);
    return n + println();
  }
  size_t printf(const char *fmt, ...) __attribute__((format(printf, 2, 3)));
  size_t write(uint8_t c);
  size_t write(const uint8_t *buf, size_t n) {
    for (size_t i = 0; i < n; i++) write(buf[i]);
    return n;
  }
  size_t write(const char *buf, size_t n) { return write(reinterpret_cast<const uint8_t *>(buf), n); }

 private:
  int timedRead();
  int port_;
  unsigned long timeoutMs_ = 1000;
};

extern HardwareSerial Serial;
extern HardwareSerial Serial1, Serial2, Serial3, Serial4, Serial5, Serial6, Serial7, Serial8;

// ---- The sketch ------------------------------------------------------------
void setup();
void loop();

#endif
