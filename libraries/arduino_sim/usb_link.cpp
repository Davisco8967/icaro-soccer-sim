// stdin/stdout of the program as the USB port of the board (usb_link.h), when the app starts
// it with ICARO_USB_SERIAL=stdio. POSIX and Windows branches; never includes Webots.
#include "arduino_sim/usb_link.h"

#include <cstdio>
#include <cstdlib>
#include <cstring>

#ifdef _WIN32
// Only the kernel part of windows.h: its user and GDI parts and its legacy macros clash with
// the Arduino names (INPUT, near) when a test builds the core in one file (test_pins.cpp).
#define WIN32_LEAN_AND_MEAN
#ifndef NOMINMAX
#define NOMINMAX
#endif
#ifndef NOUSER
#define NOUSER
#endif
#ifndef NOGDI
#define NOGDI
#endif
#include <fcntl.h>
#include <io.h>
#include <windows.h>
#undef near
#undef far
#else
#include <poll.h>
#include <unistd.h>
#endif

namespace arduinosim {

namespace {

class StdioUsbHost : public UsbHost {
 public:
  StdioUsbHost() {
#ifdef _WIN32
    // Bytes as they are: no "\n" -> "\r\n" on the way out.
    _setmode(_fileno(stdout), _O_BINARY);
#endif
    // Sent at every step (flush), not at every byte.
    std::setvbuf(stdout, nullptr, _IOFBF, 1 << 14);
  }

  size_t read(uint8_t *buf, size_t cap) override {
    if (closed_ || cap == 0) return 0;
#ifdef _WIN32
    HANDLE in = GetStdHandle(STD_INPUT_HANDLE);
    DWORD ready = 0;
    if (!PeekNamedPipe(in, nullptr, 0, nullptr, &ready, nullptr)) {
      closed_ = true;  // the app has gone: no more input
      return 0;
    }
    if (ready == 0) return 0;
    DWORD got = 0;
    const DWORD want = static_cast<DWORD>(cap < ready ? cap : ready);
    if (!ReadFile(in, buf, want, &got, nullptr) || got == 0) {
      closed_ = true;
      return 0;
    }
    return got;
#else
    pollfd p{};
    p.fd = 0;
    p.events = POLLIN;
    if (::poll(&p, 1, 0) <= 0) return 0;
    const ssize_t got = ::read(0, buf, cap);
    if (got <= 0) {
      closed_ = true;  // end of file: the app has gone
      return 0;
    }
    return static_cast<size_t>(got);
#endif
  }

  void write(const uint8_t *data, size_t n) override { std::fwrite(data, 1, n, stdout); }

  void flush() override { std::fflush(stdout); }

 private:
  bool closed_ = false;
};

}  // namespace

UsbHost *stdioUsbHost() {
  const char *mode = std::getenv("ICARO_USB_SERIAL");
  if (!mode || std::strcmp(mode, "stdio") != 0) return nullptr;
  static StdioUsbHost host;
  return &host;
}

}  // namespace arduinosim
