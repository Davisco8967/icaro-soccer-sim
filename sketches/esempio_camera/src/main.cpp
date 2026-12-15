// esempio_camera: example striker with the omni camera (docs/ROADMAP.md fase 11). The camera
// runs openmv/icaro_base/main.py and sends its packets on Serial1 at 115200;
// libraries/icaro_common/omni_link.h reads them. The same file builds for the real robot
// (PlatformIO, with the robot's own icaro_hal implementation) and for the simulator.
//
// Strategy:
// - ball: the camera sees it far away and all around the robot. Close up the robot hides it
//   in the mirror, and there the IR ring takes over (it is at its best close up). Without
//   camera packets (camera unplugged, script stopped) the IR ring alone;
// - aim: the opponent goal as the camera sees it, no position needed. Which of the two goals
//   is the opponent's comes from the gyro: at the start the robot faces it (heading 0), so it
//   is the goal nearer to the direction of heading 0. Without the goal in sight, the gyro;
// - get behind the ball as esempio_attaccante does, push it, kick facing the goal. Going
//   round it the robot stays near it (the camera gives the distance): a wide circle would
//   take it into its own penalty area when the ball is in front of it. A ball just off the
//   front in the blind zone is not pushed but walked round, or it would roll off sideways;
// - lines: the line sensors, escape away from the white (2026 rules: never touch a wall,
//   never completely inside a penalty area). The direction is the one of the first contact,
//   kept until the line is behind: halfway across, "away from the white" would be forwards;
// - near the opponent goal (camera distance) the motion towards it slows down and stops
//   short of its penalty area; the ball rolls on, or the kicker shoots it;
// - near the own goal the line in front of it is the penalty area's: the robot may cross it
//   to get behind the ball (only being completely inside is forbidden) and stops at a
//   distance from the goal instead. Closer than about 35 cm the robot itself hides the goal
//   in the mirror: the goal is remembered for a moment, and if it disappears while close the
//   robot backs away from where it was;
// - referee stop signal: everything stops.
#include <Arduino.h>
#include <icaro_common.h>
#include <icaro_hal.h>

// ---- Tuning ------------------------------------------------------------------
const unsigned long CAMERA_BAUD = 115200;
const unsigned long CAMERA_FRESH_MS = 100;  // older camera data is not used
const uint16_t LINE_WHITE = 512;     // lineRead() above this = white line
const float CHASE_DUTY = 0.5f;       // going to the ball
const float ORBIT_DUTY = 0.4f;       // circling round the ball
const float PUSH_DUTY = 0.45f;       // pushing the ball
const float ESCAPE_DUTY = 0.6f;      // away from a line
const unsigned long ESCAPE_MS = 220;
const float TURN_GAIN = 0.012f;      // per degree of aiming error
const float TURN_MAX = 0.35f;
const float FRONT_DEG = 12.0f;       // ball this close to straight ahead = in front
const float BLIND_PAST_DEG = 45.0f;  // ball in the blind zone, beside: move at least this far past it
const float ORBIT_CM = 28.0f;        // camera: go round the ball along this circle, no wider
const float FAR_CM = 70.0f;          // camera: ball farther than this = closeness 0
const float NEAR_CM = 30.0f;         // camera: ball this near = closeness 1 (nearer, the mirror hides it)
const float NEAR_PULSE = 300.0f;     // IR pulse (us) where circling starts to widen
const float CLOSE_PULSE = 470.0f;    // IR pulse (us) of a ball touching the front
const float BLIND_CLOSENESS = 0.85f; // IR closeness of a ball the camera does not see: blind zone
const float KICK_POWER = 0.3f;       // legal power: passes the 2026 kicker test
const float KICK_AIM_DEG = 10.0f;    // goal this close to straight ahead: shoot
const float KICK_MAX_CM = 170.0f;    // goal nearer than this
const float SLOW_CM = 75.0f;         // opponent goal nearer than this: slow down towards it
const float STOP_CM = 40.0f;         // ...and stop here (the area's front line is 33 cm from its back)
const float OWN_FREE_CM = 60.0f;     // own goal nearer than this: its area line may be crossed...
const float OWN_STOP_CM = 40.0f;     // ...but no nearer than this
const float OWN_HIDDEN_CM = 48.0f;   // own goal lost from sight this close: it is in the blind zone
const unsigned long OWN_MEMORY_MS = 500;
const float DRIBBLE_CLOSENESS = 0.7f;

const bool DEBUG = false;            // print what the robot sees every 250 ms on Serial

