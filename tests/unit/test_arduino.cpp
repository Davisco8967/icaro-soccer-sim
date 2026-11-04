// Unit test for libraries/arduino_sim (Arduino core of the simulator), with a fake
// icaro_hal clock instead of Webots. Built by `make unit`.
#include "arduino_sim/arduino_sim.cpp"

#include <cassert>
#include <cstdio>
#include <cstring>

// ---- Fake HAL: a clock that moves 4 ms per step --------------------------------
static uint32_t fakeUs = 0;
static int fakeSteps = 0;
void halStep() {
  fakeUs += 4000;
  fakeSteps++;
}
uint32_t halMicros() { return fakeUs; }
void halDelayMs(uint32_t ms) {
  for (uint32_t i = 0; i < (ms + 3) / 4; i++) halStep();
}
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

int main() {
  testTime();
  testMath();
  testRandom();
  testString();
  Serial.println("PASS test_arduino");
  return 0;
}
