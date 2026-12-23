// Unit test for libraries/sim_models/csv.h. Built by `make unit`.
#include "sim_models/csv.h"

#include <cassert>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <sstream>

using simmodels::CsvWriter;

// Whole file, closed again before returning: Windows cannot remove a file that is open.
static std::string readAll(const char *path) {
  std::ifstream in(path);
  std::stringstream all;
  all << in.rdbuf();
  return all.str();
}

int main() {
  assert(CsvWriter::headerLine({"t", "ir 0", "a,b", "q\"x"}) == "t,\"ir 0\",\"a,b\",\"q\"\"x\"\n");
  assert(CsvWriter::rowLine({0.004, -1.5, 3}, 3) == "0.004,-1.5,3\n");
  assert(CsvWriter::rowLine({1}, 3) == "1,,\n");
  assert(CsvWriter::rowLine({1, 2, 3}, 2) == "1,2\n");
  assert(CsvWriter::rowLine({123456789.0}, 1) == "123456789\n");  // encoder counts: exact
  assert(CsvWriter::rowLine({1000.004, 1200.008}, 2) == "1000.004,1200.008\n");  // late rows differ

  const char *path = "build/unit/test_csv.csv";
  CsvWriter w;
  assert(w.open(path, {"t", "x"}));
  w.row({0.004, 1});
  w.row({0.008, 2});
  // Flushed at every row: readable while still open.
  assert(readAll(path) == "t,x\n0.004,1\n0.008,2\n");
  w.close();
  assert(!w.isOpen());
  // Append (controller restarted at half time): rows go on, no second header.
  assert(w.open(path, {"t", "x"}, true));
  w.row({0.012, 3});
  w.close();
  assert(readAll(path) == "t,x\n0.004,1\n0.008,2\n0.012,3\n");
  // Append to a missing file: a new file with its header.
  assert(std::remove(path) == 0);
  assert(w.open(path, {"t"}, true));
  w.row({1});
  w.close();
  assert(readAll(path) == "t\n1\n");
  assert(!CsvWriter().open("/no/such/folder/x.csv", {"t"}));
  std::remove(path);
  std::printf("PASS test_csv\n");
  return 0;
}
