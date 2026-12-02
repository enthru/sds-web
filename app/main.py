"""Web UI / REST API for Siglent SDS1000X-E oscilloscopes."""
from __future__ import annotations

import csv
import io
import logging
import os
import time
from pathlib import Path

import numpy as np
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .feature_api import make_router
from .scope import CHANNELS, TDIV_STEPS, VDIV_STEPS, Scope, ScopeError, ScopeOffline, TTLCache

SCOPE_HOST = os.environ.get("SCOPE_HOST", "192.168.100.26")
SCOPE_PORT = int(os.environ.get("SCOPE_PORT", "5025"))
SCPI_CONSOLE = os.environ.get("SCPI_CONSOLE", "1") not in ("0", "false", "no")
# Max points per channel the scope is asked to send for live view.
LIVE_POINTS = int(os.environ.get("LIVE_POINTS", "14000"))
# Also access-log UI polling and k8s probes (several lines per second).
LOG_POLLING = os.environ.get("LOG_POLLING", "0") in ("1", "true", "yes")

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

_POLL_PREFIXES = ("/healthz", "/readyz", "/api/state", "/api/waveform", "/api/measure/",
                  "/api/screen.png", "/api/info", "/static/", "/api/features/group/",
                  "/api/features/schema", "/api/features/math")


class _DropPolling(logging.Filter):
    """Drop access-log lines for polling GETs; keep controls, console, exports."""

    def filter(self, record: logging.LogRecord) -> bool:
        # uvicorn.access args: (client, method, path, http_version, status)
        try:
            method, path = record.args[1], record.args[2].split("?", 1)[0]
        except (TypeError, IndexError, AttributeError):
            return True
        return not (method == "GET" and (path == "/" or path.startswith(_POLL_PREFIXES)))


if not LOG_POLLING:
    logging.getLogger("uvicorn.access").addFilter(_DropPolling())

scope = Scope(SCOPE_HOST, SCOPE_PORT)
cache = TTLCache()
app = FastAPI(title="SDS Web", docs_url="/api/docs", openapi_url="/api/openapi.json")
STATIC = Path(__file__).parent / "static"
app.include_router(make_router(scope, cache))


@app.middleware("http")
async def static_revalidate(request, call_next):
    # Make browsers revalidate (ETag) instead of running yesterday's JS
    # after a redeploy.
    resp = await call_next(request)
    if request.url.path.startswith("/static/"):
        resp.headers["Cache-Control"] = "no-cache"
    return resp


@app.exception_handler(ScopeError)
async def scope_error(_, exc: ScopeError):
    return JSONResponse({"error": str(exc), "offline": isinstance(exc, ScopeOffline)},
                        status_code=503, headers={"Retry-After": "2"})


@app.exception_handler(ValueError)
async def value_error(_, exc: ValueError):
    return JSONResponse({"error": str(exc)}, status_code=400)


def _check_ch(ch: str) -> str:
    ch = ch.upper()
    if ch not in CHANNELS:
        raise HTTPException(400, f"channel must be one of {CHANNELS}")
    return ch


