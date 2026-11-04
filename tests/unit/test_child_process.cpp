// Unit test for libraries/icaro_hal/child_process (pipes to a Python child, as the omni
// camera uses). Built by `make unit`; runs on Windows too.
#include "icaro_hal/child_process.cpp"

#include <cassert>
#include <cstdio>
#include <cstring>

using icarohal::ChildProcess;

static void testEcho() {
  ChildProcess child;
  const char *code =
      "import sys\n"
      "d = sys.stdin.buffer.read(6)\n"
      "sys.stdout.buffer.write(d[::-1])\n"
      "sys.stdout.buffer.flush()\n";
  const bool started = child.start({icarohal::defaultPython(), "-c", code});
  if (!started) std::printf("%s\n", child.error().c_str());
  assert(started && child.running());
  const unsigned char msg[6] = {'h', 'e', 0, '\n', 'o', 0xff};  // binary-safe, even on Windows
  assert(child.writeAll(msg, sizeof msg));
  unsigned char back[6];
  assert(child.readExact(back, sizeof back));
  for (int i = 0; i < 6; i++) assert(back[i] == msg[5 - i]);
  assert(!child.readExact(back, 1));  // the child exited: end of the pipe, no hang
  assert(!child.running());
  child.stop();
}

static void testWorkingFolderAndStop() {
  ChildProcess child;
  // Waits for stdin to close: stop() closes it and the child ends by itself.
  assert(child.start({icarohal::defaultPython(), "-c",
                      "import os, sys\nsys.stdout.write(os.path.basename(os.getcwd()))\nsys.stdout.flush()\n"
                      "sys.stdin.read()\n"},
                     "tests"));
  char name[6] = {0};  // make unit runs from the project folder
  assert(child.readExact(name, 5) && std::strcmp(name, "tests") == 0);
  child.stop();
  assert(!child.running() && !child.writeAll("x", 1));
}

static void testMissingProgram() {
  ChildProcess child;
  assert(!child.start({"no_such_program_icaro_42"}));
  assert(!child.error().empty() && !child.running());
}

int main() {
  testEcho();
  testWorkingFolderAndStop();
  testMissingProgram();
  std::printf("PASS test_child_process\n");
  return 0;
}
