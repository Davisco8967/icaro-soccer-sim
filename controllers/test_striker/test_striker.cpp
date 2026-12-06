// test_striker: the example strikers play alone against an empty field, from the same starts:
// sketches/esempio_attaccante, with icaro_hal.h (docs/ROADMAP.md fase 5),
// sketches/esempio_teensy, only with the pins of a Teensy 4.1 (fase 12), and
// sketches/esempio_squadra as robot 1 of its team, the striker (fase 16). From each start a
// striker must score within 30 s, without touching a wall or being completely inside a
// penalty area, and no own goal (libraries/sim_test/striker_trial.h). STRIKER_TRACE=1 prints
// robot and ball every 0.5 s.
#include "sim_test/sim_test.h"
#include "sim_test/striker_trial.h"

int main() {
  webots::Supervisor sup;
  webots::Node *robot = sup.getFromDef("STRIKER");
  webots::Node *ball = sup.getFromDef("BALL");
  webots::Field *controller = simtest::fieldOf(robot, "controller");
  if (!simtest::check(robot && ball && controller, "world needs STRIKER and BALL"))
    return simtest::finish(sup, "test_striker");
  // The 3 starts of the roadmap (kick-off, ball behind, ball on the far side), then the
  // ball right behind the robot, just in front of its own penalty area.
  const simtest::StrikerStart starts[] = {
      {-0.5, 0.0, 0.0, 0.0}, {0.3, 0.45, -0.25, -0.3}, {-0.7, -0.5, 0.5, 0.45}, {0.5, 0.0, -0.6, 0.0}};
  for (const char *sketch : {"esempio_attaccante", "esempio_teensy", "esempio_squadra"}) {
    simtest::info("striker %s", sketch);
    if (controller->getSFString() != sketch) {
      // The new controller starts at the next step; restarting it before would kill it.
      controller->setSFString(sketch);
      simtest::stepFor(sup, 0.1);
    }
    simtest::strikerTrial(sup, robot, ball, starts, 4, 30);
  }
  return simtest::finish(sup, "test_striker");
}
