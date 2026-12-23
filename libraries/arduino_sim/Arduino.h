// Arduino core for sketches running in the simulator (docs/SPEC.md §5,
// docs/TEENSY_VIRTUALE.md §3). Time is simulated time: delay() advances the simulation.
// Pins read and drive the simulated robot through its wiring (pins.cpp, wired_robot.cpp);
// the icaro_hal.h functions work too. With a real board (boards.h: Teensy 4.1/4.0) the
// macros, pin names and CPU time of that board; without one, the "generic" core of the
// icaro_hal examples. Never includes Webots headers.
#ifndef ARDUINO_SIM_ARDUINO_H
#define ARDUINO_SIM_ARDUINO_H

#include <math.h>
#include <stdarg.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include <cmath>
#include <cstdlib>
#include <functional>
#include <string>
#include <type_traits>

#include "boards.h"  // and core_macros.h: ARDUINO_SIM, ARDUINO...

typedef uint8_t byte;
typedef bool boolean;
typedef uint16_t word;

#define HIGH 1
#define LOW 0
#define INPUT 0
#define OUTPUT 1
#define INPUT_PULLUP 2
#define INPUT_PULLDOWN 3
#define OUTPUT_OPENDRAIN 4
#define INPUT_DISABLE 5
#define FALLING 2
#define RISING 3
#define CHANGE 4
#define LSBFIRST 0
#define MSBFIRST 1
#define DEC 10
#define HEX 16
#define OCT 8
#define BIN 2
#define DEFAULT 0
#define EXTERNAL 1
#define INTERNAL 2

#ifndef PI
#define PI 3.1415926535897932384626433832795
#endif
#define HALF_PI 1.5707963267948966192313216916398
#define TWO_PI 6.283185307179586476925286766559
#define DEG_TO_RAD 0.017453292519943295769236907684886
#define RAD_TO_DEG 57.295779513082320876798154814105
#define EULER 2.718281828459045235360287471352

// ---- Flash strings and bits ----------------------------------------------------
// AVR habits that real sketches use: in the simulator flash is ordinary memory. F("...")
// has the type of the real cores, so libraries with __FlashStringHelper overloads compile.
class __FlashStringHelper;
#define PROGMEM
#define PSTR(s) (s)
#define F(s) (reinterpret_cast<const __FlashStringHelper *>(PSTR(s)))
#define FLASHMEM
#define DMAMEM
#define EXTMEM
#define FASTRUN
#define pgm_read_byte(addr) (*reinterpret_cast<const uint8_t *>(addr))
#define pgm_read_word(addr) (*reinterpret_cast<const uint16_t *>(addr))
#define pgm_read_dword(addr) (*reinterpret_cast<const uint32_t *>(addr))
#define pgm_read_float(addr) (*reinterpret_cast<const float *>(addr))
#define pgm_read_ptr(addr) (*reinterpret_cast<void *const *>(addr))
#define strcpy_P strcpy
#define strncpy_P strncpy
#define strcmp_P strcmp
#define strlen_P strlen
#define memcpy_P memcpy
#define sprintf_P sprintf
#define bit(b) (1UL << (b))
#define _BV(b) (1UL << (b))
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
void delayNanoseconds(uint32_t ns);
void yield();

// ---- Pins (pins.cpp): through the wiring of the simulated robot ----------------
void pinMode(uint8_t pin, uint8_t mode);
void digitalWrite(uint8_t pin, uint8_t val);
int digitalRead(uint8_t pin);
void digitalToggle(uint8_t pin);
// Teensy: the same with a constant pin, in a few cycles.
void digitalWriteFast(uint8_t pin, uint8_t val);
uint8_t digitalReadFast(uint8_t pin);
void digitalToggleFast(uint8_t pin);
int analogRead(uint8_t pin);
void analogReadResolution(unsigned int bits);
void analogReadAveraging(unsigned int num);
void analogReference(uint8_t type);
void analogWrite(uint8_t pin, int val);
uint32_t analogWriteResolution(uint32_t bits);
void analogWriteFrequency(uint8_t pin, float frequency);
uint32_t pulseIn(uint8_t pin, uint8_t state, uint32_t timeout = 1000000);
uint32_t pulseInLong(uint8_t pin, uint8_t state, uint32_t timeout = 1000000);
void shiftOut(uint8_t dataPin, uint8_t clockPin, uint8_t bitOrder, uint8_t value);
uint8_t shiftIn(uint8_t dataPin, uint8_t clockPin, uint8_t bitOrder);
void tone(uint8_t pin, uint16_t frequency, uint32_t duration = 0);
void noTone(uint8_t pin);

