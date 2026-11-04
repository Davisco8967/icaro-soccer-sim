// The omni camera from customData (sim_models/omni_setup.h), as protos/IcaroRobot.proto
// writes it. worlds/test_omni_env.wbt checks the real PROTO output; this checks the parsing.
#include <cassert>
#include <cmath>
#include <cstdio>
#include <string>

#include "sim_models/omni_setup.h"

using namespace simmodels;
using namespace simmodels::omni;

static bool near(double a, double b, double tol) { return std::fabs(a - b) <= tol; }

// What the PROTO writes with the default fields on a 15 cm body.
static std::string defaults() {
  return "noise_seed=7;omni=1;omni_model=OpenMV H7 Plus;omni_script=icaro_base;"
         "omni_cam_pose=0,0,0.15,0,0;omni_lens=1.2357,0,-0.05,0,0.06,2,0.3;"
         "omni_mirror_shape=iperbole;omni_mirror_params=0.03,1.0471976,0.02,0.025,0.06,0.015;"
         "omni_mirror_profile=;omni_mirror_pose=0,0,0.202,0;omni_mirror_surface=0.8,0.81,0.82,0.0026180;"
         "omni_mirror_finish=tornito;omni_mirror_ripple=0.0001,0;omni_mirror_dirt=0.1,0;"
         "omni_support=tubo;omni_support_geom=0,0,0.15,0.2132404,0.033,0.033,0.002,1.49;"
         "omni_support_color=0.985,0.99,0.99;omni_support_dirt=0.1;omni_env=0,0,0.2076202,192,1.6;"
         "omni_uart=3,128;omni_parallax=1";
}

static std::string replaced(std::string s, const std::string &key, const std::string &value) {
  const size_t a = s.find(key + "=");
  assert(a != std::string::npos);
  const size_t b = s.find(';', a);
  return s.substr(0, a) + key + "=" + value + (b == std::string::npos ? "" : s.substr(b));
}

static void testDefaults() {
  OmniConfig c;
  std::string err;
  assert(omniConfigFromParams(Params(defaults()), &c, &err));
  assert(c.enabled && c.model == "OpenMV H7 Plus" && c.script == "icaro_base");
  const Assembly &as = c.assembly;
  // Front of the robot at the top of the image, robot left on the image right.
  assert(near(as.camera.frame.ex.y, 1, 1e-12) && near(as.camera.frame.ey.x, -1, 1e-12));
  assert(near(as.camera.frame.ez.z, 1, 1e-12) && near(as.camera.frame.origin.z, 0.15, 1e-12));
  assert(near(as.camera.lens.hfov, 1.2357, 1e-9) && !as.camera.lens.fisheye && near(as.camera.lens.k1, -0.05, 1e-12));
  assert(as.mirror.profile.shape == Shape::Hyperbola && near(as.mirror.profile.top(), 0.01124, 1e-5));
  assert(near(as.mirror.frame.origin.z, 0.202, 1e-12) && as.mirror.finish == Finish::Turned);
  assert(near(as.mirror.reflectance[2], 0.82, 1e-12) && near(as.mirror.dirt, 0.1, 1e-12));
  assert(as.support.type == SupportType::Tube && near(as.support.rTop, 0.033, 1e-12));
  assert(near(as.support.index, 1.49, 1e-12) && near(as.support.transmit[0], 0.985, 1e-12));
  assert(near(c.envCenter.z, 0.2076202, 1e-9) && c.envResolution == 192 && near(c.envFov, 1.6, 1e-12));
  assert(c.uartPort == 3 && c.uartBuffer == 128 && c.parallax && as.seed == 7);
  // The env centre is inside the mirror body, between the tip and the top.
  const double z = c.envCenter.z - as.mirror.frame.origin.z;
  assert(z > 0 && z < as.mirror.profile.top());
}

static void testCameraPose() {
  OmniConfig c;
  std::string err;
  // Rotated by 90 degrees: the robot front is now on the image left... the image right
  // (ex) points to the robot back.
  assert(omniConfigFromParams(Params(replaced(defaults(), "omni_cam_pose", "0.01,0,0.16,0,1.5707963")), &c, &err));
  assert(near(c.assembly.camera.frame.ex.x, -1, 1e-6) && near(c.assembly.camera.frame.origin.x, 0.01, 1e-12));
  // Tilted forward: the optical axis leans to +x.
  assert(omniConfigFromParams(Params(replaced(defaults(), "omni_cam_pose", "0,0,0.15,0.1,0")), &c, &err));
  assert(c.assembly.camera.frame.ez.x > 0.09 && near(c.assembly.camera.frame.ex.y, 1, 1e-12));
}

static void testShapes() {
  OmniConfig c;
  std::string err;
  std::string s = replaced(defaults(), "omni_mirror_shape", "profilo");
  s = replaced(s, "omni_mirror_profile", "0.004,0.0005,0.012,0.0024,0.022,0.007,0.028,0.0105");
  assert(omniConfigFromParams(Params(s), &c, &err));
  const Profile &p = c.assembly.mirror.profile;
  assert(p.shape == Shape::Profile && near(p.radius, 0.028, 1e-12) && near(p.rMin(), 0.004, 1e-12));
  assert(near(p.height(0.012), 0.0024, 1e-9) && near(p.top(), 0.0105, 1e-9));
  assert(omniConfigFromParams(Params(replaced(defaults(), "omni_mirror_shape", "cono")), &c, &err));
  assert(near(c.assembly.mirror.profile.top(), 0.03 / std::tan(1.0471976), 1e-7));
  // Errors name the key.
  assert(!omniConfigFromParams(Params(replaced(defaults(), "omni_mirror_shape", "ellisse")), &c, &err));
  assert(err.find("omni_mirror_shape") != std::string::npos);
  assert(!omniConfigFromParams(Params(replaced(s, "omni_mirror_profile", "0.004,0.0005,0.012")), &c, &err));
  assert(!omniConfigFromParams(Params(replaced(defaults(), "omni_lens", "1,0,0")), &c, &err));
  assert(err.find("omni_lens") != std::string::npos);
  assert(!omniConfigFromParams(Params(replaced(defaults(), "omni_support", "vetro")), &c, &err));
  assert(!omniConfigFromParams(Params(replaced(defaults(), "omni_mirror_finish", "x")), &c, &err));
}

static void testDisabled() {
  OmniConfig c;
  std::string err;
  assert(omniConfigFromParams(Params("wheels=45,135"), &c, &err) && !c.enabled);
  assert(omniConfigFromParams(Params(replaced(defaults(), "omni", "0")), &c, &err) && !c.enabled);
}

// The default assembly sees the whole field: mirror centred, floor seen beyond 2.5 m.
static void testDefaultImage() {
  OmniConfig c;
  std::string err;
  assert(omniConfigFromParams(Params(defaults()), &c, &err));
  const Lut lut = buildLut(c.assembly, imageGeometry(640, 480, 6e-6, 160, 120));
  const Coverage cov = coverage(lut, {0.5, 1.0});
  assert(near(cov.centerX, 79.5, 1.5) && near(cov.centerY, 59.5, 1.5));
  assert(cov.maxFloor > 2.5 && cov.ringOuter > 45 && cov.ringOuter < 60);
}

int main() {
  testDefaults();
  testCameraPose();
  testShapes();
  testDisabled();
  testDefaultImage();
  std::printf("test_omni_setup: ok\n");
  return 0;
}