const int MAX_SENSORS = 32;
float irAngles[MAX_SENSORS], lineAngles[MAX_SENSORS], motorAngles[MAX_SENSORS];
icaro::OmniLink camera;
unsigned long cameraAt = 0;  // millis() of the last packet
unsigned long escapeUntil = 0;
float escapeDeg = 0;
icaro::OmniTarget ownGoal = {false, 0, 0};  // the own goal when last seen
unsigned long ownGoalAt = 0;

void drive(float directionDeg, float duty, float turn) {
  const int n = motorCount();
  float d[MAX_SENSORS];
  const float a = directionDeg * icaro::kDegToRad;
  icaro::omniMix(motorAngles, n, cosf(a), sinf(a), turn, duty, d);
  for (int i = 0; i < n; i++) setMotor(i, d[i]);
}

void stopAll() {
  for (int i = 0; i < motorCount(); i++) setMotor(i, 0);
  setDribbler(0);
}

void setup() {
  halBegin();
  Serial.begin(115200);
  Serial1.begin(CAMERA_BAUD);
  for (int i = 0; i < irCount() && i < MAX_SENSORS; i++) irAngles[i] = irAngleDeg(i);
  for (int i = 0; i < lineCount() && i < MAX_SENSORS; i++) lineAngles[i] = lineAngleDeg(i);
  for (int i = 0; i < motorCount() && i < MAX_SENSORS; i++) motorAngles[i] = motorAngleDeg(i);
  resetHeading();
  Serial.println("esempio_camera: ready");
}

// The ball as the robot knows it: direction (robot frame) and how close, 0 far .. 1 touching.
// The IR ring cannot tell 40 cm from touching; nearer than about 30 cm the camera loses the
// ball in the mirror: there the ball is in the blind zone.
struct Ball {
  bool seen;
  float angleDeg, closeness;
  bool fromCamera, blind;
  float cm;  // camera distance, 0 if unknown
};

Ball findBall(bool cameraFresh) {
  uint16_t ir[MAX_SENSORS];
  const int nIr = min(irCount(), MAX_SENSORS);
  for (int i = 0; i < nIr; i++) ir[i] = irPulseUs(i);
  const icaro::BallReading byIr = icaro::ballFromPulses(ir, irAngles, nIr);
  const float irCloseness = constrain((byIr.pulseUs - NEAR_PULSE) / (CLOSE_PULSE - NEAR_PULSE), 0.0f, 1.0f);
  const icaro::OmniTarget &byCamera = camera.packet().ball;
  if (cameraFresh && byCamera.seen) {
    const float c = constrain((FAR_CM - byCamera.distanceCm) / (FAR_CM - NEAR_CM), 0.0f, 1.0f);
    return {true, byCamera.angleDeg, c, true, false, byCamera.distanceCm};
  }
  const bool blind = cameraFresh && !byCamera.seen && byIr.seen && irCloseness > BLIND_CLOSENESS;
  return {byIr.seen, byIr.angleDeg, irCloseness, false, blind, 0};
}

// The goal seen nearer to a direction (robot frame): heading 0 (the opponent's) is at
// -heading, the own goal at 180 - heading. false if not in sight.
bool goalToward(bool cameraFresh, float expected, icaro::OmniTarget *goal) {
  if (!cameraFresh) return false;
  const icaro::OmniPacket &p = camera.packet();
  const icaro::OmniTarget *goals[2] = {&p.yellowGoal, &p.blueGoal}, *best = nullptr;
  for (int i = 0; i < 2; i++)
    if (goals[i]->seen && (!best || fabsf(icaro::wrap180(goals[i]->angleDeg - expected)) <
                                        fabsf(icaro::wrap180(best->angleDeg - expected))))
      best = goals[i];
  if (!best || fabsf(icaro::wrap180(best->angleDeg - expected)) > 90) return false;
  *goal = *best;
  return true;
}

// Slows down the part of the motion towards a goal from slowCm, to nothing at stopCm.
void slowTowards(const icaro::OmniTarget &goal, float slowCm, float stopCm, float dirDeg, float *duty) {
  if (goal.distanceCm >= slowCm) return;
  const float towards = max(0.0f, cosf((dirDeg - goal.angleDeg) * icaro::kDegToRad));
  const float room = constrain((goal.distanceCm - stopCm) / (slowCm - stopCm), 0.0f, 1.0f);
  *duty *= 1 - towards * (1 - room);  // sideways stays free
}

