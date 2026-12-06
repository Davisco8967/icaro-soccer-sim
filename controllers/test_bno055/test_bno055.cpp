// test_bno055: sketches/prova_bno055 on the virtual Teensy 4.1 reads the BNO055 of the default
// wiring (imu = bno055 i2c=0x28, Wire) through its registers (docs/ROADMAP.md fase 13). It
// reports each group of checks on the team radio; here:
// - every group is "ok": start-up time, ids, bus time, mode switch, gravity and heading equal
//   to headingDeg() with the robot still, the same while it turns, magnetometer, reset;
// - the absolute heading (NDOF) is the robot's direction from magnetic north (+Y of the field,
//   sim_models/bno055.h), clockwise;
// - with ICARO_ADAFRUIT=1 (the CI job with the Adafruit libraries) the robot then runs
//   esempio_bno055 (tests/adafruit/), Adafruit_BNO055 in IMU mode, whose heading must follow
//   headingDeg().
#include <webots/Receiver.hpp>

#include <cmath>
#include <cstdlib>
#include <cstring>
#include <initializer_list>
#include <set>
#include <string>

#include "sim_models/bno055.h"
#include "sim_test/sim_test.h"

namespace {

constexpr double kRunTimeout = 15;   // s of simulated time for the checks of a sketch
constexpr double kNdofTolDeg = 1.5;  // heading noise (0.2 deg) and drift of a few seconds

struct Run {
  int done = -1;  // groups that failed, from "done <n>"
  int ndof = -1;  // absolute heading, 1/16 deg
  double yawAtNdof = 0;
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
    if (word == "ndof") {
      r.ndof = std::atoi(rest.c_str());
      r.yawAtNdof = simtest::yawOf(robot_);
    }
  }

  webots::Supervisor &sup_;
  webots::Node *robot_;
  webots::Receiver *rx_;
};

void checkRun(Bench &bench, const char *sketch, std::initializer_list<const char *> groups) {
  Run r;
  const double yaw0 = simtest::yawOf(bench.robot());
  simtest::check(bench.run(r, kRunTimeout), "%s: no \"done\" within %.0f s", sketch, kRunTimeout);
  simtest::check(r.done == 0, "%s: %d groups failed (details in its output)", sketch, r.done);
  for (const char *g : groups)
    simtest::check(r.ok.count(g) == 1, "%s: %s %s", sketch, g, r.bad.count(g) ? "failed" : "missing");
  if (r.ok.count("ndof")) {
    // Heading clockwise from magnetic north, the robot's front being the chip's +Y (P1).
    const double deg = 180 / std::acos(-1.0);
    const double want = std::fmod(simmodels::bno055::northDeg - r.yawAtNdof * deg + 720, 360);
    const double got = r.ndof / 16.0;
    const double diff = std::fabs(std::remainder(got - want, 360.0));
    simtest::check(r.ndof >= 0 && diff <= kNdofTolDeg, "%s: absolute heading %.2f deg, the robot points at %.2f deg",
                   sketch, got, want);
    simtest::info("%s: absolute heading %.2f deg, expected %.2f (turned %.2f rad)", sketch, got, want,
                  std::remainder(simtest::yawOf(bench.robot()) - yaw0, 2 * std::acos(-1.0)));
  }
}

}  // namespace

int main() {
  webots::Supervisor sup;
  Bench bench(sup);
  if (!simtest::check(bench.ready(), "world needs ROBOT and the receiver \"team listener\""))
    return simtest::finish(sup, "test_bno055");
  checkRun(bench, "prova_bno055", {"boot", "ids", "bus", "mode", "rest", "turn", "ndof", "reset"});
  const char *adafruit = std::getenv("ICARO_ADAFRUIT");
  if (adafruit && std::strcmp(adafruit, "1") == 0) {
    // The same robot with the Adafruit libraries (the CI copies the sketch into sketches/).
    simtest::fieldOf(bench.robot(), "controller")->setSFString("esempio_bno055");
    checkRun(bench, "esempio_bno055", {"adafruit"});
  }
  return simtest::finish(sup, "test_bno055");
}
