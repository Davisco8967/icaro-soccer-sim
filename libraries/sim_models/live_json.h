// The live state of a robot for the app's test field (docs/ROADMAP.md fase 19): a small JSON
// object the HAL rewrites a few times a second of real time when the app asks for it (the
// environment variable ICARO_LIVE names the file). JSON building and the atomic write.
// Pure C++, never includes Webots.
#ifndef SIM_MODELS_LIVE_JSON_H
#define SIM_MODELS_LIVE_JSON_H

#include <cmath>
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <string>
#include <system_error>
#include <vector>

namespace simmodels {

inline std::string jsonString(const std::string &s) {
  std::string out = "\"";
  for (char c : s) {
    if (c == '"' || c == '\\') {
      out += '\\';
      out += c;
    } else if (static_cast<unsigned char>(c) < 0x20) {
      char buf[8];
      std::snprintf(buf, sizeof buf, "\\u%04x", static_cast<unsigned>(static_cast<unsigned char>(c)));
      out += buf;
    } else {
      out += c;
    }
  }
  return out + "\"";
}

// A number with `digits` significant digits; null if not finite (JSON has no NaN).
inline std::string jsonNumber(double v, int digits = 5) {
  if (!std::isfinite(v)) return "null";
  char buf[40];
  std::snprintf(buf, sizeof buf, "%.*g", digits, v);
  return buf;
}

// {"key": value, ...} built in order.
class JsonObject {
 public:
  JsonObject &number(const char *key, double v, int digits = 5) { return raw(key, jsonNumber(v, digits)); }
  JsonObject &boolean(const char *key, bool v) { return raw(key, v ? "true" : "false"); }
  JsonObject &string(const char *key, const std::string &s) { return raw(key, jsonString(s)); }
  JsonObject &numbers(const char *key, const std::vector<double> &v, int digits = 5) {
    std::string a = "[";
    for (size_t i = 0; i < v.size(); i++) a += (i ? "," : "") + jsonNumber(v[i], digits);
    return raw(key, a + "]");
  }
  // `json` is already JSON (an object, an array, null).
  JsonObject &raw(const char *key, const std::string &json) {
    body_ += (body_.empty() ? "" : ",") + jsonString(key) + ":" + json;
    return *this;
  }
  std::string str() const { return "{" + body_ + "}"; }

 private:
  std::string body_;
};

// Writes `text` to a temporary file and renames it over `path`: a reader never sees half a
// file. False if it could not (on Windows the rename fails while the app reads the file: the
// next write will do).
inline bool writeFileAtomic(const std::string &path, const std::string &text) {
  const std::string tmp = path + ".tmp";
  {
    std::ofstream out(tmp, std::ios::binary | std::ios::trunc);
    if (!out) return false;
    out << text;
    if (!out) return false;
  }
  std::error_code ec;
  std::filesystem::rename(tmp, path, ec);
  return !ec;
}

}  // namespace simmodels

#endif  // SIM_MODELS_LIVE_JSON_H
