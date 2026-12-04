// Unit test for libraries/arduino_sim (Arduino core of the simulator), with a fake
// icaro_hal clock instead of Webots. Built by `make unit`.
#include "arduino_sim/arduino_sim.cpp"
#include "arduino_sim/pins.cpp"

#include <cassert>
#include <cstdio>
#include <cstring>

// ---- Fake HAL: a clock that moves 4 ms per step --------------------------------
static uint32_t fakeUs = 0;
static int fakeSteps = 0;
namespace icarohal {  // the namespace of icaro_hal.h in the simulator
void halStep() {
  fakeUs += 4000;
  fakeSteps++;
}
uint32_t halMicros() { return fakeUs; }
void halDelayMs(uint32_t ms) {
  for (uint32_t i = 0; i < (ms + 3) / 4; i++) halStep();
}
}  // namespace icarohal
void setup() {}
void loop() {}

static void testTime() {
  arduinosim::setStepUs(4000);
  delay(10);  // whole steps: 12 ms
  assert(fakeSteps == 3 && millis() == 12);
  for (int i = 0; i < 30; i++) delayMicroseconds(100);  // 3 ms pending, no step
  assert(fakeSteps == 3 && micros() == 15000);
  delayMicroseconds(1000);  // reaches a step
  assert(fakeSteps == 4 && micros() == 16000);
  delayMicroseconds(500);
  delay(4);  // the pending part becomes a step, then the delay
  assert(fakeSteps == 6);
}

static void testMath() {
  assert(map(512, 0, 1023, 0, 100) == 50);
  assert(map(5, 5, 5, 1, 2) == 1);  // no division by zero
  assert(constrain(12, 0, 10) == 10 && constrain(-1.5, 0, 1) == 0.0 && constrain(0.5f, 0, 1) == 0.5f);
  assert(min(3, 7) == 3 && max(3, 7.5) == 7.5 && sq(3) == 9);
  assert(radians(180) == PI && degrees(PI) == 180);
}

static void testRandom() {
  randomSeed(9);
  long a[5];
  for (long &v : a) v = random(10, 20);
  randomSeed(9);
  for (long v : a) {
    assert(v == random(10, 20));
    assert(v >= 10 && v < 20);
  }
  assert(random(0) == 0 && random(5, 5) == 5);
}

static void testString() {
  assert(strcmp(String(-42).c_str(), "-42") == 0);
  assert(strcmp(String(255, HEX).c_str(), "FF") == 0);
  assert(strcmp(String(3.14159).c_str(), "3.14") == 0);
  assert(strcmp(String(2.5f, 3).c_str(), "2.500") == 0);
  const String s = String("x=") + String(7) + ";";
  assert(strcmp(s.c_str(), "x=7;") == 0 && s.length() == 4 && s[0] == 'x');
  assert(String("12").toInt() == 12 && String("1.5").toFloat() == 1.5f);
}

// Habits of real Arduino code that must compile and work (on macOS int64_t is long long).
static const uint8_t kTable[] PROGMEM = {3, 5, 7};

static void testArduinoHabits() {
  assert(pgm_read_byte(&kTable[1]) == 5);
  assert(strcmp(String(F("abc")).c_str(), "abc") == 0);
  assert(strcmp(String(static_cast<long long>(-1234567890123LL)).c_str(), "-1234567890123") == 0);
  assert(strcmp(String(static_cast<unsigned long long>(18446744073709551615ULL)).c_str(), "18446744073709551615") == 0);
  assert(strcmp(String(static_cast<int64_t>(-7)).c_str(), "-7") == 0);
  unsigned int flags = 0;
  bitSet(flags, 3);
  assert(flags == 8 && bitRead(flags, 3) == 1 && bitRead(flags, 2) == 0 && bit(4) == 16);
  bitWrite(flags, 0, 1);
  bitClear(flags, 3);
  assert(flags == 1);
  assert(lowByte(0x1234) == 0x34 && highByte(0x1234) == 0x12);
  // Serial: each print returns the characters written.
  Serial.print(F("INFO serial: "));
  assert(Serial.print(static_cast<long long>(-12)) == 3);
  assert(Serial.print(static_cast<int64_t>(5)) == 1 && Serial.print(static_cast<uint64_t>(6)) == 1);
  assert(Serial.print(255, HEX) == 2);
  const uint8_t bytes[] = {' ', 'o', 'k'};
  assert(Serial.write(bytes, 3) == 3);
  Serial.println();
}

// Serial1: the device on the port writes at 115200, the sketch reads after the bytes arrive.
static void testSerialPort() {
  simmodels::UartLine &in = simmodels::serialPort(1).toSketch;
  simmodels::UartLine &out = simmodels::serialPort(1).fromSketch;
  in.setTxBaud(115200);  // the camera side
  out.setRxBaud(115200);
  const uint8_t msg[] = {'h', 'i', '\n'};
  in.write(micros() * 1e-6, msg, 3);
  delay(1);
  Serial1.begin(115200);  // opened after they arrived: lost
  in.write(micros() * 1e-6, msg, 3);
  assert(Serial1.available() == 0);  // still on the wire (87 us per byte)
  delay(1);                           // one 4 ms step
  assert(Serial1.available() == 3 && Serial1.peek() == 'h');
  char buf[8] = {0};
  assert(Serial1.readBytesUntil('\n', buf, sizeof buf) == 2 && strcmp(buf, "hi") == 0);
  assert(in.dropped() == 3);
  // Sketch to camera: 100 bytes do not fit the 64-byte queue, so write() waits.
  const unsigned long before = micros();
  for (int i = 0; i < 100; i++) Serial1.write(static_cast<uint8_t>(i));
  assert(micros() - before > 2500);  // about 36 byte times waited
  delay(20);
  assert(out.available(micros() * 1e-6) == 64 && out.dropped() == 36);  // the camera never read
  Serial1.setTimeout(10);
  assert(Serial1.read() == -1 && Serial1.readBytes(buf, 2) == 0);  // gives up after 10 ms
  assert(Serial2.available() == 0 && Serial2.write('x') == 0);    // nothing wired, not opened
}

int main() {
  testTime();
  testSerialPort();
  testArduinoHabits();
  testMath();
  testRandom();
  testString();
  Serial.println("PASS test_arduino");
  return 0;
}