// ---- Interrupts ------------------------------------------------------------------
// The handler runs when the pin changes as asked (RISING, FALLING, CHANGE; LOW and HIGH
// once each time the pin reaches that level). digitalPinToInterrupt(p) is p (boards.h).
void attachInterrupt(uint8_t pin, void (*function)(void), int mode);
void detachInterrupt(uint8_t pin);
void interrupts();
void noInterrupts();
#define __disable_irq() noInterrupts()
#define __enable_irq() interrupts()
#define cli() noInterrupts()
#define sei() interrupts()

#ifdef ARDUINO_SIM_TEENSY4
// Cycle counter of the Cortex-M7 (600 MHz), from the simulated time.
namespace arduinosim {
uint32_t cycleCount();
uint32_t &dummyRegister();
}  // namespace arduinosim
#define ARM_DWT_CYCCNT (::arduinosim::cycleCount())
#define ARM_DEMCR (::arduinosim::dummyRegister())
#define ARM_DWT_CTRL (::arduinosim::dummyRegister())
#define ARM_DEMCR_TRCENA (1 << 24)
#define ARM_DWT_CTRL_CYCCNTENA (1 << 0)
#endif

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
#ifdef ARDUINO_SIM_TEENSY4
// As the Teensy 4 core (teensy4/wiring.h): integers rounded (map(512, 0, 1023, 0, 255) is
// 128, not 127), floating point input mapped in floating point (map(0.5f, 0, 1, 0, 100) is 50).
template <class T, class A, class B, class C, class D>
long map(T x_, A inMin_, B inMax_, C outMin_, D outMax_,
         typename std::enable_if<std::is_integral<T>::value>::type * = nullptr) {
  long x = x_, inMin = inMin_, inMax = inMax_, outMin = outMin_, outMax = outMax_;
  long inRange = inMax - inMin, outRange = outMax - outMin;
  if (inRange == 0) return outMin + outRange / 2;
  long num = (x - inMin) * outRange;
  num += outRange >= 0 ? inRange / 2 : -(inRange / 2);
  long result = num / inRange + outMin;
  if (outRange >= 0) {
    if (inRange * num < 0) return result - 1;
  } else if (inRange * num >= 0) {
    return result + 1;
  }
  return result;
}
template <class T, class A, class B, class C, class D>
T map(T x, A inMin, B inMax, C outMin, D outMax,
      typename std::enable_if<std::is_floating_point<T>::value>::type * = nullptr) {
  return (x - (T)inMin) * ((T)outMax - (T)outMin) / ((T)inMax - (T)inMin) + (T)outMin;
}
#else
long map(long x, long inMin, long inMax, long outMin, long outMax);  // the AVR core's
#endif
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

// ---- String ----------------------------------------------------------------
class String {
 public:
  String(const char *s = "") : s_(s ? s : "") {}
  String(const std::string &s) : s_(s) {}
  String(const __FlashStringHelper *s) : s_(s ? reinterpret_cast<const char *>(s) : "") {}
  explicit String(char c) : s_(1, c) {}
  explicit String(unsigned char v, unsigned char base = DEC);
  explicit String(int v, unsigned char base = DEC);
  explicit String(unsigned int v, unsigned char base = DEC);
  explicit String(long v, unsigned char base = DEC);
  explicit String(unsigned long v, unsigned char base = DEC);
  explicit String(long long v, unsigned char base = DEC);
  explicit String(unsigned long long v, unsigned char base = DEC);
  explicit String(float v, unsigned char digits = 2);
  explicit String(double v, unsigned char digits = 2);

