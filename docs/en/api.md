# REST API

**English** · [Русский](../ru/api.md) · [User guide](user-guide.md)

Everything the UI does goes through this HTTP API, so scripts can use it too.
Interactive docs (OpenAPI) are served at `/api/docs`. The examples below assume
`http://localhost:8000`.

There is no authentication: protect the service if anyone else can reach it.

## Errors

| Status | When | Body |
|--------|------|------|
| `400` | bad argument | `{"error": "unknown action bogus"}` |
| `404` | unknown feature id or group | `{"detail": "no such group"}` |
| `409` | waveform export of a channel that is off | `{"detail": "channel off: C2"}` |
| `503` | the scope is unreachable or didn't answer | `{"error": "scope … offline: …", "offline": true}`, header `Retry-After: 2` |

While the scope is off every scope call answers `503` at once without touching
the network; the server keeps reconnecting in the background.

## Be gentle with writes

The scope's firmware drops its SCPI service after about a hundred writes within
a few minutes (only a power cycle brings it back), and it may silently ignore
settings that arrive less than ~0.5 s apart. Reads are fine to poll; pace writes
and don't sweep through many settings in a loop.

## Health

### `GET /healthz`
Liveness of the web service; never touches the scope. Use it for k8s probes.
```json
{"ok": true, "scope_online": true}
```

### `GET /readyz`
Whether the scope itself answers (`503` if not). Not for k8s probes: a switched-off
scope would take the UI out of the Service.
```json
{"ok": true, "idn": "Siglent Technologies,SDS1202X-E,…,1.3.27"}
```

## Scope state and data

### `GET /api/info`
Static facts: identity (`null` while the scope is off), address, channels, the
1-2-5 steps for V/div and time/div, whether the SCPI console is enabled.
```json
{"idn": "Siglent Technologies,SDS1202X-E,…,1.3.27", "host": "192.168.100.26",
 "channels": ["C1", "C2"], "vdiv_steps": [0.0005, 0.001, …, 10],
 "tdiv_steps": [1e-09, 2e-09, …, 100], "console": true}
```

### `GET /api/state`
Current settings. Channel on/off, trigger mode and status are read every call;
the rest is cached for up to 3 s (reset by any write from this service).
```json
{
  "channels": {
    "C1": {"on": true, "vdiv": 2.0, "ofst": 0.0, "cpl": "A1M", "attn": 10.0,
           "bwl": false, "unit": "V", "invert": false},
    "C2": {"on": false, …}
  },
  "timebase": {"tdiv": 0.0002, "delay": -0.0, "sara": 500000000.0,
               "msiz": "1.4M", "acqw": "SAMPLING"},
  "acquire": {"mode": "SAMPLING", "averages": 16, "msiz": "1.4M",
              "msiz_options": ["14K", "140K", "1.4M", "14M"], "sinx": true},
  "trigger": {"type": "EDGE", "source": "C1", "level": 0.0, "slope": "POS",
              "mode": "AUTO", "status": "Trig'd"}
}
```
`cpl` is `D1M` (DC), `A1M` (AC) or `GND`. `averages` is the last count seen
in average mode.

### `GET /api/measure/{ch}`
The scope's automatic measurements for `C1` or `C2`, in base units (V, s, Hz, %).
`null` where the scope shows `****`. An empty object if the channel is off
(asking for it would switch the channel on).
```json
{"MAX": 0.52, "MIN": -0.51, "PKPK": 1.03, "AMPL": 1.0, "MEAN": 0.004, "RMS": 0.36,
 "PER": 1e-06, "FREQ": 1000000.0, "RISE": 2.9e-07, "FALL": 2.9e-07, "DUTY": 50.0, …}
```

### `GET /api/waveform?ch=C1,C2&points=1500`
The displayed waveform for the live view, reduced to a min/max envelope of about
`2 × points` samples per channel (`points`: 100…20000, default 2000). Channels
that are off are left out.
```json
{"channels": {"C1": {"t0": -3.5e-06, "dt": 2e-09, "n": 3500,
                     "idx": [0, 32, 35, 69, …], "v": [0.0, -0.208, -0.208, -0.392, …],
                     "vdiv": 0.2, "ofst": 0.0, "tdiv": 5e-07}},
 "ts": 1796286738.19}
```
Sample `i` is at time `t0 + idx[i] * dt` with voltage `v[i]` (volts); `n` is the
number of points read from the scope.

### `GET /api/export.csv?ch=C1,C2&full=true`
CSV download: `time_s` and one `<ch>_V` column per channel. `full=true` (default)
reads the whole record (up to 14 Mpts; slow), `full=false` the live-view
resolution. `409` if a requested channel is off.

### `GET /api/screen.png?download=false`
The scope's screen as PNG (800 × 480), cached for 300 ms. `download=true` adds
`Content-Disposition: attachment`.

## Controls

### `POST /api/control`
```json
{"action": "vdiv", "ch": "C1", "value": 0.5}
```
Returns `{"ok": true}` after the scope confirmed (`*OPC?`).

