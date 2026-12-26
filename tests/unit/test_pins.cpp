// Unit test of the virtual Teensy core (docs/TEENSY_VIRTUALE.md §3): board, wiring, pins,
// signals, interrupts, timers, CPU time, EEPROM, Servo, String, Serial input. A fake
// icaro_hal clock and a fake robot (RobotIo) instead of Webots. Built by `make unit`.
#define ARDUINO_SIM_BOARD_TEENSY41 1
#include "arduino_sim/arduino_sim.cpp"
#include "arduino_sim/pins.cpp"
#include "arduino_sim/wired_robot.cpp"
#include "arduino_sim/wire_spi.cpp"
#include "arduino_sim/usb_link.cpp"

#include <cassert>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <fstream>

#include "Adafruit_NeoPixel.h"
#include "EEPROM.h"
#include "Servo.h"
#include "Wire.h"

// ---- Fake HAL clock: 4 ms per step -----------------------------------------------------
static uint32_t fakeUs = 0;
static int fakeSteps = 0;
static int32_t encoderRate = 0;  // counts per step of encoder 0
static int32_t encoderCounts = 0;
namespace icarohal {  // the namespace of icaro_hal.h in the simulator
void halStep() {
  fakeUs += 4000;
  fakeSteps++;
  encoderCounts += encoderRate;
}
uint32_t halMicros() { return fakeUs; }
}  // namespace icarohal
void setup() {}
void loop() {}

// ---- Fake robot ------------------------------------------------------------------------
struct FakeIo : arduinosim::RobotIo {
  double ir[16] = {0}, line[16] = {0}, sonar[4] = {0}, motor[4] = {0};
  bool ball = false, start = false, led[2] = {false, false};
  double battery = 12, dribbler = 0, hz = 0;
  int kicks = 0;
  int irCount() override { return 16; }
  double irPulseUs(int i) override { return ir[i]; }
  int lineCount() override { return 16; }
  double lineRead(int i) override { return line[i]; }
  int ultrasonicCount() override { return 4; }
  double ultrasonicCm(int i) override { return sonar[i]; }
  int motorCount() override { return 4; }
  void setMotor(int i, double duty) override { motor[i] = duty; }
  int32_t encoderCount(int i) override { return i == 0 ? encoderCounts : 0; }
  bool ballInMouth() override { return ball; }
  double batteryVolts() override { return battery; }
  bool startSignal() override { return start; }
  void kick(double) override { kicks++; }
  void setDribbler(double duty) override { dribbler = duty; }
  int ledCount() override { return 2; }
  void setLed(int i, bool on) override { led[i] = on; }
  void tone(double f) override { hz = f; }
  std::map<std::string, double> moved;  // "pot 0" -> position chosen in the app
  double amps = 1.5;
  double batteryCurrent() override { return amps; }
  bool control(const std::string &kind, int index, double *value) override {
    const auto it = moved.find(kind + " " + std::to_string(index));
    if (it == moved.end()) return false;
    *value = it->second;
    return true;
  }
  double yaw = 0;  // rad, counter-clockwise
  bool imuMotion(simmodels::Bno055Motion *m) override {
    const double c = std::cos(yaw), s = std::sin(yaw);
    const double r[9] = {c, -s, 0, s, c, 0, 0, 0, 1};
    std::memcpy(m->rot, r, sizeof r);
    return true;
  }
};

static const char *kWiring =
    "ir 0-15 = 24 25 26 27 28 29 30 31 32 33 34 35 36 37 38 39\n"
    "line 0-15 = mux s0=20 s1=21 s2=22 s3=23 sig=A0\n"
    "motor 0 = pwm=2 dir=6\n"
    "motor 1 = in1=3 in2=7\n"
    "motor 2 = pwm=4 in1=8 in2=9 invert\n"
    "ultrasonic 0 = 10\n"
    "ultrasonic 1 = trig=11 echo=12\n"
    "encoder 0 = a=40 b=41\n"
    "kicker = 17\n"
    "dribbler = servo=5 # ESC\n"
    "ball = A2\n"
    "battery = A1 ratio=0.2\n"
    "led 0 = 13\n"
    "buzzer = 43\n"
    "button = 44 start\n";

static FakeIo io;
static arduinosim::WiredRobot *robot = nullptr;

static bool near(double a, double b, double tol) { return std::fabs(a - b) <= tol; }

static void testBoard() {
  static_assert(TEENSYDUINO >= 159, "Teensy macros");
#if !defined(ARDUINO_TEENSY41) || !defined(__IMXRT1062__)
#error "board macros"
#endif
  assert(A0 == 14 && A13 == 27 && A14 == 38 && A17 == 41 && LED_BUILTIN == 13);
  assert(NUM_DIGITAL_PINS == 55 && arduinosim::board().digitalPins == 55);
  assert(digitalPinHasPWM(2) && digitalPinHasPWM(54) && !digitalPinHasPWM(30) && !digitalPinHasPWM(17));
  assert(digitalPinToInterrupt(7) == 7 && analogInputToDigitalPin(15) == 39);
  assert(arduinosim::board().real && EEPROM.length() == 4284);
}

