// Unit test for libraries/sim_models/params.h. Built by `make unit`.
#include "sim_models/params.h"

#include <cassert>
#include <cstdio>

using simmodels::Params;

int main() {
  const Params p("wheels=45, 135,225,315;wheel_radius=0.025; name = icaro ;bad=1.2x;empty=");
  assert(p.has("wheels") && p.has("name") && !p.has("missing"));
  assert(p.text("name") == "icaro");
  assert(p.number("wheel_radius", 0) == 0.025);
  assert(p.number("missing", 7) == 7);
  assert(p.number("bad", 3) == 3);
  assert(p.number("empty", 4) == 4);
  const auto w = p.numbers("wheels");
  assert(w.size() == 4 && w[0] == 45 && w[1] == 135 && w[3] == 315);
  assert(p.numbers("missing").empty());
  assert(Params("").numbers("x").empty());
  assert(Params("a=1;;b=2;").number("b", 0) == 2);
  std::printf("PASS test_params\n");
  return 0;
}
