// Unit test for libraries/icaro_common/omni_link.h (packets of the omni camera script
// openmv/icaro_base/main.py). Built by `make unit`.
#include "icaro_common/omni_link.h"

#include <cassert>
#include <cmath>
#include <cstdio>

using icaro::OmniLink;
using icaro::OmniPacket;

static bool near(float a, float b) { return std::fabs(a - b) < 0.051f; }

static OmniPacket sample() {
  OmniPacket p = {7, {true, -123.4f, 56.7f}, {false, 0, 0}, {true, 179.9f, 210.0f}, {true, 0.3f, 41.2f}};
  return p;
}

static void testRoundTrip() {
  uint8_t b[OmniLink::kLength];
  icaro::omniEncode(sample(), b);
  OmniLink link;
  for (int i = 0; i < OmniLink::kLength - 1; i++) assert(!link.feed(b[i]));
  assert(link.feed(b[OmniLink::kLength - 1]));
  const OmniPacket &p = link.packet();
  assert(p.seq == 7 && p.ball.seen && !p.yellowGoal.seen && p.blueGoal.seen && p.obstacle.seen);
  assert(near(p.ball.angleDeg, -123.4f) && near(p.ball.distanceCm, 56.7f));
  assert(near(p.blueGoal.angleDeg, 179.9f) && near(p.obstacle.distanceCm, 41.2f));
  assert(link.packets() == 1 && link.errors() == 0);
}

static void testResyncAndChecksum() {
  uint8_t b[OmniLink::kLength];
  icaro::omniEncode(sample(), b);
  OmniLink link;
  // Garbage, a lone header byte and a truncated packet before a good one.
  const uint8_t junk[] = {1, 0x5A, 0xA5, 0xA5, 3};
  for (uint8_t c : junk) assert(!link.feed(c));
  int good = 0;
  for (uint8_t c : b) good += link.feed(c);
  assert(good == 1);
  // One wrong byte: the checksum rejects the packet.
  b[6] ^= 0x10;
  for (uint8_t c : b) assert(!link.feed(c));
  assert(link.packets() == 1 && link.errors() >= 2);
}

int main() {
  testRoundTrip();
  testResyncAndChecksum();
  std::printf("PASS test_omni_link\n");
  return 0;
}
