// esempio_portiere: example goalkeeper (docs/ROADMAP.md fase 16).
// The same file builds for the real robot (PlatformIO, with the robot's own icaro_hal
// implementation) and for the simulator (controllers/esempio_portiere). It only uses
// Arduino, icaro_hal.h and icaro_common.h; the goalkeeper itself is icaro::Goalie
// (libraries/icaro_common/goalie.h), shared with sketches/esempio_squadra.
//
// Strategy:
// - always face the opponent goal (heading 0 = direction at start), so that the four
//   ultrasonic sensors give the position on the field (icaro_common/field.h);
// - guard: on the front line of the own penalty area, partly inside it and never completely
//   (2026 rules), sliding along it to stand between the ball and the middle of the goal;
// - clear: only a ball close and in front makes it come out, straight at the ball, and kick
//   it away when it is in the mouth; back to the line when the ball is farther or behind;
// - the limits of field.h keep it off the walls and never completely inside an area; the
//   line sensors act only near the walls (the robot stands on the line of its area);
// - without a position (turned too far) it only turns back;
// - referee stop signal: everything stops.
#include <Arduino.h>
#include <icaro_common.h>
#include <icaro_hal.h>

// ---- Tuning ------------------------------------------------------------------
const uint16_t LINE_WHITE = 512;    // lineRead() above this = white line
const float GUARD_DUTY = 0.7f;      // moving along the guard line
const float CLEAR_DUTY = 0.6f;      // coming out at the ball
const float ESCAPE_DUTY = 0.6f;     // away from a line near a wall
const unsigned long ESCAPE_MS = 220;
const float TURN_GAIN = 0.012f;     // per degree of heading error
const float TURN_MAX = 0.35f;
const float KICK_POWER = 0.3f;      // legal power: passes the 2026 kicker test
const float KICK_AIM_DEG = 20.0f;   // largest heading error for a clearing kick
const float KICKOFF_X = -0.75f;     // m: where the referee puts the second robot of a team
// Guard line, its ends, when to come out: icaro::GoalieParams (libraries/icaro_common/goalie.h),
// in `goalie.p`. Field and margins: icaro::FieldGeometry (field.h), in `field.geometry`.

const bool DEBUG = false;          // print the state every 100 ms on Serial

const int MAX_SENSORS = 32;
float irAngles[MAX_SENSORS], lineAngles[MAX_SENSORS], motorAngles[MAX_SENSORS];
unsigned long escapeUntil = 0;
float escapeDeg = 0;
icaro::FieldPosition field;
icaro::Goalie goalie;

// Motion in the robot frame (deg), duty, and turn.
void drive(float directionDeg, float duty, float turn) {
  const int n = motorCount();
  float d[MAX_SENSORS];
  const float a = directionDeg * icaro::kDegToRad;
  icaro::omniMix(motorAngles, n, cosf(a), sinf(a), turn, duty, d);
  for (int i = 0; i < n; i++) setMotor(i, d[i]);
}

// Reading (cm) of the ultrasonic sensor facing `deg` (robot frame), -1 if there is none.
float sonarCm(float deg) {
  for (int i = 0; i < ultrasonicCount(); i++)
    if (fabsf(icaro::wrap180(ultrasonicAngleDeg(i) - deg)) < 1) return ultrasonicCm(i);
  return -1.0f;
}

icaro::BallReading readBall() {
  uint16_t ir[MAX_SENSORS];
  const int nIr = min(irCount(), MAX_SENSORS);
  for (int i = 0; i < nIr; i++) ir[i] = irPulseUs(i);
  return icaro::ballFromPulses(ir, irAngles, nIr);
}

void stopAll() {
  for (int i = 0; i < motorCount(); i++) setMotor(i, 0);
  setDribbler(0);
}

void setup() {
  halBegin();
  Serial.begin(115200);
  for (int i = 0; i < irCount() && i < MAX_SENSORS; i++) irAngles[i] = irAngleDeg(i);
  for (int i = 0; i < lineCount() && i < MAX_SENSORS; i++) lineAngles[i] = lineAngleDeg(i);
  for (int i = 0; i < motorCount() && i < MAX_SENSORS; i++) motorAngles[i] = motorAngleDeg(i);
  resetHeading();
  field.hint(KICKOFF_X, 0, 0);
  Serial.println("esempio_portiere: ready");
}

void loop() {
  // LEDs, if the robot has them: red = coming out, green = playing.
  setLed(0, goalie.clearing());
  setLed(1, startSignal());
  if (!startSignal()) {  // referee: stop (and the robot is put back for a kick-off)
    stopAll();
    field.hint(KICKOFF_X, 0, millis());
    return;
  }
  const float heading = icaro::wrap180(headingDeg());
  const float turn = constrain(-heading * TURN_GAIN, -TURN_MAX, TURN_MAX);
  icaro::Axis ax = {0, 0, 0}, ay = {0, 0, 0};
  const bool located = field.update(sonarCm(0), sonarCm(180), sonarCm(90), sonarCm(-90), heading, millis(), &ax, &ay);
  const float h = heading * icaro::kDegToRad, c = cosf(h), sn = sinf(h);

  // Safety net near the walls: away from the white line, within the limits.
  uint16_t line[MAX_SENSORS];
  const int nLine = min(lineCount(), MAX_SENSORS);
  for (int i = 0; i < nLine; i++) line[i] = lineRead(i);
  float away;
  if (located && icaro::nearWall(field.geometry, ax.est, ay.est) &&
      icaro::lineEscape(line, lineAngles, nLine, LINE_WHITE, &away)) {
    escapeDeg = heading + away;  // field frame
    escapeUntil = millis() + ESCAPE_MS;
  }
  float fx = 0, fy = 0, duty = 0;
  const icaro::BallReading ball = readBall();
  const icaro::GoalieMotion m = goalie.step(located, ax, ay, ball.seen, heading + ball.angleDeg, ball.pulseUs);
  if (millis() < escapeUntil) {
    fx = cosf(escapeDeg * icaro::kDegToRad);
    fy = sinf(escapeDeg * icaro::kDegToRad);
    duty = ESCAPE_DUTY;
  } else if (located || m.clearing) {
    fx = m.fx;
    fy = m.fy;
    duty = m.clearing ? CLEAR_DUTY : GUARD_DUTY;
  }
  if (m.clearing && ballInMouth() && fabsf(heading) < KICK_AIM_DEG && kickerReady()) kick(KICK_POWER);
  if (located) icaro::limitMotion(field.geometry, ax, ay, false, &fx, &fy);
  const float speed = sqrtf(fx * fx + fy * fy);
  duty *= min(speed, 1.0f);  // a small error is a slow approach
  static unsigned long lastPrint = 0;
  if (DEBUG && millis() - lastPrint >= 100) {
    lastPrint = millis();
    Serial.printf("t=%lu located=%d x=%.2f y=%.2f heading=%.0f ball=%d %.0f deg %.0f us %s\n", millis(), located,
                  ax.est, ay.est, heading, ball.seen, ball.angleDeg, ball.pulseUs, m.clearing ? "clear" : "guard");
  }
  if (duty < 0.02f) {
    drive(0, 0, turn);  // in place: keep the heading
    return;
  }
  // Field frame -> robot frame.
  const float vx = c * fx + sn * fy, vy = -sn * fx + c * fy;
  drive(atan2f(vy, vx) / icaro::kDegToRad, duty, turn);
}
