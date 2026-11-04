// Appended by scripts/run_worlds.py to every world that is not a test: proves
// the world opens and runs a few steps, then quits so `make test` can go on.
#include <webots/Supervisor.hpp>

#include <cstdio>

int main() {
  webots::Supervisor sup;
  const int step = static_cast<int>(sup.getBasicTimeStep());
  for (int i = 0; i < 10; i++)
    if (sup.step(step) == -1) return 1;
  std::printf("PASS world_open_check t=%.3f s\n", sup.getTime());
  // stdout is a pipe that Webots reads while stepping: flush, and step a little before
  // quitting so that the line reaches the output.
  std::fflush(stdout);
  for (int i = 0; i < 5; i++) sup.step(step);
  sup.simulationQuit(0);
  sup.step(step);
  return 0;
}
