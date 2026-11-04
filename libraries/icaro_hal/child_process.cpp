// See child_process.h.
#include "child_process.h"

#include <cerrno>
#include <cstdlib>
#include <cstring>

#ifdef _WIN32
#include <windows.h>
#else
#include <fcntl.h>
#include <signal.h>
#include <sys/wait.h>
#include <unistd.h>
#endif

namespace icarohal {

std::string defaultPython() {
  const char *env = std::getenv("ICARO_PYTHON");
  if (env && *env) return env;
#ifdef _WIN32
  return "python";
#else
  return "python3";
#endif
}

#ifdef _WIN32

namespace {

// One argument quoted the way the Microsoft C runtime splits a command line.
std::string quoteArgument(const std::string &arg) {
  if (!arg.empty() && arg.find_first_of(" \t\"") == std::string::npos) return arg;
  std::string out = "\"";
  size_t backslashes = 0;
  for (char c : arg) {
    if (c == '\\') {
      backslashes++;
      continue;
    }
    if (c == '"') out.append(backslashes * 2 + 1, '\\');
    else out.append(backslashes, '\\');
    backslashes = 0;
    out += c;
  }
  out.append(backslashes * 2, '\\');
  return out + "\"";
}

}  // namespace

bool ChildProcess::start(const std::vector<std::string> &argv, const std::string &cwd) {
  stop();
  SECURITY_ATTRIBUTES sa = {sizeof(SECURITY_ATTRIBUTES), nullptr, TRUE};
  HANDLE childIn = nullptr, parentOut = nullptr, parentIn = nullptr, childOut = nullptr;
  if (!CreatePipe(&childIn, &parentOut, &sa, 0) || !CreatePipe(&parentIn, &childOut, &sa, 0)) {
    error_ = "CreatePipe failed";
    return false;
  }
  SetHandleInformation(parentOut, HANDLE_FLAG_INHERIT, 0);
  SetHandleInformation(parentIn, HANDLE_FLAG_INHERIT, 0);
  std::string line;
  for (const std::string &a : argv) line += (line.empty() ? "" : " ") + quoteArgument(a);
  STARTUPINFOA si;
  ZeroMemory(&si, sizeof si);
  si.cb = sizeof si;
  si.dwFlags = STARTF_USESTDHANDLES;
  si.hStdInput = childIn;
  si.hStdOutput = childOut;
  si.hStdError = GetStdHandle(STD_ERROR_HANDLE);
  PROCESS_INFORMATION pi;
  ZeroMemory(&pi, sizeof pi);
  std::vector<char> mutableLine(line.begin(), line.end());
  mutableLine.push_back('\0');
  const BOOL ok = CreateProcessA(nullptr, mutableLine.data(), nullptr, nullptr, TRUE, CREATE_NO_WINDOW, nullptr,
                                 cwd.empty() ? nullptr : cwd.c_str(), &si, &pi);
  CloseHandle(childIn);
  CloseHandle(childOut);
  if (!ok) {
    error_ = "cannot start " + argv[0] + " (error " + std::to_string(GetLastError()) + ")";
    CloseHandle(parentOut);
    CloseHandle(parentIn);
    return false;
  }
  CloseHandle(pi.hThread);
  process_ = pi.hProcess;
  toChild_ = parentOut;
  fromChild_ = parentIn;
  running_ = true;
  return true;
}

bool ChildProcess::writeAll(const void *data, size_t n) {
  const char *p = static_cast<const char *>(data);
  while (running_ && n > 0) {
    DWORD done = 0;
    if (!WriteFile(static_cast<HANDLE>(toChild_), p, static_cast<DWORD>(n), &done, nullptr) || done == 0) {
      running_ = false;
      return false;
    }
    p += done;
    n -= done;
  }
  return running_;
}

bool ChildProcess::readExact(void *data, size_t n) {
  char *p = static_cast<char *>(data);
  while (running_ && n > 0) {
    DWORD done = 0;
    if (!ReadFile(static_cast<HANDLE>(fromChild_), p, static_cast<DWORD>(n), &done, nullptr) || done == 0) {
      running_ = false;
      return false;
    }
    p += done;
    n -= done;
  }
  return running_;
}

void ChildProcess::stop() {
  if (toChild_) CloseHandle(static_cast<HANDLE>(toChild_));
  toChild_ = nullptr;
  if (process_) {
    if (WaitForSingleObject(static_cast<HANDLE>(process_), 2000) != WAIT_OBJECT_0)
      TerminateProcess(static_cast<HANDLE>(process_), 1);
    CloseHandle(static_cast<HANDLE>(process_));
  }
  process_ = nullptr;
  if (fromChild_) CloseHandle(static_cast<HANDLE>(fromChild_));
  fromChild_ = nullptr;
  running_ = false;
}

#else

bool ChildProcess::start(const std::vector<std::string> &argv, const std::string &cwd) {
  stop();
  // A write to a child that has exited must fail, not kill the controller.
  signal(SIGPIPE, SIG_IGN);
  int in[2], out[2], report[2];
  if (pipe(in) != 0 || pipe(out) != 0 || pipe(report) != 0) {
    error_ = std::string("pipe: ") + std::strerror(errno);
    return false;
  }
  fcntl(report[1], F_SETFD, FD_CLOEXEC);  // closed by a successful exec
  std::vector<char *> args;
  for (const std::string &a : argv) args.push_back(const_cast<char *>(a.c_str()));
  args.push_back(nullptr);
  const pid_t pid = fork();
  if (pid == 0) {
    // Child: only async-signal-safe calls until exec.
    dup2(in[0], 0);
    dup2(out[1], 1);
    close(in[0]);
    close(in[1]);
    close(out[0]);
    close(out[1]);
    close(report[0]);
    int err = 0;
    if (!cwd.empty() && chdir(cwd.c_str()) != 0) err = errno;
    if (!err) execvp(args[0], args.data());
    if (!err) err = errno;
    if (write(report[1], &err, sizeof err) < 0) _exit(127);
    _exit(127);
  }
  close(in[0]);
  close(out[1]);
  close(report[1]);
  if (pid < 0) {
    error_ = std::string("fork: ") + std::strerror(errno);
    close(in[1]);
    close(out[0]);
    close(report[0]);
    return false;
  }
  int err = 0;
  const ssize_t got = read(report[0], &err, sizeof err);
  close(report[0]);
  if (got == static_cast<ssize_t>(sizeof err)) {
    error_ = "cannot start " + argv[0] + ": " + std::strerror(err);
    close(in[1]);
    close(out[0]);
    waitpid(pid, nullptr, 0);
    return false;
  }
  pid_ = pid;
  toChild_ = in[1];
  fromChild_ = out[0];
  running_ = true;
  return true;
}

bool ChildProcess::writeAll(const void *data, size_t n) {
  const char *p = static_cast<const char *>(data);
  while (running_ && n > 0) {
    const ssize_t done = write(toChild_, p, n);
    if (done < 0 && errno == EINTR) continue;
    if (done <= 0) {
      running_ = false;
      return false;
    }
    p += done;
    n -= static_cast<size_t>(done);
  }
  return running_;
}

bool ChildProcess::readExact(void *data, size_t n) {
  char *p = static_cast<char *>(data);
  while (running_ && n > 0) {
    const ssize_t done = read(fromChild_, p, n);
    if (done < 0 && errno == EINTR) continue;
    if (done <= 0) {
      running_ = false;
      return false;
    }
    p += done;
    n -= static_cast<size_t>(done);
  }
  return running_;
}

void ChildProcess::stop() {
  if (toChild_ >= 0) close(toChild_);
  toChild_ = -1;
  if (pid_ > 0) {
    int status = 0;
    bool done = false;
    for (int i = 0; i < 200 && !done; i++) {  // up to 2 s
      done = waitpid(pid_, &status, WNOHANG) == pid_;
      if (!done) usleep(10000);
    }
    if (!done) {
      kill(pid_, SIGKILL);
      waitpid(pid_, &status, 0);
    }
  }
  pid_ = -1;
  if (fromChild_ >= 0) close(fromChild_);
  fromChild_ = -1;
  running_ = false;
}

#endif

}  // namespace icarohal
