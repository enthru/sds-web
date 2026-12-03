"""SCPI driver for Siglent SDS1000X-E series (tested on SDS1202X-E fw 1.3.27).

Talks raw SCPI over TCP port 5025. One connection, serialized by a lock;
reconnects transparently on any socket error.
"""
from __future__ import annotations

import io
import logging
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
SLOW_PER_CH = ("VDIV?", "OFST?", "CPL?", "ATTN?", "BWL?", "UNIT?", "INVS?")
SLOW_CH_CMDS = [f"{ch}:{c}" for ch in CHANNELS for c in SLOW_PER_CH]
SLOW_G_CMDS = ["TDIV?", "TRDL?", "SARA?", "MSIZ?", "ACQW?", "TRSE?", "SXSA?"]

log = logging.getLogger("sds")

ACQ_MODES = ("SAMPLING", "PEAK_DETECT", "AVERAGE", "HIGH_RES")
AVG_COUNTS = (4, 16, 32, 64, 128, 256, 512, 1024)
MSIZ_TWO_CH = ["7K", "70K", "700K", "7M"]
MSIZ_ONE_CH = ["14K", "140K", "1.4M", "14M"]

SET_GAP = 0.06  # seconds between a set-command and whatever follows
WF_PARAMS_TTL = 0.5  # s to reuse a channel's VDIV/OFST/TDIV/... between frames
STATE_SLOW_TTL = 3.0  # s to reuse settings in state() that only change when set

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


class ScopeOffline(ScopeError):
    """Scope is known to be unreachable; raised without touching the network."""


def _num(s: str) -> float | None:
    try:
        return float(s)
    except (TypeError, ValueError):
        return None


