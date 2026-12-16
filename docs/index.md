# xiao-mag-lora

Solar-powered, GNSS clock-disciplined **point-to-point LoRa data link**
(not LoRaWAN, not mesh) on Seeed Studio XIAO ESP32-S3 hardware (the Wio-S3
Wireless LoRa kit: XIAO ESP32-S3 + Wio-SX1262 + L76K GNSS), with a Linux
host-side control stack and a single-page web app.

One fixed telemetry record per second — `ts`, `rt`, `x`, `y`, `z` — as a
26-byte binary frame, delivered with sequence numbers and gap retransmit,
received by a second node and surfaced by the host service, SPA, and
`maglora` field client.

## Documentation map

| Page | What it covers |
|---|---|
| [Architecture](architecture.md) | Firmware modules, host stack, data flow, key decisions |
| [Development guide](development.md) | Build, test, flash, run the service/SPA, CI |
| [Payload format](payload_format.md) | **The wire spec** — 26 B frame, CRC, types, control frames |
| [Hardware strategy](hardware_strategy.md) | Board/module decisions and rationale |
| [Calculations](calculations.md) | Link budget (4.7× headroom at SF9), power math |
| [BOM](bom.md) | Bill of materials |
| [PoC walkthrough](poc_walkthrough.md) | Bench guide: flash 2 nodes, verify the link, pin-gate fallback |
| [P1-Pro teardown checklist](p1pro_teardown_checklist.md) | Power-wiring teardown (pre-carrier-board task) |

Formal management series: `project-docs/` (requirements with REQ-IDs,
progress reports, completion report). Original client requirements:
`requirements/`. Software requirements: `software_requirements.md`.

## Current status (2026-12-16)

| Area | State |
|---|---|
| Firmware | PoC complete: codec, store, link, NMEA, real SX1262 driver (RadioLib **pinned 7.8.1**), serial command parser. Device build green; 39/39 host tests. **Bench pending** |
| Host stack | Decoder + FastAPI service (SQLite, WebSocket, control) + vanilla-JS SPA — sim/replay-verified |
| CI | GitHub Actions green: host tests + smoke test + ESP32-S3 build, versioned `dist/` artifacts |
| Bench gate | 4 SX1262 control pins (CS/DIO1/BUSY/RST) need physical confirmation — the one blocker for the 2-node link test |
| Known limits | Battery % impossible on this XIAO (no ADC_BAT net); SNR/RSSI need a raw `GetPacketStatus` read (bench task) |

See `CURRENT_STATUS.md` (repo root) for the living snapshot and
`project-docs/02-completion-report.md` for requirement-by-requirement
evidence.
