// Unit test for libraries/sim_models/cube_env.h and omni_sensor.h (what the mirror sees and
// the image sensor). Built by `make unit`.
#include "sim_models/omni_sensor.h"

#include <cassert>
#include <cmath>
#include <cstdio>

using namespace simmodels::omni;

static bool near(double a, double b, double tol) { return std::fabs(a - b) <= tol; }

// Direction of the centre of pixel (col, row) of face f (what a Webots camera does).
static V3 pixelDir(int f, int col, int row, int res, double tanHalf) {
  const CubeFace &cf = cubeFace(f);
  const double x = ((col + 0.5) / res * 2 - 1) * tanHalf, y = (1 - (row + 0.5) / res * 2) * tanHalf;
  return normalized(cf.forward + cf.right * x + cf.up * y);
}

static void testCubeMapping() {
  CubeEnv env;
  const int res = 32;
  env.setup(v3(0, 0, 0.2), res, kPi / 2, false, 5);
  for (int f = 0; f < 6; f++) {
    // Each face's right and up are perpendicular to its forward, and right x up = -forward
    // (image columns to the right, rows downwards, looking along forward).
    const CubeFace &cf = cubeFace(f);
    assert(near(dot(cf.right, cf.forward), 0, 1e-12) && near(dot(cf.up, cf.forward), 0, 1e-12));
    assert(near(dot(cross(cf.right, cf.up), cf.forward), -1, 1e-12));
    for (int k = 0; k < 20; k++) {
      const int col = (k * 7) % res, row = (k * 11) % res;
      double c, r;
      assert(env.locate(pixelDir(f, col, row, res, 1), &c, &r) == f || col == 0 || row == 0 || col == res - 1 ||
             row == res - 1);
      if (env.locate(pixelDir(f, col, row, res, 1), &c, &r) == f) assert(near(c, col, 1e-9) && near(r, row, 1e-9));
    }
  }
  // Colour: face 0 red, face 5 (down) green; bilinear inside a face.
  std::vector<float> red(3 * res * res, 0), green(3 * res * res, 0);
  for (int i = 0; i < res * res; i++) {
    red[3 * i] = 1;
    green[3 * i + 1] = 1;
  }
  env.setColorLinear(0, red.data());
  env.setColorLinear(5, green.data());
  float rgb[3];
  env.color(v3(1, 0.1, 0.2), rgb);
  assert(rgb[0] == 1 && rgb[1] == 0);
  env.color(v3(0.1, 0, -1), rgb);
  assert(rgb[1] == 1 && rgb[0] == 0);
  // BGRA from Webots, sRGB to linear.
  std::vector<unsigned char> bgra(4 * res * res, 0);
  for (int i = 0; i < res * res; i++) bgra[4 * i + 2] = 255, bgra[4 * i + 1] = 128;
  env.setColor(1, bgra.data());
  env.color(v3(0, 1, 0), rgb);
  assert(near(rgb[0], 1, 1e-6) && near(rgb[1], 0.2158, 1e-3) && rgb[2] == 0);
}

// The scene is the floor (z = 0) seen from 20 cm: a ray from 3 cm beside the centre finds
// the same floor point it would really hit.
static void testParallax() {
  for (int planar = 0; planar < 2; planar++) {
    CubeEnv env;
    const int res = 128;
    env.setup(v3(0, 0, 0.2), res, kPi / 2, planar == 1, 5);
    std::vector<float> depth(res * res);
    for (int f = 0; f < 6; f++) {
      for (int row = 0; row < res; row++)
        for (int col = 0; col < res; col++) {
          const V3 d = pixelDir(f, col, row, res, 1);
          const double euclid = d.z < -1e-6 ? std::min(5.0, 0.2 / -d.z) : 5.0;
          depth[row * res + col] = static_cast<float>(planar ? euclid * dot(d, cubeFace(f).forward) : euclid);
        }
      env.setDepth(f, depth.data());
    }
    const V3 o = v3(0.03, 0, 0.2), dir = normalized(v3(0.5, 0.1, -0.5));
    double t = 0;
    float rgb[3];
    env.trace(o, dir, rgb, &t);
    const double truth = 0.2 / -dir.z;
    assert(near(t, truth, 0.01 * truth));
    // Without the correction the centre would be looking 3 cm off: about 4 degrees here.
    const V3 seen = normalized(o + dir * t - env.center());
    const V3 hit = o + dir * truth;
    assert(dot(seen, normalized(hit - env.center())) > 0.9999);
  }
}

