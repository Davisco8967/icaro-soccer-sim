// The hall around the field (protos/RCJHall.proto), as the omni camera needs it: the flicker
// of its lights, which Webots does not render. A robot is not a supervisor and cannot read
// other nodes, so the camera reads the RCJHall fields from the world file
// (Robot::getWorldPath): a change made in the scene tree counts after the world is saved
// (the app and scripts/match.py always write the world they start). Pure C++.
#ifndef SIM_MODELS_HALL_H
#define SIM_MODELS_HALL_H

#include <cctype>
#include <cstdlib>
#include <string>

namespace simmodels {

// Defaults of the RCJHall fields (tests/unit/test_knobs.py checks them against the PROTO).
constexpr double kHallFlicker = 0;
constexpr double kHallMainsHz = 50;

struct Hall {
  bool present = false;     // the world has an RCJHall
  double flicker = kHallFlicker;  // amplitude of the light ripple, 0 steady .. 1
  double mainsHz = kHallMainsHz;  // the lamps ripple at twice this
  std::string light = "normale";
};

// The first RCJHall node of a .wbt text (comments and strings skipped).
inline Hall hallFromWorld(const std::string &text) {
  Hall hall;
  // Words of the text without comments; strings stay one word with their quotes.
  size_t i = 0;
  auto next = [&](std::string *word) {
    for (;;) {
      while (i < text.size() && std::isspace(static_cast<unsigned char>(text[i]))) i++;
      if (i < text.size() && text[i] == '#') {
        while (i < text.size() && text[i] != '\n') i++;
        continue;
      }
      break;
    }
    if (i >= text.size()) return false;
    const size_t start = i;
    if (text[i] == '"') {
      for (i++; i < text.size() && text[i] != '"'; i++)
        if (text[i] == '\\') i++;
      i = i < text.size() ? i + 1 : i;
    } else if (text[i] == '{' || text[i] == '}' || text[i] == '[' || text[i] == ']') {
      i++;
    } else {
      while (i < text.size() && !std::isspace(static_cast<unsigned char>(text[i])) &&
             std::string("{}[]#\"").find(text[i]) == std::string::npos)
        i++;
    }
    *word = text.substr(start, i - start);
    return true;
  };
  std::string w, prev;
  while (next(&w)) {
    if (w == "{" && prev == "RCJHall") {
      hall.present = true;
      int depth = 1;
      std::string field;
      while (depth > 0 && next(&w)) {
        if (w == "{" || w == "[") {
          depth++;
        } else if (w == "}" || w == "]") {
          depth--;
        } else if (depth == 1 && !field.empty()) {
          char *end = nullptr;
          const double v = std::strtod(w.c_str(), &end);
          const bool number = end && *end == '\0' && end != w.c_str();
          if (field == "flicker" && number) hall.flicker = v;
          if (field == "mainsHz" && number && v > 0) hall.mainsHz = v;
          if (field == "light" && w.size() >= 2 && w.front() == '"') hall.light = w.substr(1, w.size() - 2);
          field.clear();
          continue;
        }
        if (depth == 1 && field.empty() && w != "{" && w != "}" && w != "[" && w != "]") field = w;
      }
      return hall;
    }
    prev = w;
  }
  return hall;
}

}  // namespace simmodels

#endif
