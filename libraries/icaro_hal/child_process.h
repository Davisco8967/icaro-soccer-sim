// A child process with pipes on its stdin and stdout (the omni camera runs the OpenMV
// script in Python this way). Simulator only: POSIX and Windows branches. stderr is the
// controller's, so the child's errors show up in the Webots console.
#ifndef ICARO_HAL_CHILD_PROCESS_H
#define ICARO_HAL_CHILD_PROCESS_H

#include <cstddef>
#include <string>
#include <vector>

namespace icarohal {

class ChildProcess {
 public:
  ChildProcess() = default;
  ChildProcess(const ChildProcess &) = delete;
  ChildProcess &operator=(const ChildProcess &) = delete;
  ~ChildProcess() { stop(); }

  // Starts argv[0] (searched in PATH) with the other arguments, in folder `cwd` if not
  // empty. False, with error(), if it cannot be started.
  bool start(const std::vector<std::string> &argv, const std::string &cwd = "");
  // Blocking; false once the child has closed its end (it exited).
  bool writeAll(const void *data, size_t n);
  bool readExact(void *data, size_t n);
  bool running() const { return running_; }
  // Closes the child's stdin (a well-behaved child exits), waits a little, then kills it.
  void stop();
  const std::string &error() const { return error_; }

 private:
  bool running_ = false;
  std::string error_;
#ifdef _WIN32
  void *process_ = nullptr, *toChild_ = nullptr, *fromChild_ = nullptr;
#else
  int pid_ = -1, toChild_ = -1, fromChild_ = -1;
#endif
};

// The Python to run: $ICARO_PYTHON (the app and the scripts set it to their own Python),
// otherwise python3 (python on Windows).
std::string defaultPython();

}  // namespace icarohal

#endif