// A table where every pixel looks straight at a horizontal direction: column x at azimuth
// x * step around the robot.
static Lut ringLut(int w, int h, double step) {
  Lut lut;
  lut.width = w;
  lut.height = h;
  lut.first.assign(w * h + 1, 0);
  lut.constant.assign(3 * w * h, 0);
  lut.kind.assign(w * h, kDirect);
  lut.floorDist.assign(w * h, -1);
  for (int y = 0; y < h; y++)
    for (int x = 0; x < w; x++) {
      const int i = y * w + x;
      lut.first[i] = static_cast<uint32_t>(lut.taps.size());
      LutTap t;
      const double a = (x - w / 2) * step;
      t.o[0] = 0, t.o[1] = 0, t.o[2] = 0.2f;
      t.d[0] = static_cast<float>(std::cos(a)), t.d[1] = static_cast<float>(std::sin(a)), t.d[2] = 0;
      t.w[0] = t.w[1] = t.w[2] = 1;
      lut.taps.push_back(t);
    }
  lut.first[w * h] = static_cast<uint32_t>(lut.taps.size());
  return lut;
}

// All six faces of one grey (linear value v), or with a dark stripe at azimuth 0 on face 0.
static CubeEnv uniformEnv(float v, bool stripe = false) {
  CubeEnv env;
  const int res = 64;
  env.setup(v3(0, 0, 0.2), res, kPi / 2, false, 5);
  std::vector<float> c(3 * res * res, v);
  for (int f = 0; f < 6; f++) {
    std::vector<float> face = c;
    if (stripe && f == 0)
      for (int row = 0; row < res; row++)
        for (int col = res / 2 - 1; col <= res / 2; col++)
          for (int k = 0; k < 3; k++) face[3 * (row * res + col) + k] = 0;
    env.setColorLinear(f, face.data());
  }
  return env;
}

static ImageGeometry geometry(int w, int h) { return imageGeometry(640, 480, 6e-6, w, h); }

static double mean(const std::vector<uint8_t> &g) {
  double s = 0;
  for (uint8_t v : g) s += v;
  return s / g.size();
}

static void testExposureAndAuto() {
  const Lut lut = ringLut(80, 60, 0.01);
  const CubeEnv env = uniformEnv(0.2f);
  OmniSensor sensor;
  SensorParams params;
  params.readNoise = 0;
  params.fullWell = 1e9;  // no visible shot noise
  params.prnu = params.dsnu = params.hotPixels = 0;
  sensor.setup(params, geometry(80, 60), 3);
  SensorSettings st;
  st.grayscale = true;
  st.autoGain = st.autoExposure = st.autoWhiteBal = false;
  st.gainDb = 0;
  st.exposureUs = 2000;
  SensorState state;
  FrameConditions fc;
  std::vector<uint16_t> rgb;
  std::vector<uint8_t> gray, gray2;
  sensor.render(lut, env, st, &state, fc, &rgb, &gray);
  st.exposureUs = 4000;
  sensor.render(lut, env, st, &state, fc, &rgb, &gray2);
  // Linear 0.2 * 2000/8000 = 0.05 -> gamma 0.256; doubled -> 0.1 -> 0.351.
  assert(near(mean(gray) / 255, std::pow(0.05, 1 / 2.2), 0.01));
  assert(near(mean(gray2) / 255, std::pow(0.1, 1 / 2.2), 0.01));
  assert(state.exposureUs == 4000 && state.gainDb == 0);
  // Automatic: from a very short exposure it reaches the target in a few dozen frames.
  st.autoGain = st.autoExposure = true;
  state.exposureUs = 100;
  for (int i = 0; i < 40; i++) sensor.render(lut, env, st, &state, fc, &rgb, &gray);
  assert(near(mean(gray) / 255, params.aeTarget, 0.04));
  // Set to manual without a value: keeps what the automatic loop found.
  const double found = state.exposureUs;
  st.autoGain = st.autoExposure = false;
  st.exposureUs = st.gainDb = NAN;
  sensor.render(lut, env, st, &state, fc, &rgb, &gray);
  assert(state.exposureUs == found);
  // Dark scene: exposure up to the frame period, then gain.
  const CubeEnv dark = uniformEnv(0.002f);
  st.autoGain = st.autoExposure = true;
  fc.maxExposureUs = 16000;
  for (int i = 0; i < 60; i++) sensor.render(lut, dark, st, &state, fc, &rgb, &gray);
  assert(state.exposureUs == 16000 && state.gainDb > 6);
}

static double stddev(const std::vector<uint8_t> &g) {
  const double m = mean(g);
  double s = 0;
  for (uint8_t v : g) s += (v - m) * (v - m);
  return std::sqrt(s / g.size());
}

static void testNoise() {
  const Lut lut = ringLut(80, 60, 0.01);
  const CubeEnv env = uniformEnv(0.05f);
  OmniSensor sensor;
  SensorParams params;
  params.prnu = params.dsnu = params.hotPixels = 0;
  sensor.setup(params, geometry(80, 60), 3);
  SensorSettings st;
  st.grayscale = true;
  st.autoGain = st.autoExposure = st.autoWhiteBal = false;
  SensorState state;
  FrameConditions fc;
  std::vector<uint16_t> rgb;
  std::vector<uint8_t> low, high;
  st.gainDb = 0;
  st.exposureUs = 16000;
  sensor.render(lut, env, st, &state, fc, &rgb, &low);
  st.gainDb = 18;  // same brightness with 1/8 of the light: noisier
  st.exposureUs = 2000;
  sensor.render(lut, env, st, &state, fc, &rgb, &high);
  assert(near(mean(low), mean(high), 4));
  assert(stddev(high) > 2 * stddev(low) && stddev(low) > 0.3);
  // Same seed, same frames.
  OmniSensor again;
  again.setup(params, geometry(80, 60), 3);
  std::vector<uint8_t> repeat;
  st.gainDb = 0;
  st.exposureUs = 16000;
  SensorState s2;
  again.render(lut, env, st, &s2, fc, &rgb, &repeat);
  assert(repeat == low);
}

