// Goalkeeper (docs/ROADMAP.md fase 16): where to move, given the position on the field
// (field.h) and the ball seen by the IR ring. Used by sketches/esempio_portiere and by the
// goalkeeper of sketches/esempio_squadra. Plain C++ and <math.h>.
//
// - Guard: the robot stays on the front line of its own penalty area (partly inside, never
//   completely: 2026 rules) and slides along it to stand between the ball and the middle
//   of its goal. No ball distance is needed: the robot is on that line when the ball is
//   seen in the same direction as the robot is seen from the goal.
// - Clear: only a ball near and in front makes it come out, straight at the ball; back to
//   the line when the ball is farther, behind, or the robot has gone out far enough.
//
// Field frame as in field.h: own goal at -X, the robot faces +X (heading 0).
#ifndef ICARO_COMMON_GOALIE_H
#define ICARO_COMMON_GOALIE_H

#include <math.h>

#include "angles.h"
#include "field.h"
#include "omni.h"

namespace icaro {

struct GoalieParams {
  float guardX = -0.82f;       // m: centre on the front line of the own penalty area
  float guardHalfW = 0.20f;    // m: farthest the centre goes sideways (the goal is 0.60 m wide;
                               // farther, the back sonar meets a post and the position blurs)
  float goalX = -1.075f;       // m: mouth of the own goal
  float lateralGain = 3.0f;    // sideways speed per unit of sin(bearing error)
  float depthGain = 3.0f;      // speed per metre in front of or behind the line...
  float maxDepthSpeed = 0.5f;  // ...up to this: faster, the robot (time constant ~0.2 s) would
                               // overshoot the line and end up completely inside the area
  float holdGain = 6.0f;       // sideways speed per metre past the ends of the line
  float clearPulse = 470.0f;   // us: a ball this close (IR pulse) makes the goalkeeper come out...
  float releasePulse = 440.0f; // us: ...and below this it goes back
  float clearDeg = 75.0f;      // only a ball within this of straight ahead (field frame)
  float clearMaxX = -0.45f;    // m: never farther out than this
};

// Motion in the field frame, about 1 = full speed (the caller scales it to a duty).
struct GoalieMotion {
  float fx, fy;
  bool clearing;
};

class Goalie {
 public:
  GoalieParams p;

  // located: the position (field.h) is known. The depth goes by the deepest place the robot
  // may be at (ax.lo): with a blurred position it steps forward, never deeper into the area.
  // ballFieldDeg: direction of the ball in the field frame (heading + angle in the robot
  // frame); pulseUs: its IR pulse, longer when nearer.
  GoalieMotion step(bool located, const Axis &ax, const Axis &ay, bool ballSeen, float ballFieldDeg, float pulseUs) {
    const float x = ax.est, y = ay.est;
    const float ballDeg = wrap180(ballFieldDeg);
    if (!ballSeen)
      clearing_ = false;
    else if (clearing_)
      clearing_ = pulseUs >= p.releasePulse && fabsf(ballDeg) <= p.clearDeg + 25 && !(located && x > p.clearMaxX);
    else
      clearing_ = pulseUs >= p.clearPulse && fabsf(ballDeg) < p.clearDeg && !(located && x > p.clearMaxX);
    if (clearing_) return {cosf(ballDeg * kDegToRad), sinf(ballDeg * kDegToRad), true};

    GoalieMotion m = {0, 0, false};
    if (located) {
      m.fx = p.depthGain * (p.guardX - ax.lo);
      if (m.fx > p.maxDepthSpeed) m.fx = p.maxDepthSpeed;
      if (m.fx < -p.maxDepthSpeed) m.fx = -p.maxDepthSpeed;
    }
    if (ballSeen) {
      // Direction of the robot seen from the middle of the goal: the ball should be there too.
      const float fromGoalDeg = located ? atan2f(y, x - p.goalX) / kDegToRad : 0.0f;
      m.fy = p.lateralGain * sinf(wrap180(ballDeg - fromGoalDeg) * kDegToRad);
    } else if (located) {
      m.fy = -p.holdGain * y;  // no ball: back to the middle
    }
    if (located) {
      // The ends of the line: no farther, and back if past them.
      if (y > p.guardHalfW && m.fy > -p.holdGain * (y - p.guardHalfW)) m.fy = -p.holdGain * (y - p.guardHalfW);
      if (y < -p.guardHalfW && m.fy < p.holdGain * (-p.guardHalfW - y)) m.fy = p.holdGain * (-p.guardHalfW - y);
    }
    return m;
  }

  bool clearing() const { return clearing_; }

 private:
  bool clearing_ = false;
};

}  // namespace icaro

#endif
