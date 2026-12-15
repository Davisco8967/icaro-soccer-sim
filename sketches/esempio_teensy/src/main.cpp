// esempio_teensy: example striker written for a Teensy 4.1 with direct pins, like the code
// of the real robot (docs/ROADMAP.md fase 12, docs/TEENSY_VIRTUALE.md). No icaro_hal.h:
// sensors and motors are read and driven through the pins of the default wiring of
// protos/IcaroRobot.proto (field `wiring`). The same file builds in PlatformIO for a
// Teensy 4.1 (env:teensy41) and in the simulator (controllers/esempio_teensy, board from
// platformio.ini).
// Besides Arduino it uses only icaro_common.h (omni kinematics, ball direction, line escape).
//
// Inputs, none of them waits:
// - IR ring: 16 TSSP on pin interrupts, pulse width from the falling to the rising edge;
// - line: 16 sensors behind a CD74HC4067 multiplexer (S0-S3, signal on A0);
// - ultrasonics: 4 HC-SR04 with trigger and echo on one pin, fired together every 30 ms,
//   echoes timed on pin interrupts;
// - heading: from the wheel encoders (odometry; the IMU on I2C comes with phase 13). It is
//   0 at every start of the referee: at a kick-off the robots face the opponent goal;
// - start and stop: the referee's signal on the button pin (Communication Module, LOW =
//   play). A press shorter than SWITCH_MS is a start button instead: the robot plays on.
//
// Strategy: the one of esempio_attaccante, with the same tuning, without the team radio:
// position from the ultrasonics, face the opponent goal, circle round the ball to get
// behind it and push it; never touch a wall nor be completely inside a penalty area (2026
// rules), the line sensors as safety net; kick with the ball in the mouth, facing the goal.
#include <Arduino.h>
#include <icaro_common.h>

// ---- Pins: default wiring of protos/IcaroRobot.proto ------------------------------------
const int N_IR = 16, N_LINE = 16, N_SONAR = 4, N_WHEELS = 4;
const uint8_t IR_PIN[N_IR] = {24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39};
const uint8_t MUX_SELECT[4] = {20, 21, 22, 23};
const uint8_t MUX_SIG = A0;
const uint8_t MOTOR_PWM[N_WHEELS] = {2, 3, 4, 5};
const uint8_t MOTOR_DIR[N_WHEELS] = {6, 7, 8, 9};  // HIGH = forward
const uint8_t ENCODER_A[N_WHEELS] = {45, 47, 49, 51};
const uint8_t ENCODER_B[N_WHEELS] = {46, 48, 50, 52};
const uint8_t SONAR_PIN[N_SONAR] = {10, 11, 40, 41};  // front, left, back, right
const uint8_t KICKER = 17;                           // HIGH = kick
const uint8_t DRIBBLER = 12;                         // PWM
const uint8_t BALL = A2;                             // HIGH = ball in the mouth
const uint8_t BUTTON = 44;                           // LOW = play
const uint8_t LED_BALL = 13, LED_PLAY = 42;

// ---- Robot: where the sensors and wheels are (the IcaroRobot defaults) -------------------
const float SENSOR_STEP_DEG = 22.5f;  // IR and line sensor i at i * 22.5 deg CCW from forward
const float MOTOR_ANGLE[N_WHEELS] = {45, 135, 225, 315};
const float WHEEL_RADIUS = 0.025f;    // m
const float WHEEL_DISTANCE = 0.085f;  // m, centre to wheel
const float COUNTS_PER_TURN = 460;    // encoder counts per wheel turn
// Turn of the robot per encoder count, summed over all wheels (all forward = turn left).
const float DEG_PER_COUNT = 360.0f / COUNTS_PER_TURN * WHEEL_RADIUS / (N_WHEELS * WHEEL_DISTANCE);
const int PWM_FULL = 256;             // analogWrite at 8 bits on the Teensy: 256 = always on

