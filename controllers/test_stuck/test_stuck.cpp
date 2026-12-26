// A sketch in an endless loop must not stop the match (docs/ROADMAP.md fase 48): the HAL's watchdog
// ends that program and the other robot goes on. Without it this world never ends
// (TIMEOUTS in scripts/run_worlds.py).
#include <webots/Emitter.hpp>
#include <webots/Supervisor.hpp>

#include <string>

#include "sim_test/sim_test.h"

using simtest::check;
using simtest::info;

int main() {
  webots::Supervisor sup;
  const int step = static_cast<int>(sup.getBasicTimeStep());
  webots::Node *good = sup.getFromDef("GOOD");
  webots::Emitter *tx = sup.getEmitter("command emitter");
  auto run = [&](double seconds) {
    const double end = sup.getTime() + seconds;
    while (sup.getTime() < end && sup.step(step) != -1) {
    }
  };
  auto send = [&](int channel, const std::string &cmd) {
    tx->setChannel(channel);
    tx->send(cmd.c_str(), static_cast<int>(cmd.size()) + 1);
  };
  run(0.3);
  send(1, "hang");
  run(0.1);
  const double x = good->getPosition()[0];
  send(2, "mix 1 0 0 0.5");
  run(1.0);
  const double moved = good->getPosition()[0] - x;
  info("the other robot moved %.2f m", moved);
  check(moved > 0.4, "the other robot is still: %.2f m", moved);
  return simtest::finish(sup, "test_stuck");
}
