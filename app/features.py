"""Declarative registry of everything the SDS1000X-E exposes over SCPI.

Source of truth: Siglent Programming Guide PG01-E02B, commands marked valid
for SDS1000X-E, each write verified on SDS1202X-E fw 1.3.27 (see
tools/verify_features.py).

Two kinds of entries:

* Setting  - a value with a query and a set-command. Read back after writing.
* Form     - a group of fields that compose one or more set-commands. Used
             where the firmware has no query (decode buses, serial trigger):
             the last applied values are remembered server-side.

Actions (buttons) live in ACTIONS.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Callable

CH = ["C1", "C2"]
CH_OPTS = [("C1", "CH1"), ("C2", "CH2")]

# ------------------------------------------------------------------ parsing
_SI = {"G": 1e9, "M": 1e6, "k": 1e3, "K": 1e3, "m": 1e-3, "u": 1e-6, "µ": 1e-6, "n": 1e-9, "p": 1e-12}
_UNITS = ("Hz", "V", "S", "s", "A", "dBV", "dBVrms", "dBm", "Sa/s", "pts", "%", "W")
_num_re = re.compile(r"^\s*([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)\s*(\S*)\s*$")


def parse_num(s: str) -> float | None:
    """'2.00E+01dBV' -> 20.0, '50.00MHz' -> 5e7, '1.00E-06S' -> 1e-6, '****' -> None."""
    if s is None:
        return None
    m = _num_re.match(s)
    if not m:
        return None
    v = float(m.group(1))
    rest = m.group(2)
    if rest and rest[0] in _SI and rest[1:] in _UNITS:
        v *= _SI[rest[0]]
    return v


def fmt_num(v: Any) -> str:
    return f"{float(v):.6g}"


def fmt_time(v: Any) -> str:
    """Seconds -> '200NS' / '1.43US' / '5MS' / '2S'. This firmware misreads some
    bare E-notation times ('HMAG 2e-07' changed the *main* timebase); the
    guide always writes times with a unit, so do we."""
    x = float(v)
    a = abs(x)
    for f, u in ((1, "S"), (1e-3, "MS"), (1e-6, "US"), (1e-9, "NS")):
        if a >= f or f == 1e-9:
            return f"{x / f:.6g}{u}"
    return f"{x:.6g}S"


def onoff(v: Any) -> str:
    if isinstance(v, str):
        return "ON" if v.upper() in ("ON", "1", "TRUE") else "OFF"
    return "ON" if v else "OFF"


# ----------------------------------------------------------------- settings
@dataclass
class Setting:
    id: str
    group: str
    label: str
    query: str | None
    set: str | None               # format string with {v}
    kind: str = "enum"            # enum | bool | num | int | text
    options: list = field(default_factory=list)   # [(value, label)]
    unit: str = ""
    parse: Callable[[str], Any] | None = None
    fmt: Callable[[Any], str] | None = None
    min: float | None = None
    max: float | None = None
    step: float | None = None
    help: str = ""
    section: str = ""             # sub-heading inside the group
    # Mode the scope must be in for the write to stick:
    # (query to save current mode, command to enter it, human label).
    # enter=None means it can't be entered automatically (only explained).
    requires: tuple[str, str | None, str] | None = None

    def decode(self, reply: str) -> Any:
        if self.parse:
            return self.parse(reply)
        if self.kind == "bool":
            return reply.strip().upper() == "ON"
        if self.kind in ("num",):
            return parse_num(reply)
        if self.kind == "int":
            n = parse_num(reply)
            return int(n) if n is not None else None
        return reply.strip()

    def encode(self, v: Any) -> str:
        if self.kind == "bool":
            val = onoff(v)
        elif self.kind == "enum":
            allowed = [str(o[0]) for o in self.options]
            if str(v) not in allowed:
                raise ValueError(f"{self.id}: {v!r} not in {allowed}")
            val = str(v)
        elif self.kind in ("num", "int"):
            x = float(v)
            if self.min is not None and x < self.min or self.max is not None and x > self.max:
                raise ValueError(f"{self.id}: {x} outside [{self.min}, {self.max}]")
            val = (self.fmt or (str if self.kind == "int" else fmt_num))(int(x) if self.kind == "int" else x)
        else:
            val = str(v)
            if not re.fullmatch(r"[\w .,:+\-*/'\"]{0,64}", val):
                raise ValueError(f"{self.id}: bad text")
        return self.set.format(v=val)

    def schema(self) -> dict:
        d = {k: getattr(self, k) for k in ("id", "group", "label", "kind", "unit", "min", "max",
                                           "step", "help", "section")}
        d["options"] = [{"value": o[0], "label": o[1]} for o in self.options]
        d["readonly"] = self.set is None
        d["requires"] = self.requires[2] if self.requires else None
        return d


def _split_after(prefix_len: int) -> Callable[[str], str]:
    return lambda r: r.split(",", prefix_len)[-1].strip()


def _pair(key: str) -> Callable[[str], float | None]:
    """Pull a value from 'KEY1,v1,KEY2,v2' replies."""
    def f(r: str):
        p = [x.strip() for x in r.split(",")]
        for k, v in zip(p[0::2], p[1::2]):
            if k == key:
                return parse_num(v)
        return None
    return f


REQ_FFT = ("DEF?", "DEF EQN,'FFTC1'", "функция math = FFT")
REQ_PF = ("PFEN?", "PFEN ON", "тест по маске включён")
REQ_MASK = ("PFOP?", None, "тест по маске включён и маска создана (кнопка «Создать маску»)")
REQ_HIST = ("HSMD?", "HSMD ON", "история включена")
REQ_REF = ("REFDS?", None, "ячейка сохранена (кнопка «Сохранить в ячейку»)")
REQ_ZOOM = ("HMAG?", None, "zoom включён кнопкой на приборе")

S: list[Setting] = []


def add(*a, **kw) -> Setting:
    s = Setting(*a, **kw)
    S.append(s)
    return s


# --- channels (extras not covered by the main panel) ------------------------
for ch in CH:
    n = ch[1]
    add(f"{ch}.unit", "channels", "Единицы", f"{ch}:UNIT?", f"{ch}:UNIT {{v}}",
        options=[("V", "Вольты"), ("A", "Амперы (токовый щуп)")], section=f"CH{n}")
    add(f"{ch}.skew", "channels", "Компенсация задержки", f"{ch}:SKEW?", f"{ch}:SKEW {{v}}",
        kind="num", unit="s", min=-100e-9, max=100e-9, step=1e-10, section=f"CH{n}", fmt=fmt_time,
        help="−100…+100 нс, выравнивание щупов разной длины")

# --- timebase / zoom --------------------------------------------------------
add("hmag", "timebase", "Развёртка окна (zoom)", "HMAG?", "HMAG {v}", kind="num", unit="s/дел",
    fmt=fmt_time, help="Не больше основной развёртки. Сам zoom включается кнопкой на приборе")
add("hpos", "timebase", "Положение окна (zoom)", "HPOS?", "HPOS {v}", kind="num", unit="s",
    fmt=fmt_time, help="Действует, только когда на приборе включён zoom", requires=REQ_ZOOM)
add("xyds", "timebase", "Режим XY", "XYDS?", "XYDS {v}", kind="bool")

# --- trigger extras ----------------------------------------------------------
for src in CH + ["EX", "EX5"]:
    add(f"{src}.trcp", "trigger", {"EX": "EXT", "EX5": "EXT/5"}.get(src, f"CH{src[-1]}"), f"{src}:TRCP?", f"{src}:TRCP {{v}}",
        options=[("DC", "DC"), ("AC", "AC"), ("HFREJ", "ФНЧ (подавл. ВЧ)"), ("LFREJ", "ФВЧ (подавл. НЧ)")],
        section="Связь")
for ch in CH:
    add(f"{ch}.trlv2", "trigger", f"Верхний уровень {ch}", f"{ch}:TRLV2?", f"{ch}:TRLV2 {{v}}",
        kind="num", unit="V", section="Уровни", help="Для типов «фронт (slew)» и runt")
add("trwi", "trigger", "Высота окна", "TRWI?", "TRWI {v}", kind="num", unit="V", section="Уровни")

# --- measure ----------------------------------------------------------------
add("pastat", "measure", "Статистика измерений", "PASTAT?", "PASTAT {v}", kind="bool")
add("cymt", "measure", "Частотомер", "CYMT?", None, kind="num", unit="Hz")

# --- cursors ----------------------------------------------------------------
add("crms", "cursor", "Курсоры", "CRMS?", "CRMS {v}",
    options=[("OFF", "Выкл"), ("TRACK", "Слежение")],
    help="Ручной режим прибор по SCPI не принимает (fw 1.3.27), только с панели")
add("crty", "cursor", "Тип", "CRTY?", "CRTY {v}",
    options=[("X", "X (время)"), ("Y", "Y (напряжение)"), ("X-Y", "X и Y")])

# --- math -------------------------------------------------------------------
# fw 1.3.27 reads MTVD back 10x what was written ("MTVD 1V" -> 1.00E+01).
# We show and accept the read-back number, so writing divides by 10.
add("mtvd", "math", "Вольт/дел math", "MTVD?", "MTVD {v}", kind="num", unit="V",
    fmt=lambda v: f"{float(v) / 10:.6g}V", help="Для + − × ÷ (прибор хранит ×10, учтено)")
add("mtvp", "math", "Смещение math", "MTVP?", "MTVP {v}", kind="int", min=-255, max=255,
    help="В пикселях от центра, 50 = одно деление")
add("math.invs", "math", "Инверсия math", "MATH:INVS?", "MATH:INVS {v}", kind="bool")
add("fftw", "math", "Окно FFT", "FFTW?", "FFTW {v}", section="FFT",
    options=[("RECT", "Прямоугольное"), ("BLAC", "Блэкмана"), ("HANN", "Ханна"),
             ("HAMM", "Хэмминга"), ("FLATTOP", "Flat top")], requires=REQ_FFT)
add("fftu", "math", "Единицы FFT", "FFTU?", "FFTU {v}", section="FFT",
    options=[("DBVRMS", "dBVrms"), ("VRMS", "Vrms"), ("DBM", "dBm")], requires=REQ_FFT)
add("ffts", "math", "Масштаб FFT", "FFTS?", "FFTS {v}", kind="num", section="FFT",
    help="dB/дел: 0.1…20; Vrms: 0.001…20", requires=REQ_FFT)
add("fftc", "math", "Центр FFT", "FFTC?", "FFTC {v}", kind="num", unit="Hz", section="FFT", requires=REQ_FFT)
add("fftp", "math", "Положение FFT", "FFTP?", "FFTP {v}", kind="num", section="FFT", requires=REQ_FFT)
add("fftt", "math", "Гц/дел FFT", "FFTT?", None, kind="text", section="FFT", requires=REQ_FFT)
add("fftf", "math", "Экран FFT", "FFTF?", "FFTF {v}", section="FFT",
    options=[("OFF", "Разделённый"), ("ON", "Во весь экран"), ("EXCLU", "Только FFT")], requires=REQ_FFT)

# --- display ----------------------------------------------------------------
add("pesu", "display", "Послесвечение", "PESU?", "PESU {v}",
    options=[("OFF", "Выкл"), ("1", "1 с"), ("5", "5 с"), ("10", "10 с"), ("30", "30 с"),
             ("INFINITE", "Бесконечно")])
add("dtjn", "display", "Отрисовка", "DTJN?", "DTJN {v}",
    options=[("OFF", "Векторы"), ("ON", "Точки")])
add("grds", "display", "Сетка", "GRDS?", "GRDS {v}",
    options=[("FULL", "Полная"), ("HALF", "Половина"), ("OFF", "Нет")])
add("ints.trace", "display", "Яркость луча", "INTS?", "INTS TRACE,{v}", kind="int", min=0, max=100,
    parse=_pair("TRACE"), unit="%")
add("ints.grid", "display", "Яркость сетки", "INTS?", "INTS GRID,{v}", kind="int", min=0, max=100,
    parse=_pair("GRID"), unit="%")
add("menu", "display", "Меню на экране", "MENU?", "MENU {v}", kind="bool")

# --- history ----------------------------------------------------------------
add("hsmd", "history", "История кадров", "HSMD?", "HSMD {v}", kind="bool")
add("hslst", "history", "Список кадров", "HSLST?", "HSLST {v}", kind="bool",
    help="Список кадров на экране прибора", requires=REQ_HIST)
add("fram", "history", "Текущий кадр", "FRAM?", "FRAM {v}", kind="int", min=0, requires=REQ_HIST)

# --- pass/fail ----------------------------------------------------------------
add("pfen", "passfail", "Тест по маске", "PFEN?", "PFEN {v}", kind="bool")
add("pfsc", "passfail", "Источник", "PFSC?", "PFSC {v}", options=CH_OPTS, requires=REQ_PF)
add("pf.x", "passfail", "Допуск по X", "PF_SET?", "PFST XMASK,{v}", kind="num", unit="дел",
    min=0.04, max=4.0, step=0.04, parse=_pair("XMASK"), requires=REQ_PF)
add("pf.y", "passfail", "Допуск по Y", "PF_SET?", "PFST YMASK,{v}", kind="num", unit="дел",
    min=0.04, max=4.0, step=0.04, parse=_pair("YMASK"), requires=REQ_PF)
add("pfop", "passfail", "Тест запущен", "PFOP?", "PFOP {v}", kind="bool", requires=REQ_MASK)
add("pffs", "passfail", "Стоп при ошибке", "PFFS?", "PFFS {v}", kind="bool", requires=REQ_PF)
add("pfbf", "passfail", "Звук при ошибке", "PFBF?", "PFBF {v}", kind="bool", requires=REQ_PF)
add("pfds", "passfail", "Показывать счётчики", "PFDS?", "PFDS {v}", kind="bool", requires=REQ_PF)
add("pfdd", "passfail", "Результат", "PFDD?", None, kind="text")

# --- reference ----------------------------------------------------------------
add("refla", "reference", "Ячейка", "REFLA?", "REFLA {v}",
    options=[("REFA", "REF A"), ("REFB", "REF B"), ("REFC", "REF C"), ("REFD", "REF D")])
add("refsr", "reference", "Источник", "REFSR?", "REFSR {v}", options=CH_OPTS + [("MATH", "Math")])
add("refds", "reference", "Показывать", "REFDS?", "REFDS {v}", kind="bool",
    help="Только для сохранённой ячейки", requires=REQ_REF)
add("refsc", "reference", "Вольт/дел", "REFSC?", "REFSC {v}", kind="num", unit="V", requires=REQ_REF)
add("refpo", "reference", "Смещение", "REFPO?", "REFPO {v}", kind="num", unit="V", requires=REQ_REF)

# --- decode (common, readable part) -------------------------------------------
add("dcst", "decode", "Декодирование", "DCST?", "DCST {v}", kind="bool")

# --- system -------------------------------------------------------------------
add("buzz", "system", "Звук кнопок", "BUZZ?", "BUZZ {v}", kind="bool")
add("scsv", "system", "Заставка", "SCSV?", "SCSV {v}",
    options=[("OFF", "Выкл"), ("1MIN", "1 мин"), ("5MIN", "5 мин"), ("10MIN", "10 мин"),
             ("30MIN", "30 мин"), ("60MIN", "60 мин")])
add("conet", "system", "IP-адрес", "COMM_NET?", None, kind="text",
    parse=lambda r: r.replace(",", "."), help="Меняется только с панели прибора")

SETTINGS = {s.id: s for s in S}


# --------------------------------------------------------------------- forms
@dataclass
class Field:
    name: str
    label: str
    kind: str = "enum"            # enum | num | int | text | bool
    options: list = field(default_factory=list)
    default: Any = None
    unit: str = ""
    min: float | None = None
    max: float | None = None
    show_if: dict | None = None   # {"field": [values...]}

    def schema(self) -> dict:
        d = {k: getattr(self, k) for k in ("name", "label", "kind", "default", "unit", "min", "max",
                                           "show_if")}
        d["options"] = [{"value": o[0], "label": o[1]} for o in self.options]
        return d


@dataclass
class Form:
    id: str
    group: str
    title: str
    fields: list[Field]
    build: Callable[[dict], list[str]]
    read: Callable[[Callable[[str], str]], dict] | None = None   # query fn -> values
    help: str = ""
    write_only: bool = False

    def schema(self) -> dict:
        return {"id": self.id, "group": self.group, "title": self.title, "help": self.help,
                "write_only": self.write_only, "fields": [f.schema() for f in self.fields]}

    def values(self, raw: dict) -> dict:
        out = {}
        for f in self.fields:
            if f.name not in raw:
                continue
            v = raw[f.name]
            if f.kind == "enum":
                if str(v) not in [str(o[0]) for o in f.options]:
                    raise ValueError(f"{f.name}: {v!r} not allowed")
                v = str(v)
            elif f.kind in ("num", "int"):
                x = float(v)
                if f.min is not None and x < f.min or f.max is not None and x > f.max:
                    raise ValueError(f"{f.name}: {x} outside [{f.min}, {f.max}]")
                v = int(x) if f.kind == "int" else x
            elif f.kind == "bool":
                v = bool(v) if not isinstance(v, str) else v.upper() in ("ON", "TRUE", "1")
            else:
                v = str(v)
                if not re.fullmatch(r"[\w .,+\-]{0,64}", v):
                    raise ValueError(f"{f.name}: bad text")
            out[f.name] = v
        return out


FORMS: list[Form] = []


def form(*a, **kw) -> Form:
    f = Form(*a, **kw)
    FORMS.append(f)
    return f


SRC = CH_OPTS
YES = [("ON", "Вкл"), ("OFF", "Выкл")]


def _thr(src: str, thr: float) -> str:
    return f"{src},{fmt_num(thr)}V"


# --- trigger: the full TRIG_SELECT editor ------------------------------------
TRIG_TYPES = [("EDGE", "Фронт"), ("SLEW", "Скорость нарастания"), ("GLIT", "Импульс"),
              ("INTV", "Интервал"), ("RUNT", "Рант (runt)"), ("DROP", "Пропадание (dropout)"),
              ("TV", "Видео"), ("SERIAL", "По шине (настройка ниже)")]
LIM_GLIT = [("PS", "короче T1"), ("PL", "длиннее T1"), ("P2", "в диапазоне T1…T2"),
            ("P1", "вне диапазона T1…T2")]
LIM_INTV = [("IS", "короче T1"), ("IL", "длиннее T1"), ("I2", "в диапазоне T1…T2"),
            ("I1", "вне диапазона T1…T2")]


def _parse_trse(q) -> dict:
    r = q("TRSE?")
    p = [x.strip() for x in r.split(",")]
    v: dict[str, Any] = {"type": p[0]}
    kv = dict(zip(p[1::2], p[2::2]))
    v["source"] = kv.get("SR", "C1")
    if p[0] == "TV":
        v["stan"] = kv.get("STAN", "NTSC")
        v["sync"] = kv.get("SYNC", "ANY")
        if "LINE" in kv:
            v["line"] = int(parse_num(kv["LINE"]) or 1)
        if "FLD" in kv:
            v["field"] = kv["FLD"]
        return v
    ht = kv.get("HT", "OFF")
    if p[0] == "EDGE":
        v["holdoff"] = ht
    elif p[0] in ("GLIT", "RUNT"):
        v["limit_p"] = ht
    elif p[0] in ("SLEW", "INTV"):
        v["limit_i"] = ht
    if "HV" in kv:
        v["t1"] = parse_num(kv["HV"])
    if "HV2" in kv:
        v["t2"] = parse_num(kv["HV2"])
    return v


def _build_trse(v: dict) -> list[str]:
    t, src = v["type"], v.get("source", "C1")
    if t == "SERIAL":
        raise ValueError("Синхронизация по шине задаётся формой «Синхронизация по шине»")
    if t == "TV":
        if src not in CH:
            raise ValueError("TV trigger needs CH1/CH2")
        cmd = f"TRSE TV,SR,{src},STAN,{v.get('stan', 'NTSC')},SYNC,{v.get('sync', 'ANY')}"
        if v.get("sync") == "SELECT":
            cmd += f",LINE,{int(v.get('line') or 1)}"
            if v.get("stan") in ("NTSC", "PAL", "1080I/50", "1080I/60") and v.get("field"):
                cmd += f",FLD,{v['field']}"
        return [cmd]
    if t != "EDGE" and src not in CH:
        raise ValueError("EXT/LINE sources are only for edge trigger")
    t1 = fmt_time(v.get("t1") or 1e-6)
    t2 = fmt_time(v.get("t2") or 2e-6)
    if t == "EDGE":
        if v.get("holdoff", "OFF") == "TI":
            return [f"TRSE EDGE,SR,{src},HT,TI,HV,{t1}"]
        return [f"TRSE EDGE,SR,{src},HT,OFF"]
    if t == "DROP":
        return [f"TRSE DROP,SR,{src},HT,TI,HV,{t1}"]
    lim = v.get("limit_p", "PS") if t in ("GLIT", "RUNT") else v.get("limit_i", "IS")
    cmd = f"TRSE {t},SR,{src},HT,{lim},HV,{t1}"
    if lim in ("P2", "P1", "I2", "I1"):
        cmd += f",HV2,{t2}"
    return [cmd]


form("trse", "trigger", "Тип синхронизации", [
    Field("type", "Тип", options=TRIG_TYPES, default="EDGE"),
    Field("source", "Источник", options=SRC + [("EX", "EXT"), ("EX5", "EXT/5"), ("LINE", "Сеть")],
          default="C1"),
    Field("holdoff", "Задержка повтора", options=[("OFF", "Выкл"), ("TI", "По времени")],
          default="OFF", show_if={"type": ["EDGE"]}),
    Field("limit_p", "Условие", options=LIM_GLIT, default="PS", show_if={"type": ["GLIT", "RUNT"]}),
    Field("limit_i", "Условие", options=LIM_INTV, default="IS", show_if={"type": ["SLEW", "INTV"]}),
    Field("t1", "T1 / время", kind="num", unit="s", default=1e-6, min=2e-9, max=4.2,
          show_if={"type": ["EDGE", "SLEW", "GLIT", "INTV", "RUNT", "DROP"]}),
    Field("t2", "T2", kind="num", unit="s", default=2e-6, min=2e-9, max=4.2,
          show_if={"type": ["SLEW", "GLIT", "INTV", "RUNT"]}),
    Field("stan", "Стандарт", options=[(x, x) for x in ("NTSC", "PAL", "720P/50", "720P/60", "1080P/50",
                                                        "1080P/60", "1080I/50", "1080I/60")],
          default="NTSC", show_if={"type": ["TV"]}),
    Field("sync", "Синхро", options=[("ANY", "Любая строка"), ("SELECT", "Выбранная строка")],
          default="ANY", show_if={"type": ["TV"]}),
    Field("line", "Строка", kind="int", default=1, min=1, max=1125, show_if={"type": ["TV"]}),
    Field("field", "Поле", options=[("1", "1"), ("2", "2")], default="1", show_if={"type": ["TV"]}),
], build=_build_trse, read=_parse_trse,
    help="Уровень и фронт задаются в панели справа; для slew/runt — ещё верхний уровень ниже")


# --- math operation ----------------------------------------------------------
MATH_OPS = [("+", "A + B"), ("-", "A − B"), ("*", "A × B"), ("/", "A ÷ B"),
            ("FFT", "FFT"), ("INTG", "Интеграл"), ("DIFF", "Производная"), ("SQRT", "Корень")]


def _parse_def(q) -> dict:
    r = q("DEF?")
    m = re.search(r"['\"](.*)['\"]", r)
    eq = m.group(1) if m else ""
    for op in ("FFT", "INTG", "DIFF", "SQRT"):
        if eq.startswith(op):
            return {"op": op, "a": eq[len(op):] or "C1", "b": "C2"}
    m = re.match(r"(C\d)\s*([-+*/])\s*(C\d)", eq)
    if m:
        return {"op": m.group(2), "a": m.group(1), "b": m.group(3)}
    return {"op": "+", "a": "C1", "b": "C2"}


def _build_def(v: dict) -> list[str]:
    op, a, b = v["op"], v.get("a", "C1"), v.get("b", "C2")
    eq = f"{op}{a}" if op in ("FFT", "INTG", "DIFF", "SQRT") else f"{a}{op}{b}"
    return [f"DEF EQN,'{eq}'"]


form("def", "math", "Функция", [
    Field("op", "Операция", options=MATH_OPS, default="+"),
    Field("a", "Источник A", options=SRC, default="C1"),
    Field("b", "Источник B", options=SRC, default="C2", show_if={"op": ["+", "-", "*", "/"]}),
], build=_build_def, read=_parse_def,
    help="«Применить» включает math-трассу на приборе. Выключить её можно только кнопкой "
         "Math на самом приборе: по сети прошивка 1.3.27 этого не умеет (проверено)")


# --- measurements ------------------------------------------------------------
PARAMS = [("PKPK", "Размах"), ("MAX", "Макс"), ("MIN", "Мин"), ("AMPL", "Амплитуда"), ("TOP", "Верх"),
          ("BASE", "Основание"), ("MEAN", "Среднее"), ("CMEAN", "Среднее за период"), ("RMS", "RMS"),
          ("CRMS", "RMS за период"), ("OVSN", "Выброс спада"), ("FPRE", "Предвыброс спада"),
          ("OVSP", "Выброс фронта"), ("RPRE", "Предвыброс фронта"), ("PER", "Период"),
          ("FREQ", "Частота"), ("PWID", "+Длительность"), ("NWID", "−Длительность"),
          ("RISE", "Фронт"), ("FALL", "Спад"), ("WID", "Пачка"), ("DUTY", "+Скважность"),
          ("NDUTY", "−Скважность")]
DELAYS = [("PHA", "Фаза"), ("FRR", "↑→↑ первый"), ("FRF", "↑→↓ первый"), ("FFR", "↓→↑ первый"),
          ("FFF", "↓→↓ первый"), ("LRR", "↑→↑ последний"), ("LRF", "↑→↓ последний"),
          ("LFR", "↓→↑ последний"), ("LFF", "↓→↓ последний"), ("SKEW", "Расфазировка")]

form("pacu", "measure", "Добавить измерение на экран", [
    Field("param", "Параметр", options=PARAMS, default="FREQ"),
    Field("source", "Канал", options=SRC, default="C1"),
], build=lambda v: [f"PACU {v['param']},{v['source']}"],
    help="Прибор показывает до 5 измерений; новое вытесняет самое старое")

form("mead", "measure", "Добавить межканальное измерение", [
    Field("type", "Тип", options=DELAYS, default="PHA"),
    Field("pair", "Каналы", options=[("C1-C2", "CH1 → CH2"), ("C2-C1", "CH2 → CH1")], default="C1-C2"),
], build=lambda v: [f"MEAD {v['type']},{v['pair']}"])


# --- cursors (manual positions) -----------------------------------------------
form("crst", "cursor", "Положение курсоров", [
    Field("trace", "Канал", options=SRC, default="C1"),
    Field("tref", "X1", kind="num", unit="дел", default=-2, min=-7, max=7),
    Field("tdif", "X2", kind="num", unit="дел", default=2, min=-7, max=7),
    Field("vref", "Y1", kind="num", unit="дел", default=1, min=-4, max=4),
    Field("vdif", "Y2", kind="num", unit="дел", default=-1, min=-4, max=4),
], build=lambda v: [f"{v['trace']}:CRST TREF,{fmt_num(v['tref'])}DIV,TDIF,{fmt_num(v['tdif'])}DIV,"
                    f"VREF,{fmt_num(v['vref'])}DIV,VDIF,{fmt_num(v['vdif'])}DIV"],
    help="Позиции в делениях от центра экрана (ручной режим)")


# --- decode buses (write-only on this firmware) -------------------------------
PROTOS = [("IIC", "I²C"), ("SPI", "SPI"), ("UART", "UART"), ("CAN", "CAN"), ("LIN", "LIN")]


def _bus_cmds(v: dict) -> list[str]:
    b, p = v["bus"], v["proto"]
    dis = onoff(v.get("display", True))
    if p == "IIC":
        body = (f"DIS,{dis},SCL,{v['scl']},SCLT,{fmt_num(v['scl_t'])}V,SDA,{v['sda']},"
                f"SDAT,{fmt_num(v['sda_t'])}V,RW,{onoff(v.get('rw', False))}")
        return [f"{b}:DCIC {body}"]
    if p == "SPI":
        body = (f"DIS,{dis},CLK,{v['clk']},CLKT,{fmt_num(v['clk_t'])}V,EDGE,{v['edge']},"
                f"MOSI,{v['mosi']},MOSIT,{fmt_num(v['mosi_t'])}V,CSTP,{v['cstp']},"
                f"BIT,{v['bit']},DLEN,{int(v['dlen'])}")
        if v["cstp"] == "TIMEOUT":
            body += f",TIM,{fmt_time(v['tim'])}"
        else:
            key = v["cstp"]  # CS or NCS: source + threshold
            body += f",{key},{v['cs']},{key}T,{fmt_num(v['cs_t'])}V"
        return [f"{b}:DCSP {body}"]
    if p == "UART":
        body = (f"DIS,{dis},RX,{v['rx']},RXT,{fmt_num(v['rx_t'])}V,BAUD,{int(v['baud'])},"
                f"DLEN,{int(v['ulen'])},PAR,{v['par']},STOP,{v['stop']},POL,{v['pol']},BIT,{v['bit']}")
        return [f"{b}:DCUT {body}"]
    if p == "CAN":
        body = f"DIS,{dis},CANH,{v['canh']},CANHT,{fmt_num(v['canh_t'])}V,BAUD,{int(v['cbaud'])}"
        return [f"{b}:DCCN {body}"]
    if p == "LIN":
        body = f"DIS,{dis},SRC,{v['lsrc']},SRCT,{fmt_num(v['lsrc_t'])}V,BAUD,{int(v['lbaud'])}"
        return [f"{b}:DCLN {body}"]
    raise ValueError("bad protocol")


def _P(*protos):
    return {"proto": list(protos)}


form("bus", "decode", "Шина декодирования", [
    Field("bus", "Шина", options=[("B1", "Bus 1"), ("B2", "Bus 2")], default="B1"),
    Field("proto", "Протокол", options=PROTOS, default="UART"),
    Field("display", "Показывать", kind="bool", default=True),
    # I2C
    Field("scl", "SCL", options=SRC, default="C1", show_if=_P("IIC")),
    Field("scl_t", "Порог SCL", kind="num", unit="V", default=1.4, show_if=_P("IIC")),
    Field("sda", "SDA", options=SRC, default="C2", show_if=_P("IIC")),
    Field("sda_t", "Порог SDA", kind="num", unit="V", default=1.4, show_if=_P("IIC")),
    Field("rw", "R/W в адресе", kind="bool", default=False, show_if=_P("IIC")),
    # SPI
    Field("clk", "CLK", options=SRC, default="C1", show_if=_P("SPI")),
    Field("clk_t", "Порог CLK", kind="num", unit="V", default=1.4, show_if=_P("SPI")),
    Field("edge", "Фронт CLK", options=[("RISING", "↑"), ("FALLING", "↓")], default="RISING",
          show_if=_P("SPI")),
    Field("mosi", "Данные (MOSI)", options=SRC, default="C2", show_if=_P("SPI")),
    Field("mosi_t", "Порог данных", kind="num", unit="V", default=1.4, show_if=_P("SPI")),
    Field("cstp", "Кадр", options=[("TIMEOUT", "По тайм-ауту CLK"), ("CS", "CS"), ("NCS", "nCS")],
          default="TIMEOUT", show_if=_P("SPI")),
    Field("tim", "Тайм-аут", kind="num", unit="s", default=1e-6, min=1e-7, max=5e-3,
          show_if={"cstp": ["TIMEOUT"]}),
    Field("cs", "CS", options=SRC, default="C2", show_if={"cstp": ["CS", "NCS"]}),
    Field("cs_t", "Порог CS", kind="num", unit="V", default=1.4, show_if={"cstp": ["CS", "NCS"]}),
    Field("dlen", "Бит в слове", kind="int", default=8, min=4, max=32, show_if=_P("SPI")),
    # UART
    Field("rx", "RX", options=SRC, default="C1", show_if=_P("UART")),
    Field("rx_t", "Порог RX", kind="num", unit="V", default=1.4, show_if=_P("UART")),
    Field("baud", "Скорость", kind="int", unit="бод", default=115200, min=300, max=5000000,
          show_if=_P("UART")),
    Field("ulen", "Бит данных", kind="int", default=8, min=5, max=8, show_if=_P("UART")),
    Field("par", "Чётность", options=[("NONE", "Нет"), ("EVEN", "Чёт"), ("ODD", "Нечёт")],
          default="NONE", show_if=_P("UART")),
    Field("stop", "Стоп-биты", options=[("1", "1"), ("1.5", "1.5"), ("2", "2")], default="1",
          show_if=_P("UART")),
    Field("pol", "Уровень покоя", options=[("HIGH", "Высокий"), ("LOW", "Низкий")], default="HIGH",
          show_if=_P("UART")),
    Field("bit", "Порядок бит", options=[("LSB", "LSB первым"), ("MSB", "MSB первым")], default="LSB",
          show_if=_P("UART", "SPI")),
    # CAN
    Field("canh", "CAN_H", options=SRC, default="C1", show_if=_P("CAN")),
    Field("canh_t", "Порог", kind="num", unit="V", default=2.5, show_if=_P("CAN")),
    Field("cbaud", "Скорость", kind="int", unit="бит/с", default=500000, min=5000, max=1000000,
          show_if=_P("CAN")),
    # LIN
    Field("lsrc", "Источник", options=SRC, default="C1", show_if=_P("LIN")),
    Field("lsrc_t", "Порог", kind="num", unit="V", default=6, show_if=_P("LIN")),
    Field("lbaud", "Скорость", kind="int", unit="бод", default=19200, min=300, max=20000,
          show_if=_P("LIN")),
], build=_bus_cmds, write_only=True,
    help="Прибор не отдаёт настройки шин по SCPI: здесь показаны последние отправленные отсюда. "
         "Расшифровку смотрите на вкладке «Экран прибора».")

form("dcpa", "decode", "Отображение", [
    Field("list", "Таблица", options=[("OFF", "Выкл"), ("D1", "Bus 1"), ("D2", "Bus 2")], default="OFF"),
    Field("fomt", "Формат", options=[("HEX", "HEX"), ("DEC", "DEC"), ("BIN", "BIN")], default="HEX"),
    Field("lsnm", "Строк в таблице", kind="int", default=5, min=1, max=7),
], build=lambda v: [f"DCPA LIST,{v['list']},FOMT,{v['fomt']},LSNM,{int(v['lsnm'])}"], write_only=True)


# --- serial trigger (write-only on this firmware) ------------------------------
def _ser_cmds(v: dict) -> list[str]:
    p = v["proto"]
    c: list[str]
    if p == "IIC":
        c = [f"TRIIC:SCL {_thr(v['scl'], v['scl_t'])}", f"TRIIC:SDA {_thr(v['sda'], v['sda_t'])}",
             f"TRIIC:CON {v['icon']}"]
        if v["icon"] in ("7ADDA", "10ADDA", "DALENTH"):
            c += [f"TRIIC:ADDR {int(v['addr'])}", f"TRIIC:DATA {int(v['data'])}",
                  f"TRIIC:RW {v['rw']}"]
    elif p == "SPI":
        c = [f"TRSPI:CLK {_thr(v['clk'], v['clk_t'])}", f"TRSPI:CLK:EDGE {v['edge']}",
             f"TRSPI:MOSI {_thr(v['mosi'], v['mosi_t'])}", f"TRSPI:CSTP TIMEOUT",
             f"TRSPI:CLK:TIM {fmt_time(v['tim'])}", f"TRSPI:DLEN {int(v['dlen'])}",
             f"TRSPI:BIT {v['bit']}", f"TRSPI:TRTY MOSI",
             f"TRSPI:DATA {','.join(ch for ch in v['bits'].replace(',', '') if ch in '01X')}"]
    elif p == "UART":
        c = [f"TRUART:RX {_thr(v['rx'], v['rx_t'])}", f"TRUART:TRTY RX",
             f"TRUART:BAUD {v['ubaud']}", f"TRUART:DLEN {int(v['ulen'])}", f"TRUART:PAR {v['par']}",
             f"TRUART:STOP {v['stop']}", f"TRUART:POL {v['pol']}", f"TRUART:BIT {v['bit']}",
             f"TRUART:CON {v['ucon']}"]
        if v["ucon"] == "DATA":
            c += [f"TRUART:QUAL {v['qual']}", f"TRUART:DATA {int(v['data'])}"]
    elif p == "CAN":
        c = [f"TRCAN:CANH {_thr(v['canh'], v['canh_t'])}", f"TRCAN:BAUD {v['cbaud']}",
             f"TRCAN:CON {v['ccon']}"]
        if v["ccon"] in ("ID", "ID_AND_DATA"):
            c += [f"TRCAN:IDL {v['idl']}", f"TRCAN:ID {int(v['id'])}"]
        if v["ccon"] == "ID_AND_DATA":
            c += [f"TRCAN:DATA {int(v['data'])}"]
    elif p == "LIN":
        c = [f"TRLIN:SRC {_thr(v['lsrc'], v['lsrc_t'])}", f"TRLIN:BAUD {v['lbaud']}",
             f"TRLIN:CON {v['lcon']}"]
        if v["lcon"] in ("ID", "ID_AND_DATA"):
            c += [f"TRLIN:ID {int(v['id'])}"]
        if v["lcon"] == "ID_AND_DATA":
            c += [f"TRLIN:DATA {int(v['data'])}"]
    else:
        raise ValueError("bad protocol")
    return ["TRSE SERIAL"] + c


form("serial", "trigger", "Синхронизация по шине", [
    Field("proto", "Протокол", options=PROTOS, default="UART"),
    Field("scl", "SCL", options=SRC, default="C1", show_if=_P("IIC")),
    Field("scl_t", "Порог SCL", kind="num", unit="V", default=1.4, show_if=_P("IIC")),
    Field("sda", "SDA", options=SRC, default="C2", show_if=_P("IIC")),
    Field("sda_t", "Порог SDA", kind="num", unit="V", default=1.4, show_if=_P("IIC")),
    Field("icon", "Условие", options=[("START", "Start"), ("STOP", "Stop"), ("RESTART", "Restart"),
                                      ("NOACK", "Нет ACK"), ("EEPROM", "EEPROM"),
                                      ("7ADDA", "7-бит адрес + данные"),
                                      ("10ADDA", "10-бит адрес + данные")],
          default="START", show_if=_P("IIC")),
    Field("rw", "Направление", options=[("DONT_CARE", "Любое"), ("WRITE", "Запись"), ("READ", "Чтение")],
          default="DONT_CARE", show_if=_P("IIC")),
    Field("addr", "Адрес", kind="int", default=128, min=0, max=1024, show_if=_P("IIC")),
    Field("clk", "CLK", options=SRC, default="C1", show_if=_P("SPI")),
    Field("clk_t", "Порог CLK", kind="num", unit="V", default=1.4, show_if=_P("SPI")),
    Field("edge", "Фронт CLK", options=[("RISING", "↑"), ("FALLING", "↓")], default="RISING",
          show_if=_P("SPI")),
    Field("mosi", "Данные", options=SRC, default="C2", show_if=_P("SPI")),
    Field("mosi_t", "Порог данных", kind="num", unit="V", default=1.4, show_if=_P("SPI")),
    Field("tim", "Тайм-аут кадра", kind="num", unit="s", default=1e-6, min=1e-7, max=5e-3,
          show_if=_P("SPI")),
    Field("dlen", "Бит", kind="int", default=8, min=4, max=96, show_if=_P("SPI")),
    Field("bits", "Шаблон (0/1/X)", kind="text", default="XXXXXXXX", show_if=_P("SPI")),
    Field("rx", "RX", options=SRC, default="C1", show_if=_P("UART")),
    Field("rx_t", "Порог RX", kind="num", unit="V", default=1.4, show_if=_P("UART")),
    Field("ubaud", "Скорость", options=[(x, x) for x in ("600", "1200", "2400", "4800", "9600", "19200",
                                                         "38400", "57600", "115200")],
          default="115200", show_if=_P("UART")),
    Field("ulen", "Бит данных", kind="int", default=8, min=5, max=8, show_if=_P("UART")),
    Field("par", "Чётность", options=[("NONE", "Нет"), ("EVEN", "Чёт"), ("ODD", "Нечёт")],
          default="NONE", show_if=_P("UART")),
    Field("stop", "Стоп-биты", options=[("1", "1"), ("1.5", "1.5"), ("2", "2")], default="1",
          show_if=_P("UART")),
    Field("pol", "Уровень покоя", options=[("HIGH", "Высокий"), ("LOW", "Низкий")], default="HIGH",
          show_if=_P("UART")),
    Field("bit", "Порядок бит", options=[("LSB", "LSB первым"), ("MSB", "MSB первым")], default="LSB",
          show_if=_P("UART", "SPI")),
    Field("ucon", "Условие", options=[("START", "Start"), ("STOP", "Stop"), ("DATA", "Данные"),
                                      ("ERROR", "Ошибка")], default="START", show_if=_P("UART")),
    Field("qual", "Сравнение", options=[("EQUAL", "="), ("MORE", ">"), ("LESS", "<")], default="EQUAL",
          show_if={"ucon": ["DATA"]}),
    Field("canh", "CAN_H", options=SRC, default="C1", show_if=_P("CAN")),
    Field("canh_t", "Порог", kind="num", unit="V", default=2.5, show_if=_P("CAN")),
    Field("cbaud", "Скорость", options=[(x, x) for x in ("5k", "10k", "20k", "50k", "100k", "125k",
                                                         "250k", "500k", "800k", "1M")],
          default="500k", show_if=_P("CAN")),
    Field("ccon", "Условие", options=[("START", "Start"), ("REMOTE", "Remote"), ("ID", "ID"),
                                      ("ID_AND_DATA", "ID + данные"), ("ERROR", "Ошибка")],
          default="START", show_if=_P("CAN")),
    Field("idl", "Длина ID", options=[("11BITS", "11 бит"), ("29BITS", "29 бит")], default="11BITS",
          show_if=_P("CAN")),
    Field("lsrc", "Источник", options=SRC, default="C1", show_if=_P("LIN")),
    Field("lsrc_t", "Порог", kind="num", unit="V", default=6, show_if=_P("LIN")),
    Field("lbaud", "Скорость", options=[(x, x) for x in ("600", "1200", "2400", "4800", "9600", "19200")],
          default="19200", show_if=_P("LIN")),
    Field("lcon", "Условие", options=[("BREAK", "Break"), ("ID", "ID"), ("ID_AND_DATA", "ID + данные"),
                                      ("DATA_ERROR", "Ошибка")], default="BREAK", show_if=_P("LIN")),
    Field("id", "ID", kind="int", default=0, min=0, max=536870912, show_if=_P("CAN", "LIN")),
    Field("data", "Данные (256 = любые)", kind="int", default=256, min=0, max=256,
          show_if=_P("IIC", "UART", "CAN", "LIN")),
], build=_ser_cmds, write_only=True,
    help="Переключает синхронизацию в режим Serial. Прибор не отдаёт эти настройки по SCPI, "
         "здесь последние отправленные отсюда.")

FORMS_BY_ID = {f.id: f for f in FORMS}


# ------------------------------------------------------------------- actions
@dataclass
class Action:
    id: str
    group: str
    label: str
    cmd: Callable[[Any], list[str]]
    confirm: str = ""
    arg: dict | None = None       # {"kind": "int", "min":..,"max":..,"label":..}


ACTIONS = {a.id: a for a in [
    Action("frtr", "trigger", "Принудительный запуск", lambda _: ["FRTR"]),
    Action("pacl", "measure", "Убрать все измерения", lambda _: ["PACL"]),
    Action("pfcm", "passfail", "Создать маску из текущего сигнала", lambda _: ["PFCM"]),
    Action("refsa", "reference", "Сохранить в ячейку", lambda _: ["REFSA"]),
    Action("refcl", "reference", "Выключить опорные", lambda _: ["REFCL"]),
    Action("sav", "save", "Сохранить настройки в ячейку", lambda n: [f"*SAV {int(n)}"],
           confirm="Перезаписать ячейку настроек прибора?",
           arg={"kind": "int", "min": 1, "max": 20, "label": "Ячейка"}),
    Action("rcl", "save", "Загрузить настройки из ячейки", lambda n: [f"*RCL {int(n)}"],
           confirm="Текущие настройки прибора будут заменены. Продолжить?",
           arg={"kind": "int", "min": 1, "max": 20, "label": "Ячейка"}),
    Action("rst", "save", "Заводские настройки (Default)", lambda _: ["*RST"],
           confirm="Сбросить прибор к заводским настройкам?"),
]}


GROUPS = [
    ("trigger", "Синхронизация"), ("measure", "Измерения"), ("cursor", "Курсоры"),
    ("math", "Math / FFT"), ("reference", "Опорные"), ("decode", "Декодирование"),
    ("history", "История"), ("passfail", "Маска"), ("display", "Дисплей"),
    ("timebase", "Развёртка"), ("channels", "Каналы"), ("save", "Настройки"), ("system", "Система"),
]


def schema() -> dict:
    return {
        "groups": [{"id": g, "label": l} for g, l in GROUPS],
        "settings": [s.schema() for s in S],
        "forms": [f.schema() for f in FORMS],
        "actions": [{"id": a.id, "group": a.group, "label": a.label, "confirm": a.confirm, "arg": a.arg}
                    for a in ACTIONS.values()],
    }
