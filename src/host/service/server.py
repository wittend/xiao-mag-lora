#!/usr/bin/env python3
"""
xiao-mag-lora host service (REQ-013 / REQ-014).

Ingests one node's USB-serial stream — 26 B air frames interleaved with
`[hb]` ASCII heartbeats (wire spec: docs/payload_format.md) — stores history
in SQLite, and serves:

  * the SPA            src/host/spa/, at /
  * live telemetry     WebSocket /ws   ({"kind":"frame"|"hb"|"status", ...})
  * node status        GET  /api/status
  * link health        GET  /api/health
  * recent frames      GET  /api/frames?last=N
  * node control       POST /api/control  {"action":"test"|"sleep"|"config"}

Sources (pick exactly one):
  --sim                 synthetic node, for UI dev / CI (no hardware needed)
  -p /dev/ttyACM0       live USB-serial (needs pyserial in the venv)
  --replay capture.bin  replay a saved capture (e.g. `make cap`)

Control: the service builds a type-0x04 config frame (rsvd = command id,
1=test 2=sleep 3=config) and writes it to the node's serial; the firmware
parses it (src/firmware/src/cmd.cpp) and answers on the same port — see
docs/payload_format.md, "Host control frames (provisional)". The 26 B wire
format is unchanged; every existing byte-exact test keeps passing.

Run (from the repo root, venv per Makefile target `spa`):
  src/host/.venv/bin/python src/host/service/server.py --sim --web-port 8077
  src/host/.venv/bin/python src/host/service/server.py -p /dev/ttyACM0
"""

import argparse
import asyncio
import json
import math
import os
import re
import sqlite3
import struct
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))  # src/host/
import decode  # noqa: E402  -- 26 B codec + resync scanner; single source of truth

from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
import uvicorn  # noqa: E402

SPA_DIR = os.path.join(os.path.dirname(HERE), "spa")

CMD_IDS = {"test": 1, "sleep": 2, "config": 3}


# ---------------------------------------------------------------- storage

class Store:
    """SQLite history (REQ-013): decoded frames + parsed heartbeats."""

    def __init__(self, path):
        self._lock = threading.Lock()
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        with self._lock:
            self._db.executescript(
                """
                CREATE TABLE IF NOT EXISTS frames (
                    id INTEGER PRIMARY KEY,
                    rx_local REAL NOT NULL,
                    ts INTEGER, seq INTEGER, type TEXT,
                    rt REAL, x REAL, y REAL, z REAL,
                    raw TEXT
                );
                CREATE TABLE IF NOT EXISTS hb (
                    id INTEGER PRIMARY KEY,
                    rx_local REAL NOT NULL,
                    tx INTEGER, rx INTEGER, lost INTEGER,
                    crc_err INTEGER, backlog INTEGER, clock TEXT,
                    snr REAL, rssi REAL, vbat_pct REAL
                );
                """
            )
            self._db.commit()

    def add_frame(self, j, raw):
        with self._lock:
            self._db.execute(
                "INSERT INTO frames (rx_local, ts, seq, type, rt, x, y, z, raw) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                (time.time(), j["ts"], j["seq"], j["type"],
                 j["rt"], j["x"], j["y"], j["z"], raw.hex()),
            )
            self._db.commit()

    def add_hb(self, d):
        with self._lock:
            self._db.execute(
                "INSERT INTO hb (rx_local, tx, rx, lost, crc_err, backlog, "
                "clock, snr, rssi, vbat_pct) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (time.time(), d.get("tx"), d.get("rx"), d.get("lost"),
                 d.get("crc_err"), d.get("backlog"), d.get("clock"),
                 d.get("snr"), d.get("rssi"), d.get("vbat_pct")),
            )
            self._db.commit()

    def recent(self, table, n):
        with self._lock:
            rows = self._db.execute(
                f"SELECT * FROM {table} ORDER BY id DESC LIMIT ?", (n,)).fetchall()
        return [dict(r) for r in rows]

    def last(self, table):
        rows = self.recent(table, 1)
        return rows[0] if rows else None