  const char *c_str() const { return s_.c_str(); }
  unsigned int length() const { return static_cast<unsigned int>(s_.size()); }
  bool reserve(unsigned int size) {
    s_.reserve(size);
    return true;
  }
  const std::string &std() const { return s_; }

  bool concat(const String &o) {
    s_ += o.s_;
    return true;
  }
  bool concat(const char *s) {
    if (s) s_ += s;
    return s != nullptr;
  }
  bool concat(char c) {
    s_ += c;
    return true;
  }
  template <typename T, typename = typename std::enable_if<std::is_arithmetic<T>::value>::type>
  bool concat(T v) {
    return concat(String(v));
  }
  template <typename T>
  String &operator+=(const T &v) {
    concat(v);
    return *this;
  }

  bool equals(const String &o) const { return s_ == o.s_; }
  bool equalsIgnoreCase(const String &o) const;
  int compareTo(const String &o) const { return s_.compare(o.s_); }
  bool startsWith(const String &prefix, unsigned int offset = 0) const {
    return offset <= s_.size() && s_.compare(offset, prefix.s_.size(), prefix.s_) == 0;
  }
  bool endsWith(const String &suffix) const {
    return suffix.s_.size() <= s_.size() && s_.compare(s_.size() - suffix.s_.size(), suffix.s_.size(), suffix.s_) == 0;
  }
  bool operator==(const String &o) const { return s_ == o.s_; }
  bool operator==(const char *s) const { return s_ == (s ? s : ""); }
  bool operator!=(const String &o) const { return s_ != o.s_; }
  bool operator!=(const char *s) const { return !(*this == s); }
  bool operator<(const String &o) const { return s_ < o.s_; }
  bool operator>(const String &o) const { return s_ > o.s_; }
  bool operator<=(const String &o) const { return s_ <= o.s_; }
  bool operator>=(const String &o) const { return s_ >= o.s_; }

  char charAt(unsigned int i) const { return i < s_.size() ? s_[i] : 0; }
  void setCharAt(unsigned int i, char c) {
    if (i < s_.size()) s_[i] = c;
  }
  char operator[](unsigned int i) const { return charAt(i); }
  char &operator[](unsigned int i) {
    static char dummy;
    dummy = 0;
    return i < s_.size() ? s_[i] : dummy;
  }
  void getBytes(unsigned char *buf, unsigned int size, unsigned int index = 0) const;
  void toCharArray(char *buf, unsigned int size, unsigned int index = 0) const {
    getBytes(reinterpret_cast<unsigned char *>(buf), size, index);
  }

  int indexOf(char c, unsigned int from = 0) const { return found(s_.find(c, from)); }
  int indexOf(const String &s, unsigned int from = 0) const { return found(s_.find(s.s_, from)); }
  int lastIndexOf(char c) const { return found(s_.rfind(c)); }
  int lastIndexOf(char c, unsigned int from) const { return found(s_.rfind(c, from)); }
  int lastIndexOf(const String &s) const { return found(s_.rfind(s.s_)); }
  int lastIndexOf(const String &s, unsigned int from) const { return found(s_.rfind(s.s_, from)); }
  String substring(unsigned int from) const { return from >= s_.size() ? String() : String(s_.substr(from)); }
  String substring(unsigned int from, unsigned int to) const;

  void replace(char find, char with) {
    for (char &c : s_)
      if (c == find) c = with;
  }
  void replace(const String &find, const String &with);
  void remove(unsigned int index) {
    if (index < s_.size()) s_.erase(index);
  }
  void remove(unsigned int index, unsigned int count) {
    if (index < s_.size()) s_.erase(index, count);
  }
  void toLowerCase();
  void toUpperCase();
  void trim();