// Direction to move (robot frame, deg) for the ball, and the duty. The robot faces the goal,
// so "ball in front" means ball and goal in line.
bool chaseBall(const Ball &ball, float *dirDeg, float *duty) {
  if (!ball.seen) return false;
  if (fabsf(ball.angleDeg) <= FRONT_DEG) {
    *dirDeg = ball.angleDeg;
    *duty = ball.closeness > 0.9f ? PUSH_DUTY : CHASE_DUTY;
    return true;
  }
  // Beside or behind: aim past the ball so that the robot ends up behind it. In the blind
  // zone a ball just off the front is touching or nearly: moving at it would push it
  // sideways, and the robot would follow it into a corner. With the distance from the
  // camera, no further past than the tangent to the circle of ORBIT_CM round the ball.
  const float side = ball.angleDeg >= 0 ? 1.0f : -1.0f;
  float past = min(fabsf(ball.angleDeg), 90.0f) * (0.3f + 0.9f * ball.closeness);
  if (ball.blind) past = max(past, BLIND_PAST_DEG);
  if (ball.cm > ORBIT_CM) past = min(past, asinf(ORBIT_CM / ball.cm) / icaro::kDegToRad);
  *dirDeg = ball.angleDeg + side * past;
  *duty = ball.closeness > 0.5f ? ORBIT_DUTY : CHASE_DUTY;
  return true;
}

void loop() {
  while (Serial1.available())
    if (camera.feed(static_cast<uint8_t>(Serial1.read()))) cameraAt = millis();
  const bool cameraFresh = cameraAt > 0 && millis() - cameraAt < CAMERA_FRESH_MS;
  setLed(0, ballInMouth());
  setLed(1, startSignal());
  if (!startSignal()) {  // referee: stop
    stopAll();
    return;
  }
  const float heading = icaro::wrap180(headingDeg());
  icaro::OmniTarget goal = {false, 0, 0}, own = {false, 0, 0};
  const bool goalSeen = goalToward(cameraFresh, -heading, &goal);
  const bool ownSeen = goalToward(cameraFresh, icaro::wrap180(180 - heading), &own);
  const float aimError = goalSeen ? goal.angleDeg : -heading;  // turn until it is 0
  const float turn = constrain(aimError * TURN_GAIN, -TURN_MAX, TURN_MAX);
  const Ball ball = findBall(cameraFresh);
  static unsigned long printed = 0;
  if (DEBUG && millis() - printed >= 250) {
    printed = millis();
    Serial.printf("t=%lu camera=%d ball=%d %.0f deg %.2f (%s) goal=%d %.0f deg %.0f cm\n", millis(), cameraFresh,
                  ball.seen, ball.angleDeg, ball.closeness, ball.fromCamera ? "camera" : "IR", goalSeen,
                  goal.angleDeg, goal.distanceCm);
  }

  if (ownSeen) {
    ownGoal = own;
    ownGoalAt = millis();
  }
  const bool ownKnown = ownGoalAt > 0 && millis() - ownGoalAt < OWN_MEMORY_MS;
  if (ownKnown && !ownSeen && ownGoal.distanceCm < OWN_HIDDEN_CM) {  // too close: back off
    drive(ownGoal.angleDeg + 180, ESCAPE_DUTY, turn);
    return;
  }

  // Lines: away from the white, for a moment (not the own area's line, see above).
  uint16_t line[MAX_SENSORS];
  const int nLine = min(lineCount(), MAX_SENSORS);
  for (int i = 0; i < nLine; i++) line[i] = lineRead(i);
  float away;
  const bool ownAreaNear = ownKnown && ownGoal.distanceCm < OWN_FREE_CM;
  if (!ownAreaNear && icaro::lineEscape(line, lineAngles, nLine, LINE_WHITE, &away)) {
    if (millis() >= escapeUntil) escapeDeg = away;  // first contact: keep this direction
    escapeUntil = millis() + ESCAPE_MS;
  }
  if (millis() < escapeUntil) {
    drive(escapeDeg, ESCAPE_DUTY, turn);
    return;
  }

  const bool inFront = ball.seen && fabsf(ball.angleDeg) <= FRONT_DEG;
  setDribbler(inFront && ball.closeness > DRIBBLE_CLOSENESS ? 1.0f : 0.0f);
  if (ballInMouth() && goalSeen && fabsf(goal.angleDeg) < KICK_AIM_DEG && goal.distanceCm < KICK_MAX_CM &&
      kickerReady()) {
    kick(KICK_POWER);
    if (DEBUG) Serial.printf("t=%lu kick, goal %.0f cm\n", millis(), goal.distanceCm);
  }
  float dirDeg = 0, duty = 0;
  if (!chaseBall(ball, &dirDeg, &duty)) {
    drive(0, 0, turn);  // no ball: keep facing the goal
    return;
  }
  if (goalSeen) slowTowards(goal, SLOW_CM, STOP_CM, dirDeg, &duty);
  if (ownSeen) slowTowards(own, OWN_FREE_CM, OWN_STOP_CM, dirDeg, &duty);
  drive(dirDeg, duty, turn);
}
