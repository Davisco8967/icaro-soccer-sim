// Small CSV writer for telemetry (docs/ROADMAP.md fase 8): a header of column names,
// then one row of numbers per call, flushed so that a log can be read while it grows.
// Pure C++.
#ifndef SIM_MODELS_CSV_H
#define SIM_MODELS_CSV_H

#include <cmath>
#include <cstdio>
#include <string>
#include <vector>

namespace simmodels {

class CsvWriter {
 public:
  ~CsvWriter() { close(); }

  // Creates (or truncates) the file and writes the header. With `append`, an existing
  // non-empty file keeps its rows and gets the new ones after them (a controller restarted
  // by the referee at half time goes on with the same log). False if it cannot.
  bool open(const std::string &path, const std::vector<std::string> &columns, bool append = false) {
    close();
    bool keep = false;
    if (append) {
      if (std::FILE *old = std::fopen(path.c_str(), "r")) {
        keep = std::fgetc(old) != EOF;
        std::fclose(old);
      }
    }
    file_ = std::fopen(path.c_str(), keep ? "a" : "w");
    if (!file_) return false;
    columns_ = columns.size();
    if (!keep) std::fputs(headerLine(columns).c_str(), file_);
    std::fflush(file_);
    return true;
  }

  // One row; must have as many values as there are columns (extra ones are dropped,
  // missing ones left empty).
  void row(const std::vector<double> &values) {
    if (!file_) return;
    std::fputs(rowLine(values, columns_).c_str(), file_);
    std::fflush(file_);
  }

  void close() {
    if (file_) std::fclose(file_);
    file_ = nullptr;
  }

  bool isOpen() const { return file_ != nullptr; }

  static std::string headerLine(const std::vector<std::string> &columns) {
    std::string s;
    for (size_t i = 0; i < columns.size(); i++) {
      if (i) s += ',';
      s += quoted(columns[i]);
    }
    return s + "\n";
  }

  static std::string rowLine(const std::vector<double> &values, size_t columns) {
    std::string s;
    char buf[32];
    for (size_t i = 0; i < columns; i++) {
      if (i) s += ',';
      if (i < values.size()) {
        // Whole numbers (encoder counts) exactly; the others with 8 digits, so that the
        // 4 ms rows still differ at t = 1000 s and more (the second half of a long match).
        const double v = values[i];
        if (std::fabs(v) < 1e15 && v == std::floor(v))
          std::snprintf(buf, sizeof buf, "%.0f", v == 0 ? 0.0 : v);
        else
          std::snprintf(buf, sizeof buf, "%.8g", v);
        s += buf;
      }
    }
    return s + "\n";
  }

 private:
  // Names with a comma, a quote or a space are quoted (RFC 4180).
  static std::string quoted(const std::string &name) {
    if (name.find_first_of(",\" \n") == std::string::npos) return name;
    std::string s = "\"";
    for (char c : name) s += c == '"' ? std::string("\"\"") : std::string(1, c);
    return s + "\"";
  }

  std::FILE *file_ = nullptr;
  size_t columns_ = 0;
};

}  // namespace simmodels

#endif
