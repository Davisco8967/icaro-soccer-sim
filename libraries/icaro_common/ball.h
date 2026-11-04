// Ball direction and closeness from the IR ring pulses (docs/SPEC.md §3, §4.2).
#ifndef ICARO_COMMON_BALL_H
#define ICARO_COMMON_BALL_H

#include <math.h>
#include <stdint.h>

#include "omni.h"

namespace icaro {

struct BallReading {
  bool seen;         // at least one sensor sees the ball
  float angleDeg;    // direction in the robot frame, (-180, 180], CCW positive
  float pulseUs;     // longest pulse: about 200 far, 500 very close
};

// Direction = sum of the sensor directions weighted by pulse^2, so that the sensors
// facing the ball count most and a tie between two neighbours falls in between.
inline BallReading ballFromPulses(const uint16_t *pulseUs, const float *angleDeg, int n) {
  BallReading b = {false, 0.0f, 0.0f};
  float x = 0, y = 0;
  for (int i = 0; i < n; i++) {
    if (pulseUs[i] == 0) continue;
    const float w = static_cast<float>(pulseUs[i]) * static_cast<float>(pulseUs[i]);
    x += w * cosf(angleDeg[i] * kDegToRad);
    y += w * sinf(angleDeg[i] * kDegToRad);
    if (pulseUs[i] > b.pulseUs) b.pulseUs = pulseUs[i];
  }
  if (b.pulseUs > 0 && (x != 0 || y != 0)) {
    b.seen = true;
    b.angleDeg = atan2f(y, x) / kDegToRad;
  }
  return b;
}

}  // namespace icaro

#endif
