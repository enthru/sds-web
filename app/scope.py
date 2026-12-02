"""SCPI driver for Siglent SDS1000X-E series (tested on SDS1202X-E fw 1.3.27).

Talks raw SCPI over TCP port 5025. One connection, serialized by a lock;
reconnects transparently on any socket error.
"""
from __future__ import annotations

import io
import math
import socket
import threading
import time

import numpy as np
from PIL import Image

HDIVS = 14  # horizontal grid divisions on SDS1000X-E
VDIVS = 8
CODES_PER_DIV = 25.0

CHANNELS = ("C1", "C2")
SET_GAP = 0.06  # seconds between a set-command and whatever follows

# Allowed values for stepped controls (1-2-5 sequences).
VDIV_STEPS = [
    500e-6, 1e-3, 2e-3, 5e-3, 10e-3, 20e-3, 50e-3, 100e-3, 200e-3, 500e-3,
    1, 2, 5, 10,
]
TDIV_STEPS = [
    1e-9, 2e-9, 5e-9, 10e-9, 20e-9, 50e-9, 100e-9, 200e-9, 500e-9,
    1e-6, 2e-6, 5e-6, 10e-6, 20e-6, 50e-6, 100e-6, 200e-6, 500e-6,
    1e-3, 2e-3, 5e-3, 10e-3, 20e-3, 50e-3, 100e-3, 200e-3, 500e-3,
    1, 2, 5, 10, 20, 50, 100,
]


class ScopeError(Exception):
    pass


def _num(s: str) -> float | None:
    try:
        return float(s)
    except (TypeError, ValueError):
        return None


