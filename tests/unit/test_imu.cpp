// Unit test for libraries/sim_models/imu.h (SPEC §1, §4.2). Built by `make unit`.
#include "sim_models/imu.h"

#include <cassert>
#include <cmath>
#include <cstdio>

using namespace simmodels;

static bool near(double a, double b, double tol = 1e-9) { return std::fabs(a - b) <= tol; }

int main() {
  assert(near(wrap360(-90), 270) && near(wrap360(360), 0) && near(wrap360(725), 5));
  assert(near(angleDiffDeg(10, 350), 20) && near(angleDiffDeg(350, 10), -20) && near(angleDiffDeg(180, 0), 180));
  ImuParams quiet;
  quiet.headingNoiseDeg = 0;
  quiet.driftDegPerMin = 0;
  quiet.gyroNoiseDps = 0;
  const double pi = 3.14159265358979323846;
  // Counter-clockwise positive, relative to the reference heading.
  assert(near(imuHeading(quiet, pi / 2, 0, 0, nullptr), 90));
  assert(near(imuHeading(quiet, 0.3, 0.3 + pi / 2, 0, nullptr), 270));
  assert(near(gyroZDps(quiet, -pi, nullptr), -180));
  // Drift grows with time.
  ImuParams drift = quiet;
  drift.driftDegPerMin = 0.5;
  assert(near(imuHeading(drift, 0, 0, 120, nullptr), 1.0));
  // Noise has the requested spread.
  ImuParams noisy = quiet;
  noisy.headingNoiseDeg = 0.2;
  Rng rng(5);
  double sum2 = 0;
  for (int i = 0; i < 20000; i++) {
    const double e = angleDiffDeg(imuHeading(noisy, 1.0, 0, 0, &rng), 1.0 * kRadToDeg);
    sum2 += e * e;
  }
  assert(std::fabs(std::sqrt(sum2 / 20000) - 0.2) < 0.01);
  std::printf("PASS test_imu\n");
  return 0;
}
