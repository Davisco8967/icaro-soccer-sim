// esempio_squadra: example team, a striker and a goalkeeper (docs/ROADMAP.md fase 16).
// Both robots of the team run this same sketch: robotNumber() (1 or 2, the robot's place in its
// team) chooses the role. Robot 1, which the referee puts nearer the centre for a kick-off,
// attacks; robot 2, put in front of its own area, keeps goal. The same file builds for the real
// robot (PlatformIO, with the robot's own icaro_hal implementation, where robotNumber() is
// set on each robot) and for the simulator (controllers/esempio_squadra).
//
// - Striker: as sketches/esempio_attaccante attacking (position from the ultrasonics, circle
//   round the ball, push it or kick it at the goal). While it hears the goalkeeper on the team
//   radio it keeps out of its own penalty area altogether: the goalkeeper is partly inside it,
//   and two team mates partly inside = multiple defense. Alone it may go partly in.
// - Goalkeeper: as sketches/esempio_portiere (icaro::Goalie, libraries/icaro_common/goalie.h):
//   on the line of its own area between ball and goal, out only for a ball close in front.
//   It tells the striker it is there every TEAM_PERIOD_MS.
// - Both: never touch a wall, never completely inside a penalty area (icaro_common/field.h);
//   referee stop signal: everything stops.
#include <Arduino.h>
#include <icaro_common.h>
#include <icaro_hal.h>

// ---- Tuning (striker: as esempio_attaccante; goalkeeper: as esempio_portiere) -----------
const uint16_t LINE_WHITE = 512;     // lineRead() above this = white line
const float CHASE_DUTY = 0.5f;       // going to the ball
const float ORBIT_DUTY = 0.4f;       // circling round the ball
const float PUSH_DUTY = 0.45f;       // pushing the ball
const float GUARD_DUTY = 0.7f;       // goalkeeper along its line
const float CLEAR_DUTY = 0.6f;       // goalkeeper coming out at the ball
const float ESCAPE_DUTY = 0.6f;      // away from a line
const unsigned long ESCAPE_MS = 220;
const float TURN_GAIN = 0.012f;      // per degree of heading error
const float TURN_MAX = 0.35f;
const float FRONT_DEG = 12.0f;       // ball this close to straight ahead = in front
const float NEAR_PULSE = 300.0f;     // IR pulse (us) where circling starts to widen
const float CLOSE_PULSE = 470.0f;    // IR pulse (us) of a ball touching the front
const float KICK_POWER = 0.3f;       // legal power: passes the 2026 kicker test
const float KICK_MAX_X = -0.4f;      // m: the striker kicks only from beyond this line
const float KICK_AIM_DEG = 8.0f;     // largest heading error for a shot
const float CLEAR_AIM_DEG = 20.0f;   // largest heading error for a clearing kick
const float DRIBBLE_CLOSENESS = 0.7f;
const float MAX_AIM_DEG = 35.0f;     // largest turn towards the goal (sonar echoes up to ~37)
const float GOAL_X = 1.10f;          // m, middle of the opponent goal
const float STRIKER_KICKOFF_X = -0.45f;  // m: where the referee puts robot 1 (own half)...
const float KEEPER_KICKOFF_X = -0.75f;   // ...and robot 2
const unsigned long TEAM_PERIOD_MS = 50;   // how often the goalkeeper says it is there
const unsigned long TEAM_TIMEOUT_MS = 300; // goalkeeper silent this long = not on the field

const bool DEBUG = false;            // print the state every 100 ms on Serial

const int MAX_SENSORS = 32;
float irAngles[MAX_SENSORS], lineAngles[MAX_SENSORS], motorAngles[MAX_SENSORS];
unsigned long escapeUntil = 0;
float escapeDeg = 0;  // robot frame for the striker, field frame for the goalkeeper
bool keeper = false;  // robot 2
icaro::FieldPosition field;
icaro::Goalie goalie;
float aimDeg = 0;     // heading that faces the opponent goal (striker)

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

bool estimatePosition(float heading, icaro::Axis *x, icaro::Axis *y) {
  return field.update(sonarCm(0), sonarCm(180), sonarCm(90), sonarCm(-90), heading, millis(), x, y);
}

