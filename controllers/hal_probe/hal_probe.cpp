// hal_probe: robot controller for world tests. Uses icaro_hal like a sketch and
// talks to the test supervisor by radio, through devices in the robot's
// extensionSlot:
// - Receiver "command receiver": commands
//     "mix <vx> <vy> <turn> <maxDuty>"   omniMix duties, largest |duty| = maxDuty
//     "duty <d0> <d1> ..."               raw duty per motor
//     "reset heading"                    resetHeading()
//     "kick <power>"                     kick(power)
//     "dribbler <duty>"                  setDribbler(duty)
//     "led <i> <0|1>"                    setLed(i, on)
//     "hang"                             never comes back (test_stuck)
// - Emitter "telemetry emitter" (optional): after every step, every HAL reading as
//   "t=<ms>;ir=..;line=..;heading=..;gyro=..;us=..;mouth=0|1;battery=..;ready=0|1;
//   dribbler=<rad/s>;number=<robotNumber()>;start=<startSignal() 0|1>;enc=..;led=<state of each LED device>;cam=<w>,<h>,<mean r>,<mean g>,<mean b>
//   (cam only with a camera)"
//   (parse it with simmodels::Params, see libraries/sim_test/probe.h).
#include <webots/Device.hpp>
#include <webots/Emitter.hpp>
#include <webots/LED.hpp>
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
  } else if (command == "reset heading") {
    resetHeading();
    return;
  } else if (verb == "kick") {
    float power = 0;
    in >> power;
    std::printf("hal_probe: kick %.2f %s\n", static_cast<double>(power), kick(power) ? "fired" : "not ready");
    return;
  } else if (verb == "dribbler") {
    float d = 0;
    in >> d;
    setDribbler(d);
    return;
  } else if (verb == "led") {
    int i = -1, on = 0;
    in >> i >> on;
    setLed(i, on != 0);
    return;
  } else if (verb == "hang") {
    volatile bool forever = true;
    while (forever) {
    }
  } else {
    std::printf("hal_probe: unknown command \"%s\"\n", command.c_str());
    return;
  }
  for (int i = 0; i < n; i++) setMotor(i, duty[i]);
}

template <typename F>
static std::string list(int n, F value) {
  std::string s;
  char buf[32];
  for (int i = 0; i < n; i++) {
    std::snprintf(buf, sizeof buf, i ? ",%g" : "%g", static_cast<double>(value(i)));
    s += buf;
  }
  return s;
}

// What the LED device itself shows (checks that setLed reaches Webots).
static int ledDevice(int i) {
  auto *led = dynamic_cast<webots::LED *>(halRobot().getDevice("led " + std::to_string(i)));
  return led ? led->get() : -1;
}

static std::string telemetry() {
  char head[160];
  std::snprintf(head, sizeof head,
                "t=%u;heading=%.3f;gyro=%.3f;mouth=%d;battery=%.3f;ready=%d;dribbler=%.2f;number=%d;start=%d",
                halMillis(), static_cast<double>(headingDeg()), static_cast<double>(gyroZ()), ballInMouth() ? 1 : 0,
                static_cast<double>(batteryVolts()), kickerReady() ? 1 : 0, halDribblerSpeed(), robotNumber(),
                startSignal() ? 1 : 0);
  std::string out = std::string(head) + ";ir=" + list(irCount(), irPulseUs) + ";line=" + list(lineCount(), lineRead) +
                    ";us=" + list(ultrasonicCount(), ultrasonicCm) + ";enc=" + list(motorCount(), encoderCount) +
                    ";led=" + list(ledCount(), ledDevice);
  if (cameraWidth() > 0) {
    // Mean colour of the middle of the image.
    const int w = cameraWidth(), h = cameraHeight();
    double r = 0, g = 0, b = 0;
    int n = 0;
    for (int y = h / 3; y < 2 * h / 3; y++)
      for (int x = w / 3; x < 2 * w / 3; x++, n++) {
        const uint32_t p = cameraPixel(x, y);
        r += (p >> 16) & 255;
        g += (p >> 8) & 255;
        b += p & 255;
      }
    char cam[96];
    std::snprintf(cam, sizeof cam, ";cam=%d,%d,%.0f,%.0f,%.0f", w, h, r / n, g / n, b / n);
    out += cam;
  }
  return out;
}

// Optional device by name, without the warning of Robot::getDevice when missing.
static webots::Device *findDevice(webots::Robot &robot, const std::string &name) {
  for (int i = 0; i < robot.getNumberOfDevices(); i++)
    if (robot.getDeviceByIndex(i)->getName() == name) return robot.getDeviceByIndex(i);
  return nullptr;
}

int main() {
  halBegin();
  webots::Robot &robot = halRobot();
  const int step = static_cast<int>(robot.getBasicTimeStep());
  auto *rx = dynamic_cast<webots::Receiver *>(findDevice(robot, "command receiver"));
  if (rx) rx->enable(step);
  auto *tx = dynamic_cast<webots::Emitter *>(findDevice(robot, "telemetry emitter"));
  for (;;) {
    while (rx && rx->getQueueLength() > 0) {
      const char *data = static_cast<const char *>(rx->getData());
      apply(std::string(data, strnlen(data, rx->getDataSize())));
      rx->nextPacket();
    }
    halStep();
    if (tx) {
      const std::string t = telemetry();
      tx->send(t.c_str(), static_cast<int>(t.size()) + 1);
    }
  }
}
