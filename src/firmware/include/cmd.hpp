#pragma once
#include <cstddef>
#include <cstdint>

#include "lora_frame.hpp"

namespace xlora { namespace cmd {

// Host -> node control commands, carried in a type-0x04 (Config) air frame
// with the command id in the `rsvd` field (see docs/payload_format.md,
// "Host control frames (provisional)"). The host service
// (src/host/service/server.py) writes these 26 bytes to the node's USB
// serial port, interleaved with whatever the node itself is transmitting.
// This parser resynchronizes on the 0xA5 0x5A magic exactly like
// src/host/decode.py does on the host side, so it is unit-testable without
// any hardware.

enum class Action {
    None = 0,   // unknown / not a control command
    TxTest,     // 1: transmit one data frame immediately (test pattern)
    Sleep,      // 2: deep sleep (60 s timer wake)
    Config,     // 3: accepted; node answers with a type-0x02 Ack on serial
};

constexpr std::uint8_t kCmdTxTest = 1;
constexpr std::uint8_t kCmdSleep  = 2;
constexpr std::uint8_t kCmdConfig = 3;

Action action_of(std::uint8_t cmd_id);

// Streaming 26-byte frame reader over a noisy byte stream (the serial port
// carries the node's own ASCII heartbeats in both directions; control frames
// may arrive interleaved with any bytes).
class Parser {
public:
    // Feed one byte. When a complete, CRC-valid frame has been received,
    // fills `out` and returns true.
    bool feed(std::uint8_t b, frame::Frame& out);

    void reset() { n_ = 0; }

private:
    std::uint8_t buf_[frame::FRAME_LEN] = {};
    std::size_t  n_ = 0;
};

}}  // namespace xlora::cmd
