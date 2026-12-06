// Position on the field from the four ultrasonic sensors, and the limits that keep the
// robot inside the 2026 rules: never touch a wall, never be completely inside a penalty
// area (docs/SPEC.md §6). From sketches/esempio_attaccante (fase 5); esempio_portiere and
// esempio_squadra use it too (fase 16). Plain C++ and <math.h>.
//
// Field frame: metres from the centre, +X towards the opponent goal (heading 0 at the
// start), +Y to the left. Goals and other robots only make a sonar reading shorter, so each
// of the two opposite sensors bounds the position on its own side: the true value lies
// between their two estimates. The safety limits use that interval (its worst end for each
// wall and area), the rest of the strategy uses the guess. Straight in front of the goals
// the sonars along X see the backs of the goals: there the position comes from those.
#ifndef ICARO_COMMON_FIELD_H
#define ICARO_COMMON_FIELD_H

#include <math.h>

#include "omni.h"

namespace icaro {

// Rules 2026 and the default robot, m (rad for the aperture).
struct FieldGeometry {
  float halfLength = 1.215f;      // centre to the inside of the short walls
  float halfWidth = 0.91f;        // centre to the inside of the long walls
  float goalBack = 1.149f;        // centre to the inside of the back of a goal
  float goalHalfW = 0.30f;        // half the inside of a goal
  float goalEdge = 0.05f;         // the sonar sees the back of the goal this far inside its sides
  float areaFront = 0.825f;       // centre to the front of a penalty area (line included)
  float areaHalfW = 0.40f;
  float usOffset = 0.11f;         // robot centre to the ultrasonic sensors
  float usHalfAperture = 0.26f;   // half the sonar cone
  float usNoEcho = 2.8f;          // a longer reading is no echo (field diagonal ~3 m)
  float robotRadius = 0.11f;
  float wallMargin = 0.05f;       // kept between the robot and the walls
  float areaMargin = 0.05f;       // kept between the robot and its own area, when it keeps out
  float insideMargin = 0.10f;     // never closer than this to being completely inside an area: at
                                  // duty 0.5 (1.35 m/s) a robot runs ~7 cm past a limit (inertia)
  float braking = 0.2f;           // motion towards a limit fades out over this
  float pushBackGain = 10.0f;     // push back per metre past a limit
  float nearWall = 0.25f;         // centre to wall: the line sensors may act
};

// One coordinate: the best guess and the interval the true value is surely in.
struct Axis {
  float est, lo, hi;
};

inline float clampTo(float v, float lo, float hi) { return v < lo ? lo : (v > hi ? hi : v); }

// One coordinate from the two opposite sensors (cm, negative = no sensor). A sonar answers
// with the ray of its cone that meets the wall most squarely, so with the robot turned by
// `headingDeg` the echo comes from about (|heading| - half aperture) off the perpendicular.
// If the two disagree, the guess is the one nearer to `previous` (or, without it, to a wall).
inline bool axisFromPair(const FieldGeometry &g, float plusCm, float minusCm, float half, float headingDeg,
                         const float *previous, Axis *out) {
  if (plusCm < 0 || minusCm < 0) return false;
  const float h = fabsf(headingDeg) * kDegToRad;
  const float aside = h - g.usHalfAperture;
  const float echo = cosf(aside > 0 ? aside : 0.0f), body = g.usOffset * cosf(h);
  const float dp = plusCm / 100.0f, dm = minusCm / 100.0f;
  // No echo (maximum range) or farther than the field allows: not a wall.
  const bool okPlus = dp < g.usNoEcho, okMinus = dm < g.usNoEcho;
  const float fromPlus = half - dp * echo - body, fromMinus = -half + dm * echo + body;
  if (okPlus && okMinus) {
    if (fabsf(fromPlus - fromMinus) < 0.08f)
      out->est = (fromPlus + fromMinus) / 2;
    else if (previous)
      out->est = fabsf(fromPlus - *previous) < fabsf(fromMinus - *previous) ? fromPlus : fromMinus;
    else
      out->est = fabsf(fromPlus) > fabsf(fromMinus) ? fromPlus : fromMinus;
    out->lo = fromPlus < fromMinus ? fromPlus : fromMinus;
    out->hi = fromPlus > fromMinus ? fromPlus : fromMinus;
  } else if (okPlus || okMinus) {
    out->est = out->lo = out->hi = okPlus ? fromPlus : fromMinus;
  } else {
    return false;
  }
  out->est = clampTo(out->est, -half, half);
  out->lo = clampTo(out->lo, -half, half);
  out->hi = clampTo(out->hi, -half, half);
  return true;
}

// Close to a limit the part of the motion towards it fades out; past it the robot is pushed
// back. `limit` > 0: stay below it; *v > 0 is motion towards it.
inline void limitAxis(const FieldGeometry &g, float worst, float guess, float limit, bool push, float *v) {
  if (*v > 0) *v *= clampTo((limit - worst) / g.braking, 0.0f, 1.0f);
  if (push && guess > limit) *v += (limit - guess) * g.pushBackGain;
}

// Keeps the motion (field frame, fx fy) inside the safe limits: walls, and the middle of the
// penalty areas where the robot would be completely inside. The robot may be anywhere in its
// position interval: the fading uses the end of the interval nearest to the limit, the push
// back only the guess (a reading shortened by a robot alongside must not push the robot into
// the opposite wall). keepOutOfOwnArea: the robot keeps out of its own area altogether (two
// team mates partly inside = multiple defense), else it may go partly in.
inline void limitMotion(const FieldGeometry &g, const Axis &ax, const Axis &ay, bool keepOutOfOwnArea, float *fx,
                        float *fy) {
  const float safeX = g.halfLength - g.robotRadius - g.wallMargin, safeY = g.halfWidth - g.robotRadius - g.wallMargin;
  for (int s = -1; s <= 1; s += 2) {
    // Penalty area at this end (s = -1: our own). Never completely inside: the centre stays
    // short of front + radius, or beside the area.
    const bool strict = s < 0 && keepOutOfOwnArea;
    const float stop =
        strict ? g.areaFront - g.robotRadius - g.areaMargin : g.areaFront + g.robotRadius - g.insideMargin;
    const float side =
        strict ? g.areaHalfW + g.robotRadius + g.areaMargin : g.areaHalfW - g.robotRadius + g.insideMargin;
    // Mirror so that the limit is on the + side.
    const float worstX = s > 0 ? ax.hi : -ax.lo, worstY = s > 0 ? ay.hi : -ay.lo, guessX = s * ax.est;
    float vx = s * *fx, vy = s * *fy;
    limitAxis(g, worstX, guessX, safeX, true, &vx);
    limitAxis(g, worstY, s * ay.est, safeY, true, &vy);
    if (ay.lo < side && ay.hi > -side) limitAxis(g, worstX, guessX, stop, fabsf(ay.est) < side, &vx);
    *fx = s * vx;
    *fy = s * vy;
    // Beside the area, deeper than its stop: do not slide in sideways (worst end of y: the
    // one nearest the middle). What is held back goes away from the area instead: out of the
    // doubt first, then sideways. Else a robot whose interval reaches past the stop while its
    // guess does not (a sonar that sees a goal post) would stand still: no push back.
    if (worstX > stop) {
      const bool deep = guessX > stop;
      const float toMiddle = ay.est > 0 ? -1.0f : 1.0f;  // sign of the motion towards y = 0
      float v = toMiddle * *fy;
      const float wanted = v;
      limitAxis(g, toMiddle > 0 ? ay.hi : -ay.lo, toMiddle * ay.est, -side, deep, &v);
      *fy = toMiddle * v;
      if (wanted > 0 && v < wanted) *fx -= s * (wanted - (v > 0 ? v : 0.0f));
    }
  }
}

// Where the line sensors can only be on the boundary line (not on an area line).
inline bool nearWall(const FieldGeometry &g, float x, float y) {
  return (g.halfLength - fabsf(x) < g.nearWall && fabsf(y) > g.areaHalfW) || g.halfWidth - fabsf(y) < g.nearWall;
}

// The position from the four ultrasonics, with the last guess as a hint: the robot moves
// less than 1 cm per step, so when the two sensors of a pair disagree the new guess is the
// one nearer to the last.
class FieldPosition {
 public:
  FieldGeometry geometry;
  float maxHeadingDeg = 38;      // turned more than this, the echoes miss the walls
  unsigned long freshMs = 200;   // the last guess is still a good hint for this long

