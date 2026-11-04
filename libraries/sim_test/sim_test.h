// Helpers for world tests (controllers/test_*): counted checks, PASS/FAIL line,
// PROTO field access and stepping. Header only; uses the Webots C++ API, so it is
// for test supervisors only, never for sketches or icaro_hal.
#ifndef SIM_TEST_H
#define SIM_TEST_H

#include <webots/Field.hpp>
#include <webots/Node.hpp>
#include <webots/Supervisor.hpp>

#include <cmath>
#include <cstdarg>
#include <cstdio>
#include <string>

namespace simtest {

inline int failures = 0;
inline int checks = 0;

// Counts a check; prints "FAIL <message>" if it does not hold. Returns ok.
inline bool check(bool ok, const char *fmt, ...) {
  checks++;
  if (ok) return true;
  failures++;
  std::va_list args;
  va_start(args, fmt);
  std::printf("FAIL ");
  std::vprintf(fmt, args);
  std::printf("\n");
  va_end(args);
  std::fflush(stdout);
  return false;
}

inline void info(const char *fmt, ...) {
  std::va_list args;
  va_start(args, fmt);
  std::printf("INFO ");
  std::vprintf(fmt, args);
  std::printf("\n");
  va_end(args);
  std::fflush(stdout);
}

// Prints "PASS <name>" or "FAIL <name>" and quits Webots with 0 or 1.
inline int finish(webots::Supervisor &sup, const char *name) {
  if (failures == 0)
    std::printf("PASS %s (%d checks, t=%.3f s)\n", name, checks, sup.getTime());
  else
    std::printf("FAIL %s: %d of %d checks failed\n", name, failures, checks);
  // stdout is a pipe that Webots reads while stepping: step a little before quitting so
  // that the result line reaches the output.
  std::fflush(stdout);
  for (int i = 0; i < 5; i++) sup.step(static_cast<int>(sup.getBasicTimeStep()));
  const int status = failures == 0 ? 0 : 1;
  sup.simulationQuit(status);
  sup.step(static_cast<int>(sup.getBasicTimeStep()));
  return status;
}

// Field of a node, also when the node is a PROTO instance or lives in a PROTO body
// (then only the base node fields are reachable).
inline webots::Field *fieldOf(webots::Node *node, const char *name) {
  if (!node) return nullptr;
  webots::Field *f = node->getField(name);
  // getBaseNodeField prints an error on nodes that are not PROTO instances.
  return f || !node->isProto() ? f : node->getBaseNodeField(name);
}

inline webots::Node *nodeIn(webots::Node *node, const char *name) {
  webots::Field *f = fieldOf(node, name);
  return f ? f->getSFNode() : nullptr;
}

inline int stepMs(webots::Supervisor &sup) { return static_cast<int>(sup.getBasicTimeStep()); }

// Steps for `seconds` of simulated time. False if Webots asked to stop.
inline bool stepFor(webots::Supervisor &sup, double seconds) {
  const double end = sup.getTime() + seconds - 1e-9;
  while (sup.getTime() < end)
    if (sup.step(stepMs(sup)) == -1) return false;
  return true;
}

// The WorldInfo node (first child of the scene tree), PROTO or not.
inline webots::Node *worldInfo(webots::Supervisor &sup) {
  webots::Field *children = sup.getRoot()->getField("children");
  for (int i = 0; i < children->getCount(); i++) {
    webots::Node *n = children->getMFNode(i);
    if (n->getBaseTypeName() == "WorldInfo") return n;
  }
  return nullptr;
}

// ContactProperties between two materials in WorldInfo, in either order.
inline webots::Node *contactProperties(webots::Supervisor &sup, const std::string &m1,
                                       const std::string &m2) {
  webots::Field *list = fieldOf(worldInfo(sup), "contactProperties");
  if (!list) return nullptr;
  for (int i = 0; i < list->getCount(); i++) {
    webots::Node *c = list->getMFNode(i);
    const std::string a = fieldOf(c, "material1")->getSFString();
    const std::string b = fieldOf(c, "material2")->getSFString();
    if ((a == m1 && b == m2) || (a == m2 && b == m1)) return c;
  }
  return nullptr;
}

// Moves a Solid (or PROTO instance) to (x, y, z) facing `yaw` (rad, about +Z) and
// stops it.
inline void place(webots::Node *node, double x, double y, double z, double yaw = 0) {
  const double t[3] = {x, y, z};
  const double r[4] = {0, 0, 1, yaw};
  fieldOf(node, "translation")->setSFVec3f(t);
  fieldOf(node, "rotation")->setSFRotation(r);
  node->resetPhysics();
}

// Heading of a node about +Z (rad).
inline double yawOf(webots::Node *node) {
  const double *m = node->getOrientation();
  return std::atan2(m[3], m[0]);
}

inline double norm2(double x, double y) { return std::sqrt(x * x + y * y); }
inline double norm3(const double *v) { return std::sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2]); }

}  // namespace simtest

#endif
