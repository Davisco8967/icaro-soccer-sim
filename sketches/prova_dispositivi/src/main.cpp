// prova_dispositivi: electronics that the simulator knows only from the robot's files
// (docs/ROADMAP.md fase 39), read as a team's own driver would: a CMPS12 compass and an INA219
// described by their registers in componenti/, an SSD1306 display, a switch, a push button, a
// potentiometer and a strip of WS2812 LEDs. It is the sketch of worlds/test_devices.wbt: only a
// test uses icaro_hal.h next to the pins.
//
// Each group of checks goes on the team radio for controllers/test_devices: "ok <group>" or
// "bad <group>", "bearing <heading in 1/10 deg>", then "done <groups that failed>".
#include <Adafruit_NeoPixel.h>
#include <Arduino.h>
#include <Wire.h>
#include <icaro_hal.h>

// ---- Wiring (field wiring of worlds/test_devices.wbt) -------------------------------------
const uint8_t CMPS12 = 0x60, INA219 = 0x40, OLED = 0x3C, NOBODY = 0x55;
const int SWITCH_PIN = 30, PUSH_PIN = 31, POT_PIN = A3, STRIP_PIN = 32, STRIP_LEDS = 8;

// ---- Test settings ----------------------------------------------------------------------
const float SAME_DEG = 1.5f;     // compass against the gyro heading over a turn: noise and drift
const float SAME_VOLT = 0.1f;    // INA219 (4 mV steps) against batteryVolts(), its noise
const float TURN_DUTY = 0.4f;
const uint32_t TURN_MS = 800;
const float MIN_TURN_DEG = 40;
const int POT_READING = 256, POT_TOLERANCE = 12;  // value=0.25 of 1023

Adafruit_NeoPixel strip(STRIP_LEDS, STRIP_PIN, NEO_GRB + NEO_KHZ800);
int failedGroups = 0;

void send(const char *text) { teamSend(text, static_cast<int>(strlen(text))); }

void report(const char *group, bool ok) {
  char text[kTeamMessageMax + 1];
  snprintf(text, sizeof text, "%s %s", ok ? "ok" : "bad", group);
  send(text);
  Serial.printf("prova_dispositivi: %s %s\n", group, ok ? "ok" : "SBAGLIATO");
  if (!ok) failedGroups++;
}

bool answers(uint8_t address) {
  Wire.beginTransmission(address);
  return Wire.endTransmission() == 0;
}

// The 16 bits from `reg`, high byte first; -1 if the chip does not answer.
int32_t read16(uint8_t address, uint8_t reg) {
  Wire.beginTransmission(address);
  Wire.write(reg);
  if (Wire.endTransmission(false) != 0) return -1;
  if (Wire.requestFrom(address, static_cast<uint8_t>(2)) != 2) return -1;
  const int high = Wire.read();
  return high << 8 | Wire.read();
}

float bearing() { return read16(CMPS12, 0x02) / 10.0f; }
float around(float deg) { return remainderf(deg, 360); }

void checkCompass() {
  const float before = bearing(), gyroBefore = headingDeg();
  char text[32];
  snprintf(text, sizeof text, "bearing %d", static_cast<int>(lroundf(before * 10)));
  send(text);
  for (int m = 0; m < motorCount(); m++) setMotor(m, TURN_DUTY);
  delay(TURN_MS / 2);
  const int32_t amps = read16(INA219, 0x01);  // 10 uV on 0.1 ohm: 0.1 mA
  delay(TURN_MS / 2);
  for (int m = 0; m < motorCount(); m++) setMotor(m, 0);
  delay(500);
  // The bearing grows clockwise, headingDeg() the other way.
  const float turned = around(bearing() - before), gyro = around(headingDeg() - gyroBefore);
  Serial.printf("  bussola %.1f, giroscopio %.1f, corrente %.2f A\n", turned, gyro, amps / 10000.0f);
  report("compass", before >= 0 && fabsf(gyro) >= MIN_TURN_DEG && fabsf(around(turned + gyro)) <= SAME_DEG);
  report("current", amps > 1000);
}

void checkDisplay() {
  const uint8_t setup[] = {0x00, 0xAE, 0x8D, 0x14, 0x20, 0x00, 0xAF};
  Wire.beginTransmission(OLED);
  Wire.write(setup, sizeof setup);
  bool ok = Wire.endTransmission() == 0;
  for (int column = 0; column < 128; column += 16) {
    Wire.beginTransmission(OLED);
    Wire.write(0x40);
    for (int k = 0; k < 16; k++) Wire.write(0xFF);
    ok = Wire.endTransmission() == 0 && ok;
  }
  report("display", ok);
}

void setup() {
  Serial.begin(115200);
  pinMode(SWITCH_PIN, INPUT_PULLUP);
  pinMode(PUSH_PIN, INPUT_PULLUP);
  Wire.begin();
  Wire.setClock(400000);
  strip.begin();
  delay(100);

  report("bus", answers(CMPS12) && answers(INA219) && answers(OLED) && !answers(NOBODY));
  const float volt = (read16(INA219, 0x02) >> 3) * 0.004f;
  Serial.printf("  batteria %.3f V, HAL %.3f V\n", volt, batteryVolts());
  report("battery", fabsf(volt - batteryVolts()) <= SAME_VOLT);
  // The switch is closed to ground (on), nobody presses the button.
  report("switches", digitalRead(SWITCH_PIN) == LOW && digitalRead(PUSH_PIN) == HIGH);
  const int pot = analogRead(POT_PIN);
  report("pot", abs(pot - POT_READING) <= POT_TOLERANCE);
  checkDisplay();
  const uint32_t t0 = micros();
  for (int k = 0; k < STRIP_LEDS; k++) strip.setPixelColor(k, strip.Color(0, 40, 0));
  strip.show();
  const uint32_t took = micros() - t0;
  report("strip", took >= 30u * STRIP_LEDS && took < 30u * STRIP_LEDS + 400);
  checkCompass();
  char text[16];
  snprintf(text, sizeof text, "done %d", failedGroups);
  send(text);
}

void loop() { delay(100); }