static void testWiringErrors() {
  auto parse = [](const char *text) {
    return simmodels::parseWiring(text, [](int n) { return arduinosim::analogInputPin(n); }, 55, "Teensy 4.1",
                                  arduinosim::i2cWireOf);
  };
  assert(parse(kWiring).errors.empty());
  const simmodels::Wiring w = parse(kWiring);
  assert(w.muxes.size() == 1 && w.muxes[0].select.size() == 4 && w.muxes[0].sig == 14);
  // The cases shared with the Python twin (boards.check_wiring): both parsers must agree.
  std::ifstream cases("tests/unit/data/wiring_cases.txt");
  assert(cases && "run from the top of the project (make unit)");
  int ok = 0, bad = 0;
  for (std::string line; std::getline(cases, line);) {
    if (line.empty() || line[0] == '#') continue;
    const size_t tab = line.find('\t');
    assert(tab != std::string::npos);
    const bool wantOk = line.compare(0, tab, "ok") == 0;
    const simmodels::Wiring e = parse(line.substr(tab + 1).c_str());
    if (e.errors.empty() != wantOk) std::fprintf(stderr, "wiring case %s: %s\n", wantOk ? "ok" : "bad", line.c_str());
    assert(e.errors.empty() == wantOk);
    (wantOk ? ok : bad)++;
  }
  assert(ok >= 5 && bad >= 20);
  // Two multiplexers sharing the select pins, a comment, a blank line, "name = value".
  const simmodels::Wiring two = parse(
      "line 0-7 = mux s0=20 s1=21 s2=22 sig=A0\n\n# second half\nline 8-15 = mux s0 = 20 s1=21 s2=22 sig=A1\n"
      "imu = bno055 i2c=0x28");
  assert(two.errors.empty() && two.muxes.size() == 2 && two.items.size() == 17);
  assert(two.items.back().value("i2c", 0) == 0x28);
  // I2C: Wire's pins by default, the same bus shared by two devices, placement p0..p7.
  const simmodels::Wiring i2c =
      parse("imu = bno055 i2c=0x28 mount=p4\nimu = bno055 i2c=0x29 sda=18 scl=19\nimu = bno055 i2c=0x28 sda=44 scl=45");
  assert(i2c.errors.empty() && i2c.items.size() == 3);
  assert(i2c.items[0].pinOf("sda") == 18 && i2c.items[0].pinOf("scl") == 19 && i2c.items[0].value("mount", 1) == 4);
  assert(i2c.items[2].pinOf("sda") == 44 && i2c.items[2].value("mount", 1) == 1);
  const simmodels::Wiring clash = parse("imu = bno055 i2c=0x28\nkicker = 19");
  assert(clash.errors.size() == 1 && clash.errors[0].find("pin 19 is already used by Wire SCL") != std::string::npos);
}

static void testCpuTime() {
  // A loop of digitalRead (20 ns each) costs simulated time: 200000 of them are one step.
  const int steps = fakeSteps;
  const uint64_t t0 = arduinosim::nowNs();
  for (int i = 0; i < 200000; i++) digitalRead(17);
  assert(arduinosim::nowNs() - t0 == 4000000 && fakeSteps == steps + 1);
  const unsigned long a = micros(), b = micros();
  assert(b - a == 0 || b - a == 1);  // 30 ns apart
  // A busy wait on millis() ends: every call costs time.
  const unsigned long start = millis();
  while (millis() - start < 10) {
  }
  assert(millis() - start == 10);
  // delay() of a real board is exact, not whole steps.
  const uint64_t t1 = arduinosim::nowNs();
  delay(1);
  assert(arduinosim::nowNs() - t1 == 1000000);
  // ARM_DWT_CYCCNT runs at 600 MHz.
  const uint32_t c0 = ARM_DWT_CYCCNT;
  delayMicroseconds(10);
  const uint32_t c1 = ARM_DWT_CYCCNT;
  assert(c1 - c0 >= 6000 && c1 - c0 < 6100);
}

