// test_ball_roll: the IR ball (protos/IRBall.proto) against docs/SPEC.md §3 and
// ROADMAP fase 2:
// - mass, radius and inertia from SPEC §3;
// - it emits infra-red every step, strength 1/r^2, direction towards the ball;
// - rolling at 1 m/s and 0.5 m/s it stops at v^2 (1 + k) r / (2 rho g) (±10%), with rho
//   the rolling friction knob read from RCJWorldInfo;
// - thrown at a wall it touches it, bounces and stops back inside the field of play;
// - left on a wedge (long side, short side, corner) it rolls back into the field.
#include <webots/Receiver.hpp>

#include <cmath>
#include <cstring>
#include <string>

#include "sim_test/sim_test.h"

using simtest::check;
using simtest::fieldOf;
using simtest::info;
using webots::Node;
using webots::Supervisor;

namespace {

constexpr double kPi = 3.14159265358979323846;  // M_PI is missing with MinGW -std=c++17

// SPEC §2 and §3, written here on purpose: the test must catch a wrong PROTO.
constexpr double BALL_R = 0.0427 / 2;
constexpr double BALL_MASS = 0.05795;
constexpr double BALL_INERTIA = 8866e-9;
constexpr double HX = 2.43 / 2;      // inner face of the short walls
constexpr double HY = 1.82 / 2;      // inner face of the long walls
constexpr double PLAY_HX = 2.19 / 2;  // field of play, line included
constexpr double PLAY_HY = 1.58 / 2;

struct BallModel {
  double r = 0, m = 0, inertia = 0, k = 0;
};

Supervisor *sup;
Node *ball;

const double *pos() { return ball->getPosition(); }

double speed() { return simtest::norm3(ball->getVelocity()); }

// Puts the ball at (x, y, z) with velocity v (6 values: linear, angular).
void place(double x, double y, double z, const double v[6]) {
  const double t[3] = {x, y, z};
  const double r[4] = {0, 0, 1, 0};
  fieldOf(ball, "translation")->setSFVec3f(t);
  fieldOf(ball, "rotation")->setSFRotation(r);
  ball->resetPhysics();
  sup->step(simtest::stepMs(*sup));
  ball->setVelocity(v);
}

// Steps until the ball has been still for 0.3 s. False on timeout.
bool waitRest(double timeout, double *maxAbsY = nullptr) {
  const double end = sup->getTime() + timeout;
  double still = 0;
  const double dt = sup->getBasicTimeStep() / 1000;
  while (sup->getTime() < end) {
    if (sup->step(simtest::stepMs(*sup)) == -1) return false;
    if (maxAbsY) *maxAbsY = std::fmax(*maxAbsY, std::fabs(pos()[1]));
    still = speed() < 0.002 ? still + dt : 0;
    if (still >= 0.3) return true;
  }
  return false;
}

BallModel checkModel() {
  BallModel b;
  Node *physics = simtest::nodeIn(ball, "physics");
  Node *bo = simtest::nodeIn(ball, "boundingObject");
  if (bo && bo->getTypeName() == "Shape") bo = simtest::nodeIn(bo, "geometry");
  if (!check(physics && bo && bo->getTypeName() == "Sphere", "ball needs Physics and a Sphere bounding object"))
    return b;
  b.r = fieldOf(bo, "radius")->getSFFloat();
  b.m = fieldOf(physics, "mass")->getSFFloat();
  webots::Field *inertia = fieldOf(physics, "inertiaMatrix");
  if (check(inertia->getCount() == 2, "ball inertiaMatrix must be set")) {
    // getMFVec3f returns a buffer that the next call overwrites: copy it.
    double d[3], o[3];
    std::memcpy(d, inertia->getMFVec3f(0), sizeof d);
    std::memcpy(o, inertia->getMFVec3f(1), sizeof o);
    b.inertia = d[0];
    check(d[0] == d[1] && d[1] == d[2] && o[0] == 0 && o[1] == 0 && o[2] == 0,
          "ball inertia must be isotropic");
  }
  b.k = b.inertia / (b.m * b.r * b.r);
  check(std::fabs(b.r - BALL_R) < 1e-6, "ball radius %.5f m, SPEC %.5f m", b.r, BALL_R);
  check(std::fabs(b.m - BALL_MASS) < 1e-6, "ball mass %.5f kg, SPEC %.5f kg", b.m, BALL_MASS);
  check(std::fabs(b.inertia - BALL_INERTIA) < 1e-9, "ball inertia %.3g kg m^2, SPEC %.3g", b.inertia,
        BALL_INERTIA);
  check(std::fabs(b.k - 0.34) < 0.01, "ball k = I/(m r^2) = %.3f, SPEC 0.34", b.k);
  check(std::string(fieldOf(ball, "contactMaterial")->getSFString()) == "ball",
        "ball contactMaterial must be \"ball\"");
  return b;
}

// The supervisor carries an infra-red Receiver: the ball must reach it every step
// with strength 1/d^2 and the direction of the ball.
void checkEmitter(const BallModel &b) {
  webots::Receiver *rx = sup->getReceiver("ir receiver");
  rx->enable(simtest::stepMs(*sup));
  const double v0[6] = {0, 0, 0, 0, 0, 0};
  place(-0.6, -0.4, b.r, v0);
  simtest::stepFor(*sup, 0.1);
  while (rx->getQueueLength() > 0) rx->nextPacket();
  sup->step(simtest::stepMs(*sup));
  if (!check(rx->getQueueLength() == 1, "IR receiver got %d packets in one step, expected 1",
             rx->getQueueLength()))
    return;
  Node *self = sup->getSelf();
  const double *p = pos();
  const double *rxPos = self->getPosition();
  // Receiver translation inside the supervisor Robot (not rotated).
  const double *off = fieldOf(sup->getFromDevice(rx), "translation")->getSFVec3f();
  const double d[3] = {p[0] - rxPos[0] - off[0], p[1] - rxPos[1] - off[1], p[2] - rxPos[2] - off[2]};
  const double dist = simtest::norm3(d);
  const double want = 1 / (dist * dist);
  const double got = rx->getSignalStrength();
  check(std::fabs(got - want) <= 0.02 * want, "IR strength %.4f, expected 1/d^2 = %.4f (d = %.3f m)", got,
        want, dist);
  const double *dir = rx->getEmitterDirection();
  const double cosAngle = (dir[0] * d[0] + dir[1] * d[1] + dir[2] * d[2]) / dist;
  check(cosAngle > 0.9998, "IR direction off by %.2f deg", std::acos(std::fmin(1, cosAngle)) * 180 / kPi);
  rx->disable();
}

void checkRoll(const BallModel &b, double v, double rho, double g) {
  // Rolling without slipping along +X: omega_y = v / r.
  const double vel[6] = {v, 0, 0, 0, v / b.r, 0};
  const double x0 = -0.9, y0 = -0.2;
  place(x0, y0, b.r, vel);
  const bool rest = waitRest(20);
  check(rest, "ball rolling at %.2f m/s did not stop within 20 s", v);
  const double want = v * v * (1 + b.k) * b.r / (2 * rho * g);
  const double got = pos()[0] - x0;
  info("roll %.2f m/s: stopped after %.3f m, expected %.3f m (rho %.5f m)", v, got, want, rho);
  check(std::fabs(got - want) <= 0.1 * want, "ball at %.2f m/s stopped after %.3f m, expected %.3f m +-10%%",
        v, got, want);
  check(std::fabs(pos()[1] - y0) < 0.02, "ball at %.2f m/s drifted %.3f m sideways", v, pos()[1] - y0);
}

bool insidePlay(const double *p) { return std::fabs(p[0]) < PLAY_HX && std::fabs(p[1]) < PLAY_HY; }

void checkWallBounce(const BallModel &b) {
  // Rolling along +Y: omega_x = -v / r.
  const double v = 1.0;
  const double vel[6] = {0, v, 0, -v / b.r, 0, 0};
  place(0.3, 0.35, b.r, vel);
  double maxY = 0;
  const bool rest = waitRest(20, &maxY);
  const double *p = pos();
  info("wall bounce: reached |y| %.4f m, stopped at (%.3f, %.3f)", maxY, p[0], p[1]);
  check(rest, "ball thrown at the wall did not stop within 20 s");
  check(maxY >= HY - b.r - 0.005, "ball thrown at the wall reached |y| %.4f m, wall at %.4f m", maxY, HY - b.r);
  check(insidePlay(p), "ball thrown at the wall stopped at (%.3f, %.3f), outside the field of play", p[0], p[1]);
}

void checkWedge(const BallModel &b, const char *where, double x, double y) {
  const double v0[6] = {0, 0, 0, 0, 0, 0};
  place(x, y, 0.02 + b.r + 0.003, v0);
  const bool rest = waitRest(20);
  const double *p = pos();
  info("wedge %s: from (%.3f, %.3f) to (%.3f, %.3f)", where, x, y, p[0], p[1]);
  check(rest, "ball left on the %s wedge did not stop within 20 s", where);
  check(insidePlay(p), "ball left on the %s wedge stopped at (%.3f, %.3f), outside the field of play", where,
        p[0], p[1]);
}

}  // namespace

