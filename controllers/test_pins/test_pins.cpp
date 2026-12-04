// test_pins: sketches/prova_pin on the virtual Teensy 4.1 reads and drives every device of
// the robot through its pins (default wiring of protos/IcaroRobot.proto) and compares each
// value with the icaro_hal.h function (docs/ROADMAP.md fase 12). It reports each group of
// checks on the team radio; here:
// - every group is "ok": button, kicker, IR (pulseIn), line (multiplexer), ultrasonic (echo),
//   battery, ball, encoder (decoded from the interrupts);
// - the motors, driven by the pins all forward, turn the robot in place;
// - the referee's stop and start reach the button pin (Communication Module, "switch");
// - the EEPROM keeps its byte when the controller of the robot starts again.
#include <webots/Emitter.hpp>
#include <webots/Receiver.hpp>

#include <cmath>
#include <cstdlib>
#include <cstring>
#include <set>
#include <string>

#include "sim_test/sim_test.h"

namespace {

const char *const kGroups[] = {"button", "kicker", "ir", "line", "ultrasonic", "battery", "ball", "encoder"};
constexpr double kRunTimeout = 10;     // s of simulated time for the checks of the sketch
constexpr double kSignalTimeout = 0.1;  // s for the referee's signal to reach the pin and the radio
constexpr double kMinTurn = 1.0;       // rad the robot turns while its wheels are driven
constexpr double kMaxDrift = 0.03;     // m the centre may move meanwhile (all wheels alike: no translation)

struct Run {
  int eeprom = -1;  // byte 0 of the EEPROM at the start of the sketch
  int done = -1;    // groups that failed, from "done <n>"
  std::set<std::string> ok, bad;
  double turned = 0, drift = 0;
};

class Bench {
 public:
  explicit Bench(webots::Supervisor &sup)
      : sup_(sup),
        robot_(sup.getFromDef("ROBOT")),
        rx_(sup.getReceiver("team listener")),
        referee_(sup.getEmitter("referee emitter")) {
    if (rx_) rx_->enable(simtest::stepMs(sup));
  }

  bool ready() const { return robot_ && rx_ && referee_; }
  webots::Node *robot() { return robot_; }

  // Steps until `until(run)` holds or `seconds` pass, reading the messages of prova_pin and
  // following the rotation of the robot. False on timeout.
  template <typename F>
  bool stepUntil(Run &r, double seconds, F until) {
    const double twoPi = 2 * std::acos(-1.0);
    const double x0 = robot_->getPosition()[0], y0 = robot_->getPosition()[1];
    double yaw = simtest::yawOf(robot_);
    const double t0 = sup_.getTime();
    while (!until(r)) {
      if (sup_.getTime() - t0 >= seconds || sup_.step(simtest::stepMs(sup_)) == -1) return false;
      const double now = simtest::yawOf(robot_);
      r.turned += std::remainder(now - yaw, twoPi);
      yaw = now;
      const double *p = robot_->getPosition();
      r.drift = std::fmax(r.drift, simtest::norm2(p[0] - x0, p[1] - y0));
      for (; rx_->getQueueLength() > 0; rx_->nextPacket()) read(r);
    }
    return true;
  }

  void signal(const char *cmd) { referee_->send(cmd, static_cast<int>(std::strlen(cmd))); }

 private:
  void read(Run &r) {
    const char *data = static_cast<const char *>(rx_->getData());
    const std::string msg(data, strnlen(data, static_cast<size_t>(rx_->getDataSize())));
    const size_t space = msg.find(' ');
    const std::string word = msg.substr(0, space), rest = space == std::string::npos ? "" : msg.substr(space + 1);
    if (word == "start") r.eeprom = std::atoi(rest.c_str());
    if (word == "ok") r.ok.insert(rest);
    if (word == "bad") r.bad.insert(rest);
    if (word == "done") r.done = std::atoi(rest.c_str());
  }

  webots::Supervisor &sup_;
  webots::Node *robot_;
  webots::Receiver *rx_;
  webots::Emitter *referee_;
};

// One start of the sketch: its checks, then the referee's stop and start on the button pin.
Run play(Bench &bench, const char *which) {
  Run r;
  bench.stepUntil(r, kRunTimeout, [](const Run &x) { return x.done >= 0; });
  simtest::check(r.done >= 0, "%s run: no \"done\" from prova_pin within %.0f s", which, kRunTimeout);
  simtest::check(r.done <= 0, "%s run: %d groups failed (details in the output of prova_pin)", which, r.done);
  for (const char *g : kGroups)
    simtest::check(r.ok.count(g) == 1, "%s run: %s %s", which, g, r.bad.count(g) ? "failed" : "missing");
  simtest::check(std::fabs(r.turned) > kMinTurn, "%s run: the motors turned the robot by %.2f rad only", which,
                 r.turned);
  simtest::check(r.drift < kMaxDrift, "%s run: the robot moved %.3f m while turning in place", which, r.drift);
  // The referee's command, and the group prova_pin reports when the pin follows it.
  const struct {
    const char *cmd, *group;
  } signals[] = {{"stop", "stop"}, {"start", "play"}};
  for (const auto &s : signals) {
    bench.signal(s.cmd);
    const std::string g = s.group;
    const bool seen = bench.stepUntil(r, kSignalTimeout, [&](const Run &x) { return x.ok.count(g) || x.bad.count(g); });
    simtest::check(seen && r.ok.count(g), "%s run: referee \"%s\" %s on the button pin", which, s.cmd,
                   seen ? "differs from startSignal()" : "not seen");
  }
  simtest::info("%s run: EEPROM %d, %zu groups ok, turned %.2f rad, centre moved %.3f m", which, r.eeprom, r.ok.size(),
                r.turned, r.drift);
  return r;
}

}  // namespace

int main() {
  webots::Supervisor sup;
  Bench bench(sup);
  if (!simtest::check(bench.ready(), "world needs ROBOT, the receiver \"team listener\" and the \"referee emitter\""))
    return simtest::finish(sup, "test_pins");
  const Run first = play(bench, "first");
  // The sketch starts again, as after a reset of the board: the EEPROM byte it wrote stays.
  bench.robot()->restartController();
  const Run second = play(bench, "second");
  simtest::check(first.eeprom >= 0 && second.eeprom == (first.eeprom + 1) % 256,
                 "EEPROM byte 0: %d at the first start, %d at the second (expected one more)", first.eeprom,
                 second.eeprom);
  return simtest::finish(sup, "test_pins");
}