# ------------------------------------------------------------------- hub

class Hub:
    """Live state + WebSocket fan-out. Mutated from the reader thread."""

    def __init__(self, timeout_s, source):
        self.timeout_s = timeout_s
        self.source = source
        self.ws = set()
        self.loop = None
        self.last_event = None        # time.time() of last frame or heartbeat
        self.last_frame_local = None
        self.last_hb = None
        self.frames_seen = 0

    # -- reader-thread side -------------------------------------------------
    def note(self):
        self.last_event = time.time()

    def on_frame(self, j):
        self.note()
        self.last_frame_local = time.time()
        self.frames_seen += 1

    def on_hb(self, d):
        self.note()
        self.last_hb = d

    # -- event-loop side ----------------------------------------------------
    @property
    def online(self):
        return (self.last_event is not None
                and (time.time() - self.last_event) < self.timeout_s)

    def status(self):
        hb = self.last_hb or {}
        age = (time.time() - self.last_event) if self.last_event is not None else None
        return {
            "online": self.online,
            "timeout_s": self.timeout_s,
            "source": self.source,
            "last_contact_age_s": round(age, 1) if age is not None else None,
            "clock": hb.get("clock"),
            "vbat_pct": hb.get("vbat_pct"),
            "snr": hb.get("snr"),
            "rssi": hb.get("rssi"),
        }

    def broadcast(self, obj):
        if not self.ws or self.loop is None or self.loop.is_closed():
            return
        data = json.dumps(obj)
        for w in list(self.ws):
            try:
                self.loop.call_soon_threadsafe(self._schedule_send, w, data)
            except RuntimeError:
                pass  # loop already closed during shutdown

    def _schedule_send(self, w, data):
        # call_soon_threadsafe only auto-tasks coroutine objects; wrap a
        # coroutine function so the send actually runs.
        self.loop.create_task(self._send(w, data))
    async def _send(self, w, data):
        try:
            await w.send_text(data)
        except Exception:
            self.ws.discard(w)


# ------------------------------------------------------------- frame build

def build_frame(seq, ftype, ts, rt=0, x=0, y=0, z=0, rsvd=0):
    """26 B little-endian frame per docs/payload_format.md (same CRC as decode.py)."""
    b = bytearray(26)
    b[0:2] = decode.MAGIC
    struct.pack_into("<H", b, 2, seq & 0xFFFF)
    b[4] = ftype
    b[5] = rsvd & 0xFF
    struct.pack_into("<I", b, 8, ts & 0xFFFFFFFF)
    struct.pack_into("<H", b, 12, rt & 0xFFFF)
    struct.pack_into("<i", b, 14, x)
    struct.pack_into("<i", b, 18, y)
    struct.pack_into("<i", b, 22, z)
    struct.pack_into("<H", b, 6, decode.crc16_ccitt_false_run(0xFFFF, b[0:6] + b[8:26]))
    return bytes(b)


def build_control_frame(cmd):
    """Provisional control frame: type 0x04 (config), rsvd = command id"""
    return build_frame(0, 0x04, int(time.time()), rsvd=cmd)


# ---------------------------------------------------------- heartbeat parse

def parse_hb_line(line):
    """Parse one `[hb] k=v k=v ...` line; returns dict or None."""
    if not line.lstrip().startswith(b"[hb]"):
        return None
    d = {}
    for k, v in re.findall(rb"(\w+)=(\S+)", line):
        k = k.decode()
        v = v.decode()
        if k == "clock":
            d[k] = v
        elif "." in v:
            d[k] = float(v)
        else:
            try:
                d[k] = int(v)
            except ValueError:
                d[k] = v
    return d or None


# ----------------------------------------------------------------- sources

