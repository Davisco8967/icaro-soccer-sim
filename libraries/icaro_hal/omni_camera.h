// The omni camera of the robot in Webots (docs/SPEC.md §4.5): the views around the mirror
// (cube_env.h), the table of rays and the image sensor (omni_optics.h, omni_sensor.h), and
// the OpenMV script, run by libraries/openmv_sim/runner.py in a child process, in lockstep
// with the simulation (libraries/openmv_sim/protocol.py). The camera's UART is wired to
// the sketch's SerialN (sim_models/uart.h). Simulator only: hal_webots.cpp drives it.
#ifndef ICARO_HAL_OMNI_CAMERA_H
#define ICARO_HAL_OMNI_CAMERA_H

#include <cstdint>
#include <deque>
#include <string>
#include <vector>

#include "sim_models/cube_env.h"
#include "sim_models/omni_optics.h"
#include "sim_models/omni_sensor.h"
#include "sim_models/omni_setup.h"
#include "sim_models/params.h"

namespace webots {
class Robot;
class Camera;
class RangeFinder;
}  // namespace webots

namespace icarohal {

// One moment of the views around the mirror, as Webots rendered them.
struct OmniScene {
  double t = 0, yawRate = 0;
  bool face[6] = {false, false, false, false, false, false};
  std::vector<unsigned char> bgra[6];
  std::vector<float> depth[6];
};

// From the views to the image: no script, no protocol (also used by tools and tests).
class OmniPipeline {
 public:
  // Finds the devices of the camera; false with *error if one is missing.
  bool setup(webots::Robot *robot, const simmodels::omni::OmniConfig &config, int stepMs, std::string *error);
  const simmodels::omni::OmniConfig &config() const { return config_; }

  // The sensor (from the runner's HELO, i.e. libraries/openmv_sim/models.py).
  void setSensor(int nativeW, int nativeH, double pitch, double fullWell, double readNoise);
  // Image size and window chosen by the script, and the readout time of the full frame.
  // Rebuilds the table of rays and the sensor model when they change.
  void setFormat(int w, int h, int winX, int winY, int winW, int winH, double readout);
  const simmodels::omni::Lut &lut() const { return lut_; }
  const simmodels::omni::ImageGeometry &geometry() const { return geometry_; }
  bool ready() const { return !lut_.first.empty(); }

  // Asks Webots for the views at the end of the next step (true) or not.
  void request(bool on);
  bool requested() const { return requested_; }
  // After a step at time t: keeps the views if they were rendered now.
  void capture(double t, double yawRate);
  // Drops the views older than t.
  void forget(double t);
  // The kept views nearest to t, within half a step; nullptr if none.
  const OmniScene *sceneNear(double t) const;
  const OmniScene *latestScene() const { return scenes_.empty() ? nullptr : &scenes_.back(); }

  // The image whose readout starts at frame.time, from the given views.
  simmodels::omni::FrameStats render(const OmniScene &scene, const simmodels::omni::SensorSettings &settings,
                                     const simmodels::omni::FrameConditions &frame, std::vector<uint16_t> *rgb565,
                                     std::vector<uint8_t> *gray);
  const simmodels::omni::SensorState &sensorState() const { return state_; }

 private:
  void updateFaces();

  simmodels::omni::OmniConfig config_;
  int stepMs_ = 4;
  webots::Camera *cam_[6] = {nullptr, nullptr, nullptr, nullptr, nullptr, nullptr};
  webots::RangeFinder *depth_[6] = {nullptr, nullptr, nullptr, nullptr, nullptr, nullptr};
  std::vector<bool> faces_ = std::vector<bool>(6, true);
  bool requested_ = false;
  double maxRange_ = 8;
  std::deque<OmniScene> scenes_;
  std::vector<OmniScene> spare_;
  simmodels::omni::CubeEnv env_;
  int nativeW_ = 640, nativeH_ = 480;
  double pitch_ = 6e-6;
  simmodels::omni::SensorParams sensorParams_;
  simmodels::omni::ImageGeometry geometry_;
  simmodels::omni::Lut lut_;
  simmodels::omni::OmniSensor sensor_;
  simmodels::omni::SensorState state_;
  int format_[6] = {0, 0, 0, 0, 0, 0};
  double readout_ = 0;
};

// What the camera did (telemetry, app).
struct OmniStats {
  bool running = false;     // the script is running
  double fps = 0;           // frames the script took per second
  double latencyMs = 0;     // from the moment the frame was taken to the first UART bytes after it
  uint64_t frames = 0;
  uint64_t uartRx = 0;      // bytes the sketch received from the camera
  uint64_t uartDropped = 0; // bytes lost because the sketch's receive buffer was full
  uint64_t printed = 0;     // lines the script printed (shown in the console as "[camera <robot>] ...")
  double flicker = 0;       // ripple of the hall lights the camera sees (protos/RCJHall.proto)
  double flickerHz = 100;   // and its frequency, twice the mains
};

// Called by hal_webots.cpp. omniBegin: false if the robot has no omni camera (or it could not
// start: the reason is printed). omniAfterStep: after every robot step, t = simulation time.
bool omniBegin(webots::Robot *robot, const simmodels::Params &params, int stepMs);
void omniAfterStep(double t, double yawRate);
void omniEnd();
bool omniPresent();
OmniStats omniStats();
// Table of rays of the frame size the script uses; nullptr before its first frame.
const simmodels::omni::Lut *omniLut();
// The last image the script got (raw, without its drawings), as a 24-bit BMP; false if none.
bool omniSaveFrame(const std::string &path);
// Linear light of the hall: 0 steady .. 1 (fluorescent lamps at twice the mains frequency).
void omniSetFlicker(double amplitude, double hz);

// 24-bit BMP of an RGB565 or grayscale image (tools and tests).
bool writeBmp(const std::string &path, int w, int h, const std::vector<uint16_t> *rgb565,
              const std::vector<uint8_t> *gray);

}  // namespace icarohal

#endif