| `action` | `ch` | `value` |
|----------|------|---------|
| `run` | – | `"AUTO"` or `"NORM"` (trigger mode to run in) |
| `stop`, `single`, `autoset`, `trig_50` | – | – |
| `trace` | `C1`/`C2` | `true` / `false` |
| `vdiv`, `ofst` | `C1`/`C2` | volts (V/div at the probe tip, offset) |
| `cpl` | `C1`/`C2` | `"D1M"`, `"A1M"`, `"GND"` |
| `attn` | `C1`/`C2` | probe factor: 0.1 … 10000 (1-2-5) |
| `bwl`, `invert` | `C1`/`C2` | `true` / `false` |
| `tdiv` | – | seconds per division |
| `delay` | – | trigger delay, seconds |
| `trig_source` | – | `"C1"`, `"C2"`, `"EX"`, `"EX5"`, `"LINE"` |
| `trig_level` | source channel | volts |
| `trig_slope` | source channel | `"POS"`, `"NEG"`, `"WINDOW"` |
| `acq_mode` | – | `"SAMPLING"`, `"PEAK_DETECT"`, `"AVERAGE"`, `"HIGH_RES"` |
| `averages` | – | 4, 16, 32, 64, 128, 256, 512, 1024 |
| `msiz` | – | memory depth from `state.acquire.msiz_options` |
| `sinx` | – | `true` (sin(x)/x) / `false` (linear) |

### `POST /api/scpi`
Raw SCPI, as in the UI console. Disabled (`403`) with `SCPI_CONSOLE=0`.
```json
{"cmd": "TDIV?"}   →   {"reply": "5.00E-07"}
```
Set-commands return `{"reply": ""}`. Binary queries (`SCDP`, `…:WF?`) are refused
with `400`. Mind the scope's side effects: `Cx:PAVA?` and `Cx:WF?` switch a
hidden channel on, `AVGA?` switches acquisition to average.

## Scope functions

The feature panel is driven by a registry of settings, forms and actions
(`app/features.py`).

Human-readable texts (labels, help, requirements, units, confirmations) come in
English. Add `?lang=ru` to `/api/features/schema` and `/api/features/set` to get
them in Russian. Error messages are always in English.

### `GET /api/features/schema?lang=en`
```json
{"groups":   [{"id": "trigger", "label": "Trigger"}, …],
 "settings": [{"id": "C1.unit", "group": "channels", "label": "Units", "kind": "enum",
               "options": [{"value": "V", "label": "Volts"}, …], "unit": "", "min": null,
               "max": null, "step": null, "help": "", "section": "CH1",
               "readonly": false, "requires": null}, …],
 "forms":    [{"id": "def", "group": "math", "title": "Function", "help": "…",
               "write_only": false, "fields": […]}, …],
 "actions":  [{"id": "frtr", "group": "trigger", "label": "Force trigger",
               "confirm": "", "arg": null}, …]}
```
Group ids: `trigger`, `measure`, `cursor`, `math`, `reference`, `decode`,
`history`, `passfail`, `display`, `timebase`, `channels`, `save`, `system`.
`kind` is `enum`, `bool`, `num`, `int` or `text`; `requires` names the mode a
setting depends on.

### `GET /api/features/group/{group}`
Current values of one group, plus extras some groups have (custom measurements,
statistics, cursor values, history frame count).
```json
{"settings": {"pesu": "OFF", "dtjn": "OFF", "grds": "FULL", "ints.trace": 50.0,
              "ints.grid": 15.0, "menu": true},
 "forms": {}, "extra": {}}
```

### `POST /api/features/set?lang=en`
```json
{"id": "ints.trace", "value": 60}   →   {"ok": true, "value": 60.0, "requires": null}
```
`value` is what the scope reports after the write. If it differs from what you
sent, the scope refused the value; `requires` hints at the mode the setting needs.

### `POST /api/features/form`
Several fields applied together; field names are in the form's schema.
```json
{"id": "def", "values": {"op": "+", "a": "C1", "b": "C2"}}
→ {"ok": true, "sent": ["DEF EQN,'C1+C2'"]}
```
Note: the `def` form turns the math trace on; only the Math key turns it off.

### `POST /api/features/action`
```json
{"id": "frtr"}             →   {"ok": true, "sent": ["FRTR"]}
{"id": "sav", "arg": 3}    →   {"ok": true, "sent": ["*SAV 3"]}
```
Actions: `frtr` force trigger, `pacl` clear measurements, `pfcm` create mask,
`refsa` save reference, `refcl` hide references, `sav` / `rcl` save / recall
setup slot `arg` (1–20), `rst` factory reset.

### `GET /api/features/setup.xml` · `POST /api/features/setup.xml`
Download the scope's full setup, or upload one saved earlier (request body is
the XML, up to 512 KiB).
```sh
curl -o setup.xml http://localhost:8000/api/features/setup.xml
curl --data-binary @setup.xml -H 'content-type: application/xml' \
     http://localhost:8000/api/features/setup.xml
```

### `GET /api/features/math`
The math waveform (not FFT) in screen divisions: `{"div": [...], "n": 700}`.

## Examples

```sh
# switch CH2 off and read CH1's frequency
curl -s -X POST localhost:8000/api/control -H 'content-type: application/json' \
     -d '{"action":"trace","ch":"C2","value":false}'
curl -s localhost:8000/api/measure/C1 | jq .FREQ

# save the screen
curl -s -o screen.png localhost:8000/api/screen.png
```

```python
import requests
base = "http://localhost:8000"
requests.post(f"{base}/api/control", json={"action": "tdiv", "value": 1e-3}).raise_for_status()
w = requests.get(f"{base}/api/waveform", params={"ch": "C1", "points": 1000}).json()["channels"]["C1"]
times = [w["t0"] + i * w["dt"] for i in w["idx"]]
volts = w["v"]
```
