// The omni camera in Webots: see omni_camera.h. Frames follow the sensor's own clock
// (frame k starts its readout at k * period and is complete one readout later); the script
// gets the newest complete frame it has not had yet, or waits for the next one, as with the
// OpenMV's triple buffering. Webots renders the views only at the steps nearest to the
// frames' times, and the image is computed only for the frames the script takes.
#include "icaro_hal/omni_camera.h"

#include <webots/Camera.hpp>
#include <webots/RangeFinder.hpp>
#include <webots/Robot.hpp>

#include <algorithm>
#include <cctype>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <filesystem>
#include <fstream>
#include <sstream>
#include <map>
#include <string>
#include <vector>

#include "icaro_hal/child_process.h"
#include "icaro_hal/hal_webots.h"
#include "sim_models/hall.h"
#include "sim_models/uart.h"

namespace icarohal {

namespace om = simmodels::omni;

// ---- Pipeline -----------------------------------------------------------------------------

bool OmniPipeline::setup(webots::Robot *robot, const om::OmniConfig &config, int stepMs, std::string *error) {
  config_ = config;
  stepMs_ = stepMs;
  for (int f = 0; f < 6; f++) {
    const std::string n = std::to_string(f);
    cam_[f] = robot->getCamera("omni env " + n);
    depth_[f] = robot->getRangeFinder("omni depth " + n);
    if (!cam_[f] || !depth_[f]) {
      if (error) *error = "missing device \"omni env " + n + "\" or \"omni depth " + n + "\"";
      return false;
    }
    if (cam_[f]->getWidth() != config.envResolution || depth_[f]->getWidth() != config.envResolution) {
      if (error) *error = "the views around the mirror do not have the resolution in customData";
      return false;
    }
  }
  maxRange_ = depth_[0]->getMaxRange();
  env_.setup(config.envCenter, config.envResolution, config.envFov, om::kRangeFinderPlanar, maxRange_);
  return true;
}

void OmniPipeline::setSensor(int nativeW, int nativeH, double pitch, double fullWell, double readNoise) {
  nativeW_ = nativeW;
  nativeH_ = nativeH;
  pitch_ = pitch;
  sensorParams_.fullWell = fullWell;
  sensorParams_.readNoise = readNoise;
  format_[0] = 0;  // rebuild at the next setFormat
}

void OmniPipeline::setFormat(int w, int h, int winX, int winY, int winW, int winH, double readout) {
  const int f[6] = {w, h, winX, winY, winW, winH};
  if (ready() && std::equal(f, f + 6, format_) && readout == readout_) return;
  std::copy(f, f + 6, format_);
  readout_ = readout;
  geometry_ = om::imageGeometry(nativeW_, nativeH_, pitch_, w, h, winX, winY, winW, winH);
  lut_ = om::buildLut(config_.assembly, geometry_);
  sensorParams_.readoutTime = readout;
  sensor_.setup(sensorParams_, geometry_, config_.assembly.seed);
  updateFaces();
}

void OmniPipeline::updateFaces() {
  faces_ = env_.facesNeeded(lut_);
  if (requested_) {
    requested_ = false;
    request(true);
  }
}

void OmniPipeline::request(bool on) {
  if (on == requested_) return;
  requested_ = on;
  for (int f = 0; f < 6; f++) {
    const bool want = on && faces_[f];
    if (want) cam_[f]->enable(stepMs_);
    else cam_[f]->disable();
    if (want && config_.parallax) depth_[f]->enable(stepMs_);
    else depth_[f]->disable();
  }
}

void OmniPipeline::capture(double t, double yawRate) {
  // Webots renders an enabled device one step after enable(): the first image is usable then.
  if (!requested_) return;
  OmniScene s;
  if (!spare_.empty()) {
    s = std::move(spare_.back());
    spare_.pop_back();
  }
  s.t = t;
  s.yawRate = yawRate;
  const size_t n = static_cast<size_t>(config_.envResolution) * config_.envResolution;
  bool any = false;
  for (int f = 0; f < 6; f++) {
    s.face[f] = false;
    if (!faces_[f]) continue;
    const unsigned char *img = cam_[f]->getImage();
    if (!img) continue;
    s.bgra[f].assign(img, img + 4 * n);
    if (config_.parallax) {
      const float *d = depth_[f]->getRangeImage();
      if (d) s.depth[f].assign(d, d + n);
      else s.depth[f].clear();
    }
    s.face[f] = any = true;
  }
  if (any) scenes_.push_back(std::move(s));
  else spare_.push_back(std::move(s));
}

void OmniPipeline::forget(double t) {
  while (!scenes_.empty() && scenes_.front().t < t) {
    spare_.push_back(std::move(scenes_.front()));
    scenes_.pop_front();
  }
}

const OmniScene *OmniPipeline::sceneNear(double t) const {
  const double half = stepMs_ / 2000.0 + 1e-9;
  const OmniScene *best = nullptr;
  for (const OmniScene &s : scenes_)
    if (std::fabs(s.t - t) <= half && (!best || std::fabs(s.t - t) < std::fabs(best->t - t))) best = &s;
  return best;
}

om::FrameStats OmniPipeline::render(const OmniScene &scene, const om::SensorSettings &settings,
                                    const om::FrameConditions &frame, std::vector<uint16_t> *rgb565,
                                    std::vector<uint8_t> *gray) {
  for (int f = 0; f < 6; f++) {
    if (!scene.face[f]) continue;
    env_.setColor(f, scene.bgra[f].data());
    if (config_.parallax && !scene.depth[f].empty()) env_.setDepth(f, scene.depth[f].data());
  }
  om::FrameConditions fc = frame;
  fc.yawRate = scene.yawRate;
  return sensor_.render(lut_, env_, settings, &state_, fc, rgb565, gray);
}

// ---- BMP ----------------------------------------------------------------------------------

namespace {

void putU16(std::string *s, unsigned v) {
  s->push_back(static_cast<char>(v & 255));
  s->push_back(static_cast<char>((v >> 8) & 255));
}

void putU32(std::string *s, uint32_t v) {
  for (int i = 0; i < 4; i++) s->push_back(static_cast<char>((v >> (8 * i)) & 255));
}

}  // namespace

bool writeBmp(const std::string &path, int w, int h, const std::vector<uint16_t> *rgb565,
              const std::vector<uint8_t> *gray) {
  if (w <= 0 || h <= 0) return false;
  const int rowBytes = (3 * w + 3) / 4 * 4;
  std::string out;
  out += "BM";
  putU32(&out, static_cast<uint32_t>(54 + rowBytes * h));
  putU32(&out, 0);
  putU32(&out, 54);
  putU32(&out, 40);
  putU32(&out, static_cast<uint32_t>(w));
  putU32(&out, static_cast<uint32_t>(h));
  putU16(&out, 1);
  putU16(&out, 24);
  putU32(&out, 0);
  putU32(&out, static_cast<uint32_t>(rowBytes * h));
  putU32(&out, 2835);
  putU32(&out, 2835);
  putU32(&out, 0);
  putU32(&out, 0);
  for (int y = h - 1; y >= 0; y--) {
    for (int x = 0; x < w; x++) {
      int r, g, b;
      if (gray) {
        r = g = b = (*gray)[static_cast<size_t>(y) * w + x];
      } else {
        om::rgb565To888((*rgb565)[static_cast<size_t>(y) * w + x], &r, &g, &b);
      }
      out.push_back(static_cast<char>(b));
      out.push_back(static_cast<char>(g));
      out.push_back(static_cast<char>(r));
    }
    out.append(static_cast<size_t>(rowBytes - 3 * w), '\0');
  }
  const std::string tmp = path + ".tmp";
  FILE *f = std::fopen(tmp.c_str(), "wb");
  if (!f) return false;
  const bool ok = std::fwrite(out.data(), 1, out.size(), f) == out.size();
  std::fclose(f);
  std::error_code ec;
  if (ok) std::filesystem::rename(tmp, path, ec);
  return ok && !ec;
}

// ---- The script ---------------------------------------------------------------------------

namespace {

// Record kinds of libraries/openmv_sim/protocol.py.
enum RecordKind : uint8_t { kUartTx = 1, kPrint = 2, kError = 3, kUartRx = 4, kLed = 5 };

struct Record {
  uint8_t kind;
  double t;
  std::string data;
};

using Control = std::map<std::string, std::string>;

// What the script asked with SNAP.
struct FrameRequest {
  double t = 0, period = 1.0 / 60, readout = 1.0 / 60;
  int w = 320, h = 240, win[4] = {0, 0, 0, 0};
  om::SensorSettings settings;
};

std::string fileSafe(std::string s) {
  for (char &c : s)
    if (!std::isalnum(static_cast<unsigned char>(c)) && c != '-' && c != '_') c = '_';
  return s;
}

void putF64(std::string *s, double v) {
  uint64_t u;
  std::memcpy(&u, &v, 8);
  for (int i = 0; i < 8; i++) s->push_back(static_cast<char>((u >> (8 * i)) & 255));
}

uint32_t getU32(const unsigned char *p) {
  return static_cast<uint32_t>(p[0]) | (static_cast<uint32_t>(p[1]) << 8) | (static_cast<uint32_t>(p[2]) << 16) |
         (static_cast<uint32_t>(p[3]) << 24);
}

double getF64(const unsigned char *p) {
  uint64_t u = 0;
  for (int i = 7; i >= 0; i--) u = (u << 8) | p[i];
  double v;
  std::memcpy(&v, &u, 8);
  return v;
}

std::string number(double v) {
  char buf[40];
  std::snprintf(buf, sizeof buf, "%.17g", v);
  return buf;
}

double toNumber(const Control &c, const std::string &key, double fallback) {
  auto it = c.find(key);
  if (it == c.end() || it->second.empty()) return fallback;
  return std::strtod(it->second.c_str(), nullptr);  // "nan" too
}

std::vector<double> toNumbers(const Control &c, const std::string &key) {
  std::vector<double> out;
  auto it = c.find(key);
  if (it == c.end()) return out;
  const char *p = it->second.c_str();
  while (*p) {
    char *end;
    out.push_back(std::strtod(p, &end));
    if (end == p) break;
    p = *end == ',' ? end + 1 : end;
  }
  return out;
}

class ScriptCamera {
 public:
  ~ScriptCamera() { end(); }

