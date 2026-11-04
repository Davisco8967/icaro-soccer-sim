// Omni wheel kinematics for N wheels (docs/SPEC.md §4.1). Shared by sketches and
// tests: plain C++ and <math.h>, compiles on the microcontroller too.
//
// Robot frame: +X forward, +Y left, angles in degrees counter-clockwise from +X.
// Wheel i sits at angle a_i, at distance L from the centre, and rolls along the
// tangent (-sin a_i, cos a_i): a positive wheel speed pushes the robot
// counter-clockwise, so all wheels positive = turn left on the spot.
#ifndef ICARO_COMMON_OMNI_H
#define ICARO_COMMON_OMNI_H

#include <math.h>

namespace icaro {

constexpr float kDegToRad = 0.017453292519943295f;

// Surface speed of each wheel (m/s) for body velocity vx, vy (m/s) and turn rate
// w (rad/s). Divide by the wheel radius for rad/s.
inline void omniInverse(const float *angleDeg, int n, float wheelDistance, float vx, float vy, float w,
                        float *wheelSpeed) {
  for (int i = 0; i < n; i++) {
    const float a = angleDeg[i] * kDegToRad;
    wheelSpeed[i] = -sinf(a) * vx + cosf(a) * vy + wheelDistance * w;
  }
}

// Duties for a direction (vx, vy) and a turn term `turn` (same scale as vx, vy,
// i.e. L * w): the largest |duty| becomes maxDuty. All zero gives all zero.
inline void omniMix(const float *angleDeg, int n, float vx, float vy, float turn, float maxDuty,
                    float *duty) {
  float largest = 0;
  for (int i = 0; i < n; i++) {
    const float a = angleDeg[i] * kDegToRad;
    duty[i] = -sinf(a) * vx + cosf(a) * vy + turn;
    if (fabsf(duty[i]) > largest) largest = fabsf(duty[i]);
  }
  const float scale = largest > 1e-6f ? maxDuty / largest : 0;
  for (int i = 0; i < n; i++) duty[i] *= scale;
}

// Body velocity from wheel surface speeds (least squares, needs n >= 3 wheels not
// all on one line). Returns false if the wheel layout cannot be solved.
inline bool omniForward(const float *angleDeg, int n, float wheelDistance, const float *wheelSpeed, float *vx,
                        float *vy, float *w) {
  // Normal equations J^T J x = J^T s, rows of J: (-sin a, cos a, L).
  float m[3][3] = {{0}}, b[3] = {0};
  for (int i = 0; i < n; i++) {
    const float a = angleDeg[i] * kDegToRad;
    const float row[3] = {-sinf(a), cosf(a), wheelDistance};
    for (int r = 0; r < 3; r++) {
      b[r] += row[r] * wheelSpeed[i];
      for (int c = 0; c < 3; c++) m[r][c] += row[r] * row[c];
    }
  }
  const float det = m[0][0] * (m[1][1] * m[2][2] - m[1][2] * m[2][1]) -
                    m[0][1] * (m[1][0] * m[2][2] - m[1][2] * m[2][0]) +
                    m[0][2] * (m[1][0] * m[2][1] - m[1][1] * m[2][0]);
  if (fabsf(det) < 1e-9f) return false;
  float x[3];
  for (int k = 0; k < 3; k++) {  // Cramer's rule
    float t[3][3];
    for (int r = 0; r < 3; r++)
      for (int c = 0; c < 3; c++) t[r][c] = c == k ? b[r] : m[r][c];
    x[k] = (t[0][0] * (t[1][1] * t[2][2] - t[1][2] * t[2][1]) - t[0][1] * (t[1][0] * t[2][2] - t[1][2] * t[2][0]) +
            t[0][2] * (t[1][0] * t[2][1] - t[1][1] * t[2][0])) /
           det;
  }
  *vx = x[0];
  *vy = x[1];
  *w = x[2];
  return true;
}

}  // namespace icaro

#endif
