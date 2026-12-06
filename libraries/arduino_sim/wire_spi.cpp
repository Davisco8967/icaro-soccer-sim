// Wire and SPI of the simulated board (Wire.h, SPI.h). The transfers mirror WireIMXRT.cpp
// of Teensyduino: same buffers, same return codes, the transmit buffer kept after
// endTransmission(). Time on the bus: 9 clock periods per byte (8 bits and the
// acknowledge) plus one for the start and one for the stop. Not named wire.cpp: Webots
// names object files after the source, and a library may bring its own Wire.cpp.
// Never includes Webots.
#include "Wire.h"

#include <string.h>

#include "SPI.h"
#include "arduino_sim/boards.h"
#include "arduino_sim/pin_bus.h"

TwoWire Wire(0);
TwoWire Wire1(1);
TwoWire Wire2(2);

namespace {

// The pin pair of `wire` with this SDA (or SCL) pin; the first pair of the bus with -1.
const arduinosim::I2cPins *pinsOf(int wire, int sda, int scl) {
  const arduinosim::BoardInfo &b = arduinosim::board();
  for (int k = 0; k < b.i2cCount; k++) {
    const arduinosim::I2cPins &p = b.i2c[k];
    if (p.wire != wire) continue;
    if ((sda < 0 || p.sda == sda) && (scl < 0 || p.scl == scl)) return &p;
  }
  return nullptr;
}

}  // namespace

void TwoWire::begin() {
  clockHz_ = 100000;
  rxIndex_ = rxLength_ = 0;
}

void TwoWire::begin(uint8_t address) {
  (void)address;  // slave mode: no master on the simulated bus
  begin();
}

void TwoWire::end() {}

void TwoWire::setClock(uint32_t frequency) {
  // WireIMXRT.cpp: three settings of the controller.
  clockHz_ = frequency < 400000 ? 100000 : (frequency < 1000000 ? 400000 : 1000000);
}

void TwoWire::setSDA(uint8_t pin) {
  if (pinsOf(wire_, pin, -1)) sda_ = pin;
}

void TwoWire::setSCL(uint8_t pin) {
  if (pinsOf(wire_, -1, pin)) scl_ = pin;
}

int TwoWire::sdaPin() const {
  const arduinosim::I2cPins *p = pinsOf(wire_, sda_, -1);
  return p ? p->sda : -1;
}

int TwoWire::sclPin() const {
  const arduinosim::I2cPins *p = pinsOf(wire_, -1, scl_);
  return p ? p->scl : -1;
}

uint64_t TwoWire::bitsNs(uint32_t bits) const {
  return clockHz_ ? static_cast<uint64_t>(bits) * 1000000000ULL / clockHz_ : 0;
}

size_t TwoWire::write(uint8_t data) {
  if (!transmitting_) return 0;
  if (txLength_ >= BUFFER_LENGTH + 1) {
    setWriteError();
    return 0;
  }
  txBuffer_[txLength_++] = data;
  return 1;
}

size_t TwoWire::write(const uint8_t *data, size_t quantity) {
  if (!transmitting_) return 0;
  const size_t avail = static_cast<size_t>(BUFFER_LENGTH + 1 - txLength_);
  if (quantity > avail) {
    quantity = avail;
    setWriteError();
  }
  memcpy(txBuffer_ + txLength_, data, quantity);
  txLength_ += static_cast<int>(quantity);
  return quantity;
}

uint8_t TwoWire::endTransmission(uint8_t sendStop) {
  if (txLength_ == 0 || clockHz_ == 0) return 4;  // no address; the bus was never started
  const uint64_t t0 = arduinosim::nowNs();
  arduinosim::PinBus *bus = arduinosim::pinBus();
  arduinosim::I2cDevice *dev = bus ? bus->i2c(sdaPin(), sclPin(), static_cast<uint8_t>(txBuffer_[0] >> 1)) : nullptr;
  const uint32_t stopBits = sendStop ? 1 : 0;
  if (!dev || !dev->ack(t0)) {
    arduinosim::spend(bitsNs(1 + 9 + 1));  // start, address not acknowledged, stop
    return 2;
  }
  const size_t n = static_cast<size_t>(txLength_ - 1);
  const size_t acked = dev->write(txBuffer_ + 1, n, t0 + bitsNs(static_cast<uint32_t>(1 + 9 * txLength_)));
  if (acked < n) {
    arduinosim::spend(bitsNs(static_cast<uint32_t>(1 + 9 * (2 + acked) + 1)));
    return 2;
  }
  arduinosim::spend(bitsNs(static_cast<uint32_t>(1 + 9 * txLength_) + stopBits));
  return 0;
}