icaro::BallReading readBall() {
  uint16_t ir[MAX_SENSORS];
  const int nIr = min(irCount(), MAX_SENSORS);
  for (int i = 0; i < nIr; i++) ir[i] = irPulseUs(i);
  return icaro::ballFromPulses(ir, irAngles, nIr);
}

// White line under the robot: direction away from it (robot frame).
bool lineSeen(float *awayDeg) {
  uint16_t line[MAX_SENSORS];
  const int nLine = min(lineCount(), MAX_SENSORS);
  for (int i = 0; i < nLine; i++) line[i] = lineRead(i);
  return icaro::lineEscape(line, lineAngles, nLine, LINE_WHITE, awayDeg);
}

void stopAll() {
  for (int i = 0; i < motorCount(); i++) setMotor(i, 0);
  setDribbler(0);
}

float kickoffX() { return keeper ? KEEPER_KICKOFF_X : STRIKER_KICKOFF_X; }

void setup() {
  halBegin();
  Serial.begin(115200);
  for (int i = 0; i < irCount() && i < MAX_SENSORS; i++) irAngles[i] = irAngleDeg(i);
  for (int i = 0; i < lineCount() && i < MAX_SENSORS; i++) lineAngles[i] = lineAngleDeg(i);
  for (int i = 0; i < motorCount() && i < MAX_SENSORS; i++) motorAngles[i] = motorAngleDeg(i);
  resetHeading();
  keeper = robotNumber() == 2;
  field.maxHeadingDeg = MAX_AIM_DEG + 3;
  field.hint(kickoffX(), 0, 0);
  Serial.println(keeper ? "esempio_squadra: robot 2, goalkeeper" : "esempio_squadra: robot 1, striker");
}

// ---- Striker -----------------------------------------------------------------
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

// Team radio: the goalkeeper sends this; the striker only listens.
const char KEEPER_TAG = 'K';
unsigned long keeperHeardAt = 0;

bool keeperOnField() {
  char in[kTeamMessageMax];
  for (int n = teamReceive(in, sizeof in); n > 0; n = teamReceive(in, sizeof in))
    if (in[0] == KEEPER_TAG) keeperHeardAt = millis();
  return keeperHeardAt > 0 && millis() - keeperHeardAt < TEAM_TIMEOUT_MS;
}

// Robot frame motion (vx, vy) through the limits of field.h (field frame) and back; with the
// goalkeeper on the field the striker keeps out of its own area altogether.
void limitStriker(const icaro::Axis &ax, const icaro::Axis &ay, float heading, bool keepOut, float *vx, float *vy) {
  const float h = heading * icaro::kDegToRad, c = cosf(h), sn = sinf(h);
  float fx = c * *vx - sn * *vy, fy = sn * *vx + c * *vy;
  icaro::limitMotion(field.geometry, ax, ay, keepOut, &fx, &fy);
  *vx = c * fx + sn * fy;
  *vy = -sn * fx + c * fy;
}

