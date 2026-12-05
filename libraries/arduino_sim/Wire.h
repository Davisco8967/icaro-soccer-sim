// Wire (I2C) of the simulated board, with the API of the Wire library of Teensyduino for
// Teensy 4 (PaulStoffregen/Wire, WireIMXRT.h): Wire, Wire1 and Wire2, BUFFER_LENGTH 136, the
// same return codes. The devices are those of the IcaroRobot field `wiring` on the SDA/SCL
// pins of the bus (docs/TEENSY_VIRTUALE.md §3.6); a transfer takes the time of its bits at
// the clock of setClock() (100 kHz after begin()). Slave mode (begin(address), onReceive,
// onRequest) is accepted but never called. Pure C++, never includes Webots.
#ifndef ARDUINO_SIM_WIRE_H
#define ARDUINO_SIM_WIRE_H

#include "Arduino.h"

#define BUFFER_LENGTH 136
#define WIRE_IMPLEMENT_WIRE
#define WIRE_IMPLEMENT_WIRE1
#define WIRE_IMPLEMENT_WIRE2

class TwoWire : public Stream {
 public:
  explicit TwoWire(int wire) : wire_(wire) {}

  void begin();
  void begin(uint8_t address);
  void begin(int address) { begin(static_cast<uint8_t>(address)); }
  void end();
  void setClock(uint32_t frequency);
  void setSDA(uint8_t pin);
  void setSCL(uint8_t pin);
  void beginTransmission(uint8_t address) {
    txBuffer_[0] = static_cast<uint8_t>(address << 1);
    transmitting_ = true;
    txLength_ = 1;
  }
  void beginTransmission(int address) { beginTransmission(static_cast<uint8_t>(address)); }
  uint8_t endTransmission(uint8_t sendStop);
  uint8_t endTransmission(void) { return endTransmission(1); }
  uint8_t requestFrom(uint8_t address, uint8_t quantity, uint8_t sendStop);
  uint8_t requestFrom(uint8_t address, uint8_t quantity, bool sendStop) {
    return requestFrom(address, quantity, static_cast<uint8_t>(sendStop ? 1 : 0));
  }
  uint8_t requestFrom(uint8_t address, uint8_t quantity) {
    return requestFrom(address, quantity, static_cast<uint8_t>(1));
  }
  uint8_t requestFrom(int address, int quantity, int sendStop) {
    return requestFrom(static_cast<uint8_t>(address), static_cast<uint8_t>(quantity),
                       static_cast<uint8_t>(sendStop ? 1 : 0));
  }
  uint8_t requestFrom(int address, int quantity) {
    return requestFrom(static_cast<uint8_t>(address), static_cast<uint8_t>(quantity), static_cast<uint8_t>(1));
  }
  // Writes the internal address `iaddr` (n bytes, most significant first) and reads.
  uint8_t requestFrom(uint8_t address, uint8_t quantity, uint32_t iaddr, uint8_t n, uint8_t stop);

  size_t write(uint8_t data) override;
  size_t write(const uint8_t *data, size_t quantity) override;
  int available(void) override { return rxLength_ - rxIndex_; }
  int read(void) override { return rxIndex_ < rxLength_ ? rxBuffer_[rxIndex_++] : -1; }
  int peek(void) override { return rxIndex_ < rxLength_ ? rxBuffer_[rxIndex_] : -1; }
  void flush(void) override {}
  void onReceive(void (*function)(int numBytes)) { onReceive_ = function; }
  void onRequest(void (*function)(void)) { onRequest_ = function; }
  // Names of the old Wire library.
  void send(uint8_t b) { write(b); }
  void send(uint8_t *s, uint8_t n) { write(s, n); }
  void send(int n) { write(static_cast<uint8_t>(n)); }
  void send(char *s) { write(s); }
  uint8_t receive(void) {
    const int c = read();
    return c < 0 ? 0 : static_cast<uint8_t>(c);
  }
  size_t write(unsigned long n) { return write(static_cast<uint8_t>(n)); }
  size_t write(long n) { return write(static_cast<uint8_t>(n)); }
  size_t write(unsigned int n) { return write(static_cast<uint8_t>(n)); }
  size_t write(int n) { return write(static_cast<uint8_t>(n)); }
  using Print::write;

  // Simulator: the SDA/SCL pins the bus uses now, and its clock (0 before begin()).
  int sdaPin() const;
  int sclPin() const;
  uint32_t clockHz() const { return clockHz_; }

 private:
  uint64_t bitsNs(uint32_t bits) const;

  int wire_;
  int sda_ = -1, scl_ = -1;  // pins chosen with setSDA()/setSCL(); -1 = the first ones
  uint32_t clockHz_ = 0;
  bool transmitting_ = false;
  uint8_t txBuffer_[BUFFER_LENGTH + 1] = {};
  int txLength_ = 0;
  uint8_t rxBuffer_[BUFFER_LENGTH] = {};
  int rxIndex_ = 0, rxLength_ = 0;
  void (*onReceive_)(int) = nullptr;
  void (*onRequest_)(void) = nullptr;
};

extern TwoWire Wire;
extern TwoWire Wire1;
extern TwoWire Wire2;

#endif
