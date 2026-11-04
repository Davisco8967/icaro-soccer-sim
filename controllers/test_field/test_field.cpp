// test_field: reads the field with the supervisor and compares walls, goals,
// wedges and floor with docs/SPEC.md §2 (tolerance 1 mm, ROADMAP fase 1).
// Checks the bounding objects, i.e. what the physics engine uses.
#include <webots/Field.hpp>
#include <webots/Node.hpp>
#include <webots/Supervisor.hpp>

#include <cmath>
#include <cstdarg>
#include <cstdio>
#include <string>

#include "sim_geom/sim_geom.h"

using webots::Field;
using webots::Node;
using webots::Supervisor;

namespace {

constexpr double TOL = 0.001;

// SPEC §2, metres. Written here on purpose instead of shared with the PROTO:
// the test must catch a wrong number there.
constexpr double HX = 2.43 / 2;           // inner face of the short walls
constexpr double HY = 1.82 / 2;           // inner face of the long walls
constexpr double WALL_H = 0.22;
constexpr double WALL_T = 0.02;
constexpr double LINE_FROM_WALL = 0.12;   // outer edge of the white line
constexpr double LINE_W = 0.02;
constexpr double GOAL_W = 0.60;           // inside
constexpr double GOAL_H = 0.10;
constexpr double GOAL_D = 0.074;
constexpr double GOAL_T = 0.01;
constexpr double GOAL_FRONT = HX - LINE_FROM_WALL - LINE_W;  // posts on the line, line inside
constexpr double WEDGE_BASE = 0.10;

int failures = 0;
int checks = 0;

void check(bool ok, const char *fmt, ...) {
  checks++;
  if (ok) return;
  failures++;
  std::va_list args;
  va_start(args, fmt);
  std::printf("FAIL ");
  std::vprintf(fmt, args);
  std::printf("\n");
  va_end(args);
}

bool near(double a, double b) { return std::fabs(a - b) <= TOL; }

// Fields of nodes inside a PROTO body are only reachable as base node fields.
Field *fieldOf(Node *node, const char *name) {
  Field *f = node->getField(name);
  // getBaseNodeField prints an error on nodes that are not PROTO instances.
  return f || !node->isProto() ? f : node->getBaseNodeField(name);
}

Node *protoNode(Node *field, const std::string &def) {
  Node *n = field->getFromProtoDef(def);
  check(n != nullptr, "%s not found in the field PROTO", def.c_str());
  return n;
}

// The Box that a static Solid uses as bounding object, placed in the world.
bool solidBox(Node *field, const std::string &def, simgeom::Box &box) {
  Node *solid = protoNode(field, def);
  if (!solid) return false;
  Node *bo = fieldOf(solid, "boundingObject")->getSFNode();
  if (bo && bo->getTypeName() == "Shape") bo = fieldOf(bo, "geometry")->getSFNode();
  if (!bo || bo->getTypeName() != "Box") {
    check(false, "%s: bounding object is not a Box", def.c_str());
    return false;
  }
  const double *s = fieldOf(bo, "size")->getSFVec3f();
  const double *p = solid->getPosition();
  const double *r = solid->getOrientation();
  box.size = {s[0], s[1], s[2]};
  box.center = {p[0], p[1], p[2]};
  for (int i = 0; i < 9; i++) box.rot[i] = r[i];
  return true;
}

std::string contactMaterial(Node *node) { return fieldOf(node, "contactMaterial")->getSFString(); }

void checkAabb(Node *field, const std::string &def, simgeom::Aabb want, const char *material) {
  simgeom::Box box;
  if (!solidBox(field, def, box)) return;
  const simgeom::Aabb got = simgeom::aabb(box);
  const char *axis = "xyz";
  for (int i = 0; i < 3; i++)
    check(near(got.lo[i], want.lo[i]) && near(got.hi[i], want.hi[i]),
          "%s: %c from %.4f to %.4f m, SPEC %.4f to %.4f m", def.c_str(), axis[i], got.lo[i],
          got.hi[i], want.lo[i], want.hi[i]);
  const std::string m = contactMaterial(field->getFromProtoDef(def));
  check(m == material, "%s: contactMaterial \"%s\", expected \"%s\"", def.c_str(), m.c_str(), material);
}

double luminance(const double *c) { return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]; }

// Matte paint: rough and not metallic.
const double *matteColor(Node *appearance, const char *what) {
  check(appearance && appearance->getTypeName() == "PBRAppearance", "%s: no PBRAppearance", what);
  if (!appearance) return nullptr;
  check(fieldOf(appearance, "roughness")->getSFFloat() >= 0.9, "%s: not matte (roughness)", what);
  check(fieldOf(appearance, "metalness")->getSFFloat() <= 0.1, "%s: not matte (metalness)", what);
  return fieldOf(appearance, "baseColor")->getSFColor();
}