// ---- Timing -------------------------------------------------------------------------------
const uint32_t LOOP_US = 4000;          // control loop at 250 Hz
const uint32_t SONAR_PERIOD_US = 30000; // longest echo: 4 m = 23.3 ms
const float SONAR_US_PER_CM = 58.3f;    // echo length per cm (sound there and back)
const uint32_t IR_STALE_US = 2500;      // no pulse for 3 periods of the ball (833 us): not seen
const uint32_t KICK_PULSE_MS = 10;      // HIGH on the kicker pin
const uint32_t KICK_RECHARGE_MS = 2000; // capacitor
const uint32_t SWITCH_MS = 500;         // LOW for longer: the referee's switch, not a button

// ---- Tuning (esempio_attaccante) ------------------------------------------------------------
const uint16_t LINE_WHITE = 512;     // analogRead above this = white line
const float CHASE_DUTY = 0.5f;       // going to the ball
const float ORBIT_DUTY = 0.4f;       // circling round the ball
const float PUSH_DUTY = 0.45f;       // pushing the ball
const float ESCAPE_DUTY = 0.6f;      // away from a line
const uint32_t ESCAPE_MS = 220;
const float TURN_GAIN = 0.012f;      // per degree of heading error
const float TURN_MAX = 0.35f;
const float FRONT_DEG = 12.0f;       // ball this close to straight ahead = in front
const float NEAR_PULSE = 300.0f;     // IR pulse (us) where circling starts to widen
const float CLOSE_PULSE = 470.0f;    // IR pulse (us) of a ball touching the front
const float KICK_MAX_X = -0.4f;      // m: kick only from beyond this line (own half too far)
const float KICK_AIM_DEG = 8.0f;     // largest heading error for a shot
const float DRIBBLE_CLOSENESS = 0.7f;
const float MAX_AIM_DEG = 35.0f;     // largest turn towards the goal (sonar echoes up to ~37)
// Field (rules 2026) and robot geometry.
const float HALF_LENGTH = 1.215f;    // m, centre to the inside of the short walls
const float HALF_WIDTH = 0.91f;      // m, centre to the inside of the long walls
const float GOAL_X = 1.10f;          // m, middle of the opponent goal
const float US_OFFSET = 0.11f;       // m, robot centre to the ultrasonic sensors
const float US_HALF_APERTURE = 0.26f;  // rad, half the sonar cone
const float US_NO_ECHO = 2.8f;       // m: a longer reading is no echo (field diagonal ~3 m)
const float ROBOT_RADIUS = 0.11f;    // m
const float WALL_MARGIN = 0.05f;     // m kept between the robot and the walls
const float AREA_FRONT = 0.825f;     // m, front of the penalty areas (line included)
const float AREA_HALF_W = 0.40f;     // m
const float AREA_MARGIN = 0.05f;     // m: never closer than this to being fully inside
const float BRAKING = 0.2f;          // m: motion towards a limit fades out over this
const float PUSH_BACK_GAIN = 10.0f;  // push back per metre past a limit
const float NEAR_WALL = 0.25f;       // m, centre to wall: the line sensors may act
const float KICKOFF_X = -0.45f;      // m: at a start the robot is in its own half
const uint32_t GUESS_FRESH_MS = 200; // the last position guess is still a good hint

const bool DEBUG = false;            // print the state every 100 ms on Serial

float irAngle[N_IR], lineAngle[N_LINE];

// ---- IR ring: pulse widths from the pin interrupts --------------------------------------
volatile uint32_t irFallUs[N_IR], irRiseUs[N_IR], irWidthUs[N_IR];

template <int S>
void onIr() {
  const uint32_t now = micros();
  if (digitalReadFast(IR_PIN[S]) == LOW) {
    irFallUs[S] = now;
  } else {
    irWidthUs[S] = now - irFallUs[S];
    irRiseUs[S] = now;
  }
}

void (*const IR_ISR[N_IR])() = {onIr<0>, onIr<1>, onIr<2>,  onIr<3>,  onIr<4>,  onIr<5>,  onIr<6>,  onIr<7>,
                                onIr<8>, onIr<9>, onIr<10>, onIr<11>, onIr<12>, onIr<13>, onIr<14>, onIr<15>};

