// drive_probe: robot controller for world tests of the drive. Moves the robot with
// icaro_hal and icaro_common/omni.h, as a sketch would, on radio commands from the
// test supervisor (Receiver "command receiver" in the robot's extensionSlot):
//   "mix <vx> <vy> <turn> <maxDuty>"   omniMix duties, largest |duty| = maxDuty
//   "duty <d0> <d1> ...>"              raw duty per motor
#include <webots/Receiver.hpp>

#include <cstdio>
#include <cstring>
#include <sstream>
#include <string>
#include <vector>

#include "icaro_common/omni.h"
#include "icaro_hal/hal_webots.h"
#include "icaro_hal/icaro_hal.h"

static void apply(const std::string &command) {
  std::istringstream in(command);
  std::string verb;
  in >> verb;
  const int n = motorCount();
  std::vector<float> duty(n, 0.0f);
  if (verb == "mix") {
    float vx = 0, vy = 0, turn = 0, maxDuty = 0;
    in >> vx >> vy >> turn >> maxDuty;
    std::vector<float> angles(n);
    for (int i = 0; i < n; i++) angles[i] = motorAngleDeg(i);
    icaro::omniMix(angles.data(), n, vx, vy, turn, maxDuty, duty.data());
  } else if (verb == "duty") {
    for (int i = 0; i < n; i++) in >> duty[i];
  } else {
    std::printf("drive_probe: unknown command \"%s\"\n", command.c_str());
    return;
  }
  for (int i = 0; i < n; i++) setMotor(i, duty[i]);
}

int main() {
  halBegin();
  webots::Receiver *rx = halRobot().getReceiver("command receiver");
  rx->enable(static_cast<int>(halRobot().getBasicTimeStep()));
  for (;;) {
    while (rx->getQueueLength() > 0) {
      const char *data = static_cast<const char *>(rx->getData());
      apply(std::string(data, strnlen(data, rx->getDataSize())));
      rx->nextPacket();
    }
    halStep();
  }
}
