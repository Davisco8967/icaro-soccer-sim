// Optics of the omnidirectional camera (docs/SPEC.md §4.5): a camera looking up at a mirror
// (surface of revolution: cone, hyperbola, sphere, parabola or measured profile) held by a
// transparent tube or cone. Each pixel of the sensor is traced once, when the image size
// is known: lens (field of view, distortion, focus through the aperture), mirror (shape,
// misalignment, finish, dirt), support wall (refraction, Fresnel losses and ghost
// reflections, tint, dirt). The result is a table of world rays per pixel (Lut); the colour
// of each ray comes from what the robot sees around it (cube_env.h). Pure C++, robot frame
// (x forward, y left, z up, metres, radians), deterministic.
#ifndef SIM_MODELS_OMNI_OPTICS_H
#define SIM_MODELS_OMNI_OPTICS_H

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <string>
#include <utility>
#include <vector>

#include "sim_models/noise.h"

namespace simmodels {
namespace omni {

constexpr double kPi = 3.14159265358979323846;

// ---- Vectors -------------------------------------------------------------------------
struct V3 {
  double x = 0, y = 0, z = 0;
};
inline V3 v3(double x, double y, double z) {
  V3 v;
  v.x = x;
  v.y = y;
  v.z = z;
  return v;
}
inline V3 operator+(V3 a, V3 b) { return v3(a.x + b.x, a.y + b.y, a.z + b.z); }
inline V3 operator-(V3 a, V3 b) { return v3(a.x - b.x, a.y - b.y, a.z - b.z); }
inline V3 operator*(V3 a, double k) { return v3(a.x * k, a.y * k, a.z * k); }
inline V3 operator*(double k, V3 a) { return a * k; }
inline double dot(V3 a, V3 b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
inline V3 cross(V3 a, V3 b) { return v3(a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x); }
inline double norm(V3 a) { return std::sqrt(dot(a, a)); }
inline V3 normalized(V3 a) {
  const double n = norm(a);
  return n > 0 ? a * (1 / n) : a;
}
inline V3 reflect(V3 d, V3 n) { return d - n * (2 * dot(d, n)); }

// Orthonormal frame: local coordinates (x, y, z) are origin + x*ex + y*ey + z*ez.
struct Frame {
  V3 origin, ex = v3(1, 0, 0), ey = v3(0, 1, 0), ez = v3(0, 0, 1);
  V3 toLocal(V3 p) const {
    const V3 q = p - origin;
    return v3(dot(q, ex), dot(q, ey), dot(q, ez));
  }
  V3 dirToLocal(V3 d) const { return v3(dot(d, ex), dot(d, ey), dot(d, ez)); }
  V3 toWorld(V3 p) const { return origin + ex * p.x + ey * p.y + ez * p.z; }
  V3 dirToWorld(V3 d) const { return ex * d.x + ey * d.y + ez * d.z; }
};

// Frame at `origin` whose z axis is the robot z axis tilted by `tilt` about the robot y
// axis (positive: the top leans forward), then turned by `yaw` about its own z axis.
inline Frame tiltedFrame(V3 origin, double tilt, double yaw = 0) {
  Frame f;
  f.origin = origin;
  const double ct = std::cos(tilt), st = std::sin(tilt), cy = std::cos(yaw), sy = std::sin(yaw);
  const V3 ex = v3(ct, 0, -st), ey = v3(0, 1, 0), ez = v3(st, 0, ct);
  f.ex = ex * cy + ey * sy;
  f.ey = ey * cy - ex * sy;
  f.ez = ez;
  return f;
}

// Deterministic hash of a few integers, for per-pixel and per-speck randomness.
inline uint64_t hashMix(uint64_t a, uint64_t b = 0, uint64_t c = 0, uint64_t d = 0) {
  uint64_t h = a * 0x9E3779B97F4A7C15ull ^ (b + 0x632BE59BD9B4E019ull);
  h = (h ^ (h >> 31)) * 0xBF58476D1CE4E5B9ull ^ (c * 0x94D049BB133111EBull);
  h = (h ^ (h >> 29)) * 0x9E3779B97F4A7C15ull ^ (d + 0x2545F4914F6CDD1Dull);
  return h ^ (h >> 32);
}
inline double hashUnit(uint64_t h) { return (static_cast<double>(h >> 11) + 0.5) / 9007199254740992.0; }

// ---- Mirror profile ------------------------------------------------------------------
enum class Shape { Cone, Hyperbola, Sphere, Parabola, Profile };

inline bool shapeFromName(const std::string &name, Shape *shape) {
  const std::pair<const char *, Shape> names[] = {{"cono", Shape::Cone},
                                                  {"iperbole", Shape::Hyperbola},
                                                  {"sfera", Shape::Sphere},
                                                  {"parabola", Shape::Parabola},
                                                  {"profilo", Shape::Profile}};
  for (const auto &n : names)
    if (name == n.first) {
      *shape = n.second;
      return true;
    }
  return false;
}

// Height of the mirror surface above its lowest point (the vertex, on the axis) as a
// function of the distance r from the axis. The same formulas build the visible mesh in
// protos/IcaroRobot.proto.
class Profile {
 public:
  Shape shape = Shape::Hyperbola;
  double radius = 0.03;         // outer radius
  double coneHalfAngle = 0.6;   // cone: angle between surface and axis
  double a = 0.02, b = 0.025;   // hyperbola (z + a)^2/a^2 - r^2/b^2 = 1
  double sphereRadius = 0.06;   // sphere
  double parabolaFocus = 0.02;  // parabola z = r^2 / (4 f)
  std::vector<double> pr, pz;   // measured profile: points (r, z), r increasing

  // Checks the parameters and prepares the profile spline. False with a message if wrong.
  bool prepare(std::string *error) {
    auto fail = [error](const std::string &m) {
      if (error) *error = m;
      return false;
    };
    if (!(radius > 0.001 && radius < 0.2)) return fail("mirror radius out of range");
    switch (shape) {
      case Shape::Cone:
        if (!(coneHalfAngle > 0.05 && coneHalfAngle < 1.52)) return fail("cone angle out of range");
        break;
      case Shape::Hyperbola:
        if (!(a > 1e-4 && b > 1e-4)) return fail("hyperbola a and b must be positive");
        break;
      case Shape::Sphere:
        if (!(sphereRadius > radius * 1.0001)) return fail("sphere radius must exceed the mirror radius");
        break;
      case Shape::Parabola:
        if (!(parabolaFocus > 1e-4)) return fail("parabola focus must be positive");
        break;
      case Shape::Profile: {
        if (pr.size() != pz.size() || pr.size() < 2) return fail("profile needs at least 2 points (r, z)");
        for (size_t i = 1; i < pr.size(); i++)
          if (!(pr[i] > pr[i - 1])) return fail("profile r must increase");
        if (pr.front() < 0) return fail("profile r must not be negative");
        radius = std::min(radius, pr.back());
        tangents();
        break;
      }
    }
    return true;
  }

  double rMin() const { return shape == Shape::Profile ? pr.front() : 0; }

  double height(double r) const {
    switch (shape) {
      case Shape::Cone: return r / std::tan(coneHalfAngle);
      case Shape::Hyperbola: return a * (std::sqrt(1 + r * r / (b * b)) - 1);
      case Shape::Sphere: return sphereRadius - std::sqrt(std::max(0.0, sphereRadius * sphereRadius - r * r));
      case Shape::Parabola: return r * r / (4 * parabolaFocus);
      case Shape::Profile: return spline(r, false);
    }
    return 0;
  }

  double slope(double r) const {  // dz/dr
    switch (shape) {
      case Shape::Cone: return 1 / std::tan(coneHalfAngle);
      case Shape::Hyperbola: return a * r / (b * b * std::sqrt(1 + r * r / (b * b)));
      case Shape::Sphere: return r / std::sqrt(std::max(1e-18, sphereRadius * sphereRadius - r * r));
      case Shape::Parabola: return r / (2 * parabolaFocus);
      case Shape::Profile: return spline(r, true);
    }
    return 0;
  }

  double top() const { return height(radius); }
  double bottom() const { return height(rMin()); }

  // Hyperbola only: the lens distance from the vertex that gives a single viewpoint (the
  // lens at the outer focus), a + sqrt(a^2 + b^2).
  double idealDistance() const { return shape == Shape::Hyperbola ? a + std::sqrt(a * a + b * b) : 0; }

 private:
  // Monotone cubic Hermite (Fritsch-Carlson): smooth slope, no overshoot between points.
  void tangents() {
    const size_t n = pr.size();
    std::vector<double> d(n - 1);
    for (size_t i = 0; i + 1 < n; i++) d[i] = (pz[i + 1] - pz[i]) / (pr[i + 1] - pr[i]);
    m_.assign(n, 0);
    m_[0] = d[0];
    m_[n - 1] = d[n - 2];
    for (size_t i = 1; i + 1 < n; i++) m_[i] = d[i - 1] * d[i] <= 0 ? 0 : (d[i - 1] + d[i]) / 2;
    for (size_t i = 0; i + 1 < n; i++) {
      if (d[i] == 0) {
        m_[i] = m_[i + 1] = 0;
        continue;
      }
      const double al = m_[i] / d[i], be = m_[i + 1] / d[i], s = al * al + be * be;
      if (s > 9) {
        const double t = 3 / std::sqrt(s);
        m_[i] = t * al * d[i];
        m_[i + 1] = t * be * d[i];
      }
    }
  }

  double spline(double r, bool derivative) const {
    const size_t n = pr.size();
    size_t i = 0;
    if (r >= pr[n - 1]) i = n - 2;
    else if (r > pr[0]) i = static_cast<size_t>(std::upper_bound(pr.begin(), pr.end(), r) - pr.begin()) - 1;
    const double h = pr[i + 1] - pr[i], t = std::max(0.0, std::min(1.0, (r - pr[i]) / h));
    const double t2 = t * t, t3 = t2 * t;
    if (derivative)
      return ((6 * t2 - 6 * t) * pz[i] + (3 * t2 - 4 * t + 1) * h * m_[i] + (-6 * t2 + 6 * t) * pz[i + 1] +
              (3 * t2 - 2 * t) * h * m_[i + 1]) /
             h;
    return (2 * t3 - 3 * t2 + 1) * pz[i] + (t3 - 2 * t2 + t) * h * m_[i] + (-2 * t3 + 3 * t2) * pz[i + 1] +
           (t3 - t2) * h * m_[i + 1];
  }

  std::vector<double> m_;
};

// ---- Surfaces ------------------------------------------------------------------------
enum class Finish { Polished, Turned, Brushed, Printed, Film };

inline bool finishFromName(const std::string &name, Finish *finish) {
  const std::pair<const char *, Finish> names[] = {{"lucido", Finish::Polished},
                                                   {"tornito", Finish::Turned},
                                                   {"spazzolato", Finish::Brushed},
                                                   {"stampato", Finish::Printed},
                                                   {"pellicola", Finish::Film}};
  for (const auto &n : names)
    if (name == n.first) {
      *finish = n.second;
      return true;
    }
  return false;
}

struct Mirror {
  Profile profile;
  Frame frame;                            // origin at the vertex, ez along the axis (up)
  double reflectance[3] = {0.8, 0.8, 0.8};  // per colour channel, at normal incidence
  double roughness = 0.002;               // rms tilt of the surface normal
  Finish finish = Finish::Turned;
  double ripplePeriod = 2e-4;             // turning feed or layer height
  double rippleDepth = 0;                 // amplitude of the ripple
  double dirt = 0, scratches = 0;         // 0 clean .. 1 very dirty
};

enum class SupportType { Tube, Cone, Pillars, None };

inline bool supportFromName(const std::string &name, SupportType *type) {
  const std::pair<const char *, SupportType> names[] = {{"tubo", SupportType::Tube},
                                                        {"cono", SupportType::Cone},
                                                        {"colonnine", SupportType::Pillars},
                                                        {"nessuno", SupportType::None}};
  for (const auto &n : names)
    if (name == n.first) {
      *type = n.second;
      return true;
    }
  return false;
}

// Transparent wall around the mirror axis: inner radius rBottom at zBottom growing linearly
// to rTop at zTop (equal radii: a tube). Pillars are drawn by the PROTO and seen in the
// scene; here they need nothing.
struct Support {
  SupportType type = SupportType::Tube;
  double axisX = 0, axisY = 0;
  double zBottom = 0.14, zTop = 0.21;
  double rBottom = 0.035, rTop = 0.035;
  double thickness = 0.002;
  double index = 1.49;                         // PMMA; polycarbonate 1.58
  double transmit[3] = {0.985, 0.99, 0.99};    // through one thickness, normal incidence
  double dirt = 0;
  bool wall() const { return type == SupportType::Tube || type == SupportType::Cone; }
  double slopeK() const { return (rTop - rBottom) / (zTop - zBottom); }
};

// Unpolarised Fresnel reflectance from medium n1 into n2 at incidence cosine cosi (> 0).
// 1 for total internal reflection.
inline double fresnel(double cosi, double n1, double n2) {
  const double sint = n1 / n2 * std::sqrt(std::max(0.0, 1 - cosi * cosi));
  if (sint >= 1) return 1;
  const double cost = std::sqrt(1 - sint * sint);
  const double rs = (n1 * cosi - n2 * cost) / (n1 * cosi + n2 * cost);
  const double rp = (n1 * cost - n2 * cosi) / (n1 * cost + n2 * cosi);
  return 0.5 * (rs * rs + rp * rp);
}

// Refraction of unit direction d at a surface with unit normal n facing against d (dot < 0),
// eta = n1/n2. False for total internal reflection.
inline bool refract(V3 d, V3 n, double eta, V3 *out) {
  const double cosi = -dot(d, n);
  const double k = 1 - eta * eta * (1 - cosi * cosi);
  if (k < 0) return false;
  *out = normalized(d * eta + n * (eta * cosi - std::sqrt(k)));
  return true;
}

// Dirt of a surface at local plane coordinates (u, v), 0 clean .. 1: haze, dust specks,
// fingerprint smudges with their ridges, scratches. `radius` bounds where smudges and
// scratches are placed. Deterministic with `seed`.
inline double dirtAt(double u, double v, double amount, double scratches, double radius, uint64_t seed) {
  if (amount <= 0 && scratches <= 0) return 0;
  double d = 0;
  // Dust: at most one speck in each 0.8 mm cell.
  const double cell = 8e-4;
  const long ci = static_cast<long>(std::floor(u / cell)), cj = static_cast<long>(std::floor(v / cell));
  for (long i = ci - 1; i <= ci + 1 && amount > 0; i++)
    for (long j = cj - 1; j <= cj + 1; j++) {
      const uint64_t h = hashMix(seed, static_cast<uint64_t>(i), static_cast<uint64_t>(j), 1);
      if (hashUnit(h) > 0.35 * amount) continue;
      const double cx = (i + hashUnit(hashMix(h, 2))) * cell, cy = (j + hashUnit(hashMix(h, 3))) * cell;
      const double r = (0.04 + 0.16 * hashUnit(hashMix(h, 4))) * 1e-3;
      if ((u - cx) * (u - cx) + (v - cy) * (v - cy) < r * r) d = std::max(d, 0.9);
    }
  // Fingerprints: ellipses with ridges about 0.45 mm apart.
  const int smudges = static_cast<int>(std::lround(amount * 5));
  for (int k = 0; k < smudges; k++) {
    const uint64_t h = hashMix(seed, static_cast<uint64_t>(k), 77, 5);
    const double rr = radius * std::sqrt(hashUnit(hashMix(h, 1))), aa = 2 * kPi * hashUnit(hashMix(h, 2));
    const double cx = rr * std::cos(aa), cy = rr * std::sin(aa);
    const double ea = (3 + 4 * hashUnit(hashMix(h, 3))) * 1e-3, eb = (2 + 2 * hashUnit(hashMix(h, 4))) * 1e-3;
    const double rot = kPi * hashUnit(hashMix(h, 5)), c = std::cos(rot), s = std::sin(rot);
    const double x = (u - cx) * c + (v - cy) * s, y = -(u - cx) * s + (v - cy) * c;
    const double q2 = x * x / (ea * ea) + y * y / (eb * eb);
    if (q2 < 1) {
      const double ridge = std::sin(std::sqrt(x * x + y * y) / 4.5e-4 * kPi);
      d = std::max(d, (1 - q2) * (0.45 + 0.35 * ridge * ridge));
    }
  }
  // Scratches: thin segments.
  const int lines = static_cast<int>(std::lround(scratches * 15));
  for (int k = 0; k < lines; k++) {
    const uint64_t h = hashMix(seed, static_cast<uint64_t>(k), 99, 6);
    const double rr = radius * std::sqrt(hashUnit(hashMix(h, 1))), aa = 2 * kPi * hashUnit(hashMix(h, 2));
    const double cx = rr * std::cos(aa), cy = rr * std::sin(aa);
    const double dir = kPi * hashUnit(hashMix(h, 3)), half = (2 + 6 * hashUnit(hashMix(h, 4))) * 1e-3;
    const double ux = std::cos(dir), uy = std::sin(dir);
    const double along = (u - cx) * ux + (v - cy) * uy, across = -(u - cx) * uy + (v - cy) * ux;
    if (std::fabs(along) < half && std::fabs(across) < 6e-5) d = std::max(d, 0.85);
  }
  return std::min(1.0, d + 0.12 * amount);
}

// ---- Ray intersections ---------------------------------------------------------------
// First intersection of the ray (o, d) (robot frame, d unit) with the mirror, coming from
// the camera side. Returns the distance t (< 0 if none); `local` gets the local hit point.
inline double hitMirror(const Mirror &m, V3 o, V3 d, V3 *local) {
  const Profile &p = m.profile;
  const V3 lo = m.frame.toLocal(o), ld = m.frame.dirToLocal(d);
  const double zLow = p.bottom() - 1e-4, zHigh = p.top() + 1e-4;
  // Part of the ray inside the slab zLow..zHigh and the cylinder r <= radius.
  double t0 = 0, t1 = 1;
  if (std::fabs(ld.z) > 1e-12) {
    double ta = (zLow - lo.z) / ld.z, tb = (zHigh - lo.z) / ld.z;
    if (ta > tb) std::swap(ta, tb);
    t0 = std::max(0.0, ta);
    t1 = tb;
  } else {
    if (lo.z < zLow || lo.z > zHigh) return -1;
    t1 = 1;
  }
  const double A = ld.x * ld.x + ld.y * ld.y, B = 2 * (lo.x * ld.x + lo.y * ld.y),
               C = lo.x * lo.x + lo.y * lo.y - p.radius * p.radius;
  if (A > 1e-15) {
    const double disc = B * B - 4 * A * C;
    if (disc < 0) return -1;
    const double s = std::sqrt(disc);
    t0 = std::max(t0, (-B - s) / (2 * A));
    t1 = std::min(t1, (-B + s) / (2 * A));
  } else if (C > 0) {
    return -1;
  }
  if (t1 <= t0) return -1;
  // March for the first crossing from below the surface (camera side) to above it.
  auto f = [&](double t, bool *valid) {
    const V3 q = lo + ld * t;
    const double r = std::sqrt(q.x * q.x + q.y * q.y);
    *valid = r >= p.rMin() - 1e-12 && r <= p.radius + 1e-12;
    return q.z - p.height(std::min(p.radius, std::max(p.rMin(), r)));
  };
  const int steps = 96;
  bool valid = false;
  double prevT = t0, prevF = f(t0, &valid);
  bool prevValid = valid;
  for (int i = 1; i <= steps; i++) {
    const double t = t0 + (t1 - t0) * i / steps;
    const double ft = f(t, &valid);
    if (valid && prevValid && prevF < 0 && ft >= 0) {
      double a = prevT, b = t, fa = prevF;
      for (int k = 0; k < 60; k++) {
        const double mid = 0.5 * (a + b);
        bool v2 = false;
        const double fm = f(mid, &v2);
        if ((fm < 0) == (fa < 0)) {
          a = mid;
          fa = fm;
        } else {
          b = mid;
        }
      }
      const double th = 0.5 * (a + b);
      *local = lo + ld * th;
      return th;
    }
    prevT = t;
    prevF = ft;
    prevValid = valid;
  }
  return -1;
}

// Unit normal of the mirror at local point q, facing the camera side (down), local frame.
inline V3 mirrorNormalLocal(const Profile &p, V3 q) {
  const double r = std::sqrt(q.x * q.x + q.y * q.y);
  if (r < 1e-9) return v3(0, 0, -1);
  const double s = p.slope(r);
  return normalized(v3(s * q.x / r, s * q.y / r, -1));
}

// First intersection of the ray with the support wall surface (inner surface for
// radialOffset 0, outer for the wall thickness), between zBottom and zTop. Returns t
// (< 0 if none) and the outward normal.
inline double hitWall(const Support &s, V3 o, V3 d, double radialOffset, double minT, V3 *normal) {
  const double k = s.slopeK();
  const double r0 = s.rBottom + radialOffset;
  const double ox = o.x - s.axisX, oy = o.y - s.axisY, oz = o.z - s.zBottom;
  // x^2 + y^2 = (r0 + k z)^2
  const double A = d.x * d.x + d.y * d.y - k * k * d.z * d.z;
  const double B = 2 * (ox * d.x + oy * d.y - k * d.z * (r0 + k * oz));
  const double C = ox * ox + oy * oy - (r0 + k * oz) * (r0 + k * oz);
  double roots[2];
  int n = 0;
  if (std::fabs(A) < 1e-14) {
    if (std::fabs(B) > 1e-14) roots[n++] = -C / B;
  } else {
    const double disc = B * B - 4 * A * C;
    if (disc < 0) return -1;
    const double q = std::sqrt(disc);
    roots[n++] = (-B - q) / (2 * A);
    roots[n++] = (-B + q) / (2 * A);
    if (roots[0] > roots[1]) std::swap(roots[0], roots[1]);
  }
  for (int i = 0; i < n; i++) {
    const double t = roots[i];
    if (t <= minT) continue;
    const double z = oz + t * d.z;
    if (z < 0 || z > s.zTop - s.zBottom) continue;
    if (r0 + k * z <= 0) continue;
    const double x = ox + t * d.x, y = oy + t * d.y, rho = std::sqrt(x * x + y * y);
    if (rho < 1e-12) continue;
    *normal = normalized(v3(x / rho, y / rho, -k));
    return t;
  }
  return -1;
}

// ---- Lens and sensor -----------------------------------------------------------------
struct Lens {
  double hfov = 1.236;  // horizontal field of view over the full native sensor width
  bool fisheye = false;  // equidistant projection instead of rectilinear
  double k1 = 0, k2 = 0;  // radial distortion (Brown), on normalised coordinates
  double focusDistance = 0.08;  // where the lens is focused, along the axis
  double fNumber = 2.0;
  double vignetting = 0.3;  // 0 none .. 1 full cos^4
};

// Size of the sensor and of the image the script asked for.
struct ImageGeometry {
  int nativeW = 640, nativeH = 480;  // full sensor, pixels
  double pixelPitch = 6e-6;          // m
  int width = 320, height = 240;     // image
  double scale = 2;                  // native pixels per image pixel
  double offsetX = 0, offsetY = 0;   // native position of the image's top-left corner
};

// Image geometry for a frame size (w x h, scaled from the full sensor keeping its aspect;
// extra rows or columns cropped at the centre) and an optional window inside it.
inline ImageGeometry imageGeometry(int nativeW, int nativeH, double pitch, int w, int h, int winX = 0, int winY = 0,
                                   int winW = 0, int winH = 0) {
  ImageGeometry g;
  g.nativeW = nativeW;
  g.nativeH = nativeH;
  g.pixelPitch = pitch;
  g.scale = std::min(static_cast<double>(nativeW) / w, static_cast<double>(nativeH) / h);
  const double fx = (nativeW - w * g.scale) / 2, fy = (nativeH - h * g.scale) / 2;
  g.width = winW > 0 ? winW : w;
  g.height = winH > 0 ? winH : h;
  g.offsetX = fx + (winW > 0 ? winX : 0) * g.scale;
  g.offsetY = fy + (winH > 0 ? winY : 0) * g.scale;
  return g;
}

struct Camera {
  Lens lens;
  Frame frame;  // origin at the lens centre; ex = image right, ey = image down, ez = optical axis
  double focalLength(const ImageGeometry &g) const {
    const double halfWidth = g.nativeW * g.pixelPitch / 2;
    return lens.fisheye ? halfWidth / (lens.hfov / 2) : halfWidth / std::tan(lens.hfov / 2);
  }
  // Direction (camera frame) of the ray through the sensor point (x, y) in native pixels.
  V3 rayCamera(const ImageGeometry &g, double x, double y) const {
    const double f = focalLength(g);
    const double xd = (x - g.nativeW / 2.0) * g.pixelPitch / f, yd = (y - g.nativeH / 2.0) * g.pixelPitch / f;
    const double rd = std::sqrt(xd * xd + yd * yd);
    if (rd < 1e-12) return v3(0, 0, 1);
    // Undo the radial distortion: find the undistorted radius ru with ru (1 + k1 ru^2 + k2 ru^4) = rd.
    double ru = rd;
    for (int i = 0; i < 20; i++) {
      const double r2 = ru * ru;
      ru = rd / (1 + lens.k1 * r2 + lens.k2 * r2 * r2);
    }
    if (lens.fisheye) {
      const double th = std::min(ru, kPi * 0.999);
      return v3(std::sin(th) * xd / rd, std::sin(th) * yd / rd, std::cos(th));
    }
    return normalized(v3(xd / rd * ru, yd / rd * ru, 1));
  }
};

// ---- The table of rays ----------------------------------------------------------------
enum PixelKind : uint8_t { kNothing = 0, kMirror = 1, kCap = 2, kWall = 3, kDirect = 4 };

struct LutTap {
  float o[3], d[3], w[3];
};

struct Lut {
  int width = 0, height = 0;
  std::vector<uint32_t> first;   // taps of pixel i: first[i] .. first[i+1]-1; tap first[i] is the chief ray
  std::vector<LutTap> taps;
  std::vector<float> constant;   // rgb added to each pixel (what is not the world: dark cap)
  std::vector<uint8_t> kind;     // PixelKind of the chief ray
  std::vector<float> floorDist;  // chief ray reaches the floor at this distance from the robot centre (< 0: no)
  int tapsPerPixel = 1;          // aperture/roughness samples used
};

struct Assembly {
  Camera camera;
  Mirror mirror;
  Support support;
  double capColor[3] = {0.02, 0.02, 0.02};  // linear rgb of the mount around the mirror top
  uint64_t seed = 1;
};

namespace detail {

struct Emitter {
  Lut *lut;
  void add(V3 o, V3 d, const double w[3]) {
    if (w[0] <= 0 && w[1] <= 0 && w[2] <= 0) return;
    LutTap t;
    t.o[0] = static_cast<float>(o.x);
    t.o[1] = static_cast<float>(o.y);
    t.o[2] = static_cast<float>(o.z);
    t.d[0] = static_cast<float>(d.x);
    t.d[1] = static_cast<float>(d.y);
    t.d[2] = static_cast<float>(d.z);
    for (int c = 0; c < 3; c++) t.w[c] = static_cast<float>(w[c]);
    lut->taps.push_back(t);
  }
};

// Direction perturbed by small angles (a, b) about two axes perpendicular to n.
inline V3 tiltNormal(V3 n, V3 axisA, double a, V3 axisB, double b) { return normalized(n + axisA * a + axisB * b); }

// A ray leaving from inside the support towards the world: transmitted part through the
// wall, ghost part reflected back inside, scatter from the wall's dirt.
inline void throughSupport(const Assembly &as, V3 o, V3 d, const double w[3], bool extras, uint64_t h, Emitter *out,
                           V3 *mainOrigin, V3 *mainDir) {
  const Support &s = as.support;
  *mainOrigin = o;
  *mainDir = d;
  V3 n1;
  const double t1 = s.wall() ? hitWall(s, o, d, 0, 1e-7, &n1) : -1;
  if (t1 < 0) {
    out->add(o, d, w);
    return;
  }
  const V3 p1 = o + d * t1;
  const double cos1 = std::fabs(dot(d, n1));
  const double r1 = fresnel(cos1, 1, s.index);
  V3 inside;
  double tw[3] = {0, 0, 0};
  V3 exitO = p1, exitD = d;
  bool transmitted = refract(d, n1 * -1, 1 / s.index, &inside);
  if (transmitted) {
    V3 n2;
    const double offset = s.thickness * std::sqrt(1 + s.slopeK() * s.slopeK());
    const double t2 = hitWall(s, p1, inside, offset, 1e-9, &n2);
    if (t2 < 0) {
      exitO = p1 + inside * (s.thickness / std::max(0.05, std::fabs(dot(inside, n1))));
      exitD = d;
    } else {
      const V3 p2 = p1 + inside * t2;
      const double cos2 = std::fabs(dot(inside, n2));
      const double r2 = fresnel(cos2, s.index, 1);
      V3 outD;
      if (r2 >= 1 || !refract(inside, n2 * -1, s.index, &outD)) {
        transmitted = false;
      } else {
        const double path = t2 / s.thickness;  // in thicknesses
        const double dirtLoss = 1 - 0.6 * dirtAt(std::atan2(p1.y - s.axisY, p1.x - s.axisX) * s.rBottom, p1.z,
                                                 s.dirt, 0, 0.05, as.seed + 17);
        for (int c = 0; c < 3; c++) tw[c] = w[c] * (1 - r1) * (1 - r2) * std::pow(s.transmit[c], path) * dirtLoss;
        exitO = p2;
        exitD = outD;
      }
    }
  }
  if (transmitted) out->add(exitO, exitD, tw);
  *mainOrigin = exitO;
  *mainDir = exitD;
  if (!extras) return;
  // Ghost: reflected at the inner surface and, after one pass, at the outer one.
  double gw[3];
  const double ghost = transmitted ? r1 + (1 - r1) * (1 - r1) * r1 : 1;
  for (int c = 0; c < 3; c++) gw[c] = w[c] * ghost;
  out->add(p1, reflect(d, n1), gw);
  // Light scattered by the wall's dirt, from a wide cone around the ray.
  if (s.dirt > 0) {
    const double dd = dirtAt(std::atan2(p1.y - s.axisY, p1.x - s.axisX) * s.rBottom, p1.z, s.dirt, 0, 0.05, as.seed + 17);
    if (dd > 0) {
      const V3 a = normalized(cross(exitD, v3(0, 0, 1))), b = cross(exitD, a);
      const double ang = 0.5 * hashUnit(hashMix(h, 41)), rot = 2 * kPi * hashUnit(hashMix(h, 42));
      const V3 sd = normalized(exitD + a * (ang * std::cos(rot)) + b * (ang * std::sin(rot)));
      double sw[3];
      for (int c = 0; c < 3; c++) sw[c] = w[c] * 0.3 * dd;
      out->add(exitO, sd, sw);
    }
  }
}

}  // namespace detail

// Traces one camera ray (from lens point o, direction d) into world rays. `extras`: add the
// ghost and scatter rays (done for one tap per pixel). Returns the pixel kind; *chiefO/D get
// the main world ray.
inline PixelKind traceCameraRay(const Assembly &as, V3 o, V3 d, const double w[3], bool extras, uint64_t h, int level,
                                detail::Emitter *out, double constant[3], V3 *chiefO, V3 *chiefD) {
  const Mirror &m = as.mirror;
  const Support &s = as.support;
  V3 local;
  const double tm = hitMirror(m, o, d, &local);
  V3 nw;
  const double tw = s.wall() ? hitWall(s, o, d, 0, 1e-7, &nw) : -1;
  *chiefO = o;
  *chiefD = d;
  if (tw > 0 && (tm < 0 || tw < tm)) {
    // The camera sees the wall directly: part passes into the world, part is reflected inside.
    const V3 p = o + d * tw;
    const double r = fresnel(std::fabs(dot(d, nw)), 1, s.index);
    double tw3[3];
    for (int c = 0; c < 3; c++) tw3[c] = w[c];
    V3 mo, md;
    detail::throughSupport(as, o, d, tw3, false, h, out, &mo, &md);
    *chiefO = mo;
    *chiefD = md;
    if (level == 0) {
      double rw[3];
      for (int c = 0; c < 3; c++) rw[c] = w[c] * r;
      V3 co, cd;
      traceCameraRay(as, p, reflect(d, nw), rw, false, h, 1, out, constant, &co, &cd);
    }
    return kWall;
  }
  if (tm > 0) {
    const Profile &p = m.profile;
    V3 n = mirrorNormalLocal(p, local);
    const double rr = std::sqrt(local.x * local.x + local.y * local.y);
    const V3 radial = rr > 1e-9 ? v3(local.x / rr, local.y / rr, 0) : v3(1, 0, 0);
    const V3 tangentM = normalized(cross(cross(n, radial), n));  // in the meridional plane
    const V3 tangentA = normalized(cross(n, tangentM));          // around the axis
    Rng rng(hashMix(h, 7));
    const double sg = m.roughness;
    double am = 0, aa = 0;
    switch (m.finish) {
      case Finish::Polished:
        am = sg * rng.gaussian();
        aa = sg * rng.gaussian();
        break;
      case Finish::Turned:  // circular grooves: the normal swings in the meridional plane
        am = 1.5 * sg * rng.gaussian() +
             2 * kPi * m.rippleDepth / m.ripplePeriod * std::cos(2 * kPi * rr / m.ripplePeriod + 6.0 * hashUnit(h));
        aa = 0.2 * sg * rng.gaussian();
        break;
      case Finish::Brushed: {  // straight lines along the local x axis
        const V3 across = normalized(cross(n, v3(1, 0, 0)));
        n = detail::tiltNormal(n, across, 1.5 * sg * rng.gaussian(), cross(n, across), 0.2 * sg * rng.gaussian());
        break;
      }
      case Finish::Printed:  // horizontal layers
        am = sg * rng.gaussian() + 2 * kPi * m.rippleDepth / m.ripplePeriod * std::cos(2 * kPi * local.z / m.ripplePeriod);
        aa = sg * rng.gaussian();
        break;
      case Finish::Film: {  // wrinkles a few millimetres wide
        const double amp = std::max(4 * sg, 0.01);
        const double u = local.x / 3e-3, v = local.y / 3e-3;
        am = amp * std::sin(u * 1.7 + std::sin(v * 1.3) * 2) * std::cos(v * 0.9 + 1.1) + sg * rng.gaussian();
        aa = amp * std::cos(u * 1.1 - v * 1.9) * 0.7 + sg * rng.gaussian();
        break;
      }
    }
    if (am != 0 || aa != 0) n = detail::tiltNormal(n, tangentM, am, tangentA, aa);
    const V3 hit = o + d * tm;
    const V3 nWorld = m.frame.dirToWorld(n);
    const V3 out1 = normalized(reflect(d, nWorld));
    const double dirt = dirtAt(local.x, local.y, m.dirt, m.scratches, p.radius, as.seed + 3);
    double sw[3];
    for (int c = 0; c < 3; c++) sw[c] = w[c] * m.reflectance[c] * (1 - 0.85 * dirt);
    V3 mo, md;
    detail::throughSupport(as, hit, out1, sw, extras, h, out, &mo, &md);
    *chiefO = mo;
    *chiefD = md;
    if (extras && dirt > 0) {  // light scattered by the dirt, from a wide cone
      const V3 a = normalized(cross(out1, v3(0, 0, 1))), b = cross(out1, a);
      const double ang = 0.35 * std::sqrt(hashUnit(hashMix(h, 51))), rot = 2 * kPi * hashUnit(hashMix(h, 52));
      const V3 sd = normalized(out1 + a * (ang * std::cos(rot)) + b * (ang * std::sin(rot)));
      double dw[3];
      for (int c = 0; c < 3; c++) dw[c] = w[c] * m.reflectance[c] * 0.35 * dirt;
      out->add(hit, sd, dw);
    }
    return kMirror;
  }
  // No mirror: the mount around the mirror top, or straight into the world.
  const double zTop = m.frame.origin.z + m.profile.top();
  if (d.z > 1e-9 && s.wall()) {
    const double t = (zTop - o.z) / d.z;
    const V3 q = o + d * t;
    const double rho = std::hypot(q.x - s.axisX, q.y - s.axisY);
    if (t > 0 && rho <= s.rTop) {
      for (int c = 0; c < 3; c++) constant[c] += w[c] * as.capColor[c];
      return kCap;
    }
  }
  out->add(o, d, w);
  return kDirect;
}

// Taps per pixel: one ray if nothing blurs, else samples over the lens aperture and the
// surface roughness.
inline int tapsNeeded(const Assembly &as, const ImageGeometry &g) {
  const Mirror &m = as.mirror;
  const bool rough = m.roughness > 2e-4 || m.rippleDepth > 0 || m.finish == Finish::Film;
  // Defocus: spread of the world rays over the aperture, against one pixel, at a few points.
  const Camera &cam = as.camera;
  const double f = cam.focalLength(g), apertureR = f / (2 * cam.lens.fNumber);
  double worst = 0;
  for (int i = 0; i < 9; i++) {
    const double x = g.offsetX + (0.2 + 0.3 * (i % 3)) * g.width * g.scale;
    const double y = g.offsetY + (0.2 + 0.3 * (i / 3)) * g.height * g.scale;
    const V3 dc = cam.frame.dirToWorld(cam.rayCamera(g, x, y));
    const V3 dn = cam.frame.dirToWorld(cam.rayCamera(g, x + g.scale, y));
    const double cosAxis = std::max(0.05, dot(dc, cam.frame.ez));
    const V3 focus = cam.frame.origin + dc * (cam.lens.focusDistance / cosAxis);
    V3 lc, ln;
    if (hitMirror(m, cam.frame.origin, dc, &lc) < 0 || hitMirror(m, cam.frame.origin, dn, &ln) < 0) continue;
    const V3 r0 = reflect(dc, m.frame.dirToWorld(mirrorNormalLocal(m.profile, lc)));
    const V3 r1 = reflect(dn, m.frame.dirToWorld(mirrorNormalLocal(m.profile, ln)));
    const double pixelAngle = std::acos(std::max(-1.0, std::min(1.0, dot(r0, r1))));
    if (pixelAngle < 1e-9) continue;
    const V3 a = cam.frame.origin + cam.frame.ex * apertureR;
    const V3 da = normalized(focus - a);
    V3 la;
    if (hitMirror(m, a, da, &la) < 0) continue;
    const V3 ra = reflect(da, m.frame.dirToWorld(mirrorNormalLocal(m.profile, la)));
    worst = std::max(worst, std::acos(std::max(-1.0, std::min(1.0, dot(r0, ra)))) / pixelAngle);
  }
  if (!rough && worst < 0.35) return 1;
  return worst > 2.5 ? 8 : 4;
}

// Builds the table of rays for image geometry g.
inline Lut buildLut(const Assembly &as, const ImageGeometry &g) {
  Lut lut;
  lut.width = g.width;
  lut.height = g.height;
  const int n = g.width * g.height;
  lut.first.assign(n + 1, 0);
  lut.constant.assign(3 * n, 0);
  lut.kind.assign(n, kNothing);
  lut.floorDist.assign(n, -1);
  const int taps = tapsNeeded(as, g);
  lut.tapsPerPixel = taps;
  lut.taps.reserve(static_cast<size_t>(n) * (taps + 2));
  detail::Emitter out{&lut};
  const Camera &cam = as.camera;
  const double f = cam.focalLength(g), apertureR = f / (2 * cam.lens.fNumber);
  for (int py = 0; py < g.height; py++) {
    for (int px = 0; px < g.width; px++) {
      const int i = py * g.width + px;
      lut.first[i] = static_cast<uint32_t>(lut.taps.size());
      const double x = g.offsetX + (px + 0.5) * g.scale, y = g.offsetY + (py + 0.5) * g.scale;
      const V3 dcCam = cam.rayCamera(g, x, y);
      const V3 dc = cam.frame.dirToWorld(dcCam);
      const double cos4 = std::pow(std::max(0.0, dcCam.z), 4);
      const double vig = 1 - cam.lens.vignetting * (1 - cos4);
      const double cosAxis = std::max(0.05, dcCam.z);
      const V3 focus = cam.frame.origin + dc * (cam.lens.focusDistance / cosAxis);
      const uint64_t h = hashMix(as.seed, static_cast<uint64_t>(i), 11);
      const double spin = 2 * kPi * hashUnit(hashMix(h, 12));
      double constant[3] = {0, 0, 0};
      for (int k = 0; k < taps; k++) {
        V3 o = cam.frame.origin, d = dc;
        if (taps > 1 && k > 0) {  // aperture sample (k = 0 is the chief ray)
          const double rr = apertureR * std::sqrt((k + 0.5) / taps), aa = spin + k * 2.399963229728653;
          o = cam.frame.origin + cam.frame.ex * (rr * std::cos(aa)) + cam.frame.ey * (rr * std::sin(aa));
          d = normalized(focus - o);
        }
        const double w[3] = {vig / taps, vig / taps, vig / taps};
        V3 co, cd;
        const PixelKind kind = traceCameraRay(as, o, d, w, k == 0, hashMix(h, static_cast<uint64_t>(k)), 0, &out,
                                              constant, &co, &cd);
        if (k == 0) {
          lut.kind[i] = kind;
          if (cd.z < -1e-6 && co.z > 0 && (kind == kMirror || kind == kDirect || kind == kWall)) {
            const V3 floor = co + cd * (-co.z / cd.z);
            lut.floorDist[i] = static_cast<float>(std::hypot(floor.x, floor.y));
          }
        }
      }
      for (int c = 0; c < 3; c++) lut.constant[3 * i + c] = static_cast<float>(constant[c]);
    }
  }
  lut.first[n] = static_cast<uint32_t>(lut.taps.size());
  return lut;
}

// ---- What the image covers ------------------------------------------------------------
struct Coverage {
  double centerX = 0, centerY = 0;       // image of the mirror axis, pixels
  double ringInner = 0, ringOuter = 0;   // mirror ring radii, pixels
  double maxFloor = 0;                   // farthest floor point seen, m
  double pxPerCmAt1m = 0;                // image radius change per cm of floor distance at 1 m
  std::vector<double> isoDistances;      // m
  std::vector<std::vector<std::pair<float, float>>> isoLines;  // pixel polylines per distance
};

inline Coverage coverage(const Lut &lut, const std::vector<double> &distances) {
  Coverage cov;
  cov.isoDistances = distances;
  const int w = lut.width, h = lut.height;
  double sx = 0, sy = 0;
  long count = 0;
  for (int y = 0; y < h; y++)
    for (int x = 0; x < w; x++)
      if (lut.kind[y * w + x] == kMirror) {
        sx += x + 0.5;
        sy += y + 0.5;
        count++;
      }
  if (!count) {
    cov.isoLines.resize(distances.size());
    return cov;
  }
  cov.centerX = sx / count;
  cov.centerY = sy / count;
  double inner = 1e9, outer = 0;
  for (int y = 0; y < h; y++)
    for (int x = 0; x < w; x++) {
      const int i = y * w + x;
      if (lut.kind[i] == kMirror) {
        const double r = std::hypot(x + 0.5 - cov.centerX, y + 0.5 - cov.centerY);
        inner = std::min(inner, r);
        outer = std::max(outer, r);
      }
      if (lut.floorDist[i] > 0 && lut.kind[i] == kMirror) cov.maxFloor = std::max(cov.maxFloor, double(lut.floorDist[i]));
    }
  cov.ringInner = inner;
  cov.ringOuter = outer;
  // Along each direction from the centre: floor distance as a function of the image radius.
  auto floorAt = [&](double fx, double fy) -> double {
    const int x = static_cast<int>(std::floor(fx)), y = static_cast<int>(std::floor(fy));
    if (x < 0 || y < 0 || x >= w || y >= h) return -1;
    const int i = y * w + x;
    return lut.kind[i] == kMirror ? lut.floorDist[i] : -1;
  };
  cov.isoLines.assign(distances.size(), {});
  double slopeSum = 0;
  int slopeCount = 0;
  for (int k = 0; k < 72; k++) {
    const double a = 2 * kPi * k / 72, ca = std::cos(a), sa = std::sin(a);
    double prevR = -1, prevD = -1;
    std::vector<bool> done(distances.size(), false);
    for (double r = 0.5; r < outer + 1; r += 0.5) {
      const double d = floorAt(cov.centerX + r * ca, cov.centerY + r * sa);
      if (d > 0 && prevD > 0) {
        for (size_t j = 0; j < distances.size(); j++) {
          const double t = distances[j];
          if (done[j] || (prevD - t) * (d - t) > 0 || d == prevD) continue;
          const double rr = prevR + (r - prevR) * (t - prevD) / (d - prevD);
          cov.isoLines[j].push_back(std::make_pair(static_cast<float>(cov.centerX + rr * ca),
                                                   static_cast<float>(cov.centerY + rr * sa)));
          done[j] = true;
        }
        if ((prevD - 1) * (d - 1) <= 0 && d != prevD) {
          slopeSum += 0.5 / std::fabs(d - prevD) / 100;  // pixels per cm
          slopeCount++;
        }
      }
      prevR = r;
      prevD = d;
    }
  }
  cov.pxPerCmAt1m = slopeCount ? slopeSum / slopeCount : 0;
  return cov;
}

}  // namespace omni
}  // namespace simmodels

#endif
