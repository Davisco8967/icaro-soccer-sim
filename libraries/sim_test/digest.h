// Fingerprint of a run: FNV-1a (64 bit) over the exact bytes of the values added, so two
// runs give the same digest only if every value is bit for bit the same. Test worlds print
// it as "DIGEST <test name> <hex>" and scripts/run_worlds.py runs them twice to check that
// the same seed gives the same simulation (docs/SPEC.md §7). Pure C++, header only.
#ifndef SIM_TEST_DIGEST_H
#define SIM_TEST_DIGEST_H

#include <cstdint>
#include <cstdio>
#include <cstring>
#include <string>

namespace simtest {

class Digest {
 public:
  void add(double v) {
    unsigned char bytes[sizeof v];
    std::memcpy(bytes, &v, sizeof v);
    for (unsigned char b : bytes) hash_ = (hash_ ^ b) * 1099511628211ULL;
    count_++;
  }
  void add(const double *values, int n) {
    for (int i = 0; i < n; i++) add(values[i]);
  }
  uint64_t value() const { return hash_; }
  long count() const { return count_; }
  std::string hex() const {
    char buf[17];
    std::snprintf(buf, sizeof buf, "%016llx", static_cast<unsigned long long>(hash_));
    return buf;
  }

 private:
  uint64_t hash_ = 14695981039346656037ULL;
  long count_ = 0;
};

}  // namespace simtest

#endif