def serial_source(port, baud):
    import serial  # pyserial (lazy; only needed for -p)
    s = serial.Serial(port, baud, timeout=1)
    print(f"[service] reading {port} @ {baud}", file=sys.stderr)

    def gen():
        try:
            while True:
                d = s.read(4096)
                if d:
                    yield d
        finally:
            s.close()

    return gen(), s  # (chunk generator, write handle)


def sim_source(stop):
    """Synthetic node: 1 Hz data frames + 2 s heartbeats (incl. future snr/rssi/vbat_pct fields)."""

    def gen():
        seq = 0
        next_frame = time.time()
        next_hb = time.time()
        while not stop.is_set():
            now = time.time()
            if now >= next_hb:
                next_hb += 2.0
                hb = (f"[hb] tx={seq} rx=0 lost=0 crc_err=0 backlog=0 clock=gnss "
                      f"snr={8.0 + 0.5 * math.sin(now / 7):.1f} "
                      f"rssi={int(-70 + 2 * math.sin(now / 11))} vbat_pct=87\n")
                yield hb.encode()
            if now >= next_frame:
                next_frame += 1.0
                seq = (seq + 1) & 0xFFFF
                yield build_frame(
                    seq, 0x01, int(now),
                    rt=int(23000 + 1500 * math.sin(now / 60)),
                    x=int(120000 + 3000 * math.sin(now / 23)),
                    y=int(-10000 + 2000 * math.cos(now / 29)),
                    z=int(45000 + 1500 * math.sin(now / 41)),
                )
            time.sleep(0.05)

    return gen(), None


# ------------------------------------------------------------------ reader

def run_reader(ctx):
    """Consume the source through decode.scan(); store + broadcast results."""

    def emit(j, raw):
        ctx.store.add_frame(j, raw)
        ctx.hub.on_frame(j)
        ctx.hub.broadcast({"kind": "frame", **j})

    def text(lines):
        for line in lines.split(b"\n"):
            if not line.strip():
                continue
            d = parse_hb_line(line)
            if d:
                ctx.store.add_hb(d)
                ctx.hub.on_hb(d)
                ctx.hub.broadcast({"kind": "hb", **d})
            # other ASCII (boot banner, errors): ignored for now

    try:
        decode.scan(ctx.chunks, emit, text)
    except Exception:
        import traceback
        print("[service] reader stopped:", file=sys.stderr)
        traceback.print_exc(file=sys.stderr)


# --------------------------------------------------------------------- app

class Ctx:
    pass


