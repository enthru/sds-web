"""REST endpoints for the feature registry (app.features)."""
from __future__ import annotations

import re
import threading
import time

import numpy as np
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel

from . import features as F
from .i18n import lang_of, tr, tr_tree
from .scope import Scope, ScopeError, TTLCache


class SetReq(BaseModel):
    id: str
    value: str | float | int | bool | None = None


class FormReq(BaseModel):
    id: str
    values: dict


class ActReq(BaseModel):
    id: str
    arg: int | float | str | None = None


def make_router(scope: Scope, cache: TTLCache) -> APIRouter:
    r = APIRouter(prefix="/api/features")

    # Write-only forms (decode buses, serial trigger) and things the scope
    # can't report back: remember what we sent, per form (and per bus).
    memory: dict[str, dict] = {}
    mem_lock = threading.Lock()
    delays_installed: list[tuple[str, str]] = []   # (type, pair) from MEAD

    def _settings(group: str):
        return [s for s in F.S if s.group == group]

    def _read_group(group: str) -> dict:
        out: dict = {"settings": {}, "forms": {}, "extra": {}}
        seen: dict[str, str | None] = {}
        for s in _settings(group):
            if s.query not in seen:
                seen[s.query] = scope.query_safe(s.query)
            raw = seen[s.query]
            out["settings"][s.id] = None if raw is None else s.decode(raw)
        for f in F.FORMS:
            if f.group != group:
                continue
            if f.read:
                try:
                    out["forms"][f.id] = f.read(scope.query)
                except (ScopeError, ValueError, IndexError):
                    out["forms"][f.id] = None
            else:
                with mem_lock:
                    out["forms"][f.id] = dict(memory.get(f.id, {})) or None
        extra = out["extra"]
        if group == "measure":
            custom = []
            for i in range(1, 6):
                rep = scope.query_safe(f"PAVA? CUST{i}")
                # 'CUST1:C1,FREQ,1.000000E+06' or 'CUST1:C1,FREQ,****'
                m = re.match(r"CUST\d:(\w+),(\w+),(.*)", rep or "")
                if m:
                    custom.append({"slot": i, "source": m.group(1), "param": m.group(2),
                                   "value": F.parse_num(m.group(3))})
            extra["custom"] = custom
            if out["settings"].get("pastat"):
                stats = []
                for i in range(1, 6):
                    rep = scope.query_safe(f"PAVA? STAT{i}")
                    if rep and not rep.endswith("OFF"):
                        stats.append({"slot": i, "raw": rep.split(":", 1)[-1]})
                extra["stats"] = stats
            delays = []
            for typ, pair in list(delays_installed):
                rep = scope.query_safe(f"{pair}:MEAD? {typ}")
                if rep:
                    delays.append({"type": typ, "pair": pair,
                                   "value": F.parse_num(rep.split(",")[-1])})
            extra["delays"] = delays
        elif group == "cursor":
            if out["settings"].get("crms") not in (None, "OFF"):
                vals = {}
                for ch in F.CH:
                    for mode in ("HREL", "VREL"):
                        rep = scope.query_safe(f"{ch}:CRVA? {mode}")
                        if rep and "OFF" not in rep:
                            vals[f"{ch}.{mode}"] = rep
                extra["values"] = vals
        elif group == "history":
            if out["settings"].get("hsmd"):
                extra["frames"] = out["settings"].get("fram")
        return out

    @r.get("/schema")
    def schema(lang: str = "en"):
        return tr_tree(F.schema(), lang_of(lang))

    @r.get("/group/{group}")
    def group(group: str):
        if group not in dict(F.GROUPS):
            raise HTTPException(404, "no such group")
        return cache.get(("fgroup", group), 0.8, lambda: _read_group(group))

    @r.post("/set")
    def set_(req: SetReq, lang: str = "en"):
        s = F.SETTINGS.get(req.id)
        if not s or s.set is None:
            raise HTTPException(404, "no such writable setting")
        scope.write_many([s.encode(req.value)])
        cache.clear()
        raw = scope.query_safe(s.query)
        got = None if raw is None else s.decode(raw)
        return {"ok": True, "value": got,
                "requires": tr(s.requires[2], lang_of(lang)) if s.requires else None}

    @r.post("/form")
    def form(req: FormReq):
        f = F.FORMS_BY_ID.get(req.id)
        if not f:
            raise HTTPException(404, "no such form")
        with mem_lock:
            merged = {fl.name: fl.default for fl in f.fields}
            merged.update(memory.get(f.id, {}))
        merged.update(f.values(req.values))
        cmds = f.build(merged)
        scope.write_many(cmds, gap=0.4)
        cache.clear()
        if f.write_only or not f.read:
            with mem_lock:
                memory[f.id] = merged
        if f.id == "mead":
            key = (merged["type"], merged["pair"])
            if key not in delays_installed:
                delays_installed.append(key)
                del delays_installed[:-5]
        return {"ok": True, "sent": cmds}

    @r.post("/action")
    def action(req: ActReq):
        a = F.ACTIONS.get(req.id)
        if not a:
            raise HTTPException(404, "no such action")
        arg = req.arg
        if a.arg:
            if arg is None:
                raise HTTPException(400, "argument required")
            x = float(arg)
            if not (a.arg["min"] <= x <= a.arg["max"]):
                raise HTTPException(400, f"argument outside {a.arg['min']}..{a.arg['max']}")
        cmds = a.cmd(arg)
        scope.write_many(cmds, gap=0.8)
        if req.id == "pacl":
            delays_installed.clear()
        cache.clear()
        return {"ok": True, "sent": cmds}

    # ------------------------------------------------------- panel setup file
    @r.get("/setup.xml")
    def setup_download():
        data = scope.query_block("PNSU?", timeout=15)
        name = f'sds-setup-{time.strftime("%Y%m%d-%H%M%S")}.xml'
        return Response(data, media_type="application/xml",
                        headers={"Content-Disposition": f'attachment; filename="{name}"'})

    @r.post("/setup.xml")
    async def setup_upload(request: Request):
        data = await request.body()
        if not data.lstrip().startswith(b"<?xml") or len(data) > 512 * 1024:
            raise HTTPException(400, "expected a setup .xml saved from this page")
        scope.write_block("PNSU", data, gap=2.0)
        cache.clear()
        return {"ok": True, "bytes": len(data)}

    # ----------------------------------------------------------- math trace
    @r.get("/math")
    def math_wave():
        """Math waveform (not FFT) in screen divisions, as the guide says the
        codes already include the math offset."""
        def get():
            data = scope.query_block("MATH:WF? DAT2", timeout=4)
            codes = np.frombuffer(data, dtype=np.uint8).astype(np.int16)
            # Guide: values > 127 minus 255 (sic, not 256).
            codes = np.where(codes > 127, codes - 255, codes)
            return {"div": np.round(codes / 25.0, 3).tolist(), "n": int(len(codes))}
        return cache.get("math", 0.3, get)

    return r
