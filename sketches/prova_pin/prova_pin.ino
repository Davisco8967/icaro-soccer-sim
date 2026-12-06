// prova_pin: every device of the robot read and driven through the pins of the Teensy 4.1,
// with the default wiring of protos/IcaroRobot.proto (field `wiring`), and compared with the
// icaro_hal.h function that gives the same value (docs/TEENSY_VIRTUALE.md §3.3). It is the
// sketch of worlds/test_pins.wbt: only a test uses icaro_hal.h next to the pins.
//
// Each group of checks goes on the team radio for controllers/test_pins, in short messages:
// "start <EEPROM byte 0>", "ok <group>" or "bad <group>", then "done <groups that failed>".
// After that, "ok stop" and "ok play" when the referee's signal on the button pin changes.
// The details of a failure are on Serial. Every start adds 1 to EEPROM byte 0.
#include <Arduino.h>
#include <EEPROM.h>
#include <icaro_hal.h>

// ---- Default wiring of protos/IcaroRobot.proto ------------------------------------------
const int IR_COUNT = 16, LINE_COUNT = 16, SONAR_COUNT = 4, WHEELS = 4;
const uint8_t IR_PIN[IR_COUNT] = {24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39};
const uint8_t MUX_SELECT[4] = {20, 21, 22, 23};  // CD74HC4067 S0-S3
const uint8_t MUX_SIG = A0;
const uint8_t MOTOR_PWM[WHEELS] = {2, 3, 4, 5};
const uint8_t MOTOR_DIR[WHEELS] = {6, 7, 8, 9};
const uint8_t ENCODER_A[WHEELS] = {45, 47, 49, 51};
const uint8_t ENCODER_B[WHEELS] = {46, 48, 50, 52};
const uint8_t SONAR_PIN[SONAR_COUNT] = {10, 11, 40, 41};  // trigger and echo on one pin
const uint8_t KICKER = 17;
const uint8_t BALL = A2;
const uint8_t BATTERY = A1;
const double BATTERY_RATIO = 0.2;  // divider: V_pin = 0.2 V_battery
const uint8_t BUTTON = 44;         // "switch": LOW while the referee says play (Communication Module)
const int EEPROM_ADDRESS = 0;

// ---- Test settings ----------------------------------------------------------------------
const double VREF = 3.3;                 // full scale of analogRead on the Teensy 4.x
const int ANALOG_TOP = 1023;             // analogRead at 10 bits (default)
const double SONAR_US_PER_CM = 58.3;     // HC-SR04: echo length per cm
const uint32_t IR_TIMEOUT_US = 2000;     // more than a period of the ball (833 us)
const uint32_t SONAR_TIMEOUT_US = 30000; // 4 m of range is 23.3 ms of echo
const int DRIVE_VALUE = 77;              // analogWrite at 8 bits: duty 77/256 = 30 %
const uint32_t DRIVE_MS = 500;
const int32_t MIN_COUNTS = 100;          // counts each wheel must turn while driven
const int QUIET_STEPS = 20;              // wheels still: no count changes for 80 ms

int failedGroups = 0;

void send(const char *text) { teamSend(text, static_cast<int>(strlen(text))); }

void report(const char *group, bool ok) {
  char text[kTeamMessageMax + 1];
  snprintf(text, sizeof text, "%s %s", ok ? "ok" : "bad", group);
  send(text);
  Serial.printf("prova_pin: %s %s\n", group, ok ? "ok" : "SBAGLIATO");
  if (!ok) failedGroups++;
}

// The robot must have as many devices as the wiring.
bool hasCount(const char *what, int robot, int wired) {
  if (robot != wired) Serial.printf("  %s: %d on the robot, %d in the wiring\n", what, robot, wired);
  return robot == wired;
}

// Waits for the start of the next simulation step: an icaro_hal reading holds for a whole
// step, and the pins follow it from the start of that step.
void nextStep() {
  const uint32_t step = halMicros();
  while (halMicros() == step) delayMicroseconds(20);
}

// Runs `measure` from the start of a step, again (at most 3 times) if it ran into the next
// step: then the icaro_hal value it compares with may have changed. False if it never fit.
template <typename F>
bool inOneStep(F measure) {
  for (int attempt = 0; attempt < 3; attempt++) {
    nextStep();
    const uint32_t step = halMicros();
    measure();
    if (halMicros() == step) return true;
  }
  return false;
}

// ---- Button, kicker ---------------------------------------------------------------------
// No referee yet: playing, so the pin is LOW from the start and stays LOW.
bool checkButton() {
  pinMode(BUTTON, INPUT_PULLUP);
  const bool atStart = digitalRead(BUTTON) == LOW;
  delay(250);
  const bool later = digitalRead(BUTTON) == LOW;
  if (!atStart || !later || !startSignal())
    Serial.printf("  button: LOW at start %d, after 0.25 s %d, startSignal %d\n", atStart, later, startSignal());
  return atStart && later && startSignal();
}

