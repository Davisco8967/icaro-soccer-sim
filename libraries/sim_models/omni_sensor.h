// Image sensor of the omni camera (docs/SPEC.md §4.5): from the light of each pixel (table
// of rays, omni_optics.h, coloured by cube_env.h) to the RGB565 or grayscale image the
// OpenMV script gets. Exposure, gain and white balance (automatic like the sensor's own
// loops, or fixed by the script), rolling shutter and motion blur when the robot turns,
// 100 Hz flicker of the hall lights, shot and read noise, fixed pattern noise and hot
// pixels, bloom around saturated points, gamma, brightness/contrast/saturation, mirror and
// flip, quantisation. The sensor constants come from libraries/openmv_sim/models.py.
// Pure C++, deterministic.
#ifndef SIM_MODELS_OMNI_SENSOR_H
#define SIM_MODELS_OMNI_SENSOR_H

#include <cmath>
#include <algorithm>
#include <cstdint>
#include <thread>
#include <vector>

#include "sim_models/cube_env.h"
#include "sim_models/noise.h"
#include "sim_models/omni_optics.h"

namespace simmodels {
namespace omni {

// Taps fainter than this (ghost reflections in the support) take their colour from the
// direction alone, without the parallax correction.
constexpr float kFaintTap = 0.15f;

struct SensorParams {
  double readoutTime = 0.012;    // s, first to last row of the full sensor
  double fullWell = 6000;        // electrons at saturation with gain 1
  double readNoise = 8;          // electrons rms
  double prnu = 0.01;            // spread of the pixel gains
  double dsnu = 0.002;           // spread of the pixel offsets (fraction of full scale)
  double hotPixels = 1e-4;       // fraction of pixels stuck bright
  double exposureRefUs = 8000;   // exposure that fills a pixel seeing linear radiance 1, gain 1
  double maxGainDb = 24;         // ceiling of the automatic gain
  double minExposureUs = 30;
  double aeTarget = 0.42;        // automatic exposure: mean gamma-encoded luma it aims at
  double gamma = 2.2;
};

// What the script asked (sensor module). NAN: keep the current value.
struct SensorSettings {
  bool grayscale = false;
  bool autoGain = true, autoExposure = true, autoWhiteBal = true;
  double gainDb = NAN, exposureUs = NAN, rgbGainDb[3] = {NAN, NAN, NAN};
  double gainCeilingDb = NAN;
  int brightness = 0, contrast = 0, saturation = 0;  // -3..3
  bool hmirror = false, vflip = false;
};

// Current values (the automatic loops change them frame by frame).
struct SensorState {
  double gainDb = 0, exposureUs = 10000, rgbGainDb[3] = {0, 0, 0};
};

struct FrameConditions {
  double time = 0;            // s, start of the exposure of the first row of the full sensor
  double yawRate = 0;         // rad/s, the robot's rotation about z
  double flicker = 0;         // amplitude of the light ripple, 0 steady .. 1
  double flickerHz = 100;     // twice the mains frequency
  double maxExposureUs = 33000;  // the frame period limits the exposure
};

struct FrameStats {
  double meanLuma = 0;     // gamma-encoded, 0..1
  double saturated = 0;    // fraction of clipped pixels
};

class OmniSensor {
 public:
  void setup(const SensorParams &params, const ImageGeometry &geometry, uint64_t seed) {
    params_ = params;
    geom_ = geometry;
    const int n = geometry.width * geometry.height;
    prnu_.assign(n, 1.0f);
    dsnu_.assign(n, 0.0f);
    Rng fixed(seed * 7919 + 13);
    for (int i = 0; i < n; i++) {
      // Fixed pattern: same sensor, same pattern in every frame and every run.
      const uint64_t h = hashMix(seed, static_cast<uint64_t>(i), 31);
      prnu_[i] = static_cast<float>(1 + params.prnu * fixed.gaussian());
      dsnu_[i] = static_cast<float>(params.dsnu * std::fabs(fixed.gaussian()));
      if (hashUnit(h) < params.hotPixels) dsnu_[i] += 0.6f;
    }
    rowTime_.assign(geometry.height, 0.0);
    for (int y = 0; y < geometry.height; y++)
      rowTime_[y] = (geometry.offsetY + (y + 0.5) * geometry.scale) / geometry.nativeH * params.readoutTime;
    for (int i = 0; i < 4096; i++) gaussTable_[i] = static_cast<float>(Rng(seed + 1000003ull * i).gaussian());
    for (int i = 0; i <= 1024; i++) gammaTable_[i] = static_cast<float>(std::pow(i / 1024.0, 1 / params.gamma));
    rng_ = Rng(seed + 99);
  }

