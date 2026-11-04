// Unit test for libraries/icaro_common (angles, ball, line). Built by `make unit`.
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

int main() {
  testAngles();
  testBall();
  testLine();
  std::printf("PASS test_common\n");
  return 0;
}
