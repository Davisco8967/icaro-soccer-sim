// Unit test for libraries/sim_geom/sim_geom.h. Built and run by `make unit`.
#include "sim_geom/sim_geom.h"

#include <cassert>
#include <cmath>
#include <cstdio>

using namespace simgeom;

static constexpr double kPi = 3.14159265358979323846;

static bool near(double a, double b, double tol = 1e-9) { return std::fabs(a - b) <= tol; }

static void testAxisAngle() {
  const Mat3 r = axisAngle(0, 0, 1, kPi / 2);  // +X -> +Y
  const Box b{{0, 0, 0}, r, {1, 1, 1}};
  const Vec3 w = toWorld(b, {1, 0, 0});
  assert(near(w[0], 0) && near(w[1], 1) && near(w[2], 0));
  const Vec3 l = toLocal(b, w);
  assert(near(l[0], 1) && near(l[1], 0) && near(l[2], 0));
}

static void testAabb() {
  const Box wall{{1.225, 0, 0.11}, identity(), {0.02, 1.82, 0.22}};
  const Aabb a = aabb(wall);
  assert(near(a.lo[0], 1.215) && near(a.hi[0], 1.235));
  assert(near(a.lo[1], -0.91) && near(a.hi[1], 0.91));
  assert(near(a.lo[2], 0) && near(a.hi[2], 0.22));

  // Half a turn about Z keeps the extents.
  const Box turned{{-1.225, 0, 0.11}, axisAngle(0, 0, 1, kPi), {0.02, 1.82, 0.22}};
  const Aabb t = aabb(turned);
  assert(near(t.lo[0], -1.235) && near(t.hi[0], -1.215));
  assert(near(t.lo[1], -0.91) && near(t.hi[1], 0.91));

  // A unit square turned by 45 degrees spans sqrt(2).
  const Aabb d = aabb({{0, 0, 0}, axisAngle(0, 0, 1, kPi / 4), {1, 1, 1}});
  assert(near(d.hi[0] - d.lo[0], std::sqrt(2.0)) && near(d.hi[2] - d.lo[2], 1));
}

static void testTopFaceFlat() {
  const Box b{{0, 0, 0.5}, identity(), {2, 1, 1}};
  assert(near(topFaceHeight(b, 0.9, 0.4), 1));
  assert(std::isnan(topFaceHeight(b, 1.1, 0)));
  // Upside down: the old bottom face is now on top, same height.
  const Box flipped{{0, 0, 0.5}, axisAngle(1, 0, 0, kPi), {2, 1, 1}};
  assert(near(topFaceHeight(flipped, 0, 0), 1));
}

static void testTopFaceWedge() {
  // A wedge like the field's: a slab tilted so its top rises 2 cm over 10 cm
  // towards +Y, top surface through (y = 0.81, z = 0) and (y = 0.91, z = 0.02).
  const double rise = 0.02, base = 0.10, t = 0.02;
  const double a = std::atan2(rise, base);
  const double len = std::hypot(rise, base);
  const Mat3 r = axisAngle(1, 0, 0, a);
  // Middle of the top surface, then half a thickness down along the face normal.
  const double my = 0.91 - base / 2, mz = rise / 2;
  const Box w{{0, my + std::sin(a) * t / 2, mz - std::cos(a) * t / 2}, r, {2.43, len, t}};
  assert(near(topFaceHeight(w, 0, 0.91), rise));
  assert(near(topFaceHeight(w, 1.2, 0.81), 0));
  assert(near(topFaceHeight(w, -1.2, 0.86), rise / 2));
  assert(std::isnan(topFaceHeight(w, 0, 0.80)));
  const Aabb bb = aabb(w);
  assert(bb.hi[2] > rise - 1e-9 && bb.lo[2] < 0);
}

int main() {
  testAxisAngle();
  testAabb();
  testTopFaceFlat();
  testTopFaceWedge();
  std::printf("PASS test_sim_geom\n");
  return 0;
}
