// Unit test of Wire and SPI of the virtual Teensy (libraries/arduino_sim/Wire.h, SPI.h):
// return codes and buffers as WireIMXRT.cpp, time on the bus, the pins of each bus. A fake
// I2C device with a register pointer stands in for the BNO055. Built by `make unit`.
#define ARDUINO_SIM_BOARD_TEENSY41 1
#include "arduino_sim/arduino_sim.cpp"
#include "arduino_sim/pins.cpp"
#include "arduino_sim/wire_spi.cpp"

#include <cassert>
#include <cstdio>
#include <vector>

// ---- Fake HAL clock: 4 ms per step -----------------------------------------------------
static uint32_t fakeUs = 0;
namespace icarohal {
void halStep() { fakeUs += 4000; }
uint32_t halMicros() { return fakeUs; }
}  // namespace icarohal
void setup() {}
void loop() {}

// A device with 256 registers: the first byte written sets the pointer, the next ones are
// written from it on; reads go on from the pointer. Both auto-increment.
struct FakeDevice : arduinosim::I2cDevice {
  uint8_t reg[256] = {};
  uint8_t pointer = 0;
  bool busy = false;
  int nackAfter = -1;  // bytes acknowledged before a NACK (-1: all)
  std::vector<uint8_t> written;
  uint64_t lastWriteT = 0, lastReadT = 0;
  bool ack(uint64_t) override { return !busy; }
  size_t write(const uint8_t *data, size_t n, uint64_t t) override {
    lastWriteT = t;
    size_t k = 0;
    for (; k < n; k++) {
      if (nackAfter >= 0 && static_cast<int>(k) >= nackAfter) break;
      written.push_back(data[k]);
      if (k == 0)
        pointer = data[0];
      else
        reg[pointer++] = data[k];
    }
    return k;
  }
  void read(uint8_t *out, size_t n, uint64_t t) override {
    lastReadT = t;
    for (size_t k = 0; k < n; k++) out[k] = reg[pointer++];
  }
};

struct FakeBus : arduinosim::PinBus {
  FakeDevice dev0, dev1;  // 0x28 on Wire (18/19), 0x29 on Wire1 (17/16)
  arduinosim::I2cDevice *i2c(int sda, int scl, uint8_t address) override {
    if (sda == 18 && scl == 19 && address == 0x28) return &dev0;
    if (sda == 17 && scl == 16 && address == 0x29) return &dev1;
    return nullptr;
  }
  int level(int, uint64_t) override { return -1; }
  double analog(int, uint64_t) override { return -1; }
  uint64_t nextChange(int, uint64_t) override { return arduinosim::kNever; }
  void output(int, const arduinosim::PinOutput &, uint64_t) override {}
  void step(uint64_t) override {}
};

static FakeBus fakeBus;

// Simulated time a call takes, in ns.
template <typename F>
static uint64_t timed(F f) {
  const uint64_t t0 = arduinosim::nowNs();
  f();
  return arduinosim::nowNs() - t0;
}

static void testBoardTable() {
  assert(arduinosim::i2cWireOf(18, 19) == 0);
  assert(arduinosim::i2cWireOf(17, 16) == 1);
  assert(arduinosim::i2cWireOf(44, 45) == 1);  // alternative pins of Wire1 on the Teensy 4.1
  assert(arduinosim::i2cWireOf(25, 24) == 2);
  assert(arduinosim::i2cWireOf(18, 16) == -1);
  assert(arduinosim::i2cWireOf(19, 18) == -1);
}

static void testNotBegun() {
  Wire.beginTransmission(0x28);
  Wire.write(0x00);
  assert(Wire.endTransmission() == 4);
  assert(Wire.requestFrom(0x28, 1) == 0 && Wire.available() == 0);
  assert(Wire.clockHz() == 0);
}

static void testClock() {
  Wire.begin();
  assert(Wire.clockHz() == 100000);
  Wire.setClock(399999);
  assert(Wire.clockHz() == 100000);
  Wire.setClock(400000);
  assert(Wire.clockHz() == 400000);
  Wire.setClock(999999);
  assert(Wire.clockHz() == 400000);
  Wire.setClock(3400000);
  assert(Wire.clockHz() == 1000000);
  Wire.setClock(100000);
}