  bool begin(webots::Robot *robot, const simmodels::Params &params, int stepMs) {
    robot_ = robot;
    dt_ = stepMs / 1000.0;
    std::string why;
    if (!om::omniConfigFromParams(params, &config_, &why)) return fail("customData: " + why);
    if (!config_.enabled) return false;
    present_ = true;
    if (!pipe_.setup(robot, config_, stepMs, &why)) return fail(why);
    port_ = &simmodels::serialPort(config_.uartPort);
    port_->toSketch.setRxBuffer(static_cast<size_t>(std::max(1, config_.uartBuffer)));
    port_->fromSketch.setRxBuffer(1u << 20);  // the camera's own buffer is the runner's
    // The flicker of the hall lights (protos/RCJHall.proto), from the world file.
    {
      std::ifstream world(robot->getWorldPath(), std::ios::binary);
      std::stringstream text;
      text << world.rdbuf();
      const simmodels::Hall hall = simmodels::hallFromWorld(text.str());
      flicker_ = std::max(0.0, std::min(1.0, hall.flicker));
      flickerHz_ = 2 * hall.mainsHz;
    }

    // Controllers run in controllers/<name>/: the project is two folders up.
    std::error_code ec;
    root_ = std::filesystem::absolute("../..", ec).lexically_normal();
    const std::filesystem::path runner = root_ / "libraries" / "openmv_sim" / "runner.py";
    std::string script = config_.script.empty() ? "icaro_base" : config_.script;
    std::filesystem::path scriptPath = script.size() > 3 && script.compare(script.size() - 3, 3, ".py") == 0
                                           ? root_ / script
                                           : root_ / "openmv" / script / "main.py";
    if (!std::filesystem::is_regular_file(runner, ec)) return fail("cannot find " + runner.string());
    if (!std::filesystem::is_regular_file(scriptPath, ec)) return fail("no OpenMV script " + scriptPath.string());
    const std::filesystem::path logs = root_ / "logs";
    std::filesystem::create_directories(logs, ec);
    const std::string base = "omni_" + fileSafe(robot->getName());
    framebuffer_ = (logs / (base + ".bmp")).string();
    snapTrigger_ = (logs / (base + ".snap")).string();
    rawPath_ = (logs / (base + "_raw.bmp")).string();
    statusPath_ = (logs / (base + ".json")).string();
    std::string model = config_.model;
    std::replace(model.begin(), model.end(), ' ', '_');
    // Same hashing in every run: the script's sets and dicts iterate in the same order.
#ifdef _WIN32
    _putenv_s("PYTHONHASHSEED", "0");
#else
    setenv("PYTHONHASHSEED", "0", 1);
#endif
    const std::vector<std::string> argv = {defaultPython(), "-u", runner.string(), "--script", scriptPath.string(),
                                           "--model", model, "--seed",
                                           std::to_string(static_cast<long long>(config_.assembly.seed)),
                                           "--framebuffer", framebuffer_};
    if (!child_.start(argv, scriptPath.parent_path().string()))
      return fail("cannot start Python (" + child_.error() + "): set ICARO_PYTHON");
    std::string tag, data;
    Control hello;
    if (!readMessage(&tag, &hello, &data) || tag != "HELO") return fail("the OpenMV runner did not start");
    const std::vector<double> native = toNumbers(hello, "native");
    if (native.size() != 2) return fail("HELO without the sensor size");
    pipe_.setSensor(static_cast<int>(native[0]), static_cast<int>(native[1]), toNumber(hello, "pitch", 6e-6),
                    toNumber(hello, "full_well", 6000), toNumber(hello, "read_noise", 8));
    start_ = halBootSeconds();  // the sketch's clock (its UART), not the simulation's
    running_ = true;
    stats_.running = true;
    std::printf("[camera %s] %s, script %s\n", robot->getName().c_str(), config_.model.c_str(),
                scriptPath.filename() == "main.py" ? script.c_str() : scriptPath.string().c_str());
    std::fflush(stdout);
    return true;
  }

