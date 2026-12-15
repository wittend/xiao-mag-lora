# Changelog

All notable changes to this project are documented in this file.
Format based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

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
  sparkline), node control (TX test / sleep / config — write type-0x04
  config frames over serial; firmware command handling pending).
- Makefile targets: `spa-venv` (creates `src/host/.venv` with
  fastapi/uvicorn/pyserial), `spa [PORTB=…]` (live), `spa-sim` (no
  hardware).
- Battery % / SNR / RSSI render as “—” until the firmware heartbeat
  extension (`snr= rssi= vbat_pct=`) lands; no wire-format change.
