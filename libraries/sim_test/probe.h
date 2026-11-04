// Supervisor side of controllers/hal_probe: sends commands to one robot and keeps
// its latest telemetry (HAL readings). Header only, for test supervisors.
// World setup: the supervisor has an Emitter "command emitter" and, for each probed
// robot, a Receiver on the channel of that robot's "telemetry emitter".
#ifndef SIM_TEST_PROBE_H
#define SIM_TEST_PROBE_H

#include <webots/Emitter.hpp>
#include <webots/Receiver.hpp>
#include <webots/Supervisor.hpp>

#include <cstring>
#include <string>
#include <vector>

#include "sim_models/params.h"

namespace simtest {

class Probe {
 public:
  Probe(webots::Supervisor &sup, int commandChannel, const char *receiverName = "telemetry receiver")
      : sup_(sup), tx_(sup.getEmitter("command emitter")), rx_(sup.getReceiver(receiverName)), channel_(commandChannel) {
    if (rx_) rx_->enable(static_cast<int>(sup.getBasicTimeStep()));
  }

  void send(const std::string &cmd) {
    tx_->setChannel(channel_);
    tx_->send(cmd.c_str(), static_cast<int>(cmd.size()) + 1);
  }

  // Keeps the newest telemetry packet received so far. Call after every step.
  void poll() {
    while (rx_ && rx_->getQueueLength() > 0) {
      const char *data = static_cast<const char *>(rx_->getData());
      last_ = simmodels::Params(std::string(data, strnlen(data, rx_->getDataSize())));
      received_++;
      rx_->nextPacket();
    }
  }

  // Steps the simulation for `seconds`, polling every step.
  bool run(double seconds) {
    const double end = sup_.getTime() + seconds - 1e-9;
    while (sup_.getTime() < end) {
      if (sup_.step(static_cast<int>(sup_.getBasicTimeStep())) == -1) return false;
      poll();
    }
    return true;
  }

  const simmodels::Params &last() const { return last_; }
  int received() const { return received_; }
  std::vector<double> list(const char *key) const { return last_.numbers(key); }
  double value(const char *key, double fallback = 0) const { return last_.number(key, fallback); }

 private:
  webots::Supervisor &sup_;
  webots::Emitter *tx_;
  webots::Receiver *rx_;
  int channel_;
  simmodels::Params last_;
  int received_ = 0;
};

}  // namespace simtest

#endif
