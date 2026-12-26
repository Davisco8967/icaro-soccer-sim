// main() of a sketch in the simulator (docs/SPEC.md §5, docs/TEENSY_VIRTUALE.md §3):
// halBegin(), the pins wired to the robot (IcaroRobot field `wiring`), setup() once, then
// loop() over and over. Serial is the Webots console, or the app's USB port when the app
// started the program (arduino_sim/usb_link.h).
// - Real board (Teensy): loop() runs continuously, as on the board; every call to the core
//   costs its CPU time and time moves on with it (yield() after every loop()).
// - Generic board: a loop() that does not advance time itself (delay, halStep) takes one
//   simulation step, so the sketch runs once per basicTimeStep at most.
#include <cstdio>
#include <string>

#include "Arduino.h"
#include "arduino_sim/hal_robot_io.h"
#include "arduino_sim/pin_bus.h"
#include "arduino_sim/usb_link.h"
#include "icaro_hal.h"

int main() {
  arduinosim::setUsbHost(arduinosim::stdioUsbHost());  // before anything is printed
  halBegin();
  arduinosim::setStepUs(halSimStepUs());
  static arduinosim::HalRobotIo io;
  static arduinosim::WiredRobot robot(io, halSimWiring(), arduinosim::nowNs(),
                                      static_cast<uint64_t>(halSimStepUs()) * 1000, halSimI2cDevices());
  arduinosim::setPinBus(&robot);
  halSimLivePins([] { return robot.pinsJson(arduinosim::nowNs()); });
  halSimLivePanel([] { return robot.panelJson(); });
  arduinosim::setEepromFile(std::string(halSimDataDir()) + "eeprom_" + halSimRobotName() + ".bin");
  if (arduinosim::board().real)
    for (const std::string &p : robot.problems()) std::fprintf(stderr, "%s\n", p.c_str());
  setup();
  if (arduinosim::board().real) {
    for (;;) {
      loop();
      yield();
    }
  }
  for (;;) {
    const uint32_t before = halMicros();
    loop();
    if (halMicros() == before) arduinosim::stepNow();
  }
}