bool checkKicker() {
  pinMode(KICKER, OUTPUT);
  digitalWrite(KICKER, LOW);
  nextStep();
  const bool readyBefore = kickerReady();
  digitalWrite(KICKER, HIGH);  // rising edge: kick(1), the capacitor is empty for a while
  const bool readyAfter = kickerReady();
  delay(30);
  digitalWrite(KICKER, LOW);
  if (!readyBefore || readyAfter) Serial.printf("  kicker: ready before %d, after %d\n", readyBefore, readyAfter);
  return readyBefore && !readyAfter;
}

// ---- Sensors ----------------------------------------------------------------------------
bool checkIr() {
  if (!hasCount("ir", irCount(), IR_COUNT)) return false;
  bool ok = true;
  int seen = 0;
  for (int i = 0; i < IR_COUNT; i++) pinMode(IR_PIN[i], INPUT);
  for (int i = 0; i < IR_COUNT; i++) {
    int hal = 0;
    uint32_t pin = 0;
    const bool fit = inOneStep([&] {
      hal = irPulseUs(i);
      pin = pulseIn(IR_PIN[i], LOW, IR_TIMEOUT_US);
    });
    if (hal > 0) seen++;
    if (!fit || abs(static_cast<int>(pin) - hal) > 1) {
      Serial.printf("  ir %d: pulseIn %lu us, irPulseUs %d us\n", i, static_cast<unsigned long>(pin), hal);
      ok = false;
    }
  }
  if (seen < 3) Serial.printf("  ir: only %d sensors see the ball\n", seen);
  return ok && seen >= 3;
}

bool checkLine() {
  bool ok = hasCount("line", lineCount(), LINE_COUNT);
  for (int k = 0; k < 4; k++) pinMode(MUX_SELECT[k], OUTPUT);
  int pin[LINE_COUNT], hal[LINE_COUNT];
  ok = ok && inOneStep([&] {
    for (int c = 0; c < LINE_COUNT; c++) {
      for (int k = 0; k < 4; k++) digitalWrite(MUX_SELECT[k], (c >> k) & 1);
      pin[c] = analogRead(MUX_SIG);
      hal[c] = lineRead(c);
    }
  });
  int lo = ANALOG_TOP, hi = 0;
  for (int c = 0; ok && c < LINE_COUNT; c++) {
    lo = min(lo, hal[c]);
    hi = max(hi, hal[c]);
    if (pin[c] != hal[c]) {
      Serial.printf("  line %d: analogRead %d, lineRead %d\n", c, pin[c], hal[c]);
      ok = false;
    }
  }
  // Some sensors on the white line, some on the green: a wrong channel would show.
  if (hi - lo < 200) Serial.printf("  line: readings only from %d to %d\n", lo, hi);
  return ok && hi - lo >= 200;
}

bool checkUltrasonic() {
  bool ok = hasCount("ultrasonic", ultrasonicCount(), SONAR_COUNT);
  for (int i = 0; i < SONAR_COUNT && ok; i++) {
    const uint8_t p = SONAR_PIN[i];
    float hal = 0;
    // The sonar measures when the trigger ends: the reading of that step.
    const bool fit = inOneStep([&] {
      hal = ultrasonicCm(i);
      pinMode(p, OUTPUT);
      digitalWrite(p, HIGH);
      delayMicroseconds(10);
      digitalWrite(p, LOW);
    });
    pinMode(p, INPUT);
    const uint32_t echo = pulseIn(p, HIGH, SONAR_TIMEOUT_US);
    if (!fit || echo == 0 || fabs(echo - hal * SONAR_US_PER_CM) > 1.5) {
      Serial.printf("  ultrasonic %d: echo %lu us = %.2f cm, ultrasonicCm %.2f cm\n", i,
                    static_cast<unsigned long>(echo), echo / SONAR_US_PER_CM, hal);
      ok = false;
    }
  }
  return ok;
}

bool checkBattery() {
  int pin = 0;
  double volts = 0;
  const bool fit = inOneStep([&] {
    pin = analogRead(BATTERY);
    volts = batteryVolts();
  });
  const int expected = static_cast<int>(lround(min(1.0, BATTERY_RATIO * volts / VREF) * ANALOG_TOP));
  if (!fit || abs(pin - expected) > 1)
    Serial.printf("  battery: analogRead %d, %.2f V gives %d\n", pin, volts, expected);
  return fit && abs(pin - expected) <= 1;
}

bool checkBall() {
  pinMode(BALL, INPUT);
  bool pin = false, hal = true;
  const bool fit = inOneStep([&] {
    pin = digitalRead(BALL) == HIGH;
    hal = ballInMouth();
  });
  if (!fit || pin != hal) Serial.printf("  ball: digitalRead %d, ballInMouth %d\n", pin, hal);
  return fit && pin == hal;
}

// ---- Motors and encoders ----------------------------------------------------------------
// Quadrature decoding: previous AB and new AB give the step (A leads B going forward).
const int8_t QUADRATURE[16] = {0, -1, 1, 0, 1, 0, 0, -1, -1, 0, 0, 1, 0, 1, -1, 0};
volatile int32_t decoded[WHEELS];
volatile uint8_t phase[WHEELS];

