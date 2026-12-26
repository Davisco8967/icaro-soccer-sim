// icaro_hal for Webots (docs/SPEC.md §5): the only file of the robot code that
// talks to Webots. Robot parameters come from Robot.customData, written by
// protos/IcaroRobot.proto from its fields (no number is copied here).
//
// Motors: torque control with the DC motor model of SPEC §4.1, evaluated every
// step from the duty and the wheel speed measured by the PositionSensor.
// Sensors are read after every step; noise comes from one seeded generator
// (noiseSeed), so a run is repeatable (SPEC §7). IR ring: libraries/sim_models/ir_ring.h
// on the direction and strength (1/r^2) of the infra-red Receiver at the centre.
#include "icaro_hal/icaro_hal.h"

#include <webots/Accelerometer.hpp>
#include <webots/Camera.hpp>
#include <webots/DistanceSensor.hpp>
#include <webots/Emitter.hpp>
#include <webots/Gyro.hpp>
#include <webots/InertialUnit.hpp>
#include <webots/LED.hpp>
#include <webots/Motor.hpp>
#include <webots/PositionSensor.hpp>
#include <webots/Receiver.hpp>
#include <webots/Robot.hpp>
#include <webots/Supervisor.hpp>

#include <algorithm>
#include <atomic>
#include <cctype>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <map>
#include <string>
#include <thread>
#include <vector>

#include "icaro_hal/hal_sim.h"
#include "icaro_hal/hal_webots.h"
#include "icaro_hal/omni_camera.h"
#include "sim_models/battery.h"
#include "sim_models/csv.h"
#include "sim_models/dc_motor.h"
#include "sim_models/imu.h"
#include "sim_models/ir_ring.h"
#include "sim_models/live_json.h"
#include "sim_models/motor_gains.h"
#include "sim_models/noise.h"
#include "sim_models/params.h"
#include "sim_models/referee_signal.h"

