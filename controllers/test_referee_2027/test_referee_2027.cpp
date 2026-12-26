// test_referee_2027: the referee with the 2027 rules (worlds/test_referee_2027.wbt,
// docs/ROADMAP.md fase 18). Four IcaroRobot run hal_probe: this supervisor makes each of them
// spin in place while its startSignal() is true and stand still otherwise, like a sketch
// that obeys the referee. Then, in order:
// - kick-off: every robot sees stop, then start; nobody is called for an early start;
// - yellow 2 is laid on its side: damaged ("flipped") after a second, parked;
// - while it is out of play only yellow 2 sees stop (per robot stop), the others play;
// - after the penalty it comes back upright on the field;
// - a ball on the roof of the blue goal is no goal; inside the goal it is;
// - at the kick-off after the goal blue 2 goes on spinning: damaged ("early_start");
// - the human referee (control.json, as the app writes it) pauses the game: everybody sees
//   stop; then resumes it;
// - yellow 1 touches a wall: out, and still out after its penalty while nothing interrupts the
//   game; blue 1 against yellow 2 on its pushing line, without the ball: pushing, the ball
//   moves, and yellow 1 comes back in a corner of its own half, facing its goal.
#include <webots/Node.hpp>
#include <webots/Supervisor.hpp>

#include <cmath>
#include <cstdio>
#include <fstream>
#include <string>
#include <vector>

#include "sim_test/json_check.h"
#include "sim_test/probe.h"
#include "sim_test/sim_test.h"

using simtest::check;
using simtest::info;
using simtest::jsonField;

namespace {

const char *kLog = "../../build/test_referee_2027.jsonl";  // referee controllerArgs
const char *kControl = "../../build/test_referee_2027_control.json";
const char *kNames[] = {"Y1", "Y2", "B1", "B2"};
constexpr int kRobots = 4;
constexpr int kY1 = 0, kY2 = 1, kB1 = 2, kB2 = 3;
constexpr double kBallR = 0.04267 / 2;
constexpr double kRoofTop = 0.11;  // goal: 10 cm inside, 1 cm panels (protos/RCJInfraredField.proto)
constexpr double kGoalMouth = 1.075;
constexpr double kGoalDepth = 0.074;

struct Event {
  double t = -1;
  std::string line;
};

// Events of a kind in the referee log, in order.
std::vector<Event> events(const std::string &kind) {
  std::vector<Event> out;
  std::ifstream in(kLog);
  std::string line;
  while (std::getline(in, line))
    if (jsonField(line, "event") == kind) out.push_back({std::atof(jsonField(line, "t").c_str()), line});
  return out;
}

class Test {
 public:
  explicit Test(webots::Supervisor &sup) : sup_(sup), step_(simtest::stepMs(sup)) {
    for (int k = 0; k < kRobots; k++) {
      const std::string receiver = std::string("telemetry ") + kNames[k];
      probes_.emplace_back(sup, 11 + k, receiver.c_str());
      nodes_.push_back(sup.getFromDef(kNames[k]));
    }
    ball_ = sup.getFromDef("BALL");
  }

  bool ready() const {
    for (webots::Node *n : nodes_)
      if (!n) return false;
    return ball_ != nullptr;
  }

  // Steps until simulated time t, every robot obeying the start signal (but the cheats).
  bool runUntil(double t) {
    while (sup_.getTime() < t - 1e-9) {
      if (sup_.step(step_) == -1) return false;
      for (int k = 0; k < kRobots; k++) {
        probes_[k].poll();
        const bool spin = start(k) == 1 || cheat[k];
        const std::string cmd = spin ? "mix 0 0 1 0.3" : "duty 0 0 0 0";
        if (cmd != sent_[k]) {
          probes_[k].send(cmd);
          sent_[k] = cmd;
        }
      }
    }
    return true;
  }

  int start(int k) const { return static_cast<int>(probes_[k].value("start", -1)); }

  // Robots seeing start: a string like "1101" (Y1 Y2 B1 B2).
  std::string starts() const {
    std::string s;
    for (int k = 0; k < kRobots; k++) s += start(k) == 1 ? '1' : start(k) == 0 ? '0' : '?';
    return s;
  }

  webots::Node *node(int k) const { return nodes_[k]; }
  webots::Node *ball() const { return ball_; }
  bool cheat[kRobots] = {false, false, false, false};