void checkFloor(Node *field) {
  const double *p = field->getPosition();
  check(near(p[0], 0) && near(p[1], 0) && near(p[2], 0), "field origin at (%.4f, %.4f, %.4f)", p[0],
        p[1], p[2]);
  Node *bo = fieldOf(field, "boundingObject")->getSFNode();
  check(bo && bo->getTypeName() == "Shape", "floor bounding object must be the textured Shape");
  if (!bo || bo->getTypeName() != "Shape") return;
  // Line sensors read the colour of the bounding Shape's texture (Webots needs a Plane).
  Node *plane = fieldOf(bo, "geometry")->getSFNode();
  check(plane && plane->getTypeName() == "Plane", "floor geometry is not a Plane");
  if (plane) {
    const double *s = fieldOf(plane, "size")->getSFVec2f();
    check(near(s[0], 2 * HX) && near(s[1], 2 * HY), "floor %.4f x %.4f m, SPEC %.2f x %.2f m", s[0],
          s[1], 2 * HX, 2 * HY);
  }
  Node *appearance = fieldOf(bo, "appearance")->getSFNode();
  Node *texture = appearance ? fieldOf(appearance, "baseColorMap")->getSFNode() : nullptr;
  const std::string url = texture ? fieldOf(texture, "url")->getMFString(0) : "";
  check(url.size() >= 13 && url.compare(url.size() - 13, 13, "rcj_field.png") == 0,
        "floor texture is \"%s\", expected rcj_field.png", url.c_str());
  check(contactMaterial(field) == "carpet", "floor contactMaterial is not \"carpet\"");
}

Node *appearanceOf(Node *field, const std::string &shapeDef) {
  Node *shape = protoNode(field, shapeDef);
  return shape ? fieldOf(shape, "appearance")->getSFNode() : nullptr;
}

// Returns the luminance of the walls, for the goal colour check.
double checkWalls(Node *field) {
  const double z0 = 0, z1 = WALL_H;
  checkAabb(field, "WALL_PX", {{HX, -HY, z0}, {HX + WALL_T, HY, z1}}, "wall");
  checkAabb(field, "WALL_NX", {{-HX - WALL_T, -HY, z0}, {-HX, HY, z1}}, "wall");
  checkAabb(field, "WALL_PY", {{-HX - WALL_T, HY, z0}, {HX + WALL_T, HY + WALL_T, z1}}, "wall");
  checkAabb(field, "WALL_NY", {{-HX - WALL_T, -HY - WALL_T, z0}, {HX + WALL_T, -HY, z1}}, "wall");
  const double *c = matteColor(appearanceOf(field, "WALL_PX_SHAPE"), "walls");
  if (!c) return 0;
  check(luminance(c) < 0.1, "walls are not black (luminance %.3f)", luminance(c));
  return luminance(c);
}

// Goal at side * X: blue at +X, yellow at -X. Left/right as seen looking into the goal.
void checkGoal(Node *field, const std::string &goal, int side, double wallLuminance) {
  const double f = GOAL_FRONT, b = GOAL_FRONT + GOAL_D, w = GOAL_W / 2, t = GOAL_T, h = GOAL_H;
  struct Panel {
    const char *def;
    simgeom::Aabb box;  // for the blue goal; the yellow one is turned by half a turn
  } panels[] = {
    {"BACK", {{b, -w - t, 0}, {b + t, w + t, h + t}}},
    {"LEFT_POST", {{f, w, 0}, {b, w + t, h}}},
    {"RIGHT_POST", {{f, -w - t, 0}, {b, -w, h}}},
    {"ROOF", {{f, -w - t, h}, {b, w + t, h + t}}},
  };
  for (Panel &p : panels) {
    simgeom::Aabb want = p.box;
    if (side < 0)
      want = {{-p.box.hi[0], -p.box.hi[1], p.box.lo[2]}, {-p.box.lo[0], -p.box.lo[1], p.box.hi[2]}};
    checkAabb(field, goal + "_" + p.def, want, "goal");
  }

  // The inside of the goal, measured from the panels: SPEC 60 x 10 x 7.4 cm.
  simgeom::Box back, left, right, roof;
  if (solidBox(field, goal + "_BACK", back) && solidBox(field, goal + "_LEFT_POST", left) &&
      solidBox(field, goal + "_RIGHT_POST", right) && solidBox(field, goal + "_ROOF", roof)) {
    const simgeom::Aabb B = aabb(back), L = aabb(left), R = aabb(right), T = aabb(roof);
    const double depth = side > 0 ? B.lo[0] - L.lo[0] : L.hi[0] - B.hi[0];
    const double width = side > 0 ? L.lo[1] - R.hi[1] : R.lo[1] - L.hi[1];
    const double height = T.lo[2];
    const double mouth = side > 0 ? L.lo[0] : -L.hi[0];
    check(near(depth, GOAL_D), "%s: inside depth %.4f m, SPEC %.3f m", goal.c_str(), depth, GOAL_D);
    check(near(width, GOAL_W), "%s: inside width %.4f m, SPEC %.2f m", goal.c_str(), width, GOAL_W);
    check(near(height, GOAL_H), "%s: inside height %.4f m, SPEC %.2f m", goal.c_str(), height, GOAL_H);
    check(near(mouth, HX - LINE_FROM_WALL - LINE_W),
          "%s: mouth at |x| = %.4f m, expected the inner edge of the white line", goal.c_str(), mouth);
    check(near(T.lo[0], L.lo[0]) && near(T.hi[0], L.hi[0]), "%s: roof does not cover the goal", goal.c_str());
  }

  const double *c = matteColor(protoNode(field, goal + "_PAINT"), (goal + " paint").c_str());
  if (!c) return;
  if (side > 0)
    check(c[2] > c[0] && c[2] > c[1] && luminance(c) > wallLuminance + 0.1,
          "%s inside is not a blue lighter than the walls", goal.c_str());
  else
    check(c[0] > c[2] + 0.3 && c[1] > c[2] + 0.3, "%s inside is not yellow", goal.c_str());
}