namespace {

constexpr double kTwoPi = 6.283185307179586;

struct Wheel {
  webots::Motor *motor = nullptr;
  webots::PositionSensor *encoder = nullptr;
  double angleDeg = 0;
  double duty = 0;
  double position = 0;
  double lastPosition = NAN;
  double speed = 0;
  double torque = 0;
  double current = 0;  // A in the windings
};

webots::Robot *robot = nullptr;
simmodels::Params params;
simmodels::DcMotorParams motor;
std::vector<simmodels::DcMotorParams> wheelMotors;  // `motor` with the gain of each wheel
std::vector<Wheel> wheels;
int stepMs = 4;
double bootTime = 0;  // simulation time of halBegin(): halMicros() counts from there
simmodels::BatteryParams battery;
double electronicsCurrent = 0;  // A
double batteryCurrent = 0, batterySag = 0, batteryUsedAh = 0;  // of the last step (sag: V)
double encoderCountsPerTurn = 0;
simmodels::Rng rng;

// Sensors and their last values.
webots::Receiver *irReceiver = nullptr;
simmodels::IrRingParams irParams;
std::vector<uint16_t> irValues;
std::vector<webots::DistanceSensor *> lineSensors;
std::vector<double> lineAngles;
double lineRadiusM = 0;
std::vector<uint16_t> lineValues;
webots::InertialUnit *imu = nullptr;
webots::Gyro *gyro = nullptr;
simmodels::ImuParams imuParams;
bool headingReferenceSet = false;
double yawReference = 0, headingTimeReference = 0, imuStartTime = 0;
double headingValue = 0, gyroValue = 0;
// For the I2C IMU of the virtual Teensy (halSimImu): attitude with the yaw error, rates, forces.
webots::Accelerometer *accelerometer = nullptr;
double imuRot[9] = {1, 0, 0, 0, 1, 0, 0, 0, 1}, imuRates[3] = {0, 0, 0}, imuAccel[3] = {0, 0, 9.80665};
std::vector<webots::DistanceSensor *> ultrasonics;
std::vector<double> ultrasonicAngles;
std::vector<double> ultrasonicValues;
webots::DistanceSensor *mouth = nullptr;
double mouthThreshold = 0.01;
bool mouthValue = false;

// Kicker: force pulse, then return spring; recharge time before the next kick.
webots::Motor *kicker = nullptr;
double kickerForce = 0, kickerReturn = 0, kickerPulse = 0.02, kickerRecharge = 2;
double kickStart = -1e9, kickPower = 0;
// Dribbler: DC motor model on the roller.
Wheel dribbler;
simmodels::DcMotorParams dribblerMotor;

// LEDs "led 0", "led 1"... and their last state (sent to Webots only when it changes).
std::vector<webots::LED *> leds;
std::vector<int> ledStates;

// Optional camera and telemetry (CSV of every reading and command, ROADMAP fase 8).
webots::Camera *camera = nullptr;
simmodels::CsvWriter telemetryLog;
double buzzerHz = 0;  // virtual Teensy: tone() on the buzzer pin (hal_sim.h)
std::string wiringText, i2cText, dataDir;
// Live state for the app's test field (docs/ROADMAP.md fase 19): the environment variable
// ICARO_LIVE names a JSON file, rewritten at most every kLivePeriod of real time.
constexpr std::chrono::milliseconds kLivePeriod(250);
std::string livePath;
std::chrono::steady_clock::time_point nextLive;
std::string (*livePins)() = nullptr;  // the virtual Teensy's pins (halSimLivePins)
std::string (*livePanel)() = nullptr;  // its controls, displays, strips (halSimLivePanel)
// The controls moved from the app (halSimControl): ICARO_CONTROLS names their file, read at
// most every kControlsPeriod of real time.
constexpr std::chrono::milliseconds kControlsPeriod(50);
std::string controlsPath;
std::chrono::steady_clock::time_point nextControls;
std::map<std::string, double> controls;  // "switch 0" -> value

// Referee start/stop and team radio.
webots::Receiver *refereeReceiver = nullptr;
bool playing = true;  // no referee: play
std::string robotName;  // Webots name field: the referee stops a robot out of play by name
int teamNumber = 1;   // robotNumber(): field robotNumber of IcaroRobot
webots::Emitter *teamEmitter = nullptr;
webots::Receiver *teamReceiver = nullptr;

void fatal(const char *message) {
  std::fprintf(stderr, "icaro_hal: %s\n", message);
  std::exit(1);
}

// A sketch that never comes back to the HAL ("while (true) {}") would stop the whole match: Webots
// waits for every controller at every step. After kStuckSeconds of real time in the sketch alone
// (steps, a paused Webots and the camera script do not count) the program is ended, as a
// board that hangs, and the others play on. ICARO_WATCHDOG=0 turns it off (debugger).
constexpr int kStuckSeconds = 10;
std::atomic<unsigned> stepsDone{0};
std::atomic<bool> inSketch{false};

void startWatchdog() {
  const char *off = std::getenv("ICARO_WATCHDOG");
  if (off && std::strcmp(off, "0") == 0) return;
  std::thread([] {
    unsigned last = 0;
    int stuck = 0;  // counted in ticks, not with a clock: a computer that slept is not a stuck sketch
    while (true) {
      std::this_thread::sleep_for(std::chrono::seconds(1));
      const unsigned now = stepsDone;
      stuck = inSketch && now == last ? stuck + 1 : 0;
      last = now;
      if (stuck < kStuckSeconds) continue;
      std::fprintf(stderr,
                   "icaro_hal: %s: lo sketch e' bloccato da %d s (un ciclo senza fine che non legge ne' aspetta niente?): "
                   "programma fermato\n",
                   robotName.c_str(), kStuckSeconds);
      std::fflush(stderr);
      std::_Exit(3);
    }
  }).detach();
}

void ensureBegun() {
  if (!robot) fatal("call halBegin() first");
}

void applyMotors() {
  // What everything on board takes from the battery at `volts`; braking gives back at most
  // what the rest is using (the driver cannot charge the battery).
  const auto currentAt = [](double volts) {
    double total = electronicsCurrent;
    for (size_t i = 0; i < wheels.size(); i++)
      total += simmodels::dcMotorBatteryCurrent(wheelMotors[i], wheels[i].duty, wheels[i].speed, volts);
    total += simmodels::dcMotorBatteryCurrent(dribblerMotor, dribbler.duty, dribbler.speed, volts);
    return total > 0 ? total : 0;
  };
  const double open = simmodels::openCircuitVoltage(battery, robot->getTime(), batteryUsedAh);
  batterySag = open - simmodels::loadedVoltage(open, battery.resistance, currentAt);
  const double volts = batteryVolts();
  batteryCurrent = open > 0 ? currentAt(volts) : 0;
  batteryUsedAh += batteryCurrent * stepMs / 3.6e6;
  for (size_t i = 0; i < wheels.size(); i++) {
    Wheel &w = wheels[i];
    w.torque = simmodels::dcMotorTorque(wheelMotors[i], w.duty, w.speed, volts);
    w.current = simmodels::dcMotorCurrent(wheelMotors[i], w.duty, w.speed, volts);
    w.motor->setTorque(w.torque);
  }
  dribbler.torque = simmodels::dcMotorTorque(dribblerMotor, dribbler.duty, dribbler.speed, volts);
  dribbler.motor->setTorque(dribbler.torque);
  const bool pushing = robot->getTime() - kickStart < kickerPulse - 1e-9;
  kicker->setForce(pushing ? kickPower * kickerForce : -kickerReturn);
}

void readEncoder(Wheel &w) {
  const double dt = stepMs / 1000.0;
  w.position = w.encoder->getValue();
  w.speed = std::isnan(w.lastPosition) ? 0 : (w.position - w.lastPosition) / dt;
  w.lastPosition = w.position;
}

void readEncoders() {
  for (Wheel &w : wheels) readEncoder(w);
  readEncoder(dribbler);
}

void readIr() {
  bool visible = false;
  double ball[3] = {0, 0, 0};
  while (irReceiver->getQueueLength() > 0) {
    const double strength = irReceiver->getSignalStrength();
    const double *dir = irReceiver->getEmitterDirection();
    if (strength > 0) {
      const double d = 1 / std::sqrt(strength);
      for (int k = 0; k < 3; k++) ball[k] = dir[k] * d;
      visible = true;
    }
    irReceiver->nextPacket();
  }
  irValues = simmodels::irPulses(irParams, visible, ball, &rng);
}

// Attitude for halSimImu: the InertialUnit quaternion (x, y, z, w) as a matrix, turned about
// the world's z by the yaw error of headingDeg() counted from the first step (resetHeading()
// moves the reference of headingDeg(), not the error).
void readImuMotion(double noiseDeg) {
  const double *q = imu->getQuaternion();
  const double x = q[0], y = q[1], z = q[2], w = q[3];
  const double r[9] = {1 - 2 * (y * y + z * z), 2 * (x * y - w * z),     2 * (x * z + w * y),
                       2 * (x * y + w * z),     1 - 2 * (x * x + z * z), 2 * (y * z - w * x),
                       2 * (x * z - w * y),     2 * (y * z + w * x),     1 - 2 * (x * x + y * y)};
  const double err = (imuParams.driftDegPerMin * (robot->getTime() - imuStartTime) / 60.0 + noiseDeg) /
                     simmodels::kRadToDeg;
  const double c = std::cos(err), s = std::sin(err);
  for (int j = 0; j < 3; j++) {
    imuRot[j] = c * r[j] - s * r[3 + j];
    imuRot[3 + j] = s * r[j] + c * r[3 + j];
    imuRot[6 + j] = r[6 + j];
  }
  const double *g = gyro->getValues();
  imuRates[0] = g[0];
  imuRates[1] = g[1];
  imuRates[2] = gyroValue / simmodels::kRadToDeg;
  if (accelerometer) {
    const double *a = accelerometer->getValues();
    for (int k = 0; k < 3; k++) imuAccel[k] = a[k];
  }
}

void readSensors() {
  readEncoders();
  readIr();
  for (size_t i = 0; i < lineSensors.size(); i++) {
    const double v = lineSensors[i]->getValue();
    lineValues[i] = static_cast<uint16_t>(std::lround(v < 0 ? 0 : (v > 1023 ? 1023 : v)));
  }
  const double yaw = imu->getRollPitchYaw()[2];
  if (!headingReferenceSet) {
    yawReference = yaw;
    headingTimeReference = imuStartTime = robot->getTime();
    headingReferenceSet = true;
  }
  const double noise = simmodels::imuNoiseDeg(imuParams, &rng);
  headingValue = simmodels::imuHeading(imuParams, yaw, yawReference, robot->getTime() - headingTimeReference, noise);
  gyroValue = simmodels::gyroZDps(imuParams, gyro->getValues()[2], &rng);
  readImuMotion(noise);
  for (size_t i = 0; i < ultrasonics.size(); i++) ultrasonicValues[i] = ultrasonics[i]->getValue();
  mouthValue = mouth->getValue() < mouthThreshold;
  while (refereeReceiver->getQueueLength() > 0) {
    const char *data = static_cast<const char *>(refereeReceiver->getData());
    const std::string cmd(data, strnlen(data, refereeReceiver->getDataSize()));
    playing = simmodels::refereePlaying(cmd, robotName, playing);
    refereeReceiver->nextPacket();
  }
}

// Optional device by name, without the warning of Robot::getDevice when missing.
webots::Device *findDevice(const std::string &name) {
  for (int i = 0; i < robot->getNumberOfDevices(); i++)
    if (robot->getDeviceByIndex(i)->getName() == name) return robot->getDeviceByIndex(i);
  return nullptr;
}

std::string fileSafe(std::string s) {
  for (char &c : s)
    if (!std::isalnum(static_cast<unsigned char>(c)) && c != '-' && c != '_') c = '_';
  return s;
}

void openTelemetry() {
  std::vector<std::string> cols = {"t", "playing", "battery", "heading", "gyro", "mouth", "kicker_ready"};
  for (size_t i = 0; i < wheels.size(); i++)
    for (const char *what : {"duty", "speed", "torque", "encoder"})
      cols.push_back("motor" + std::to_string(i) + "_" + what);
  cols.push_back("dribbler_duty");
  cols.push_back("dribbler_speed");
  cols.push_back("buzzer");
  for (size_t i = 0; i < irValues.size(); i++) cols.push_back("ir" + std::to_string(i));
  for (size_t i = 0; i < lineValues.size(); i++) cols.push_back("line" + std::to_string(i));
  for (size_t i = 0; i < ultrasonicValues.size(); i++) cols.push_back("us" + std::to_string(i));
  if (icarohal::omniPresent())
    for (const char *c : {"omni_fps", "omni_latency_ms", "uart_rx", "uart_dropped"}) cols.push_back(c);
  for (size_t i = 0; i < wheels.size(); i++) cols.push_back("motor" + std::to_string(i) + "_current");
  cols.push_back("battery_current");
  cols.push_back("battery_used_mah");
  // Controllers run in controllers/<name>/: the log goes to logs/ at the top of the project.
  const std::string dir = "../../logs";
  std::error_code ec;
  std::filesystem::create_directories(dir, ec);
  const std::string path = dir + "/telemetry_" + fileSafe(robot->getName()) + ".csv";
  // Time > 0 at start: the referee restarted this controller (half time), keep the first half.
  if (!telemetryLog.open(path, cols, robot->getTime() > 0))
    std::fprintf(stderr, "icaro_hal: cannot write %s\n", path.c_str());
}

void writeTelemetry() {
  std::vector<double> v = {robot->getTime(), playing ? 1.0 : 0.0, batteryVolts(), headingValue, gyroValue,
                           mouthValue ? 1.0 : 0.0, kickerReady() ? 1.0 : 0.0};
  for (size_t i = 0; i < wheels.size(); i++) {
    v.push_back(wheels[i].duty);
    v.push_back(wheels[i].speed);
    v.push_back(wheels[i].torque);
    v.push_back(encoderCount(static_cast<int>(i)));
  }
  v.push_back(dribbler.duty);
  v.push_back(dribbler.speed);
  v.push_back(buzzerHz);
  for (uint16_t x : irValues) v.push_back(x);
  for (uint16_t x : lineValues) v.push_back(x);
  for (double x : ultrasonicValues) v.push_back(x);
  if (icarohal::omniPresent()) {
    const icarohal::OmniStats s = icarohal::omniStats();
    v.push_back(s.fps);
    v.push_back(s.latencyMs);
    v.push_back(static_cast<double>(s.uartRx));
    v.push_back(static_cast<double>(s.uartDropped));
  }
  for (const Wheel &w : wheels) v.push_back(w.current);
  v.push_back(batteryCurrent);
  v.push_back(1000 * batteryUsedAh);
  telemetryLog.row(v);
}

void writeLive() {
  const auto now = std::chrono::steady_clock::now();
  if (now < nextLive) return;
  nextLive = now + kLivePeriod;
  std::string motors = "[";
  for (size_t i = 0; i < wheels.size(); i++) {
    simmodels::JsonObject m;
    m.number("duty", wheels[i].duty, 3).number("speed", wheels[i].speed, 4);
    m.number("encoder", encoderCount(static_cast<int>(i)), 10).number("current", wheels[i].current, 3);
    motors += (i ? "," : "") + m.str();
  }
  simmodels::JsonObject dribblerJson;
  dribblerJson.number("duty", dribbler.duty, 3).number("speed", dribbler.speed, 4);
  const std::vector<double> ledsOn(ledStates.begin(), ledStates.end());
  simmodels::JsonObject o;
  o.string("robot", robot->getName()).number("t", robot->getTime(), 8).boolean("playing", playing);
  o.number("battery", batteryVolts(), 4).number("heading", headingValue, 4).number("gyro", gyroValue, 4);
  o.number("battery_current", batteryCurrent, 4).number("battery_used_mah", 1000 * batteryUsedAh, 4);
  o.boolean("mouth", mouthValue).boolean("kicker_ready", kickerReady());
  o.raw("motors", motors + "]").raw("dribbler", dribblerJson.str()).number("buzzer", buzzerHz);
  o.numbers("ir", std::vector<double>(irValues.begin(), irValues.end()));
  o.numbers("line", std::vector<double>(lineValues.begin(), lineValues.end()));
  o.numbers("us", ultrasonicValues, 4).numbers("leds", ledsOn);
  o.raw("pins", livePins ? livePins() : "null").raw("panel", livePanel ? livePanel() : "null");
  // A failed write (the app reading the file on Windows) is retried at the next period.
  simmodels::writeFileAtomic(livePath, o.str());
}

void readControls() {
  const auto now = std::chrono::steady_clock::now();
  if (now < nextControls) return;
  nextControls = now + kControlsPeriod;
  std::ifstream in(controlsPath);
  std::string kind;
  int index = 0;
  double value = 0;
  // A file being replaced (Windows) or missing leaves the controls as they were.
  while (in >> kind >> index >> value) controls[kind + " " + std::to_string(index)] = value;
}

template <typename T>
T *device(T *d, const std::string &name) {
  if (!d) fatal(("missing device \"" + name + "\"").c_str());
  return d;
}

}  // namespace

