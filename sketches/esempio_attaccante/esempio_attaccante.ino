// esempio_attaccante: example striker (docs/ROADMAP.md fase 5).
// The same file builds for the real robot (Arduino IDE, with the robot's own
// icaro_hal implementation) and for the simulator (controllers/esempio_attaccante).
// It only uses Arduino, icaro_hal.h and icaro_common.h.
//
// Strategy:
// - estimate the position on the field from the ultrasonic sensors and turn to
//   face the opponent goal (heading 0 = direction at start = towards that goal);
// - find the ball with the IR ring, circle round it to get behind it, push it:
//   facing the goal, "ball in front" means ball and goal in line;
// - 2026 rules: never touch a wall, never be completely inside a penalty area. The
//   position keeps the robot away from both (the white line can be crossed): other
//   robots and the goals shorten the sonar readings, so the limits use the interval
//   the position is surely in, not the guess. The line sensors are the safety net
//   near the walls or when the position is unknown.
// - team play (2 v 2): the two robots tell each other by radio how well they see the
//   ball; the one that sees it better attacks, the other defends in front of its own
//   area, following the ball sideways. Alone (no team mate heard), it always attacks;
// - referee stop signal: everything stops;
// - dribbler on when the ball is close in front; with the ball in the mouth, facing the
//   goal and not too far, kick (KICK_POWER passes the 2026 kicker test with the
//   default robot, see test_kicker). Pushing the ball at the opponent's area also
//   works: the robot stops at the area and the ball rolls on.
#include <icaro_common.h>
#include <icaro_hal.h>

// ---- Tuning ------------------------------------------------------------------
const uint16_t LINE_WHITE = 512;     // lineRead() above this = white line
const float CHASE_DUTY = 0.5f;       // going to the ball
const float ORBIT_DUTY = 0.4f;       // circling round the ball
const float PUSH_DUTY = 0.45f;       // pushing the ball
const float ESCAPE_DUTY = 0.6f;      // away from a line
const unsigned long ESCAPE_MS = 220;
const float TURN_GAIN = 0.012f;      // per degree of heading error
const float TURN_MAX = 0.35f;
const float FRONT_DEG = 12.0f;       // ball this close to straight ahead = in front
const float NEAR_PULSE = 300.0f;     // IR pulse (us) where circling starts to widen
const float CLOSE_PULSE = 470.0f;    // IR pulse (us) of a ball touching the front
const float KICK_POWER = 0.3f;       // legal power: passes the 2026 kicker test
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
const float KICKOFF_X = -0.45f;      // m: after a referee stop the robot is put in its own half
const unsigned long GUESS_FRESH_MS = 200;  // the last position guess is still a good hint

// Team play.
const unsigned long TEAM_PERIOD_MS = 50;   // how often to tell the mate what we see
const unsigned long TEAM_TIMEOUT_MS = 300; // mate silent this long = playing alone
const float ROLE_MARGIN = 20.0f;     // us of IR pulse: hysteresis between attack and defence
const float DEFEND_X = -0.6f;        // m, defender line, in front of the own penalty area
const float DEFEND_MAX_Y = 0.3f;     // m, how far the defender follows the ball sideways
const float DEFEND_GAIN = 4.0f;      // speed per metre from the defence point
const float DEFEND_DUTY = 0.4f;
const float CLEAR_PULSE = 450.0f;    // a defender with the ball this close goes for it

const bool DEBUG = false;            // print the state every 100 ms on Serial

const int MAX_SENSORS = 32;
float irAngles[MAX_SENSORS], lineAngles[MAX_SENSORS], motorAngles[MAX_SENSORS];
unsigned long escapeUntil = 0;
float escapeDeg = 0;

void drive(float directionDeg, float duty, float turn) {
  const int n = motorCount();
  float d[MAX_SENSORS];
  const float a = directionDeg * icaro::kDegToRad;
  icaro::omniMix(motorAngles, n, cosf(a), sinf(a), turn, duty, d);
  // omniMix scales the largest duty to `duty`; the turn rides on top of it.
  for (int i = 0; i < n; i++) setMotor(i, d[i]);
}