  const ImageGeometry &geometry() const { return geom_; }

  // Light of every pixel (linear rgb, before the sensor) for the given frame conditions.
  // Rows are shared among a few threads; every pixel is computed the same way whatever the
  // number of threads, so the image does not depend on it.
  void light(const Lut &lut, const CubeEnv &env, const FrameConditions &fc, double exposureUs,
             std::vector<float> *out) const {
    const int h = lut.height;
    out->assign(static_cast<size_t>(3) * lut.width * h, 0.0f);
    const int threads = static_cast<int>(std::min<long>(threads_, std::max(1, h / 16)));
    if (threads <= 1) {
      lightRows(lut, env, fc, exposureUs, 0, h, out);
      return;
    }
    std::vector<std::thread> pool;
    for (int k = 0; k < threads; k++)
      pool.emplace_back([&, k] { lightRows(lut, env, fc, exposureUs, h * k / threads, h * (k + 1) / threads, out); });
    for (std::thread &t : pool) t.join();
  }

  // Threads for light() (1: none). Default: up to 4, as the machine allows.
  void setThreads(int n) { threads_ = std::max(1, n); }

 private:
  void lightRows(const Lut &lut, const CubeEnv &env, const FrameConditions &fc, double exposureUs, int y0, int y1,
                 std::vector<float> *out) const {
    const int w = lut.width;
    const double texp = exposureUs * 1e-6;
    const int blurSteps =
        std::max(1, std::min(4, static_cast<int>(std::ceil(std::fabs(fc.yawRate) * texp / 0.004))));
    for (int y = y0; y < y1; y++) {
      for (int s = 0; s < blurSteps; s++) {
        // Middle of this row's exposure (or of one slice of it), relative to the cube's time.
        const double tm = rowTime_[y] - texp * (1 - (s + 0.5) / blurSteps);
        const double ang = fc.yawRate * tm, c = std::cos(ang), sn = std::sin(ang);
        auto rot = [c, sn](const float *p) { return v3(c * p[0] - sn * p[1], sn * p[0] + c * p[1], p[2]); };
        const float k = 1.0f / blurSteps;
        for (int x = 0; x < w; x++) {
          const int i = y * w + x;
          float *px = &(*out)[3 * i];
          const uint32_t a = lut.first[i], b = lut.first[i + 1];
          double tChief = -1;
          V3 chiefD;
          for (uint32_t t = a; t < b; t++) {
            const LutTap &tp = lut.taps[t];
            const V3 o = rot(tp.o), d = rot(tp.d);
            float rgb[3];
            if (t == a) {
              env.trace(o, d, rgb, &tChief);
              chiefD = d;
            } else if (dot(d, chiefD) > 0.995) {
              env.traceAt(o, d, tChief, rgb);  // close to the chief ray: same scene distance
            } else if (std::max(tp.w[0], std::max(tp.w[1], tp.w[2])) < kFaintTap) {
              env.color(d, rgb);  // a faint ghost: its parallax does not show
            } else {
              env.trace(o, d, rgb, nullptr, 1);
            }
            for (int ch = 0; ch < 3; ch++) px[ch] += k * tp.w[ch] * rgb[ch];
          }
        }
      }
      for (int x = 0; x < w; x++)
        for (int ch = 0; ch < 3; ch++) (*out)[3 * (y * w + x) + ch] += lut.constant[3 * (y * w + x) + ch];
    }
  }