// The functions of icaro_hal.h, in its namespace (see there).
namespace icarohal {

void halBegin() {
  if (robot) return;
  // A Supervisor object works in any robot; tools (worlds/omni_preview.wbt) use its functions
  // when the robot node has supervisor TRUE.
  robot = new webots::Supervisor();
  bootTime = robot->getTime();
  stepMs = static_cast<int>(robot->getBasicTimeStep());
  params = simmodels::Params(robot->getCustomData());
  if (!params.has("wheels")) fatal("Robot.customData has no robot parameters: use protos/IcaroRobot.proto");
  motor.stallTorque = params.number("motor_stall_torque", motor.stallTorque);
  motor.noLoadSpeed = params.number("motor_no_load_speed", motor.noLoadSpeed);
  motor.nominalVoltage = params.number("motor_nominal_voltage", motor.nominalVoltage);
  motor.maxTorque = params.number("motor_max_torque", motor.maxTorque);
  motor.frictionTorque = params.number("motor_friction_torque", motor.frictionTorque);
  motor.stallCurrent = params.number("motor_stall_current", 0);
  battery.startVolts = params.number("battery_voltage", battery.startVolts);
  battery.dropPerMinute = params.number("battery_drop_per_minute", 0);
  battery.resistance = params.number("battery_resistance", 0);
  battery.capacityAh = params.number("battery_capacity", 0);
  battery.emptyVolts = params.number("battery_empty_voltage", 0);
  electronicsCurrent = params.number("electronics_current", 0);
  encoderCountsPerTurn = params.number("encoder_counts_per_turn", 0);
  rng = simmodels::Rng(static_cast<uint64_t>(params.number("noise_seed", 1)));
  teamNumber = static_cast<int>(params.number("robot_number", 1));
  const std::vector<double> angles = params.numbers("wheels");
  for (size_t i = 0; i < angles.size(); i++) {
    Wheel w;
    const std::string n = std::to_string(i);
    w.motor = robot->getMotor("motor " + n);
    w.encoder = robot->getPositionSensor("encoder " + n);
    if (!w.motor || !w.encoder) fatal("missing motor or encoder device");
    w.angleDeg = angles[i];
    w.encoder->enable(stepMs);
    w.motor->setTorque(0);
    wheels.push_back(w);
  }
  for (double g : simmodels::motorGains(wheels.size(), params.numbers("motor_gains"), params.number("motor_tolerance", 0),
                                        static_cast<uint64_t>(params.number("noise_seed", 1))))
    wheelMotors.push_back(simmodels::dcMotorWithGain(motor, g));

  irReceiver = device(robot->getReceiver("ir receiver"), "ir receiver");
  irReceiver->enable(stepMs);
  irParams.angleDeg = params.numbers("ir_angles");
  irParams.radius = params.number("ir_radius", irParams.radius);
  if (params.has("ir_response_angles")) {
    irParams.responseDeg = params.numbers("ir_response_angles");
    irParams.responseGain = params.numbers("ir_response_gains");
  }
  irParams.range = params.number("ir_range", irParams.range);
  irParams.softness = params.number("ir_softness", irParams.softness);
  irParams.noiseUs = params.number("ir_noise", irParams.noiseUs);
  irValues.assign(irParams.angleDeg.size(), 0);

  lineAngles = params.numbers("line_angles");
  lineRadiusM = params.number("line_radius", 0);
  for (size_t i = 0; i < lineAngles.size(); i++) {
    const std::string n = "line " + std::to_string(i);
    lineSensors.push_back(device(robot->getDistanceSensor(n), n));
    lineSensors.back()->enable(stepMs);
  }
  lineValues.assign(lineSensors.size(), 0);

  imu = device(robot->getInertialUnit("imu"), "imu");
  imu->enable(stepMs);
  gyro = device(robot->getGyro("gyro"), "gyro");
  gyro->enable(stepMs);
  accelerometer = device(robot->getAccelerometer("accelerometer"), "accelerometer");
  accelerometer->enable(stepMs);
  imuParams.headingNoiseDeg = params.number("imu_heading_noise", imuParams.headingNoiseDeg);
  imuParams.driftDegPerMin = params.number("imu_drift", imuParams.driftDegPerMin);
  imuParams.gyroNoiseDps = params.number("gyro_noise", imuParams.gyroNoiseDps);

  ultrasonicAngles = params.numbers("ultrasonic_angles");
  for (size_t i = 0; i < ultrasonicAngles.size(); i++) {
    const std::string n = "ultrasonic " + std::to_string(i);
    ultrasonics.push_back(device(robot->getDistanceSensor(n), n));
    ultrasonics.back()->enable(stepMs);
  }
  ultrasonicValues.assign(ultrasonics.size(), 0);

  mouth = device(robot->getDistanceSensor("mouth"), "mouth");
  mouth->enable(stepMs);
  mouthThreshold = params.number("mouth_threshold", mouthThreshold);

  kicker = device(robot->getMotor("kicker"), "kicker");
  kickerForce = params.number("kicker_force", 0);
  kickerReturn = params.number("kicker_return_force", 0);
  kickerPulse = params.number("kicker_pulse", kickerPulse);
  kickerRecharge = params.number("kicker_recharge", kickerRecharge);
  dribbler.motor = device(robot->getMotor("dribbler"), "dribbler");
  dribbler.encoder = device(robot->getPositionSensor("dribbler sensor"), "dribbler sensor");
  dribbler.encoder->enable(stepMs);
  dribblerMotor.stallTorque = params.number("dribbler_stall_torque", 0);
  dribblerMotor.noLoadSpeed = params.number("dribbler_no_load_speed", 1);
  dribblerMotor.nominalVoltage = motor.nominalVoltage;
  dribblerMotor.maxTorque = params.number("dribbler_max_torque", 0);
  dribblerMotor.frictionTorque = 0;
  dribblerMotor.stallCurrent = params.number("dribbler_stall_current", 0);

  refereeReceiver = device(robot->getReceiver("referee receiver"), "referee receiver");
  refereeReceiver->enable(stepMs);
  robotName = robot->getName();
  teamEmitter = device(robot->getEmitter("team emitter"), "team emitter");
  teamReceiver = device(robot->getReceiver("team receiver"), "team receiver");
  teamReceiver->enable(stepMs);

  for (int i = 0;; i++) {
    auto *led = dynamic_cast<webots::LED *>(findDevice("led " + std::to_string(i)));
    if (!led) break;
    led->set(0);
    leds.push_back(led);
  }
  ledStates.assign(leds.size(), 0);

  camera = dynamic_cast<webots::Camera *>(findDevice("camera"));
  if (camera) camera->enable(stepMs);
  icarohal::omniBegin(robot, params, stepMs);
  if (params.number("telemetry", 0) != 0) openTelemetry();
  if (const char *live = std::getenv("ICARO_LIVE")) livePath = live;
  if (const char *file = std::getenv("ICARO_CONTROLS")) controlsPath = file;

  // Sensors give their first values after one step.
  halStep();
  startWatchdog();
}

void halStep() {
  ensureBegun();
  inSketch = false;
  applyMotors();
  if (robot->step(stepMs) == -1) {
    delete robot;
    std::exit(0);
  }
  readSensors();
  if (!controlsPath.empty()) readControls();
  // The camera script runs over the same step; its bytes reach SerialN before the sketch reads.
  icarohal::omniAfterStep(halBootSeconds(), gyro->getValues()[2]);
  if (telemetryLog.isOpen()) writeTelemetry();
  if (!livePath.empty()) writeLive();
  stepsDone++;
  inSketch = true;
}

uint32_t halMicros() {
  ensureBegun();
  return static_cast<uint32_t>(static_cast<uint64_t>(std::llround(halBootSeconds() * 1e6)));
}

// From the seconds, not from halMicros(): that wraps after 71.6 min, millis after 49 days.
uint32_t halMillis() {
  ensureBegun();
  return static_cast<uint32_t>(static_cast<uint64_t>(std::llround(halBootSeconds() * 1e3)));
}

void halDelayMs(uint32_t ms) {
  ensureBegun();
  const uint32_t steps = (ms + stepMs - 1) / stepMs;
  for (uint32_t i = 0; i < steps; i++) halStep();
}

int motorCount() { return static_cast<int>(wheels.size()); }

float motorAngleDeg(int i) { return i >= 0 && i < motorCount() ? static_cast<float>(wheels[i].angleDeg) : 0.0f; }

void setMotor(int i, float duty) {
  if (i >= 0 && i < motorCount()) wheels[i].duty = simmodels::clampUnit(duty);
}

int32_t encoderCount(int i) {
  if (i < 0 || i >= motorCount() || encoderCountsPerTurn <= 0) return 0;
  return static_cast<int32_t>(std::floor(wheels[i].position / kTwoPi * encoderCountsPerTurn));
}

float batteryVolts() {
  const double v = simmodels::openCircuitVoltage(battery, robot ? robot->getTime() : 0, batteryUsedAh) - batterySag;
  return static_cast<float>(v > 0 ? v : 0);
}

int irCount() { return static_cast<int>(irValues.size()); }

float irAngleDeg(int i) { return i >= 0 && i < irCount() ? static_cast<float>(irParams.angleDeg[i]) : 0.0f; }

uint16_t irPulseUs(int i) { return i >= 0 && i < irCount() ? irValues[i] : 0; }

int lineCount() { return static_cast<int>(lineValues.size()); }

float lineAngleDeg(int i) { return i >= 0 && i < lineCount() ? static_cast<float>(lineAngles[i]) : 0.0f; }

float lineRadius() { return static_cast<float>(lineRadiusM); }

uint16_t lineRead(int i) { return i >= 0 && i < lineCount() ? lineValues[i] : 0; }

float headingDeg() { return static_cast<float>(headingValue); }

void resetHeading() {
  ensureBegun();
  yawReference = imu->getRollPitchYaw()[2];
  headingTimeReference = robot->getTime();
  headingValue = 0;
}

float gyroZ() { return static_cast<float>(gyroValue); }

int ultrasonicCount() { return static_cast<int>(ultrasonicValues.size()); }

float ultrasonicAngleDeg(int i) {
  return i >= 0 && i < ultrasonicCount() ? static_cast<float>(ultrasonicAngles[i]) : 0.0f;
}

float ultrasonicCm(int i) { return i >= 0 && i < ultrasonicCount() ? static_cast<float>(ultrasonicValues[i]) : 0.0f; }

bool ballInMouth() { return mouthValue; }

bool kickerReady() { return robot && robot->getTime() - kickStart >= kickerRecharge - 1e-9; }

bool kick(float power) {
  if (!kickerReady()) return false;
  kickStart = robot->getTime();
  kickPower = power < 0 ? 0 : (power > 1 ? 1 : power);
  return true;
}

void setDribbler(float duty) { dribbler.duty = simmodels::clampUnit(duty); }

bool startSignal() { return playing; }

int robotNumber() { return teamNumber; }

int ledCount() { return static_cast<int>(leds.size()); }

void setLed(int i, bool on) {
  if (i < 0 || i >= ledCount() || ledStates[i] == (on ? 1 : 0)) return;
  ledStates[i] = on ? 1 : 0;
  leds[i]->set(ledStates[i]);
}

int cameraWidth() { return camera ? camera->getWidth() : 0; }

int cameraHeight() { return camera ? camera->getHeight() : 0; }

uint32_t cameraPixel(int x, int y) {
  if (!camera || x < 0 || y < 0 || x >= camera->getWidth() || y >= camera->getHeight()) return 0;
  const unsigned char *img = camera->getImage();
  if (!img) return 0;
  const int w = camera->getWidth();
  const uint32_t r = webots::Camera::imageGetRed(img, w, x, y), g = webots::Camera::imageGetGreen(img, w, x, y),
                 b = webots::Camera::imageGetBlue(img, w, x, y);
  return (r << 16) | (g << 8) | b;
}

bool teamSend(const void *data, int length) {
  if (!teamEmitter || length <= 0 || length > kTeamMessageMax) return false;
  return teamEmitter->send(data, length) == 1;
}

int teamReceive(void *buf, int maxLength) {
  if (!teamReceiver || teamReceiver->getQueueLength() == 0) return 0;
  const int n = std::min(teamReceiver->getDataSize(), maxLength);
  std::memcpy(buf, teamReceiver->getData(), static_cast<size_t>(n > 0 ? n : 0));
  teamReceiver->nextPacket();
  return n > 0 ? n : 0;
}

}  // namespace icarohal

