// UART link between two devices, one direction (docs/SPEC.md §4.4): 8N1 framing, so a
// byte takes 10 bit times on the wire; the bytes of one write leave one after the other;
// the receiver keeps them in a small buffer and loses the ones that find it full (as the
// 64-byte buffer of an Arduino core); with different baud rates at the two ends the bytes
// arrive garbled. Pure C++, deterministic.
#ifndef SIM_MODELS_UART_H
#define SIM_MODELS_UART_H

#include <cmath>
#include <cstddef>
#include <cstdint>
#include <deque>
#include <utility>

#include "sim_models/noise.h"

namespace simmodels {

constexpr double kUartBitsPerByte = 10;      // start bit, 8 data bits, stop bit
constexpr double kUartBaudTolerance = 0.04;  // a receiver copes with about 4% clock error

class UartLine {
 public:
  explicit UartLine(size_t rxBuffer = 64, uint64_t seed = 1) : rxBuffer_(rxBuffer), rng_(seed) {}

  void setTxBaud(double baud) { txBaud_ = baud; }  // 0: the sender has not opened the port
  // 0: the receiver has not opened the port. Bytes arrived before `now` meet the old setting.
  void setRxBaud(double baud, double now = 0) {
    deliver(now);
    rxBaud_ = baud;
  }
  void setRxBuffer(size_t bytes) { rxBuffer_ = bytes; }
  double txBaud() const { return txBaud_; }
  double rxBaud() const { return rxBaud_; }

  // The sender writes n bytes at time t (s). Returns when the last one has arrived.
  double write(double t, const uint8_t *data, size_t n) {
    if (txBaud_ <= 0) return t;
    // Bytes already arrived meet the receiver now when nobody would ever read them (port
    // closed, or a receiver that never reads): without this a sketch printing on a port with
    // nothing attached piles up about 11 KB a second, forever.
    if (rxBaud_ <= 0 || wire_.size() > kMaxOnWire) deliver(t);
    const double byteTime = kUartBitsPerByte / txBaud_;
    double start = lineFree_ > t ? lineFree_ : t;
    for (size_t i = 0; i < n; i++) {
      start += byteTime;
      wire_.push_back(std::make_pair(start, data[i]));
    }
    lineFree_ = start;
    sent_ += n;
    return start;
  }

  // Bytes written but not yet arrived at `now` (the sender's transmit queue).
  size_t pendingTx(double now) const {
    size_t n = 0;
    for (auto it = wire_.rbegin(); it != wire_.rend() && it->first > now; ++it) n++;
    return n;
  }

  size_t available(double now) {
    deliver(now);
    return rx_.size();
  }

  int read(double now) { return readTimed(now, nullptr); }

  // As read(), with the time the byte arrived (the receiver keeps its own clock).
  int readTimed(double now, double *arrival) {
    deliver(now);
    if (rx_.empty()) return -1;
    const int c = rx_.front().second;
    if (arrival) *arrival = rx_.front().first;
    rx_.pop_front();
    return c;
  }

  int peek(double now) {
    deliver(now);
    return rx_.empty() ? -1 : rx_.front().second;
  }

  uint64_t sent() const { return sent_; }
  uint64_t received() const { return received_; }
  uint64_t dropped() const { return dropped_; }  // buffer full or receiver closed
  uint64_t garbled() const { return garbled_; }  // baud rates too different

 private:
  void deliver(double now) {
    while (!wire_.empty() && wire_.front().first <= now) {
      const double when = wire_.front().first;
      uint8_t c = wire_.front().second;
      wire_.pop_front();
      if (rxBaud_ <= 0 || rx_.size() >= rxBuffer_) {
        dropped_++;
        continue;
      }
      if (std::fabs(txBaud_ / rxBaud_ - 1) > kUartBaudTolerance) {
        c = static_cast<uint8_t>(rng_.next() >> 56);  // wrong bits sampled: unrelated value
        garbled_++;
      }
      rx_.push_back(std::make_pair(when, c));
      received_++;
    }
  }

  static constexpr size_t kMaxOnWire = 1 << 20;
  size_t rxBuffer_;
  Rng rng_;
  double txBaud_ = 0, rxBaud_ = 0, lineFree_ = 0;
  std::deque<std::pair<double, uint8_t>> wire_;  // arrival time, byte
  std::deque<std::pair<double, uint8_t>> rx_;  // arrival time, byte
  uint64_t sent_ = 0, received_ = 0, dropped_ = 0, garbled_ = 0;
};

// The serial ports of the simulated main board: port n is Serialn of the sketch (1..8).
// Whatever is wired to a port (the omni camera) writes into toSketch and reads fromSketch.
struct SerialPort {
  UartLine toSketch, fromSketch;
};

constexpr int kSerialPorts = 8;

// Port 1..kSerialPorts, shared by every file of the controller (C++17 inline function).
inline SerialPort &serialPort(int n) {
  static SerialPort ports[kSerialPorts + 1];
  return ports[n < 1 || n > kSerialPorts ? 0 : n];
}

}  // namespace simmodels

#endif
