# SDS Web

**English** · [Русский](README.ru.md)

Web UI for Siglent SDS1000X-E oscilloscopes (tested on an SDS1202X-E,
firmware 1.3.27). The scope has no built-in web server (port 80 is closed),
so the UI talks SCPI over TCP 5025.

Docs: [user guide](docs/en/user-guide.md) · [REST API](docs/en/api.md)

![Waveform with cursors, measurements and the control panel](docs/img/main-en.png)

![Scope functions panel, Trigger tab](docs/img/panel-en.png)

## Features

- live vector waveform (min/max envelope, peaks are never lost), 14×8 grid,
  ground, trigger position and level markers; drag the trigger level with the mouse
- mirror of the scope screen (`SCDP`, 800×480)
- A/B cursors: Δt, 1/Δt, ΔV per channel; readout under the mouse pointer
- the scope's automatic measurements (`PAVA? ALL`)
- controls: Run/Stop/Single/Auto, V/div, offset, DC/AC/GND input, probe, BWL 20M,
  invert, timebase, delay, trigger source/slope/level/mode
- acquisition: normal / peak detect / average (4…1024) / Hi-Res, memory depth,
  sin(x)/x or linear interpolation
- **Scope functions** (collapsible panel below the plot), built from the official
  Programming Guide PG01-E02B, all verified on SDS1202X-E fw 1.3.27:
  - trigger: every type (edge, slew, pulse, interval, runt, dropout, video),
    conditions and times, holdoff, DC/AC/LF/HF coupling for CH1/CH2/EXT/EXT5,
    upper level, window, I²C/SPI/UART/CAN/LIN bus trigger, force trigger
  - measurements: any of 23 parameters on the scope screen, channel-to-channel
    (phase, 9 kinds of delay), statistics, counter
  - scope cursors, math (+ − × ÷, integral, derivative, square root, FFT with
    window, units, scale, centre), REFA…REFD references, I²C/SPI/UART/CAN/LIN
    decode with list, frame history, mask test (pass/fail), display (persistence,
    grid, intensity, dots/vectors, menu), zoom, XY, V/A units and probe skew
  - setups: slots 1–20, factory reset, download/upload a full setup snapshot (.xml)
- export: screen PNG, CSV of the full record (up to 14 Mpts)
- SCPI console (turn off with `SCPI_CONSOLE=0`)
- English and Russian UI (RU/EN button in the header; defaults to the browser language)
- REST API, docs at `/api/docs`

## Running

Ready image for amd64 and arm64 (Raspberry Pi, Apple Silicon), built for every
[release](https://github.com/enthru/sds-web/releases):

```sh
docker run -d -p 8000:8000 -e SCOPE_HOST=192.168.100.26 ghcr.io/enthru/sds-web:latest
# http://localhost:8000
```

Or build it yourself: `docker build -t sds-web .`

Locally without a container:

```sh
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
SCOPE_HOST=192.168.100.26 .venv/bin/uvicorn app.main:app --port 8000
```

Kubernetes: `k8s/sds-web.yaml` (Deployment + Service + Ingress). Before applying,
set the Ingress host (and pin `image:` to a release tag if you like). The pod must reach the
scope's LAN address on TCP 5025.

| Variable       | Default          | What it does                                      |
|----------------|------------------|---------------------------------------------------|
| `SCOPE_HOST`   | `192.168.100.26` | scope address                                     |
| `SCOPE_PORT`   | `5025`           | SCPI raw socket                                   |
| `SCPI_CONSOLE` | `1`              | `0` disables arbitrary SCPI commands from the UI  |
| `LIVE_POINTS`  | `14000`          | max points per channel in the live view           |
| `LOG_POLLING`  | `0`              | `1` writes UI polling and k8s probes to the access log |

## When the scope is off

That's normal. The pod stays alive and Ready (`/healthz` doesn't depend on the
scope), the UI shows "Offline" and reconnects by itself once the scope is back.

- after a failed connect, requests get 503 right away without touching the
  network; reconnects back off 1→2→4→5 s, connect timeout 1.5 s
