// test_goalie: the example goalkeepers (docs/ROADMAP.md fase 16) in front of the yellow goal
// (-X), three shots: sketches/esempio_portiere, then sketches/esempio_squadra as robot 2 of its
// team (robotNumber 2 in the world: the goalkeeper role).
// First the shots at the empty goal (the robot idle in a far corner): each must score, so that
// a shot kept out later is a save. Then each goalkeeper plays 30 s from where the referee puts
// robot 2 for a kick-off: the ball is put at the start of a shot (farther than the goalkeeper
// comes out for), 3 s later put there again and rolled at the goal; the shot scores if it
// reaches the back of the goal within 3 s (at the empty goal it takes less than 2 s), then play
// goes on for 7 s (on the empty field a cleared ball comes back from the far wall: no shot of
// the test). Accepted: at least 2 saves out of 3, and no foul in the 30 s (2026 rules: never
// touch a wall, never completely inside a penalty area).
// GOALIE_TRACE=1 prints robot and ball every 0.25 s. To try other shots:
// GOALIE_SHOTS="bx,by,tx,ty,speed;..." (start, aim in the goal mouth, m/s), at least 2 saves
// out of every 3.
#include <cmath>
#include <cstdio>
#include <cstdlib>

#include "sim_test/sim_test.h"
#include "sim_test/striker_trial.h"

namespace {

struct Shot {
  double bx, by;  // start of the ball
  double tx, ty;  // aim: a point of the goal mouth
  double speed;   // m/s, rolling
};

constexpr int kMaxShots = 64;
constexpr double kSettle = 3.0;  // s with the ball still at the start
constexpr double kScore = 3.0;   // s for the shot to score
constexpr double kPlay = 7.0;    // s from the shot to the next one

// A shot at the middle, a cross shot to the far post, a hard one to the near post.
int shotList(Shot *shots) {
  const Shot standard[] = {
      {-0.25, 0.00, -1.075, 0.00, 1.0}, {-0.35, 0.40, -1.075, -0.20, 1.5}, {-0.30, -0.30, -1.075, -0.22, 2.0}};
  const char *e = std::getenv("GOALIE_SHOTS");
  if (!e) {
    for (int i = 0; i < 3; i++) shots[i] = standard[i];
    return 3;
  }
  int n = 0, used = 0;
  Shot s;
  while (n < kMaxShots && std::sscanf(e, " %lf,%lf,%lf,%lf,%lf;%n", &s.bx, &s.by, &s.tx, &s.ty, &s.speed, &used) == 5) {
    shots[n++] = s;
    e += used;
  }
  return n;
}

// Rolls the ball at the goal, without slipping (spin about the horizontal axis normal to the
// motion): the carpet friction then does not slow it down at the start.
void shoot(webots::Node *ball, const Shot &s) {
  const double dx = s.tx - s.bx, dy = s.ty - s.by, n = std::hypot(dx, dy);
  const double vx = s.speed * dx / n, vy = s.speed * dy / n, r = simtest::kBallRadius;
  const double v[6] = {vx, vy, 0, -vy / r, vx / r, 0};
  ball->setVelocity(v);
}

// Plays `seconds` and checks the robot's fouls (if `R` > 0); true if the ball scores in the
// yellow goal (and then stops there if `stopAtGoal`).
bool watch(webots::Supervisor &sup, webots::Node *robot, webots::Node *ball, double R, double seconds, int *fouls,
           bool stopAtGoal = true) {
  bool goal = false;
  const double t0 = sup.getTime();
  while (sup.getTime() - t0 < seconds - 1e-9) {
    if (sup.step(simtest::stepMs(sup)) == -1) return goal;
    const double *p = robot->getPosition();
    const double *b = ball->getPosition();
    if (R > 0) {
      if (const char *why = simtest::foul(robot, R)) {
        if (*fouls == 0)
          simtest::check(false, "goalkeeper %s at (%.3f, %.3f), t=%.2f s", why, p[0], p[1], sup.getTime());
        ++*fouls;
      }
    }
    if (std::getenv("GOALIE_TRACE") && std::fmod(sup.getTime() + 1e-6, 0.25) < simtest::stepMs(sup) / 1000.0)
      simtest::info("  t=%6.2f robot (%.3f, %.3f, %4.0f deg) ball (%.3f, %.3f)", sup.getTime(), p[0], p[1],
                    simtest::yawOf(robot) * 57.3, b[0], b[1]);
    if (simtest::inGoal(ball, -1)) {
      goal = true;
      if (stopAtGoal) break;
    }
  }
  return goal;
}

// One goalkeeper sketch against the shots, 10 s per shot.
void goalieTrial(webots::Supervisor &sup, webots::Node *robot, webots::Node *ball, const char *sketch,
                 const Shot *shots, int n) {
  const double R = simtest::fieldOf(robot, "bodyRadius")->getSFFloat();
  simtest::info("goalkeeper %s", sketch);
  // The new controller starts at the next step, where the referee puts robot 2 for a kick-off.
  simtest::fieldOf(robot, "controller")->setSFString(sketch);
  simtest::place(robot, -0.75, 0, 0, 0);
  const double start = sup.getTime();
  int saves = 0, fouls = 0;
  for (int i = 0; i < n; i++) {
    const Shot &s = shots[i];
    simtest::place(ball, s.bx, s.by, simtest::kBallRadius);
    watch(sup, robot, ball, R, kSettle - simtest::stepMs(sup) / 1000.0, &fouls);
    simtest::place(ball, s.bx, s.by, simtest::kBallRadius);  // the goalkeeper may have moved it
    watch(sup, robot, ball, R, simtest::stepMs(sup) / 1000.0, &fouls);
    shoot(ball, s);
    const double t0 = sup.getTime();
    const bool goal = watch(sup, robot, ball, R, kScore, &fouls);
    const double *p = robot->getPosition();
    simtest::info("shot %d from (%.2f, %.2f) at %.1f m/s: %s, goalkeeper at (%.2f, %.2f)", i + 1, s.bx, s.by, s.speed,
                  goal ? "goal" : "saved", p[0], p[1]);
    saves += !goal;
    watch(sup, robot, ball, R, kPlay - (sup.getTime() - t0), &fouls, false);  // play goes on
  }
  simtest::info("%s: %d saves out of %d, %d steps with a foul in %.1f s", sketch, saves, n, fouls,
                sup.getTime() - start);
  simtest::check(3 * saves >= 2 * n, "%s: only %d saves out of %d", sketch, saves, n);
  simtest::check(fouls == 0, "%s: %d steps with a foul", sketch, fouls);
}

}  // namespace