  // Where the robot surely is now (e.g. put there by the referee for a kick-off).
  void hint(float x, float y, unsigned long nowMs) {
    lastX_ = x;
    lastY_ = y;
    lastAt_ = nowMs;
  }

  // Readings in cm (negative = no such sensor); false if the position is unknown.
  bool update(float frontCm, float backCm, float leftCm, float rightCm, float headingDeg, unsigned long nowMs, Axis *x,
              Axis *y) {
    if (fabsf(headingDeg) > maxHeadingDeg) return false;
    const bool fresh = nowMs - lastAt_ < freshMs;
    if (!axisFromPair(geometry, leftCm, rightCm, geometry.halfWidth, headingDeg, fresh ? &lastY_ : nullptr, y))
      return false;
    // Surely in front of the goals and turned less than half the cone: the ray square to the
    // short walls is in the cone and meets the back of a goal at both ends (the sensors are off
    // the centre by usOffset * sin(heading) sideways, within goalEdge).
    const float inside = geometry.goalHalfW - geometry.goalEdge;
    const bool facingGoals =
        fabsf(headingDeg) * kDegToRad <= geometry.usHalfAperture && y->lo > -inside && y->hi < inside;
    if (!axisFromPair(geometry, frontCm, backCm, facingGoals ? geometry.goalBack : geometry.halfLength, headingDeg,
                      fresh ? &lastX_ : nullptr, x))
      return false;
    hint(x->est, y->est, nowMs);
    return true;
  }

 private:
  float lastX_ = 0, lastY_ = 0;
  unsigned long lastAt_ = 0;
};

}  // namespace icaro

#endif
