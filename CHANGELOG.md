# Changelog

All notable changes to this project are documented in this file.
Format based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added (2026-12-16, docs)

- MkDocs + Material documentation site: `mkdocs.yml`, `.readthedocs.yaml`,
  `docs/requirements.txt`, new `docs/index.md` (home + doc map),
  `docs/architecture.md` (firmware modules, host stack, decisions),
  `docs/development.md` (build/test/flash/service/CI guide).
- `project-docs/01-progress/002-2026-12-16-status.md` — progress report
  covering the host stack, command parser, CI, and RadioLib pinning.
- `project-docs/02-completion-report.md` — §2 deliverables, §3 traceability
  matrix (REQ-004/011/012/013/014/015/016 with evidence), §4 test summary,
  §5 known limitations, §6 next phases filled to current state.

### Added (2026-12-15)

- Host service (REQ-013): `src/host/service/server.py` — FastAPI app that
  ingests one node's USB-serial stream (26 B air frames + `[hb]` ASCII
  heartbeats, decoded by `src/host/decode.py`, the single decoder), stores
  history in SQLite, and serves WebSocket live telemetry, REST
  (`/api/status`, `/api/health`, `/api/frames`, `POST /api/control`), and
  the SPA. Sources: live serial (`-p PORT`), capture replay
  (`--replay FILE`), synthetic node (`--sim`).
- SPA web console (REQ-014): `src/host/spa/` — vanilla HTML/JS/CSS, no
  build step: node status board (online/offline, clock-sync, battery),
  live telemetry stream, link health view (rx/lost/crc_err, last RX,
  sparkline), node control (TX test / sleep / config — type-0x04 config
  frames over serial, command id in the `rsvd` byte, answered by the
  firmware command parser added in this batch).
- Makefile targets: `spa-venv` (creates `src/host/.venv` with
  fastapi/uvicorn/pyserial), `spa [PORTB=…]` (live), `spa-sim` (no
  hardware).
- Battery % / SNR / RSSI render as “—”: the XIAO ESP32-S3 in this kit has no
  battery-voltage ADC net (Seeed pin map: `ADC_BAT`/GPIO10 exists only on the
  -Plus; the Wio-S3 exposes no VBAT pin) and RadioLib 7.x exposes no SX1262
  SNR/RSSI API (a raw `GetPacketStatus` SPI read is deferred to the bench).
  Heartbeat parsing for `snr= rssi= vbat_pct=` is in place for future
  platforms; no wire-format change.
### Added (2026-12-15, firmware)

- Firmware serial command parser: `src/firmware/include/cmd.hpp` +
  `src/firmware/src/cmd.cpp` — resynchronizes on the `0xA5 0x5A` magic over
  the noisy USB-serial stream exactly like the host's `decode.py`, so it is
  unit-tested natively (8 new tests; 39/39 total). Command id travels in the
  `rsvd` byte of a type-`0x04` config frame (keeps `rt` conformant ×1000).
  `main.cpp` now drains Serial each loop and: cmd 1 transmits one marked
  data frame (rt=65535 test pattern), cmd 2 deep-sleeps (60 s timer wake),
  cmd 3 answers with a type-`0x02` Ack on the same port. The SPA control
  buttons are therefore functional end-to-end (bench verification still
  pending the 4 SX1262 control pins).
- `docs/payload_format.md`: new “Host control frames (provisional)” section
  — single definition of the `rsvd` reuse and node responses.
- Docs/hygiene: fixed the stale, contradictory SPI pin comment in
  `radio_sx1262.hpp`/`.cpp` (it claimed a D11/D12/D13 map from a PDF no
  longer in `assets/`; D13 does not exist on this board). `xiao_pins.hpp`
  remains the single source of truth; device build still green.

### Added (2026-12-15, CI)

- CI (REQ-015, v1): `.github/workflows/ci.yml` — on every push to main,
  PR, and `v*` tag: decoder self-test, firmware portable-module unit tests,
  SPA `node --check`, and a host-service + SPA smoke test (sim source, no
  hardware: status/frames/501-control-guard/SPA-serve/WebSocket event).
  Device job builds the real ESP32-S3 firmware (SX1262 driver active) with
  a PlatformIO toolchain cache and uploads versioned artifacts to GitHub
  (local `dist/` on the runner; version = tag or short SHA). Smoke script
  dry-run verified locally before push. Not yet in scope: the REQ-012 field
  client job (client not started) and Gitea CI (no runner on 10.0.0.199).

### Fixed

- Pinned `lib_deps` RadioLib to tag `7.8.1` (was unpinned `master`). The
  first CI device-build run failed: a fresh clone pulled v8.x, whose API
  broke `radio_sx1262.cpp` (`tcxoVoltage` is now an enum,
  `setPacketReceivedAction` removed). Local builds only passed because the
  `.pio` cache already held 7.8.1. Pinning makes CI reproducible and matches
  the version the driver was written and verified against.
