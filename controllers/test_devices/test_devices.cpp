// test_devices: sketches/prova_dispositivi on the virtual Teensy 4.1 reads chips the simulator
// knows only from the files of componenti/ (docs/ROADMAP.md fase 39): the CMPS12 and the INA219
// of the field i2cDevices, plus an SSD1306, a switch, a button, a potentiometer and a LED strip
// of the wiring. It reports each group of checks on the team radio; here:
// - every group is "ok";
// - the bearing the sketch read from the CMPS12 is the robot's direction from magnetic north
//   (+Y of the field), clockwise;
// - with ICARO_ADAFRUIT=1 (the CI job with the Adafruit libraries) the robot then runs
//   esempio_display (tests/adafruit/): Adafruit_SSD1306 and Adafruit_INA219.
#include <webots/Receiver.hpp>

#include <cmath>
#include <cstdlib>
#include <cstring>
#include <set>
#include <string>

#include "sim_test/sim_test.h"

namespace {

constexpr double kRunTimeout = 15;   // s of simulated time for the checks of a sketch
constexpr double kBearingTolDeg = 1.5;  // heading noise (0.2 deg), drift and the 0.1 deg of the register

struct Run {
  int done = -1;  // groups that failed, from "done <n>"
  int bearing = -1;  // 1/10 deg
  double yawAtBearing = 0;
  std::set<std::string> ok, bad;
};

class Bench {
 public:
  explicit Bench(webots::Supervisor &sup)
      : sup_(sup), robot_(sup.getFromDef("ROBOT")), rx_(sup.getReceiver("team listener")) {
    if (rx_) rx_->enable(simtest::stepMs(sup));
  }

  bool ready() const { return robot_ && rx_; }
  webots::Node *robot() { return robot_; }

  // Steps until the sketch says "done" or `seconds` pass.
  bool run(Run &r, double seconds) {
    const double t0 = sup_.getTime();
    while (r.done < 0) {
      if (sup_.getTime() - t0 >= seconds || sup_.step(simtest::stepMs(sup_)) == -1) return false;
      for (; rx_->getQueueLength() > 0; rx_->nextPacket()) read(r);
    }
    return true;
  }

 private:
  void read(Run &r) {
    const char *data = static_cast<const char *>(rx_->getData());
    const std::string msg(data, strnlen(data, static_cast<size_t>(rx_->getDataSize())));
    const size_t space = msg.find(' ');
    const std::string word = msg.substr(0, space), rest = space == std::string::npos ? "" : msg.substr(space + 1);
    if (word == "ok") r.ok.insert(rest);
    if (word == "bad") r.bad.insert(rest);
    if (word == "done") r.done = std::atoi(rest.c_str());
    if (word == "bearing") {
      r.bearing = std::atoi(rest.c_str());
      r.yawAtBearing = simtest::yawOf(robot_);
    }
  }

  webots::Supervisor &sup_;
  webots::Node *robot_;
  webots::Receiver *rx_;
};

}  // namespace

int main() {
  webots::Supervisor sup;
  Bench bench(sup);
  if (!simtest::check(bench.ready(), "world needs ROBOT and the receiver \"team listener\""))
    return simtest::finish(sup, "test_devices");
  Run r;
  simtest::check(bench.run(r, kRunTimeout), "no \"done\" within %.0f s", kRunTimeout);
  simtest::check(r.done == 0, "%d groups failed (details in the sketch's output)", r.done);
  for (const char *g : {"bus", "battery", "switches", "pot", "display", "strip", "compass", "current"})
    simtest::check(r.ok.count(g) == 1, "%s %s", g, r.bad.count(g) ? "failed" : "missing");
  // The robot's front is the chip's zero: clockwise from north, as the CMPS12 counts.
  const double deg = 180 / std::acos(-1.0);
  const double want = std::fmod(90 - r.yawAtBearing * deg + 720, 360), got = r.bearing / 10.0;
  simtest::check(r.bearing >= 0 && std::fabs(std::remainder(got - want, 360.0)) <= kBearingTolDeg,
                 "the CMPS12 says %.1f deg, the robot points at %.2f deg", got, want);
  const char *adafruit = std::getenv("ICARO_ADAFRUIT");
  if (adafruit && std::strcmp(adafruit, "1") == 0) {
    simtest::fieldOf(bench.robot(), "controller")->setSFString("esempio_display");
    Run a;
    simtest::check(bench.run(a, kRunTimeout) && a.done == 0 && a.ok.count("adafruit") == 1, "esempio_display failed");
  }
  return simtest::finish(sup, "test_devices");
}
