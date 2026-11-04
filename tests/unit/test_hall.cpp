// Unit test for libraries/sim_models/hall.h. Built by `make unit`.
#include "sim_models/hall.h"

#include <cassert>
#include <cstdio>

using simmodels::hallFromWorld;

int main() {
  // No hall: the defaults.
  simmodels::Hall h = hallFromWorld("#VRML_SIM R2025a utf8\nDirectionalLight {\n  intensity 2\n}\n");
  assert(!h.present && h.flicker == simmodels::kHallFlicker && h.mainsHz == simmodels::kHallMainsHz);
  // Defaults inside an empty node, and the fields when written.
  h = hallFromWorld("RCJHall {\n}\n");
  assert(h.present && h.flicker == 0 && h.mainsHz == 50 && h.light == "normale");
  h = hallFromWorld(
      "# RCJHall { flicker 0.9 } in a comment\n"
      "RCJWorldInfo { info [ \"RCJHall { flicker 0.8 }\" ] }\n"
      "DEF HALL RCJHall {\n  light \"finestra\"  # the window\n  flicker 0.25\n  mainsHz 60\n  audience TRUE\n}\n"
      "Robot { name \"flicker 0.7\" }\n");
  assert(h.present && h.flicker == 0.25 && h.mainsHz == 60 && h.light == "finestra");
  // A broken value keeps the default.
  h = hallFromWorld("RCJHall { flicker abc mainsHz -3 }");
  assert(h.present && h.flicker == 0 && h.mainsHz == 50);
  std::printf("PASS test_hall\n");
  return 0;
}