// Ultrasonic sensor facing `deg` (robot frame), -1 if none.
int ultrasonicAt(float deg) {
  for (int i = 0; i < ultrasonicCount(); i++)
    if (fabsf(icaro::wrap180(ultrasonicAngleDeg(i) - deg)) < 1) return i;
  return -1;
}

// One coordinate on the field: the best guess, and the interval the true value is surely
// in. Goals and other robots only make a sonar reading shorter, so each of the two opposite
// sensors bounds the position on its own side: the truth lies between their two estimates.
// The safety limits use the interval (the worst end for each wall and area), the rest of
// the strategy uses the guess.
struct Axis {
  float est, lo, hi;
};

// Last position guess (the robot moves less than 1 cm per step): when the two sensors of
// a pair disagree, the new guess is the one nearer to it.
float lastGuessX = KICKOFF_X, lastGuessY = 0;
unsigned long lastGuessAt = 0;

// One coordinate from the two opposite sensors. A sonar answers with the ray of its
// cone that meets the wall most squarely, so with the robot turned by `heading` the
// echo comes from about (|heading| - half aperture) off the perpendicular. If the two
// disagree, the guess is the one nearer to `previous` (or, without it, to a wall).
bool axisFromPair(int plus, int minus, float half, float heading, const float *previous, Axis *out) {
  if (plus < 0 || minus < 0) return false;
  const float h = fabsf(heading) * icaro::kDegToRad;
  const float echo = cosf(max(0.0f, h - US_HALF_APERTURE)), body = US_OFFSET * cosf(h);
  const float dp = ultrasonicCm(plus) / 100.0f, dm = ultrasonicCm(minus) / 100.0f;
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

// Position on the field (m, +X towards the opponent goal) from the ultrasonics.
bool estimatePosition(float heading, Axis *x, Axis *y) {
  if (fabsf(heading) > MAX_AIM_DEG + 3) return false;  // echoes would miss the walls
  const bool fresh = millis() - lastGuessAt < GUESS_FRESH_MS;
  if (!axisFromPair(ultrasonicAt(0), ultrasonicAt(180), HALF_LENGTH, heading, fresh ? &lastGuessX : nullptr, x) ||
      !axisFromPair(ultrasonicAt(90), ultrasonicAt(-90), HALF_WIDTH, heading, fresh ? &lastGuessY : nullptr, y))
    return false;
  lastGuessX = x->est;
  lastGuessY = y->est;
  lastGuessAt = millis();
  return true;
}

void setup() {
  halBegin();
  Serial.begin(115200);
  for (int i = 0; i < irCount() && i < MAX_SENSORS; i++) irAngles[i] = irAngleDeg(i);
  for (int i = 0; i < lineCount() && i < MAX_SENSORS; i++) lineAngles[i] = lineAngleDeg(i);
  for (int i = 0; i < motorCount() && i < MAX_SENSORS; i++) motorAngles[i] = motorAngleDeg(i);
  resetHeading();
  Serial.println("esempio_attaccante: ready");
}

// Keeps the motion (field frame, fx fy) inside the safe limits: walls, and the
// middle of the penalty areas where the robot would be completely inside. Close to
// a limit the part of the motion towards it fades out; past it the robot is pushed
// back. The robot may be anywhere in its position interval: the fading uses the end
// of the interval nearest to the limit, the push back only the guess (a reading
// shortened by a robot alongside must not push the robot into the opposite wall).
void limitAxis(float worst, float guess, float limit, bool push, float *v) {
  // `limit` > 0: stay below it; motion towards +.
  if (*v > 0) *v *= constrain((limit - worst) / BRAKING, 0.0f, 1.0f);
  if (push && guess > limit) *v += (limit - guess) * PUSH_BACK_GAIN;
}

void limitMotion(const Axis &ax, const Axis &ay, bool keepOutOfOwnArea, float *fx, float *fy) {
  const float safeX = HALF_LENGTH - ROBOT_RADIUS - WALL_MARGIN, safeY = HALF_WIDTH - ROBOT_RADIUS - WALL_MARGIN;
  for (int s = -1; s <= 1; s += 2) {
    // Penalty area at this end (s = -1: our own). Never completely inside: the centre stays
    // short of front + radius, or beside the area. With a team mate on the field the
    // attacker keeps out of its own area altogether (two team mates partly inside =
    // multiple defense); the defender may go in to clear the ball.
    const bool strict = s < 0 && keepOutOfOwnArea;
    const float stop = strict ? AREA_FRONT - ROBOT_RADIUS - AREA_MARGIN : AREA_FRONT + ROBOT_RADIUS - AREA_MARGIN;
    const float side = strict ? AREA_HALF_W + ROBOT_RADIUS + AREA_MARGIN : AREA_HALF_W - ROBOT_RADIUS + AREA_MARGIN;
    // Mirror so that the limit is on the + side.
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

float aimDeg = 0;  // heading that faces the opponent goal

// ---- Team radio -----------------------------------------------------------
struct TeamMessage {
  char tag;           // 'I'
  uint8_t attacking;  // 1 if the sender is attacking
  uint16_t pulseUs;   // its longest IR pulse
};
uint16_t matePulse = 0;
unsigned long mateHeardAt = 0;
bool attacking = true;
bool mateHeard = false;  // a team mate is on the field (its messages arrive)

// Reads the mate's messages, chooses the role and tells the mate what we see.
void talkToMate(uint16_t pulseUs) {
  TeamMessage in;
  for (int n = teamReceive(&in, sizeof in); n > 0; n = teamReceive(&in, sizeof in)) {
    if (n == (int)sizeof in && in.tag == 'I') {
      matePulse = in.pulseUs;
      mateHeardAt = millis();
    }
  }
  mateHeard = mateHeardAt > 0 && millis() - mateHeardAt < TEAM_TIMEOUT_MS;
  if (!mateHeard)
    attacking = true;
  else if (attacking && matePulse > pulseUs + ROLE_MARGIN)
    attacking = false;
  else if (!attacking && pulseUs > matePulse + ROLE_MARGIN)
    attacking = true;
  static unsigned long sentAt = 0;
  if (millis() - sentAt >= TEAM_PERIOD_MS) {
    TeamMessage out = {'I', (uint8_t)(attacking ? 1 : 0), pulseUs};
    teamSend(&out, sizeof out);
    sentAt = millis();
  }
}

// Defender: stay on the defence line, level with the ball (field frame motion).
void defend(float x, float y, float heading, const icaro::BallReading &ball, float *fx, float *fy) {
  const float ballField = (heading + ball.angleDeg) * icaro::kDegToRad;
  const float targetY = ball.seen ? constrain(y + 0.5f * sinf(ballField), -DEFEND_MAX_Y, DEFEND_MAX_Y) : 0.0f;
  *fx = (DEFEND_X - x) * DEFEND_GAIN;
  *fy = (targetY - y) * DEFEND_GAIN;
  const float n = sqrtf(*fx * *fx + *fy * *fy);
  if (n > 1) {
    *fx /= n;
    *fy /= n;
  }
}

// Ball seen by the IR ring.
icaro::BallReading readBall() {
  uint16_t ir[MAX_SENSORS];
  const int nIr = min(irCount(), MAX_SENSORS);
  for (int i = 0; i < nIr; i++) ir[i] = irPulseUs(i);
  return icaro::ballFromPulses(ir, irAngles, nIr);
}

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

void stopAll() {
  for (int i = 0; i < motorCount(); i++) setMotor(i, 0);
  setDribbler(0);
}

void loop() {
  // LEDs, if the robot has them: red = ball in the mouth, green = playing.
  setLed(0, ballInMouth());
  setLed(1, startSignal());
  if (!startSignal()) {  // referee: stop
    stopAll();
    // The referee is putting the robots back for a kick-off: own half, middle.
    lastGuessX = KICKOFF_X;
    lastGuessY = 0;
    lastGuessAt = millis();
    return;
  }
  const float heading = icaro::wrap180(headingDeg());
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
  static unsigned long lastPrint = 0;
  if (DEBUG && millis() - lastPrint >= 100) {
    lastPrint = millis();
    Serial.printf("t=%lu located=%d x=%.2f y=%.2f heading=%.0f aim=%.0f %s\n", millis(), located, x, y, heading,
                  aimDeg, attacking ? "attack" : "defend");
  }

  // Safety net: the white line near a wall, or anywhere when the position is unknown.
  uint16_t line[MAX_SENSORS];
  const int nLine = min(lineCount(), MAX_SENSORS);
  for (int i = 0; i < nLine; i++) line[i] = lineRead(i);
  float away;
  if ((!located || nearWall(x, y)) && icaro::lineEscape(line, lineAngles, nLine, LINE_WHITE, &away)) {
    escapeDeg = away;
    escapeUntil = millis() + ESCAPE_MS;
  }
  if (millis() < escapeUntil) {
    // The escape obeys the limits too: the line just crossed may be the front line of a
    // penalty area, and "away from it" may be into the area.
    float ex = cosf(escapeDeg * icaro::kDegToRad), ey = sinf(escapeDeg * icaro::kDegToRad), escapeDuty = ESCAPE_DUTY;
    if (located) {
      const float h = heading * icaro::kDegToRad, c = cosf(h), sn = sinf(h);
      float fx = c * ex - sn * ey, fy = sn * ex + c * ey;
      limitMotion(ax, ay, attacking && mateHeard, &fx, &fy);
      ex = c * fx + sn * fy;
      ey = -sn * fx + c * fy;
      escapeDuty *= min(sqrtf(ex * ex + ey * ey), 1.0f);
    }
    if (escapeDuty < 0.05f)
      drive(0, 0, turn);
    else
      drive(atan2f(ey, ex) / icaro::kDegToRad, escapeDuty, turn);
    return;
  }

  const icaro::BallReading seen = readBall();
  talkToMate((uint16_t)seen.pulseUs);
  const bool inFront = seen.seen && fabsf(seen.angleDeg) <= FRONT_DEG;
  setDribbler(inFront && closenessOf(seen) > DRIBBLE_CLOSENESS ? 1.0f : 0.0f);
  if (ballInMouth() && located && x > KICK_MAX_X && fabsf(icaro::wrap180(heading - aimDeg)) < KICK_AIM_DEG &&
      kickerReady()) {
    kick(KICK_POWER);
    if (DEBUG) Serial.printf("t=%lu kick from x=%.2f y=%.2f\n", millis(), x, y);
  }

  float dirDeg = 0, duty = 0;
  const bool ball = chaseBall(seen, &dirDeg, &duty);
  float vx = ball ? cosf(dirDeg * icaro::kDegToRad) : 0, vy = ball ? sinf(dirDeg * icaro::kDegToRad) : 0;
  const bool defending = !attacking && located && seen.pulseUs < CLEAR_PULSE;
  if (defending) {
    float fx, fy;
    defend(x, y, heading, seen, &fx, &fy);
    const float h = heading * icaro::kDegToRad;
    vx = cosf(h) * fx + sinf(h) * fy;
    vy = -sinf(h) * fx + cosf(h) * fy;
    duty = DEFEND_DUTY;
  }
  if (located) {
    // Robot frame -> field frame, limits, and back.
    const float h = heading * icaro::kDegToRad, c = cosf(h), sn = sinf(h);
    float fx = c * vx - sn * vy, fy = sn * vx + c * vy;
    limitMotion(ax, ay, attacking && mateHeard, &fx, &fy);
    vx = c * fx + sn * fy;
    vy = -sn * fx + c * fy;
    const float speed = sqrtf(vx * vx + vy * vy);
    duty *= min(speed, 1.0f);  // a faded motion is a slower one
    if (speed > 1.0f) duty = max(duty, ORBIT_DUTY);
  }
  if (fabsf(vx) < 1e-3f && fabsf(vy) < 1e-3f) {
    drive(0, 0, turn);  // nothing to do: keep the heading
    return;
  }
  drive(atan2f(vy, vx) / icaro::kDegToRad, duty, turn);
}
