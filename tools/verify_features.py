"""Verify every writable Setting in app.features against a real scope.

For each setting: read original -> write test value(s) -> read back ->
restore original -> read back. Stops at the first sign of a hung scope.

    python -m tools.verify_features 192.168.100.26 [setting_id ...]

Only documented commands are sent; still, it changes the scope state for a
moment, so don't run it while someone is measuring.
"""
from __future__ import annotations

import sys
import time

from app.features import SETTINGS, parse_num
from app.scope import Scope

# Test values for settings where "another option" isn't obvious or safe.
TEST_VALUES = {
    "C1.skew": [5e-9], "C2.skew": [-5e-9],
    "hmag": [2e-7], "hpos": [1e-7],
    "C1.trlv2": [0.1], "C2.trlv2": [0.1], "trwi": [0.2],
    "mtvd": [2.0], "mtvp": [50],
    "ffts": [10], "fftc": [1e6], "fftp": [-20],
    "ints.trace": [70], "ints.grid": [30],
    "pf.x": [0.4], "pf.y": [0.4],
    "refsc": [0.5], "refpo": [0.2],
}
# Need other state first / have side effects we don't want in a sweep.
SKIP = {
    "fram": "frame count depends on what was captured",
}


def close(a, b) -> bool:
    if isinstance(a, float) or isinstance(b, float):
        try:
            return abs(float(a) - float(b)) <= max(1e-12, abs(float(b)) * 0.02)
        except (TypeError, ValueError):
            return False
    return str(a) == str(b)


GAP = 0.15  # pause after each write; --gap=0.6 to go easy on the scope


def main() -> int:
    global GAP
    args = sys.argv[1:]
    for a in [a for a in args if a.startswith("--gap=")]:
        GAP = float(a.split("=", 1)[1])
        args.remove(a)
    host = args[0]
    only = set(args[1:])
    sc = Scope(host)

    def alive() -> bool:
        try:
            return sc.query("*IDN?").startswith("Siglent")
        except Exception:
            return False

    ok = bad = 0
    ctx = None          # (requires tuple, saved reply) of the mode we entered

    def leave():
        nonlocal ctx
        if ctx:
            (q, enter, label), saved = ctx
            sc.write(f"{enter.split()[0]} {saved}")
            time.sleep(GAP)
            print(f"  (left «{label}»: {q} -> {sc.query(q)})")
        ctx = None

    for s in SETTINGS.values():
        if only and s.id not in only:
            continue
        # Enter the mode this setting needs (FFT, mask test, history...) once
        # per run of settings sharing it; restore when leaving.
        if (ctx[0] if ctx else None) != s.requires:
            leave()
            if s.requires:
                q, enter, label = s.requires
                if enter is None:
                    print(f"  skip {s.id:12} (needs {label})")
                    continue
                ctx = (s.requires, sc.query(q))
                sc.write(enter)
                time.sleep(GAP * 2)
        if s.set is None:
            r = sc.query(s.query)
            print(f"  ro   {s.id:12} = {s.decode(r)!r}")
            continue
        if s.id in SKIP and not only:
            print(f"  skip {s.id:12} ({SKIP[s.id]})")
            continue
        orig_raw = sc.query(s.query)
        orig = s.decode(orig_raw)
        if s.id in TEST_VALUES:
            tests = TEST_VALUES[s.id]
        elif s.kind == "bool":
            tests = [not orig]
        elif s.kind == "enum":
            tests = [o[0] for o in s.options if str(o[0]) != str(orig)]
        else:
            print(f"  ??   {s.id:12} no test value"); continue
        for tv in tests:
            sc.write(s.encode(tv))
            time.sleep(GAP)
            got = s.decode(sc.query(s.query))
            good = close(got, tv)
            ok += good
            bad += not good
            print(f"  {'ok ' if good else 'BAD'}  {s.id:12} {s.encode(tv)!r:34} -> {got!r}")
        if orig is not None:
            sc.write(s.encode(orig))
            time.sleep(GAP)
            back = s.decode(sc.query(s.query))
            if not close(back, orig):
                print(f"  !!   {s.id:12} restore failed: wanted {orig!r}, got {back!r}")
                bad += 1
        if not alive():
            print(f"  !!!  scope stopped answering after {s.id}")
            return 2
    leave()
    print(f"\n{ok} ok, {bad} bad")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