 public:
  // The image. rgb565 (or gray when settings.grayscale), row by row. Updates the automatic
  // exposure, gain and white balance in *state for the next frame.
  FrameStats render(const Lut &lut, const CubeEnv &env, const SensorSettings &st, SensorState *state,
                    const FrameConditions &fc, std::vector<uint16_t> *rgb565, std::vector<uint8_t> *gray) {
    applyManual(st, fc, state);
    std::vector<float> lin;
    light(lut, env, fc, state->exposureUs, &lin);
    const int w = lut.width, h = lut.height, n = w * h;
    const double texp = state->exposureUs * 1e-6;
    const double gain = std::pow(10, state->gainDb / 20);
    double wb[3];
    for (int c = 0; c < 3; c++) wb[c] = std::pow(10, state->rgbGainDb[c] / 20);
    const double toElectrons = state->exposureUs / params_.exposureRefUs * params_.fullWell;
    std::vector<float> v(static_cast<size_t>(3) * n);
    double sum[3] = {0, 0, 0};
    for (int y = 0; y < h; y++) {
      // Flicker: mean of 1 + a sin(2 pi f t) over this row's exposure.
      double flick = 1;
      if (fc.flicker > 0 && texp > 0) {
        const double t2 = fc.time + rowTime_[y], t1 = t2 - texp, wf = 2 * kPi * fc.flickerHz;
        flick = 1 + fc.flicker * (std::cos(wf * t1) - std::cos(wf * t2)) / (wf * texp);
      }
      for (int x = 0; x < w; x++) {
        const int i = y * w + x;
        for (int c = 0; c < 3; c++) {
          double e = lin[3 * i + c] * toElectrons * flick * prnu_[i];
          sum[c] += lin[3 * i + c];
          e += std::sqrt(std::max(0.0, e)) * gauss() + params_.readNoise * gauss();
          v[3 * i + c] = static_cast<float>(e / params_.fullWell * gain * wb[c] + dsnu_[i]);
        }
      }
    }
    bloom(&v, w, h);
    // Encoding and the image the script gets.
    if (st.grayscale) gray->assign(n, 0);
    else rgb565->assign(n, 0);
    const double sat = 1 + 0.25 * st.saturation, con = 1 + 0.15 * st.contrast, bri = 0.06 * st.brightness;
    FrameStats stats;
    double lumaSum = 0;
    long clipped = 0;
    for (int y = 0; y < h; y++)
      for (int x = 0; x < w; x++) {
        const int i = y * w + x;
        double g[3];
        for (int c = 0; c < 3; c++) {
          const double lv = v[3 * i + c];
          if (lv >= 1) clipped++;
          g[c] = gammaTable_[static_cast<int>(std::lround(std::max(0.0, std::min(1.0, lv)) * 1024))];
        }
        const double luma = 0.299 * g[0] + 0.587 * g[1] + 0.114 * g[2];
        for (int c = 0; c < 3; c++) {
          double q = luma + (g[c] - luma) * sat;
          q = (q - 0.5) * con + 0.5 + bri;
          g[c] = std::max(0.0, std::min(1.0, q));
        }
        const int ox = st.hmirror ? w - 1 - x : x, oy = st.vflip ? h - 1 - y : y, o = oy * w + ox;
        const double outLuma = 0.299 * g[0] + 0.587 * g[1] + 0.114 * g[2];
        lumaSum += outLuma;
        if (st.grayscale) {
          (*gray)[o] = static_cast<uint8_t>(std::lround(outLuma * 255));
        } else {
          const int r5 = static_cast<int>(std::lround(g[0] * 31)), g6 = static_cast<int>(std::lround(g[1] * 63)),
                    b5 = static_cast<int>(std::lround(g[2] * 31));
          (*rgb565)[o] = static_cast<uint16_t>((r5 << 11) | (g6 << 5) | b5);
        }
      }
    stats.meanLuma = n ? lumaSum / n : 0;
    stats.saturated = n ? static_cast<double>(clipped) / (3.0 * n) : 0;
    adapt(st, fc, stats, sum, state);
    return stats;
  }

 private:
  float gauss() { return gaussTable_[rng_.next() >> 52]; }

