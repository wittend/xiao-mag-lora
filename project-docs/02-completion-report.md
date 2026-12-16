# 02 — Completion Report — xiao-mag-lora

**Status: DRAFT** — living document for the final phase; convert to final
by filling §3/§4 evidence, removing "deferred" items from scope (with
justification), and signing §7.
**Baseline requirements:** `00-requirements.md` rev 1.0 (REQ-001…REQ-018).
**Progress history:** `01-progress/`.

## 1. Project Summary

*(One page: what was delivered, in whose hands, meeting which requirements.
To be written at close. Working summary: solar-powered P2P LoRa telemetry
link on Wio-S3 (XIAO ESP32-S3 + SX1262), 26 B binary frames at 1 record/s,
GNSS clock discipline, Linux host stack + SPA web app.)*

## 2. Deliverables

| # | Deliverable | Location | Status |
|---|-------------|----------|--------|
| 1 | Node firmware (PlatformIO, `wio_s3_lora` env) | `src/firmware/` | Built; bench-verified *(pending)* |
| 2 | 26 B frame codec + host test suite (31 tests) | `src/firmware/test/` | Verified (host) |
| 3 | Host decoder (26 B → JSON) | `src/host/decode.py` | Verified (self-test) |
| 4 | Bench/flash toolchain (`Makefile`) | repo root | In use |
| 5 | Client control software (static binary) | umbrella `src/` (`maglora`) | v1 implemented — see REQ-012 |
| 6 | SPA web app | `src/host/spa/` + `src/host/service/` | Implemented, smoke-verified (live serial pending bench) |
| 7 | Field node (solar + battery + enclosure) | field | Not started |
| 8 | Design documents (strategy, BOM, payload, calcs, walkthrough) | `docs/` | Complete |
| 9 | This documentation series | `project-docs/` | Complete at close |

## 3. Requirements Traceability Matrix

| REQ | Requirement (abbrev.) | Final status | Evidence |
|-----|----------------------|--------------|----------|
| REQ-001 | Symmetric 2-node P2P link | *(TBD)* | *(bench log: `make linktest` output)* |
| REQ-002 | US915, 2–4 provisioned channels | *(TBD)* | |
| REQ-003 | SF9/125 kHz/17 dBm default | *(TBD)* | |
| REQ-004 | 26 B frame, 8 B header | Verified (host) | host tests 39/39 (codec + cmd parser); `decode.py --selftest`; CI job `host` |
| REQ-005 | Seq + gap retransmit | *(TBD)* | *(bench gap-demo log)* |
| REQ-006 | Record: ts/rt/x/y/z, 1/s | *(TBD)* | |
| REQ-007 | GNSS clock-only discipline | *(TBD)* | *(cadence drift measurement)* |
| REQ-008 | Solar + LiFePO4 power | *(TBD)* | *(multi-day field uptime log)* |
| REQ-009 | PVC enclosure | *(TBD)* | |
| REQ-010 | WiFi/BT provisioning; off in normal op | *(TBD)* | |
| REQ-011 | Host decode 26 B → JSON | Verified (host) | `decode.py --selftest` |
| REQ-012 | Linux client control software | Partial | v1 `maglora` (umbrella `src/`, static Go binary): status/frames/tail/health/control via service API — live-verified vs sim, CI artifact `maglora-3f98e5a`. Missing: provisioning (region/channel/keys), firmware update, direct-radio backends |
| REQ-013 | History storage + node health | Implemented — unverified (live) | SQLite store (frames + heartbeats) in `src/host/service/server.py`; CI smoke test asserts storage + API in sim; live-serial soak pending bench |
| REQ-014 | SPA web app | Implemented — unverified (live) | `src/host/spa/` (status board, WS telemetry, health sparkline, control); CI smoke test asserts serve + WS event + 501 control guard; live control path pending bench (cmd parser ready, `cmd.cpp`) |
| REQ-015 | CI + versioned artifacts | Verified | xiao `.github/workflows/ci.yml` (host+device jobs) green run 2026-12-16, artifact `xiao-mag-lora-b2ee5d6`; umbrella workflow green, artifact `maglora-3f98e5a` |
| REQ-016 | PlatformIO toolchain | Verified | green builds, `pio run -e wio_s3_lora` |
| REQ-017 | ≤ 1 km LoS robustness | *(TBD)* | *(range test data)* |
| REQ-018 | No secrets; deploy-and-forget | *(TBD)* | |

Allowed final statuses: **Verified** (evidence given), **Implemented —
unverified** (explain why), **Partial** (what's missing), **Deferred**
(accepted by, date).

## 4. Test & Evaluation Summary

Host-side (all green, reproducible in CI):

- **Firmware portable-module tests**: 39/39 (`src/firmware/test/run_host_test.sh`) — frame codec, sample store, link layer, NMEA, radio-stub e2e, cmd parser (8 added 2026-12-15).
- **Decoder self-test**: `decode.py --selftest` byte-exact vs the worked example in `payload_format.md`.
- **Service + SPA smoke test** (CI, sim source): status snapshot, frame flow, 501 control guard, SPA serve, WebSocket event.
- **Device build**: `pio run -e wio_s3_lora` green (RadioLib pinned 7.8.1 after CI caught master drift).
- **Field client**: `go vet` + 6 API-contract tests (httptest fixtures copied from the live sim service); live CLI run vs sim (all commands incl. error paths).
- **CI**: xiao run `xiao-mag-lora-b2ee5d6` and umbrella run `maglora-3f98e5a` both `success` on GitHub Actions, 2026-12-16.

Bench-side (not yet run — the gate is the 4 `[BENCH-VERIFY]` SX1262
control pins): REQ-001 link test, REQ-005 gap demo, REQ-007 cadence drift,
REQ-017 range evaluation. Procedure ready: `docs/poc_walkthrough.md`.

## 5. Known Limitations

- **Battery % is impossible on this board** — the plain XIAO ESP32-S3 has
  no `ADC_BAT` net (Plus-model only) and the Wio-S3 exposes no VBAT.
  Heartbeat field exists for future platforms; UIs render `—`.
- **SNR/RSSI not yet reported** — RadioLib 7.x has no SX126x packet-status
  API; raw `GetPacketStatus` SPI read is a bench task.
- **Sensors are dummy** — RM3100 + MCP9808 reads replace `sensor_dummy`.
- **No provisioning/firmware-update yet** — REQ-012 v2 scope.
- **RadioLib pinned 7.8.1** — v8 API break; unpinning requires a driver port.

## 6. Recommendations / Next Phases

1. Bench session: confirm control pins → 2-node link → gap demo → SNR/RSSI read.
2. Real sensors (RM3100 + MCP9808) behind the `sensor` interface.
3. REQ-012 v2: provisioning (region/channel/keys) + firmware update over the established control-frame channel.
4. Gitea CI runner (10.0.0.199) for parity with GitHub Actions.
5. Carrier PCB (phase 1, umbrella `docs/pcb_design_plan.md`) after the P1-Pro teardown.

## 7. Sign-off

| Role | Name | Date |
|------|------|------|
| Engineering | | |
| Client | | |
