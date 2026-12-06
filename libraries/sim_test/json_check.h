// Strict JSON syntax check (RFC 8259) for test supervisors that read logs, e.g. the
// referee's JSON lines (controllers/test_match_short). Pure C++, header only.
#ifndef SIM_TEST_JSON_CHECK_H
#define SIM_TEST_JSON_CHECK_H

#include <cctype>
#include <cstring>
#include <string>

namespace simtest {

class JsonChecker {
 public:
  explicit JsonChecker(const std::string &text) : s_(text) {}

  // True if the whole text is exactly one JSON value (whitespace around allowed).
  bool valid() {
    i_ = 0;
    space();
    if (!value(0)) return false;
    space();
    return i_ == s_.size();
  }

 private:
  static constexpr int kMaxDepth = 64;

  bool value(int depth) {
    if (depth > kMaxDepth || i_ >= s_.size()) return false;
    switch (s_[i_]) {
      case '{': return object(depth);
      case '[': return array(depth);
      case '"': return string();
      case 't': return literal("true");
      case 'f': return literal("false");
      case 'n': return literal("null");
      default: return number();
    }
  }

  bool object(int depth) {
    ++i_;  // {
    space();
    if (peek('}')) return ++i_, true;
    for (;;) {
      space();
      if (!peek('"') || !string()) return false;
      space();
      if (!peek(':')) return false;
      ++i_;
      space();
      if (!value(depth + 1)) return false;
      space();
      if (peek('}')) return ++i_, true;
      if (!peek(',')) return false;
      ++i_;
    }
  }

  bool array(int depth) {
    ++i_;  // [
    space();
    if (peek(']')) return ++i_, true;
    for (;;) {
      space();
      if (!value(depth + 1)) return false;
      space();
      if (peek(']')) return ++i_, true;
      if (!peek(',')) return false;
      ++i_;
    }
  }

  bool string() {
    ++i_;  // opening quote
    while (i_ < s_.size()) {
      const unsigned char c = static_cast<unsigned char>(s_[i_++]);
      if (c == '"') return true;
      if (c < 0x20) return false;
      if (c == '\\') {
        if (i_ >= s_.size()) return false;
        const char e = s_[i_++];
        if (e == 'u') {
          for (int k = 0; k < 4; k++, i_++)
            if (i_ >= s_.size() || !std::isxdigit(static_cast<unsigned char>(s_[i_]))) return false;
        } else if (!std::strchr("\"\\/bfnrt", e)) {
          return false;
        }
      }
    }
    return false;
  }

  bool number() {
    const size_t start = i_;
    if (peek('-')) ++i_;
    if (peek('0')) {
      ++i_;
    } else if (!digits()) {
      return false;
    }
    if (peek('.')) {
      ++i_;
      if (!digits()) return false;
    }
    if (peek('e') || peek('E')) {
      ++i_;
      if (peek('+') || peek('-')) ++i_;
      if (!digits()) return false;
    }
    return i_ > start;
  }

  bool digits() {
    const size_t start = i_;
    while (i_ < s_.size() && std::isdigit(static_cast<unsigned char>(s_[i_]))) ++i_;
    return i_ > start;
  }

  bool literal(const char *word) {
    const size_t n = std::strlen(word);
    if (s_.compare(i_, n, word) != 0) return false;
    i_ += n;
    return true;
  }

  bool peek(char c) const { return i_ < s_.size() && s_[i_] == c; }

  void space() {
    while (i_ < s_.size() && (s_[i_] == ' ' || s_[i_] == '\t' || s_[i_] == '\n' || s_[i_] == '\r')) ++i_;
  }

  const std::string &s_;
  size_t i_ = 0;
};

inline bool jsonValid(const std::string &text) { return JsonChecker(text).valid(); }

// Value of "key" in a flat JSON line written by Python's json.dumps (strings without their
// quotes, other values as written), or "" if the key is not there.
inline std::string jsonField(const std::string &line, const std::string &key) {
  const std::string tag = "\"" + key + "\": ";
  const size_t p = line.find(tag);
  if (p == std::string::npos) return "";
  size_t a = p + tag.size(), b = a;
  if (a < line.size() && line[a] == '"') {
    b = line.find('"', a + 1);
    return line.substr(a + 1, b == std::string::npos ? std::string::npos : b - a - 1);
  }
  while (b < line.size() && line[b] != ',' && line[b] != '}') b++;
  return line.substr(a, b - a);
}

}  // namespace simtest

#endif