icaro::BallReading readBall() {
  uint16_t pulse[N_IR];
  noInterrupts();
  const uint32_t now = micros();
  for (int i = 0; i < N_IR; i++) pulse[i] = now - irRiseUs[i] < IR_STALE_US ? min(irWidthUs[i], 833u) : 0;
  interrupts();
  return icaro::ballFromPulses(pulse, irAngle, N_IR);
}

// ---- Line sensors behind the multiplexer --------------------------------------------------
void readLine(uint16_t *line) {
  for (int c = 0; c < N_LINE; c++) {
    for (int k = 0; k < 4; k++) digitalWriteFast(MUX_SELECT[k], (c >> k) & 1);
    line[c] = analogRead(MUX_SIG);
  }
}

// ---- Ultrasonics: fired together, echoes timed on the interrupts ------------------------------
volatile uint32_t echoStartUs[N_SONAR];
volatile float sonarCm[N_SONAR] = {999, 999, 999, 999};  // no reading yet: no wall

template <int S>
void onEcho() {
  const uint32_t now = micros();
  if (digitalReadFast(SONAR_PIN[S]) == HIGH) {
    echoStartUs[S] = now;
  } else if (echoStartUs[S] != 0) {
    sonarCm[S] = (now - echoStartUs[S]) / SONAR_US_PER_CM;
    echoStartUs[S] = 0;
  }
}

void (*const ECHO_ISR[N_SONAR])() = {onEcho<0>, onEcho<1>, onEcho<2>, onEcho<3>};

void fireSonars() {
  static uint32_t firedAt = 0;
  static bool fired = false;
  if (fired && micros() - firedAt < SONAR_PERIOD_US) return;
  for (int s = 0; s < N_SONAR; s++) {
    detachInterrupt(digitalPinToInterrupt(SONAR_PIN[s]));
    pinMode(SONAR_PIN[s], OUTPUT);
    digitalWriteFast(SONAR_PIN[s], HIGH);
  }
  delayMicroseconds(10);
  for (int s = 0; s < N_SONAR; s++) {
    digitalWriteFast(SONAR_PIN[s], LOW);  // end of the trigger: the burst goes out
    pinMode(SONAR_PIN[s], INPUT);
    echoStartUs[s] = 0;
    attachInterrupt(digitalPinToInterrupt(SONAR_PIN[s]), ECHO_ISR[s], CHANGE);
  }
  firedAt = micros();
  fired = true;
}

float readSonar(int s) {
  noInterrupts();
  const float cm = sonarCm[s];
  interrupts();
  return cm;
}

// ---- Encoders and heading -------------------------------------------------------------------
// Quadrature decoding: previous AB and new AB give the step (A leads B going forward).
const int8_t QUADRATURE[16] = {0, -1, 1, 0, 1, 0, 0, -1, -1, 0, 0, 1, 0, 1, -1, 0};
volatile int32_t encoderCounts[N_WHEELS];
volatile uint8_t encoderPhase[N_WHEELS];

uint8_t readPhase(int w) {
  return static_cast<uint8_t>(digitalReadFast(ENCODER_A[w]) << 1 | digitalReadFast(ENCODER_B[w]));
}

template <int W>
void onEncoder() {
  const uint8_t now = readPhase(W);
  encoderCounts[W] = encoderCounts[W] + QUADRATURE[encoderPhase[W] << 2 | now];
  encoderPhase[W] = now;
}

void (*const ENCODER_ISR[N_WHEELS])() = {onEncoder<0>, onEncoder<1>, onEncoder<2>, onEncoder<3>};

float headingDeg = 0;  // CCW from the direction at the last start
int32_t countSum = 0;  // sum of the counts of all wheels at the last update

int32_t sumOfCounts() {
  noInterrupts();
  int32_t sum = 0;
  for (int w = 0; w < N_WHEELS; w++) sum += encoderCounts[w];
  interrupts();
  return sum;
}

// A turn of the robot turns every wheel the same way; a translation cancels out in the sum.
void updateHeading() {
  const int32_t sum = sumOfCounts();
  headingDeg = icaro::wrap180(headingDeg + (sum - countSum) * DEG_PER_COUNT);
  countSum = sum;
}

