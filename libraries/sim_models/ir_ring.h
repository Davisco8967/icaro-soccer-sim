// Ring of TSSP58038 IR receivers watching the RCJ IR ball (docs/SPEC.md §3, §4.2).
// Pure C++, no Webots.
//
// The ball repeats, every 833 us: 8 carrier cycles at full power, then 4 at 1/4,
// 4 at 1/16 and 4 at 1/64 (25 us per cycle). A TSSP output stays active while it sees
// a group above its threshold, so the pulse lasts 200, 300, 400 or 500 us depending
// on how many groups it sees: a step function of log(intensity). Intensity at a
// sensor = angular response(angle to the ball) / distance^2. The threshold is the
// intensity of the full-power group at `range` metres straight ahead. `softness`
// (octaves of intensity) smooths each step, as real thresholds are not sharp.
#ifndef SIM_MODELS_IR_RING_H
#define SIM_MODELS_IR_RING_H

#include <cmath>
#include <cstdint>
#include <vector>

#include "sim_models/noise.h"

namespace simmodels {

struct IrRingParams {
  std::vector<double> angleDeg;        // sensor i faces outward at this angle (robot frame)
  double radius = 0.09;                // sensors on a circle of this radius, at the ring centre height
  std::vector<double> responseDeg = {0, 10, 20, 30, 40, 50, 60, 70, 80, 90};
  std::vector<double> responseGain = {1, 0.98, 0.95, 0.88, 0.78, 0.65, 0.5, 0.35, 0.18, 0};
  double range = 3.0;                  // m, full-power group just detected straight ahead
  double softness = 1.0;               // octaves; 0 = sharp steps
  double noiseUs = 5;                  // standard deviation added to a non-zero pulse
};

struct IrGroup {
  double power;  // fraction of full power
  double us;     // duration
};
inline const IrGroup kIrGroups[4] = {{1.0, 200}, {0.25, 100}, {1.0 / 16, 100}, {1.0 / 64, 100}};
constexpr double kIrMaxPulseUs = 500;

// Linear interpolation in the response table; 0 beyond its last angle.
inline double irResponse(const IrRingParams &p, double angleDeg) {
  const std::vector<double> &a = p.responseDeg, &g = p.responseGain;
  if (a.empty() || a.size() != g.size() || angleDeg > a.back()) return 0;
  if (angleDeg <= a.front()) return g.front();
  for (size_t i = 1; i < a.size(); i++)
    if (angleDeg <= a[i]) return g[i - 1] + (g[i] - g[i - 1]) * (angleDeg - a[i - 1]) / (a[i] - a[i - 1]);
  return 0;
}

// Fraction of a group detected at intensity/threshold ratio x.
inline double irDetect(double x, double softness) {
  if (x <= 0) return 0;
  const double octaves = std::log2(x);
  if (softness <= 0) return octaves >= 0 ? 1 : 0;
  const double p = 0.5 + octaves / softness;
  return p < 0 ? 0 : (p > 1 ? 1 : p);
}

// Noise-free pulse length (us) for intensity/threshold ratio x.
inline double irPulseForRatio(double x, double softness) {
  double us = 0;
  for (const IrGroup &g : kIrGroups) us += g.us * irDetect(x * g.power, softness);
  return us;
}

// Pulse length of every sensor. `ball` is the ball centre relative to the ring
// centre (robot frame, m); visible = false when no IR reaches the robot.
inline std::vector<uint16_t> irPulses(const IrRingParams &p, bool visible, const double ball[3], Rng *rng) {
  std::vector<uint16_t> out(p.angleDeg.size(), 0);
  if (!visible) return out;
  const double threshold = 1 / (p.range * p.range);
  for (size_t i = 0; i < p.angleDeg.size(); i++) {
    const double a = p.angleDeg[i] * 0.017453292519943295;
    const double fx = std::cos(a), fy = std::sin(a);
    const double v[3] = {ball[0] - p.radius * fx, ball[1] - p.radius * fy, ball[2]};
    const double d = std::fmax(0.01, std::sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2]));
    const double cosAngle = (v[0] * fx + v[1] * fy) / d;
    const double angle = std::acos(cosAngle > 1 ? 1 : (cosAngle < -1 ? -1 : cosAngle)) * 57.29577951308232;
    const double intensity = irResponse(p, angle) / (d * d);
    double us = irPulseForRatio(intensity / threshold, p.softness);
    if (us > 0 && rng && p.noiseUs > 0) us += p.noiseUs * rng->gaussian();
    us = us < 0 ? 0 : (us > kIrMaxPulseUs ? kIrMaxPulseUs : us);
    out[i] = static_cast<uint16_t>(std::lround(us));
  }
  return out;
}

}  // namespace simmodels

#endif