double halDribblerSpeed() { return dribbler.speed; }

uint32_t halSimStepUs() { return static_cast<uint32_t>(stepMs) * 1000; }

const char *halSimRobotName() {
  ensureBegun();
  static std::string name;
  name = fileSafe(robot->getName());
  return name.c_str();
}

const char *halSimWiring() {
  wiringText = params.text("wiring");
  return wiringText.c_str();
}

const char *halSimI2cDevices() {
  i2cText = params.text("i2c_devices");
  return i2cText.c_str();
}

double halSimBatteryCurrent() { return batteryCurrent; }

bool halSimControl(const std::string &kind, int index, double *value) {
  auto it = controls.find(kind + " " + std::to_string(index));
  if (it == controls.end()) return false;
  *value = it->second;
  return true;
}

const char *halSimDataDir() {
  // Controllers run in controllers/<name>/: logs/ at the top of the project.
  if (dataDir.empty()) {
    std::error_code ec;
    std::filesystem::create_directories("../../logs", ec);
    dataDir = "../../logs/";
  }
  return dataDir.c_str();
}

void halSimTone(float hz) { buzzerHz = hz; }

void halSimLivePins(std::string (*provider)()) { livePins = provider; }

void halSimLivePanel(std::string (*provider)()) { livePanel = provider; }

void halSimImu(double rot[9], double rates[3], double accel[3]) {
  std::memcpy(rot, imuRot, sizeof imuRot);
  std::memcpy(rates, imuRates, sizeof imuRates);
  std::memcpy(accel, imuAccel, sizeof imuAccel);
}

webots::Robot &halRobot() {
  ensureBegun();
  return *robot;
}

double halBootSeconds() {
  ensureBegun();
  return robot->getTime() - bootTime;
}

const simmodels::Params &halParams() { return params; }

double halMotorTorque(int i) { return i >= 0 && i < motorCount() ? wheels[i].torque : 0; }

double halWheelSpeed(int i) { return i >= 0 && i < motorCount() ? wheels[i].speed : 0; }
