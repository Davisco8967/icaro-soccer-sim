// The empty sketch of controllers/teensy_vuoto/Makefile: setup() does nothing and loop() only
// waits, so that four idle robots of the test field cost no CPU (an empty loop() runs some
// ten thousand times per step).
#include "Arduino.h"

void setup() {}

void loop() { delay(100); }