int main() {
  webots::Supervisor sup;
  webots::Node *robot = sup.getFromDef("GOALIE");
  webots::Node *ball = sup.getFromDef("BALL");
  webots::Field *controller = simtest::fieldOf(robot, "controller");
  if (!simtest::check(robot && ball && controller, "world needs GOALIE and BALL"))
    return simtest::finish(sup, "test_goalie");
  Shot shots[kMaxShots];
  const int n = shotList(shots);
  if (!simtest::check(n > 0, "GOALIE_SHOTS has no shot \"bx,by,tx,ty,speed;\""))
    return simtest::finish(sup, "test_goalie");

  // The empty goal: the world starts with an empty program on the robot, parked far away.
  simtest::check(controller->getSFString() == "teensy_vuoto", "the goalkeeper starts idle (teensy_vuoto)");
  simtest::check(simtest::fieldOf(robot, "robotNumber")->getSFInt32() == 2, "the goalkeeper is robot 2");
  simtest::place(robot, 0.85, 0.6, 0, 0);
  int none = 0;
  for (int i = 0; i < n; i++) {
    const Shot &s = shots[i];
    simtest::place(ball, s.bx, s.by, simtest::kBallRadius);
    simtest::stepFor(sup, 0.2);
    shoot(ball, s);
    const double t0 = sup.getTime();
    const bool goal = watch(sup, robot, ball, 0, kScore, &none);
    simtest::info("shot %d at the empty goal: %s after %.1f s", i + 1, goal ? "goal" : "no goal", sup.getTime() - t0);
    simtest::check(goal, "shot %d from (%.2f, %.2f) misses the empty goal", i + 1, s.bx, s.by);
  }

  for (const char *sketch : {"esempio_portiere", "esempio_squadra"}) goalieTrial(sup, robot, ball, sketch, shots, n);
  return simtest::finish(sup, "test_goalie");
}
