"""Minimal SDS1000X-E SCPI simulator for UI development.

The real SDS1202X-E crashes its LAN service after ~100 rapid setting
changes, so develop against this and verify on hardware sparingly.

    python -m tools.fake_scope [port]        # default 5025 on 127.0.0.1
    SCOPE_HOST=127.0.0.1 uvicorn app.main:app

It remembers anything set as "<HDR> <value>" and answers "<HDR>?" with it;
waveforms are a sine per channel, SCDP is a blank BMP, PNSU? a tiny XML.
"""
from __future__ import annotations

import math
import socket
import struct
import sys
import threading
import time

STATE: dict[str, str] = {
    "*IDN": "Siglent Technologies,SDS1202X-E,FAKE000000001,1.3.27",
    "C1:TRA": "ON", "C2:TRA": "ON", "C1:VDIV": "2.00E-01", "C2:VDIV": "5.00E-01",
    "C1:OFST": "0.00E+00", "C2:OFST": "0.00E+00", "C1:CPL": "D1M", "C2:CPL": "D1M",
    "C1:ATTN": "1", "C2:ATTN": "10", "C1:BWL": "OFF", "C2:BWL": "OFF", "C1:UNIT": "V", "C2:UNIT": "V",
    "C1:INVS": "OFF", "C2:INVS": "OFF", "C1:SKEW": "0.00E+00S", "C2:SKEW": "0.00E+00S",
    "TDIV": "5.00E-07", "TRDL": "0.00E+00", "SARA": "5.00E+08", "MSIZ": "700K", "ACQW": "SAMPLING",
    "AVGA": "16", "SXSA": "ON", "XYDS": "OFF", "TRMD": "AUTO", "SAST": "Trig'd",
    "TRSE": "EDGE,SR,C1,HT,OFF", "C1:TRLV": "1.00E-02", "C2:TRLV": "0.00E+00", "C1:TRSL": "POS",
    "C2:TRSL": "POS", "C1:TRCP": "DC", "C2:TRCP": "DC", "EX:TRCP": "DC", "EX5:TRCP": "DC",
    "C1:TRLV2": "1.00E-01", "C2:TRLV2": "1.00E-01", "TRWI": "0.00E+00", "HMAG": "5.00E-07",
    "HPOS": "0.00E+00", "PASTAT": "OFF", "CYMT": "1.00E+06Hz", "CRMS": "OFF", "CRTY": "X",
    "DEF": "EQN,'C1+C2'", "MTVD": "1.00E+01", "MTVP": "0", "MATH:INVS": "OFF", "FFTW": "HANN",
    "FFTU": "DBVRMS", "FFTS": "2.00E+01dBV", "FFTC": "0.0Hz", "FFTP": "-4.00E+01V",
    "FFTT": "25.00MHz", "FFTF": "OFF", "PESU": "OFF", "DTJN": "OFF", "GRDS": "FULL",
    "INTS": "TRACE,50,GRID,15", "MENU": "ON", "HSMD": "OFF", "HSLST": "OFF", "FRAM": "0",
    "PFEN": "OFF", "PFSC": "C1", "PF_SET": "XMASK,0.20,YMASK,0.20", "PFOP": "OFF", "PFFS": "OFF",
    "PFBF": "OFF", "PFDS": "OFF", "PFDD": "FAIL,0,PASS,0,TOTAL,0", "REFLA": "REFA", "REFSR": "C1",
    "REFDS": "OFF", "REFSC": "0.00E+00", "REFPO": "0.00E+00", "DCST": "OFF", "BUZZ": "ON",
    "SCSV": "OFF", "COMM_NET": "127,0,0,1", "WFSU": "SP,0,NP,0,FP,0",
}
ALIAS = {"PFST": "PF_SET", "CHDR": "CHDR"}
CUSTOM: list[tuple[str, str]] = []


def _num(s: str) -> float:
    try:
        return float(s.rstrip("VSHzdBV"))
    except ValueError:
        return 0.0


def wave(ch: str) -> bytes:
    n = int(14 * _num(STATE["TDIV"]) * _num(STATE["SARA"])) or 3500
    n = min(n, 14000)
    f = 1e6 if ch == "C1" else 2.5e6
    vdiv = _num(STATE[f"{ch}:VDIV"])
    amp = 0.5 if ch == "C1" else 1.5
    t0 = -7 * _num(STATE["TDIV"])
    dt = 1 / _num(STATE["SARA"])
    codes = bytearray()
    for i in range(n):
        v = amp * math.sin(2 * math.pi * f * (t0 + i * dt)) + 0.01 * math.sin(i * 1.7)
        c = max(-127, min(127, int(round((v + _num(STATE[f"{ch}:OFST"])) / vdiv * 25))))
        codes.append(c & 0xFF)
    return bytes(codes)


