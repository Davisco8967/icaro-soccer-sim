// Unit test for libraries/sim_test/json_check.h. Built by `make unit`.
#include "sim_test/json_check.h"

#include <cassert>
#include <cstdio>
#include <string>

using simtest::jsonValid;

int main() {
  assert(jsonValid(R"({"t": 12.5, "half": 1, "event": "goal", "score": {"yellow": 1, "blue": 0}})"));
  assert(jsonValid(R"({"event": "kickoff", "team": null, "robots": ["Y1", "B2"], "x": -1.5e-3, "ok": true})"));
  assert(jsonValid("  [1, 2, [3]]\n"));
  assert(jsonValid(R"("a\"b\\cè")"));
  assert(jsonValid("0") && jsonValid("-0.5") && jsonValid("{}") && jsonValid("[]"));
  assert(!jsonValid(""));
  assert(!jsonValid(R"({"t": 1,})"));          // trailing comma
  assert(!jsonValid(R"({'t': 1})"));           // single quotes
  assert(!jsonValid(R"({"t": 01})"));          // leading zero
  assert(!jsonValid(R"({"t": NaN})"));
  assert(!jsonValid(R"({"t": 1} {"t": 2})"));  // two values
  assert(!jsonValid(R"({"t": "line
break"})"));
  assert(!jsonValid(R"({"t": 1)"));
  assert(!jsonValid(R"(["\x"])"));
  // Fields of a referee log line.
  const std::string line = R"({"t": 4.012, "half": 1, "event": "damaged", "robot": "Y2", "until": 10.0})";
  assert(simtest::jsonField(line, "t") == "4.012");
  assert(simtest::jsonField(line, "robot") == "Y2");
  assert(simtest::jsonField(line, "until") == "10.0");
  assert(simtest::jsonField(line, "reason").empty());
  std::printf("PASS test_json_check\n");
  return 0;
}