void resetHeading() {
  headingDeg = 0;
  countSum = sumOfCounts();
}

// ---- Actuators ------------------------------------------------------------------------------
void setWheel(int i, float duty) {
  duty = constrain(duty, -1.0f, 1.0f);
  digitalWriteFast(MOTOR_DIR[i], duty >= 0 ? HIGH : LOW);
  analogWrite(MOTOR_PWM[i], static_cast<int>(fabsf(duty) * PWM_FULL + 0.5f));
}

void drive(float directionDeg, float duty, float turn) {
  float d[N_WHEELS];
  const float a = directionDeg * icaro::kDegToRad;
  icaro::omniMix(MOTOR_ANGLE, N_WHEELS, cosf(a), sinf(a), turn, duty, d);
  // omniMix scales the largest duty to `duty`; the turn rides on top of it.
  for (int i = 0; i < N_WHEELS; i++) setWheel(i, d[i]);
}

void setDribbler(bool on) { analogWrite(DRIBBLER, on ? PWM_FULL : 0); }

uint32_t kickedAt = 0;
bool kicking = false, kickedOnce = false;

bool kickerReady() { return !kickedOnce || millis() - kickedAt >= KICK_RECHARGE_MS; }

void kick() {
  digitalWriteFast(KICKER, HIGH);  // the rising edge fires the solenoid
  kickedAt = millis();
  kicking = kickedOnce = true;
}

void serviceKicker() {
  if (kicking && millis() - kickedAt >= KICK_PULSE_MS) {
    digitalWriteFast(KICKER, LOW);
    kicking = false;
  }
}

void stopAll() {
  for (int i = 0; i < N_WHEELS; i++) setWheel(i, 0);
  setDribbler(false);
}

// ---- Position from the ultrasonics (esempio_attaccante) ----------------------------------------
// One coordinate on the field: the best guess, and the interval the true value is surely
// in. Goals and other robots only make a sonar reading shorter, so each of the two opposite
// sensors bounds the position on its own side: the truth lies between their two estimates.
// The safety limits use the interval (the worst end for each wall and area), the rest of
// the strategy uses the guess.
struct Axis {
  float est, lo, hi;
};

// Last position guess (the robot moves less than 1 cm per loop): when the two sensors of
// a pair disagree, the new guess is the one nearer to it.
float lastGuessX = KICKOFF_X, lastGuessY = 0;
uint32_t lastGuessAt = 0;

// One coordinate from the two opposite sensors (cm). A sonar answers with the ray of its
// cone that meets the wall most squarely, so with the robot turned by `heading` the
// echo comes from about (|heading| - half aperture) off the perpendicular. If the two
// disagree, the guess is the one nearer to `previous` (or, without it, to a wall).
bool axisFromPair(float plusCm, float minusCm, float half, float heading, const float *previous, Axis *out) {
  const float h = fabsf(heading) * icaro::kDegToRad;
  const float echo = cosf(max(0.0f, h - US_HALF_APERTURE)), body = US_OFFSET * cosf(h);
  const float dp = plusCm / 100.0f, dm = minusCm / 100.0f;
  // No echo (maximum range) or farther than the field allows: not a wall.
  const bool okPlus = dp < US_NO_ECHO, okMinus = dm < US_NO_ECHO;
  const float fromPlus = half - dp * echo - body, fromMinus = -half + dm * echo + body;
  if (okPlus && okMinus) {
    if (fabsf(fromPlus - fromMinus) < 0.08f)
      out->est = (fromPlus + fromMinus) / 2;
    else if (previous)
      out->est = fabsf(fromPlus - *previous) < fabsf(fromMinus - *previous) ? fromPlus : fromMinus;
    else
      out->est = fabsf(fromPlus) > fabsf(fromMinus) ? fromPlus : fromMinus;
    out->lo = min(fromPlus, fromMinus);
    out->hi = max(fromPlus, fromMinus);
  } else if (okPlus || okMinus) {
    out->est = out->lo = out->hi = okPlus ? fromPlus : fromMinus;
  } else {
    return false;
  }
  out->est = constrain(out->est, -half, half);
  out->lo = constrain(out->lo, -half, half);
  out->hi = constrain(out->hi, -half, half);
  return true;
}