def make_app(ctx):
    hub, store = ctx.hub, ctx.store
    app = FastAPI(title="xiao-mag-lora host service")

    @app.get("/api/status")
    def api_status():
        return hub.status()

    @app.get("/api/health")
    def api_health(series_n: int = Query(120, ge=1, le=2000)):
        hb = store.last("hb") or {}
        fr = store.last("frames")
        rx, lost = hb.get("rx") or 0, hb.get("lost") or 0
        return {
            "rx": rx,
            "lost": lost,
            "lost_pct": round(100.0 * lost / (rx + lost), 2) if (rx + lost) else 0.0,
            "crc_err": hb.get("crc_err"),
            "backlog": hb.get("backlog"),
            "clock": hb.get("clock"),
            "snr": hb.get("snr"),
            "rssi": hb.get("rssi"),
            "vbat_pct": hb.get("vbat_pct"),
            "seq_last": fr["seq"] if fr else None,
            "last_frame_age_s": round(time.time() - fr["rx_local"], 1) if fr else None,
            "frames_stored": store.last("frames") and store.last("frames")["id"],
            "hb_series": store.recent("hb", series_n)[::-1],
        }

    @app.get("/api/frames")
    def api_frames(last: int = Query(50, ge=1, le=1000)):
        rows = store.recent("frames", last)[::-1]
        return [
            {"type": r["type"], "seq": r["seq"], "ts": r["ts"],
             "ts_iso": decode.iso(r["ts"]) if r["ts"] else None,
             "rt": r["rt"], "x": r["x"], "y": r["y"], "z": r["z"]}
            for r in rows
        ]

    @app.post("/api/control")
    def api_control(body: dict):
        action = body.get("action")
        if action not in CMD_IDS:
            raise HTTPException(400, "action must be one of: test, sleep, config")
        if ctx.writer is None:
            raise HTTPException(501, "control unavailable: no serial source (run with -p PORT)")
        frame = build_control_frame(CMD_IDS[action])
        try:
            ctx.writer.write(frame)
            ctx.writer.flush()
        except Exception as e:
            raise HTTPException(502, f"serial write failed: {e}")
        return {"ok": True, "action": action, "hex": frame.hex(),
                "note": "config frame written to serial; node answers on the same port"}

    @app.websocket("/ws")
    async def ws_endpoint(w: WebSocket):
        await w.accept()
        hub.ws.add(w)
        try:
            await w.send_text(json.dumps({"kind": "status", **hub.status()}))
            while True:
                await w.receive_text()  # client pings; ignored
        except WebSocketDisconnect:
            pass
        finally:
            hub.ws.discard(w)

    async def status_ticker():
        last_online = None
        while True:
            await asyncio.sleep(1.0)
            s = hub.status()
            if s["online"] != last_online:
                last_online = s["online"]
                hub.broadcast({"kind": "status", **s})

    @app.on_event("startup")
    async def _startup():
        ctx.hub.loop = asyncio.get_running_loop()
        ctx.ticker_task = asyncio.create_task(status_ticker())
        ctx.reader_thread = threading.Thread(
            target=run_reader, args=(ctx,), name="reader", daemon=True)
        ctx.reader_thread.start()
        print(f"[service] online: {args_url()}  source={ctx.hub.source}", file=sys.stderr)

    @app.on_event("shutdown")
    async def _shutdown():
        ctx.stop.set()
        if ctx.ticker_task:
            ctx.ticker_task.cancel()

    # Static SPA last: explicit /api/* and /ws routes win, everything else serves files.
    app.mount("/", StaticFiles(directory=SPA_DIR, html=True), name="spa")
    return app


def args_url():
    return f"http://{ARGS.web_host}:{ARGS.web_port}"


# --------------------------------------------------------------------- cli

def main(argv=None):
    global ARGS
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    src = ap.add_mutually_exclusive_group()
    src.add_argument("--sim", action="store_true",
                     help="synthetic node (no hardware; for UI dev / CI)")
    src.add_argument("-p", "--port", help="USB-serial port, e.g. /dev/ttyACM0 (needs pyserial)")
    src.add_argument("--replay", metavar="FILE", help="replay a saved binary capture")
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--web-host", default="127.0.0.1")
    ap.add_argument("--web-port", type=int, default=8077)
    ap.add_argument("--db", default="xiao_mag_lora.db", help="SQLite path (default ./xiao_mag_lora.db)")
    ap.add_argument("--timeout", type=float, default=10.0,
                    help="seconds without a frame/heartbeat before 'offline' (default 10)")
    args = ap.parse_args(argv)
    ARGS = args

    if not os.path.isdir(SPA_DIR):
        print(f"error: SPA directory not found: {SPA_DIR}", file=sys.stderr)
        return 2

    ctx = Ctx()
    ctx.stop = threading.Event()
    if args.sim:
        ctx.chunks, ctx.writer = sim_source(ctx.stop)
        source = "sim"
    elif args.port:
        ctx.chunks, ctx.writer = serial_source(args.port, args.baud)
        source = f"serial:{args.port}"
    elif args.replay:
        ctx.chunks = decode.read_chunks_file(args.replay)
        ctx.writer = None
        source = f"replay:{args.replay}"
    else:
        ap.error("choose exactly one of --sim, -p PORT, --replay FILE")

    ctx.hub = Hub(timeout_s=args.timeout, source=source)
    ctx.store = Store(args.db)

    uvicorn.run(make_app(ctx), host=args.web_host, port=args.web_port, log_level="warning")
    return 0


ARGS = None

if __name__ == "__main__":
    raise SystemExit(main())