uint8_t readPhase(int w) {
  return static_cast<uint8_t>(digitalReadFast(ENCODER_A[w]) << 1 | digitalReadFast(ENCODER_B[w]));
}

template <int W>
void onEncoder() {
  const uint8_t now = readPhase(W);
  decoded[W] = decoded[W] + QUADRATURE[phase[W] << 2 | now];
  phase[W] = now;
}

void (*const ENCODER_ISR[WHEELS])() = {onEncoder<0>, onEncoder<1>, onEncoder<2>, onEncoder<3>};

// Waits until no encoder count changes for QUIET_STEPS steps; false after `timeoutMs`.
bool wheelsStill(uint32_t timeoutMs) {
  int32_t last[WHEELS];
  for (int w = 0; w < WHEELS; w++) last[w] = encoderCount(w);
  int quiet = 0;
  const uint32_t start = millis();
  while (quiet < QUIET_STEPS && millis() - start < timeoutMs) {
    nextStep();
    bool same = true;
    for (int w = 0; w < WHEELS; w++) {
      const int32_t c = encoderCount(w);
      if (c != last[w]) same = false;
      last[w] = c;
    }
    quiet = same ? quiet + 1 : 0;
  }
  return quiet >= QUIET_STEPS;
}

// All wheels forward through the driver pins: the robot turns in place (controllers/test_pins
// checks it). The counts decoded from the interrupts must be those of encoderCount().
bool checkMotorsAndEncoders() {
  if (!hasCount("motor", motorCount(), WHEELS)) return false;
  if (!wheelsStill(1000)) {
    Serial.printf("  encoder: the wheels do not stand still\n");
    return false;
  }
  bool ok = true;
  int32_t start[WHEELS];
  for (int w = 0; w < WHEELS; w++) {
    pinMode(ENCODER_A[w], INPUT);
    pinMode(ENCODER_B[w], INPUT);
    start[w] = encoderCount(w);
    decoded[w] = 0;
    phase[w] = readPhase(w);
    attachInterrupt(digitalPinToInterrupt(ENCODER_A[w]), ENCODER_ISR[w], CHANGE);
    attachInterrupt(digitalPinToInterrupt(ENCODER_B[w]), ENCODER_ISR[w], CHANGE);
  }
  for (int w = 0; w < WHEELS; w++) {
    pinMode(MOTOR_DIR[w], OUTPUT);
    digitalWrite(MOTOR_DIR[w], HIGH);
    analogWrite(MOTOR_PWM[w], DRIVE_VALUE);
  }
  delay(DRIVE_MS);
  for (int w = 0; w < WHEELS; w++) analogWrite(MOTOR_PWM[w], 0);
  if (!wheelsStill(2000)) {
    Serial.printf("  encoder: the wheels do not stop\n");
    ok = false;
  }
  for (int w = 0; w < WHEELS; w++) {
    detachInterrupt(digitalPinToInterrupt(ENCODER_A[w]));
    detachInterrupt(digitalPinToInterrupt(ENCODER_B[w]));
    const int32_t turned = encoderCount(w) - start[w];
    if (turned < MIN_COUNTS || decoded[w] != turned) {
      Serial.printf("  encoder %d: decoded %ld, encoderCount %ld\n", w, static_cast<long>(decoded[w]),
                    static_cast<long>(turned));
      ok = false;
    }
  }
  return ok;
}

// ---- EEPROM -----------------------------------------------------------------------------
void startEeprom() {
  const uint8_t previous = EEPROM.read(EEPROM_ADDRESS);
  EEPROM.write(EEPROM_ADDRESS, static_cast<uint8_t>(previous + 1));
  char text[kTeamMessageMax + 1];
  snprintf(text, sizeof text, "start %u", previous);
  send(text);
  Serial.printf("prova_pin: EEPROM[%d] = %u, now %u\n", EEPROM_ADDRESS, previous, EEPROM.read(EEPROM_ADDRESS));
}

void setup() {
  Serial.begin(115200);
  startEeprom();
  report("button", checkButton());
  report("kicker", checkKicker());
  report("ir", checkIr());
  report("line", checkLine());
  report("ultrasonic", checkUltrasonic());
  report("battery", checkBattery());
  report("ball", checkBall());
  report("encoder", checkMotorsAndEncoders());
  char text[kTeamMessageMax + 1];
  snprintf(text, sizeof text, "done %d", failedGroups);
  send(text);
  Serial.printf("prova_pin: fine, %d gruppi sbagliati\n", failedGroups);
}

// After the checks: the referee's stop and start, seen on the button pin.
void loop() {
  static bool wasPlaying = true;
  const bool playing = digitalRead(BUTTON) == LOW;
  if (playing != wasPlaying) report(playing ? "play" : "stop", playing == startSignal());
  wasPlaying = playing;
  delay(4);
}
