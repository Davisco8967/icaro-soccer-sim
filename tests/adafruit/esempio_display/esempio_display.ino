// esempio_display: the SSD1306 and the INA219 of worlds/test_devices.wbt with the Adafruit
// libraries, unchanged, as a team uses them on the real robot (docs/ROADMAP.md fase 39). The CI
// copies this sketch into sketches/ and the libraries into librerie/, then runs the world with
// ICARO_ADAFRUIT=1. Only a test uses icaro_hal.h next to the libraries.
//
// On the team radio for controllers/test_devices: "ok adafruit" or "bad adafruit", then
// "done <groups that failed>".
#include <Adafruit_GFX.h>
#include <Adafruit_INA219.h>
#include <Adafruit_SSD1306.h>
#include <Wire.h>
#include <icaro_hal.h>

Adafruit_SSD1306 display(128, 64, &Wire, -1);
Adafruit_INA219 ina;

const float SAME_VOLT = 0.1f;

void send(const char *text) { teamSend(text, static_cast<int>(strlen(text))); }

bool expect(bool ok, const char *what) {
  if (!ok) Serial.printf("  %s\n", what);
  return ok;
}

void setup() {
  Serial.begin(115200);
  bool ok = expect(ina.begin(), "INA219: begin()");
  const float volt = ina.getBusVoltage_V();
  Serial.printf("  batteria %.3f V, HAL %.3f V\n", volt, batteryVolts());
  ok = expect(fabsf(volt - batteryVolts()) <= SAME_VOLT, "INA219: voltage") && ok;
  ok = expect(display.begin(SSD1306_SWITCHCAPVCC, 0x3C), "SSD1306: begin()") && ok;
  display.clearDisplay();
  display.setTextSize(2);
  display.setTextColor(SSD1306_WHITE);
  display.setCursor(0, 0);
  display.print("ICARO");
  const uint32_t t0 = millis();
  display.display();  // 1 KB at 400 kHz: about 25 ms on the bus
  const uint32_t took = millis() - t0;
  Serial.printf("  display() %u ms\n", static_cast<unsigned>(took));
  ok = expect(took >= 20 && took <= 40, "SSD1306: bus time of display()") && ok;
  send(ok ? "ok adafruit" : "bad adafruit");
  Serial.printf("esempio_display: adafruit %s\n", ok ? "ok" : "SBAGLIATO");
  send(ok ? "done 0" : "done 1");
}

void loop() { delay(100); }
