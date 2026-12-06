// Unit test for libraries/sim_models/live_json.h. Built by `make unit`.
#include "sim_models/live_json.h"

#include <cassert>
#include <cmath>
#include <cstdio>
#include <fstream>
#include <limits>
#include <sstream>

using simmodels::JsonObject;

// Whole file, closed again before returning: Windows cannot remove a file that is open.
static std::string readAll(const char *path) {
  std::ifstream in(path);
  std::stringstream all;
  all << in.rdbuf();
  return all.str();
}

int main() {
  // Strings: quotes, backslashes and control characters escaped.
  assert(simmodels::jsonString("motor 0 pwm") == "\"motor 0 pwm\"");
  assert(simmodels::jsonString("a\"b\\c") == "\"a\\\"b\\\\c\"");
  assert(simmodels::jsonString("x\ny") == "\"x\\u000ay\"");
  // Numbers: significant digits, null for what JSON cannot say.
  assert(simmodels::jsonNumber(0.5) == "0.5");
  assert(simmodels::jsonNumber(3.14159265, 3) == "3.14");
  assert(simmodels::jsonNumber(-12) == "-12");
  assert(simmodels::jsonNumber(std::nan("")) == "null");
  assert(simmodels::jsonNumber(std::numeric_limits<double>::infinity()) == "null");
  // Objects in order, nested through raw().
  JsonObject inner;
  inner.number("pin", 2).string("mode", "out");
  JsonObject o;
  o.number("t", 1.25).boolean("playing", true).numbers("ir", {1, 0.5, std::nan("")}).raw("pins", "[" + inner.str() + "]");
  assert(o.str() == "{\"t\":1.25,\"playing\":true,\"ir\":[1,0.5,null],\"pins\":[{\"pin\":2,\"mode\":\"out\"}]}");
  assert(JsonObject().str() == "{}");
  // The atomic write replaces the file and leaves no temporary behind.
  const char *path = "test_live_json.json";
  std::remove(path);
  assert(simmodels::writeFileAtomic(path, "{\"a\":1}"));
  assert(simmodels::writeFileAtomic(path, "{\"a\":2}"));
  assert(readAll(path) == "{\"a\":2}");
  assert(!std::ifstream(std::string(path) + ".tmp"));
  std::remove(path);
  // A folder that is not there: false, no crash.
  assert(!simmodels::writeFileAtomic("no_such_folder_icaro/live.json", "{}"));
  std::printf("PASS test_live_json\n");
  return 0;
}