  long toInt() const { return atol(s_.c_str()); }
  float toFloat() const { return static_cast<float>(atof(s_.c_str())); }
  double toDouble() const { return atof(s_.c_str()); }

 private:
  static int found(size_t pos) { return pos == std::string::npos ? -1 : static_cast<int>(pos); }
  std::string s_;
};

inline String operator+(const String &a, const String &b) { return String(a.std() + b.std()); }
inline String operator+(const String &a, const char *b) { return String(a.std() + (b ? b : "")); }
inline String operator+(const char *a, const String &b) { return String(std::string(a ? a : "") + b.std()); }
inline String operator+(const String &a, char c) { return String(a.std() + c); }
template <typename T, typename = typename std::enable_if<std::is_arithmetic<T>::value && !std::is_same<T, char>::value>::type>
inline String operator+(const String &a, T v) {
  return a + String(v);
}

// ---- Print and Stream: Serial and the libraries that take a Print& or a Stream& ----------
class Print;
class Printable {
 public:
  virtual ~Printable() {}
  virtual size_t printTo(Print &p) const = 0;
};

class Print {
 public:
  virtual ~Print() {}
  virtual size_t write(uint8_t c) = 0;
  virtual size_t write(const uint8_t *buf, size_t n) {
    size_t done = 0;
    for (size_t i = 0; i < n; i++) done += write(buf[i]);
    return done;
  }
  size_t write(const char *s) { return s ? write(reinterpret_cast<const uint8_t *>(s), strlen(s)) : 0; }
  size_t write(const char *buf, size_t n) { return write(reinterpret_cast<const uint8_t *>(buf), n); }
  virtual int availableForWrite() { return 0; }
  virtual void flush() {}
  int getWriteError() { return writeError_; }
  void clearWriteError() { setWriteError(0); }

  size_t print(const char *s) { return write(s); }
  size_t print(const String &s) { return write(s.c_str(), s.length()); }
  size_t print(const __FlashStringHelper *s) { return print(reinterpret_cast<const char *>(s)); }
  size_t print(char c) { return write(static_cast<uint8_t>(c)); }
  size_t print(unsigned char v, int base = DEC) { return print(static_cast<unsigned long>(v), base); }
  size_t print(int v, int base = DEC) { return print(static_cast<long>(v), base); }
  size_t print(unsigned int v, int base = DEC) { return print(static_cast<unsigned long>(v), base); }
  size_t print(long v, int base = DEC);
  size_t print(unsigned long v, int base = DEC);
  // int64_t is long long on macOS: without these, printing it would not compile there.
  size_t print(long long v, int base = DEC);
  size_t print(unsigned long long v, int base = DEC);
  size_t print(double v, int digits = 2);
  size_t print(const Printable &p) { return p.printTo(*this); }
  size_t println() { return write("\r\n"); }
  template <typename T>
  size_t println(const T &v) {
    const size_t n = print(v);
    return n + println();
  }
  template <typename T>
  size_t println(const T &v, int format) {
    const size_t n = print(v, format);
    return n + println();
  }
  size_t printf(const char *fmt, ...) __attribute__((format(printf, 2, 3)));

 protected:
  void setWriteError(int err = 1) { writeError_ = err; }

 private:
  int writeError_ = 0;
};

class Stream : public Print {
 public:
  virtual int available() = 0;
  virtual int read() = 0;
  virtual int peek() = 0;
  void setTimeout(unsigned long ms) { timeoutMs_ = ms; }
  unsigned long getTimeout() const { return timeoutMs_; }
  bool find(const char *target) { return findUntil(target, nullptr); }
  bool find(char target) {
    const char t[2] = {target, 0};
    return find(t);
  }
  bool findUntil(const char *target, const char *terminator);
  long parseInt();
  float parseFloat();
  size_t readBytes(char *buf, size_t n);
  size_t readBytes(uint8_t *buf, size_t n) { return readBytes(reinterpret_cast<char *>(buf), n); }
  size_t readBytesUntil(char terminator, char *buf, size_t n);
  size_t readBytesUntil(char terminator, uint8_t *buf, size_t n) {
    return readBytesUntil(terminator, reinterpret_cast<char *>(buf), n);
  }
  String readString();
  String readStringUntil(char terminator);