static void testFlickerAndRollingShutter() {
  const Lut lut = ringLut(120, 90, 0.004);
  OmniSensor sensor;
  SensorParams params;
  params.readNoise = 0;
  params.fullWell = 1e9;
  params.prnu = params.dsnu = params.hotPixels = 0;
  sensor.setup(params, geometry(120, 90), 3);
  SensorSettings st;
  st.grayscale = true;
  st.autoGain = st.autoExposure = st.autoWhiteBal = false;
  st.gainDb = 0;
  SensorState state;
  FrameConditions fc;
  fc.flicker = 0.4;
  std::vector<uint16_t> rgb;
  std::vector<uint8_t> gray;
  auto rowSpread = [&](double exposureUs) {
    st.exposureUs = exposureUs;
    const CubeEnv env = uniformEnv(0.4f * 8000 / static_cast<float>(exposureUs));
    sensor.render(lut, env, st, &state, fc, &rgb, &gray);
    double lo = 1e9, hi = 0;
    for (int y = 0; y < 90; y++) {
      double s = 0;
      for (int x = 0; x < 120; x++) s += gray[y * 120 + x];
      lo = std::min(lo, s / 120);
      hi = std::max(hi, s / 120);
    }
    return (hi - lo) / 255;
  };
  assert(rowSpread(2000) > 0.06);   // dark and bright bands
  assert(rowSpread(10000) < 0.01);  // a whole light period: steady
  // Turning at 6 rad/s: rows read later see the stripe at another column.
  fc.flicker = 0;
  st.exposureUs = 500;
  const CubeEnv env = uniformEnv(0.5f, true);
  auto stripeColumn = [&](int row) {
    int best = 0;
    for (int x = 1; x < 120; x++)
      if (gray[row * 120 + x] < gray[row * 120 + best]) best = x;
    return best;
  };
  fc.yawRate = 0;
  sensor.render(lut, env, st, &state, fc, &rgb, &gray);
  assert(stripeColumn(0) == stripeColumn(89));
  fc.yawRate = 6;
  sensor.render(lut, env, st, &state, fc, &rgb, &gray);
  // Readout of the whole sensor 12 ms: 6 * 0.0113 rad = 0.068 rad = 17 columns of 0.004 rad.
  const int shift = stripeColumn(0) - stripeColumn(89);
  assert(shift >= 14 && shift <= 19);
}

static void testEncoding() {
  const Lut lut = ringLut(40, 30, 0.02);
  OmniSensor sensor;
  SensorParams params;
  params.readNoise = 0;
  params.fullWell = 1e9;
  params.prnu = params.dsnu = params.hotPixels = 0;
  sensor.setup(params, geometry(40, 30), 3);
  SensorSettings st;
  st.autoGain = st.autoExposure = st.autoWhiteBal = false;
  st.gainDb = 0;
  st.exposureUs = 8000;
  SensorState state;
  FrameConditions fc;
  std::vector<uint16_t> rgb;
  std::vector<uint8_t> gray;
  sensor.render(lut, uniformEnv(2.0f), st, &state, fc, &rgb, &gray);
  assert(rgb[0] == 0xFFFF && rgb[599] == 0xFFFF);  // saturated white
  int r, g, b;
  rgb565To888(0xF800, &r, &g, &b);
  assert(r == 255 && g == 0 && b == 0);
  rgb565To888(0x07E0, &r, &g, &b);
  assert(r == 0 && g == 255 && b == 0);
  // Mirror: the stripe moves to the other side.
  const CubeEnv env = uniformEnv(0.5f, true);
  st.grayscale = true;
  sensor.render(lut, env, st, &state, fc, &rgb, &gray);
  int col = 0;
  for (int x = 0; x < 40; x++)
    if (gray[x] < gray[col]) col = x;
  st.hmirror = true;
  sensor.render(lut, env, st, &state, fc, &rgb, &gray);
  int mirrored = 0;
  for (int x = 0; x < 40; x++)
    if (gray[x] < gray[mirrored]) mirrored = x;
  assert(mirrored == 39 - col);
}

int main() {
  testCubeMapping();
  testParallax();
  testExposureAndAuto();
  testNoise();
  testFlickerAndRollingShutter();
  testEncoding();
  std::printf("PASS test_omni_sensor\n");
  return 0;
}