static void testIr() {
  for (int p = 24; p <= 39; p++) pinMode(p, INPUT);
  io.ir[0] = 300;
  io.ir[5] = 0;
  delay(4);  // new sensor values after a step
  // pulseIn measures the TSSP pulse.
  const uint32_t w = pulseIn(24, LOW, 2000);
  assert(w >= 299 && w <= 301);
  // Sampled over a few periods, the output is LOW for 300/833 of the time.
  int low = 0, total = 0;
  const unsigned long start = micros();
  while (micros() - start < 3332) {
    low += digitalRead(24) == LOW;
    total++;
  }
  assert(near(static_cast<double>(low) / total, 300.0 / 833.3, 0.02));
  // No ball: always HIGH, pulseIn waits for its timeout and returns 0.
  const uint64_t t0 = arduinosim::nowNs();
  assert(pulseIn(29, LOW, 2000) == 0);
  assert(near((arduinosim::nowNs() - t0) / 1000.0, 2000, 2));
  assert(digitalRead(29) == HIGH);
  // Through an RC filter (analogRead on the same signal): its mean.
  // (pin 24 is A10 on the Teensy 4.1)
  assert(near(analogRead(A10), 1023 * (1 - 300 / 833.333), 1));
}

static volatile int irEdges = 0;
static void onIrEdge() { irEdges = irEdges + 1; }

static void testPinInterrupt() {
  irEdges = 0;
  attachInterrupt(digitalPinToInterrupt(24), onIrEdge, CHANGE);
  delay(10);  // 12 periods of 833 µs, two edges each
  detachInterrupt(24);
  assert(irEdges >= 23 && irEdges <= 25);
  irEdges = 0;
  attachInterrupt(24, onIrEdge, FALLING);
  noInterrupts();
  delay(5);
  assert(irEdges == 0);
  interrupts();  // the latched edge runs now, once
  assert(irEdges == 1);
  detachInterrupt(24);
}

static void testLineMux() {
  for (int p = 20; p <= 23; p++) pinMode(p, OUTPUT);
  io.line[5] = 800;
  io.line[10] = 120;
  delay(4);
  auto select = [](int ch) {
    for (int k = 0; k < 4; k++) digitalWrite(20 + k, (ch >> k) & 1);
  };
  select(5);
  assert(analogRead(A0) == 800);
  select(10);
  assert(analogRead(A0) == 120);
  analogReadResolution(12);
  assert(analogRead(A0) == static_cast<int>(120 / 1023.0 * 4095 + 0.5));
  analogReadResolution(10);
  assert(analogRead(0) == 120);  // analogRead(0) is A0
  // analogRead costs its conversion time.
  const uint64_t t0 = arduinosim::nowNs();
  analogRead(A0);
  assert(arduinosim::nowNs() - t0 == arduinosim::imxrt1062::analogReadNs);
}

static void testAnalogSensors() {
  // Battery through a 0.2 divider on a 3.3 V reference.
  assert(analogRead(A1) == static_cast<int>(12 * 0.2 / 3.3 * 1023 + 0.5));
  io.ball = true;
  delay(4);
  assert(digitalRead(A2) == HIGH);
  io.ball = false;
  delay(4);
  assert(digitalRead(A2) == LOW);
}

static void testUltrasonic() {
  io.sonar[0] = 50;
  io.sonar[1] = 120;
  delay(4);
  // Ping style: one pin for trigger and echo.
  pinMode(10, OUTPUT);
  digitalWrite(10, LOW);
  delayMicroseconds(2);
  digitalWrite(10, HIGH);
  delayMicroseconds(10);
  digitalWrite(10, LOW);
  pinMode(10, INPUT);
  const uint32_t echo = pulseIn(10, HIGH, 30000);
  assert(near(echo, 50 * arduinosim::kSonarUsPerCm, 2));
  // HC-SR04: trigger and echo pins.
  pinMode(11, OUTPUT);
  pinMode(12, INPUT);
  digitalWrite(11, HIGH);
  delayMicroseconds(10);
  digitalWrite(11, LOW);
  assert(near(pulseIn(12, HIGH, 30000), 120 * arduinosim::kSonarUsPerCm, 2));
}

static void testMotors() {
  pinMode(6, OUTPUT);
  analogWrite(2, 128);  // Teensy: 128/256
  digitalWrite(6, LOW);
  assert(io.motor[0] == -0.5);
  digitalWrite(6, HIGH);
  assert(io.motor[0] == 0.5);
  analogWriteResolution(12);
  analogWrite(2, 4096);
  assert(io.motor[0] == 1.0);
  analogWriteResolution(8);
  // Two PWM inputs.
  analogWrite(3, 64);
  digitalWrite(7, LOW);
  pinMode(7, OUTPUT);
  assert(io.motor[1] == 0.25);
  analogWrite(3, 0);
  analogWrite(7, 192);
  assert(io.motor[1] == -0.75);
  // Enable + two direction pins, inverted.
  pinMode(8, OUTPUT);
  pinMode(9, OUTPUT);
  analogWrite(4, 64);
  digitalWrite(8, HIGH);
  digitalWrite(9, LOW);
  assert(io.motor[2] == -0.25);
  digitalWrite(9, HIGH);  // both high: brake
  assert(io.motor[2] == 0);
}

