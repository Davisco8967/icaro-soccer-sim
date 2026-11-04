// Unit test for libraries/sim_models/ir_ring.h (SPEC §3, §4.2). Built by `make unit`.
#include "sim_models/ir_ring.h"

#include <cassert>
#include <cmath>
#include <cstdio>

using namespace simmodels;

static IrRingParams ring16() {
  IrRingParams p;
  for (int i = 0; i < 16; i++) p.angleDeg.push_back(22.5 * i);
  p.noiseUs = 0;
  return p;
}

static int argmax(const std::vector<uint16_t> &v) {
  int best = 0;
  for (size_t i = 1; i < v.size(); i++)
    if (v[i] > v[best]) best = static_cast<int>(i);
  return best;
}

static void testSteps() {
  // Sharp steps: 200/300/400/500 us at 1, 4, 16, 64 times the threshold.
  assert(irPulseForRatio(0.99, 0) == 0);
  assert(irPulseForRatio(1.0, 0) == 200);
  assert(irPulseForRatio(4.0, 0) == 300);
  assert(irPulseForRatio(16.0, 0) == 400);
  assert(irPulseForRatio(64.0, 0) == 500);
  assert(irPulseForRatio(1000.0, 0) == 500);
  // Soft steps are monotonic and centred on the sharp ones.
  double last = 0;
  for (double x = 0.3; x < 200; x *= 1.05) {
    const double us = irPulseForRatio(x, 1.0);
    assert(us >= last - 1e-9);
    last = us;
  }
  assert(std::fabs(irPulseForRatio(1.0, 1.0) - 100) < 1e-9);  // half of the first group
}

static void testResponse() {
  const IrRingParams p = ring16();
  assert(irResponse(p, 0) == 1);
  assert(std::fabs(irResponse(p, 5) - 0.99) < 1e-12);
  assert(irResponse(p, 90) == 0);
  assert(irResponse(p, 120) == 0);
}

static void testDirectionAndDistance() {
  IrRingParams p = ring16();
  // The sensor facing the ball has the longest pulse, for every sensor direction.
  for (int k = 0; k < 16; k++) {
    const double a = 22.5 * k * 0.017453292519943295;
    const double ball[3] = {0.6 * std::cos(a), 0.6 * std::sin(a), -0.01};
    const std::vector<uint16_t> out = irPulses(p, true, ball, nullptr);
    // Steps make neighbours tie (as on the real ring): the facing one is a maximum.
    assert(out[k] == out[argmax(out)] && out[k] > 0);
    // Sensors facing away see nothing.
    assert(out[(k + 8) % 16] == 0);
  }
  // Straight ahead: longer pulses when closer, none beyond the range.
  p.softness = 0;
  const double d[] = {0.25, 0.6, 1.2, 2.5, 3.5};
  const int want[] = {500, 400, 300, 200, 0};
  for (int i = 0; i < 5; i++) {
    const double ball[3] = {p.radius + d[i], 0, 0};
    assert(irPulses(p, true, ball, nullptr)[0] == want[i]);
  }
  const double ball[3] = {0.5, 0, 0};
  for (uint16_t v : irPulses(p, false, ball, nullptr)) assert(v == 0);
}

static void testNoise() {
  IrRingParams p = ring16();
  p.noiseUs = 5;
  Rng a(3), b(3);
  const double ball[3] = {1.0, 0.2, 0};
  assert(irPulses(p, true, ball, &a) == irPulses(p, true, ball, &b));
  for (uint16_t v : irPulses(p, true, ball, &a)) assert(v <= kIrMaxPulseUs);
}

int main() {
  testSteps();
  testResponse();
  testDirectionAndDistance();
  testNoise();
  std::printf("PASS test_ir_ring\n");
  return 0;
}