  void afterStep(double t, double yawRate) {
    if (!statusPath_.empty() && t >= nextStatus_) {  // also once the script has stopped
      nextStatus_ = t + 0.25;
      writeStatus(t);
    }
    if (!running_) return;
    const auto t0 = std::chrono::steady_clock::now();
    pipe_.capture(t, yawRate);
    captureWall_ += seconds(t0);
    double when;
    for (int c = port_->fromSketch.readTimed(t, &when); c >= 0; c = port_->fromSketch.readTimed(t, &when))
      rx_.push_back(Record{kUartRx, when, std::string(1, static_cast<char>(c))});
    if (pending_) {
      if (!pipe_.sceneNear(frameTime(pendingK_)) && t > frameTime(pendingK_) + dt_ / 2 + 1e-9)
        pendingK_ = nextSchedulable(t);  // its views were not rendered: take the next frame
      if (pipe_.sceneNear(frameTime(pendingK_))) {
        sendStep(t);
        deliver(pendingK_, t);
        pending_ = false;
      }
    } else {
      sendStep(t);
    }
    if (running_ && !pending_) {
      const auto t1 = std::chrono::steady_clock::now();
      const double r0 = renderWall_;
      serve(t);
      scriptWall_ += seconds(t1) - (renderWall_ - r0);
    }
    schedule(t);
    checkSnapTrigger();
  }

