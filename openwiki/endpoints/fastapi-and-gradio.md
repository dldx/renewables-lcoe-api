---
type: Concept
title: API & Gradio Interface
description: The FastAPI endpoint surface, the multi-technology Gradio UI (technology selector, resource-raster capacity-factor estimation, MapLibre location map), and the event-wiring gotchas behind them.
resource: /main.py
tags: [api, fastapi, gradio, ui, maplibre, map, capacity-factor]
timestamp: 2026-12-16T03:10:00Z
---

# API & Gradio Interface

The app is a single FastAPI process (`main.py`) with Gradio mounted at `/`
(`gr.mount_gradio_app`); routes declared before the mount take precedence.

## HTTP Endpoints

| Endpoint | Purpose |
|---|---|
| `GET /solarpv/lcoe` | LCOE for `SolarPVAssumptions` query params. |
| `GET /solarpv/lcoe.json` | Assumptions plus the solved LCOE. |
| `GET /solarpv/capacity_factor.json` | Point sample of the [PVOUT raster](/data/gis-and-capacity-factors.md) divided by 24. |
| `GET /solarpv/cashflow.csv` / `.json` | Full cashflow model export (transposed CSV optional). |
| `GET /resource/{dataset}/{z}/{x}/{y}.png` | XYZ raster tile of a map-overlay dataset (`pvout`, `wind`); see [GIS datasets](/data/gis-and-capacity-factors.md). |
| `GET /solarpv/pvout/{z}/{x}/{y}.png` | Pre-refactor alias of `/resource/pvout/...`, kept for compatibility. |

Invalid tile coordinates return 404; an unknown dataset returns 404.

The API layer exposes only solar assumptions so far. Wind technologies run in
the UI through the same engine but have no dedicated HTTP endpoint yet; the
UI's result JSON therefore leaves `api_call` empty for them.

## Multi-Technology UI

`ui.py` builds one Blocks app for three technologies mapped to their schema
classes in `_TECHNOLOGY_CLASSES`: `Solar PV`, `Onshore Wind`,
`Offshore Wind (Fixed-Bottom)`.

* A technology radio loads each class's DESNZ-calibrated defaults (capacity,
  CAPEX, O&M, WACC, tax, lifetime, tenor, degradation, DSCR) via
  `_technology_defaults`.
* **The capacity factor is not a default** — it is estimated from the resource
  rasters at the current location (see [GIS datasets](/data/gis-and-capacity-factors.md)),
  falling back to the class default when there is no location or no raster
  data (the wind atlas's offshore gaps).
* A single "Show resource layer" checkbox toggles whichever resource overlay
  the technology implies; the map shows exactly one at a time.
* Share URLs carry `technology_name` and `variable_om_per_mwh` alongside the
  solar-era parameters; `get_params` selects the right assumptions class from
  `technology_name` before validating.

### Event-wiring gotchas (each cost a debugging round)

* **Never name a local variable after a Gradio component** when returning an
  update dict: `{capacity_factor: gr.update(...)}` silently became a float key
  after a local `capacity_factor = ...` was introduced, and Gradio rejects
  dicts mixing component and non-component keys ("Returned dictionary included
  some keys as Components"). Hit three times (`get_params`, the technology
  defaults handler twice).
* `gr.Radio` fires **both** `.change` and `.select` on programmatic updates, so
  the defaults handler must be guarded: `app_loaded_state` is flipped to `True`
  only after the full load chain (`get_params` → location estimate → recalc)
  completes, and the handler is a no-op until then. Otherwise a shared URL's
  parameters are clobbered by class defaults.
* The location estimator is chained *after* `get_params` (not a parallel
  `interface.load` listener) so it reads the loaded technology; on a plain load
  `get_params` fills the default location, and the estimator skips when
  latitude/longitude are `None`.
* Recalculation listeners use `trigger_mode="always_last"` so a technology
  switch (defaults + CF update + recalc) collapses to one final run.
* Slider grids must include every technology default: the original grids
  snapped 50 MW → 51 (min 1, step 10), O&M 2.7% → 3%, degradation 0.4% → 0.5%
  and offshore debt 6.25% → 6.5%. Current grids: capacity min 0 step 10;
  O&M and degradation step 0.001; cost of debt/equity step 0.0025.

## MapLibre Location Map

The map is an `<iframe srcdoc>` inside `gr.HTML` — scripts in a srcdoc iframe
always execute, independent of Gradio's HTML handling, and the isolated window
avoids polluting the Gradio page. The basemap is OpenFreeMap's free hosted
`dark` style (`tiles.openfreemap.org`, CORS-open, no key); Carto was dropped.

* **Click-to-pick**: a click posts `{type: 'lcoe-location-pick', lat, lon}` to
  the parent, where a bridge installed by the events' `js` callback writes the
  values into the `#latitude`/`#longitude` inputs and dispatches `input` +
  `change`. The value echo moves the marker without recentering — the iframe
  recognises its own echo by coordinates so the viewport stays put; user
  `dragstart`/`zoomstart` re-enables recentering for the next typed change.
* **Resource overlay**: one raster layer, active dataset follows the selected
  technology via a `lcoe-set-technology` message. Switching hides the outgoing
  layer by computing visibility *after* reassigning `activeDataset` (doing it
  before is a no-op — the classic ordering bug). A single
  `lcoe-overlay-toggle` message drives the checkbox.
* The iframe is `about:srcdoc`, so it derives the app origin from
  `document.referrer` (the parent page URL) rather than from a config message;
  tile URLs are therefore correct on localhost and on the HF Space.
* Basemap labels are repainted white with a dark halo (`improveLabelContrast`)
  so they read over both the dark basemap and the coloured overlay.
* `window.map` and `window.__overlays` are exposed for debugging and tests.
