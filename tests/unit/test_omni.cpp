// Unit test for libraries/icaro_common/omni.h (SPEC §4.1). Built by `make unit`.
#include "icaro_common/omni.h"

#include <cassert>
#include <cmath>
#include <cstdio>

using namespace icaro;

static bool near(float a, float b, float tol = 1e-5f) { return std::fabs(a - b) <= tol; }

static void testInverse4() {
  const float a[4] = {45, 135, 225, 315};
  float s[4];
  omniInverse(a, 4, 0.085f, 1, 0, 0, s);  // forward
  const float k = std::sqrt(0.5f);
  assert(near(s[0], -k) && near(s[1], -k) && near(s[2], k) && near(s[3], k));
  omniInverse(a, 4, 0.085f, 0, 0, 2, s);  // turn left: all wheels the same
  for (float v : s) assert(near(v, 0.17f));
}

static void testMix() {
  const float a[3] = {60, 180, 300};
  float d[3];
  omniMix(a, 3, 0, 1, 0, 0.5f, d);  // left: wheel at 180 deg is the largest
  assert(near(d[1], -0.5f) && near(d[0], 0.25f) && near(d[2], 0.25f));
  omniMix(a, 3, 0, 0, 0, 0.5f, d);
  for (float v : d) assert(v == 0);
  omniMix(a, 3, 1, 0, 0, 1, d);  // forward: front wheels opposite, rear still
  assert(near(d[0], -1) && near(d[1], 0) && near(d[2], 1));
}

static void testRoundTrip(const float *a, int n) {
  float s[8], vx, vy, w;
  omniInverse(a, n, 0.09f, 0.3f, -0.7f, 1.5f, s);
  assert(omniForward(a, n, 0.09f, s, &vx, &vy, &w));
  assert(near(vx, 0.3f, 1e-4f) && near(vy, -0.7f, 1e-4f) && near(w, 1.5f, 1e-3f));
}

int main() {
  testInverse4();
  testMix();
  const float four[4] = {45, 135, 225, 315}, three[3] = {60, 180, 300}, odd[5] = {10, 80, 170, 250, 300};
  testRoundTrip(four, 4);
  testRoundTrip(three, 3);
  testRoundTrip(odd, 5);
  const float line[3] = {90, 90, 270};  // all wheels roll along X: cannot solve
  float s[3] = {1, 1, 1}, vx, vy, w;
  assert(!omniForward(line, 3, 0.09f, s, &vx, &vy, &w));
  std::printf("PASS test_omni\n");
  return 0;
}
