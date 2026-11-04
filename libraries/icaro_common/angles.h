// Angle helpers in degrees (docs/SPEC.md §1: counter-clockwise positive).
#ifndef ICARO_COMMON_ANGLES_H
#define ICARO_COMMON_ANGLES_H

#include <math.h>

namespace icaro {

// Angle in (-180, 180].
inline float wrap180(float deg) {
  float a = fmodf(deg, 360.0f);
  if (a > 180.0f) a -= 360.0f;
  if (a <= -180.0f) a += 360.0f;
  return a;
}

}  // namespace icaro

#endif
