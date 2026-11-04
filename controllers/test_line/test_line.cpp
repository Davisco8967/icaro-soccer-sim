// test_line: line sensors of IcaroRobot on the field texture (docs/ROADMAP.md
// fase 4, docs/SPEC.md §4.2). The robot runs controllers/hal_probe and reports
// lineRead() of every sensor. For several poses, each sensor is placed in world
// coordinates (robot pose read here, sensor ring from the PROTO fields) and classed:
// - on a white line (inside a line band, 3 mm margin): must read above 512;
// - on carpet or black markers (1 cm or more from any white line): below 512;
// - near an edge or a rounded corner: not judged.
#include <cmath>
#include <cstdio>
#include <vector>

#include "sim_test/probe.h"
#include "sim_test/sim_test.h"

using simtest::check;
using simtest::fieldOf;
using simtest::info;
using webots::Node;
using webots::Supervisor;

namespace {

constexpr double kPi = 3.14159265358979323846;
constexpr double kThreshold = 512;
constexpr double kMargin = 0.003;  // inside a band
constexpr double kClear = 0.01;    // away from every band

// White bands of docs/SPEC.md §2 (field texture), as rectangles [x0, x1] x [y0, y1].
struct Band {
  double x0, x1, y0, y1;
};

std::vector<Band> whiteBands() {
  std::vector<Band> b;
  for (int s : {-1, 1}) {
    b.push_back({-1.095, 1.095, s > 0 ? 0.77 : -0.79, s > 0 ? 0.79 : -0.77});  // long sides
    b.push_back({s > 0 ? 1.075 : -1.095, s > 0 ? 1.095 : -1.075, -0.79, 0.79});  // short sides
    // Penalty area: front line (straight part) and side lines (straight part).
    b.push_back({s > 0 ? 0.825 : -0.845, s > 0 ? 0.845 : -0.825, -0.25, 0.25});
    for (int t : {-1, 1})
      b.push_back({s > 0 ? 0.975 : -1.095, s > 0 ? 1.095 : -0.975, t > 0 ? 0.38 : -0.40, t > 0 ? 0.40 : -0.38});
  }
  return b;
}

// Rounded corners of the penalty areas: not judged.
bool inAreaCorner(double x, double y) {
  const double u = std::fabs(x), v = std::fabs(y);
  return u > 0.81 && u < 0.99 && v > 0.235 && v < 0.415;
}

enum Kind { kWhite, kDark, kUnsure };

Kind classify(double x, double y, const std::vector<Band> &bands) {
  if (inAreaCorner(x, y)) return kUnsure;
  double nearest = 1e9;
  for (const Band &b : bands) {
    if (x >= b.x0 + kMargin && x <= b.x1 - kMargin && y >= b.y0 + kMargin && y <= b.y1 - kMargin) return kWhite;
    const double dx = std::fmax(0, std::fmax(b.x0 - x, x - b.x1));
    const double dy = std::fmax(0, std::fmax(b.y0 - y, y - b.y1));
    nearest = std::fmin(nearest, std::hypot(dx, dy));
  }
  return nearest >= kClear ? kDark : kUnsure;
}

}  // namespace

int main() {
  Supervisor sup;
  simtest::Probe probe(sup, 1);
  Node *robot = sup.getFromDef("ROBOT");
  if (!check(robot != nullptr, "no DEF ROBOT")) return simtest::finish(sup, "test_line");
  webots::Field *af = fieldOf(robot, "lineSensorAngles");
  std::vector<double> angles;
  for (int i = 0; i < af->getCount(); i++) angles.push_back(af->getMFFloat(i));
  const double radius = fieldOf(robot, "lineSensorRadius")->getSFFloat();
  const double height = fieldOf(robot, "lineSensorHeight")->getSFFloat();
  const std::vector<Band> bands = whiteBands();

  struct PoseXY {
    double x, y, yawDeg;
  };
  // Penalty area front lines, a slanted crossing, the long boundary line (the body
  // rests on the wedge there) and plain carpet.
  const PoseXY poses[] = {{0.835, 0.0, 0}, {-0.835, -0.1, 90}, {-0.835, 0.1, 30}, {0.0, -0.75, 90}, {0.0, 0.75, 0},
                          {0.5, 0.0, 0}};
  int whites = 0, darks = 0;
  double minWhite = 1e9, maxDark = -1e9;
  for (const PoseXY &p : poses) {
    simtest::place(robot, p.x, p.y, 0.002, p.yawDeg * kPi / 180);
    probe.run(0.5);  // settle (on the wedge too)
    const std::vector<double> v = probe.list("line");
    if (!check(v.size() == angles.size(), "telemetry has %zu line values, robot has %zu sensors", v.size(),
               angles.size()))
      continue;
    const double *pos = robot->getPosition();
    const double *m = robot->getOrientation();
    for (size_t i = 0; i < angles.size(); i++) {
      const double a = angles[i] * kPi / 180;
      const double local[3] = {radius * std::cos(a), radius * std::sin(a), height};
      const double wx = pos[0] + m[0] * local[0] + m[1] * local[1] + m[2] * local[2];
      const double wy = pos[1] + m[3] * local[0] + m[4] * local[1] + m[5] * local[2];
      const Kind k = classify(wx, wy, bands);
      if (k == kWhite) {
        whites++;
        minWhite = std::fmin(minWhite, v[i]);
        check(v[i] > kThreshold, "pose (%.3f, %.3f, %.0f deg) sensor %zu at (%.3f, %.3f) on white reads %.0f", p.x,
              p.y, p.yawDeg, i, wx, wy, v[i]);
      } else if (k == kDark) {
        darks++;
        maxDark = std::fmax(maxDark, v[i]);
        check(v[i] < kThreshold, "pose (%.3f, %.3f, %.0f deg) sensor %zu at (%.3f, %.3f) on carpet reads %.0f", p.x,
              p.y, p.yawDeg, i, wx, wy, v[i]);
      }
    }
  }
  info("%d sensor readings on white (lowest %.0f), %d on carpet or markers (highest %.0f)", whites, minWhite, darks,
       maxDark);
  check(whites >= 6, "only %d readings on white lines: poses do not test the line", whites);
  check(darks >= 30, "only %d readings on carpet", darks);
  return simtest::finish(sup, "test_line");
}