// The pins for the app's test field: what the wiring puts there, what the sketch drives,
// what an input reads (after testLineMux, testAnalogSensors and testMotors).
static void testPinsJson() {
  const std::string j = robot->pinsJson(arduinosim::nowNs());
  auto has = [&](const char *s) {
    if (j.find(s) != std::string::npos) return true;
    std::fprintf(stderr, "pinsJson: no %s in %s\n", s, j.c_str());
    return false;
  };
  assert(j.front() == '[' && j.back() == ']');
  assert(has("{\"pin\":2,\"use\":\"motor 0 pwm\",\"mode\":\"out\",\"out\":1}"));
  assert(has("{\"pin\":6,\"use\":\"motor 0 dir\",\"mode\":\"out\",\"out\":1}"));
  assert(has("{\"pin\":20,\"use\":\"mux 0 S0\",\"mode\":\"out\""));
  assert(has("{\"pin\":14,\"use\":\"mux 0\",\"mode\":\"in\""));
  assert(has("{\"pin\":15,\"use\":\"battery\",\"mode\":\"in\",\"in\":1,\"analog\":0.727}"));
  assert(has("{\"pin\":12,\"use\":\"ultrasonic 1 echo\",\"mode\":\"in\""));
  assert(has("{\"pin\":24,\"use\":\"ir 0\",\"mode\":\"in\""));
  assert(has("{\"pin\":10,\"use\":\"ultrasonic 0 echo/trig\""));  // one pin, trigger and echo
  assert(has("{\"pin\":13,\"use\":\"led 0\",\"mode\":\"in\",\"in\":0,\"free\":true}"));  // nothing drives it
  // A pin with nothing on it and never touched by the sketch is left out.
  assert(j.find("{\"pin\":1,") == std::string::npos);
}

static volatile int32_t decoded = 0;
static void onEncoder() {
  // Quadrature decoding as on the robot: direction from A and B after the edge.
  static int last = 0;
  const int state = (digitalReadFast(40) << 1) | digitalReadFast(41);
  static const int8_t table[16] = {0, -1, 1, 0, 1, 0, 0, -1, -1, 0, 0, 1, 0, 1, -1, 0};
  decoded = decoded + table[(last << 2) | state];
  last = state;
}

static void testEncoder() {
  pinMode(40, INPUT);
  pinMode(41, INPUT);
  decoded = 0;
  attachInterrupt(40, onEncoder, CHANGE);
  attachInterrupt(41, onEncoder, CHANGE);
  encoderRate = 25;  // counts per step
  delay(40);         // 10 steps
  encoderRate = 0;
  delay(8);  // the counts of a step come one step later, evenly spaced
  assert(encoderCounts == 250 && decoded == 250);
  encoderRate = -10;
  delay(20);
  encoderRate = 0;
  delay(8);
  assert(decoded == 200);
  detachInterrupt(40);
  detachInterrupt(41);
}

static volatile int ticks = 0;
static void onTick() { ticks = ticks + 1; }

static void testIntervalTimer() {
  IntervalTimer timer;
  ticks = 0;
  assert(timer.begin(onTick, 1000));
  delay(10);
  assert(ticks == 10);
  noInterrupts();
  delay(5);
  assert(ticks == 10);
  interrupts();  // late: one call, then on the period again
  assert(ticks == 11);
  timer.update(500.0f);
  delay(10);
  assert(ticks >= 29 && ticks <= 31);
  timer.end();
  delay(5);
  const int after = ticks;
  delay(5);
  assert(ticks == after);
  // Four timers at most; a lambda with a capture works (Teensyduino 1.58+).
  IntervalTimer t[5];
  int calls = 0;
  for (int i = 0; i < 4; i++) assert(t[i].begin([&calls]() { calls++; }, 2000));
  assert(!t[4].begin(onTick, 1000));
  delay(4);
  assert(calls == 8);
}

static void testElapsed() {
  elapsedMillis ms;
  elapsedMicros us;
  delay(25);
  assert(ms == 25 && us >= 25000 && us <= 25001);
  ms = 0;
  delay(3);
  assert(ms == 3);
}

static void testKickerDribblerLed() {
  pinMode(17, OUTPUT);
  const int kicks = io.kicks;
  digitalWrite(17, HIGH);
  digitalWrite(17, HIGH);
  delay(20);
  digitalWrite(17, LOW);
  assert(io.kicks == kicks + 1);
  Servo esc;
  esc.attach(5, 1000, 2000);
  esc.writeMicroseconds(1500);
  assert(io.dribbler == 0.5);
  esc.write(180);
  assert(io.dribbler == 1.0);
  esc.detach();
  assert(io.dribbler == 0);
  pinMode(LED_BUILTIN, OUTPUT);
  digitalWrite(LED_BUILTIN, HIGH);
  assert(io.led[0]);
  digitalToggle(LED_BUILTIN);
  assert(!io.led[0]);
  tone(43, 2000, 50);
  assert(io.hz == 2000);
  delay(60);
  assert(io.hz == 0);
}

