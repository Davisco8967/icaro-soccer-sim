// Unit test for libraries/icaro_common (angles, ball, line, field, goalie). Built by `make unit`.
#include "icaro_common/icaro_common.h"

#include <cassert>
#include <cmath>
#include <cstdio>

using namespace icaro;

static bool near(float a, float b, float tol = 1e-3f) { return std::fabs(a - b) <= tol; }

static void testAngles() {
  assert(near(wrap180(190), -170) && near(wrap180(-190), 170) && near(wrap180(180), 180) && near(wrap180(720), 0));
}

static void testBall() {
  float a[16];
  for (int i = 0; i < 16; i++) a[i] = 22.5f * i;
  uint16_t p[16] = {0};
  assert(!ballFromPulses(p, a, 16).seen);
  p[4] = 400;  // straight left
  BallReading b = ballFromPulses(p, a, 16);
  assert(b.seen && near(b.angleDeg, 90) && b.pulseUs == 400);
  p[5] = 400;  // tie with the next sensor: in between
  assert(near(ballFromPulses(p, a, 16).angleDeg, 101.25f));
  uint16_t back[16] = {0};
  back[7] = 300;
  back[8] = 500;
  back[9] = 300;  // behind, symmetric
  b = ballFromPulses(back, a, 16);
  assert(near(std::fabs(b.angleDeg), 180) && b.pulseUs == 500);
}

static void testLine() {
  float a[8];
  for (int i = 0; i < 8; i++) a[i] = 45.0f * i;
  uint16_t v[8] = {300, 300, 700, 300, 300, 300, 300, 300};  // white on the left
  float e = 0;
  assert(lineEscape(v, a, 8, 512, &e) && near(e, -90));
  uint16_t front[8] = {700, 700, 300, 300, 300, 300, 300, 700};  // white ahead
  assert(lineEscape(front, a, 8, 512, &e) && near(std::fabs(e), 180));
  uint16_t none[8] = {300, 300, 300, 300, 300, 300, 300, 300};
  assert(!lineEscape(none, a, 8, 512, &e));
}

static void testFieldAxis() {
  const FieldGeometry g;
  Axis a;
  // Centre of the field, facing +X: both sonars see their wall at 1.215 - 0.11 m.
  assert(axisFromPair(g, 110.5f, 110.5f, g.halfLength, 0, nullptr, &a));
  assert(near(a.est, 0) && near(a.lo, 0) && near(a.hi, 0));
  // 0.30 m towards +X.
  assert(axisFromPair(g, 80.5f, 140.5f, g.halfLength, 0, nullptr, &a) && near(a.est, 0.30f));
  // No such sensor: unknown.
  assert(!axisFromPair(g, -1, 110.5f, g.halfLength, 0, nullptr, &a));
  // No echo on one side: the other one alone.
  assert(axisFromPair(g, 300, 140.5f, g.halfLength, 0, nullptr, &a) && near(a.est, 0.30f) && near(a.lo, a.hi));
  assert(!axisFromPair(g, 300, 300, g.halfLength, 0, nullptr, &a));
  // A robot 0.40 m in front shortens the front reading: the interval holds the truth (0.30),
  // the guess is the one nearer to the previous position, else the one nearer to a wall.
  const float previous = 0.29f;
  assert(axisFromPair(g, 40, 140.5f, g.halfLength, 0, &previous, &a));
  assert(near(a.est, 0.30f) && near(a.lo, 0.30f) && near(a.hi, 0.705f));
  assert(axisFromPair(g, 40, 140.5f, g.halfLength, 0, nullptr, &a) && near(a.est, 0.705f));
  // Turned by 30 degrees: the echo comes from 30 - 15 degrees off the perpendicular.
  const float h = 30 * kDegToRad, echo = std::cos(h - g.usHalfAperture), body = g.usOffset * std::cos(h);
  const float d = (g.halfLength - 0.30f - body) / echo * 100, e = (g.halfLength + 0.30f - body) / echo * 100;
  assert(axisFromPair(g, d, e, g.halfLength, 30, nullptr, &a) && near(a.est, 0.30f));
}

