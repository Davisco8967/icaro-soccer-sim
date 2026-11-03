// Unit test for libraries/sim_models/noise.h. Built by `make unit`.
#include "sim_models/noise.h"

#include <cassert>
#include <cmath>
#include <cstdio>

int main() {
  simmodels::Rng a(42), b(42), c(43);
  bool differs = false;
  for (int i = 0; i < 100; i++) {
    const double x = a.gaussian();
    assert(x == b.gaussian());  // same seed, same stream
    if (x != c.gaussian()) differs = true;
  }
  assert(differs);
  // Moments of the normal and range of the uniform.
  simmodels::Rng r(7);
  const int n = 200000;
  double sum = 0, sum2 = 0, lo = 1, hi = 0;
  for (int i = 0; i < n; i++) {
    const double g = r.gaussian();
    sum += g;
    sum2 += g * g;
    const double u = r.uniform();
    lo = std::fmin(lo, u);
    hi = std::fmax(hi, u);
  }
  assert(std::fabs(sum / n) < 0.01);
  assert(std::fabs(sum2 / n - 1) < 0.02);
  assert(lo > 0 && hi < 1 && lo < 0.001 && hi > 0.999);
  // Fixed value: the stream must not change between platforms or versions.
  simmodels::Rng fixed(1);
  const unsigned long long first = fixed.next();
  assert(first == 5424204624148110235ull);
  std::printf("PASS test_noise\n");
  return 0;
}
