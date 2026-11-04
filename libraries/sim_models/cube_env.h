// What the omni camera's mirror can see (docs/SPEC.md §4.5): six 90-degree views from the
// centre of the mirror (the faces of a cube, Webots Camera and RangeFinder devices
// "omni env i" / "omni depth i"), with the distance of every point. A world ray leaving
// from a point of the mirror gets its colour from here, corrected for the parallax between
// that point and the centre. Pure C++, robot frame.
#ifndef SIM_MODELS_CUBE_ENV_H
#define SIM_MODELS_CUBE_ENV_H

#include <cmath>
#include <vector>

#include "sim_models/omni_optics.h"

namespace simmodels {
namespace omni {

// Face i looks along `forward`; image columns grow along `right`, rows along -`up`.
// Faces 0..3 are the sides (+x, +y, -x, -y: a Webots camera turned by i*90 degrees about z),
// 4 looks up and 5 down (turned by -90 and +90 degrees about y).
struct CubeFace {
  V3 forward, right, up;
};

inline const CubeFace &cubeFace(int i) {
  static const CubeFace faces[6] = {
      {v3(1, 0, 0), v3(0, -1, 0), v3(0, 0, 1)},  {v3(0, 1, 0), v3(1, 0, 0), v3(0, 0, 1)},
      {v3(-1, 0, 0), v3(0, 1, 0), v3(0, 0, 1)},  {v3(0, -1, 0), v3(-1, 0, 0), v3(0, 0, 1)},
      {v3(0, 0, 1), v3(0, -1, 0), v3(-1, 0, 0)}, {v3(0, 0, -1), v3(0, -1, 0), v3(1, 0, 0)}};
  return faces[i];
}

class CubeEnv {
 public:
  // res x res pixels per face, field of view `fov` (a little over 90 degrees leaves a margin).
  // planarDepth: the RangeFinder gives the distance along the face axis, not along the ray.
  void setup(V3 center, int res, double fov, bool planarDepth, double maxRange) {
    center_ = center;
    res_ = res;
    tanHalf_ = std::tan(fov / 2);
    planarDepth_ = planarDepth;
    maxRange_ = maxRange;
    for (int f = 0; f < 6; f++) {
      color_[f].assign(static_cast<size_t>(3) * res * res, 0.0f);
      depth_[f].assign(static_cast<size_t>(res) * res, static_cast<float>(maxRange));
      hasColor_[f] = hasDepth_[f] = false;
    }
    for (int i = 0; i < 256; i++) {  // sRGB to linear
      const double c = i / 255.0;
      linear_[i] = static_cast<float>(c <= 0.04045 ? c / 12.92 : std::pow((c + 0.055) / 1.055, 2.4));
    }
  }

  V3 center() const { return center_; }
  int resolution() const { return res_; }

  // A Webots camera image (BGRA, row by row from the top left).
  void setColor(int face, const unsigned char *bgra) {
    std::vector<float> &c = color_[face];
    for (int i = 0; i < res_ * res_; i++) {
      c[3 * i] = linear_[bgra[4 * i + 2]];
      c[3 * i + 1] = linear_[bgra[4 * i + 1]];
      c[3 * i + 2] = linear_[bgra[4 * i]];
    }
    hasColor_[face] = true;
  }

  // Linear rgb directly (tests).
  void setColorLinear(int face, const float *rgb) {
    color_[face].assign(rgb, rgb + 3 * res_ * res_);
    hasColor_[face] = true;
  }

  // A Webots range finder image (metres; inf beyond its range).
  void setDepth(int face, const float *depth) {
    std::vector<float> &d = depth_[face];
    for (int i = 0; i < res_ * res_; i++) d[i] = std::isfinite(depth[i]) && depth[i] > 0 ? depth[i] : static_cast<float>(maxRange_);
    hasDepth_[face] = true;
  }

  // Face seen in direction d and the continuous pixel position on it. The faces look along
  // the axes: the face is the one of the largest component.
  int locate(V3 d, double *col, double *row) const {
    const double ax = std::fabs(d.x), ay = std::fabs(d.y), az = std::fabs(d.z);
    int best;
    double bestDot;
    if (ax >= ay && ax >= az) {
      best = d.x >= 0 ? 0 : 2;
      bestDot = ax;
    } else if (ay >= az) {
      best = d.y >= 0 ? 1 : 3;
      bestDot = ay;
    } else {
      best = d.z >= 0 ? 4 : 5;
      bestDot = az;
    }
    const CubeFace &cf = cubeFace(best);
    const double x = dot(d, cf.right) / bestDot / tanHalf_, y = dot(d, cf.up) / bestDot / tanHalf_;
    *col = (x + 1) / 2 * res_ - 0.5;
    *row = (1 - y) / 2 * res_ - 0.5;
    return best;
  }

