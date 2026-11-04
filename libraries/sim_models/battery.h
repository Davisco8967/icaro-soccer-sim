// Battery voltage seen by the motors and the firmware (docs/SPEC.md §4.2): linear
// discharge from the starting voltage, never below 0. Pure C++.
#ifndef SIM_MODELS_BATTERY_H
#define SIM_MODELS_BATTERY_H

namespace simmodels {

inline double batteryVoltage(double startVolts, double dropPerMinute, double seconds) {
  const double v = startVolts - dropPerMinute * seconds / 60.0;
  return v > 0 ? v : 0;
}

}  // namespace simmodels

#endif
