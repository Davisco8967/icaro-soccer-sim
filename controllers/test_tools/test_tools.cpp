// test_tools: robot tools of docs/ROADMAP.md fase 8.
// - telemetry TRUE: the HAL writes logs/telemetry_<robot name>.csv with one row per step
//   (time, commands, every sensor); the robot drives for a while, then the file is read:
//   header columns, one row per 4 ms step, time increasing, the duty commands visible;
// - camera TRUE: the HAL camera gives an image of the configured size; looking down at the
//   carpet its middle is green;
// - LEDs (SPEC §5): setLed turns the LED devices on and off, one at a time, and the lit
//   LED glows in its colour.
#include <cmath>
#include <cstdio>
#include <fstream>
#include <sstream>
#include <string>
#include <vector>

#include "sim_test/probe.h"
#include "sim_test/sim_test.h"

using simtest::check;
using simtest::fieldOf;
using simtest::info;

namespace {

const char *kCsv = "../../logs/telemetry_telemetry_robot.csv";  // robot name "telemetry robot"

std::vector<std::string> split(const std::string &line) {
  std::vector<std::string> out;
  std::stringstream ss(line);
  std::string item;
  while (std::getline(ss, item, ',')) out.push_back(item);
  if (!line.empty() && line.back() == ',') out.push_back("");
  return out;
}

int column(const std::vector<std::string> &header, const std::string &name) {
  for (size_t i = 0; i < header.size(); i++)
    if (header[i] == name) return static_cast<int>(i);
  return -1;
}

}  // namespace

int main() {
  webots::Supervisor sup;
  simtest::Probe probe(sup, 1);
  probe.run(0.2);
  probe.send("mix 1 0 0 0.3");
  probe.run(0.5);
  probe.send("duty 0 0 0 0");
  probe.run(0.3);
  const double now = sup.getTime();

  // Telemetry.
  std::ifstream in(kCsv);
  if (check(in.good(), "no telemetry file %s", kCsv)) {
    std::string line;
    std::getline(in, line);
    const std::vector<std::string> header = split(line);
    for (const char *c : {"t", "heading", "battery", "motor0_duty", "motor3_speed", "ir15", "line0", "us3",
                          "dribbler_duty", "kicker_ready"})
      check(column(header, c) >= 0, "telemetry has no column %s", c);
    const int t = column(header, "t"), duty = column(header, "motor0_duty");
    int rows = 0, bad = 0;
    double lastT = -1, maxDuty = 0;
    while (std::getline(in, line)) {
      const std::vector<std::string> v = split(line);
      if (v.size() != header.size()) {
        bad++;
        continue;
      }
      const double tv = std::atof(v[t].c_str());
      if (tv <= lastT) bad++;
      lastT = tv;
      maxDuty = std::fmax(maxDuty, std::fabs(std::atof(v[duty].c_str())));
      rows++;
    }
    const int expected = static_cast<int>(now / (sup.getBasicTimeStep() / 1000));
    info("telemetry: %zu columns, %d rows (about %d steps), last t %.3f s, largest |motor0 duty| %.2f",
         header.size(), rows, expected, lastT, maxDuty);
    check(bad == 0, "%d telemetry rows with the wrong number of fields or time not increasing", bad);
    check(std::abs(rows - expected) <= 3, "%d telemetry rows, expected one per step (%d)", rows, expected);
    check(maxDuty > 0.2, "telemetry does not show the drive commands");
  }

  // Camera.
  const std::vector<double> cam = probe.list("cam");
  if (check(cam.size() == 5, "no camera in the telemetry")) {
    info("camera %gx%g, middle of the image r=%.0f g=%.0f b=%.0f", cam[0], cam[1], cam[2], cam[3], cam[4]);
    check(cam[0] == 160 && cam[1] == 120, "camera %gx%g, expected 160x120", cam[0], cam[1]);
    check(cam[3] > cam[2] + 10 && cam[3] > cam[4] + 10, "camera does not see the green carpet");
  }
  // LEDs: the default robot has a red "led 0" and a green "led 1".
  const std::vector<double> off = probe.list("led");
  probe.send("led 1 1");
  probe.run(0.1);
  const std::vector<double> on = probe.list("led");
  probe.send("led 1 0");
  probe.send("led 0 1");
  probe.run(0.1);
  const std::vector<double> swapped = probe.list("led");
  info("LEDs: off %zu values, after led 1 on: %s, after swap: %s", off.size(),
       on.size() == 2 ? (on[0] == 0 && on[1] == 1 ? "0,1" : "wrong") : "?",
       swapped.size() == 2 ? (swapped[0] == 1 && swapped[1] == 0 ? "1,0" : "wrong") : "?");
  check(off.size() == 2 && off[0] == 0 && off[1] == 0, "the robot should start with 2 LEDs off");
  check(on.size() == 2 && on[0] == 0 && on[1] == 1, "setLed(1, true) did not light only LED 1");
  check(swapped.size() == 2 && swapped[0] == 1 && swapped[1] == 0, "setLed(0, true), setLed(1, false) did not swap");
  return simtest::finish(sup, "test_tools");
}
