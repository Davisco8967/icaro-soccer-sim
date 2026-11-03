// "key=value;key=value" strings: robot PROTOs pass their knobs to the controller
// in Robot.customData (written by the PROTO template, never by hand). Pure C++.
#ifndef SIM_MODELS_PARAMS_H
#define SIM_MODELS_PARAMS_H

#include <cstdlib>
#include <map>
#include <string>
#include <vector>

namespace simmodels {

class Params {
 public:
  explicit Params(const std::string &text = "") {
    size_t start = 0;
    while (start <= text.size()) {
      size_t end = text.find(';', start);
      if (end == std::string::npos) end = text.size();
      const std::string item = text.substr(start, end - start);
      const size_t eq = item.find('=');
      if (eq != std::string::npos) values_[trim(item.substr(0, eq))] = trim(item.substr(eq + 1));
      start = end + 1;
    }
  }

  bool has(const std::string &key) const { return values_.count(key) > 0; }

  std::string text(const std::string &key, const std::string &fallback = "") const {
    auto it = values_.find(key);
    return it == values_.end() ? fallback : it->second;
  }

  double number(const std::string &key, double fallback) const {
    auto it = values_.find(key);
    if (it == values_.end()) return fallback;
    char *end = nullptr;
    const double v = std::strtod(it->second.c_str(), &end);
    return (end && *end == '\0' && !it->second.empty()) ? v : fallback;
  }

  // Comma separated numbers; items that are not numbers are skipped.
  std::vector<double> numbers(const std::string &key) const {
    std::vector<double> out;
    const std::string s = text(key);
    size_t start = 0;
    while (start < s.size()) {
      size_t end = s.find(',', start);
      if (end == std::string::npos) end = s.size();
      const std::string item = trim(s.substr(start, end - start));
      char *stop = nullptr;
      const double v = std::strtod(item.c_str(), &stop);
      if (!item.empty() && stop && *stop == '\0') out.push_back(v);
      start = end + 1;
    }
    return out;
  }

 private:
  static std::string trim(const std::string &s) {
    const size_t a = s.find_first_not_of(" \t\n");
    if (a == std::string::npos) return "";
    const size_t b = s.find_last_not_of(" \t\n");
    return s.substr(a, b - a + 1);
  }

  std::map<std::string, std::string> values_;
};

}  // namespace simmodels

#endif
