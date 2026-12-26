// Addressable LEDs (WS2812, SK6812) with the interface of the Adafruit_NeoPixel library, for the
// strips of the wiring (sim_models/pin_wiring.h "strip", docs/ROADMAP.md fase 39). The real
// library times its pulses on the registers of each chip, which the simulated core does not
// have: this one, written for ICARO, hands the bytes to the strip. show() takes the
// time of the real one: 30 us per LED (24 bits of 1.25 us) with the interrupts off, and waits for
// the 300 us of silence the LEDs want between two transmissions.
// Never includes Webots.
#ifndef ADAFRUIT_NEOPIXEL_H
#define ADAFRUIT_NEOPIXEL_H

#include <math.h>
#include <stdint.h>

#include <vector>

#include "Arduino.h"
#include "arduino_sim/pin_bus.h"

typedef uint16_t neoPixelType;

// Position in the transmission of white, red, green and blue, two bits each.
#define NEO_RGB ((0 << 6) | (0 << 4) | (1 << 2) | (2))
#define NEO_RBG ((0 << 6) | (0 << 4) | (2 << 2) | (1))
#define NEO_GRB ((1 << 6) | (1 << 4) | (0 << 2) | (2))
#define NEO_GBR ((2 << 6) | (2 << 4) | (0 << 2) | (1))
#define NEO_BRG ((1 << 6) | (1 << 4) | (2 << 2) | (0))
#define NEO_BGR ((2 << 6) | (2 << 4) | (1 << 2) | (0))
#define NEO_RGBW ((3 << 6) | (0 << 4) | (1 << 2) | (2))
#define NEO_GRBW ((3 << 6) | (1 << 4) | (0 << 2) | (2))
#define NEO_KHZ800 0x0000
#define NEO_KHZ400 0x0100

class Adafruit_NeoPixel {
 public:
  Adafruit_NeoPixel(uint16_t n, int16_t pin = 6, neoPixelType type = NEO_GRB + NEO_KHZ800) : pin_(pin) {
    updateType(type);
    updateLength(n);
  }
  Adafruit_NeoPixel() : pin_(-1) { updateType(NEO_GRB + NEO_KHZ800); }

  bool begin() {
    if (pin_ >= 0) {
      pinMode(static_cast<uint8_t>(pin_), OUTPUT);
      digitalWrite(static_cast<uint8_t>(pin_), LOW);
    }
    return true;
  }

  void show() {
    if (pin_ < 0 || bytes_.empty()) return;
    while (!canShow()) delayMicroseconds(10);
    noInterrupts();
    arduinosim::spend(static_cast<uint64_t>(bytes_.size()) * 8 * (slow_ ? 2500 : 1250));
    if (arduinosim::PinBus *bus = arduinosim::pinBus()) bus->strip(pin_, bytes_.data(), bytes_.size());
    interrupts();
    end_ = arduinosim::nowNs();
    shown_ = true;
  }
  bool canShow() const { return !shown_ || arduinosim::nowNs() - end_ >= 300000; }

  void setPin(int16_t p) {
    pin_ = p;
    begin();
  }
  int16_t getPin() const { return pin_; }

  void setPixelColor(uint16_t n, uint8_t r, uint8_t g, uint8_t b) { set(n, r, g, b, 0); }
  void setPixelColor(uint16_t n, uint8_t r, uint8_t g, uint8_t b, uint8_t w) { set(n, r, g, b, w); }
  void setPixelColor(uint16_t n, uint32_t c) {
    set(n, static_cast<uint8_t>(c >> 16), static_cast<uint8_t>(c >> 8), static_cast<uint8_t>(c), static_cast<uint8_t>(c >> 24));
  }
  void fill(uint32_t c = 0, uint16_t first = 0, uint16_t count = 0) {
    const uint32_t end = count == 0 ? count_ : static_cast<uint32_t>(first) + count;
    for (uint32_t i = first; i < end && i < count_; i++) setPixelColor(static_cast<uint16_t>(i), c);
  }
  void clear() { bytes_.assign(bytes_.size(), 0); }

  // As the library: the bytes already set are scaled again, with some loss.
  void setBrightness(uint8_t b) {
    const uint8_t next = static_cast<uint8_t>(b + 1);  // 0 = full
    if (next == brightness_) return;
    const uint8_t old = static_cast<uint8_t>(brightness_ - 1);
    const uint16_t scale = old == 0 ? 0 : (b == 255 ? 65535 / old : static_cast<uint16_t>(((static_cast<uint32_t>(next) << 8) - 1) / old));
    for (uint8_t &v : bytes_) v = static_cast<uint8_t>((v * scale) >> 8);
    brightness_ = next;
  }
  uint8_t getBrightness() const { return static_cast<uint8_t>(brightness_ - 1); }