int main() {
  Supervisor supervisor;
  sup = &supervisor;
  ball = sup->getFromDef("BALL");
  if (!check(ball != nullptr, "no DEF BALL in the world")) return simtest::finish(*sup, "test_ball_roll");

  Node *carpet = simtest::contactProperties(*sup, "ball", "carpet");
  Node *wall = simtest::contactProperties(*sup, "ball", "wall");
  Node *goal = simtest::contactProperties(*sup, "ball", "goal");
  check(carpet && wall && goal, "WorldInfo needs ball-carpet, ball-wall and ball-goal contact properties");
  const BallModel b = checkModel();
  if (!carpet || b.r <= 0) return simtest::finish(*sup, "test_ball_roll");
  const double rho = fieldOf(carpet, "rollingFriction")->getSFVec3f()[0];
  const double g = fieldOf(simtest::worldInfo(*sup), "gravity")->getSFFloat();
  check(rho > 0, "ball-carpet rolling friction must be set");

  checkEmitter(b);
  checkRoll(b, 1.0, rho, g);
  checkRoll(b, 0.5, rho, g);
  checkWallBounce(b);
  checkWedge(b, "+Y long side", 0.0, HY - 0.04);
  checkWedge(b, "+X short side", HX - 0.045, -0.5);
  checkWedge(b, "-X +Y corner", -(HX - 0.045), HY - 0.05);
  return simtest::finish(*sup, "test_ball_roll");
}
