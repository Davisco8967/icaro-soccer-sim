// drive_demo: shows the omni drive for the visual check (worlds/drive_demo.wbt).
// Uses only icaro_hal and icaro_common/omni.h, like a sketch: forward, left, back,
// right, then a turn on the spot each way, 1.2 s each at 30% duty, forever.
#include "icaro_common/omni.h"
#include "icaro_hal/icaro_hal.h"

int main() {
  halBegin();
  struct Move {
    float vx, vy, turn;
  };
  const Move moves[] = {{1, 0, 0}, {0, 1, 0}, {-1, 0, 0}, {0, -1, 0}, {0, 0, 1}, {0, 0, -1}};
  const int n = motorCount();
  float angles[16], duty[16];
  for (int i = 0; i < n && i < 16; i++) angles[i] = motorAngleDeg(i);
  for (int k = 0;; k = (k + 1) % 6) {
    icaro::omniMix(angles, n, moves[k].vx, moves[k].vy, moves[k].turn, 0.3f, duty);
    for (int i = 0; i < n; i++) setMotor(i, duty[i]);
    halDelayMs(1200);
    for (int i = 0; i < n; i++) setMotor(i, 0);
    halDelayMs(300);
  }
}
