// Unit test for libraries/sim_models/omni_optics.h (mirror, support, lens, table of rays).
// Built by `make unit`.
#include "sim_models/omni_optics.h"

#include <cassert>
#include <cmath>
#include <cstdio>

using namespace simmodels::omni;

static bool near(double a, double b, double tol) { return std::fabs(a - b) <= tol; }

// Hyperbolic mirror 6 cm wide with the OpenMV lens at its outer focus, in a plexiglass tube.
static Assembly defaultAssembly(SupportType support = SupportType::Tube) {
  Assembly as;
  const double lensZ = 0.15;
  as.camera.frame.origin = v3(0, 0, lensZ);
  as.camera.frame.ex = v3(0, 1, 0);   // image right: robot left
  as.camera.frame.ey = v3(-1, 0, 0);  // image down: robot back (front at the top)
  as.camera.frame.ez = v3(0, 0, 1);
  as.camera.lens.hfov = 70.8 * kPi / 180;
  as.camera.lens.fNumber = 16;  // sharp everywhere unless a test says otherwise
  as.camera.lens.vignetting = 0;
  Profile &p = as.mirror.profile;
  p.shape = Shape::Hyperbola;
  p.radius = 0.03;
  p.a = 0.02;
  p.b = 0.025;
  std::string err;
  assert(p.prepare(&err));
  as.mirror.frame.origin = v3(0, 0, lensZ + p.idealDistance());
  as.camera.lens.focusDistance = p.idealDistance();
  as.mirror.finish = Finish::Polished;
  as.mirror.roughness = 0;
  for (double &r : as.mirror.reflectance) r = 1;
  as.support.type = support;
  as.support.zBottom = lensZ - 0.002;
  as.support.zTop = as.mirror.frame.origin.z + p.top();
  as.support.rBottom = as.support.rTop = 0.034;
  return as;
}

static ImageGeometry qqvga() { return imageGeometry(640, 480, 6e-6, 160, 120); }

static void testProfiles() {
  Profile p;
  std::string err;
  const Shape shapes[] = {Shape::Cone, Shape::Hyperbola, Shape::Sphere, Shape::Parabola};
  for (Shape s : shapes) {
    p.shape = s;
    assert(p.prepare(&err));
    assert(near(p.height(0), 0, 1e-12));
    for (double r = 0.001; r < 0.029; r += 0.004) {  // slope is the derivative of height
      const double fd = (p.height(r + 1e-7) - p.height(r - 1e-7)) / 2e-7;
      assert(near(p.slope(r), fd, 1e-5 * std::max(1.0, fd)));
      assert(p.height(r) > 0);
    }
  }
  p.shape = Shape::Cone;
  p.coneHalfAngle = kPi / 4;
  assert(p.prepare(&err) && near(p.height(0.02), 0.02, 1e-12));
  // A measured profile goes through its points with a smooth slope.
  p.shape = Shape::Profile;
  p.pr = {0, 0.01, 0.02, 0.03};
  p.pz = {0, 0.002, 0.007, 0.015};
  p.radius = 0.05;
  assert(p.prepare(&err) && near(p.radius, 0.03, 1e-12));
  for (size_t i = 0; i < p.pr.size(); i++) assert(near(p.height(p.pr[i]), p.pz[i], 1e-12));
  for (double r = 0.0005; r < 0.0295; r += 0.001) {
    assert(p.height(r + 0.0005) >= p.height(r));  // monotone like the points
    const double fd = (p.height(r + 1e-7) - p.height(r - 1e-7)) / 2e-7;
    assert(near(p.slope(r), fd, 1e-4));
  }
  p.pr = {0, 0.01, 0.01};
  assert(!p.prepare(&err) && !err.empty());
  Shape s;
  assert(shapeFromName("iperbole", &s) && s == Shape::Hyperbola && !shapeFromName("piramide", &s));
}

// The lens at the outer focus of a hyperbola: every reflected ray points at the inner focus.
static void testSingleViewpoint() {
  Assembly as = defaultAssembly(SupportType::None);
  const ImageGeometry g = qqvga();
  const Lut lut = buildLut(as, g);
  assert(lut.tapsPerPixel == 1);
  const Profile &p = as.mirror.profile;
  const double c = std::sqrt(p.a * p.a + p.b * p.b);
  const V3 focus = as.mirror.frame.origin + v3(0, 0, c - p.a);
  int mirrorPixels = 0;
  for (int i = 0; i < lut.width * lut.height; i += 37) {
    if (lut.kind[i] != kMirror) continue;
    mirrorPixels++;
    const LutTap &t = lut.taps[lut.first[i]];
    const V3 o = v3(t.o[0], t.o[1], t.o[2]), d = v3(t.d[0], t.d[1], t.d[2]);
    const V3 off = focus - o;
    const double miss = norm(off - d * dot(off, d));
    assert(miss < 2e-6);
  }
  assert(mirrorPixels > 200);
}

