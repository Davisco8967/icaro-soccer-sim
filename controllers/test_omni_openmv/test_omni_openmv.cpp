// test_omni_openmv: the whole omni camera chain (docs/SPEC.md §4.5, ROADMAP fase 11). The
// robot's camera runs openmv/icaro_base/main.py in the OpenMV runner, in lockstep; its
// packets arrive on the robot's serial port and libraries/icaro_common/omni_link.h reads
// them. Checks: ball angle and distance in seven places, the two goals on the right side,
// an obstacle, frames per second and delay in the expected range, no broken packets, and the
// same bytes in a second run (DIGEST).
#include <webots/Supervisor.hpp>

#include <cmath>
#include <cstdio>
#include <vector>

#include "icaro_common/omni_link.h"
#include "icaro_hal/hal_webots.h"
#include "icaro_hal/icaro_hal.h"
#include "icaro_hal/omni_camera.h"
#include "sim_models/uart.h"
#include "sim_test/digest.h"
#include "sim_test/sim_test.h"

using simtest::check;
using simtest::info;

namespace {

constexpr double kPi = 3.14159265358979323846;
constexpr double kGoalX = 1.10;  // m, middle of a goal (blue at +x, yellow at -x)

double wrap180(double deg) {
  while (deg > 180) deg -= 360;
  while (deg <= -180) deg += 360;
  return deg;
}

struct Reader {
  simmodels::SerialPort *port = nullptr;
  icaro::OmniLink link;
  simtest::Digest digest;
  icaro::OmniPacket last{};
  double lastAt = -1;
  long bytes = 0;

  void poll(double t) {
    for (int c = port->toSketch.read(t); c >= 0; c = port->toSketch.read(t)) {
      bytes++;
      digest.add(static_cast<double>(c));
      if (link.feed(static_cast<uint8_t>(c))) {
        last = link.packet();
        lastAt = t;
      }
    }
  }
};

Reader reader;

void run(double seconds) {
  const double end = halRobot().getTime() + seconds - 1e-9;
  while (halRobot().getTime() < end) {
    halStep();
    reader.poll(halRobot().getTime());
  }
}

// Angle (robot frame, deg) and distance (cm) of a world point seen from the robot.
void relative(webots::Node *robot, double x, double y, double *angleDeg, double *distCm) {
  const double *p = robot->getPosition();
  const double *r = robot->getOrientation();  // 3x3, row major
  const double yaw = std::atan2(r[3], r[0]);
  const double dx = x - p[0], dy = y - p[1];
  *angleDeg = wrap180((std::atan2(dy, dx) - yaw) * 180 / kPi);
  *distCm = std::hypot(dx, dy) * 100;
}

}  // namespace

int main() {
  halBegin();
  auto &sup = static_cast<webots::Supervisor &>(halRobot());
  webots::Node *self = sup.getSelf();
  webots::Node *ball = sup.getFromDef("BALL");
  webots::Node *other = sup.getFromDef("OTHER");
  if (!check(icarohal::omniPresent() && ball && other, "world: omni camera robot, BALL and OTHER"))
    return simtest::finish(sup, "test_omni_openmv");
  const std::vector<double> uart = halParams().numbers("omni_uart");
  reader.port = &simmodels::serialPort(uart.empty() ? 1 : static_cast<int>(uart[0]));
  reader.port->toSketch.setRxBaud(115200, sup.getTime());  // as Serial1.begin(115200)

  run(1.0);  // reset, skip_frames(time=600)
  check(reader.link.packets() > 0, "packets from the camera after 1 s (got %u)", reader.link.packets());

  const double balls[][2] = {{0.25, 0.35}, {-0.2, 0.7}, {-0.85, -0.15}, {-0.1, -0.45},
                             {-0.75, 0.55}, {-0.05, -0.15}, {0.6, 0.55}};  // 35 cm .. 1 m away
  for (const auto &b : balls) {
    simtest::place(ball, b[0], b[1], 0.02135);
    run(0.25);
    double angle, dist;
    relative(self, b[0], b[1], &angle, &dist);
    const icaro::OmniTarget &seen = reader.last.ball;
    info("ball at (%.2f, %.2f): true %.1f deg %.0f cm, camera %.1f deg %.0f cm", b[0], b[1], angle, dist,
         seen.angleDeg, seen.distanceCm);
    check(seen.seen, "ball at (%.2f, %.2f) seen", b[0], b[1]);
    check(std::fabs(wrap180(seen.angleDeg - angle)) < 4, "ball angle %.1f, true %.1f", seen.angleDeg, angle);
    check(std::fabs(seen.distanceCm - dist) < 0.15 * dist, "ball distance %.0f cm, true %.0f", seen.distanceCm, dist);
  }

  double angle, dist;
  relative(self, kGoalX, 0, &angle, &dist);
  check(reader.last.blueGoal.seen && std::fabs(wrap180(reader.last.blueGoal.angleDeg - angle)) < 8,
        "blue goal at %.1f deg, true %.1f", reader.last.blueGoal.angleDeg, angle);
  relative(self, -kGoalX, 0, &angle, &dist);
  check(reader.last.yellowGoal.seen && std::fabs(wrap180(reader.last.yellowGoal.angleDeg - angle)) < 8,
        "yellow goal at %.1f deg, true %.1f", reader.last.yellowGoal.angleDeg, angle);
  const double *o = other->getPosition();
  relative(self, o[0], o[1], &angle, &dist);
  check(reader.last.obstacle.seen && std::fabs(wrap180(reader.last.obstacle.angleDeg - angle)) < 10,
        "obstacle at %.1f deg, true %.1f", reader.last.obstacle.angleDeg, angle);

  const icarohal::OmniStats st = icarohal::omniStats();
  info("camera: %.1f fps, delay %.1f ms, %llu frames, %u packets, %u broken, %llu bytes dropped", st.fps,
       st.latencyMs, static_cast<unsigned long long>(st.frames), reader.link.packets(), reader.link.errors(),
       static_cast<unsigned long long>(st.uartDropped));
  check(st.running, "the script is still running");
  check(std::fabs(st.flicker - 0.02) < 1e-9 && std::fabs(st.flickerHz - 120) < 1e-9,
        "flicker of the hall from the world file: %.3f at %.0f Hz (RCJHall: 0.02, mains 60 Hz)", st.flicker,
        st.flickerHz);
  check(st.printed >= 1, "the script's print() reaches the console (%llu lines)",
        static_cast<unsigned long long>(st.printed));
  check(st.fps > 20 && st.fps <= 151, "fps %.1f in 20..150 (OV7725 at QVGA: 150 at most)", st.fps);
  check(st.latencyMs > 3 && st.latencyMs < 60, "delay from frame to UART %.1f ms in 3..60", st.latencyMs);
  check(reader.link.errors() == 0 && st.uartDropped == 0, "no broken packets, no bytes dropped");
  check(reader.lastAt > sup.getTime() - 0.05, "packets keep coming");
  std::printf("DIGEST test_omni_openmv %s\n", reader.digest.hex().c_str());
  return simtest::finish(sup, "test_omni_openmv");
}