  // Linear rgb seen from the centre in direction d (bilinear).
  void color(V3 d, float rgb[3]) const {
    double col, row;
    const int f = locate(d, &col, &row);
    const std::vector<float> &c = color_[f];
    const double cx = std::max(0.0, std::min(res_ - 1.0, col)), cy = std::max(0.0, std::min(res_ - 1.0, row));
    const int x0 = static_cast<int>(cx), y0 = static_cast<int>(cy);
    const int x1 = std::min(x0 + 1, res_ - 1), y1 = std::min(y0 + 1, res_ - 1);
    const float fx = static_cast<float>(cx - x0), fy = static_cast<float>(cy - y0);
    const float *p00 = &c[3 * (y0 * res_ + x0)], *p10 = &c[3 * (y0 * res_ + x1)];
    const float *p01 = &c[3 * (y1 * res_ + x0)], *p11 = &c[3 * (y1 * res_ + x1)];
    for (int k = 0; k < 3; k++)
      rgb[k] = (p00[k] * (1 - fx) + p10[k] * fx) * (1 - fy) + (p01[k] * (1 - fx) + p11[k] * fx) * fy;
  }

  // Distance from the centre to the scene in direction d (unit), nearest pixel.
  double distance(V3 d) const {
    double col, row;
    const int f = locate(d, &col, &row);
    if (!hasDepth_[f]) return maxRange_;
    const int x = std::max(0, std::min(res_ - 1, static_cast<int>(std::lround(col))));
    const int y = std::max(0, std::min(res_ - 1, static_cast<int>(std::lround(row))));
    const double v = depth_[f][y * res_ + x];
    return planarDepth_ ? v / std::max(0.2, dot(d, cubeFace(f).forward)) : v;
  }

  // Colour along the world ray (o, dir): the scene point is found by moving along the ray
  // until its distance matches the depth seen from the centre. *tOut: distance along the ray.
  void trace(V3 o, V3 dir, float rgb[3], double *tOut, int iterations = 3) const {
    double t = distance(dir);
    V3 x = o + dir * t;
    for (int k = 0; k < iterations; k++) {
      const V3 v = x - center_;
      const double len = norm(v);
      if (len < 1e-6) break;
      const V3 dc = v * (1 / len);
      const V3 scene = center_ + dc * distance(dc);
      const double next = std::max(1e-4, dot(scene - o, dir));
      const bool settled = std::fabs(next - t) < 1e-3 * t;  // under a millimetre per metre
      t = next;
      x = o + dir * t;
      if (settled) break;
    }
    if (tOut) *tOut = t;
    traceAt(o, dir, t, rgb);
  }

  // Colour along the ray when the distance t to the scene is already known.
  void traceAt(V3 o, V3 dir, double t, float rgb[3]) const {
    const V3 v = o + dir * t - center_;
    color(norm(v) > 1e-6 ? normalized(v) : dir, rgb);
  }

  // Faces the table of rays can need (to switch the other devices off).
  std::vector<bool> facesNeeded(const Lut &lut) const {
    std::vector<bool> need(6, false);
    const double reach[] = {0.02, 0.05, 0.12, 0.3, 1.0, 4.0};
    for (const LutTap &tp : lut.taps) {
      const V3 o = v3(tp.o[0], tp.o[1], tp.o[2]), d = v3(tp.d[0], tp.d[1], tp.d[2]);
      for (double r : reach) {
        double col, row;
        const V3 v = o + d * r - center_;
        if (norm(v) > 1e-6) need[locate(normalized(v), &col, &row)] = true;
      }
    }
    return need;
  }

 private:
  V3 center_;
  int res_ = 0;
  double tanHalf_ = 1, maxRange_ = 5;
  bool planarDepth_ = false;
  std::vector<float> color_[6], depth_[6];
  bool hasColor_[6] = {false, false, false, false, false, false};
  bool hasDepth_[6] = {false, false, false, false, false, false};
  float linear_[256];
};

}  // namespace omni
}  // namespace simmodels

#endif