// Position on the field (m, +X towards the opponent goal).
bool estimatePosition(float heading, Axis *x, Axis *y) {
  if (fabsf(heading) > MAX_AIM_DEG + 3) return false;  // echoes would miss the walls
  const bool fresh = millis() - lastGuessAt < GUESS_FRESH_MS;
  if (!axisFromPair(readSonar(0), readSonar(2), HALF_LENGTH, heading, fresh ? &lastGuessX : nullptr, x) ||
      !axisFromPair(readSonar(1), readSonar(3), HALF_WIDTH, heading, fresh ? &lastGuessY : nullptr, y))
    return false;
  lastGuessX = x->est;
  lastGuessY = y->est;
  lastGuessAt = millis();
  return true;
}

// Keeps the motion (field frame, fx fy) inside the safe limits: walls, and the
// middle of the penalty areas where the robot would be completely inside. Close to
// a limit the part of the motion towards it fades out; past it the robot is pushed
// back. The robot may be anywhere in its position interval: the fading uses the end
// of the interval nearest to the limit, the push back only the guess.
void limitAxis(float worst, float guess, float limit, bool push, float *v) {
  // `limit` > 0: stay below it; motion towards +.
  if (*v > 0) *v *= constrain((limit - worst) / BRAKING, 0.0f, 1.0f);
  if (push && guess > limit) *v += (limit - guess) * PUSH_BACK_GAIN;
}

void limitMotion(const Axis &ax, const Axis &ay, float *fx, float *fy) {
  const float safeX = HALF_LENGTH - ROBOT_RADIUS - WALL_MARGIN, safeY = HALF_WIDTH - ROBOT_RADIUS - WALL_MARGIN;
  // Penalty areas: never completely inside, so the centre stays short of front + radius,
  // or beside the area.
  const float stop = AREA_FRONT + ROBOT_RADIUS - AREA_MARGIN, side = AREA_HALF_W - ROBOT_RADIUS + AREA_MARGIN;
  for (int s = -1; s <= 1; s += 2) {
    // Mirror so that the limit is on the + side (s = -1: our own end).
    const float worstX = s > 0 ? ax.hi : -ax.lo, worstY = s > 0 ? ay.hi : -ay.lo, guessX = s * ax.est;
    float vx = s * *fx, vy = s * *fy;
    limitAxis(worstX, guessX, safeX, true, &vx);
    limitAxis(worstY, s * ay.est, safeY, true, &vy);
    if (ay.lo < side && ay.hi > -side) limitAxis(worstX, guessX, stop, fabsf(ay.est) < side, &vx);
    *fx = s * vx;
    *fy = s * vy;
    // Beside the area, deeper than its stop: do not slide in sideways (worst end of y: the
    // one nearest the middle).
    if (worstX > stop) {
      const bool deep = guessX > stop;
      if (ay.est > 0) {
        float v = -*fy;  // towards the middle = +
        limitAxis(-ay.lo, -ay.est, -side, deep, &v);
        *fy = -v;
      } else {
        float v = *fy;
        limitAxis(ay.hi, ay.est, -side, deep, &v);
        *fy = v;
      }
    }
  }
}

// Where the line sensors can only be on the boundary line (not on an area line).
bool nearWall(float x, float y) {
  return (HALF_LENGTH - fabsf(x) < NEAR_WALL && fabsf(y) > AREA_HALF_W) || HALF_WIDTH - fabsf(y) < NEAR_WALL;
}

// Robot frame (vx, vy) -> field frame, limits, and back; returns the speed left (1 = all).
float limitInRobotFrame(const Axis &ax, const Axis &ay, float heading, float *vx, float *vy) {
  const float h = heading * icaro::kDegToRad, c = cosf(h), sn = sinf(h);
  float fx = c * *vx - sn * *vy, fy = sn * *vx + c * *vy;
  limitMotion(ax, ay, &fx, &fy);
  *vx = c * fx + sn * fy;
  *vy = -sn * fx + c * fy;
  return sqrtf(*vx * *vx + *vy * *vy);
}