def _envelope(v: np.ndarray, buckets: int) -> tuple[np.ndarray, np.ndarray]:
    """Min/max decimation that preserves peaks. Returns (index, value) pairs."""
    n = len(v)
    if n <= buckets * 2:
        return np.arange(n), v
    size = -(-n // buckets)  # ceil: buckets must cover every sample
    buckets = -(-n // size)
    pad = buckets * size - n
    m = np.pad(v, (0, pad), mode="edge").reshape(buckets, size)
    lo_i = m.argmin(axis=1)
    hi_i = m.argmax(axis=1)
    base = np.arange(buckets) * size
    a = np.minimum(lo_i, hi_i) + base
    b = np.maximum(lo_i, hi_i) + base
    idx = np.empty(buckets * 2, dtype=np.int64)
    idx[0::2] = a
    idx[1::2] = b
    idx = np.minimum(idx, n - 1)  # padded tail points map to the last sample
    return idx, v[idx]


# --------------------------------------------------------------------- probes
@app.get("/healthz")
async def healthz():
    # async: answered on the event loop even if every worker thread is
    # stuck waiting on the scope, so liveness never kills a healthy pod.
    return {"ok": True, "scope_online": scope.online}


@app.get("/readyz")
def readyz():
    """Is the *scope* reachable. Not for k8s probes: a switched-off scope is
    normal and must not take the UI out of the Service."""
    try:
        return {"ok": True, "idn": cache.get("idn", 60, scope.idn)}
    except ScopeError as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=503)


# ------------------------------------------------------------------------ api
@app.get("/api/info")
def info():
    try:
        idn = cache.get("idn", 60, scope.idn)
    except ScopeError:
        idn = None  # page still loads and waits for the scope
    return {
        "idn": idn,
        "host": SCOPE_HOST,
        "channels": CHANNELS,
        "vdiv_steps": VDIV_STEPS,
        "tdiv_steps": TDIV_STEPS,
        "console": SCPI_CONSOLE,
    }


@app.get("/api/state")
def state():
    return cache.get("state", 0.3, scope.state)


@app.get("/api/measure/{ch}")
def measure(ch: str):
    ch = _check_ch(ch)
    return cache.get(("meas", ch), 0.5, lambda: scope.measure(ch))


@app.get("/api/waveform")
def waveform(ch: str = Query("C1"), points: int = Query(2000, ge=100, le=20000)):
    """Live view data: per-channel min/max envelope, ~2*points samples."""
    out = {"channels": {}, "ts": time.time()}
    for c in [x for x in ch.upper().split(",") if x]:
        c = _check_ch(c)
        w = cache.get(("wf", c), 0.15, lambda c=c: scope.waveform(c, LIVE_POINTS))
        if w is None:
            continue  # channel is off on the scope
        idx, v = _envelope(w["volts"], points)
        out["channels"][c] = {
            "t0": w["t0"], "dt": w["dt"], "n": int(len(w["volts"])),
            "idx": idx.tolist(), "v": np.round(v, 6).tolist(),
            "vdiv": w["vdiv"], "ofst": w["ofst"], "tdiv": w["tdiv"],
        }
    return out


@app.get("/api/screen.png")
def screen(download: bool = False):
    png = cache.get("screen", 0.3, scope.screenshot_png)
    headers = {"Cache-Control": "no-store"}
    if download:
        headers["Content-Disposition"] = f'attachment; filename="sds-{time.strftime("%Y%m%d-%H%M%S")}.png"'
    return Response(png, media_type="image/png", headers=headers)


@app.get("/api/export.csv")
def export_csv(ch: str = Query("C1"), full: bool = Query(True)):
    """Full-resolution (or live-resolution) waveform dump as CSV."""
    chans = [_check_ch(c) for c in ch.split(",") if c]
    waves = {c: scope.waveform(c, None if full else LIVE_POINTS) for c in chans}
    off = [c for c, w in waves.items() if w is None]
    if off:
        raise HTTPException(409, f"channel off: {','.join(off)}")
    n = min(len(w["volts"]) for w in waves.values())
    w0 = waves[chans[0]]
    t = w0["t0"] + np.arange(n) * w0["dt"]

    def gen():
        buf = io.StringIO()
        wr = csv.writer(buf)
        wr.writerow(["time_s"] + [f"{c}_V" for c in chans])
        step = 20000
        for s in range(0, n, step):
            e = min(n, s + step)
            cols = [t[s:e]] + [waves[c]["volts"][s:e] for c in chans]
            for row in zip(*cols):
                wr.writerow([f"{row[0]:.9e}"] + [f"{x:.5g}" for x in row[1:]])
            yield buf.getvalue()
            buf.seek(0)
            buf.truncate()

    fname = f'sds-{"-".join(chans)}-{time.strftime("%Y%m%d-%H%M%S")}.csv'
    return StreamingResponse(gen(), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="{fname}"'})


class Control(BaseModel):
    action: str
    ch: str | None = None
    value: str | float | bool | None = None


@app.post("/api/control")
def control(c: Control):
    scope.control(c.action, c.ch.upper() if c.ch else None, c.value)
    cache.clear()
    return {"ok": True}


class Scpi(BaseModel):
    cmd: str


@app.post("/api/scpi")
def scpi(s: Scpi):
    if not SCPI_CONSOLE:
        raise HTTPException(403, "SCPI console disabled (SCPI_CONSOLE=0)")
    cmd = s.cmd.strip()
    if not cmd or len(cmd) > 256 or "\n" in cmd:
        raise HTTPException(400, "bad command")
    # Binary-returning queries would trash the text console.
    if cmd.upper().startswith("SCDP") or ":WF?" in cmd.upper().replace(" ", ""):
        raise HTTPException(400, "binary queries are not supported in console")
    reply = scope.raw(cmd)
    cache.clear()
    return {"reply": reply}


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})


app.mount("/static", StaticFiles(directory=STATIC), name="static")