static void testWriteAndRead() {
  FakeDevice &d = fakeBus.dev0;
  d.written.clear();
  // Write register 0x3D: start, 3 bytes (address, register, value), stop at 100 kHz.
  uint8_t err = 0xFF;
  const uint64_t ns = timed([&] {
    Wire.beginTransmission(0x28);
    assert(Wire.write(0x3D) == 1);
    assert(Wire.write(0x0C) == 1);
    err = Wire.endTransmission();
  });
  assert(err == 0);
  assert(d.written.size() == 2 && d.written[0] == 0x3D && d.written[1] == 0x0C && d.reg[0x3D] == 0x0C);
  assert(ns == (1 + 9 * 3 + 1) * 10000ULL);
  // The transmit buffer stays: a second endTransmission() sends it again (WireIMXRT.cpp).
  d.written.clear();
  assert(Wire.endTransmission() == 0 && d.written.size() == 2);
  // write() after endTransmission() still appends, as on the Teensy.
  assert(Wire.write(0x01) == 1);

  // Burst read of 6 registers after a repeated start, at 400 kHz.
  Wire.setClock(400000);
  for (int k = 0; k < 6; k++) d.reg[0x08 + k] = static_cast<uint8_t>(0xA0 + k);
  Wire.beginTransmission(0x28);
  Wire.write(0x08);
  const uint64_t tw = timed([&] { err = Wire.endTransmission(false); });
  assert(err == 0 && tw == (1 + 9 * 2) * 2500ULL);  // no stop
  uint8_t got = 0;
  const uint64_t t0 = arduinosim::nowNs();
  const uint64_t tr = timed([&] { got = Wire.requestFrom(0x28, 6); });
  assert(got == 6 && Wire.available() == 6);
  assert(tr == (1 + 9 * 7 + 1) * 2500ULL);
  assert(d.lastReadT == t0 + (1 + 9) * 2500ULL);  // data start after the address byte
  assert(Wire.peek() == 0xA0);
  for (int k = 0; k < 6; k++) assert(Wire.read() == 0xA0 + k);
  assert(Wire.read() == -1 && Wire.available() == 0);
  // Asking for 0 bytes reads 1.
  d.pointer = 0x08;
  assert(Wire.requestFrom(0x28, 0) == 1 && Wire.read() == 0xA0);

  // Internal address of 2 bytes, most significant first (5-argument requestFrom).
  d.written.clear();
  d.reg[0x02] = 0x5A;
  assert(Wire.requestFrom(static_cast<uint8_t>(0x28), static_cast<uint8_t>(1), 0x0102u, 2, 1) == 1);
  assert(d.written.size() == 2 && d.written[0] == 0x01 && d.written[1] == 0x02);
  assert(Wire.read() == 0x5A);
  Wire.setClock(100000);
}

static void testNack() {
  FakeDevice &d = fakeBus.dev0;
  // Nobody at 0x30: address not acknowledged.
  Wire.beginTransmission(0x30);
  Wire.write(0x00);
  uint8_t err = 0;
  const uint64_t ns = timed([&] { err = Wire.endTransmission(); });
  assert(err == 2 && ns == (1 + 9 + 1) * 10000ULL);
  assert(Wire.requestFrom(0x30, 4) == 0 && Wire.available() == 0);
  // The device is busy (starting up).
  d.busy = true;
  Wire.beginTransmission(0x28);
  Wire.write(0x00);
  assert(Wire.endTransmission() == 2);
  assert(Wire.requestFrom(0x28, 1) == 0);
  d.busy = false;
  // Data byte not acknowledged.
  d.nackAfter = 1;
  Wire.beginTransmission(0x28);
  Wire.write(0x10);
  Wire.write(0x20);
  assert(Wire.endTransmission() == 2);
  d.nackAfter = -1;
  // The device of Wire1 is not on Wire.
  Wire.beginTransmission(0x29);
  assert(Wire.endTransmission() == 2);
}

static void testBufferLimits() {
  Wire.beginTransmission(0x28);
  Wire.clearWriteError();
  for (int k = 0; k < BUFFER_LENGTH; k++) assert(Wire.write(static_cast<uint8_t>(k)) == 1);
  assert(Wire.getWriteError() == 0);
  assert(Wire.write(0xFF) == 0 && Wire.getWriteError() != 0);
  Wire.clearWriteError();
  // write(buf, n) keeps what fits.
  uint8_t buf[200] = {};
  Wire.beginTransmission(0x28);
  assert(Wire.write(buf, sizeof buf) == BUFFER_LENGTH && Wire.getWriteError() != 0);
  Wire.clearWriteError();
  // A read keeps at most BUFFER_LENGTH bytes.
  fakeBus.dev0.pointer = 0;
  assert(Wire.requestFrom(0x28, 200) == BUFFER_LENGTH);
  Wire.requestFrom(0x28, 1);
}

static void testOtherBuses() {
  // Wire1 on its first pins (17/16), then on the alternative ones (44/45): the device on
  // 17/16 is no longer on the bus. Pins of another bus are ignored.
  Wire1.begin();
  assert(Wire1.sdaPin() == 17 && Wire1.sclPin() == 16);
  Wire1.beginTransmission(0x29);
  Wire1.write(0x00);
  assert(Wire1.endTransmission() == 0);
  Wire1.setSDA(18);
  assert(Wire1.sdaPin() == 17);
  Wire1.setSDA(44);
  Wire1.setSCL(45);
  assert(Wire1.sdaPin() == 44 && Wire1.sclPin() == 45);
  Wire1.beginTransmission(0x29);
  assert(Wire1.endTransmission() == 2);
  assert(Wire2.sdaPin() == 25 && Wire2.sclPin() == 24);
  assert(Wire.sdaPin() == 18 && Wire.sclPin() == 19);
}

static void testSpi() {
  SPI.begin();
  SPI.beginTransaction(SPISettings(1000000, MSBFIRST, SPI_MODE0));
  uint8_t got = 0xFF;
  assert(timed([&] { got = SPI.transfer(0x55); }) == 8000 && got == 0);
  uint8_t buf[3] = {1, 2, 3};
  SPI.setClockDivider(SPI_CLOCK_DIV2);  // 12 MHz
  assert(timed([&] { SPI.transfer(buf, sizeof buf); }) == 2000);
  assert(buf[0] == 0 && buf[1] == 0 && buf[2] == 0);
  SPI.setClockDivider(SPI_CLOCK_DIV128);  // 125 kHz
  assert(timed([&] { SPI.transfer16(0x1234); }) == 128000);
  SPI.endTransaction();
}

int main() {
  arduinosim::setStepUs(4000);
  icarohal::halStep();
  arduinosim::setPinBus(&fakeBus);
  testBoardTable();
  testNotBegun();
  testClock();
  testWriteAndRead();
  testNack();
  testBufferLimits();
  testOtherBuses();
  testSpi();
  std::printf("PASS test_wire\n");
  return 0;
}