  void applyManual(const SensorSettings &st, const FrameConditions &fc, SensorState *s) const {
    if (!st.autoGain && std::isfinite(st.gainDb)) s->gainDb = st.gainDb;
    if (!st.autoExposure && std::isfinite(st.exposureUs)) s->exposureUs = st.exposureUs;
    if (!st.autoWhiteBal)
      for (int c = 0; c < 3; c++)
        if (std::isfinite(st.rgbGainDb[c])) s->rgbGainDb[c] = st.rgbGainDb[c];
    s->exposureUs = std::max(params_.minExposureUs, std::min(fc.maxExposureUs, s->exposureUs));
    s->gainDb = std::max(0.0, std::min(36.0, s->gainDb));
  }

  // Light leaking from saturated pixels into their neighbours.
  static void bloom(std::vector<float> *v, int w, int h) {
    std::vector<float> extra(v->size(), 0.0f);
    bool any = false;
    for (int y = 0; y < h; y++)
      for (int x = 0; x < w; x++)
        for (int c = 0; c < 3; c++) {
          const float over = (*v)[3 * (y * w + x) + c] - 1.0f;
          if (over <= 0) continue;
          any = true;
          for (int dy = -2; dy <= 2; dy++)
            for (int dx = -2; dx <= 2; dx++) {
              const int xx = x + dx, yy = y + dy;
              if ((dx || dy) && xx >= 0 && yy >= 0 && xx < w && yy < h)
                extra[3 * (yy * w + xx) + c] += over * 0.06f / (dx * dx + dy * dy);
            }
        }
    if (any)
      for (size_t i = 0; i < v->size(); i++) (*v)[i] += extra[i];
  }

  // The sensor's automatic loops: exposure first, then gain; grey-world white balance.
  void adapt(const SensorSettings &st, const FrameConditions &fc, const FrameStats &stats, const double sum[3],
             SensorState *s) const {
    if (st.autoExposure || st.autoGain) {
      const double mean = std::max(0.01, stats.meanLuma);
      const double ratio = std::pow(params_.aeTarget / mean, params_.gamma);
      const double step = std::pow(std::max(0.25, std::min(4.0, ratio)), 0.6);  // damped
      const double ceiling = std::isfinite(st.gainCeilingDb) ? st.gainCeilingDb : params_.maxGainDb;
      double exposure = s->exposureUs, gain = std::pow(10, s->gainDb / 20);
      double total = exposure * gain * step;
      if (st.autoExposure) {
        exposure = std::max(params_.minExposureUs, std::min(fc.maxExposureUs, total / (st.autoGain ? 1 : gain)));
      }
      if (st.autoGain) {
        gain = std::max(1.0, std::min(std::pow(10, ceiling / 20), total / exposure));
        if (st.autoExposure && gain <= 1.0) exposure = std::max(params_.minExposureUs, std::min(fc.maxExposureUs, total));
      }
      s->exposureUs = exposure;
      s->gainDb = 20 * std::log10(gain);
    }
    if (st.autoWhiteBal && sum[1] > 0) {
      for (int c = 0; c < 3; c += 2) {
        if (sum[c] <= 0) continue;
        const double target = 20 * std::log10(sum[1] / sum[c]);
        s->rgbGainDb[c] += 0.3 * (std::max(-6.0, std::min(6.0, target)) - s->rgbGainDb[c]);
      }
      s->rgbGainDb[1] = 0;
    }
  }

  SensorParams params_;
  ImageGeometry geom_;
  std::vector<float> prnu_, dsnu_;
  std::vector<double> rowTime_;
  float gaussTable_[4096];
  float gammaTable_[1025];
  Rng rng_;
  int threads_ = static_cast<int>(std::max(1u, std::min(4u, std::thread::hardware_concurrency())));
};

// RGB565 to 8-bit channels the way OpenMV expands them.
inline void rgb565To888(uint16_t p, int *r, int *g, int *b) {
  *r = (((p >> 11) & 31) * 255 + 15) / 31;
  *g = (((p >> 5) & 63) * 255 + 31) / 63;
  *b = ((p & 31) * 255 + 15) / 31;
}

}  // namespace omni
}  // namespace simmodels

#endif
