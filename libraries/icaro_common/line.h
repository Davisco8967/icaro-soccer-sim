// Escape from the white line (docs/SPEC.md §4.2): which way to go when line sensors
// see white.
#ifndef ICARO_COMMON_LINE_H
#define ICARO_COMMON_LINE_H

#include <math.h>
#include <stdint.h>

#include "omni.h"

namespace icaro {

// True if any sensor reads above `threshold`; then *escapeDeg is the direction
// (robot frame, degrees) opposite to the average direction of those sensors.
inline bool lineEscape(const uint16_t *values, const float *angleDeg, int n, uint16_t threshold, float *escapeDeg) {
  float x = 0, y = 0;
  int white = 0;
  for (int i = 0; i < n; i++) {
    if (values[i] <= threshold) continue;
    x += cosf(angleDeg[i] * kDegToRad);
    y += sinf(angleDeg[i] * kDegToRad);
    white++;
  }
  if (white == 0) return false;
  // Sensors all around (robot astride a line): back away from the strongest side,
  // or keep still if there is none.
  *escapeDeg = (fabsf(x) < 1e-3f && fabsf(y) < 1e-3f) ? 180.0f : atan2f(-y, -x) / kDegToRad;
  return true;
}

}  // namespace icaro

#endif
