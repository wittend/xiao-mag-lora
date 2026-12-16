# Development guide

Everything that runs on a dev machine: build, test, flash, bench, and the
local web stack. All commands from the repo root.

## Toolchain

- **PlatformIO Core** (firmware) — `pio`. ESP32-S3 platform + RadioLib
  (auto-fetched, **pinned tag 7.8.1** in `src/firmware/platformio.ini`;
  do not unpin — see Architecture → key decisions).
- **Python 3.12+** (host service) — `make spa-venv` creates
  `src/host/.venv` with fastapi/uvicorn/pyserial.
- **Node.js** (optional) — only `node --check` in CI for the SPA.
- **Go 1.24** — only for the field client, which lives in the *umbrella*
  repo (`src/`, `make client` there).

## Firmware

```sh
make build          # pio run -e wio_s3_lora (device build, SX1262 driver active)
make test           # portable-module host tests (g++, no hardware) — 39 tests
make selftest       # decoder self-test + host tests together
```

Flash + bench (two nodes A=TX, B=RX):

```sh
make ports                          # list /dev/ttyACM*
make flash PORTA=/dev/ttyACM0       # build + upload node A
make linktest PORTB=/dev/ttyACM1    # node B serial -> live JSON (Ctrl-C stops)
make cap PORTB=/dev/ttyACM1 DUR=60  # capture raw bytes to a .bin for replay
make decode FILE=capture.bin        # decode a capture offline
```

Full bench narrative incl. the control-pin gate: `poc_walkthrough.md`.
The four SX1262 control pins (CS/DIO1/BUSY/RST in `xiao_pins.hpp`) are
`[BENCH-VERIFY]` — if `begin` fails at boot, that's the pin gate, fix is a
one-line edit per pin.

## Host service + SPA

```sh
make spa-venv                     # one-time venv
make spa-sim                      # synthetic node, no hardware -> http://127.0.0.1:8077
make spa PORTB=/dev/ttyACM1       # real node on serial
```

Sources are mutually exclusive: `-p PORT` (serial), `--replay FILE`,
`--sim`. Control (`POST /api/control`, SPA buttons, `maglora control`)
requires a serial source — sim/replay return 501 by design.

## CI (REQ-015)

`.github/workflows/ci.yml`, two jobs on push/PR/`v*` tags:

| Job | Steps |
|---|---|
| host | `decode.py --selftest`, 39 unit tests, `node --check` on the SPA, service+SPA **smoke test in sim** (status/frames/501-guard/SPA-serve/WebSocket event) |
| device | ESP32-S3 build with toolchain cache; artifact `xiao-mag-lora-<tag|short-sha>` in `dist/` |

The smoke test is the highest-value CI asset: it runs the real service and
asserts the real contract. Extend it when the API changes.

## Documentation

This site is MkDocs: `pip install -r docs/requirements.txt`, then
`mkdocs serve` from the repo root. `.readthedocs.yaml` configures the RTD
build. Keep `docs/`, `CHANGELOG.md`, `CURRENT_STATUS.md`, and the
`project-docs/` series (progress report + completion-report matrix) in
step with every state-changing commit — standing rule.
