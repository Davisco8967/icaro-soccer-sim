// test_rules_robot: robot size, mass and colour against the 2026 rules
// (docs/SPEC.md §4, docs/regolamento/rules.adoc):
// - fits in a cylinder of diameter 22.0 cm centred on the robot, height <= 22.0 cm;
// - mass <= 1500 g (sum of every Physics node);
// - body colour not orange, yellow or blue.
// Walks every Solid of each robot (joints included) and samples the surface of every
// bounding object in world coordinates, so whatever the PROTO builds is measured.
#include <cmath>
#include <cstdio>
#include <string>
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
  double radius = 0, zmin = 1e9, zmax = -1e9;
  double mass = 0;
  int solids = 0, shapes = 0;
  bool unknownMass = false;
  std::vector<std::string> unsupported;
  void add(const simgeom::Vec3 &p) {
    radius = std::fmax(radius, simtest::norm2(p[0] - cx, p[1] - cy));
    zmin = std::fmin(zmin, p[2]);
    zmax = std::fmax(zmax, p[2]);
  }
};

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
    Pose world;
    const double *p = n->getPosition();
    const double *r = n->getOrientation();
    world.t = {p[0], p[1], p[2]};
    for (int i = 0; i < 9; i++) world.r[i] = r[i];
    addBounding(simtest::nodeIn(n, "boundingObject"), world, e);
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
  e.cx = p[0];
  e.cy = p[1];
  walk(robot, e);
  const double diameter = 2 * e.radius, height = e.zmax - e.zmin;
  info("%s: %d solids, %d bounding shapes, diameter %.4f m, height %.4f m, mass %.4f kg", def, e.solids, e.shapes,
       diameter, height, e.mass);
  check(e.solids > 1 && e.shapes > 1, "%s: no bounding objects found", def);
  check(e.unsupported.empty(), "%s: bounding geometry %s not measured", def,
        e.unsupported.empty() ? "" : e.unsupported[0].c_str());
  check(diameter <= kMaxDiameter, "%s: diameter %.4f m, rules <= %.2f m", def, diameter, kMaxDiameter);
  check(height <= kMaxHeight, "%s: height %.4f m, rules <= %.2f m", def, height, kMaxHeight);
  check(!e.unknownMass, "%s: every Physics node needs an explicit mass (density -1)", def);
  check(e.mass <= kMaxMass, "%s: mass %.4f kg, rules <= %.1f kg", def, e.mass, kMaxMass);
  const double declared = fieldOf(robot, "mass")->getSFFloat();
  check(std::fabs(e.mass - declared) < 1e-6, "%s: Physics masses add up to %.4f kg, field mass %.4f kg", def,
        e.mass, declared);
  // Rules: robots must not be orange, yellow or blue (colours of the ball and the goals).
  const double *c = fieldOf(robot, "bodyColor")->getSFColor();
  double hue, sat;
  hueSat(c, &hue, &sat);
  const bool forbidden = sat > 0.3 && ((hue >= 15 && hue <= 70) || (hue >= 190 && hue <= 260));
  check(!forbidden, "%s: body colour hue %.0f deg is orange, yellow or blue", def, hue);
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
