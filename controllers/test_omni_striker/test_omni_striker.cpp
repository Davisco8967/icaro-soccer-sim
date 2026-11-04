// test_omni_striker: sketches/esempio_camera plays alone with the omni camera running
// openmv/icaro_base (docs/ROADMAP.md fase 11): from each start it must score within the time,
// without touching a wall or being completely inside a penalty area, and no own goal
// (libraries/sim_test/striker_trial.h). The striker's controller restarts at every start,
// and its camera script with it, as at half time.
#include "sim_test/sim_test.h"
#include "sim_test/striker_trial.h"

int main() {
  webots::Supervisor sup;
  webots::Node *robot = sup.getFromDef("STRIKER");
  webots::Node *ball = sup.getFromDef("BALL");
  if (!simtest::check(robot && ball, "world needs STRIKER and BALL"))
    return simtest::finish(sup, "test_omni_striker");
  // As test_striker: kick-off, ball behind, ball on the far side, ball right behind the
  // robot just in front of its own penalty area.
  const simtest::StrikerStart starts[] = {
      {-0.5, 0.0, 0.0, 0.0}, {0.3, 0.45, -0.25, -0.3}, {-0.7, -0.5, 0.5, 0.45}, {0.5, 0.0, -0.6, 0.0}};
  simtest::strikerTrial(sup, robot, ball, starts, 4, 20);
  return simtest::finish(sup, "test_omni_striker");
}