static void testButton() {
  pinMode(44, INPUT_PULLUP);
  assert(digitalRead(44) == HIGH);
  io.start = true;  // the referee gives the start: pressed for 0.2 s
  delay(4);
  assert(digitalRead(44) == LOW);
  delay(150);
  assert(digitalRead(44) == LOW);
  delay(60);
  assert(digitalRead(44) == HIGH);
}

// A BNO055 of the wiring on Wire: silent while it starts, then its registers; the heading
// follows the robot at the next simulation step.
static void testI2cImu() {
  arduinosim::WiredRobot r(io, "imu = bno055 i2c=0x28 # Wire, 18/19", arduinosim::nowNs(), 4000000);
  assert(r.problems().empty());
  arduinosim::setPinBus(&r);
  io.yaw = 0;
  Wire.begin();
  auto readReg = [](uint8_t reg, uint8_t n, uint8_t *out) {
    Wire.beginTransmission(0x28);
    Wire.write(reg);
    if (Wire.endTransmission(false) != 0) return false;
    if (Wire.requestFrom(0x28, static_cast<int>(n)) != n) return false;
    for (int k = 0; k < n; k++) out[k] = static_cast<uint8_t>(Wire.read());
    return true;
  };
  uint8_t id = 0;
  assert(!readReg(0x00, 1, &id));  // starting up
  delay(400);
  assert(readReg(0x00, 1, &id) && id == 0xA0);
  assert(r.i2c(18, 19, 0x29) == nullptr && r.i2c(17, 16, 0x28) == nullptr);
  Wire.beginTransmission(0x28);
  Wire.write(0x3D);
  Wire.write(0x0C);  // NDOF
  assert(Wire.endTransmission() == 0);
  delay(20);
  uint8_t h[2] = {};
  assert(readReg(0x1A, 2, h) && (h[0] | (h[1] << 8)) == 90 * 16);  // facing +X: east of the +Y north
  io.yaw = 3.14159265358979323846 / 2;
  delay(20);
  assert(readReg(0x1A, 2, h) && (h[0] | (h[1] << 8)) == 0);
  arduinosim::setPinBus(robot);
}

// Chips described by a table (sim_models/i2c_table.h), as components.device_line() writes them.
static bool readFrom(uint8_t address, uint8_t reg, int n, uint8_t *out) {
  Wire.beginTransmission(address);
  Wire.write(reg);
  if (Wire.endTransmission(false) != 0) return false;
  if (Wire.requestFrom(address, static_cast<uint8_t>(n)) != n) return false;
  for (int k = 0; k < n; k++) out[k] = static_cast<uint8_t>(Wire.read());
  return true;
}