class Scope:
    def __init__(self, host: str, port: int = 5025, timeout: float = 5.0):
        self.host = host
        self.port = port
        self.timeout = timeout
        self._sock: socket.socket | None = None
        self._lock = threading.Lock()
        self._sparsing: int | None = None

    # ---------------------------------------------------------------- transport
    def _connect(self) -> socket.socket:
        if self._sock is None:
            s = socket.create_connection((self.host, self.port), timeout=self.timeout)
            s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            self._sock = s
            self._sparsing = None
            self._send_raw("CHDR OFF")
        return self._sock

    def _close(self) -> None:
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
        self._sock = None

    def _send_raw(self, cmd: str) -> None:
        assert self._sock is not None
        self._sock.sendall((cmd + "\n").encode("ascii"))
        if "?" not in cmd:
            # Firmware quirk (1.3.27): if the next command lands in the same
            # read, the parser takes the rest of the buffer as the argument
            # ("TDIV 1E-3\n*OPC?" -> unparsable -> silently 1 ns/div). Queries
            # are naturally paced by waiting for the reply; set-commands are not.
            time.sleep(SET_GAP)

    def _drain(self) -> None:
        """Discard any stale bytes left in the socket (e.g. trailing newlines)."""
        s = self._sock
        assert s is not None
        s.setblocking(False)
        try:
            while True:
                if not s.recv(65536):
                    break
        except (BlockingIOError, InterruptedError):
            pass
        finally:
            s.setblocking(True)
            s.settimeout(self.timeout)

    def _recv_exact(self, n: int) -> bytes:
        buf = bytearray()
        while len(buf) < n:
            chunk = self._sock.recv(min(n - len(buf), 1 << 20))
            if not chunk:
                raise ConnectionError("connection closed by instrument")
            buf += chunk
        return bytes(buf)

    def _recv_line(self) -> bytes:
        # Leading bare newlines are leftovers from binary replies (WF? ends
        # with "\n\n", SCDP with one extra byte) that arrived after _drain().
        buf = bytearray()
        while True:
            chunk = self._sock.recv(65536)
            if not chunk:
                raise ConnectionError("connection closed by instrument")
            buf += chunk
            buf = bytearray(buf.lstrip(b"\n"))
            if buf.endswith(b"\n"):
                return bytes(buf)

    def _with_retry(self, fn):
        with self._lock:
            last: Exception | None = None
            for _ in range(2):
                try:
                    self._connect()
                    self._drain()
                    return fn()
                except (OSError, ConnectionError) as e:
                    last = e
                    self._close()
            raise ScopeError(f"scope {self.host}:{self.port} unreachable: {last}")

    # ----------------------------------------------------------------- basic IO
    def write(self, cmd: str) -> None:
        self._with_retry(lambda: self._send_raw(cmd))

    def query(self, cmd: str) -> str:
        def run():
            self._send_raw(cmd)
            return self._recv_line().decode("ascii", "replace").strip()
        return self._with_retry(run)

    def query_many(self, cmds: list[str]) -> list[str]:
        """Several queries in one lock/connection round."""
        def run():
            out = []
            for c in cmds:
                self._send_raw(c)
                out.append(self._recv_line().decode("ascii", "replace").strip())
            return out
        return self._with_retry(run)

    def raw(self, cmd: str, timeout: float = 2.0) -> str:
        """Console: send arbitrary SCPI, return whatever comes back (text)."""
        def run():
            self._sparsing = None  # console may have changed WFSU
            self._send_raw(cmd)
            if "?" not in cmd:
                return ""
            self._sock.settimeout(timeout)
            try:
                data = self._recv_line()
            except socket.timeout:
                data = b""
            finally:
                self._sock.settimeout(self.timeout)
            return data.decode("latin-1").strip()
        return self._with_retry(run)

    def _read_block(self) -> bytes:
        """Read an IEEE-488.2 definite-length block: <prefix>#<n><len><data>\\n\\n."""
        head = bytearray()
        while not head.endswith(b"#"):
            b = self._sock.recv(1)
            if not b:
                raise ConnectionError("connection closed by instrument")
            head += b
            if len(head) > 64:
                raise ScopeError(f"bad block header: {bytes(head)!r}")
        ndig = int(self._recv_exact(1))
        length = int(self._recv_exact(ndig))
        data = self._recv_exact(length)
        return data

    # ------------------------------------------------------------------ screen
    def screenshot_bmp(self) -> bytes:
        def run():
            self._send_raw("SCDP")
            head = self._recv_exact(6)
            if head[:2] != b"BM":
                raise ScopeError(f"unexpected SCDP header {head!r}")
            size = int.from_bytes(head[2:6], "little")
            return head + self._recv_exact(size - 6)
        return self._with_retry(run)

    def screenshot_png(self) -> bytes:
        bmp = self.screenshot_bmp()
        im = Image.open(io.BytesIO(bmp)).convert("RGB")
        out = io.BytesIO()
        im.save(out, "PNG", optimize=False, compress_level=3)
        return out.getvalue()

    # ------------------------------------------------------------------- state
    def idn(self) -> str:
        return self.query("*IDN?")

    def state(self) -> dict:
        ch_cmds = []
        for ch in CHANNELS:
            ch_cmds += [f"{ch}:TRA?", f"{ch}:VDIV?", f"{ch}:OFST?", f"{ch}:CPL?",
                        f"{ch}:ATTN?", f"{ch}:BWL?", f"{ch}:UNIT?"]
        g_cmds = ["TDIV?", "TRDL?", "SARA?", "MSIZ?", "ACQW?", "TRMD?", "SAST?", "TRSE?"]
        r = self.query_many(ch_cmds + g_cmds)
        chans = {}
        for i, ch in enumerate(CHANNELS):
            tra, vdiv, ofst, cpl, attn, bwl, unit = r[i * 7:(i + 1) * 7]
            chans[ch] = {
                "on": tra == "ON", "vdiv": _num(vdiv), "ofst": _num(ofst),
                "cpl": cpl, "attn": _num(attn), "bwl": bwl == "ON", "unit": unit,
            }
        tdiv, trdl, sara, msiz, acqw, trmd, sast, trse = r[len(ch_cmds):]
        trse_parts = trse.split(",")
        trig = {"type": trse_parts[0] if trse_parts else "",
                "source": "", "mode": trmd, "status": sast}
        if "SR" in trse_parts:
            trig["source"] = trse_parts[trse_parts.index("SR") + 1]
        src = trig["source"]
        if src in CHANNELS or src in ("EX", "EX5"):
            lv, sl = self.query_many([f"{src}:TRLV?", f"{src}:TRSL?"])
            trig["level"] = _num(lv)
            trig["slope"] = sl
        return {
            "channels": chans,
            "timebase": {"tdiv": _num(tdiv), "delay": _num(trdl), "sara": _num(sara),
                         "msiz": msiz, "acqw": acqw},
            "trigger": trig,
        }

    def measure(self, ch: str) -> dict:
        txt = self.query(f"{ch}:PAVA? ALL")
        parts = txt.split(",")
        out = {}
        for k, v in zip(parts[0::2], parts[1::2]):
            out[k] = _num(v)  # '****' -> None
        return out

    # ---------------------------------------------------------------- waveform
    def waveform(self, ch: str, max_points: int | None = None) -> dict:
        """Fetch one channel's displayed waveform.

        If max_points is set and the record is longer, ask the scope to decimate
        (WFSU SP) so we don't haul megabytes over the network every frame.
        Returns dict(t0, dt, volts: np.ndarray).
        """
        def run():
            vals = []
            for c in (f"{ch}:VDIV?", f"{ch}:OFST?", "TDIV?", "TRDL?", "SARA?", f"SANU? {ch}"):
                self._send_raw(c)
                vals.append(float(self._recv_line()))
            vdiv, ofst, tdiv, trdl, sara, sanu = vals
            # Firmware only honours SP (sparsing) when NP is non-zero.
            setup = "SP,0,NP,0,FP,0"
            if max_points and sanu > max_points:
                sp = int(math.ceil(sanu / max_points))
                setup = f"SP,{sp},NP,{int(math.ceil(sanu / sp))},FP,0"
            if setup != self._sparsing:
                self._send_raw(f"WFSU {setup}")
                self._sparsing = setup
            self._send_raw(f"{ch}:WF? DAT2")
            data = self._read_block()
            return vdiv, ofst, tdiv, trdl, sara, sanu, data

        vdiv, ofst, tdiv, trdl, sara, sanu, data = self._with_retry(run)
        codes = np.frombuffer(data, dtype=np.int8).astype(np.float64)
        volts = np.round(codes * (vdiv / CODES_PER_DIV) - ofst, 7)
        # Derive the step from what actually arrived, not from what we asked for.
        sp = max(1, round(sanu / len(codes))) if len(codes) else 1
        dt = sp / sara if sara else 0.0
        t0 = -trdl - tdiv * HDIVS / 2
        return {"t0": t0, "dt": dt, "volts": volts, "vdiv": vdiv, "ofst": ofst,
                "tdiv": tdiv, "sparsing": sp}

    # ---------------------------------------------------------------- controls
    @staticmethod
    def _n(v) -> str:
        return f"{float(v):.6g}"

    def control(self, action: str, ch: str | None = None, value=None) -> None:
        """Whitelisted set-commands used by the UI."""
        if ch is not None and ch not in CHANNELS:
            raise ValueError(f"bad channel {ch}")
        v = value
        cmds: list[str]
        if action == "run":
            mode = str(v or "AUTO").upper()
            if mode not in ("AUTO", "NORM"):
                raise ValueError("mode must be AUTO or NORM")
            cmds = [f"TRMD {mode}"]
        elif action == "stop":
            cmds = ["STOP"]
        elif action == "single":
            cmds = ["TRMD SINGLE"]
        elif action == "autoset":
            cmds = ["ASET"]
        elif action == "trace":
            cmds = [f"{ch}:TRA {'ON' if v else 'OFF'}"]
        elif action == "vdiv":
            cmds = [f"{ch}:VDIV {self._n(v)}"]
        elif action == "ofst":
            cmds = [f"{ch}:OFST {self._n(v)}"]
        elif action == "cpl":
            if v not in ("D1M", "A1M", "GND"):
                raise ValueError("cpl must be D1M/A1M/GND")
            cmds = [f"{ch}:CPL {v}"]
        elif action == "attn":
            if float(v) not in (0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000):
                raise ValueError("bad probe attenuation")
            cmds = [f"{ch}:ATTN {float(v):g}"]
        elif action == "bwl":
            cmds = [f"{ch}:BWL {'ON' if v else 'OFF'}"]
        elif action == "tdiv":
            cmds = [f"TDIV {self._n(v)}"]
        elif action == "delay":
            cmds = [f"TRDL {self._n(v)}"]
        elif action == "trig_source":
            if v not in CHANNELS + ("EX", "EX5", "LINE"):
                raise ValueError("bad trigger source")
            cmds = [f"TRSE EDGE,SR,{v},HT,OFF"]
        elif action == "trig_level":
            src = ch or "C1"
            cmds = [f"{src}:TRLV {self._n(v)}"]
        elif action == "trig_slope":
            if v not in ("POS", "NEG", "WINDOW"):
                raise ValueError("bad slope")
            cmds = [f"{ch or 'C1'}:TRSL {v}"]
        elif action == "trig_50":
            cmds = ["SET50"]
        else:
            raise ValueError(f"unknown action {action}")

        def run():
            for c in cmds:
                self._send_raw(c)
            # *OPC? makes the call synchronous so the next poll sees new state
            self._send_raw("*OPC?")
            self._recv_line()
        self._with_retry(run)


class TTLCache:
    """Tiny shared cache so N browser tabs don't multiply scope traffic."""

    def __init__(self):
        self._d: dict = {}
        self._lock = threading.Lock()

    def get(self, key, ttl: float, fn):
        now = time.monotonic()
        with self._lock:
            hit = self._d.get(key)
            if hit and now - hit[0] < ttl:
                return hit[1]
        val = fn()
        with self._lock:
            self._d[key] = (time.monotonic(), val)
        return val

    def clear(self):
        with self._lock:
            self._d.clear()
