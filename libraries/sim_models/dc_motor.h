// DC gear motor driven by PWM duty, average model (docs/SPEC.md §4.1).
// tau = tau_stall * (d * V_batt / V_nom) - (tau_stall / omega_0) * omega - friction,
// clipped to the driver limit. Values at the output shaft. Pure C++, no Webots.
#ifndef SIM_MODELS_DC_MOTOR_H
#define SIM_MODELS_DC_MOTOR_H

#include <cmath>

namespace simmodels {

struct DcMotorParams {
  double stallTorque = 0.196;    // N m at nominal voltage
  double noLoadSpeed = 76.4;     // rad/s at nominal voltage
  double nominalVoltage = 12.0;  // V
  double maxTorque = 0.4;        // N m, driver current limit (both directions)
  double frictionTorque = 0.0;   // N m, Coulomb friction of the gearbox
};

inline double clampUnit(double d) { return d > 1 ? 1 : (d < -1 ? -1 : d); }

// Torque on the wheel for duty d (-1..1, clamped), wheel speed omega (rad/s) and
// battery voltage. Friction only acts while the wheel turns: at rest the motor
// torque must first exceed it.
inline double dcMotorTorque(const DcMotorParams &p, double duty, double omega, double batteryVolts) {
  const double drive = p.stallTorque * clampUnit(duty) * batteryVolts / p.nominalVoltage;
  double tau = drive - p.stallTorque / p.noLoadSpeed * omega;
  if (std::fabs(omega) > 1e-3)
    tau -= std::copysign(p.frictionTorque, omega);
  else if (std::fabs(tau) <= p.frictionTorque)
    tau = 0;
  else
    tau -= std::copysign(p.frictionTorque, tau);
  if (tau > p.maxTorque) tau = p.maxTorque;
  if (tau < -p.maxTorque) tau = -p.maxTorque;
  return tau;
}

// Steady speed with no load: where the torque falls to zero.
inline double dcMotorFreeSpeed(const DcMotorParams &p, double duty, double batteryVolts) {
  const double drive = p.stallTorque * clampUnit(duty) * batteryVolts / p.nominalVoltage;
  const double net = std::fabs(drive) > p.frictionTorque ? drive - std::copysign(p.frictionTorque, drive) : 0;
  return net * p.noLoadSpeed / p.stallTorque;
}

}  // namespace simmodels

#endif