  void updateLength(uint16_t n) {
    count_ = n;
    bytes_.assign(static_cast<size_t>(n) * size_, 0);
  }
  void updateType(neoPixelType t) {
    white_ = (t >> 6) & 3;
    red_ = (t >> 4) & 3;
    green_ = (t >> 2) & 3;
    blue_ = t & 3;
    slow_ = (t & NEO_KHZ400) != 0;
    size_ = white_ == red_ ? 3 : 4;
    bytes_.assign(static_cast<size_t>(count_) * size_, 0);
  }

  uint8_t *getPixels() { return bytes_.data(); }
  uint16_t numPixels() const { return count_; }
  uint32_t getPixelColor(uint16_t n) const {
    if (n >= count_) return 0;
    const uint8_t *p = &bytes_[static_cast<size_t>(n) * size_];
    const auto full = [this](uint8_t v) { return brightness_ ? static_cast<uint32_t>((v << 8) / brightness_) & 0xFF : v; };
    return (size_ == 4 ? full(p[white_]) << 24 : 0) | full(p[red_]) << 16 | full(p[green_]) << 8 | full(p[blue_]);
  }

  static uint32_t Color(uint8_t r, uint8_t g, uint8_t b) {
    return static_cast<uint32_t>(r) << 16 | static_cast<uint32_t>(g) << 8 | b;
  }
  static uint32_t Color(uint8_t r, uint8_t g, uint8_t b, uint8_t w) { return static_cast<uint32_t>(w) << 24 | Color(r, g, b); }
  // Hue 0..65535 once round the wheel, saturation and value 0..255.
  static uint32_t ColorHSV(uint16_t hue, uint8_t sat = 255, uint8_t val = 255) {
    const uint32_t h = (hue * 1530UL + 32768) / 65536;  // six ramps of 255
    int r = 0, g = 0, b = 0;
    if (h < 510) {
      r = h < 255 ? 255 : static_cast<int>(510 - h);
      g = h < 255 ? static_cast<int>(h) : 255;
    } else if (h < 1020) {
      g = h < 765 ? 255 : static_cast<int>(1020 - h);
      b = h < 765 ? static_cast<int>(h - 510) : 255;
    } else if (h < 1530) {
      r = h < 1275 ? static_cast<int>(h - 1020) : 255;
      b = h < 1275 ? 255 : static_cast<int>(1530 - h);
    } else {
      r = 255;
    }
    const auto mix = [&](int c) { return static_cast<uint8_t>(((((c * (1 + sat)) >> 8) + (255 - sat)) * (1 + val)) >> 8); };
    return Color(mix(r), mix(g), mix(b));
  }
  static uint8_t sine8(uint8_t x) { return static_cast<uint8_t>(::sin(x * 3.14159265358979 / 128) * 127.5 + 128); }
  static uint8_t gamma8(uint8_t x) { return static_cast<uint8_t>(::pow(x / 255.0, 2.6) * 255 + 0.5); }
  static uint32_t gamma32(uint32_t c) {
    return Color(gamma8(static_cast<uint8_t>(c >> 16)), gamma8(static_cast<uint8_t>(c >> 8)), gamma8(static_cast<uint8_t>(c)),
                 gamma8(static_cast<uint8_t>(c >> 24)));
  }
  void rainbow(uint16_t firstHue = 0, int8_t reps = 1, uint8_t sat = 255, uint8_t val = 255, bool gammify = true) {
    for (uint16_t i = 0; i < count_; i++) {
      const uint32_t c = ColorHSV(static_cast<uint16_t>(firstHue + (i * reps * 65536) / count_), sat, val);
      setPixelColor(i, gammify ? gamma32(c) : c);
    }
  }

 private:
  void set(uint16_t n, uint8_t r, uint8_t g, uint8_t b, uint8_t w) {
    if (n >= count_) return;
    const auto dim = [this](uint8_t v) { return brightness_ ? static_cast<uint8_t>((v * brightness_) >> 8) : v; };
    uint8_t *p = &bytes_[static_cast<size_t>(n) * size_];
    if (size_ == 4) p[white_] = dim(w);
    p[red_] = dim(r);
    p[green_] = dim(g);
    p[blue_] = dim(b);
  }

  int16_t pin_;
  uint16_t count_ = 0;
  uint8_t white_ = 1, red_ = 1, green_ = 0, blue_ = 2, size_ = 3, brightness_ = 0;
  bool slow_ = false, shown_ = false;
  uint64_t end_ = 0;
  std::vector<uint8_t> bytes_;
};

#endif