  void end() {
    if (profile_ && stats_.frames) {
      std::fprintf(stderr, "[camera %s] wall time: render %.2f s, script %.2f s, views %.2f s; %llu frames\n",
                   robot_->getName().c_str(), renderWall_, scriptWall_, captureWall_,
                   static_cast<unsigned long long>(stats_.frames));
      profile_ = false;
    }
    if (running_) {
      std::string msg = header("QUIT", "", 0);
      child_.writeAll(msg.data(), msg.size());
    }
    running_ = false;
    stats_.running = false;
    child_.stop();
  }

  bool present() const { return present_; }

  OmniStats stats() const {
    OmniStats s = stats_;
    if (port_) {
      s.uartRx = port_->toSketch.received();
      s.uartDropped = port_->toSketch.dropped();
    }
    s.flicker = flicker_;
    s.flickerHz = flickerHz_;
    return s;
  }

  bool saveFrame(const std::string &path) const {
    if (lastW_ <= 0) return false;
    return writeBmp(path, lastW_, lastH_, lastIsGray_ ? nullptr : &last565_, lastIsGray_ ? &lastGray_ : nullptr);
  }

  const om::Lut *lut() const { return pipe_.ready() && lastW_ > 0 ? &pipe_.lut() : nullptr; }

  void setFlicker(double a, double hz) {
    flicker_ = a;
    flickerHz_ = hz;
  }