static void testI2cTable() {
  arduinosim::WiredRobot r(io, "sensor = compass i2c=0x60\nsensor = meter i2c=0x40", arduinosim::nowNs(), 4000000,
                           "compass width=1 bit7=1 period=0 boot=0.1 0x01=direzione_oraria:u8:0.7083333:0:0 "
                           "0x02=direzione_oraria:u16be:10:0:0 0x04=distanza.2:i16le:-100:5:0 0x1e=255:u8:1:0:0 "
                           "0x20=7:u8:1:0:0:rw|meter width=2 bit7=0 period=0 boot=0 0x01=corrente:i16be:10000:0:0 "
                           "0x02=batteria:u16be:250:0:3 0x05=0:u16be:1:0:0:rw");
  for (const std::string &p : r.problems()) std::fprintf(stderr, "%s\n", p.c_str());
  assert(r.problems().empty());
  arduinosim::setPinBus(&r);
  io.yaw = 0;
  io.sonar[2] = 12.5;
  Wire.begin();
  uint8_t v[4] = {};
  assert(!readFrom(0x60, 1, 1, v));  // still starting up
  delay(120);
  assert(readFrom(0x60, 1, 3, v));   // east: 90 deg clockwise from north; the pointer moves on
  assert(v[0] == 64 && (v[1] << 8 | v[2]) == 900);
  assert(readFrom(0x60, 0x84, 2, v));  // bit 7 is not part of the address
  assert(static_cast<int16_t>(v[0] | v[1] << 8) == -1245);
  auto write = [](uint8_t reg, uint8_t value) {
    Wire.beginTransmission(0x60);
    Wire.write(reg);
    Wire.write(value);
    return Wire.endTransmission();
  };
  assert(write(0x20, 99) == 0 && write(0x1E, 3) == 0);
  assert(readFrom(0x60, 0x20, 1, v) && v[0] == 99);
  assert(readFrom(0x60, 0x1E, 1, v) && v[0] == 255);  // read only
  assert(readFrom(0x60, 0x50, 1, v) && v[0] == 0);    // not in the table
  // 16-bit registers, the voltage from bit 3; the reading saturates as the chip's.
  assert(readFrom(0x40, 0x01, 2, v) && (v[0] << 8 | v[1]) == 15000);
  assert(readFrom(0x40, 0x02, 2, v) && (v[0] << 8 | v[1]) >> 3 == 3000);
  io.amps = 9;
  delay(8);
  assert(readFrom(0x40, 0x01, 2, v) && (v[0] << 8 | v[1]) == 32767);
  io.amps = 1.5;
  // An address nobody has: in the panel, so the page can say so.
  assert(!readFrom(0x33, 0, 1, v));
  const std::string panel = r.panelJson();
  assert(panel.find("\"name\":\"compass\",\"address\":96") != std::string::npos);
  assert(panel.find("\"name\":\"\",\"address\":51") != std::string::npos);
  // Tables that are wrong or missing: a problem in words, no crash.
  for (const char *table : {"", "compass", "compass width=1 0x01=nord:u8:1:0:0", "compass width=1 0x01=palla:u9:1:0:0",
                            "compass width=1 0x01=palla:u8:x:0:0", "compass width=3 0x01=palla:u8:1:0:0",
                            "compass width=1 0x100=palla:u8:1:0:0", "compass width=1 0x01=palla", "|||"}) {
    arduinosim::WiredRobot wrong(io, "sensor = compass i2c=0x60", arduinosim::nowNs(), 4000000, table);
    if (wrong.problems().empty()) std::fprintf(stderr, "accepted: \"%s\"\n", table);
    assert(!wrong.problems().empty());
  }
  arduinosim::setPinBus(robot);
}

// Switches, buttons, potentiometers, an SSD1306 and a strip of LEDs.
static void testPanel() {
  arduinosim::WiredRobot r(io, "switch 0 = 30 on\nswitch 1 = 31 active=high\npush 0 = 32\npot 0 = A3 value=0.25\n"
                               "display = ssd1306 i2c=0x3c height=32\nstrip 0 = 33 count=3\nstrip 1 = 34 count=2 rgbw",
                           arduinosim::nowNs(), 4000000);
  assert(r.problems().empty());
  arduinosim::setPinBus(&r);
  for (int pin : {30, 32}) pinMode(pin, INPUT_PULLUP);
  pinMode(31, INPUT_PULLDOWN);
  pinMode(A3, INPUT);  // an earlier test had the kicker there
  assert(digitalRead(30) == LOW && digitalRead(31) == LOW && digitalRead(32) == HIGH);
  assert(std::abs(analogRead(A3) - 256) <= 4);
  io.moved = {{"switch 0", 0}, {"switch 1", 1}, {"push 0", 1}, {"pot 0", 1}};
  delay(8);
  assert(digitalRead(30) == HIGH && digitalRead(31) == HIGH && digitalRead(32) == LOW && analogRead(A3) >= 1019);
  io.moved.clear();

  auto has = [&r](const char *what) { return r.panelJson().find(what) != std::string::npos; };
  Wire.begin();
  auto command = [](std::initializer_list<int> bytes) {
    Wire.beginTransmission(0x3C);
    Wire.write(0x00);
    for (int b : bytes) Wire.write(static_cast<uint8_t>(b));
    assert(Wire.endTransmission() == 0);
  };
  assert(has("\"on\":false"));
  command({0xAF, 0x20, 0x00, 0xA1, 0xC8});
  assert(has("\"on\":true,\"pump\":false"));  // dark until the charge pump is on
  command({0x8D});
  command({0x14});  // an argument in the next transmission
  Wire.beginTransmission(0x3C);
  Wire.write(0x40);
  Wire.write(0x01);
  assert(Wire.endTransmission() == 0);
  // A1 and C8 as every library sends them: the first bit is the top left corner.
  assert(has("\"pump\":true") && has("\"rows\":\"80000000"));

  Adafruit_NeoPixel strip(3, 33, NEO_GRB + NEO_KHZ800), white(2, 34, NEO_GRBW + NEO_KHZ800);
  strip.begin();
  white.begin();
  assert(has("\"sent\":false"));
  strip.setPixelColor(1, strip.Color(255, 16, 1));
  strip.setPixelColor(3, 255, 0, 0);  // past the end: ignored
  const uint64_t t0 = arduinosim::nowNs();
  strip.show();
  assert(arduinosim::nowNs() - t0 >= 90000);
  assert(has("\"colors\":\"000000ff1001000000\""));
  strip.show();  // waits for the 300 us of silence
  assert(arduinosim::nowNs() - t0 >= 480000);
  white.setPixelColor(0, 0, 0, 0, 32);
  white.show();
  assert(has("\"colors\":\"202020000000\""));
  strip.setBrightness(128);
  strip.fill(strip.Color(200, 0, 0));
  strip.show();
  assert(has("\"colors\":\"640000640000640000\""));
  arduinosim::setPinBus(robot);
}

