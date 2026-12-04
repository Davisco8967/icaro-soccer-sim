// test_pins: sketches/prova_pin on the virtual Teensy 4.1 reads and drives every device of
// the robot through its pins (default wiring of protos/IcaroRobot.proto) and compares each
// value with the icaro_hal.h function (docs/ROADMAP.md fase 12). It reports each group of
// checks on the team radio; here:
// - every group is "ok": button, kicker, IR (pulseIn), line (multiplexer), ultrasonic (echo),
//   battery, ball, encoder (decoded from the interrupts);
// - the motors, driven by the pins all forward, turn the robot in place;
// - the EEPROM keeps its byte when the controller of the robot starts again.
#include <webots/Receiver.hpp>

#include <cmath>
#include <cstdlib>
#include <cstring>
#include <set>
#include <string>

#include "sim_test/sim_test.h"

namespace {

const char *const kGroups[] = {"button", "kicker", "ir", "line", "ultrasonic", "battery", "ball", "encoder"};
constexpr double kRunTimeout = 10;   // s of simulated time for one run of the sketch
constexpr double kMinTurn = 1.0;     // rad the robot turns while its wheels are driven
constexpr double kMaxDrift = 0.03;   // m the centre may move meanwhile (all wheels alike: no translation)

struct Run {
  int eeprom = -1;  // byte 0 of the EEPROM at the start of the sketch
  int done = -1;    // groups that failed, from "done <n>"
  std::set<std::string> ok, bad;
  double turned = 0, drift = 0;
};

// Steps until the sketch says "done" (or the time runs out), with the robot's rotation.
Run play(webots::Supervisor &sup, webots::Node *robot, webots::Receiver *rx) {
  Run r;
  const double twoPi = 2 * std::acos(-1.0);
  const double x0 = robot->getPosition()[0], y0 = robot->getPosition()[1];
  double yaw = simtest::yawOf(robot);
  const double t0 = sup.getTime();
  while (r.done < 0 && sup.getTime() - t0 < kRunTimeout) {
    if (sup.step(simtest::stepMs(sup)) == -1) break;
    const double now = simtest::yawOf(robot);
    r.turned += std::remainder(now - yaw, twoPi);
    yaw = now;
    const double *p = robot->getPosition();
    r.drift = std::fmax(r.drift, simtest::norm2(p[0] - x0, p[1] - y0));
    for (; rx->getQueueLength() > 0; rx->nextPacket()) {
      const char *data = static_cast<const char *>(rx->getData());
      const std::string msg(data, strnlen(data, static_cast<size_t>(rx->getDataSize())));
      const size_t space = msg.find(' ');
      const std::string word = msg.substr(0, space), rest = space == std::string::npos ? "" : msg.substr(space + 1);
      if (word == "start") r.eeprom = std::atoi(rest.c_str());
      if (word == "ok") r.ok.insert(rest);
      if (word == "bad") r.bad.insert(rest);
      if (word == "done") r.done = std::atoi(rest.c_str());
    }
  }
  return r;
}

void checkRun(const Run &r, const char *which) {
  simtest::check(r.done >= 0, "%s run: no \"done\" from prova_pin within %.0f s", which, kRunTimeout);
  simtest::check(r.done <= 0, "%s run: %d groups failed (details in the output of prova_pin)", which, r.done);
  for (const char *g : kGroups) {
    simtest::check(r.ok.count(g) == 1, "%s run: %s %s", which, g, r.bad.count(g) ? "failed" : "missing");
  }
  simtest::check(std::fabs(r.turned) > kMinTurn, "%s run: the motors turned the robot by %.2f rad only", which,
                 r.turned);
  simtest::check(r.drift < kMaxDrift, "%s run: the robot moved %.3f m while turning in place", which, r.drift);
  simtest::info("%s run: EEPROM %d, %zu groups ok, turned %.2f rad, centre moved %.3f m", which, r.eeprom, r.ok.size(),
                r.turned, r.drift);
}

}  // namespace

int main() {
  webots::Supervisor sup;
  webots::Node *robot = sup.getFromDef("ROBOT");
  webots::Receiver *rx = sup.getReceiver("team listener");
  if (!simtest::check(robot && rx, "world needs ROBOT and the receiver \"team listener\""))
    return simtest::finish(sup, "test_pins");
  rx->enable(simtest::stepMs(sup));

  const Run first = play(sup, robot, rx);
  checkRun(first, "first");
  // The sketch starts again, as after a reset of the board: the EEPROM byte it wrote stays.
  robot->restartController();
  const Run second = play(sup, robot, rx);
  checkRun(second, "second");
  simtest::check(first.eeprom >= 0 && second.eeprom == (first.eeprom + 1) % 256,
                 "EEPROM byte 0: %d at the first start, %d at the second (expected one more)", first.eeprom,
                 second.eeprom);
  return simtest::finish(sup, "test_pins");
}