 private:
  bool fail(const std::string &why) {
    std::fprintf(stderr, "[camera %s] %s: the camera sends nothing\n", robot_ ? robot_->getName().c_str() : "?",
                 why.c_str());
    std::fflush(stderr);
    end();
    return false;
  }

  double frameTime(long long k) const { return k * request_.period; }

  static double seconds(std::chrono::steady_clock::time_point since) {
    return std::chrono::duration<double>(std::chrono::steady_clock::now() - since).count();
  }

  // First frame whose nearest step is after t (its views can still be rendered).
  long long nextSchedulable(double t) const {
    return static_cast<long long>(std::ceil((t + dt_ / 2) / request_.period - 1e-9));
  }

  // ---- messages
  static std::string header(const char *tag, const std::string &control, size_t dataLength) {
    std::string s(tag, 4);
    putU32(&s, static_cast<uint32_t>(control.size()));
    putU32(&s, static_cast<uint32_t>(dataLength));
    return s + control;
  }

  bool send(const char *tag, const std::string &control, const std::string &data) {
    const std::string msg = header(tag, control, data.size()) + data;
    if (child_.writeAll(msg.data(), msg.size())) return true;
    stopped("the OpenMV runner closed the pipe");
    return false;
  }

  void sendStep(double t) {
    std::string control = "t=" + number(t);
    if (first_) control += ";start=" + number(start_);
    first_ = false;
    std::string data;
    for (const Record &r : rx_) {
      data.push_back(static_cast<char>(r.kind));
      putF64(&data, r.t);
      putU32(&data, static_cast<uint32_t>(r.data.size()));
      data += r.data;
    }
    rx_.clear();
    send("STEP", control, data);
  }

  bool readMessage(std::string *tag, Control *control, std::string *data) {
    unsigned char h[12];
    if (!child_.readExact(h, 12)) return false;
    tag->assign(reinterpret_cast<char *>(h), 4);
    const uint32_t nc = getU32(h + 4), nd = getU32(h + 8);
    std::string c(nc, '\0');
    data->assign(nd, '\0');
    if ((nc && !child_.readExact(&c[0], nc)) || (nd && !child_.readExact(&(*data)[0], nd))) return false;
    control->clear();
    size_t i = 0;
    while (i < c.size()) {
      size_t j = c.find(';', i);
      if (j == std::string::npos) j = c.size();
      const std::string item = c.substr(i, j - i);
      const size_t eq = item.find('=');
      if (eq != std::string::npos) (*control)[item.substr(0, eq)] = item.substr(eq + 1);
      i = j + 1;
    }
    return true;
  }

  void stopped(const std::string &why) {
    if (!running_) return;
    std::fprintf(stderr, "[camera %s] %s\n", robot_->getName().c_str(), why.c_str());
    std::fflush(stderr);
    running_ = false;
    stats_.running = false;
    pipe_.request(false);
    child_.stop();
  }

  // Runs the script until it has used its time (WAIT), wants a frame not ready yet, or ends.
  void serve(double t) {
    for (;;) {
      std::string tag, data;
      Control c;
      if (!readMessage(&tag, &c, &data)) {
        stopped("the OpenMV runner stopped");
        return;
      }
      records(data);
      if (tag == "WAIT") return;
      if (tag == "DONE") {
        std::printf("[camera %s] the script has ended: the camera sends nothing\n", robot_->getName().c_str());
        std::fflush(stdout);
        running_ = false;
        stats_.running = false;
        pipe_.request(false);
        child_.stop();
        return;
      }
      if (tag != "SNAP") {
        stopped("unexpected message " + tag + " from the OpenMV runner");
        return;
      }
      if (!snap(c, t)) return;  // waiting for the frame
    }
  }

