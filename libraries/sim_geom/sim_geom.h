// Geometry helpers for supervisor tests: boxes placed with the pose that the
// Webots supervisor reports (global position + row-major 3x3 orientation).
// Header only, no Webots headers, unit-tested by `make unit`.
#pragma once

#include <array>
#include <cmath>
#include <limits>

namespace simgeom {

using Vec3 = std::array<double, 3>;
using Mat3 = std::array<double, 9>;  // row-major, like Supervisor::getOrientation()

struct Box {
  Vec3 center;  // world position of the box centre
  Mat3 rot;     // world orientation of the box axes
  Vec3 size;    // full edge lengths along the box axes
};

struct Aabb {
  Vec3 lo, hi;
};

inline Mat3 identity() { return {1, 0, 0, 0, 1, 0, 0, 0, 1}; }

// Rotation of `angle` radians about the axis (ax, ay, az), as in a VRML SFRotation.
inline Mat3 axisAngle(double ax, double ay, double az, double angle) {
  const double n = std::sqrt(ax * ax + ay * ay + az * az);
  ax /= n;
  ay /= n;
  az /= n;
  const double c = std::cos(angle), s = std::sin(angle), t = 1 - c;
  return {t * ax * ax + c,      t * ax * ay - s * az, t * ax * az + s * ay,
          t * ax * ay + s * az, t * ay * ay + c,      t * ay * az - s * ax,
          t * ax * az - s * ay, t * ay * az + s * ax, t * az * az + c};
}

inline Vec3 toWorld(const Box &b, const Vec3 &p) {
  Vec3 w;
  for (int i = 0; i < 3; i++)
    w[i] = b.center[i] + b.rot[3 * i] * p[0] + b.rot[3 * i + 1] * p[1] + b.rot[3 * i + 2] * p[2];
  return w;
}

inline Vec3 toLocal(const Box &b, const Vec3 &w) {
  const Vec3 d = {w[0] - b.center[0], w[1] - b.center[1], w[2] - b.center[2]};
  Vec3 p;
  for (int j = 0; j < 3; j++)
    p[j] = b.rot[j] * d[0] + b.rot[3 + j] * d[1] + b.rot[6 + j] * d[2];
  return p;
}

// World axis-aligned bounding box of an oriented box.
inline Aabb aabb(const Box &b) {
  Aabb a;
  for (int i = 0; i < 3; i++) {
    double e = 0;
    for (int j = 0; j < 3; j++)
      e += std::fabs(b.rot[3 * i + j]) * b.size[j] / 2;
    a.lo[i] = b.center[i] - e;
    a.hi[i] = b.center[i] + e;
  }
  return a;
}

// World height of the box face that points most upwards, above the world point
// (x, y). NaN if (x, y) is outside that face or the face is vertical.
inline double topFaceHeight(const Box &b, double x, double y) {
  int axis = 2;
  double sign = 1, best = -2;
  for (int j = 0; j < 3; j++) {
    const double nz = b.rot[6 + j];  // world z of local axis j
    if (std::fabs(nz) > best) {
      best = std::fabs(nz);
      axis = j;
      sign = nz >= 0 ? 1 : -1;
    }
  }
  const double nan = std::numeric_limits<double>::quiet_NaN();
  const Vec3 n = {sign * b.rot[axis], sign * b.rot[3 + axis], sign * b.rot[6 + axis]};
  if (n[2] < 1e-9)
    return nan;
  const double h = b.size[axis] / 2;
  const Vec3 p0 = {b.center[0] + n[0] * h, b.center[1] + n[1] * h, b.center[2] + n[2] * h};
  const double z = p0[2] - (n[0] * (x - p0[0]) + n[1] * (y - p0[1])) / n[2];
  const Vec3 local = toLocal(b, {x, y, z});
  const double eps = 1e-9;
  for (int j = 0; j < 3; j++)
    if (j != axis && std::fabs(local[j]) > b.size[j] / 2 + eps)
      return nan;
  return z;
}

}  // namespace simgeom
