// ir_ball: controller of protos/IRBall.proto. Sends one infra-red packet every
// step so that robot receivers always see the ball (docs/SPEC.md §3). The pulse
// modulation of the real ball is modelled on the receiver side (SPEC §4.2).
#include <webots/Emitter.hpp>
#include <webots/Robot.hpp>

int main() {
  webots::Robot robot;
  const int step = static_cast<int>(robot.getBasicTimeStep());
  webots::Emitter *ir = robot.getEmitter("ir emitter");
  const char packet[] = "ball";
  while (robot.step(step) != -1) ir->send(packet, sizeof packet);
  return 0;
}
