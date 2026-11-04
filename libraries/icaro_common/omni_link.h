// Packets of the omni camera script openmv/icaro_base/main.py on a serial port (docs/SPEC.md
// §4.5). Plain C++ and <stdint.h>: the same parser compiles for the robot and the simulator.
//
// Packet, 21 bytes, little endian:
//   0xA5 0x5A | seq u8 | flags u8 | 4 x (angle i16 in 0.1 deg, distance u16 in mm) | checksum u8
// flags bit i = target i seen; targets in order: ball, yellow goal, blue goal, obstacle.
// Angles in the robot frame, counter-clockwise from the front (SPEC §1). checksum = sum of
// the bytes from seq to the last distance, modulo 256.
//
// Use:  icaro::OmniLink cam;  ...  while (Serial1.available()) if (cam.feed(Serial1.read())) {...}
#ifndef ICARO_COMMON_OMNI_LINK_H
#define ICARO_COMMON_OMNI_LINK_H

#include <stdint.h>

namespace icaro {

struct OmniTarget {
  bool seen;
  float angleDeg;    // (-180, 180], CCW positive, 0 = front
  float distanceCm;  // from the robot centre, on the floor
};

struct OmniPacket {
  uint8_t seq;
  OmniTarget ball, yellowGoal, blueGoal, obstacle;
};

class OmniLink {
 public:
  static const int kLength = 21;

  // One byte from the serial port; true when it completes a valid packet (see packet()).
  bool feed(uint8_t c) {
    if (n_ == 0 && c != 0xA5) return false;
    if (n_ == 1 && c != 0x5A) {
      n_ = c == 0xA5 ? 1 : 0;
      errors_++;
      return false;
    }
    buf_[n_++] = c;
    if (n_ < kLength) return false;
    n_ = 0;
    uint8_t sum = 0;
    for (int i = 2; i < kLength - 1; i++) sum = static_cast<uint8_t>(sum + buf_[i]);
    if (sum != buf_[kLength - 1]) {
      errors_++;
      return false;
    }
    const uint8_t flags = buf_[3];
    OmniTarget *t[4] = {&packet_.ball, &packet_.yellowGoal, &packet_.blueGoal, &packet_.obstacle};
    for (int i = 0; i < 4; i++) {
      const uint8_t *p = buf_ + 4 + 4 * i;
      t[i]->seen = (flags >> i) & 1;
      t[i]->angleDeg = static_cast<int16_t>(p[0] | (p[1] << 8)) / 10.0f;
      t[i]->distanceCm = static_cast<uint16_t>(p[2] | (p[3] << 8)) / 10.0f;
    }
    packet_.seq = buf_[2];
    packets_++;
    return true;
  }

  const OmniPacket &packet() const { return packet_; }
  uint32_t packets() const { return packets_; }  // valid packets so far
  uint32_t errors() const { return errors_; }    // broken packets (lost or garbled bytes)

 private:
  uint8_t buf_[kLength] = {0};
  int n_ = 0;
  OmniPacket packet_ = {0, {false, 0, 0}, {false, 0, 0}, {false, 0, 0}, {false, 0, 0}};
  uint32_t packets_ = 0, errors_ = 0;
};

// Encodes a packet as icaro_base sends it (tests, and a camera written in C++).
inline void omniEncode(const OmniPacket &p, uint8_t out[OmniLink::kLength]) {
  out[0] = 0xA5;
  out[1] = 0x5A;
  out[2] = p.seq;
  const OmniTarget *t[4] = {&p.ball, &p.yellowGoal, &p.blueGoal, &p.obstacle};
  uint8_t flags = 0;
  for (int i = 0; i < 4; i++) {
    if (t[i]->seen) flags |= static_cast<uint8_t>(1 << i);
    const float a = t[i]->angleDeg * 10, d = t[i]->distanceCm * 10;
    const int16_t ai = static_cast<int16_t>(a < 0 ? a - 0.5f : a + 0.5f);
    const uint16_t di = static_cast<uint16_t>(d < 0 ? 0 : (d > 65535 ? 65535 : d + 0.5f));
    uint8_t *q = out + 4 + 4 * i;
    q[0] = static_cast<uint8_t>(ai & 255);
    q[1] = static_cast<uint8_t>((ai >> 8) & 255);
    q[2] = static_cast<uint8_t>(di & 255);
    q[3] = static_cast<uint8_t>(di >> 8);
  }
  out[3] = flags;
  uint8_t sum = 0;
  for (int i = 2; i < OmniLink::kLength - 1; i++) sum = static_cast<uint8_t>(sum + out[i]);
  out[OmniLink::kLength - 1] = sum;
}

}  // namespace icaro

#endif
