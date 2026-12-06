// test_match_short: a 2 v 2 match of 2 x 30 s with the referee (worlds/test_match_short.wbt,
// docs/ROADMAP.md fase 7). Waits for the end, then reads the referee log:
// - every line is a valid JSON object with a time "t" and an "event";
// - the match went through start, kick-off, play, half time and end;
// - times never go backwards;
// - the replay (Webots HTML animation, referee --record) was written;
// - the poses (referee --poses, docs/ROADMAP.md fase 17): the header, a row every 0.1 s of the
//   match with the phase and a state "in" or "out" for each robot.
// It also prints a digest of the positions of the ball and the robots at every step:
// scripts/run_worlds.py runs this world twice and the digests must match (same seed, same
// match: docs/SPEC.md §7).
// A crashed robot controller makes Webots print a warning, which fails the world anyway.
#include <webots/Supervisor.hpp>

#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <map>
#include <string>
#include <vector>

#include "sim_test/digest.h"
#include "sim_test/json_check.h"
#include "sim_test/sim_test.h"

using simtest::check;
using simtest::info;

namespace {

const char *kLog = "../../build/test_match_short.jsonl";  // written by the referee (controllerArgs)
const char *kReplay = "../../build/test_match_short_replay/replay";  // .html, .json
const char *kPoses = "../../build/test_match_short_poses.csv";
const char *kPosesHeader =
    "t,half,phase,ball_x,ball_y,Y1_x,Y1_y,Y1_yaw,Y1_state,Y2_x,Y2_y,Y2_yaw,Y2_state,B1_x,B1_y,B1_yaw,B1_state,"
    "B2_x,B2_y,B2_yaw,B2_state";

// Comma separated fields of a CSV line (no quoting: the referee writes numbers and words).
std::vector<std::string> splitCsv(const std::string &line) {
  std::vector<std::string> out(1);
  for (char c : line) {
    if (c == ',')
      out.emplace_back();
    else if (c != '\r')
      out.back() += c;
  }
  return out;
}

// The poses of the referee: header, rows 0.1 s apart over the match, phases and states.
void checkPoses(double matchEnd) {
  std::ifstream in(kPoses);
  if (!check(in.good(), "no poses at %s", kPoses)) return;
  std::string line;
  std::getline(in, line);
  if (!line.empty() && line.back() == '\r') line.pop_back();
  check(line == kPosesHeader, "poses header: %s", line.c_str());
  int rows = 0, play = 0, bad = 0;
  double lastT = -1;
  while (std::getline(in, line)) {
    const std::vector<std::string> f = splitCsv(line);
    if (f.size() != 21) {
      bad++;
      continue;
    }
    const double t = std::atof(f[0].c_str());
    if (lastT >= 0 && (t - lastT < 0.09 || t - lastT > 0.11)) bad++;
    lastT = t;
    play += f[2] == "play";
    for (int k = 8; k < 21; k += 4) bad += f[k] != "in" && f[k] != "out";
    rows++;
  }
  info("poses: %d rows, %d during play, last at %.2f s", rows, play, lastT);
  check(bad == 0, "poses: %d bad rows or steps", bad);
  check(rows >= static_cast<int>(matchEnd * 10) - 2 && lastT <= matchEnd + 0.11, "poses: %d rows up to %.2f s for a "
        "match ending at %.2f s", rows, lastT, matchEnd);
  check(play > rows / 2, "poses: only %d rows during play out of %d", play, rows);
}

long fileSize(const std::string &path) {
  std::ifstream f(path, std::ios::binary | std::ios::ate);
  return f.good() ? static_cast<long>(f.tellg()) : -1;
}

// Value of "key" in a flat JSON line written by Python's json.dumps.
std::string field(const std::string &line, const std::string &key) {
  const std::string tag = "\"" + key + "\": ";
  const size_t p = line.find(tag);
  if (p == std::string::npos) return "";
  size_t a = p + tag.size(), b = a;
  if (line[a] == '"') {
    b = line.find('"', a + 1);
    return line.substr(a + 1, b - a - 1);
  }
  while (b < line.size() && line[b] != ',' && line[b] != '}') b++;
  return line.substr(a, b - a);
}

}  // namespace

int main() {
  webots::Supervisor sup;
  // Two halves of 30 s, plus the kick-off pauses.
  simtest::Digest digest;
  std::vector<webots::Node *> nodes;
  for (const char *def : {"BALL", "Y1", "Y2", "B1", "B2"})
    if (webots::Node *n = sup.getFromDef(def)) nodes.push_back(n);
  check(nodes.size() == 5, "the world needs BALL, Y1, Y2, B1 and B2");
  while (sup.getTime() < 62 - 1e-9) {
    if (sup.step(static_cast<int>(sup.getBasicTimeStep())) == -1) return 0;
    for (webots::Node *n : nodes) digest.add(n->getPosition(), 3);
  }
  std::printf("DIGEST test_match_short %s\n", digest.hex().c_str());
  std::fflush(stdout);
  std::ifstream in(kLog);
  if (!check(in.good(), "no referee log at %s", kLog)) return simtest::finish(sup, "test_match_short");
  std::map<std::string, int> count;
  std::string line;
  int lines = 0;
  double lastT = -1, matchEnd = 0;
  while (std::getline(in, line)) {
    lines++;
    check(simtest::jsonValid(line) && !line.empty() && line[0] == '{', "line %d is not a JSON object: %s", lines,
          line.c_str());
    const std::string event = field(line, "event"), t = field(line, "t");
    check(!event.empty() && !t.empty(), "line %d has no \"t\" or \"event\"", lines);
    const double tv = std::atof(t.c_str());
    check(tv >= lastT, "line %d: time goes backwards (%.3f after %.3f)", lines, tv, lastT);
    lastT = tv;
    count[event]++;
    if (event == "match_end") matchEnd = tv;
  }
  for (const auto &kv : count) info("%-17s %d", kv.first.c_str(), kv.second);
  for (const char *e : {"match_start", "kickoff", "play", "half_time", "match_end"})
    check(count[e] > 0, "no \"%s\" event in the log", e);
  check(count["match_start"] == 1 && count["half_time"] == 1 && count["match_end"] == 1,
        "match_start, half_time and match_end must appear exactly once");
  const long html = fileSize(std::string(kReplay) + ".html"), json = fileSize(std::string(kReplay) + ".json");
  info("replay: %ld bytes of html, %ld bytes of animation", html, json);
  check(html > 0 && json > 10000, "replay not written (%s.html / .json)", kReplay);
  checkPoses(matchEnd);
  return simtest::finish(sup, "test_match_short");
}