 private:
  webots::Supervisor &sup_;
  int step_;
  std::vector<simtest::Probe> probes_;
  std::vector<webots::Node *> nodes_;
  webots::Node *ball_ = nullptr;
  std::string sent_[kRobots];
};

double upAxisZ(webots::Node *n) { return n->getOrientation()[8]; }  // cos of the tilt

void writeControl(const char *commands) {
  std::ofstream out(kControl);
  out << "{\"commands\": [" << commands << "]}\n";
}

// The one event of a kind for a robot, or an empty Event.
Event eventFor(const std::string &kind, const char *robot) {
  for (const Event &e : events(kind))
    if (jsonField(e.line, "robot") == robot) return e;
  return {};
}

}  // namespace

int main() {
  webots::Supervisor sup;
  Test test(sup);
  if (!check(test.ready(), "the world needs BALL, Y1, Y2, B1 and B2"))
    return simtest::finish(sup, "test_referee_2027");

  // Kick-off: stop for everybody, then start; robots that obey are not early.
  if (!test.runUntil(0.5)) return 0;
  check(test.starts() == "0000", "kick-off: robots see %s, all stop expected", test.starts().c_str());
  if (!test.runUntil(2.0)) return 0;
  check(test.starts() == "1111", "play: robots see %s, all start expected", test.starts().c_str());
  check(events("damaged").empty(), "a robot obeying the start signal was called damaged");

  // Yellow 2 on its side.
  const double *p = test.node(kY2)->getPosition();
  const double flipAt = 3.0;
  if (!test.runUntil(flipAt)) return 0;
  simtest::fieldOf(test.node(kY2), "translation")->setSFVec3f(std::vector<double>{p[0], p[1], 0.12}.data());
  simtest::fieldOf(test.node(kY2), "rotation")->setSFRotation(std::vector<double>{1, 0, 0, 1.5708}.data());
  test.node(kY2)->resetPhysics();
  if (!test.runUntil(5.0)) return 0;
  const Event flipped = eventFor("damaged", "Y2");
  info("Y2 turned over at %.2f s, damaged at %.3f s: %s", flipAt, flipped.t, flipped.line.c_str());
  check(flipped.t >= flipAt + 0.9 && flipped.t <= flipAt + 1.6 && jsonField(flipped.line, "reason") == "flipped",
        "Y2 on its side: damaged (flipped) about 1 s later expected");

  // Out of play: only yellow 2 sees stop.
  int wrong = 0, samples = 0;
  while (sup.getTime() < 7.0 - 1e-9) {
    if (!test.runUntil(sup.getTime() + 0.1)) return 0;
    samples++;
    wrong += test.starts() != "1011";
  }
  check(wrong == 0, "Y2 out of play: %d of %d samples where the robots did not see 1011 (last %s)", wrong, samples,
        test.starts().c_str());

  // Back after the penalty (6 s), upright, on the field.
  if (!test.runUntil(flipped.t + 6.6)) return 0;
  const Event back = eventFor("robot_return", "Y2");
  const double *q = test.node(kY2)->getPosition();
  info("Y2 back at %.3f s at (%.3f, %.3f), up axis z %.3f", back.t, q[0], q[1], upAxisZ(test.node(kY2)));
  check(back.t > 0 && std::fabs(back.t - flipped.t - 6.0) < 0.1, "Y2 back 6 s after the damage expected");
  check(upAxisZ(test.node(kY2)) > 0.98 && std::fabs(q[1]) < 0.91 && std::fabs(q[0]) < 1.215,
        "Y2 back upright on the field expected");
  check(test.starts() == "1111", "after the return the robots see %s, all start expected", test.starts().c_str());

  // A ball on the roof of the blue goal is no goal.
  const double roofAt = sup.getTime();
  const double roofX = kGoalMouth + kGoalDepth / 2;
  simtest::fieldOf(test.ball(), "translation")
      ->setSFVec3f(std::vector<double>{roofX, 0.0, kRoofTop + kBallR + 0.001}.data());
  test.ball()->resetPhysics();
  if (!test.runUntil(roofAt + 2.0)) return 0;
  const double *b = test.ball()->getPosition();
  info("ball on the roof: (%.3f, %.3f, %.3f)", b[0], b[1], b[2]);
  check(b[2] > kRoofTop && std::fabs(b[0] - roofX) < 0.02,
        "the ball must stay on the roof for the test to mean anything");
  check(events("goal").empty(), "a ball on the goal roof is no goal");

  // Inside the goal it is; blue 2 cheats at the kick-off that follows.
  test.cheat[kB2] = true;
  const double goalAt = sup.getTime();
  // Against the back of the goal, under the roof.
  simtest::fieldOf(test.ball(), "translation")
      ->setSFVec3f(std::vector<double>{kGoalMouth + kGoalDepth - kBallR - 0.002, 0.0, kBallR}.data());
  test.ball()->resetPhysics();
  if (!test.runUntil(goalAt + 2.0)) return 0;
  const std::vector<Event> goals = events("goal");
  check(goals.size() == 1 && jsonField(goals.empty() ? "" : goals[0].line, "team") == "yellow",
        "ball inside the blue goal: one goal for yellow expected");
  const Event early = eventFor("damaged", "B2");
  info("goal at %.3f s, B2 damaged at %.3f s: %s", goals.empty() ? -1.0 : goals[0].t, early.t, early.line.c_str());
  check(!goals.empty() && early.t >= goals[0].t && early.t < goals[0].t + 1.0 &&
            jsonField(early.line, "reason") == "early_start",
        "B2 spinning before the start signal: damaged (early_start) at the kick-off expected");
  test.cheat[kB2] = false;
  check(events("damaged").size() == 2, "only Y2 and B2 damaged expected, %zu damaged events",
        events("damaged").size());

  // The human referee: pause, then resume (control.json as the app writes it).
  if (!test.runUntil(goalAt + 3.0)) return 0;
  check(test.starts() == "1110", "play after the kick-off: robots see %s, 1110 expected", test.starts().c_str());
  writeControl("{\"id\": 1, \"do\": \"pause\"}");
  const double pauseAt = sup.getTime();
  if (!test.runUntil(pauseAt + 1.0)) return 0;
  check(events("paused").size() == 1, "control.json pause: no paused event");
  check(test.starts() == "0000", "paused: robots see %s, all stop expected", test.starts().c_str());
  writeControl("{\"id\": 1, \"do\": \"pause\"}, {\"id\": 2, \"do\": \"resume\"}");
  if (!test.runUntil(pauseAt + 2.0)) return 0;
  check(events("paused").size() == 1 && events("resumed").size() == 1, "control.json resume: no resumed event");
  check(test.starts() == "1110", "resumed: robots see %s, 1110 expected", test.starts().c_str());

  // Out of bounds, back only at an interruption (rules 2027).
  simtest::place(test.node(kY1), -0.3, 0.91 - 0.103, 0);
  const double wallAt = sup.getTime();
  if (!test.runUntil(wallAt + 7.5)) return 0;
  const Event out = eventFor("out_of_bounds", "Y1");
  check(out.t >= wallAt && out.t < wallAt + 0.1, "Y1 against the wall: out of bounds expected");
  check(eventFor("robot_return", "Y1").t < 0 && test.starts() == "0111",
        "Y1 after its 6 s, nothing interrupted: still out expected, robots see %s", test.starts().c_str());
  simtest::place(test.node(kY2), -0.86, 0, 0);
  simtest::place(test.node(kB1), -0.86 + 2 * 0.1085 + 0.004, 0, 0);
  const double pushAt = sup.getTime();
  if (!test.runUntil(pushAt + 0.5)) return 0;
  const std::vector<Event> pushes = events("pushing");
  check(pushes.size() == 1 && pushes[0].t < pushAt + 0.1, "defender on its pushing line: one pushing expected, %zu found",
        pushes.size());
  const Event corner = eventFor("robot_return", "Y1");
  const double *c = test.node(kY1)->getPosition();
  info("pushing at %.3f s, Y1 back at %.3f s at (%.3f, %.3f)", pushes.empty() ? -1.0 : pushes[0].t, corner.t, c[0], c[1]);
  check(!pushes.empty() && std::fabs(corner.t - pushes[0].t) < 1e-6, "Y1 back at the pushing expected");
  check(c[0] < -0.85 && c[0] > -0.97 && std::fabs(c[1]) > 0.55 && std::fabs(c[1]) < 0.67,
        "Y1 back in a corner of its own half, off the white lines expected");
  check(test.starts() == "1111", "after the pushing the robots see %s, all start expected", test.starts().c_str());
  return simtest::finish(sup, "test_referee_2027");
}