static void testCoverageAndMisalignment() {
  Assembly as = defaultAssembly(SupportType::None);
  const ImageGeometry g = qqvga();
  const Coverage cov = coverage(buildLut(as, g), {0.25, 0.5, 1.0});
  assert(near(cov.centerX, 80, 0.6) && near(cov.centerY, 60, 0.6));
  assert(cov.maxFloor > 2.0);           // sees the whole field
  assert(cov.ringOuter > 45);            // the mirror nearly fills the image height
  for (const auto &line : cov.isoLines) assert(line.size() > 60);  // a full circle around
  double r[3];
  for (int k = 0; k < 3; k++) {
    double sum = 0;
    for (const auto &pt : cov.isoLines[k]) sum += std::hypot(pt.first - cov.centerX, pt.second - cov.centerY);
    r[k] = sum / cov.isoLines[k].size();
  }
  assert(r[0] < r[1] && r[1] < r[2] && r[2] < cov.ringOuter);  // farther = closer to the rim
  assert(cov.pxPerCmAt1m > 0.02 && cov.pxPerCmAt1m < 2);
  // Mirror 2 mm forward: the ring moves up in the image (the front is at the top), ~3.5 px.
  as.mirror.frame.origin.x += 0.002;
  const Coverage moved = coverage(buildLut(as, g), {0.5});
  assert(moved.centerY < cov.centerY - 2 && moved.centerY > cov.centerY - 5);
  assert(near(moved.centerX, cov.centerX, 0.5));
}

static void testFresnelAndRefraction() {
  assert(near(fresnel(1, 1, 1.49), std::pow(0.49 / 2.49, 2), 1e-9));
  assert(fresnel(0.1, 1, 1.49) > fresnel(0.9, 1, 1.49));  // grazing reflects more
  const double critical = std::asin(1 / 1.49);
  assert(fresnel(std::cos(critical + 0.01), 1.49, 1) == 1);  // total internal reflection
  // At Brewster's angle the p part vanishes: R = Rs / 2.
  const double tb = std::atan(1.49), ci = std::cos(tb), ct = std::cos(std::asin(std::sin(tb) / 1.49));
  const double rs = std::pow((ci - 1.49 * ct) / (ci + 1.49 * ct), 2);
  assert(near(fresnel(ci, 1, 1.49), rs / 2, 1e-9));
  // Snell: sin t = sin i / n.
  const V3 d = normalized(v3(std::sin(0.5), 0, -std::cos(0.5)));
  V3 t;
  assert(refract(d, v3(0, 0, 1), 1 / 1.49, &t));
  assert(near(t.x, std::sin(0.5) / 1.49, 1e-12));
  assert(!refract(normalized(v3(0.9, 0, -0.1)), v3(0, 0, 1), 1.49, &t));
}

static void testTubeGhostsAndLoss() {
  const ImageGeometry g = qqvga();
  Assembly clear = defaultAssembly(SupportType::None), tube = defaultAssembly(SupportType::Tube);
  const Lut a = buildLut(clear, g), b = buildLut(tube, g);
  int ghosts = 0, checked = 0;
  for (int i = 0; i < a.width * a.height; i++) {
    if (a.kind[i] != kMirror || b.kind[i] != kMirror) continue;
    const LutTap &ta = a.taps[a.first[i]], &tb = b.taps[b.first[i]];
    if (b.first[i + 1] - b.first[i] < 2) continue;  // the ray left above the tube
    if (ta.d[2] < -0.64) {  // steeper than 40 degrees: grazing on the wall, more is reflected
      assert(b.taps[b.first[i]].w[0] < 0.92 * ta.w[0]);
      continue;
    }
    checked++;
    // Through 2 mm of plexiglass: about 9% lost, the direction is kept.
    assert(tb.w[0] < 0.95 * ta.w[0] && tb.w[0] > 0.85 * ta.w[0]);
    const double dotDir = ta.d[0] * tb.d[0] + ta.d[1] * tb.d[1] + ta.d[2] * tb.d[2];
    assert(dotDir > 0.99999);
    const LutTap &ghost = b.taps[b.first[i] + 1];
    if (ghost.w[0] > 0.02 && ghost.w[0] < 0.2) ghosts++;
  }
  assert(checked > 1000 && ghosts == checked);
}