static void testEeprom() {
  const char *path = "build/unit/eeprom_test.bin";
  std::remove(path);
  arduinosim::setEepromFile(path);
  assert(EEPROM.read(7) == 0xFF);  // erased
  EEPROM.write(7, 42);
  struct Calibration {
    float white;
    int16_t offset;
  } c = {612.5f, -3};
  EEPROM.put(100, c);
  EEPROM[8] = 9;
  EEPROM[8] += 1;
  // Read again from the file, as after a reset.
  arduinosim::setEepromFile(path);
  Calibration r = {0, 0};
  EEPROM.get(100, r);
  assert(EEPROM.read(7) == 42 && EEPROM[8] == 10 && r.white == 612.5f && r.offset == -3);
  std::remove(path);
}

static void testString() {
  String s = "  Ciao, Mondo  ";
  s.trim();
  assert(s == "Ciao, Mondo" && s.length() == 11);
  assert(s.indexOf(',') == 4 && s.indexOf("Mondo") == 6 && s.lastIndexOf('o') == 10 && s.indexOf('z') == -1);
  assert(s.substring(6) == "Mondo" && s.substring(0, 4) == "Ciao" && s.startsWith("Ci") && s.endsWith("do"));
  String t = s;
  t.toUpperCase();
  assert(t == "CIAO, MONDO" && t.equalsIgnoreCase(s) && !t.equals(s));
  t.replace("MONDO", "ROBOT");
  t.replace(',', ';');
  assert(t == "CIAO; ROBOT");
  t.remove(4);
  assert(t == "CIAO");
  String n = String("v=") + 12 + ' ' + 3.5 + " " + String(255, HEX);
  assert(n == "v=12 3.50 FF");
  assert(String("42").toInt() == 42 && String("1.5").toFloat() == 1.5f && String(-7) == "-7");
  char buf[5];
  s.toCharArray(buf, sizeof buf);
  assert(std::strcmp(buf, "Ciao") == 0);
  assert(String(F("flash")) == "flash");
}

struct Capture : Print {
  std::string text;
  size_t write(uint8_t c) override {
    text += static_cast<char>(c);
    return 1;
  }
  using Print::write;
};

struct Point : Printable {
  int x = 3, y = -4;
  size_t printTo(Print &p) const override { return p.print(x) + p.print(',') + p.print(y); }
};

static void testPrintAndSerialInput() {
  Capture c;
  c.print(F("p="));
  c.print(Point());
  c.println();
  c.print(-1, HEX);
  c.print(' ');
  c.print(static_cast<uint8_t>(65));
  assert(c.text == "p=3,-4\r\nFFFFFFFF 65");
  const char *typed = "go 12 -3.25\nfine\n";
  arduinosim::usbSerialInput(reinterpret_cast<const uint8_t *>(typed), std::strlen(typed));
  assert(Serial.available() == static_cast<int>(std::strlen(typed)));
  assert(Serial.find("go") && Serial.parseInt() == 12 && Serial.parseFloat() == -3.25f);
  assert(Serial.read() == '\n' && Serial.readStringUntil('\n') == "fine" && Serial.available() == 0);
  // Nothing more: readString waits for its timeout (simulated time), then gives up.
  Serial.setTimeout(20);
  const unsigned long t0 = millis();
  assert(Serial.readString() == "" && millis() - t0 >= 20);
  assert(Serial && Serial.dtr());
}

// ---- USB port of the app (usb_link.h) -----------------------------------------------------
struct FakeHost : arduinosim::UsbHost {
  std::string in, out, sent;  // in: from the app; out: written; sent: flushed to the app
  size_t read(uint8_t *buf, size_t cap) override {
    const size_t n = std::min(cap, in.size());
    std::memcpy(buf, in.data(), n);
    in.erase(0, n);
    return n;
  }
  void write(const uint8_t *data, size_t n) override { out.append(reinterpret_cast<const char *>(data), n); }
  void flush() override {
    sent += out;
    out.clear();
  }
};