  void records(const std::string &data) {
    const unsigned char *p = reinterpret_cast<const unsigned char *>(data.data());
    size_t i = 0;
    while (i + 13 <= data.size()) {
      const uint8_t kind = p[i];
      const double t = getF64(p + i + 1);
      const uint32_t n = getU32(p + i + 9);
      i += 13;
      if (i + n > data.size()) break;
      const std::string payload = data.substr(i, n);
      i += n;
      if (kind == kUartTx && n >= 4) {
        const double baud = (static_cast<uint32_t>(p[i - n]) << 24) | (static_cast<uint32_t>(p[i - n + 1]) << 16) |
                            (static_cast<uint32_t>(p[i - n + 2]) << 8) | p[i - n + 3];
        if (baud != port_->toSketch.txBaud()) port_->toSketch.setTxBaud(baud);
        if (baud != port_->fromSketch.rxBaud()) port_->fromSketch.setRxBaud(baud, t);
        if (n > 4) {
          port_->toSketch.write(t, reinterpret_cast<const uint8_t *>(payload.data()) + 4, n - 4);
          for (size_t k = 4; k < n; k++) uartTail_.push_back(static_cast<uint8_t>(payload[k]));
          while (uartTail_.size() > 96) uartTail_.pop_front();
          if (latencyFrom_ >= 0) {
            const double ms = (t - latencyFrom_) * 1000;
            stats_.latencyMs = stats_.latencyMs > 0 ? 0.8 * stats_.latencyMs + 0.2 * ms : ms;
            latencyFrom_ = -1;
          }
        }
      } else if (kind == kPrint) {  // one line of the script's console, without its "\n"
        std::printf("[camera %s] %s\n", robot_->getName().c_str(), payload.c_str());
        std::fflush(stdout);
        stats_.printed++;
      } else if (kind == kError) {
        std::fprintf(stderr, "[camera %s] %s\n", robot_->getName().c_str(), payload.c_str());
        std::fflush(stderr);
      }
    }
  }

  // A SNAP: true if the frame was sent now (the script goes on), false if it must wait.
  bool snap(const Control &c, double t) {
    FrameRequest r;
    r.t = toNumber(c, "t", t);
    r.w = static_cast<int>(toNumber(c, "w", 320));
    r.h = static_cast<int>(toNumber(c, "h", 240));
    const std::vector<double> win = toNumbers(c, "win");
    for (int k = 0; k < 4 && k < static_cast<int>(win.size()); k++) r.win[k] = static_cast<int>(win[k]);
    r.period = std::max(1e-3, toNumber(c, "period", r.period));
    r.readout = std::max(1e-4, toNumber(c, "readout", r.readout));
    om::SensorSettings &s = r.settings;
    s.grayscale = toNumber(c, "gray", 0) != 0;
    s.autoExposure = toNumber(c, "ae", 1) != 0;
    s.autoGain = toNumber(c, "agc", 1) != 0;
    s.autoWhiteBal = toNumber(c, "awb", 1) != 0;
    s.gainDb = toNumber(c, "gain", NAN);
    s.exposureUs = toNumber(c, "exposure", NAN);
    const std::vector<double> rgb = toNumbers(c, "rgb");
    for (int k = 0; k < 3 && k < static_cast<int>(rgb.size()); k++) s.rgbGainDb[k] = rgb[k];
    s.gainCeilingDb = toNumber(c, "ceiling", NAN);
    s.brightness = static_cast<int>(toNumber(c, "brightness", 0));
    s.contrast = static_cast<int>(toNumber(c, "contrast", 0));
    s.saturation = static_cast<int>(toNumber(c, "saturation", 0));
    s.hmirror = toNumber(c, "hmirror", 0) != 0;
    s.vflip = toNumber(c, "vflip", 0) != 0;
    if (r.period != request_.period && lastK_ >= 0)  // new frame clock (new frame size)
      lastK_ = static_cast<long long>(std::floor(lastF_ / r.period + 1e-9));
    request_ = r;
    pipe_.setFormat(r.w, r.h, r.win[0], r.win[1], r.win[2], r.win[3], r.readout);
    lastSnap_ = t;

    // The newest complete frame, if the script has not had it and its views were rendered.
    const long long latest = static_cast<long long>(std::floor((r.t - r.readout) / r.period + 1e-9));
    if (latest > lastK_ && latest >= 0 && pipe_.sceneNear(frameTime(latest))) {
      deliver(latest, t);
      return running_;
    }
    long long k = std::max(latest + 1, lastK_ + 1);
    if (pipe_.sceneNear(frameTime(k))) {
      deliver(k, t);
      return running_;
    }
    // Its views would have been rendered at this step or before: take the next frame.
    if (frameTime(k) < t + dt_ / 2 - 1e-9) k = std::max(k, nextSchedulable(t));
    pendingK_ = k;
    pending_ = true;
    return false;
  }