uint8_t TwoWire::requestFrom(uint8_t address, uint8_t length, uint8_t sendStop) {
  rxIndex_ = rxLength_ = 0;
  if (clockHz_ == 0) return 0;
  address &= 0x7F;
  if (length < 1) length = 1;
  const uint64_t t0 = arduinosim::nowNs();
  arduinosim::PinBus *bus = arduinosim::pinBus();
  arduinosim::I2cDevice *dev = bus ? bus->i2c(sdaPin(), sclPin(), address) : nullptr;
  if (!dev || !dev->ack(t0)) {
    arduinosim::spend(bitsNs(1 + 9 + 1));
    return 0;
  }
  // The controller reads `length` bytes; the buffer keeps BUFFER_LENGTH of them.
  const int keep = length < BUFFER_LENGTH ? length : BUFFER_LENGTH;
  dev->read(rxBuffer_, static_cast<size_t>(keep), t0 + bitsNs(1 + 9));
  rxLength_ = keep;
  arduinosim::spend(bitsNs(static_cast<uint32_t>(1 + 9 * (1 + length)) + (sendStop ? 1 : 0)));
  return static_cast<uint8_t>(rxLength_);
}

uint8_t TwoWire::requestFrom(uint8_t addr, uint8_t qty, uint32_t iaddr, uint8_t n, uint8_t stop) {
  if (n > 0) {
    union {
      uint32_t ul;
      uint8_t b[4];
    } iaddress;
    iaddress.ul = iaddr;
    beginTransmission(addr);
    if (n > 3) n = 3;
    do {
      n = static_cast<uint8_t>(n - 1);
      write(iaddress.b[n]);
    } while (n > 0);
    endTransmission(false);
  }
  if (qty > BUFFER_LENGTH) qty = BUFFER_LENGTH;
  return requestFrom(addr, qty, stop);
}

// ---- SPI -----------------------------------------------------------------------------
SPIClass SPI;
SPIClass SPI1;
SPIClass SPI2;

void SPIClass::spendBytes(size_t n) {
  const uint32_t hz = settings_.clock() ? settings_.clock() : 1;
  arduinosim::spend(static_cast<uint64_t>(n) * 8 * 1000000000ULL / hz);
}

uint8_t SPIClass::transfer(uint8_t data) {
  (void)data;
  spendBytes(1);
  return 0;
}

uint16_t SPIClass::transfer16(uint16_t data) {
  (void)data;
  spendBytes(2);
  return 0;
}

uint32_t SPIClass::transfer32(uint32_t data) {
  (void)data;
  spendBytes(4);
  return 0;
}

void SPIClass::transfer(void *buf, size_t count) {
  if (buf) memset(buf, 0, count);
  spendBytes(count);
}

void SPIClass::transfer(const void *buf, void *retbuf, size_t count) {
  (void)buf;
  if (retbuf) memset(retbuf, 0, count);
  spendBytes(count);
}

void SPIClass::setClockDivider(uint8_t clockDiv) {
  // SPI.h of Teensyduino for Teensy 4.
  static const struct {
    uint8_t div;
    uint32_t hz;
  } table[] = {{SPI_CLOCK_DIV2, 12000000}, {SPI_CLOCK_DIV4, 4000000},  {SPI_CLOCK_DIV8, 2000000},
               {SPI_CLOCK_DIV16, 1000000}, {SPI_CLOCK_DIV32, 500000}, {SPI_CLOCK_DIV64, 250000}};
  uint32_t hz = 125000;  // SPI_CLOCK_DIV128
  for (const auto &e : table)
    if (e.div == clockDiv) hz = e.hz;
  settings_ = SPISettings(hz, settings_.bitOrder(), settings_.dataMode());
}
