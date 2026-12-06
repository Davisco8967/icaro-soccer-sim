// test_rules_robot: robot size, mass and colour against the 2026 rules
// (docs/SPEC.md §4, docs/regolamento/rules.adoc):
// - fits in a cylinder of diameter 22.0 cm centred on the robot, height <= 22.0 cm;
// - mass <= 1500 g (sum of every Physics node);
// - ball-capturing zone <= 1.5 cm: the ball, stopped by the kicker plate, enters the convex
//   hull of the robot (seen from above) by 15 mm at most (docs/ROADMAP.md fase 18);
// - body colour not orange, yellow or blue;
// - a warning (WARN, not a failure) for LEDs in red or orange: the rules 2026 make teams
//   cover red lights that the cameras of the opponents may take for the ball.
// Walks every Solid of each robot (joints included) and samples the surface of every
// bounding object in world coordinates, so whatever the PROTO builds is measured.
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <string>
#include <utility>
#include <vector>

#include "sim_geom/sim_geom.h"
#include "sim_test/sim_test.h"

using simtest::check;
using simtest::fieldOf;
using simtest::info;
using webots::Node;
using webots::Supervisor;

namespace {

constexpr double kPi = 3.14159265358979323846;
constexpr double kMaxDiameter = 0.22;
constexpr double kMaxHeight = 0.22;
constexpr double kMaxMass = 1.5;
constexpr double kMaxCapture = 0.015;  // rules 2026, Soccer Infrared
constexpr int kSamples = 72;  // points per circle: 0.1 mm error on a 22 cm circle

struct Pose {
  simgeom::Vec3 t{0, 0, 0};
  simgeom::Mat3 r = simgeom::identity();
  simgeom::Vec3 apply(const simgeom::Vec3 &p) const {
    simgeom::Vec3 o;
    for (int i = 0; i < 3; i++) o[i] = t[i] + r[3 * i] * p[0] + r[3 * i + 1] * p[1] + r[3 * i + 2] * p[2];
    return o;
  }
  Pose then(const simgeom::Vec3 &dt, const simgeom::Mat3 &dr) const {
    Pose o;
    o.t = apply(dt);
    for (int i = 0; i < 3; i++)
      for (int j = 0; j < 3; j++) {
        o.r[3 * i + j] = 0;
        for (int k = 0; k < 3; k++) o.r[3 * i + j] += r[3 * i + k] * dr[3 * k + j];
      }
    return o;
  }
};

struct Extent {
  double cx = 0, cy = 0;  // robot axis
  double fx = 1, fy = 0;  // forward direction of the robot (+X of IcaroRobot) on the floor
  double radius = 0, zmin = 1e9, zmax = -1e9;
  double mass = 0;
  int solids = 0, shapes = 0;
  bool unknownMass = false;
  std::vector<std::string> unsupported;
  std::vector<std::pair<double, double>> plan;  // every point, robot frame, seen from above
  bool inPlate = false;      // sampling the kicker plate
  double plateFront = -1e9;  // forward face of the kicker plate (robot frame x)
  void add(const simgeom::Vec3 &p) {
    radius = std::fmax(radius, simtest::norm2(p[0] - cx, p[1] - cy));
    zmin = std::fmin(zmin, p[2]);
    zmax = std::fmax(zmax, p[2]);
    const double x = (p[0] - cx) * fx + (p[1] - cy) * fy, y = -(p[0] - cx) * fy + (p[1] - cy) * fx;
    plan.emplace_back(x, y);
    if (inPlate) plateFront = std::fmax(plateFront, x);
  }
};

double cross(const std::pair<double, double> &o, const std::pair<double, double> &a,
             const std::pair<double, double> &b) {
  return (a.first - o.first) * (b.second - o.second) - (a.second - o.second) * (b.first - o.first);
}

// Where the convex hull of the points crosses the forward axis (y = 0, x > 0): the straight
// edge of the rules, laid on the protruding points in front of the mouth.
double hullFront(std::vector<std::pair<double, double>> pts) {
  std::sort(pts.begin(), pts.end());
  pts.erase(std::unique(pts.begin(), pts.end()), pts.end());
  if (pts.size() < 3) return 0;
  std::vector<std::pair<double, double>> hull(2 * pts.size());
  size_t k = 0;
  for (size_t i = 0; i < pts.size(); i++) {  // Andrew's monotone chain
    while (k >= 2 && cross(hull[k - 2], hull[k - 1], pts[i]) <= 0) k--;
    hull[k++] = pts[i];
  }
  for (size_t i = pts.size() - 1, t = k + 1; i > 0; i--) {
    while (k >= t && cross(hull[k - 2], hull[k - 1], pts[i - 1]) <= 0) k--;
    hull[k++] = pts[i - 1];
  }
  hull.resize(k - 1);
  double front = -1e9;
  for (size_t i = 0; i < hull.size(); i++) {
    const auto &a = hull[i], &b = hull[(i + 1) % hull.size()];
    if ((a.second > 0) == (b.second > 0) || a.second == b.second) continue;
    front = std::fmax(front, a.first + (0 - a.second) * (b.first - a.first) / (b.second - a.second));
  }
  return front;
}

Pose localPose(Node *n) {
  Pose p;
  if (webots::Field *t = fieldOf(n, "translation")) {
    const double *v = t->getSFVec3f();
    p.t = {v[0], v[1], v[2]};
  }
  if (webots::Field *r = fieldOf(n, "rotation")) {
    const double *v = r->getSFRotation();
    p.r = simgeom::axisAngle(v[0], v[1], v[2], v[3]);
  }
  return p;
}

// Samples the surface of a bounding geometry.
void addGeometry(Node *g, const Pose &pose, Extent &e) {
  const std::string type = g->getTypeName();
  e.shapes++;
  if (type == "Cylinder" || type == "Capsule") {
    const double r = fieldOf(g, "radius")->getSFFloat();
    const double h = fieldOf(g, "height")->getSFFloat();
    const double cap = type == "Capsule" ? r : 0;
    for (int i = 0; i < kSamples; i++) {
      const double a = 2 * kPi * i / kSamples;
      for (double z : {-h / 2 - cap, h / 2 + cap}) {
        const double rr = cap > 0 ? 0 : r;  // capsule ends are points on the axis
        e.add(pose.apply({rr * std::cos(a), rr * std::sin(a), z}));
      }
      if (cap > 0)
        for (double z : {-h / 2, h / 2}) e.add(pose.apply({r * std::cos(a), r * std::sin(a), z}));
    }
  } else if (type == "Box") {
    const double *s = fieldOf(g, "size")->getSFVec3f();
    for (int i = 0; i < 8; i++)
      e.add(pose.apply({(i & 1 ? 0.5 : -0.5) * s[0], (i & 2 ? 0.5 : -0.5) * s[1], (i & 4 ? 0.5 : -0.5) * s[2]}));
  } else if (type == "Sphere") {
    const double r = fieldOf(g, "radius")->getSFFloat();
    const simgeom::Vec3 c = pose.apply({0, 0, 0});
    for (int i = 0; i < kSamples; i++) {
      const double a = 2 * kPi * i / kSamples;
      e.add({c[0] + r * std::cos(a), c[1] + r * std::sin(a), c[2]});
    }
    e.add({c[0], c[1], c[2] + r});
    e.add({c[0], c[1], c[2] - r});
  } else {
    e.unsupported.push_back(type);
  }
}

// Walks a boundingObject tree (Pose, Group, Shape, geometries).
void addBounding(Node *n, const Pose &pose, Extent &e) {
  if (!n) return;
  const std::string type = n->getTypeName();
  if (type == "Pose" || type == "Transform") {
    const Pose p = localPose(n);
    const Pose next = pose.then(p.t, p.r);
    webots::Field *children = fieldOf(n, "children");
    for (int i = 0; children && i < children->getCount(); i++) addBounding(children->getMFNode(i), next, e);
  } else if (type == "Group") {
    webots::Field *children = fieldOf(n, "children");
    for (int i = 0; children && i < children->getCount(); i++) addBounding(children->getMFNode(i), pose, e);
  } else if (type == "Shape") {
    addBounding(simtest::nodeIn(n, "geometry"), pose, e);
  } else {
    addGeometry(n, pose, e);
  }
}

bool isSolid(Node *n) {
  // Every device and Robot derives from Solid and has these fields.
  return fieldOf(n, "boundingObject") != nullptr && fieldOf(n, "physics") != nullptr;
}

void walk(Node *n, Extent &e) {
  if (!n) return;
  if (isSolid(n)) {
    e.solids++;
    webots::Field *name = fieldOf(n, "name");
    e.inPlate = name && name->getSFString() == "kicker plate";
    Pose world;
    const double *p = n->getPosition();
    const double *r = n->getOrientation();
    world.t = {p[0], p[1], p[2]};
    for (int i = 0; i < 9; i++) world.r[i] = r[i];
    addBounding(simtest::nodeIn(n, "boundingObject"), world, e);
    e.inPlate = false;
    if (Node *physics = simtest::nodeIn(n, "physics")) {
      const double m = fieldOf(physics, "mass")->getSFFloat();
      if (fieldOf(physics, "density")->getSFFloat() >= 0 || m <= 0)
        e.unknownMass = true;
      else
        e.mass += m;
    }
  }
  for (const char *name : {"children", "endPoint", "device"}) {
    webots::Field *f = fieldOf(n, name);
    if (!f) continue;
    if (f->getType() == webots::Field::SF_NODE)
      walk(f->getSFNode(), e);
    else if (f->getType() == webots::Field::MF_NODE)
      for (int i = 0; i < f->getCount(); i++) walk(f->getMFNode(i), e);
  }
}

// Hue in degrees and saturation of an RGB colour.
void hueSat(const double *c, double *hue, double *sat) {
  const double mx = std::fmax(c[0], std::fmax(c[1], c[2])), mn = std::fmin(c[0], std::fmin(c[1], c[2]));
  *sat = mx > 0 ? (mx - mn) / mx : 0;
  if (mx - mn < 1e-9) {
    *hue = 0;
    return;
  }
  double h;
  if (mx == c[0])
    h = std::fmod((c[1] - c[2]) / (mx - mn), 6.0);
  else if (mx == c[1])
    h = (c[2] - c[0]) / (mx - mn) + 2;
  else
    h = (c[0] - c[1]) / (mx - mn) + 4;
  *hue = std::fmod(h * 60 + 360, 360);
}

void checkRobot(Supervisor &sup, const char *def) {
  Node *robot = sup.getFromDef(def);
  if (!check(robot != nullptr, "no DEF %s", def)) return;
  Extent e;
  const double *p = robot->getPosition();
  const double *o = robot->getOrientation();
  e.cx = p[0];
  e.cy = p[1];
  const double f = simtest::norm2(o[0], o[3]);
  e.fx = o[0] / f;
  e.fy = o[3] / f;
  walk(robot, e);
  const double diameter = 2 * e.radius, height = e.zmax - e.zmin;
  const double capture = hullFront(e.plan) - e.plateFront;
  info("%s: %d solids, %d bounding shapes, diameter %.4f m, height %.4f m, mass %.4f kg, capture zone %.4f m", def,
       e.solids, e.shapes, diameter, height, e.mass, capture);
  check(e.solids > 1 && e.shapes > 1, "%s: no bounding objects found", def);
  check(e.unsupported.empty(), "%s: bounding geometry %s not measured", def,
        e.unsupported.empty() ? "" : e.unsupported[0].c_str());
  check(diameter <= kMaxDiameter, "%s: diameter %.4f m, rules <= %.2f m", def, diameter, kMaxDiameter);
  check(height <= kMaxHeight, "%s: height %.4f m, rules <= %.2f m", def, height, kMaxHeight);
  check(!e.unknownMass, "%s: every Physics node needs an explicit mass (density -1)", def);
  check(e.mass <= kMaxMass, "%s: mass %.4f kg, rules <= %.1f kg", def, e.mass, kMaxMass);
  check(e.plateFront > -1e8, "%s: no kicker plate: capture zone not measured", def);
  check(capture <= kMaxCapture + 1e-4, "%s: capture zone %.1f mm (the ball enters the convex hull), rules <= %.0f mm",
        def, capture * 1000, kMaxCapture * 1000);
  const double declared = fieldOf(robot, "mass")->getSFFloat();
  check(std::fabs(e.mass - declared) < 1e-6, "%s: Physics masses add up to %.4f kg, field mass %.4f kg", def,
        e.mass, declared);
  // Rules: robots must not be orange, yellow or blue (colours of the ball and the goals).
  const double *c = fieldOf(robot, "bodyColor")->getSFColor();
  double hue, sat;
  hueSat(c, &hue, &sat);
  const bool forbidden = sat > 0.3 && ((hue >= 15 && hue <= 70) || (hue >= 190 && hue <= 260));
  check(!forbidden, "%s: body colour hue %.0f deg is orange, yellow or blue", def, hue);
  // Red or orange LEDs: a warning, the referee may ask to cover them.
  webots::Field *leds = fieldOf(robot, "ledColors");
  for (int i = 0; leds && i < leds->getCount(); i++) {
    const double *lc = leds->getMFColor(i);
    hueSat(lc, &hue, &sat);
    if (sat > 0.3 && std::fmax(lc[0], std::fmax(lc[1], lc[2])) > 0.3 && (hue < 45 || hue > 330))
      std::printf("WARN %s: LED %d is red or orange (hue %.0f deg): an opponent's camera may take it for the ball, "
                  "the rules ask to cover such lights\n", def, i, hue);
  }
}

}  // namespace

int main() {
  Supervisor sup;
  sup.step(simtest::stepMs(sup));
  checkRobot(sup, "ROBOT4");
  checkRobot(sup, "ROBOT3");
  checkRobot(sup, "ROBOT_OMNI");  // omni camera: mirror, support and cap count
  return simtest::finish(sup, "test_rules_robot");
}