  void deliver(long long k, double t) {
    const double f = frameTime(k);
    const OmniScene *scene = pipe_.sceneNear(f);
    if (!scene) scene = pipe_.latestScene();
    om::FrameConditions fc;
    fc.time = f;
    fc.flicker = flicker_;
    fc.flickerHz = flickerHz_;
    fc.maxExposureUs = request_.period * 1e6;
    std::vector<uint16_t> rgb565;
    std::vector<uint8_t> gray;
    const auto t0 = std::chrono::steady_clock::now();
    if (scene) pipe_.render(*scene, request_.settings, fc, &rgb565, &gray);
    renderWall_ += seconds(t0);
    const om::ImageGeometry &g = pipe_.geometry();
    const int n = g.width * g.height;
    const bool isGray = request_.settings.grayscale;
    if (isGray) gray.resize(n, 0);
    else rgb565.resize(n, 0);
    std::string data;
    if (isGray) {
      data.assign(reinterpret_cast<const char *>(gray.data()), gray.size());
    } else {
      data.resize(2 * rgb565.size());
      for (size_t i = 0; i < rgb565.size(); i++) {
        data[2 * i] = static_cast<char>(rgb565[i] & 255);
        data[2 * i + 1] = static_cast<char>(rgb565[i] >> 8);
      }
    }
    const om::SensorState &st = pipe_.sensorState();
    const double ready = f + request_.readout;
    std::string control = "t=" + number(t) + ";ready=" + number(ready) + ";w=" + std::to_string(g.width) +
                          ";h=" + std::to_string(g.height) + ";gray=" + (isGray ? "1" : "0") +
                          ";exposure=" + number(st.exposureUs) + ";gain=" + number(st.gainDb) +
                          ";rgb=" + number(st.rgbGainDb[0]) + "," + number(st.rgbGainDb[1]) + "," +
                          number(st.rgbGainDb[2]) + ";start=" + number(f - st.exposureUs * 1e-6);
    if (!send("FRAM", control, data)) return;
    lastK_ = k;
    lastF_ = f;
    stats_.frames++;
    if (lastReady_ >= 0 && ready > lastReady_) {
      const double fps = 1 / (ready - lastReady_);
      stats_.fps = stats_.fps > 0 ? 0.9 * stats_.fps + 0.1 * fps : fps;
    }
    lastReady_ = ready;
    latencyFrom_ = f;
    lastW_ = g.width;
    lastH_ = g.height;
    lastIsGray_ = isGray;
    if (isGray) lastGray_.swap(gray);
    else last565_.swap(rgb565);
  }

  // Which views Webots renders at the end of the next step: those nearest to a frame's time,
  // while the script takes frames.
  void schedule(double t) {
    const double next = t + dt_;
    const bool active = running_ && pipe_.ready() && t - lastSnap_ < 1.0;
    bool need = false;
    if (active) {
      const double k = std::round(next / request_.period);
      need = std::fabs(next - k * request_.period) <= dt_ / 2 + 1e-9 || request_.period < dt_;
      if (pending_) need = need || std::fabs(next - frameTime(pendingK_)) <= dt_ / 2 + 1e-9;
    }
    pipe_.request(need);
    pipe_.forget(t - request_.period - request_.readout - 3 * dt_);
  }