// ---- Ball ------------------------------------------------------------------------------------
float closenessOf(const icaro::BallReading &ball) {
  return constrain((ball.pulseUs - NEAR_PULSE) / (CLOSE_PULSE - NEAR_PULSE), 0.0f, 1.0f);
}

// Direction to move (robot frame, deg) for the ball, and the duty.
bool chaseBall(const icaro::BallReading &ball, float *dirDeg, float *duty) {
  if (!ball.seen) return false;
  const float closeness = closenessOf(ball);
  if (fabsf(ball.angleDeg) <= FRONT_DEG) {
    // In front, so in line with the goal: push it.
    *dirDeg = ball.angleDeg;
    *duty = closeness > 0.9f ? PUSH_DUTY : CHASE_DUTY;
    return true;
  }
  // Beside or behind: aim past the ball so that the robot ends up behind it.
  const float side = ball.angleDeg >= 0 ? 1.0f : -1.0f;
  *dirDeg = ball.angleDeg + side * min(fabsf(ball.angleDeg), 90.0f) * (0.3f + 0.9f * closeness);
  *duty = closeness > 0.5f ? ORBIT_DUTY : CHASE_DUTY;
  return true;
}

// ---- Start and stop --------------------------------------------------------------------------
bool playing = false;
bool buttonDown = false;
bool startButton = false;  // a short press was seen: a start button, not the referee's switch
uint32_t downAt = 0;

void readStart() {
  const bool down = digitalRead(BUTTON) == LOW;
  if (down && !buttonDown) {
    // Start (kick-off): the robot is in its own half, facing the opponent goal.
    playing = true;
    downAt = millis();
    resetHeading();
    lastGuessX = KICKOFF_X;
    lastGuessY = 0;
    lastGuessAt = millis();
  }
  if (!down && buttonDown) {
    if (millis() - downAt < SWITCH_MS)
      startButton = true;
    else if (!startButton)
      playing = false;  // the referee stops the game
  }
  buttonDown = down;
}

// Runs loop() every LOOP_US; waiting in delayMicroseconds lets the interrupts run.
void waitNextLoop() {
  static uint32_t next = 0;
  const int32_t wait = static_cast<int32_t>(next - micros());
  if (wait > 0) delayMicroseconds(wait);
  next = (wait < -static_cast<int32_t>(LOOP_US) ? micros() : next) + LOOP_US;
}

void setup() {
  Serial.begin(115200);
  for (int i = 0; i < N_IR; i++) irAngle[i] = i * SENSOR_STEP_DEG;
  for (int i = 0; i < N_LINE; i++) lineAngle[i] = i * SENSOR_STEP_DEG;
  for (int i = 0; i < N_WHEELS; i++) {
    pinMode(MOTOR_DIR[i], OUTPUT);
    pinMode(MOTOR_PWM[i], OUTPUT);
    pinMode(ENCODER_A[i], INPUT);
    pinMode(ENCODER_B[i], INPUT);
    encoderPhase[i] = readPhase(i);
    attachInterrupt(digitalPinToInterrupt(ENCODER_A[i]), ENCODER_ISR[i], CHANGE);
    attachInterrupt(digitalPinToInterrupt(ENCODER_B[i]), ENCODER_ISR[i], CHANGE);
  }
  for (int i = 0; i < N_IR; i++) {
    pinMode(IR_PIN[i], INPUT);
    attachInterrupt(digitalPinToInterrupt(IR_PIN[i]), IR_ISR[i], CHANGE);
  }
  for (int k = 0; k < 4; k++) pinMode(MUX_SELECT[k], OUTPUT);
  const uint8_t outputs[] = {KICKER, DRIBBLER, LED_BALL, LED_PLAY};
  for (uint8_t p : outputs) {
    pinMode(p, OUTPUT);
    digitalWrite(p, LOW);
  }
  pinMode(BALL, INPUT);
  pinMode(BUTTON, INPUT_PULLUP);
  stopAll();
  Serial.println("esempio_teensy: ready");
}

