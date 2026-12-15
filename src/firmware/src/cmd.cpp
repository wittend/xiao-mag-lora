// Host control frame parser (see cmd.hpp). Portable: no Arduino, no radio —
// the host unit test (test/host_test.cpp) exercises this directly.
#include "cmd.hpp"

#include <cstring>

namespace xlora { namespace cmd {

Action action_of(std::uint8_t id) {
    switch (id) {
        case kCmdTxTest: return Action::TxTest;
        case kCmdSleep:  return Action::Sleep;
        case kCmdConfig: return Action::Config;
        default:         return Action::None;
    }
}

bool Parser::feed(std::uint8_t b, frame::Frame& out) {
    if (n_ == 0) {
        if (b == frame::MAGIC_0) buf_[n_++] = b;
        return false;
    }
    if (n_ == 1) {
        if (b == frame::MAGIC_1) {
            buf_[n_++] = b;
        } else if (b != frame::MAGIC_0) {
            n_ = 0;  // A5 xx is not the magic
        }
        // b == MAGIC_0: a new candidate magic start; keep n_ == 1.
        return false;
    }
    buf_[n_++] = b;
    if (n_ < frame::FRAME_LEN) return false;

    frame::Frame f;
    if (frame::decode(buf_, n_, f)) {
        out = f;
        n_ = 0;
        return true;
    }

    // CRC mismatch: resynchronize on the next 0xA5 0x5A inside the buffered
    // frame (same semantics as src/host/decode.py: skip the bad magic and
    // keep scanning). The pair at position 0 is the magic that just failed,
    // so the scan starts at 1; a magic at 24/25 yields a 2-byte carry.
    n_ = 0;
    for (std::size_t i = 1; i + 1 < frame::FRAME_LEN; ++i) {
        if (buf_[i] == frame::MAGIC_0 && buf_[i + 1] == frame::MAGIC_1) {
            std::memcpy(buf_, &buf_[i], frame::FRAME_LEN - i);
            n_ = frame::FRAME_LEN - i;
            break;
        }
    }
    return false;
}

}}  // namespace xlora::cmd
