// Battery seen by the motors and the firmware (docs/SPEC.md §4.2, "Elettrica"). Pure C++.
// Open-circuit voltage: linear discharge with time, plus a linear fall from the starting to
// the empty voltage as the charge is used. Terminal voltage: open circuit minus resistance
// times current. With resistance and capacity 0 only the discharge with time is left.
#ifndef SIM_MODELS_BATTERY_H
#define SIM_MODELS_BATTERY_H

namespace simmodels {

inline double batteryVoltage(double startVolts, double dropPerMinute, double seconds) {
  const double v = startVolts - dropPerMinute * seconds / 60.0;
  return v > 0 ? v : 0;
}

struct BatteryParams {
  double startVolts = 12.0;
  double dropPerMinute = 0;  // V per minute
  double resistance = 0;     // ohm: cells, wires, connectors and switch together
  double capacityAh = 0;     // Ah; 0 = never runs down
  double emptyVolts = 0;     // V when capacityAh is used up; 0 = as at the start
};

// Voltage with no load after `seconds` with `usedAh` already drawn.
inline double openCircuitVoltage(const BatteryParams &p, double seconds, double usedAh) {
  double v = batteryVoltage(p.startVolts, p.dropPerMinute, seconds);
  if (p.capacityAh > 0) {
    const double used = usedAh / p.capacityAh;
    if (used >= 1) return 0;  // flat
    if (p.emptyVolts > 0 && used > 0) v -= (p.startVolts - p.emptyVolts) * used;
  }
  return v > 0 ? v : 0;
}

// Terminal voltage under load: V = open - R * currentAt(V). currentAt must not be negative nor
// fall as V rises (motors under PWM), so there is one solution: found by bisection, stable
// for any resistance (using the current of the previous step would oscillate).
template <typename CurrentAt>
double loadedVoltage(double open, double resistance, CurrentAt currentAt) {
  if (resistance <= 0 || open <= 0) return open;
  double lo = 0, hi = open;
  for (int i = 0; i < 40; i++) {
    const double mid = 0.5 * (lo + hi);
    if (mid + resistance * currentAt(mid) > open)
      hi = mid;
    else
      lo = mid;
  }
  return 0.5 * (lo + hi);
}

}  // namespace simmodels

#endif