void strikerLoop() {
  const bool keepOut = keeperOnField();
  const float heading = icaro::wrap180(headingDeg());
  icaro::Axis ax = {0, 0, 0}, ay = {0, 0, 0};
  const bool located = estimatePosition(heading, &ax, &ay);
  const float x = ax.est, y = ay.est;
  if (located) {
    // Face the goal; next to a long wall aim more along the field (no room to get round the ball).
    const float wallRoom = constrain((field.geometry.halfWidth - fabsf(y) - field.geometry.robotRadius) / 0.25f, 0.0f, 1.0f);
    aimDeg = constrain(atan2f(-y, GOAL_X - x) / icaro::kDegToRad, -MAX_AIM_DEG, MAX_AIM_DEG) * wallRoom;
  }
  const float turn = constrain(-icaro::wrap180(heading - aimDeg) * TURN_GAIN, -TURN_MAX, TURN_MAX);

  // Safety net: the white line near a wall, or anywhere when the position is unknown.
  float away;
  if ((!located || icaro::nearWall(field.geometry, x, y)) && lineSeen(&away)) {
    escapeDeg = away;
    escapeUntil = millis() + ESCAPE_MS;
  }
  if (millis() < escapeUntil) {
    float ex = cosf(escapeDeg * icaro::kDegToRad), ey = sinf(escapeDeg * icaro::kDegToRad), escapeDuty = ESCAPE_DUTY;
    if (located) {
      limitStriker(ax, ay, heading, keepOut, &ex, &ey);
      escapeDuty *= min(sqrtf(ex * ex + ey * ey), 1.0f);
    }
    if (escapeDuty < 0.05f)
      drive(0, 0, turn);
    else
      drive(atan2f(ey, ex) / icaro::kDegToRad, escapeDuty, turn);
    return;
  }

  const icaro::BallReading seen = readBall();
  const bool inFront = seen.seen && fabsf(seen.angleDeg) <= FRONT_DEG;
  setDribbler(inFront && closenessOf(seen) > DRIBBLE_CLOSENESS ? 1.0f : 0.0f);
  if (ballInMouth() && located && x > KICK_MAX_X && fabsf(icaro::wrap180(heading - aimDeg)) < KICK_AIM_DEG &&
      kickerReady())
    kick(KICK_POWER);

  float dirDeg = 0, duty = 0;
  const bool ball = chaseBall(seen, &dirDeg, &duty);
  float vx = ball ? cosf(dirDeg * icaro::kDegToRad) : 0, vy = ball ? sinf(dirDeg * icaro::kDegToRad) : 0;
  if (located) {
    limitStriker(ax, ay, heading, keepOut, &vx, &vy);
    const float speed = sqrtf(vx * vx + vy * vy);
    duty *= min(speed, 1.0f);  // a faded motion is a slower one
    if (speed > 1.0f) duty = max(duty, ORBIT_DUTY);
  }
  static unsigned long lastPrint = 0;
  if (DEBUG && millis() - lastPrint >= 100) {
    lastPrint = millis();
    Serial.printf("t=%lu striker located=%d x=%.2f y=%.2f heading=%.0f aim=%.0f keeper=%d\n", millis(), located, x, y,
                  heading, aimDeg, keepOut);
  }
  if (fabsf(vx) < 1e-3f && fabsf(vy) < 1e-3f) {
    drive(0, 0, turn);  // nothing to do: keep the heading
    return;
  }
  drive(atan2f(vy, vx) / icaro::kDegToRad, duty, turn);
}

// ---- Goalkeeper --------------------------------------------------------------
void keeperLoop() {
  static unsigned long sentAt = 0;
  if (millis() - sentAt >= TEAM_PERIOD_MS) {
    teamSend(&KEEPER_TAG, 1);
    sentAt = millis();
  }
  setDribbler(0);
  const float heading = icaro::wrap180(headingDeg());
  const float turn = constrain(-heading * TURN_GAIN, -TURN_MAX, TURN_MAX);
  icaro::Axis ax = {0, 0, 0}, ay = {0, 0, 0};
  const bool located = estimatePosition(heading, &ax, &ay);
  const float h = heading * icaro::kDegToRad, c = cosf(h), sn = sinf(h);

  // Safety net near the walls only: the goalkeeper stands on the line of its own area.
  float away;
  if (located && icaro::nearWall(field.geometry, ax.est, ay.est) && lineSeen(&away)) {
    escapeDeg = heading + away;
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
  if (m.clearing && ballInMouth() && fabsf(heading) < CLEAR_AIM_DEG && kickerReady()) kick(KICK_POWER);
  if (located) icaro::limitMotion(field.geometry, ax, ay, false, &fx, &fy);
  duty *= min(sqrtf(fx * fx + fy * fy), 1.0f);
  static unsigned long lastPrint = 0;
  if (DEBUG && millis() - lastPrint >= 100) {
    lastPrint = millis();
    Serial.printf("t=%lu keeper located=%d x=%.2f y=%.2f heading=%.0f %s\n", millis(), located, ax.est, ay.est,
                  heading, m.clearing ? "clear" : "guard");
  }
  if (duty < 0.02f) {
    drive(0, 0, turn);
    return;
  }
  const float vx = c * fx + sn * fy, vy = -sn * fx + c * fy;
  drive(atan2f(vy, vx) / icaro::kDegToRad, duty, turn);
}

void loop() {
  // LEDs, if the robot has them: red = ball in the mouth (striker) or coming out
  // (goalkeeper), green = playing.
  setLed(0, keeper ? goalie.clearing() : ballInMouth());
  setLed(1, startSignal());
  if (!startSignal()) {  // referee: stop (and the robots are put back for a kick-off)
    stopAll();
    field.hint(kickoffX(), 0, millis());
    return;
  }
  if (keeper)
    keeperLoop();
  else
    strikerLoop();
}
