# Payload Format (wire spec)

*Decided 2026-10-24: binary encoding, 3-decimal fixed-point fields.
Replaces the JSON example as the wire format; JSON remains the host-side
representation (decoder output, SPA, logs).*

## Frame layout — 26 bytes, little-endian

| Offset | Size | Field | Description |
|--------|------|-------|-------------|
| 0      | 2    | magic | `0xA5 0x5A` (fixed; receiver discards frames without it) |
| 2      | 2    | seq   | uint16 sequence, wraps at 65535; gaps = lost packets |
| 4      | 1    | type  | `0x01` data · `0x02` ack · `0x03` keepalive · `0x04` config |
| 5      | 1    | rsvd  | reserved, transmit `0x00` (carries the command id on control frames — see below) |
| 6      | 2    | crc   | CCITT-FALSE (0xFFFF init) over the whole frame **except the crc field** — i.e. bytes 0–5 and 8–25 |
| 8      | 4    | ts    | uint32, Unix epoch seconds (UTC) |
| 12     | 2    | rt    | uint16, value × 1000 → range **0 – 65.535**, 3-decimal |
| 14     | 4    | x     | int32, value × 1000 → range **±21,474,836.47**, 3-decimal |
| 18     | 4    | y     | int32, value × 1000 → range **±21,474,836.47**, 3-decimal |
| 22     | 4    | z     | int32, value × 1000 → range **±21,474,836.47**, 3-decimal |

## Encoding rules

- Fixed-point scale **1000** on `rt`, `x`, `y`, `z` (3 decimals, as specified).
- `ts` is integer epoch seconds (UTC); no sub-second component.
- All multi-byte integers little-endian.
- CRC covers everything except the crc field itself; receiver drops on
  mismatch and counts a `crc_err` link-health statistic.
- `seq` advances once per second (per direction) during acquisition
  windows; receivers compute loss rate from gaps.
- ACK frame (`type 0x02`): same header, 18 B payload echoing the acked `seq`
  in the `ts` field (4 B), remainder zeroed. Used for config frames only.

## Host control frames (provisional)

The host (src/host/service/server.py `POST /api/control`) writes a 26-byte
type-`0x04` config frame to the node's USB serial port. Semantics:

- `rsvd` carries the **command id** (`1` = transmit test, `2` = sleep,
  `3` = config-only (ack)); `rt`/`x`/`y`/`z` stay `0` so the frame remains a
  conformant fixed-point frame. `ts` = issue epoch, `seq` = 0.
- The node parses these on the same full-duplex serial port it transmits on
  (`src/firmware/src/cmd.cpp`, resynchronizing on the `0xA5 0x5A` magic
  exactly like the host's `decode.py`).
- Node responses: cmd 1 transmits one data frame with an identifiable test
  pattern (`rt = 65535` (65.535 — out of sensor range), `x`/`y`/`z` = 0);
  cmd 2 enters deep sleep (60 s timer wake); cmd 3 is answered with a
  type-`0x02` Ack frame (acked seq echoed in `ts`, per the encoding rules
  above) written back to the serial port.
- The firmware parser treats every other config frame as an unknown command
  and ignores it. This section is the single place the `rsvd` reuse is
  defined; it does not change the 26-byte layout.

## Worked example

JSON (host-side):
```json
{ "ts":"26 Oct 2025 14:20:00", "rt":23.125, "x":12345.678,
  "y":-234.500, "z":987.001 }
```
Wire frame (26 B, verified little-endian; `ts` = 1761488400 = 26 Oct 2025
14:20:00 UTC):
```
A5 5A 01 00 01 00 F6 4C | 10 2E FE 68 | 55 5A | 4E 61 BC 00 | FC 6B FC FF | 79 0F 0F 00
```


## Airtime (125 kHz, 8-symbol preamble, CRC on)

| SF  | frame | airtime | note        |
|-----|-------|---------|---------------|
| SF7 | 26 B  | 59 ms   | fast flush  |
| SF8 | 26 B  | 111 ms  | yes |
| SF9 | 26 B  | 213 ms  | default     |
| SF10| 26 B  | 401 ms  | yes (long range) |

SF9 (213 ms) is the default — robust at the ≤1 km LoS target with 4.7× on-air
headroom over the 1/s rate. SF7 (59 ms) gives faster backlog flush; SF8/SF10 for
per-site tuning. SF is chosen by link budget at the required on-air rate — there
is no FCC TX duty cycle to optimize against (§C, strategy §3a).

## Assumptions to confirm (fold into acceptance test)

1. `rt` is **unsigned 0 – 65.535** — if `rt` can be negative or exceed
   65.535, it moves to int32 (frame grows to 30 B; SF10 airtime 460 ms —
   still fits).
2. `x`, `y`, `z` never exceed ±21,474,836.47 (int32 × 1000).
3. Second-resolution `ts` is sufficient (no sub-second needed).