  // logs/omni_<robot>.json, 4 times per simulated second: what the app shows while the camera
  // runs ("In campo"): the numbers of OmniStats and the last bytes sent to the sketch.
  void writeStatus(double t) {
    const OmniStats s = stats();
    std::string tail;
    char hex[3];
    for (uint8_t b : uartTail_) {
      std::snprintf(hex, sizeof hex, "%02x", b);
      tail += hex;
    }
    const std::string tmp = statusPath_ + ".tmp";
    FILE *f = std::fopen(tmp.c_str(), "w");
    if (!f) return;
    std::fprintf(f,
                 "{\"t\": %.3f, \"running\": %s, \"fps\": %.2f, \"latency_ms\": %.2f, \"frames\": %llu, "
                 "\"uart_rx\": %llu, \"uart_dropped\": %llu, \"printed\": %llu, \"baud\": %.0f, "
                 "\"model\": \"%s\", \"flicker\": %.3f, \"tail\": \"%s\"}\n",
                 t, s.running ? "true" : "false", s.fps, s.latencyMs, static_cast<unsigned long long>(s.frames),
                 static_cast<unsigned long long>(s.uartRx), static_cast<unsigned long long>(s.uartDropped),
                 static_cast<unsigned long long>(s.printed), port_ ? port_->toSketch.txBaud() : 0.0,
                 config_.model.c_str(), flicker_, tail.c_str());
    std::fclose(f);
    std::error_code ec;
    std::filesystem::rename(tmp, statusPath_, ec);
  }

  // The app asks for a photo of what the camera sees by creating logs/omni_<robot>.snap.
  void checkSnapTrigger() {
    if (++triggerCheck_ % 32 != 0) return;
    std::error_code ec;
    if (!std::filesystem::exists(snapTrigger_, ec)) return;
    std::filesystem::remove(snapTrigger_, ec);
    if (!saveFrame(rawPath_))
      std::fprintf(stderr, "[camera %s] no frame to save yet\n", robot_->getName().c_str());
  }

  webots::Robot *robot_ = nullptr;
  double dt_ = 0.004, start_ = 0;
  om::OmniConfig config_;
  OmniPipeline pipe_;
  ChildProcess child_;
  simmodels::SerialPort *port_ = nullptr;
  std::filesystem::path root_;
  std::string framebuffer_, snapTrigger_, rawPath_, statusPath_;
  std::deque<uint8_t> uartTail_;
  double nextStatus_ = 0;
  bool present_ = false, running_ = false, first_ = true, pending_ = false;
  std::vector<Record> rx_;
  FrameRequest request_;
  long long pendingK_ = 0, lastK_ = -1;
  double lastSnap_ = -1e9, lastReady_ = -1, latencyFrom_ = -1, lastF_ = 0;
  double flicker_ = 0, flickerHz_ = 100;
  int lastW_ = 0, lastH_ = 0;
  bool lastIsGray_ = false;
  std::vector<uint16_t> last565_;
  std::vector<uint8_t> lastGray_;
  OmniStats stats_;
  unsigned triggerCheck_ = 0;
  // ICARO_OMNI_PROFILE=1: where the wall time goes, printed at the end.
  bool profile_ = std::getenv("ICARO_OMNI_PROFILE") != nullptr;
  double renderWall_ = 0, scriptWall_ = 0, captureWall_ = 0;
};

ScriptCamera *camera = nullptr;

}  // namespace

bool omniBegin(webots::Robot *robot, const simmodels::Params &params, int stepMs) {
  if (camera) return camera->present();
  camera = new ScriptCamera();
  std::atexit([] { omniEnd(); });
  camera->begin(robot, params, stepMs);
  return camera->present();
}

void omniAfterStep(double t, double yawRate) {
  if (camera) camera->afterStep(t, yawRate);
}

void omniEnd() {
  if (camera) camera->end();
}

bool omniPresent() { return camera && camera->present(); }

OmniStats omniStats() { return camera ? camera->stats() : OmniStats(); }

const simmodels::omni::Lut *omniLut() { return camera ? camera->lut() : nullptr; }

bool omniSaveFrame(const std::string &path) { return camera && camera->saveFrame(path); }

void omniSetFlicker(double amplitude, double hz) {
  if (camera) camera->setFlicker(amplitude, hz);
}

}  // namespace icarohal