// Waiting in a loop on a port (the camera's bytes) lets the simulated time pass.
static void testSerialWait() {
  Serial1.begin(115200);
  simmodels::UartLine &line = simmodels::serialPort(1).toSketch;
  line.setTxBaud(115200);
  const uint8_t x = 'x';
  const double start = arduinosim::nowNs() * 1e-9;
  line.write(start + 0.010, &x, 1);
  long spins = 0;
  while (!Serial1.available() && spins < 100000000L) spins++;
  assert(Serial1.read() == 'x');
  assert(arduinosim::nowNs() * 1e-9 >= start + 0.010);
  assert(spins < 10000000L);
  Serial1.end();
}

// map() as the Teensy 4 core: rounded integers, floats in floating point.
static void testMap() {
  assert(map(512, 0, 1023, 0, 255) == 128);
  assert(map(0, 0, 1023, 0, 255) == 0 && map(1023, 0, 1023, 0, 255) == 255);
  assert(map(5, 5, 5, 1, 3) == 2);
  assert(std::fabs(map(0.5f, 0, 1, 0, 100) - 50.0f) < 1e-4f);
  assert(map(-10, 0, 100, 0, 10) == -1);
}

static void testUsbFrames() {
  std::string data;
  std::string ports;
  arduinosim::UsbFrameDecoder d;
  auto feed = [&](const std::string &bytes) {
    d.feed(
        reinterpret_cast<const uint8_t *>(bytes.data()), bytes.size(), [&](uint8_t c) { data += static_cast<char>(c); },
        [&](bool open) { ports += open ? 'o' : 'c'; });
  };
  feed(std::string("a\xFF\xFF", 3));
  feed(std::string("\xFF\x01" "b\xFF", 4));  // a command split across two reads
  feed(std::string("\x00\xFF\x07z", 4));     // unknown command 7: ignored
  assert(data == std::string("a\xFF" "bz", 4) && ports == "oc");
}

static void testUsbPort() {
  FakeHost host;
  arduinosim::setUsbHost(&host);
  // No Serial Monitor: Serial is false and waiting on it costs yield(), as on the Teensy.
  uint64_t t0 = arduinosim::nowNs();
  assert(!Serial && !Serial.dtr());
  assert(arduinosim::nowNs() - t0 == arduinosim::board().costs.yieldNs);
  t0 = arduinosim::nowNs();
  assert(Serial.available() == 0 && arduinosim::nowNs() - t0 == arduinosim::board().costs.yieldNs);
  // The monitor opens the port: true 15 ms after the step that brings the news.
  host.in = std::string("\xFF\x01", 2);
  const unsigned long start = millis();
  int checks = 0;
  while (!Serial) checks++;
  const unsigned long waited = millis() - start;
  assert(Serial.dtr() && waited >= 15 && waited <= 15 + 4 + 1 && checks > 1000);
  // Bytes go out as written ('\r' too), at the next step.
  host.sent.clear();
  Serial.println("pronto");
  assert(host.sent.empty() && host.out == "pronto\r\n");
  delay(4);
  assert(host.sent == "pronto\r\n" && host.out.empty());
  Serial.print('x');
  Serial.flush();
  assert(host.sent == "pronto\r\nx");
  // Typed bytes arrive at a step boundary, 0xFF unescaped.
  host.in = std::string("a\xFF\xFF" "b", 4);
  assert(Serial.available() == 0);
  delay(4);
  assert(Serial.available() == 3 && Serial.read() == 'a' && Serial.read() == 0xFF && Serial.read() == 'b');
  // The monitor closes the port.
  host.in = std::string("\xFF\x00", 2);
  delay(4);
  assert(!Serial.dtr() && !Serial);
  // Back to the Webots console: always open, no time spent.
  arduinosim::setUsbHost(nullptr);
  t0 = arduinosim::nowNs();
  assert(Serial && Serial.dtr() && arduinosim::nowNs() == t0);
}

int main() {
  arduinosim::setStepUs(4000);
  halStep();  // halBegin() runs one step
  arduinosim::WiredRobot r(io, kWiring, arduinosim::nowNs(), 4000000);
  if (!r.problems().empty()) std::fprintf(stderr, "%s\n", r.problems()[0].c_str());
  assert(r.problems().empty());
  robot = &r;
  arduinosim::setPinBus(&r);
  testBoard();
  testWiringErrors();
  testCpuTime();
  testIr();
  testPinInterrupt();
  testLineMux();
  testAnalogSensors();
  testUltrasonic();
  testMotors();
  testPinsJson();
  testEncoder();
  testIntervalTimer();
  testElapsed();
  testKickerDribblerLed();
  testButton();
  testI2cImu();
  testI2cTable();
  testPanel();
  testEeprom();
  testString();
  testPrintAndSerialInput();
  testUsbFrames();
  testUsbPort();
  testSerialWait();
  testMap();
  std::printf("PASS test_pins\n");
  return 0;
}
