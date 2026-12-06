// Unit test for libraries/sim_models/referee_signal.h. Built by `make unit`.
#include "sim_models/referee_signal.h"

#include <cassert>
#include <cstdio>

using simmodels::refereePlaying;

int main() {
  // The whole team: start and stop.
  assert(refereePlaying("start", "yellow 1", false));
  assert(!refereePlaying("stop", "yellow 1", true));
  // A robot out of play sees stop, the others start.
  assert(!refereePlaying("start\nyellow 1", "yellow 1", true));
  assert(refereePlaying("start\nyellow 1", "yellow 2", false));
  assert(!refereePlaying("start\nblue 2\nyellow 1", "yellow 1", true));
  assert(!refereePlaying("start\nblue 2\nyellow 1", "blue 2", true));
  assert(refereePlaying("start\nblue 2\nyellow 1", "blue 1", false));
  // A name is a whole line, not a part of one.
  assert(refereePlaying("start\nyellow 12", "yellow 1", false));
  assert(refereePlaying("start\nyellow", "yellow 1", false));
  // Stop is stop for everybody; anything else changes nothing.
  assert(!refereePlaying("stop\nblue 1", "yellow 1", true));
  assert(refereePlaying("hello", "yellow 1", true));
  assert(!refereePlaying("", "yellow 1", false));
  std::printf("PASS test_referee_signal\n");
  return 0;
}
