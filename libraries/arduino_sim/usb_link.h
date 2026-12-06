// The USB port of the virtual board (docs/TEENSY_VIRTUALE.md §4). By default it is the Webots
// console: what the sketch prints shows up there and the port is always open. When the app
// starts the program on a robot of the test field (ROADMAP fase 14) it sets
// ICARO_USB_SERIAL=stdio: the port is then the app's, which hands it to the editor's Serial
// Monitor over TCP.
//   program -> app: stdout, the bytes the sketch writes, unchanged ('\r' too);
//   app -> program: stdin, the bytes typed in the Serial Monitor and the state of the port,
//                   framed by UsbFrameDecoder.
// The program reads stdin without waiting, at every simulation step: what the app sends
// arrives at a step boundary, as USB frames arrive every millisecond on the real board.
#ifndef ARDUINO_SIM_USB_LINK_H
#define ARDUINO_SIM_USB_LINK_H

#include <cstddef>
#include <cstdint>

namespace arduinosim {

// app -> program framing: 0xFF starts a command, every other byte is data.
//   FF FF  data byte 0xFF
//   FF 00  the port was closed (DTR low: no Serial Monitor)
//   FF 01  the port was opened (DTR high: a Serial Monitor is connected)
// Other commands are ignored (room for more without breaking old programs).
constexpr uint8_t kUsbEscape = 0xFF;
constexpr uint8_t kUsbPortClosed = 0x00;
constexpr uint8_t kUsbPortOpen = 0x01;

class UsbFrameDecoder {
 public:
  // Data bytes go to data(byte), port changes to port(open). A command split across two
  // calls is kept until the next one.
  template <class Data, class Port>
  void feed(const uint8_t *p, size_t n, Data data, Port port) {
    for (size_t i = 0; i < n; i++) {
      const uint8_t c = p[i];
      if (!escaped_) {
        if (c == kUsbEscape)
          escaped_ = true;
        else
          data(c);
        continue;
      }
      escaped_ = false;
      if (c == kUsbEscape)
        data(c);
      else if (c == kUsbPortOpen)
        port(true);
      else if (c == kUsbPortClosed)
        port(false);
    }
  }

 private:
  bool escaped_ = false;
};

// The other end of the port. read() never waits: 0 when nothing has arrived.
class UsbHost {
 public:
  virtual ~UsbHost() = default;
  virtual size_t read(uint8_t *buf, size_t cap) = 0;
  virtual void write(const uint8_t *data, size_t n) = 0;
  virtual void flush() = 0;
};

// stdin/stdout of the program when ICARO_USB_SERIAL=stdio (usb_link.cpp), else nullptr.
UsbHost *stdioUsbHost();

// The core's side (arduino_sim.cpp): nullptr is the Webots console.
void setUsbHost(UsbHost *host);

}  // namespace arduinosim

#endif  // ARDUINO_SIM_USB_LINK_H