def bmp() -> bytes:
    w, h = 800, 480
    row = b"\x00\x18" * w
    pix = row * h
    head = b"BM" + struct.pack("<IHHI", 66 + len(pix), 0, 0, 66)
    dib = struct.pack("<IiiHHIIiiII", 40, w, -h, 1, 16, 3, len(pix), 2835, 2835, 0, 0)
    masks = struct.pack("<III", 0xF800, 0x07E0, 0x001F)
    return head + dib + masks + pix


def block(prefix: bytes, data: bytes) -> bytes:
    return prefix + b"#9" + f"{len(data):09d}".encode() + data + b"\n\n"


def handle(cmd: str) -> bytes | None:
    cmd = cmd.strip()
    if not cmd:
        return None
    up = cmd.upper()
    if up == "SCDP":
        return bmp()
    if (":PAVA?" in up or ":WF?" in up) and up[:2] in ("C1", "C2"):
        STATE[f"{up[:2]}:TRA"] = "ON"  # real fw 1.3.27 does this too
    if up.endswith(":WF? DAT2"):
        ch = up.split(":")[0]
        if ch == "MATH":
            return block(b"", bytes((int(30 * math.sin(i / 20)) & 0xFF) for i in range(700)))
        return block(b"DAT2,", wave(ch))
    if up.startswith("PNSU?"):
        return block(b"", b'<?xml version="1.0"?><setup fake="1"/>')
    if up.startswith("PNSU "):
        return None
    if up.startswith("SANU?"):
        ch = up.split()[1]
        return f"{len(wave(ch)):.2E}\n".encode()
    if up.startswith("PAVA? CUST"):
        i = int(up[-1])
        if i <= len(CUSTOM):
            p, src = CUSTOM[i - 1]
            return f"CUST{i}:{src},{p},1.000000E+06\n".encode()
        return f"CUST{i}:C1,FREQ,****\n".encode()
    if up.startswith("PAVA? STAT"):
        return f"STAT{up[-1]}:OFF\n".encode()
    if up.endswith(":PAVA? ALL"):
        return (b"MAX,5.2E-01,MIN,-5.1E-01,PKPK,1.03E+00,TOP,5.0E-01,BASE,-5.0E-01,AMPL,1.0E+00,"
                b"MEAN,4.0E-03,RMS,3.6E-01,PER,1.0E-06,FREQ,1.000000E+06,RISE,2.9E-07,FALL,2.9E-07,"
                b"DUTY,5.0E+01\n")
    if ":MEAD?" in up:
        return f"{up.split()[-1]},1.250000E-07\n".encode()
    if ":CRVA?" in up:
        return b"CRVA OFF\n" if STATE["CRMS"] == "OFF" else f"{up.split()[-1]},1.0E-06,1.0E+06,0,1.0E-06\n".encode()
    if up == "*OPC?":
        return b"1\n"
    if up.startswith("PACU "):
        p, src = cmd.split(None, 1)[1].split(",")
        CUSTOM.append((p.strip(), src.strip()))
        del CUSTOM[:-5]
        return None
    if up == "PACL":
        CUSTOM.clear()
        return None
    if up.endswith("?") or "? " in up:
        key = up.split("?")[0].strip()
        key = ALIAS.get(key, key)
        if key in STATE:
            return (STATE[key] + "\n").encode()
        return None   # unknown query: real scope stays silent too
    head, _, val = cmd.partition(" ")
    key = ALIAS.get(head.upper(), head.upper())
    if key == "INTS":
        k, v = val.split(",")[:2]
        cur = dict(zip(STATE["INTS"].split(",")[0::2], STATE["INTS"].split(",")[1::2]))
        cur[k.upper()] = v
        STATE["INTS"] = f"TRACE,{cur['TRACE']},GRID,{cur['GRID']}"
    elif key == "PF_SET":
        k, v = val.split(",")[:2]
        cur = dict(zip(STATE["PF_SET"].split(",")[0::2], STATE["PF_SET"].split(",")[1::2]))
        cur[k.upper()] = f"{float(v):.2f}"
        STATE["PF_SET"] = f"XMASK,{cur['XMASK']},YMASK,{cur['YMASK']}"
    elif key in STATE or ":" in key:
        STATE[key] = val
    return None


def serve(conn: socket.socket) -> None:
    buf = b""
    with conn:
        while True:
            d = conn.recv(65536)
            if not d:
                return
            buf += d
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                rep = handle(line.decode("latin-1"))
                if rep:
                    conn.sendall(rep)


def main() -> None:
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 5025
    srv = socket.create_server(("127.0.0.1", port))
    print(f"fake SDS on 127.0.0.1:{port}")
    while True:
        c, _ = srv.accept()
        threading.Thread(target=serve, args=(c,), daemon=True).start()


if __name__ == "__main__":
    main()
