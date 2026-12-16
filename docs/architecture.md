# Architecture

Two halves: the **node firmware** (PlatformIO, ESP32-S3) and the **host
stack** (Python service + vanilla-JS SPA; the Go field client lives in the
umbrella repo and talks to the same service API).

## Node firmware (`src/firmware/`)

Small portable modules (host-testable, no Arduino deps) + a thin
hardware layer:

| Module | Role |
|---|---|
| `lora_frame.{hpp,cpp}` | 26 B frame codec: 8 B header (magic `0xA5 0x5A`, seq, type, CRC-CCITT-FALSE) + 18 B payload, 3-decimal fixed-point. Byte-exact vs the worked example in `payload_format.md`. |
| `sample_store.{hpp,cpp}` | Ring buffer of samples between 1/s sampling and burst TX. |
| `link.{hpp,cpp}` | Sequence numbers, RX gap detection, gap-retransmit bookkeeping (reliable *ultimate* delivery, no per-packet retry). |
| `gnss_nmea.{hpp,cpp}` | L76K NMEA parser — **clock discipline only** (UTC → epoch), no position transmitted. |
| `radio.hpp` + `radio_stub` / `radio_sx1262` | Radio interface with two implementations: stub (host tests) and real SX1262 via RadioLib 7.8.1 (US915 / SF9 / 125 kHz / CR 4/5 / 17 dBm). Selected by `-DXLORA_USE_SX1262`. |
| `cmd.{hpp,cpp}` | Serial command parser: streaming 26 B parser resyncing on the magic (same contract as `decode.py`); decodes type-`0x04` control frames (cmd id in the `rsvd` byte) → TX-test / deep-sleep / config-ack. |
| `sensor.hpp` + `sensor_dummy` | Sample source interface; dummy today, RM3100 + MCP9808 later. |
| `xiao_pins.hpp` | **Single source of truth for the pin map.** SPI D8/D9/D10 confirmed; CS/DIO1/BUSY/RST are `[BENCH-VERIFY]` best guesses. |
| `main.cpp` | Role flag (TX/RX), loop: sample → store → TX burst / RX + ACK, heartbeat line on USB serial, drains USB control frames. |

Heartbeat (the node's health contract):
`[hb] tx=N rx=N lost=N crc_err=N backlog=N clock=gnss|local`

## Host stack (`src/host/`)

| Component | Role |
|---|---|
| `decode.py` | **Single decoder source of truth.** Streaming scanner over any byte-chunk iterator: resync on magic, CRC check, JSON records; `--selftest` byte-exact. Also parses heartbeat lines. |
| `service/server.py` | FastAPI + SQLite (REQ-013). Sources: `--port` serial / `--replay` JSONL / `--sim` synthetic node. Stores frames + heartbeats; `/ws` WebSocket fan-out; REST `/api/status`, `/api/health`, `/api/frames`, `POST /api/control`; serves the SPA. |
| `spa/` | Vanilla JS + WebSocket console (REQ-014): status board, live telemetry, link-health sparkline, control buttons. No build step. |

Control path: SPA button → `POST /api/control` → type-`0x04` frame
(cmd id in `rsvd`) written to the node's serial port → firmware `cmd.cpp`
executes and answers on the same LoRa port.

## Key decisions

- **One decoder.** `decode.py` is reused by the service; the firmware's
  `cmd.cpp` mirrors its contract; the field client consumes decoded JSON.
  Zero drift between layers, each verified against the same spec.
- **`rsvd` carries the command id** (offset 5) on control frames — not
  `rt`, which the decoder scales ×1000. Keeps frames spec-conformant.
- **RadioLib pinned to tag 7.8.1.** Unpinned master drifted to v8.x and
  broke the API (`tcxoVoltage` enum, `setPacketReceivedAction` removed);
  CI caught it 2026-12-16. Do not unpin.
- **Battery % is hardware-impossible on this board**: the plain XIAO
  ESP32-S3 has no `ADC_BAT` net (Plus-only); no VBAT on the Wio-S3. The
  heartbeat field exists for future platforms; every layer shows `—`.
- **SNR/RSSI deferred**: RadioLib 7.x exposes no SX126x packet-status API;
  a raw `GetPacketStatus` SPI read is a bench task, not blind code.
- **Sim mode is a first-class fixture**: `make spa-sim` and the CI smoke
  test exercise the whole stack with no hardware.

## Requirement anchors

REQ-IDs are defined in `project-docs/00-requirements.md`; evidence lives in
`project-docs/02-completion-report.md`. The wire spec is
`docs/payload_format.md`.
