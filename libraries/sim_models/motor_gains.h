// How much each wheel motor differs from its datasheet (docs/SPEC.md §4.2, "Elettrica"). Pure C++.
#ifndef SIM_MODELS_MOTOR_GAINS_H
#define SIM_MODELS_MOTOR_GAINS_H

#include <cstddef>
#include <cstdint>
#include <vector>

#include "sim_models/noise.h"

namespace simmodels {

// One gain per wheel: the measured one (`gains`, 1 where the list is shorter) times a random
// part of relative standard deviation `tolerance`, within 3 deviations. The random part has its
// own generator, so it does not move the noise of the sensors of the same seed.
inline std::vector<double> motorGains(size_t wheels, const std::vector<double> &gains, double tolerance, uint64_t seed) {
  Rng rng(seed + 0x6D6F746F72ull);
  std::vector<double> out(wheels, 1.0);
  for (size_t i = 0; i < wheels; i++) {
    if (i < gains.size()) out[i] = gains[i];
    if (tolerance > 0) {
      double g = rng.gaussian();
      g = g > 3 ? 3 : (g < -3 ? -3 : g);
      out[i] *= 1 + tolerance * g;
    }
  }
  return out;
}

}  // namespace simmodels

#endif
