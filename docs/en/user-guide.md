# User guide

**English** · [Русский](../ru/user-guide.md) · [REST API](api.md)

SDS Web runs next to a Siglent SDS1000X-E (tested on an SDS1202X-E, fw 1.3.27) and
gives it a browser UI. Start it as described in the [README](../../README.md) and
open `http://<host>:8000`.

## Layout

```
┌ header: model and address · trigger status · Run Stop Single Auto · EN/RU ┐
│ Waveform | Scope screen                         Live ☑   12.8 fps        │ ┌ CH1 ┐
│ ┌──────────────────── plot ───────────────────────┐                      │ │ CH2 │
│ │                                                  │                      │ │ Timebase
│ └──────────────────────────────────────────────────┘                      │ │ Acquisition
│ cursor readout                          Screen PNG · CSV                  │ │ Trigger
│ measurements CH1 FREQ … CH2 DUTY                                          │ │ SCPI console
│ ─────────────────────── (˄) ──────────────────────                        │ └─────┘
│ Scope functions: Trigger Measure Cursors Math/FFT …                       │
└───────────────────────────────────────────────────────────────────────────┘
```

## Header

- **Status** shows the scope's trigger state (`Trig'd`, `Ready`, `Auto`, `Stop`)
  or **Offline** when the scope can't be reached.
- **Run** restarts acquisition in the last trigger mode (Auto or Normal),
  **Stop** freezes it, **Single** waits for one trigger, **Auto** runs Auto Setup.
- **EN / RU** switches the UI language. The first visit follows the browser
  language; the choice is remembered in this browser.

## Waveform view

- The plot has the scope's 14 × 8 grid. Each channel is drawn as a min/max
  envelope, so narrow spikes are never lost to decimation.
- Markers: channel ground on the left edge, trigger position on top, trigger
  level on the right edge with a dashed line.
- **Mouse readout:** hover the plot to see the time and each channel's voltage.
- **Time cursors:** click to set cursor A, click again for B. The line under the
  plot shows A, B, Δt, 1/Δt and ΔV per channel. A third click starts over,
  **Esc** clears.
- **Trigger level:** point at the dashed level line (or its marker on the right);
  the pointer turns into ↕. Drag it, the value is shown next to the line, and the
  level is sent once when you release the button.
- **Live** pauses and resumes polling; the fps counter shows the refresh rate.
- **Screen PNG** saves the scope's own screen, **CSV** the full record of CH1
  (up to 14 Mpts; may take a while).
- Below the plot are the scope's automatic measurements for each enabled channel.

## Scope screen view

A mirror of the scope's display, refreshed about three times a second. Use it
for what the waveform view doesn't draw: math, FFT, references, decoded buses,
mask test, menus.

## Side panel

- **CH1 / CH2:** on/off switch, volts/div (− / +), offset (type a value such as
  `-1.5`, `200m`, `2V`; the `0` button zeroes it), input DC/AC/GND, probe
  attenuation, 20 MHz bandwidth limit, invert.
- **Timebase:** time/div (− / +), trigger delay, and below it the sample rate,
  memory depth and acquisition mode reported by the scope.
- **Acquisition:** normal, peak detect, average (with count), Hi-Res; memory
  depth (the options double when only one channel is on); sin(x)/x or linear
  interpolation.
- **Trigger:** source, edge (rising, falling, both), level (or **50%**), mode
  Auto/Normal.
- **SCPI console:** send any command, queries (ending with `?`) show the reply.
  Binary queries (`SCDP`, `WF?`) are refused. Hidden when the server runs with
  `SCPI_CONSOLE=0`.

Number fields accept SI prefixes: `n`, `u`/`µ`, `m`, `k`, `M`, `G`.

## Scope functions panel

Everything else the scope can do over SCPI, grouped in tabs: Trigger, Measure,
Cursors, Math/FFT, Reference, Decode, History, Mask, Display, Timebase,
Channels, Setups, System.

- Click a tab to open it, click it again (or the round **˄ / ˅** handle on the
  divider above the panel) to fold the panel away. The handle reopens the last
  tab. While the panel is open the plot keeps its size and the page scrolls.
- Most fields apply as soon as you change them. Forms (trigger types, bus
  setup, math function…) apply with **Apply**.
- The line at the top of a tab reports what was sent, or what the scope kept
  if it refused a value.
- An **ⓘ** next to a field means it only works in a certain mode (for example,
  FFT settings need the math function set to FFT); hover it to see which.
- Setups: save/recall slots 1–20, factory reset, and download/upload the whole
  setup as `.xml`. Saving to a slot, recalling and resetting ask for confirmation.

## Things the scope can't do over the network

These firmware limits are not bugs in SDS Web:

- **Math trace off.** **Apply** in Math/FFT → Function turns the math trace on;
  only the **Math** key on the scope turns it off.
- **Zoom on**, **manual cursors**: only from the front panel.
- **Bus decode and bus trigger settings** can be written but not read back; the
  panel shows the last values sent from this page.

## Good to know

- **One client at a time.** The scope serves one SCPI connection, and SDS Web
  holds it while anyone has the page open. Any number of browser tabs is fine.
  EasyScopeX or your own scripts can connect after the page has been closed for
  20 seconds.
- **Settings changed on the front panel** show up in the UI within about 3 s;
  changes made in the UI show at once.
- **Don't hammer settings.** About a hundred writes within a few minutes crash
  the scope's network service until a power cycle. Normal use is far from
  that, but avoid scripts that sweep through many settings quickly.
- **Scope switched off?** The page says Offline and reconnects by itself when
  the scope comes back. After a power cycle the scope may restore older
  settings, so check them.
