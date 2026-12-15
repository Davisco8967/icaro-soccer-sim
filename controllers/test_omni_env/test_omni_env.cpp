// test_omni_env: the views around the omni camera's mirror in Webots (docs/SPEC.md §4.5).
// The robot "omni" runs this controller as a supervisor and checks:
// - the 6 cameras and range finders inside the mirror do not see the mirror, the cap or the
//   transparent tube from inside (back faces are not drawn): up = sky, down = the lens;
// - the range finder depth semantics (planar, along the face axis) that CubeEnv assumes;
// - the face pixel mapping of CubeEnv::locate against the ball in the images;
// - the visible mirror mesh of every robot = the C++ profile of its customData (0.1 mm);
// - the whole chain (table of rays + views) puts the ball at the right bearing and radius
//   in the OpenMV image, and the yellow and blue goals on the right sides.
#include <webots/Camera.hpp>
#include <webots/RangeFinder.hpp>

#include <cmath>
#include <cstdio>
#include <string>
#include <vector>

#include "sim_models/cube_env.h"
#include "sim_models/omni_sensor.h"
#include "sim_models/omni_setup.h"
#include "sim_test/sim_test.h"

using simtest::check;
using simtest::fieldOf;
using simtest::info;
using namespace simmodels::omni;

namespace {

constexpr double kBallZ = 0.02135;

struct Views {
  webots::Camera *cam[6];
  webots::RangeFinder *depth[6];
};

double wrapDeg(double a) {
  while (a > 180) a -= 360;
  while (a <= -180) a += 360;
  return a;
}

// World point in the robot frame of `self`.
V3 toRobot(webots::Node *self, V3 p) {
  const double *t = self->getPosition(), *r = self->getOrientation();
  const V3 d = v3(p.x - t[0], p.y - t[1], p.z - t[2]);
  return v3(r[0] * d.x + r[3] * d.y + r[6] * d.z, r[1] * d.x + r[4] * d.y + r[7] * d.z,
            r[2] * d.x + r[5] * d.y + r[8] * d.z);
}

void grab(const Views &v, CubeEnv *env) {
  for (int f = 0; f < 6; f++) {
    env->setColor(f, v.cam[f]->getImage());
    env->setDepth(f, v.depth[f]->getRangeImage());
  }
}

// Colour classes on linear rgb (the scene is lit, so thresholds are relative).
bool isOrange(const float *c) { return c[0] > 0.12f && c[1] > 0.12f * c[0] && c[1] < 0.55f * c[0] && c[2] < 0.12f * c[0]; }
bool isYellow(const float *c) { return c[0] > 0.12f && c[1] > 0.6f * c[0] && c[2] < 0.25f * c[0]; }
bool isBlue(const float *c) { return c[2] > 0.06f && c[2] > 1.8f * c[0] && c[2] > 1.2f * c[1]; }

float linear(unsigned char v) { return static_cast<float>(std::pow(v / 255.0, 2.2)); }

// Linear rgb of the pixel of face image `face` seen in direction d (nearest pixel).
void facePixel(const Views &v, const CubeEnv &env, V3 d, float c[3]) {
  double col, row;
  const int f = env.locate(normalized(d), &col, &row), res = env.resolution();
  const int x = std::max(0, std::min(res - 1, static_cast<int>(std::lround(col))));
  const int y = std::max(0, std::min(res - 1, static_cast<int>(std::lround(row))));
  const unsigned char *p = v.cam[f]->getImage() + 4 * (y * res + x);
  c[0] = linear(p[2]);
  c[1] = linear(p[1]);
  c[2] = linear(p[0]);
}

// Orange pixels of a Webots face image (BGRA): centroid in pixels.
bool orangeOnFace(const unsigned char *bgra, int res, double *cx, double *cy, int *count) {
  double sx = 0, sy = 0;
  int n = 0;
  for (int y = 0; y < res; y++)
    for (int x = 0; x < res; x++) {
      const unsigned char *p = bgra + 4 * (y * res + x);
      const float c[3] = {linear(p[2]), linear(p[1]), linear(p[0])};
      if (isOrange(c)) {
        sx += x;
        sy += y;
        n++;
      }
    }
  *count = n;
  if (n == 0) return false;
  *cx = sx / n;
  *cy = sy / n;
  return true;
}

// Circular mean bearing (degrees, robot frame) of the image pixels of a class, beyond the
// robot's own top (pixels whose ray would reach the floor farther than 0.2 m).
template <class F>
bool classBearing(const Lut &lut, const std::vector<float> &lin, double cx, double cy, F isClass, double *bearing,
                  double *radius, int *count) {
  const int w = lut.width, h = lut.height;
  double sx = 0, sy = 0, sr = 0;
  int n = 0;
  for (int y = 0; y < h; y++)
    for (int x = 0; x < w; x++) {
      if (lut.floorDist[y * w + x] < 0.2f || !isClass(&lin[3 * (y * w + x)])) continue;
      // Image up = robot front, image right = robot left.
      const double fx = cy - y, fy = x - cx, r = std::hypot(fx, fy);
      if (r < 1e-9) continue;
      sx += fx / r;
      sy += fy / r;
      sr += r;
      n++;
    }
  *count = n;
  if (n == 0) return false;
  *bearing = std::atan2(sy, sx) * 180 / kPi;
  *radius = sr / n;
  return true;
}

// Pixel whose chief ray passes nearest to the point p (robot frame): where the optics put it.
void predictedPixel(const Lut &lut, V3 p, double *px, double *py) {
  double best = 1e9;
  for (int i = 0; i < lut.width * lut.height; i++) {
    if (lut.kind[i] != kMirror) continue;
    const LutTap &t = lut.taps[lut.first[i]];
    const V3 o = v3(t.o[0], t.o[1], t.o[2]), d = v3(t.d[0], t.d[1], t.d[2]);
    const V3 off = p - o;
    const double along = dot(off, d);
    if (along <= 0) continue;
    const double miss = norm(off - d * along);
    if (miss < best) {
      best = miss;
      *px = i % lut.width;
      *py = i / lut.width;
    }
  }
}

// Mirror mesh of a robot against the profile of its customData.
void checkMesh(webots::Supervisor &sup, const char *def) {
  webots::Node *robot = sup.getFromDef(def);
  if (!check(robot != nullptr, "no DEF %s", def)) return;
  OmniConfig cfg;
  std::string err;
  const std::string data = fieldOf(robot, "customData")->getSFString();
  if (!check(omniConfigFromParams(simmodels::Params(data), &cfg, &err) && cfg.enabled, "%s: customData: %s", def,
             err.c_str()))
    return;
  webots::Node *coord = robot->getFromProtoDef("OMNI_MIRROR_COORD");
  if (!check(coord != nullptr, "%s: no mirror mesh", def)) return;
  webots::Field *points = coord->getField("point");
  const Profile &p = cfg.assembly.mirror.profile;
  double worst = 0;
  for (int i = 0; i < points->getCount(); i++) {
    const double *q = points->getMFVec3f(i);
    const double r = std::hypot(q[0], q[1]);
    worst = std::fmax(worst, std::fabs(q[2] - p.height(std::fmax(p.rMin(), std::fmin(p.radius, r)))));
  }
  info("%s: mirror mesh %d points, worst %.4f mm from the profile, top %.2f mm", def, points->getCount(), worst * 1000,
       p.top() * 1000);
  check(points->getCount() > 100 && worst < 1e-4, "%s: mirror mesh %.4f mm from the profile", def, worst * 1000);
}

}  // namespace

