// The omni camera of a robot from its customData, which protos/IcaroRobot.proto writes from
// the omni* fields (SI units, robot frame: x forward, y left, z up, origin on the floor).
// Pure C++.
#ifndef SIM_MODELS_OMNI_SETUP_H
#define SIM_MODELS_OMNI_SETUP_H

#include <string>
#include <vector>

#include "sim_models/omni_optics.h"
#include "sim_models/params.h"

namespace simmodels {
namespace omni {

// A Webots RangeFinder (planar projection) gives the distance along its axis, not along
// the ray: measured by worlds/test_omni_env.wbt.
constexpr bool kRangeFinderPlanar = true;

struct OmniConfig {
  bool enabled = false;
  std::string model = "OpenMV H7";
  std::string script;
  Assembly assembly;
  V3 envCenter;            // centre of the views around the mirror (cube_env.h)
  int envResolution = 192;
  double envFov = 1.6;
  int uartPort = 1, uartBuffer = 64;
  bool parallax = true;
};

// Camera frame for a lens at `origin`: image right = robot left and image down = robot back
// (the robot front at the top of the image) when tilt and rotation are 0.
inline Frame cameraFrame(V3 origin, double tilt, double rotation) {
  return tiltedFrame(origin, tilt, kPi / 2 + rotation);
}

// False with a message when a key is missing or wrong; c->enabled is false without "omni=1".
inline bool omniConfigFromParams(const Params &p, OmniConfig *c, std::string *error) {
  auto fail = [error](const std::string &m) {
    if (error) *error = m;
    return false;
  };
  auto list = [&p](const char *key, size_t n, std::vector<double> *out) {
    *out = p.numbers(key);
    return out->size() == n;
  };
  *c = OmniConfig();
  if (p.number("omni", 0) != 1) return true;
  c->enabled = true;
  c->model = p.text("omni_model", c->model);
  c->script = p.text("omni_script");
  Assembly &as = c->assembly;
  std::vector<double> v;

  if (!list("omni_cam_pose", 5, &v)) return fail("omni_cam_pose needs x,y,z,tilt,rotation");
  as.camera.frame = cameraFrame(v3(v[0], v[1], v[2]), v[3], v[4]);
  if (!list("omni_lens", 7, &v)) return fail("omni_lens needs fov,fisheye,k1,k2,focus,f-number,vignetting");
  Lens &lens = as.camera.lens;
  lens.hfov = v[0];
  lens.fisheye = v[1] != 0;
  lens.k1 = v[2];
  lens.k2 = v[3];
  lens.focusDistance = v[4];
  lens.fNumber = v[5];
  lens.vignetting = v[6];

  Mirror &m = as.mirror;
  Profile &pf = m.profile;
  if (!shapeFromName(p.text("omni_mirror_shape"), &pf.shape)) return fail("unknown omni_mirror_shape");
  if (!list("omni_mirror_params", 6, &v)) return fail("omni_mirror_params needs 6 numbers");
  pf.radius = v[0];
  pf.coneHalfAngle = v[1];
  pf.a = v[2];
  pf.b = v[3];
  pf.sphereRadius = v[4];
  pf.parabolaFocus = v[5];
  if (pf.shape == Shape::Profile) {
    v = p.numbers("omni_mirror_profile");
    if (v.size() % 2 != 0) return fail("omni_mirror_profile needs pairs r,z");
    for (size_t i = 0; i + 1 < v.size(); i += 2) {
      pf.pr.push_back(v[i]);
      pf.pz.push_back(v[i + 1]);
    }
  }
  std::string why;
  if (!pf.prepare(&why)) return fail(why);
  if (!list("omni_mirror_pose", 4, &v)) return fail("omni_mirror_pose needs x,y,z,tilt");
  m.frame = tiltedFrame(v3(v[0], v[1], v[2]), v[3]);
  if (!list("omni_mirror_surface", 4, &v)) return fail("omni_mirror_surface needs r,g,b,roughness");
  for (int k = 0; k < 3; k++) m.reflectance[k] = v[k];
  m.roughness = v[3];
  if (!finishFromName(p.text("omni_mirror_finish"), &m.finish)) return fail("unknown omni_mirror_finish");
  if (!list("omni_mirror_ripple", 2, &v)) return fail("omni_mirror_ripple needs period,depth");
  m.ripplePeriod = v[0];
  m.rippleDepth = v[1];
  if (!list("omni_mirror_dirt", 2, &v)) return fail("omni_mirror_dirt needs dirt,scratches");
  m.dirt = v[0];
  m.scratches = v[1];

  Support &s = as.support;
  if (!supportFromName(p.text("omni_support"), &s.type)) return fail("unknown omni_support");
  if (!list("omni_support_geom", 8, &v)) return fail("omni_support_geom needs 8 numbers");
  s.axisX = v[0];
  s.axisY = v[1];
  s.zBottom = v[2];
  s.zTop = v[3];
  s.rBottom = v[4];
  s.rTop = v[5];
  s.thickness = v[6];
  s.index = v[7];
  if (!list("omni_support_color", 3, &v)) return fail("omni_support_color needs r,g,b");
  for (int k = 0; k < 3; k++) s.transmit[k] = v[k];
  s.dirt = p.number("omni_support_dirt", 0);

  if (!list("omni_env", 5, &v)) return fail("omni_env needs x,y,z,resolution,fov");
  c->envCenter = v3(v[0], v[1], v[2]);
  c->envResolution = static_cast<int>(v[3]);
  c->envFov = v[4];
  if (!list("omni_uart", 2, &v)) return fail("omni_uart needs port,buffer");
  c->uartPort = static_cast<int>(v[0]);
  c->uartBuffer = static_cast<int>(v[1]);
  c->parallax = p.number("omni_parallax", 1) != 0;
  as.seed = static_cast<uint64_t>(p.number("noise_seed", 1));
  return true;
}

}  // namespace omni
}  // namespace simmodels

#endif
