// Smoke test: proves Webots starts, a C++ controller builds and runs, and the
// exit status reaches `make test`. Pattern for every worlds/test_*.wbt:
// a supervisor checks something and quits with 0 (pass) or 1 (fail).
#include <webots/Supervisor.hpp>

#include <cstdio>

int main() {
  webots::Supervisor sup;
  const int step = static_cast<int>(sup.getBasicTimeStep());
  for (int i = 0; i < 10; i++)
    if (sup.step(step) == -1) return 1;
  std::printf("PASS test_smoke t=%.3f s\n", sup.getTime());
  // stdout is a pipe that Webots reads while stepping: flush and step before quitting.
  std::fflush(stdout);
  for (int i = 0; i < 5; i++) sup.step(step);
  sup.simulationQuit(0);
  sup.step(step);
  return 0;
}
