// Preview of the omni camera (app, Robot tab: "Anteprima camera"). The robot runs its camera
// with the preview script (libraries/openmv_sim/scripts/anteprima.py, or the one in omniScript) for a
// moment, then this controller saves what the OpenMV sees and the coverage numbers of the
// image (rings of floor distance, how far the camera sees, pixels per cm at 1 m) and quits.
//
// controllerArgs: [output path without extension] [seconds of simulation]. Defaults:
// ../../logs/omni_preview 1.2. Writes <out>.bmp and <out>.json.
#include <webots/Supervisor.hpp>

#include <chrono>
#include <cmath>
#include <cstdio>
#include <string>
#include <vector>

#include "icaro_hal/hal_webots.h"
#include "icaro_hal/icaro_hal.h"
#include "icaro_hal/omni_camera.h"
#include "sim_models/omni_optics.h"

namespace om = simmodels::omni;

int main(int argc, char **argv) {
  const std::string out = argc > 1 ? argv[1] : "../../logs/omni_preview";
  const double seconds = argc > 2 ? std::atof(argv[2]) : 1.2;
  const auto wallStart = std::chrono::steady_clock::now();
  halBegin();
  webots::Robot &robot = halRobot();
  if (!icarohal::omniPresent()) {
    std::printf("PREVIEW error: the robot has no omni camera (omniCamera TRUE)\n");
    return 0;
  }
  while (robot.getTime() < seconds || icarohal::omniStats().frames == 0) {
    halStep();
    if (robot.getTime() > seconds + 3) break;
  }
  const double wall = std::chrono::duration<double>(std::chrono::steady_clock::now() - wallStart).count();
  const icarohal::OmniStats stats = icarohal::omniStats();
  const om::Lut *lut = icarohal::omniLut();
  bool ok = lut && icarohal::omniSaveFrame(out + ".bmp");
  if (ok) {
    const std::vector<double> distances = {0.25, 0.5, 1.0, 1.5};
    const om::Coverage cov = om::coverage(*lut, distances);
    FILE *f = std::fopen((out + ".json").c_str(), "w");
    ok = f != nullptr;
    if (f) {
      std::fprintf(f, "{\"w\": %d, \"h\": %d, \"center\": [%.2f, %.2f], \"ring\": [%.2f, %.2f], ", lut->width,
                   lut->height, cov.centerX, cov.centerY, cov.ringInner, cov.ringOuter);
      std::fprintf(f, "\"decenter_px\": %.2f, \"max_floor_m\": %.3f, \"px_per_cm_1m\": %.3f, ",
                   std::hypot(cov.centerX - lut->width / 2.0, cov.centerY - lut->height / 2.0), cov.maxFloor,
                   cov.pxPerCmAt1m);
      std::fprintf(f, "\"taps\": %d, \"fps\": %.2f, \"frames\": %llu, \"wall_s\": %.3f, \"sim_s\": %.3f, \"iso\": {",
                   lut->tapsPerPixel, stats.fps, static_cast<unsigned long long>(stats.frames), wall, robot.getTime());
      for (size_t j = 0; j < distances.size(); j++) {
        std::fprintf(f, "%s\"%g\": [", j ? ", " : "", distances[j]);
        const auto &line = cov.isoLines[j];
        for (size_t k = 0; k < line.size(); k++)
          std::fprintf(f, "%s[%.1f, %.1f]", k ? ", " : "", line[k].first, line[k].second);
        std::fprintf(f, "]");
      }
      std::fprintf(f, "}}\n");
      std::fclose(f);
    }
  }
  icarohal::omniEnd();
  std::printf(ok ? "PREVIEW %s.json\n" : "PREVIEW error: no frame from the camera (look above)\n", out.c_str());
  std::fflush(stdout);
  if (robot.getSupervisor()) static_cast<webots::Supervisor &>(robot).simulationQuit(0);
  halStep();
  return 0;
}