int main() {
  webots::Supervisor sup;
  const int dt = simtest::stepMs(sup);
  webots::Node *self = sup.getSelf();
  webots::Node *ball = sup.getFromDef("BALL");

  OmniConfig cfg;
  std::string err;
  check(omniConfigFromParams(simmodels::Params(sup.getCustomData()), &cfg, &err) && cfg.enabled,
        "customData of the omni robot: %s", err.c_str());
  const int res = cfg.envResolution;
  Views v;
  for (int f = 0; f < 6; f++) {
    v.cam[f] = sup.getCamera("omni env " + std::to_string(f));
    v.depth[f] = sup.getRangeFinder("omni depth " + std::to_string(f));
    if (!check(v.cam[f] && v.depth[f], "omni views %d missing", f)) return simtest::finish(sup, "test_omni_env");
    v.cam[f]->enable(dt);
    v.depth[f]->enable(dt);
    check(v.cam[f]->getWidth() == res && v.depth[f]->getWidth() == res, "face %d resolution", f);
  }
  simtest::stepFor(sup, 0.3);

  // --- Nothing of the mirror assembly is seen from inside. -----------------------------
  const int mid = res / 2;
  const float *up = v.depth[4]->getRangeImage(), *down = v.depth[5]->getRangeImage();
  const double upDepth = up[mid * res + mid], downDepth = down[mid * res + mid];
  const double lensTop = cfg.assembly.camera.frame.origin.z + 0.001;
  info("depth up %.4f m, down %.4f m (lens top %.4f m below)", upDepth, downDepth, cfg.envCenter.z - lensTop);
  check(!std::isfinite(upDepth) || upDepth >= v.depth[4]->getMaxRange(), "face up sees something at %.4f m", upDepth);
  check(std::fabs(downDepth - (cfg.envCenter.z - lensTop)) < 0.003, "face down sees %.4f m, the lens is at %.4f m",
        downDepth, cfg.envCenter.z - lensTop);
  {
    const unsigned char *img = v.cam[4]->getImage();
    const unsigned char *p = img + 4 * (mid * res + mid);
    info("face up centre rgb %d %d %d", p[2], p[1], p[0]);
    check(p[0] > p[2] && p[2] > 40, "face up does not see the sky: rgb %d %d %d", p[2], p[1], p[0]);
  }
  // Sideways the tube is not seen: the depth is the wall (short wall at x = 1.215 m ahead).
  // A copy: the array getPosition() returns is only valid until the next step, and with
  // R2027a on Windows it is reused, so the balls below were placed around the wrong point.
  const double *selfPos = self->getPosition();
  const double pos[3] = {selfPos[0], selfPos[1], selfPos[2]};
  const double wallAhead = 1.215 - pos[0] - cfg.envCenter.x;
  const double sideDepth = v.depth[0]->getRangeImage()[mid * res + mid];
  info("depth ahead %.4f m, wall at %.4f m", sideDepth, wallAhead);
  check(std::fabs(sideDepth - wallAhead) < 0.02 * wallAhead, "face 0 sees %.4f m, the wall is at %.4f m", sideDepth,
        wallAhead);

  // --- Depth semantics: 25 degrees to the side, on the same wall. -----------------------
  {
    const double tanHalf = std::tan(cfg.envFov / 2), side = std::tan(25 * kPi / 180);
    const double col = (-side / tanHalf + 1) / 2 * res - 0.5;  // 25 deg left = -right
    const int c = static_cast<int>(std::lround(col));
    const double d25 = v.depth[0]->getRangeImage()[mid * res + c];
    const double planar = wallAhead, euclid = wallAhead / std::cos(25 * kPi / 180);
    info("depth at 25 deg %.4f m: planar %.4f, along the ray %.4f", d25, planar, euclid);
    check(std::fabs(d25 - (kRangeFinderPlanar ? planar : euclid)) < 0.02 * euclid,
          "range finder depth %.4f m is not %s (%.4f m)", d25, kRangeFinderPlanar ? "planar" : "along the ray",
          kRangeFinderPlanar ? planar : euclid);
  }

  // --- Face down: the robot's own top plate, the right way round. The world puts a red
  // mark on the left of the plate; the green team disc is behind (its ring: the robot number
  // is in the middle), the stem of the white arrow ahead.
  {
    CubeEnv faces;
    faces.setup(cfg.envCenter, res, cfg.envFov, kRangeFinderPlanar, v.depth[0]->getMaxRange());
    const double plate = 0.1505;
    const struct {
      double x, y;
      const char *what;
      bool (*is)(const float *);
    } marks[] = {
        {-0.033, -0.036, "green team disc behind", [](const float *c) { return c[1] > 1.5f * c[0] && c[1] > 1.5f * c[2]; }},
        {0.035, 0, "white marker ahead", [](const float *c) { return c[0] > 0.3f && c[1] > 0.3f && c[2] > 0.3f; }},
        {0, 0.03, "red mark on the left", [](const float *c) { return c[0] > 2 * c[1] && c[0] > 2 * c[2]; }},
        {0, -0.03, "dark plate on the right", [](const float *c) { return c[0] < 0.15f && c[1] < 0.15f; }},
    };
    for (const auto &m : marks) {
      const V3 d = v3(m.x, m.y, plate) - cfg.envCenter;
      double col, row;
      const int f = faces.locate(normalized(d), &col, &row);
      float c[3];
      facePixel(v, faces, d, c);
      info("face %d at %.3f %.3f: rgb %.2f %.2f %.2f (%s)", f, m.x, m.y, c[0], c[1], c[2], m.what);
      check(f == 5 && m.is(c), "face down: no %s (face %d, rgb %.2f %.2f %.2f)", m.what, f, c[0], c[1], c[2]);
    }
  }

  // --- Meshes of every mirror shape. ----------------------------------------------------
  for (const char *def : {"OMNI", "CONE", "SPHERE", "PARABOLA", "PROFILE"}) checkMesh(sup, def);

  // --- Ball in the faces and in the OpenMV image. ---------------------------------------
  CubeEnv env;
  env.setup(cfg.envCenter, res, cfg.envFov, kRangeFinderPlanar, v.depth[0]->getMaxRange());
  const ImageGeometry g = imageGeometry(640, 480, 6e-6, 320, 240);
  const Lut lut = buildLut(cfg.assembly, g);
  const Coverage cov = coverage(lut, {0.25, 0.5, 1.0});
  info("image: centre %.1f %.1f, ring %.1f..%.1f px, floor seen to %.2f m, %d taps per pixel", cov.centerX,
       cov.centerY, cov.ringInner, cov.ringOuter, cov.maxFloor, lut.tapsPerPixel);
  check(std::fabs(cov.centerX - 159.5) < 3 && std::fabs(cov.centerY - 119.5) < 3, "mirror centre %.1f %.1f",
        cov.centerX, cov.centerY);
  check(cov.maxFloor > 2.5, "floor seen only to %.2f m", cov.maxFloor);
  OmniSensor sensor;
  sensor.setup(SensorParams(), g, 1);
  FrameConditions fc;
  std::vector<float> lin;

  // Nearer than about 0.4 m the body hides part of the ball from the mirror (blind zone).
  const double balls[][2] = {{0.5, 0}, {0.4, 0.4}, {-0.3, 0.5}, {0, -0.6}, {0.55, -0.25}, {-0.7, -0.3}};
  for (const auto &b : balls) {
    simtest::place(ball, pos[0] + b[0], pos[1] + b[1], kBallZ);
    simtest::stepFor(sup, 0.1);
    const double *bw = ball->getPosition();
    const V3 br = toRobot(self, v3(bw[0], bw[1], bw[2]));
    const double truth = std::atan2(br.y, br.x) * 180 / kPi;
    // In the face images: where CubeEnv::locate says.
    double col, row, cx = 0, cy = 0;
    int n;
    const int face = env.locate(normalized(br - cfg.envCenter), &col, &row);
    if (check(orangeOnFace(v.cam[face]->getImage(), res, &cx, &cy, &n), "ball at %.2f %.2f not in face %d", b[0],
              b[1], face))
      check(std::hypot(cx - col, cy - row) < 1.5, "ball at %.2f %.2f: face %d pixel %.1f %.1f, locate %.1f %.1f",
            b[0], b[1], face, cx, cy, col, row);
    // In the OpenMV image.
    grab(v, &env);
    sensor.light(lut, env, fc, 8000, &lin);
    double bearing = 0, radius = 0;
    int count;
    if (!check(classBearing(lut, lin, cov.centerX, cov.centerY, isOrange, &bearing, &radius, &count),
               "ball at %.2f %.2f not in the image", b[0], b[1]))
      continue;
    double px = 0, py = 0;
    predictedPixel(lut, br, &px, &py);
    const double predR = std::hypot(px - cov.centerX, py - cov.centerY);
    info("ball at %.2f %.2f (face %d, %d px): bearing %.1f deg (true %.1f), radius %.1f px (optics %.1f), %d px",
         b[0], b[1], face, n, bearing, truth, radius, predR, count);
    check(std::fabs(wrapDeg(bearing - truth)) < 3, "ball bearing %.1f deg, true %.1f", bearing, truth);
    check(std::fabs(radius - predR) < 2.5, "ball radius %.1f px, optics say %.1f", radius, predR);
  }

  // --- Goals: yellow behind (-x), blue ahead (+x). --------------------------------------
  simtest::place(ball, pos[0] + 0.3, pos[1] - 0.5, kBallZ);
  simtest::stepFor(sup, 0.1);
  grab(v, &env);
  sensor.light(lut, env, fc, 8000, &lin);
  double yb = 0, yr = 0, bb = 0, brad = 0;
  int yn, bn;
  if (check(classBearing(lut, lin, cov.centerX, cov.centerY, isYellow, &yb, &yr, &yn), "no yellow goal"))
    info("yellow goal: bearing %.1f deg, %d px", yb, yn);
  if (check(classBearing(lut, lin, cov.centerX, cov.centerY, isBlue, &bb, &brad, &bn), "no blue goal"))
    info("blue goal: bearing %.1f deg, %d px", bb, bn);
  check(yn > 20 && std::fabs(wrapDeg(yb - 180)) < 6, "yellow goal at %.1f deg, expected 180", yb);
  check(bn > 20 && std::fabs(wrapDeg(bb)) < 6, "blue goal at %.1f deg, expected 0", bb);
  return simtest::finish(sup, "test_omni_env");
}