static void testFieldPosition() {
  FieldPosition f;
  Axis x, y;
  // Turned too far: the echoes miss the walls.
  assert(!f.update(110.5f, 110.5f, 80, 80, f.maxHeadingDeg + 1, 0, &x, &y));
  assert(f.update(80.5f, 140.5f, 50, 110, 0, 0, &x, &y));
  assert(near(x.est, 0.30f) && near(y.est, 0.30f));  // left wall 0.91 - 0.30 - 0.11 = 0.50 m
  // A robot in front: the last guess (fresh) picks the right sonar...
  assert(f.update(40, 140.5f, 50, 110, 0, 100, &x, &y) && near(x.est, 0.30f));
  // ...a hint moves the last guess (the referee put the robot elsewhere)...
  f.hint(0.69f, 0.30f, 150);
  assert(f.update(40, 140.5f, 50, 110, 0, 200, &x, &y) && near(x.est, 0.705f));
  // ...and an old guess is no hint: the one nearer to a wall.
  f.hint(0.30f, 0.30f, 300);
  assert(f.update(40, 140.5f, 50, 110, 0, 300 + f.freshMs, &x, &y) && near(x.est, 0.705f));
  // No ultrasonic on one side: unknown.
  assert(!f.update(80.5f, 140.5f, -1, 110, 0, 1000, &x, &y));
  // Straight in front of the goals the sonars along X see the backs of the goals (1.149 m).
  const FieldGeometry &g = f.geometry;
  const float gx = -0.75f, gy = 0.10f;
  const float front = (g.goalBack - gx - g.usOffset) * 100, back = (g.goalBack + gx - g.usOffset) * 100;
  const float left = (g.halfWidth - gy - g.usOffset) * 100, right = (g.halfWidth + gy - g.usOffset) * 100;
  assert(f.update(front, back, left, right, 0, 2000, &x, &y));
  assert(near(x.est, gx) && near(x.lo, gx) && near(x.hi, gx) && near(y.est, gy));
  // Turned by 10 degrees: still the backs of the goals.
  const float h = 10 * kDegToRad, body = g.usOffset * std::cos(h);
  assert(f.update((g.goalBack - gx - body) * 100, (g.goalBack + gx - body) * 100, (g.halfWidth - gy - body) * 100,
                  (g.halfWidth + gy - body) * 100, 10, 2100, &x, &y));
  assert(near(x.est, gx, 2e-3f) && near(y.est, gy, 2e-3f));
  // Maybe beside a goal (y up to its side less goalEdge): the walls, the goals only shorten
  // the readings, and the interval holds the true position.
  const float sy = g.goalHalfW - g.goalEdge + 0.01f;
  assert(f.update(front, back, (g.halfWidth - sy - g.usOffset) * 100, (g.halfWidth + sy - g.usOffset) * 100, 0, 2200,
                  &x, &y));
  assert(x.lo < gx - 0.05f && x.hi > gx + 0.05f);
  // Turned more than half the cone: the ray that answers is not square to the goal.
  const float t = 20 * kDegToRad, echo = std::cos(t - g.usHalfAperture), b2 = g.usOffset * std::cos(t);
  assert(f.update((g.halfLength - gx - b2) / echo * 100, (g.halfLength + gx - b2) / echo * 100,
                  (g.halfWidth - gy - b2) / echo * 100, (g.halfWidth + gy - b2) / echo * 100, 20, 2300, &x, &y));
  assert(near(x.est, gx, 2e-3f));
}

static void testFieldLimits() {
  const FieldGeometry g;
  const Axis mid = {0, 0, 0};
  float fx = 1, fy = 0.5f;
  limitMotion(g, mid, mid, true, &fx, &fy);
  assert(near(fx, 1) && near(fy, 0.5f));  // far from everything: untouched
  // Towards the +X wall beside the area: fades out, and past the limit pushed back.
  const float safeX = g.halfLength - g.robotRadius - g.wallMargin;
  const Axis side = {0.6f, 0.6f, 0.6f};
  Axis nearX = {safeX - g.braking / 2, safeX - g.braking / 2, safeX - g.braking / 2};
  fx = 1, fy = 0;
  limitMotion(g, nearX, side, true, &fx, &fy);
  assert(near(fx, 0.5f));
  nearX = {safeX + 0.02f, safeX + 0.02f, safeX + 0.02f};
  fx = 0, fy = 0;
  limitMotion(g, nearX, side, true, &fx, &fy);
  assert(fx < -0.1f);
  // Only the guess pushes back: the far end of the interval only fades the motion.
  nearX = {0.3f, 0.3f, safeX + 0.02f};
  fx = 0, fy = 0;
  limitMotion(g, nearX, side, true, &fx, &fy);
  assert(near(fx, 0));
  // In front of the own area. Keeping out of it (team mate partly inside): the centre stays
  // a radius and a margin out of the area; else it may go partly in.
  const float strictStop = g.areaFront - g.robotRadius - g.areaMargin;
  const Axis inFront = {-strictStop - 0.03f, -strictStop - 0.03f, -strictStop - 0.03f};
  fx = -1, fy = 0;
  limitMotion(g, inFront, mid, true, &fx, &fy);
  assert(fx > 0);
  fx = -1, fy = 0;
  limitMotion(g, inFront, mid, false, &fx, &fy);
  assert(fx < -0.5f);
  // Never completely inside, own area or not: the centre stays short of front + radius.
  const float stop = g.areaFront + g.robotRadius - g.insideMargin;
  for (int s = -1; s <= 1; s += 2) {
    const Axis deep = {s * (stop + 0.02f), s * (stop + 0.02f), s * (stop + 0.02f)};
    fx = s * 1.0f, fy = 0;
    limitMotion(g, deep, mid, false, &fx, &fy);
    assert(s * fx < 0);
  }
  // Beside the area and deeper than its stop: no sliding in sideways.
  const float sideY = g.areaHalfW - g.robotRadius + g.insideMargin;
  const Axis deepX = {stop + 0.1f, stop + 0.1f, stop + 0.1f}, besideY = {sideY + 0.01f, sideY + 0.01f, sideY + 0.01f};
  fx = 0, fy = -1;
  limitMotion(g, deepX, besideY, false, &fx, &fy);
  assert(fy > -0.1f);
  assert(fx < -0.5f);  // held back sideways: away from the area instead
  // In front of the own area, guess short of the stop, worst end past it (a sonar sees a goal
  // post): towards the middle it backs out of the doubt instead of standing still.
  const Axis doubtX = {-(stop - 0.04f), -(stop + 0.06f), -(stop - 0.04f)}, postY = {-0.30f, -0.30f, -0.30f};
  fx = 0, fy = 1;
  limitMotion(g, doubtX, postY, false, &fx, &fy);
  assert(near(fy, 0) && fx > 0.5f);
  fx = 0.5f, fy = -0.5f;  // away from the middle: free
  limitMotion(g, doubtX, postY, false, &fx, &fy);
  assert(near(fx, 0.5f) && near(fy, -0.5f));
  // The line sensors act only near a boundary line, not on the line of an area.
  assert(nearWall(g, 1.1f, 0.6f) && nearWall(g, 0, 0.8f));
  assert(!nearWall(g, 1.1f, 0.2f) && !nearWall(g, 0, 0));
}

