// SPI of the simulated board, with the API of the SPI library of Teensyduino (PaulStoffregen/
// SPI): SPI, SPI1, SPI2, SPISettings and transactions, so that libraries with SPI code
// (Adafruit BusIO) compile. No device is simulated on SPI yet: transfer() takes the time of
// its bits at the clock of the transaction and reads 0. Pure C++, never includes Webots.
#ifndef ARDUINO_SIM_SPI_H
#define ARDUINO_SIM_SPI_H

#include "Arduino.h"

#define SPI_HAS_TRANSACTION 1
#define SPI_HAS_TRANSFER_BUF 1

#define SPI_MODE0 0x00
#define SPI_MODE1 0x04
#define SPI_MODE2 0x08
#define SPI_MODE3 0x0C

#define SPI_CLOCK_DIV4 0x00
#define SPI_CLOCK_DIV16 0x01
#define SPI_CLOCK_DIV64 0x02
#define SPI_CLOCK_DIV128 0x03
#define SPI_CLOCK_DIV2 0x04
#define SPI_CLOCK_DIV8 0x05
#define SPI_CLOCK_DIV32 0x06

class SPISettings {
 public:
  SPISettings(uint32_t clock, uint8_t bitOrder, uint8_t dataMode)
      : clock_(clock), bitOrder_(bitOrder), dataMode_(dataMode) {}
  SPISettings() : SPISettings(4000000, MSBFIRST, SPI_MODE0) {}
  uint32_t clock() const { return clock_; }
  uint8_t bitOrder() const { return bitOrder_; }
  uint8_t dataMode() const { return dataMode_; }

 private:
  uint32_t clock_;
  uint8_t bitOrder_, dataMode_;
};

class SPIClass {
 public:
  void begin() { begun_ = true; }
  void end() { begun_ = false; }
  void beginTransaction(SPISettings settings) { settings_ = settings; }
  void endTransaction(void) {}
  uint8_t transfer(uint8_t data);
  uint16_t transfer16(uint16_t data);
  uint32_t transfer32(uint32_t data);
  void transfer(void *buf, size_t count);
  void transfer(const void *buf, void *retbuf, size_t count);
  void setTransferWriteFill(uint8_t ch) { fill_ = ch; }
  void setBitOrder(uint8_t bitOrder) { settings_ = SPISettings(settings_.clock(), bitOrder, settings_.dataMode()); }
  void setDataMode(uint8_t dataMode) { settings_ = SPISettings(settings_.clock(), settings_.bitOrder(), dataMode); }
  void setClockDivider(uint8_t clockDiv);
  void usingInterrupt(uint8_t n) { (void)n; }
  void notUsingInterrupt(uint8_t n) { (void)n; }
  void attachInterrupt() {}
  void detachInterrupt() {}
  void setMOSI(uint8_t pin) { (void)pin; }
  void setMISO(uint8_t pin) { (void)pin; }
  void setSCK(uint8_t pin) { (void)pin; }
  uint8_t setCS(uint8_t pin) { return pin; }

 private:
  void spendBytes(size_t n);
  bool begun_ = false;
  uint8_t fill_ = 0;
  SPISettings settings_;
};

extern SPIClass SPI;
extern SPIClass SPI1;
extern SPIClass SPI2;

#endif