- only transitions are logged: one `offline` line and one `online` line
- the access log skips UI polling and probes; it records controls, console and exports
- `/readyz` tells whether the scope itself is reachable. Don't use it for k8s
  probes, or a switched-off scope takes the UI out of the Service
- after 20 s without requests the scope connection is released: when nobody
  watches the UI, the scope is free for EasyScopeX and scripts

## Scope quirks

- **One connection.** While the SCPI socket is taken, the scope ignores other
  clients. Hence one replica and one uvicorn worker. Any number of browser tabs
  share that connection. While the service runs, EasyScopeX and other scripts
  can't connect.
- **Slow replies.** Each query costs 5–40 ms (sometimes up to 190 ms), strictly one
  at a time. So every second only what changes on its own is polled (channels on/off,
  trigger mode and status); other settings are kept for 3 s, a channel's scaling for
  0.5 s between frames. Any write drops these caches, so UI changes show at once and
  only front-panel changes show late.
- **Queries with side effects.** `Cx:PAVA?` and `Cx:WF?` switch a hidden channel
  back on, and `AVGA?` switches acquisition to average. The driver checks `Cx:TRA?`
  before reading a channel's data and never asks `AVGA?` (the average count comes
  from the `ACQW?` reply).
- **Glued commands.** If two commands land in one receive buffer, the scope takes
  the rest of the buffer as the argument (`TDIV 1E-3\n*OPC?` → silently 1 ns/div).
  The driver waits 60 ms after every set-command.
- **Decimation.** `WFSU SP` only works together with a non-zero `NP`.
- **Dies from a stream of settings.** About a hundred writes within a few minutes
  kill the scope's SCPI service (ping works, 5025 closed); only a power cycle helps.
  Normal UI use is far from that; don't run bulk sweeps. That's also why dragging
  the trigger level sends one command, on release.
- **Fast writes get lost.** Settings arriving more often than every ~0.5 s are
  sometimes silently ignored; the feature panel paces them 0.4 s apart.
- **Times need units.** `HMAG 2e-07` was misread and changed the main timebase;
  `HMAG 200NS` works. The driver always sends times with units.
- **Missing from this firmware's SCPI:** turning the math trace off (`DEF` turns it
  on, only the Math key turns it off; neither `MATH:TRA` nor `:FUNC:TRAC` work),
  turning zoom on (key only), manual cursors (track mode only), reading back decode
  and bus trigger settings (write-only; the UI shows the last ones sent).
  `MTVD` reads back 10× what was written (handled).
- **No authentication.** If anyone else can reach the service, protect the Ingress
  (basic auth / oauth2-proxy) or set `SCPI_CONSOLE=0`.

## Development without the scope

The scope is fragile, so UI work is easier against the simulator (it also turns
channels on from `PAVA?`/`WF?`, like the real one):

```sh
.venv/bin/python -m tools.fake_scope 15026 &
SCOPE_HOST=127.0.0.1 SCOPE_PORT=15026 .venv/bin/uvicorn app.main:app --port 8000
```

Checking registry writes on the real scope (changes settings and restores them,
stops at the first sign of a hang; run small batches):

```sh
.venv/bin/python -m tools.verify_features 192.168.100.26 --gap=0.6 pesu grds dtjn
```

When testing something on the scope, close the UI page: its polling can undo a
setting and fake the result.

UI texts are written in Russian. English translations of the page's own texts
live in `app/static/i18n.js`; those of the feature registry (`app/features.py`)
live in `app/i18n.py`, and the API serves them in the requested language. A new
string goes into the table next to its code.

## Releases

`git tag v0.2.0 && git push origin v0.2.0` — GitHub Actions
(`.github/workflows/release.yml`) builds the image for amd64 and arm64, pushes
it to `ghcr.io/enthru/sds-web` as `0.2.0`, `0.2` and `latest`, and creates the
release with the changes since the previous tag.

## Docker Desktop on macOS

If the container gets `Connection refused` to the scope while the host reaches it,
Docker Desktop isn't allowed on the local network: System Settings → Privacy &
Security → Local Network → enable Docker. k8s doesn't have this problem.

## License

MIT, see [LICENSE](LICENSE).
