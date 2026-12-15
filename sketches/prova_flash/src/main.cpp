// prova_flash: the sketch of worlds/test_flash.wbt (ROADMAP fase 14), loaded on a robot of the
// field as a Teensy is from the editor. It uses the USB port as a team's sketch would: it
// waits for a Serial Monitor (while (!Serial)), says hello, then obeys one-letter commands
// typed in the monitor:
//   g  turn in place (the four wheels forward)   s  stop   e<text>  echo the text
// Every answer is one line. Before a monitor opens the port the robot does nothing.
#include <Arduino.h>

const uint8_t MOTOR_PWM[4] = {2, 3, 4, 5};  // default wiring (IcaroRobot field `wiring`)
const uint8_t MOTOR_DIR[4] = {6, 7, 8, 9};  // HIGH = forward
const int TURN_PWM = 77;                     // analogWrite at 8 bits: 77/256 = 30 %

void wheels(int pwm) {
  for (int i = 0; i < 4; i++) {
    digitalWrite(MOTOR_DIR[i], HIGH);
    analogWrite(MOTOR_PWM[i], pwm);
  }
}

void setup() {
  for (int i = 0; i < 4; i++) {
    pinMode(MOTOR_DIR[i], OUTPUT);
    pinMode(MOTOR_PWM[i], OUTPUT);
  }
  wheels(0);
  Serial.begin(115200);
  while (!Serial) {
  }
  Serial.printf("prova_flash: pronto a %lu ms\n", millis());
}

void loop() {
  if (!Serial.available()) return;
  const int c = Serial.read();
  if (c == 'g') {
    wheels(TURN_PWM);
    Serial.println("gira");
  } else if (c == 's') {
    wheels(0);
    Serial.println("fermo");
  } else if (c == 'e') {
    const String text = Serial.readStringUntil('\n');
    Serial.print("eco ");
    Serial.println(text);
  }
}