static Axis exact(float v) { return Axis{v, v, v}; }

static void testGoalie() {
  Goalie g;
  const GoalieParams &p = g.p;
  // On its spot, ball straight ahead and far: stays.
  GoalieMotion m = g.step(true, exact(p.guardX), exact(0), true, 0, 300);
  assert(!m.clearing && near(m.fx, 0) && near(m.fy, 0));
  // Ball to the left: slides left; to the right: right.
  assert(g.step(true, exact(p.guardX), exact(0), true, 30, 300).fy > 0.5f);
  assert(g.step(true, exact(p.guardX), exact(0), true, -30, 300).fy < -0.5f);
  // On the line between ball and goal: the ball is seen where the robot is seen from the goal.
  const float y = 0.1f, fromGoal = std::atan2(y, p.guardX - p.goalX) / kDegToRad;
  assert(near(g.step(true, exact(p.guardX), exact(y), true, fromGoal, 300).fy, 0));
  // Out in front of the line: back, no faster than maxDepthSpeed; behind it: forward.
  assert(near(g.step(true, exact(-0.5f), exact(0), true, 0, 300).fx, -p.maxDepthSpeed));
  assert(g.step(true, exact(p.guardX - 0.05f), exact(0), true, 0, 300).fx > 0.1f);
  // A blurred position goes by its deepest end: forward, never deeper.
  assert(g.step(true, Axis{p.guardX, p.guardX - 0.07f, p.guardX + 0.07f}, exact(0), true, 0, 300).fx > 0.1f);
  // Past an end of the line: back towards the middle even with the ball farther out.
  m = g.step(true, exact(p.guardX), exact(p.guardHalfW + 0.05f), true, 80, 300);
  assert(near(m.fy, -p.holdGain * 0.05f));
  m = g.step(true, exact(p.guardX), exact(-p.guardHalfW - 0.05f), true, -80, 300);
  assert(near(m.fy, p.holdGain * 0.05f));
  // No ball: to the middle of the line.
  assert(near(g.step(true, exact(p.guardX), exact(0.1f), false, 0, 0).fy, -p.holdGain * 0.1f));
  // No position: sideways by the ball alone, no depth.
  m = g.step(false, exact(0), exact(0), true, 30, 300);
  assert(near(m.fx, 0) && m.fy > 0.5f);
  // Ball close in front: out at it, straight; with hysteresis on the pulse.
  m = g.step(true, exact(p.guardX), exact(0), true, 20, p.clearPulse + 5);
  assert(m.clearing && g.clearing() && near(m.fx, std::cos(20 * kDegToRad)) && near(m.fy, std::sin(20 * kDegToRad)));
  assert(g.step(true, exact(-0.7f), exact(0), true, 20, (p.clearPulse + p.releasePulse) / 2).clearing);
  assert(!g.step(true, exact(-0.7f), exact(0), true, 20, p.releasePulse - 5).clearing);
  // Not for a ball behind or beside, nor beyond clearMaxX; and back once out that far.
  assert(!g.step(true, exact(p.guardX), exact(0), true, 120, 500).clearing);
  assert(!g.step(true, exact(p.clearMaxX + 0.05f), exact(0), true, 0, 500).clearing);
  assert(g.step(true, exact(p.guardX), exact(0), true, 0, 500).clearing);
  assert(!g.step(true, exact(p.clearMaxX + 0.01f), exact(0), true, 0, 500).clearing);
  // The ball lost: back to the line.
  assert(g.step(true, exact(p.guardX), exact(0), true, 0, 500).clearing);
  assert(!g.step(true, exact(p.guardX), exact(0), false, 0, 0).clearing && !g.clearing());
}

int main() {
  testAngles();
  testBall();
  testLine();
  testFieldAxis();
  testFieldPosition();
  testFieldLimits();
  testGoalie();
  std::printf("PASS test_common\n");
  return 0;
}
