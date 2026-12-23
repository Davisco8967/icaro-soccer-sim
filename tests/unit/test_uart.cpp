// Unit test for libraries/sim_models/uart.h (UART link model). Built by `make unit`.
#include "sim_models/uart.h"

#include <cassert>
#include <cmath>
#include <cstdio>

using simmodels::UartLine;

static bool near(double a, double b) { return std::fabs(a - b) < 1e-9; }

static void testTiming() {
  UartLine line;
  line.setTxBaud(115200);
  line.setRxBaud(115200);
  const uint8_t a[] = {1, 2, 3};
  const double byteTime = 10.0 / 115200;
  assert(near(line.write(0.001, a, 3), 0.001 + 3 * byteTime));
  assert(line.available(0.001 + byteTime * 0.99) == 0);
  assert(line.available(0.001 + byteTime) == 1);
  assert(line.pendingTx(0.001 + byteTime) == 2);
  // A second write waits for the line: it starts after the first one.
  assert(near(line.write(0.001, a, 1), 0.001 + 4 * byteTime));
  assert(line.available(1) == 4);
  assert(line.read(1) == 1 && line.read(1) == 2 && line.peek(1) == 3);
  assert(line.received() == 4 && line.dropped() == 0 && line.sent() == 4);
  // The receiver can learn when each byte arrived (the omni camera's own clock).
  double when = 0;
  assert(line.readTimed(1, &when) == 3 && near(when, 0.001 + 3 * byteTime));
  assert(line.readTimed(1, &when) == 1 && near(when, 0.001 + 4 * byteTime));
  assert(line.readTimed(1, &when) == -1);
}

static void testOverflow() {
  UartLine line(64);
  line.setTxBaud(9600);
  line.setRxBaud(9600);
  uint8_t data[100];
  for (int i = 0; i < 100; i++) data[i] = static_cast<uint8_t>(i);
  line.write(0, data, 100);
  assert(line.available(10) == 64 && line.dropped() == 36);
  assert(line.read(10) == 0);  // the oldest bytes stay, the late ones are lost
  // Reading in time keeps everything.
  UartLine fast(64);
  fast.setTxBaud(9600);
  fast.setRxBaud(9600);
  fast.write(0, data, 100);
  int count = 0;
  for (double t = 0; t < 0.2; t += 0.004)
    while (fast.read(t) >= 0) count++;
  assert(count == 100 && fast.dropped() == 0);
}

static void testBaudMismatch() {
  UartLine line(64, 7);
  line.setTxBaud(115200);
  line.setRxBaud(9600);
  uint8_t data[32];
  for (int i = 0; i < 32; i++) data[i] = 'A';
  line.write(0, data, 32);
  int same = 0;
  for (int c = line.read(1); c >= 0; c = line.read(1)) same += c == 'A';
  assert(line.garbled() == 32 && same < 4);
  // 2% off still works.
  UartLine close(64);
  close.setTxBaud(115200);
  close.setRxBaud(115200 * 1.02);
  close.write(0, data, 32);
  assert(close.available(1) == 32 && close.read(1) == 'A' && close.garbled() == 0);
  // Receiver closed, sender closed.
  UartLine closed;
  closed.setTxBaud(9600);
  closed.write(0, data, 4);
  assert(closed.available(1) == 0 && closed.dropped() == 4);
  // Nobody reads a closed port: what has arrived does not pile up (10 minutes of prints).
  UartLine unread;
  unread.setTxBaud(115200);
  for (int k = 0; k < 600000; k++) unread.write(k * 0.001, data, 1);
  assert(unread.pendingTx(-1) < 4 && unread.dropped() > 599990);
  UartLine mute;
  mute.setRxBaud(9600);
  mute.write(0, data, 4);
  assert(mute.available(1) == 0 && mute.sent() == 0);
}

static void testPorts() {
  simmodels::serialPort(3).toSketch.setRxBaud(1);
  assert(simmodels::serialPort(3).toSketch.rxBaud() == 1);
  assert(&simmodels::serialPort(0) == &simmodels::serialPort(99));  // invalid ports: one sink
  assert(&simmodels::serialPort(1) != &simmodels::serialPort(2));
}

int main() {
  testTiming();
  testOverflow();
  testBaudMismatch();
  testPorts();
  std::printf("PASS test_uart\n");
  return 0;
}