class Scope:
    # Reconnect backoff while the scope is off: 1, 2, 4, 5, 5... seconds.
    BACKOFF_MIN = 1.0
    BACKOFF_MAX = 5.0

    def __init__(self, host: str, port: int = 5025, timeout: float = 5.0,
                 connect_timeout: float = 1.5):
        self.host = host
        self.port = port
        self.timeout = timeout
        self.connect_timeout = connect_timeout
        self._sock: socket.socket | None = None
        self._lock = threading.Lock()
        self._sparsing: str | None = None
        self._averages = 16  # last AVERAGE count seen in ACQW? (see state())
        self._slow: tuple | None = None  # (monotonic, parsed slow part of state())
        self._wf_params: dict = {}  # ch -> (monotonic, [vdiv, ofst, tdiv, trdl, sara, sanu])
        self.online: bool | None = None  # None = not tried yet
        self.last_error: str | None = None
        self._backoff = 0.0
        self._retry_at = 0.0
        self._last_use = 0.0
        threading.Thread(target=self._idle_closer, daemon=True, name="scope-idle").start()

    # The scope serves exactly one SCPI client. Hold the socket only while
    # someone is actually polling, so EasyScopeX/scripts can get in otherwise.
    IDLE_CLOSE = 20.0

    def _idle_closer(self) -> None:
        while True:
            time.sleep(5)
            if self._sock is None or time.monotonic() - self._last_use < self.IDLE_CLOSE:
                continue
            if self._lock.acquire(blocking=False):
                try:
                    if self._sock is not None and time.monotonic() - self._last_use >= self.IDLE_CLOSE:
                        self._close()
                        log.info("scope idle for %.0fs, connection released", self.IDLE_CLOSE)
                finally:
                    self._lock.release()

    # ---------------------------------------------------------------- transport
    def _connect(self) -> socket.socket:
        if self._sock is None:
            s = socket.create_connection((self.host, self.port), timeout=self.connect_timeout)
            s.settimeout(self.timeout)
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
            if not cmd.startswith("WFSU"):
                self._wf_params.clear()  # any setting may change scaling
                self._slow = None        # ...and what state() reports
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

    def _mark_online(self) -> None:
        if self.online is not True:
            log.info("scope %s:%d online", self.host, self.port)
        self.online, self.last_error, self._backoff = True, None, 0.0

    def _mark_offline(self, err: Exception) -> None:
        if self.online is not False:
            log.warning("scope %s:%d offline: %s (retrying every <=%.0fs, quietly)",
                        self.host, self.port, err, self.BACKOFF_MAX)
        self.online, self.last_error = False, str(err)
        self._backoff = min(max(self._backoff * 2, self.BACKOFF_MIN), self.BACKOFF_MAX)
        self._retry_at = time.monotonic() + self._backoff

    def _alive(self) -> bool:
        """Fresh connection + *IDN?. Caller holds the lock."""
        try:
            self._connect()
            self._send_raw("*IDN?")
            ok = self._recv_line().startswith(b"Siglent")
            if ok:
                self._last_use = time.monotonic()
            return ok
        except (OSError, ConnectionError):
            self._close()
            return False

    def _with_retry(self, fn):
        with self._lock:
            if self._sock is None and time.monotonic() < self._retry_at:
                raise ScopeOffline(f"scope {self.host}:{self.port} offline: {self.last_error}")
            last: Exception | None = None
            for attempt in range(2):
                fresh = self._sock is None
                try:
                    self._connect()
                    self._drain()
                    result = fn()
                    self._last_use = time.monotonic()
                    self._mark_online()
                    return result
                except socket.timeout as e:
                    # A command the scope doesn't answer (or answers in binary
                    # without a newline) must not take the whole scope offline,
                    # and must not be re-sent. Resync on a fresh socket and
                    # check the scope is still there.
                    self._close()
                    if self._alive():
                        raise ScopeError(f"no reply from scope: {e or 'timeout'}") from None
                    last = e
                    break
                except (OSError, ConnectionError) as e:
                    last = e
                    self._close()
                    # A failed fresh connect means the scope is gone: don't retry
                    # now. A broken old socket deserves one reconnect attempt.
                    if fresh or attempt:
                        break
            self._mark_offline(last)
            raise ScopeOffline(f"scope {self.host}:{self.port} offline: {last}")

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

    def write_many(self, cmds: list[str], gap: float = 0.4) -> None:
        """Set-commands with a generous pause after each. This firmware drops
        or delays settings that arrive too fast (mask test, FFT screen mode
        were ignored at 0.15 s spacing, applied at 0.6 s)."""
        def run():
            for c in cmds:
                self._send_raw(c)
                time.sleep(gap)
        self._with_retry(run)

    def query_safe(self, cmd: str):
        """Like query(), but a query the scope doesn't answer gives None
        instead of an error. Offline still raises."""
        try:
            return self.query(cmd)
        except ScopeOffline:
            raise
        except ScopeError:
            return None

    def query_block(self, cmd: str, timeout: float = 10.0) -> bytes:
        """Query returning a definite-length block (#9<len><data>)."""
        def run():
            self._send_raw(cmd)
            self._sock.settimeout(timeout)
            try:
                return self._read_block()
            finally:
                self._sock.settimeout(self.timeout)
        return self._with_retry(run)

    def write_block(self, header: str, data: bytes, gap: float = 1.0) -> None:
        """Send '<header> #9<len><data>' (e.g. PNSU with a saved setup)."""
        def run():
            self._sock.sendall(f"{header} #9{len(data):09d}".encode("ascii") + data + b"\n")
            time.sleep(gap)
        self._with_retry(run)

    def raw(self, cmd: str, timeout: float = 2.0) -> str:
        """Console: send arbitrary SCPI, return whatever comes back (text)."""
        def run():
            self._sparsing = None  # console may have changed WFSU
            self._wf_params.clear()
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
        """Scope settings for the UI.

        The scope answers one query at a time (5-190 ms each) and the live view
        competes for the same link, so only what changes on its own is asked
        every call: channel on/off, trigger mode and status. The rest is kept
        for STATE_SLOW_TTL; any set-command we send drops it at once (see
        _send_raw), so only front-panel changes show up late.
        """
        fast = [f"{ch}:TRA?" for ch in CHANNELS] + ["TRMD?", "SAST?"]

        def run():
            # Decide under the connection lock: a control that ran while we
            # waited for it has dropped self._slow, and we must see that.
            hit = self._slow
            need = hit is None or time.monotonic() - hit[0] > STATE_SLOW_TTL
            out = []
            for c in fast + (SLOW_CH_CMDS + SLOW_G_CMDS if need else []):
                self._send_raw(c)
                out.append(self._recv_line().decode("ascii", "replace").strip())
            return hit, need, out
        hit, need_slow, r = self._with_retry(run)
        tras, (trmd, sast) = r[:len(CHANNELS)], r[len(CHANNELS):len(fast)]
        if need_slow:
            slow = self._parse_slow(r[len(fast):])
            self._slow = (time.monotonic(), slow)
        else:
            slow = hit[1]

        chans = {ch: {"on": tra == "ON", **slow["channels"][ch]}
                 for ch, tra in zip(CHANNELS, tras)}
        n_on = sum(c["on"] for c in chans.values())
        acq = dict(slow["acquire"])
        # Depth doubles when a single channel gets the whole ADC.
        acq["msiz_options"] = MSIZ_ONE_CH if n_on == 1 else MSIZ_TWO_CH
        trig = dict(slow["trigger"], mode=trmd, status=sast)
        return {"channels": chans, "timebase": slow["timebase"], "acquire": acq, "trigger": trig}

    def _parse_slow(self, r: list[str]) -> dict:
        k = len(SLOW_PER_CH)
        chans = {}
        for i, ch in enumerate(CHANNELS):
            vdiv, ofst, cpl, attn, bwl, unit, invs = r[i * k:(i + 1) * k]
            chans[ch] = {
                "vdiv": _num(vdiv), "ofst": _num(ofst), "cpl": cpl, "attn": _num(attn),
                "bwl": bwl == "ON", "unit": unit, "invert": invs == "ON",
            }
        tdiv, trdl, sara, msiz, acqw, trse, sxsa = r[len(SLOW_CH_CMDS):]
        # Never poll AVGA?: on fw 1.3.27 the query itself switches acquisition
        # to AVERAGE. In average mode ACQW? carries the count ("AVERAGE,16");
        # otherwise show the last one seen.
        acqw_parts = acqw.split(",")
        if len(acqw_parts) > 1 and _num(acqw_parts[1]):
            self._averages = int(_num(acqw_parts[1]))
        acq = {
            "mode": acqw_parts[0],          # SAMPLING / PEAK_DETECT / AVERAGE / HIGH_RES
            "averages": self._averages,
            "msiz": msiz,
            "sinx": sxsa == "ON",
        }
        trse_parts = trse.split(",")
        trig = {"type": trse_parts[0] if trse_parts else "", "source": ""}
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
            "acquire": acq,
            "trigger": trig,
        }

    def measure(self, ch: str) -> dict:
        # Firmware quirk: any Cx:PAVA? switches a hidden channel back on. The UI
        # polls by its last known state, so a channel just switched off would
        # pop right back. Check TRA? under the same lock and skip if it's off.
        def run():
            self._send_raw(f"{ch}:TRA?")
            if self._recv_line().decode("ascii", "replace").strip() != "ON":
                return ""
            self._send_raw(f"{ch}:PAVA? ALL")
            return self._recv_line().decode("ascii", "replace").strip()
        txt = self._with_retry(run)
        if not txt:
            return {}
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
        Returns dict(t0, dt, volts: np.ndarray), or None if the channel is off.
        """
        def run():
            # Like PAVA?, WF? switches a hidden channel back on (fw 1.3.27).
            self._send_raw(f"{ch}:TRA?")
            if self._recv_line().decode("ascii", "replace").strip() != "ON":
                return None
            # Scaling changes rarely but costs 6 round trips (~100 ms) per
            # frame, so reuse it briefly. Our own controls and the console
            # drop it at once; a front-panel change shows within WF_PARAMS_TTL.
            hit = self._wf_params.get(ch)
            if hit and time.monotonic() - hit[0] < WF_PARAMS_TTL:
                vals = hit[1]
            else:
                vals = []
                for c in (f"{ch}:VDIV?", f"{ch}:OFST?", "TDIV?", "TRDL?", "SARA?", f"SANU? {ch}"):
                    self._send_raw(c)
                    vals.append(float(self._recv_line()))
                self._wf_params[ch] = (time.monotonic(), vals)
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

        got = self._with_retry(run)
        if got is None:
            return None
        vdiv, ofst, tdiv, trdl, sara, sanu, data = got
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
        elif action == "invert":
            cmds = [f"{ch}:INVS {'ON' if v else 'OFF'}"]
        elif action == "acq_mode":
            if v not in ACQ_MODES:
                raise ValueError(f"mode must be one of {ACQ_MODES}")
            cmds = [f"ACQW {v}"]
        elif action == "averages":
            if int(v) not in AVG_COUNTS:
                raise ValueError(f"averages must be one of {AVG_COUNTS}")
            cmds = [f"AVGA {int(v)}"]
        elif action == "msiz":
            if v not in MSIZ_ONE_CH + MSIZ_TWO_CH:
                raise ValueError("bad memory depth")
            cmds = [f"MSIZ {v}"]
        elif action == "sinx":
            cmds = [f"SXSA {'ON' if v else 'OFF'}"]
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
        self._gen = 0
        self._lock = threading.Lock()

    def get(self, key, ttl: float, fn):
        now = time.monotonic()
        with self._lock:
            hit = self._d.get(key)
            if hit and now - hit[0] < ttl:
                return hit[1]
            gen = self._gen
        val = fn()
        with self._lock:
            # A clear() while fn ran means val may predate a setting change:
            # hand it to this caller but don't serve it to the next one.
            if gen == self._gen:
                self._d[key] = (time.monotonic(), val)
        return val

    def clear(self):
        with self._lock:
            self._d.clear()
            self._gen += 1