float aimDeg = 0;  // heading that faces the opponent goal
uint32_t escapeUntil = 0;
float escapeDeg = 0;

void loop() {
  waitNextLoop();
  fireSonars();
  serviceKicker();
  updateHeading();
  readStart();
  const bool ballInMouth = digitalRead(BALL) == HIGH;
  digitalWriteFast(LED_BALL, ballInMouth);
  digitalWriteFast(LED_PLAY, playing);
  if (!playing) {
    stopAll();
    return;
  }
  const float heading = headingDeg;
  Axis ax = {0, 0, 0}, ay = {0, 0, 0};
  const bool located = estimatePosition(heading, &ax, &ay);
  const float x = ax.est, y = ay.est;
  if (located) {
    // Face the goal; next to a long wall there is no room to get round the ball, so
    // aim more along the field and push the ball along the wall instead.
    const float wallRoom = constrain((HALF_WIDTH - fabsf(y) - ROBOT_RADIUS) / 0.25f, 0.0f, 1.0f);
    aimDeg = constrain(atan2f(-y, GOAL_X - x) / icaro::kDegToRad, -MAX_AIM_DEG, MAX_AIM_DEG) * wallRoom;
  }
  const float turn = constrain(-icaro::wrap180(heading - aimDeg) * TURN_GAIN, -TURN_MAX, TURN_MAX);
  static uint32_t lastPrint = 0;
  if (DEBUG && millis() - lastPrint >= 100) {
    lastPrint = millis();
    Serial.printf("t=%lu located=%d x=%.2f y=%.2f heading=%.0f aim=%.0f\n", millis(), located, x, y, heading, aimDeg);
  }

  // Safety net: the white line near a wall, or anywhere when the position is unknown.
  uint16_t line[N_LINE];
  readLine(line);
  float away;
  if ((!located || nearWall(x, y)) && icaro::lineEscape(line, lineAngle, N_LINE, LINE_WHITE, &away)) {
    escapeDeg = away;
    escapeUntil = millis() + ESCAPE_MS;
  }
  if (static_cast<int32_t>(escapeUntil - millis()) > 0) {
    // The escape obeys the limits too: the line just crossed may be the front line of a
    // penalty area, and "away from it" may be into the area.
    float ex = cosf(escapeDeg * icaro::kDegToRad), ey = sinf(escapeDeg * icaro::kDegToRad), escapeDuty = ESCAPE_DUTY;
    if (located) escapeDuty *= min(limitInRobotFrame(ax, ay, heading, &ex, &ey), 1.0f);
    if (escapeDuty < 0.05f)
      drive(0, 0, turn);
    else
      drive(atan2f(ey, ex) / icaro::kDegToRad, escapeDuty, turn);
    return;
  }

  const icaro::BallReading seen = readBall();
  const bool inFront = seen.seen && fabsf(seen.angleDeg) <= FRONT_DEG;
  setDribbler(inFront && closenessOf(seen) > DRIBBLE_CLOSENESS);
  if (ballInMouth && located && x > KICK_MAX_X && fabsf(icaro::wrap180(heading - aimDeg)) < KICK_AIM_DEG &&
      kickerReady()) {
    kick();
    if (DEBUG) Serial.printf("t=%lu kick from x=%.2f y=%.2f\n", millis(), x, y);
  }

  float dirDeg = 0, duty = 0;
  const bool ball = chaseBall(seen, &dirDeg, &duty);
  float vx = ball ? cosf(dirDeg * icaro::kDegToRad) : 0, vy = ball ? sinf(dirDeg * icaro::kDegToRad) : 0;
  if (located) {
    const float speed = limitInRobotFrame(ax, ay, heading, &vx, &vy);
    duty *= min(speed, 1.0f);  // a faded motion is a slower one
    if (speed > 1.0f) duty = max(duty, ORBIT_DUTY);
  }
  if (fabsf(vx) < 1e-3f && fabsf(vy) < 1e-3f) {
    drive(0, 0, turn);  // nothing to do: keep the heading
    return;
  }
  drive(atan2f(vy, vx) / icaro::kDegToRad, duty, turn);
}
