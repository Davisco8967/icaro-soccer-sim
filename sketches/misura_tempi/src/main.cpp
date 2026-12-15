// misura_tempi: how long the calls to the Teensy core take, measured on the real Teensy 4.x
// for the virtual Teensy (libraries/arduino_sim/boards.h, the imxrt1062::*Ns knobs;
// docs/TARATURA.md "Tempi del Teensy"). Only Arduino and Teensy functions: it runs as it is
// on the robot and in the simulator, where it measures the table of boards.h itself
// (tests/unit/test_misura_tempi.cpp checks that).
//
// Every call is repeated REPEAT times between two readings of the CPU cycle counter; the
// cost of the empty loop is taken away. It prints "TIME <knob> <ns>" for every call, then
// the lines to copy into boards.h. Robot lifted: it drives only the LED (pin 13) and reads A0.
#include <Arduino.h>
#include <IntervalTimer.h>

#if !defined(ARM_DWT_CYCCNT)
#error "misura_tempi needs the cycle counter of a Teensy 4.x (board: Teensy 4.1 or 4.0)"
#endif

const int REPEAT = 2000;
const int SERIAL_REPEAT = 64;           // bytes written to measure Serial (a line of spaces)
const uint8_t LED = 13;                 // a pin with PWM on the Teensy 4.x, and only a LED on it
const uint32_t SPIN_US = 100000;        // interrupt cost: 100 ms of micros() with and without
const uint32_t TIMER_PERIOD_US = 10;    // an IntervalTimer every 10 us

volatile uint8_t pinVar = LED;  // a pin known only at run time (digitalRead, digitalWrite)
volatile uint32_t sink = 0;     // keeps every result alive
volatile uint32_t ticks = 0;

struct Result {
  const char *knob;  // the name in boards.h (namespace imxrt1062)
  double ns;
};
const int MAX_RESULTS = 16;
Result results[MAX_RESULTS];
int resultCount = 0;

double nsPerCycle() { return 1e9 / F_CPU_ACTUAL; }

// Nanoseconds per call of f(), the empty loop already taken away.
template <typename F>
double measure(F f, int repeat) {
  uint32_t start = ARM_DWT_CYCCNT;
  for (int i = 0; i < repeat; i++) sink = sink + 1;
  const uint32_t empty = ARM_DWT_CYCCNT - start;
  start = ARM_DWT_CYCCNT;
  for (int i = 0; i < repeat; i++) {
    f();
    sink = sink + 1;
  }
  const uint32_t cycles = ARM_DWT_CYCCNT - start;
  const double ns = (static_cast<double>(cycles) - static_cast<double>(empty)) * nsPerCycle() / repeat;
  return ns > 0 ? ns : 0;
}

void record(const char *knob, double ns) {
  if (resultCount < MAX_RESULTS) results[resultCount++] = {knob, ns};
}

void onTick() { ticks = ticks + 1; }

// Loops of micros() in `us` microseconds.
uint32_t spin(uint32_t us) {
  uint32_t n = 0;
  const uint32_t t0 = micros();
  while (micros() - t0 < us) n++;
  return n;
}

// Entering and leaving an interrupt: the loops of micros() an IntervalTimer takes away.
double interruptNs() {
  const uint32_t free = spin(SPIN_US);
  IntervalTimer timer;
  ticks = 0;
  timer.begin(onTick, TIMER_PERIOD_US);
  const uint32_t busy = spin(SPIN_US);
  timer.end();
  if (ticks == 0 || free == 0 || busy >= free) return 0;
  const double loopNs = SPIN_US * 1000.0 / free;
  return (free - busy) * loopNs / ticks;
}

void measureAll() {
  record("pinModeNs", measure([] { pinMode(LED, OUTPUT); }, REPEAT));
  record("digitalReadNs", measure([] { sink = sink + digitalRead(pinVar); }, REPEAT));
  record("digitalWriteNs", measure([] { digitalWrite(pinVar, LOW); }, REPEAT));
  record("fastPinNs", measure([] { digitalToggleFast(LED); }, REPEAT));
  record("analogReadNs", measure([] { sink = sink + analogRead(A0); }, REPEAT));
  record("analogWriteNs", measure([] { analogWrite(LED, 128); }, REPEAT));
  digitalWrite(LED, LOW);
  record("microsNs", measure([] { sink = sink + micros(); }, REPEAT));
  record("millisNs", measure([] { sink = sink + millis(); }, REPEAT));
  record("serialByteNs", measure([] { Serial.write(' '); }, SERIAL_REPEAT));
  Serial.println();
  record("yieldNs", measure([] { yield(); }, REPEAT));
  record("interruptNs", interruptNs());
}

void setup() {
  Serial.begin(115200);
  while (!Serial && millis() < 4000) {
  }
  pinMode(LED, OUTPUT);
#if defined(ARDUINO_TEENSY41)
  const char *board = "Teensy 4.1";
#elif defined(ARDUINO_TEENSY40)
  const char *board = "Teensy 4.0";
#else
  const char *board = "Teensy";
#endif
  Serial.printf("misura_tempi: %s a %lu MHz, %d chiamate per misura\n", board,
                static_cast<unsigned long>(F_CPU_ACTUAL / 1000000), REPEAT);
  measureAll();
  for (int i = 0; i < resultCount; i++)
    Serial.printf("TIME %s %lu\n", results[i].knob, static_cast<unsigned long>(results[i].ns + 0.5));
  Serial.println("Da copiare in libraries/arduino_sim/boards.h, namespace imxrt1062:");
  for (int i = 0; i < resultCount; i++)
    Serial.printf("constexpr uint32_t %s = %lu;\n", results[i].knob, static_cast<unsigned long>(results[i].ns + 0.5));
  Serial.println("misura_tempi: fine");
}

void loop() { delay(1000); }
