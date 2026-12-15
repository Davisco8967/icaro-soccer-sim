// World test of a robot imported from Fusion (docs/FUSION.md, robots/esempio_fusion): the
// IcaroRobot draws the imported meshes instead of its prism and, with the masses and
// centre of mass from Fusion, stands still and upright on its four wheels.
#include <sim_test/sim_test.h>

#include <cmath>

using simtest::check;

int main() {
  webots::Supervisor sup;
  webots::Node *robot = sup.getFromDef("FUSION");
  if (!check(robot != nullptr, "no FUSION robot")) return simtest::finish(sup, "test_fusion_robot");
  webots::Field *meshes = robot->getField("bodyMeshes");
  check(meshes && meshes->getCount() == 4, "bodyMeshes: %d files, expected 4", meshes ? meshes->getCount() : -1);
  const int step = static_cast<int>(sup.getBasicTimeStep());
  const double *start = robot->getPosition();
  const double x0 = start[0], y0 = start[1];
  while (sup.getTime() < 2.0)
    if (sup.step(step) == -1) return 1;
  const double *p = robot->getPosition();
  const double *r = robot->getOrientation();  // row-major 3x3: r[8] is z of the robot's up axis
  check(std::fabs(p[2]) < 0.005, "robot origin at z = %.4f m, expected on the floor", p[2]);
  check(r[8] > 0.999, "robot tilted: up axis z = %.4f", r[8]);
  check(std::hypot(p[0] - x0, p[1] - y0) < 0.005, "robot moved by itself: %.4f m",
        std::hypot(p[0] - x0, p[1] - y0));
  simtest::info("robot at (%.4f, %.4f, %.4f), up %.5f", p[0], p[1], p[2], r[8]);
  return simtest::finish(sup, "test_fusion_robot");
}
