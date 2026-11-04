// Unit test for libraries/sim_test/digest.h. Built by `make unit`.
#include "sim_test/digest.h"

#include <cassert>
#include <cstdio>

using simtest::Digest;

int main() {
  Digest empty;
  assert(empty.hex() == "cbf29ce484222325" && empty.count() == 0);  // FNV-1a offset basis
  const double p[3] = {0.25, -1.5, 0.02135};
  Digest a, b;
  a.add(p, 3);
  b.add(p, 3);
  assert(a.value() == b.value() && a.count() == 3 && a.hex().size() == 16);
  Digest order;  // the order counts
  order.add(-1.5);
  order.add(0.25);
  order.add(0.02135);
  assert(order.value() != a.value());
  Digest tiny;  // so does the smallest change of one value (one unit in the last place)
  tiny.add(0.25);
  tiny.add(-1.5);
  tiny.add(0.021350000000000004);
  assert(tiny.value() != a.value());
  std::printf("PASS test_digest\n");
  return 0;
}