static void testDirt() {
  assert(dirtAt(0.001, 0.002, 0, 0, 0.03, 1) == 0);
  double prev = 0;
  for (double amount : {0.2, 0.5, 0.9}) {
    double sum = 0;
    for (int i = 0; i < 200; i++)
      for (int j = 0; j < 200; j++) sum += dirtAt(-0.03 + i * 3e-4, -0.03 + j * 3e-4, amount, 0, 0.03, 5);
    const double mean = sum / 40000;
    assert(mean > prev);
    prev = mean;
  }
  assert(dirtAt(0.004, -0.007, 0.6, 0.5, 0.03, 9) == dirtAt(0.004, -0.007, 0.6, 0.5, 0.03, 9));
  // A dirty mirror reflects less: mean weight of the chief taps drops.
  const ImageGeometry g = qqvga();
  Assembly clean = defaultAssembly(SupportType::None), dirty = clean;
  dirty.mirror.dirt = 0.8;
  dirty.mirror.scratches = 0.5;
  const Lut a = buildLut(clean, g), b = buildLut(dirty, g);
  double wa = 0, wb = 0;
  for (int i = 0; i < a.width * a.height; i++)
    if (a.kind[i] == kMirror) {
      wa += a.taps[a.first[i]].w[1];
      wb += b.taps[b.first[i]].w[1];
    }
  assert(wb < 0.92 * wa && wb > 0.4 * wa);
}

static void testTapsAndFinish() {
  const ImageGeometry g = qqvga();
  Assembly as = defaultAssembly(SupportType::None);
  assert(tapsNeeded(as, g) == 1);
  as.mirror.roughness = 0.01;
  assert(tapsNeeded(as, g) >= 4);
  as.mirror.roughness = 0;
  as.camera.lens.fNumber = 1.2;
  as.camera.lens.focusDistance = 0.5;  // badly focused
  assert(tapsNeeded(as, g) >= 4);
  // Turned finish blurs along the radius more than around the axis.
  Assembly t = defaultAssembly(SupportType::None);
  t.mirror.finish = Finish::Turned;
  t.mirror.roughness = 0.01;
  const Lut lut = buildLut(t, g);
  assert(lut.tapsPerPixel >= 4);
  double radialSpread = 0, tangentialSpread = 0;
  int n = 0;
  for (int i = 0; i < lut.width * lut.height; i += 13) {
    if (lut.kind[i] != kMirror || lut.first[i + 1] - lut.first[i] < 4) continue;
    const LutTap &c = lut.taps[lut.first[i]];
    const V3 d0 = v3(c.d[0], c.d[1], c.d[2]);
    const V3 radial = normalized(v3(d0.x, d0.y, 0)), around = v3(-radial.y, radial.x, 0);
    for (uint32_t k = lut.first[i] + 1; k < lut.first[i] + 4; k++) {
      const V3 d = v3(lut.taps[k].d[0], lut.taps[k].d[1], lut.taps[k].d[2]);
      radialSpread += std::fabs(d.z - d0.z);
      tangentialSpread += std::fabs(dot(d - d0, around));
    }
    n++;
  }
  assert(n > 100 && radialSpread > 2 * tangentialSpread);
}

static void testLens() {
  Camera cam;
  cam.frame.ex = v3(1, 0, 0);
  cam.frame.ey = v3(0, 1, 0);
  cam.frame.ez = v3(0, 0, 1);
  cam.lens.hfov = kPi / 2;
  const ImageGeometry g = imageGeometry(640, 480, 6e-6, 320, 240);
  V3 d = cam.rayCamera(g, 640, 240);  // right edge of the sensor: 45 degrees
  assert(near(std::atan2(d.x, d.z), kPi / 4, 1e-9));
  cam.lens.k1 = -0.2;  // barrel: the edge of the image sees farther out
  d = cam.rayCamera(g, 640, 240);
  assert(std::atan2(d.x, d.z) > kPi / 4 + 0.05);
  cam.lens.k1 = 0;
  cam.lens.fisheye = true;
  cam.lens.hfov = kPi;  // 180 degrees across the width
  d = cam.rayCamera(g, 640, 240);
  assert(near(std::atan2(d.x, d.z), kPi / 2, 1e-9));
  // QVGA and a window inside it.
  const ImageGeometry w = imageGeometry(640, 480, 6e-6, 320, 240, 40, 0, 240, 240);
  assert(w.width == 240 && w.height == 240 && near(w.offsetX, 80, 1e-12) && near(w.scale, 2, 1e-12));
  const ImageGeometry wide = imageGeometry(640, 480, 6e-6, 240, 160);  // 3:2, rows cropped
  assert(near(wide.scale, 640.0 / 240, 1e-12) && near(wide.offsetY, (480 - 160 * wide.scale) / 2, 1e-9));
}

int main() {
  testProfiles();
  testSingleViewpoint();
  testCoverageAndMisalignment();
  testFresnelAndRefraction();
  testTubeGhostsAndLoss();
  testDirt();
  testTapsAndFinish();
  testLens();
  std::printf("PASS test_omni_optics\n");
  return 0;
}
