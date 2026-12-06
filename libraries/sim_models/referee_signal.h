// The referee's signal to the robots (controllers/referee/referee.py, docs/SPEC.md §6), as the
// HAL reads it: "start" or "stop", then one line with the name of each robot out of play,
// which sees "stop" whatever the first line says (rules: a robot removed from play has its
// motors turned off, like the official Communication Module of that robot). Pure C++.
#ifndef SIM_MODELS_REFEREE_SIGNAL_H
#define SIM_MODELS_REFEREE_SIGNAL_H

#include <string>

namespace simmodels {

// Whether the robot called `name` plays after the message; `playing` if the message is
// neither "start" nor "stop".
inline bool refereePlaying(const std::string &message, const std::string &name, bool playing) {
  const size_t end = message.find('\n');
  const std::string signal = message.substr(0, end);
  if (signal != "start" && signal != "stop") return playing;
  if (signal == "stop") return false;
  for (size_t start = end; start != std::string::npos;) {
    const size_t next = message.find('\n', start + 1);
    if (message.compare(start + 1, next == std::string::npos ? std::string::npos : next - start - 1, name) == 0)
      return false;
    start = next;
  }
  return true;
}

}  // namespace simmodels

#endif  // SIM_MODELS_REFEREE_SIGNAL_H