 protected:
  int timedRead();
  int timedPeek();
  unsigned long timeoutMs_ = 1000;
};

// ---- Serial: Serial is the USB port of the board (the Webots console, or the editor's
// Serial Monitor through the app: arduino_sim/usb_link.h); Serial1..Serial8 are UART ports with
// baud-rate timing and a 64-byte receive buffer (sim_models/uart.h), wired to what the
// robot has on them (e.g. the omni camera, IcaroRobot omniUartPort).
class HardwareSerial : public Stream {
 public:
  explicit HardwareSerial(int port = 0) : port_(port) {}
  void begin(unsigned long baud);
  void begin(unsigned long baud, int /*config*/) { begin(baud); }
  void end();
  int available() override;
  int read() override;
  int peek() override;
  int availableForWrite() override;
  void flush() override;
  void clear();
  size_t write(uint8_t c) override;
  size_t write(const uint8_t *buf, size_t n) override;
  using Print::write;
  explicit operator bool() const;
  // USB serial (Teensy): true while a Serial Monitor has the port open (always with the
  // Webots console); `if (Serial)` also waits 15 ms after it opens, as the Teensy core.
  bool dtr() const;
  bool rts() const { return dtr(); }
  uint32_t baud() const { return baud_; }

 private:
  int port_;
  uint32_t baud_ = 0;
};

extern HardwareSerial Serial;
extern HardwareSerial Serial1, Serial2, Serial3, Serial4, Serial5, Serial6, Serial7, Serial8;
typedef HardwareSerial usb_serial_class;

namespace arduinosim {
// Bytes typed into the USB serial port (tests; the app's port comes through usb_link.h).
void usbSerialInput(const uint8_t *data, size_t n);
}  // namespace arduinosim

// ---- Teensy helpers ------------------------------------------------------------
// The difference is taken on 32 bits, as on the Teensy (where unsigned long is 32 bits):
// on a 64-bit computer micros() - start would be huge once micros() wraps (71.6 min).
class elapsedMillis {
 public:
  elapsedMillis() : ms_(now()) {}
  elapsedMillis(unsigned long val) : ms_(now() - static_cast<uint32_t>(val)) {}
  operator unsigned long() const { return static_cast<uint32_t>(now() - ms_); }
  elapsedMillis &operator=(unsigned long val) {
    ms_ = now() - static_cast<uint32_t>(val);
    return *this;
  }
  elapsedMillis &operator-=(unsigned long val) {
    ms_ += static_cast<uint32_t>(val);
    return *this;
  }
  elapsedMillis &operator+=(unsigned long val) {
    ms_ -= static_cast<uint32_t>(val);
    return *this;
  }

 private:
  static uint32_t now() { return static_cast<uint32_t>(millis()); }
  uint32_t ms_;
};

class elapsedMicros {
 public:
  elapsedMicros() : us_(now()) {}
  elapsedMicros(unsigned long val) : us_(now() - static_cast<uint32_t>(val)) {}
  operator unsigned long() const { return static_cast<uint32_t>(now() - us_); }
  elapsedMicros &operator=(unsigned long val) {
    us_ = now() - static_cast<uint32_t>(val);
    return *this;
  }
  elapsedMicros &operator-=(unsigned long val) {
    us_ += static_cast<uint32_t>(val);
    return *this;
  }
  elapsedMicros &operator+=(unsigned long val) {
    us_ -= static_cast<uint32_t>(val);
    return *this;
  }

 private:
  static uint32_t now() { return static_cast<uint32_t>(micros()); }
  uint32_t us_;
};

#include "IntervalTimer.h"

// ---- The sketch ------------------------------------------------------------
void setup();
void loop();

#endif
