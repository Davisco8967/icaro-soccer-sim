// Deterministic noise for sensor models (docs/SPEC.md §7: same seed, same run).
// Own generator instead of <random> distributions, whose output differs between
// standard libraries (macOS libc++ vs Linux libstdc++). Pure C++.
#ifndef SIM_MODELS_NOISE_H
#define SIM_MODELS_NOISE_H

#include <cmath>
#include <cstdint>

namespace simmodels {

class Rng {
 public:
  explicit Rng(uint64_t seed = 1) {
    // splitmix64 so that nearby seeds give unrelated streams; state never 0.
    uint64_t z = seed + 0x9E3779B97F4A7C15ull;
    z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ull;
    z = (z ^ (z >> 27)) * 0x94D049BB133111EBull;
    state_ = (z ^ (z >> 31)) | 1;
  }

  uint64_t next() {  // xorshift64*
    state_ ^= state_ >> 12;
    state_ ^= state_ << 25;
    state_ ^= state_ >> 27;
    return state_ * 0x2545F4914F6CDD1Dull;
  }

  // Uniform in (0, 1).
  double uniform() { return (static_cast<double>(next() >> 11) + 0.5) / 9007199254740992.0; }

  // Standard normal (Box-Muller, one value per call).
  double gaussian() {
    const double u1 = uniform(), u2 = uniform();
    return std::sqrt(-2 * std::log(u1)) * std::cos(6.283185307179586 * u2);
  }

 private:
  uint64_t state_;
};

}  // namespace simmodels

#endif