// Wedges: top surface rises from 0 at 10 cm from the wall to `rise` at the wall,
// along every wall except inside the goals.
void checkWedges(Node *field, double rise) {
  const double e = 0.0005;  // stay this far inside a footprint edge
  for (int s : {1, -1}) {
    const std::string def = s > 0 ? "WEDGE_PY" : "WEDGE_NY";
    simgeom::Box box;
    if (!solidBox(field, def, box)) continue;
    for (double x : {-HX + e, -0.6, 0.0, 0.6, HX - e}) {
      const double atWall = topFaceHeight(box, x, s * HY);
      const double atBase = topFaceHeight(box, x, s * (HY - WEDGE_BASE));
      const double middle = topFaceHeight(box, x, s * (HY - WEDGE_BASE / 2));
      check(near(atWall, rise), "%s: height %.4f m at the wall (x = %.2f), expected %.4f m", def.c_str(),
            atWall, x, rise);
      check(near(atBase, 0), "%s: height %.4f m at 10 cm from the wall (x = %.2f)", def.c_str(), atBase, x);
      check(near(middle, rise / 2), "%s: not a plane incline (x = %.2f)", def.c_str(), x);
    }
    const simgeom::Aabb a = aabb(box);
    check(a.lo[0] >= -HX - TOL && a.hi[0] <= HX + TOL, "%s: runs past the short walls", def.c_str());
    check(contactMaterial(field->getFromProtoDef(def)) == "carpet", "%s: contactMaterial", def.c_str());
  }
  const double post = GOAL_W / 2 + GOAL_T;  // outer face of the goal posts
  for (int sx : {1, -1}) {
    for (int sy : {1, -1}) {
      const std::string def =
        std::string("WEDGE_") + (sx > 0 ? "PX" : "NX") + "_" + (sy > 0 ? "PY" : "NY");
      simgeom::Box box;
      if (!solidBox(field, def, box)) continue;
      for (double y : {post + e, 0.6, HY - e}) {
        const double atWall = topFaceHeight(box, sx * HX, sy * y);
        const double atBase = topFaceHeight(box, sx * (HX - WEDGE_BASE), sy * y);
        check(near(atWall, rise), "%s: height %.4f m at the wall (y = %.2f), expected %.4f m",
              def.c_str(), atWall, sy * y, rise);
        check(near(atBase, 0), "%s: height %.4f m at 10 cm from the wall (y = %.2f)", def.c_str(),
              atBase, sy * y);
      }
      // No wedge beside the goal post or inside the goal.
      check(std::isnan(topFaceHeight(box, sx * (HX - WEDGE_BASE / 2), sy * (post - e))),
            "%s: enters the goal", def.c_str());
      const simgeom::Aabb a = aabb(box);
      const double lo = sy > 0 ? a.lo[1] : -a.hi[1], hi = sy > 0 ? a.hi[1] : -a.lo[1];
      check(lo >= post - TOL && hi <= HY + TOL, "%s: spans |y| %.4f to %.4f m, expected %.2f to %.2f m",
            def.c_str(), lo, hi, post, HY);
      check(contactMaterial(field->getFromProtoDef(def)) == "carpet", "%s: contactMaterial", def.c_str());
    }
  }
}

}  // namespace

int main() {
  Supervisor sup;
  const int step = static_cast<int>(sup.getBasicTimeStep());
  sup.step(step);

  Node *field = sup.getFromDef("FIELD");
  check(field != nullptr, "no node with DEF FIELD");
  if (field) {
    const double rise = field->getField("wedgeRise")->getSFFloat();
    check(rise >= 0.01 - 1e-9 && rise <= 0.03 + 1e-9, "wedgeRise %.4f m outside SPEC 2 +/- 1 cm", rise);
    checkFloor(field);
    const double wallLuminance = checkWalls(field);
    checkGoal(field, "BLUE_GOAL", 1, wallLuminance);
    checkGoal(field, "YELLOW_GOAL", -1, wallLuminance);
    checkWedges(field, rise);
  }

  if (failures == 0)
    std::printf("PASS test_field (%d checks)\n", checks);
  else
    std::printf("test_field: %d of %d checks failed\n", failures, checks);
  // stdout is a pipe that Webots reads while stepping: flush and step before quitting.
  std::fflush(stdout);
  for (int i = 0; i < 5; i++) sup.step(step);
  sup.simulationQuit(failures == 0 ? 0 : 1);
  sup.step(step);
  return 0;
}
