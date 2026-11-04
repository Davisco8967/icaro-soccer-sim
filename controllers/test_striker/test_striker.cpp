// test_striker: sketches/esempio_attaccante, built with the Arduino layer, plays alone
// against an empty field (docs/ROADMAP.md fase 5): from each start it must score within
// 30 s, without touching a wall or being completely inside a penalty area, and no own goal
// (libraries/sim_test/striker_trial.h). STRIKER_TRACE=1 prints robot and ball every 0.5 s.
#include "sim_test/sim_test.h"
#include "sim_test/striker_trial.h"

int main() {
  webots::Supervisor sup;
  webots::Node *robot = sup.getFromDef("STRIKER");
  webots::Node *ball = sup.getFromDef("BALL");
  if (!simtest::check(robot && ball, "world needs STRIKER and BALL")) return simtest::finish(sup, "test_striker");
  // The 3 starts of the roadmap (kick-off, ball behind, ball on the far side), then the
  // ball right behind the robot, just in front of its own penalty area.
  const simtest::StrikerStart starts[] = {
      {-0.5, 0.0, 0.0, 0.0}, {0.3, 0.45, -0.25, -0.3}, {-0.7, -0.5, 0.5, 0.45}, {0.5, 0.0, -0.6, 0.0}};
  simtest::strikerTrial(sup, robot, ball, starts, 4, 30);
  return simtest::finish(sup, "test_striker");
}
