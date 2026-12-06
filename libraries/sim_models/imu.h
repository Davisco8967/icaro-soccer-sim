// IMU outputs for the firmware (docs/SPEC.md §1, §4.2): heading in degrees,
// counter-clockwise positive, 0 = heading at start, range [0, 360); yaw drift and
// noise are knobs. Pure C++.
#ifndef SIM_MODELS_IMU_H
#define SIM_MODELS_IMU_H

#include <cmath>

#include "sim_models/noise.h"

namespace simmodels {

constexpr double kRadToDeg = 57.29577951308232;

inline double wrap360(double deg) {
  double w = std::fmod(deg, 360.0);
  if (w < 0) w += 360.0;
  return w >= 360.0 ? 0.0 : w;
}

// Signed difference a - b in (-180, 180].
inline double angleDiffDeg(double a, double b) {
  double d = std::fmod(a - b, 360.0);
  if (d > 180) d -= 360;
  if (d <= -180) d += 360;
  return d;
}

struct ImuParams {
  double headingNoiseDeg = 0.2;   // standard deviation
  double driftDegPerMin = 0.5;    // heading error growing with time
  double gyroNoiseDps = 0.5;      // standard deviation, deg/s
};

// One draw of the heading noise (deg); 0 without a generator or noise.
inline double imuNoiseDeg(const ImuParams &p, Rng *rng) {
  return rng && p.headingNoiseDeg > 0 ? p.headingNoiseDeg * rng->gaussian() : 0.0;
}

// Heading seen by the firmware: true yaw since the reference, plus drift and the noise draw.
inline double imuHeading(const ImuParams &p, double yawRad, double yawRefRad, double seconds, double noiseDeg) {
  return wrap360((yawRad - yawRefRad) * kRadToDeg + p.driftDegPerMin * seconds / 60.0 + noiseDeg);
}

inline double imuHeading(const ImuParams &p, double yawRad, double yawRefRad, double seconds, Rng *rng) {
  return imuHeading(p, yawRad, yawRefRad, seconds, imuNoiseDeg(p, rng));
}

inline double gyroZDps(const ImuParams &p, double rateRadPerS, Rng *rng) {
  double dps = rateRadPerS * kRadToDeg;
  if (rng && p.gyroNoiseDps > 0) dps += p.gyroNoiseDps * rng->gaussian();
  return dps;
}

}  // namespace simmodels

#endif
