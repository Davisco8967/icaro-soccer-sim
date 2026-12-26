// SSD1306 (Solomon Systech, 128x64 OLED driver) seen from its I2C bus, for the displays on the
// virtual Teensy (docs/ROADMAP.md fase 39). From the datasheet (rev 1.1): control byte
// (§8.1.5.2), commands (table 9-1) and the three addressing modes of the display RAM
// (§10.1.3). As on the usual 0.96" modules, the picture is upright after A1h and C8h (what the
// Adafruit library sends) and the panel stays dark until the charge pump is on (8Dh 14h).
// Not simulated: scrolling (its commands are accepted), contrast, SPI. Pure C++.
#ifndef SIM_MODELS_SSD1306_H
#define SIM_MODELS_SSD1306_H

#include <stddef.h>
#include <stdint.h>

#include <cstring>
#include <string>

namespace simmodels {

class Ssd1306 {
 public:
  static constexpr int kWidth = 128;
  explicit Ssd1306(int height) : height_(height == 32 ? 32 : 64) {}

  size_t write(const uint8_t *data, size_t n) {
    size_t k = 0;
    while (k < n) {
      const uint8_t control = data[k++];
      const bool isData = (control & 0x40) != 0, one = (control & 0x80) != 0;
      // Co = 0: only data (or commands) up to the stop; Co = 1: one byte, then a control byte.
      const size_t end = one ? (k + 1 < n ? k + 1 : n) : n;
      for (; k < end; k++) isData ? dataByte(data[k]) : command(data[k]);
    }
    return n;
  }

  // Status register: bit 6 with the display off.
  void read(uint8_t *out, size_t n) const { std::memset(out, on_ ? 0 : 0x40, n); }

  int height() const { return height_; }
  bool lit() const { return on_ && pump_; }  // the panel shows something
  bool on() const { return on_; }
  bool pump() const { return pump_; }

  bool pixel(int x, int y) const {
    if (x < 0 || y < 0 || x >= kWidth || y >= height_ || !lit()) return false;
    if (allOn_) return true;
    const int row = ((comFlip_ ? y : height_ - 1 - y) + startLine_) % 64, col = segFlip_ ? x : kWidth - 1 - x;
    const bool bit = (ram_[(row / 8) * kWidth + col] >> (row % 8)) & 1;
    return bit != invert_;
  }

  // The picture, row by row, 8 pixels a byte (the leftmost in bit 7), in hexadecimal.
  std::string hex() const {
    static const char *const kHex = "0123456789abcdef";
    std::string out;
    out.reserve(static_cast<size_t>(kWidth / 4 * height_));
    for (int y = 0; y < height_; y++)
      for (int x = 0; x < kWidth; x += 4) {
        int v = 0;
        for (int b = 0; b < 4; b++) v = v * 2 + (pixel(x + b, y) ? 1 : 0);
        out += kHex[v];
      }
    return out;
  }

 private:
  static int argumentsOf(uint8_t c) {
    switch (c) {
      case 0x20: case 0x81: case 0x8D: case 0xA8: case 0xD3: case 0xD5: case 0xD9: case 0xDA: case 0xDB:
        return 1;
      case 0x21: case 0x22: case 0xA3:
        return 2;
      case 0x29: case 0x2A:
        return 5;
      case 0x26: case 0x27:
        return 6;
      default:
        return 0;
    }
  }

  void command(uint8_t c) {  // the arguments may come in other transmissions
    if (pending_ > 0) {
      args_[have_++] = c;
      if (--pending_ == 0) execute(code_);
      return;
    }
    code_ = c;
    have_ = 0;
    pending_ = argumentsOf(c);
    if (pending_ == 0) execute(c);
  }

  void execute(uint8_t c) {
    if (c <= 0x0F) {
      if (mode_ == 2) col_ = (col_ & 0x70) | c;
    } else if (c <= 0x1F) {
      if (mode_ == 2) col_ = (col_ & 0x0F) | ((c & 0x07) << 4);
    } else if (c == 0x20) {
      mode_ = args_[0] & 3;
    } else if (c == 0x21) {
      colStart_ = args_[0] & 0x7F;
      colEnd_ = args_[1] & 0x7F;
      col_ = colStart_;
    } else if (c == 0x22) {
      pageStart_ = args_[0] & 7;
      pageEnd_ = args_[1] & 7;
      page_ = pageStart_;
    } else if (c >= 0x40 && c <= 0x7F) {
      startLine_ = c & 0x3F;
    } else if (c == 0x8D) {
      pump_ = (args_[0] & 0x04) != 0;
    } else if (c == 0xA0 || c == 0xA1) {
      segFlip_ = c == 0xA1;
    } else if (c == 0xA4 || c == 0xA5) {
      allOn_ = c == 0xA5;
    } else if (c == 0xA6 || c == 0xA7) {
      invert_ = c == 0xA7;
    } else if (c == 0xAE || c == 0xAF) {
      on_ = c == 0xAF;
    } else if (c >= 0xB0 && c <= 0xB7) {
      if (mode_ == 2) page_ = c & 7;
    } else if (c == 0xC0 || c == 0xC8) {
      comFlip_ = c == 0xC8;
    }
  }

  void dataByte(uint8_t v) {
    ram_[page_ * kWidth + col_] = v;
    if (mode_ == 2) {  // page addressing: the column wraps, the page stays
      col_ = (col_ + 1) % kWidth;
    } else if (mode_ == 1) {  // vertical
      if (page_ != pageEnd_) {
        page_ = (page_ + 1) & 7;
      } else {
        page_ = pageStart_;
        col_ = col_ == colEnd_ ? colStart_ : (col_ + 1) % kWidth;
      }
    } else {  // horizontal
      if (col_ != colEnd_) {
        col_ = (col_ + 1) % kWidth;
      } else {
        col_ = colStart_;
        page_ = page_ == pageEnd_ ? pageStart_ : (page_ + 1) & 7;
      }
    }
  }

  int height_;
  uint8_t ram_[1024] = {0};
  uint8_t code_ = 0, args_[6] = {0};
  int pending_ = 0, have_ = 0;
  int mode_ = 2, col_ = 0, page_ = 0;  // page addressing after a reset
  int colStart_ = 0, colEnd_ = 127, pageStart_ = 0, pageEnd_ = 7, startLine_ = 0;
  bool on_ = false, pump_ = false, segFlip_ = false, comFlip_ = false, invert_ = false, allOn_ = false;
};

}  // namespace simmodels

#endif
