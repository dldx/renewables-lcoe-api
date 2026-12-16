---
type: Concept
title: GIS Datasets & Capacity-Factor Estimation
description: The resource rasters behind capacity-factor estimation and the map overlays — the Global Solar Atlas PVOUT GeoTIFF, the Global Wind Atlas 3.0 capacity-factor raster (decimated to ~1 km), and the XYZ tile server that serves both.
resource: /pvout_tiles.py
tags: [gis, raster, solar, wind, capacity-factor, maplibre, tiles, global-solar-atlas, global-wind-atlas]
timestamp: 2026-12-16T03:10:00Z
---

# GIS Datasets & Capacity-Factor Estimation

Two rasters back both the capacity-factor estimators and the map overlays.
Both are EPSG:4326 GeoTIFFs under `data/` and tracked via Git LFS.

| Dataset | File | Source / license | Resolution | Values |
|---|---|---|---|---|
| PVOUT | `data/World_PVOUT_GISdata_LTAy_AvgDailyTotals_GlobalSolarAtlas-v2_GEOTIFF/PVOUT.tif` (354 MB) | [Global Solar Atlas v2](https://globalsolaratlas.info) (World Bank/Solargis) | 30 arc-sec (~928 m), 43200x15000, lat -60..65 | kWh/kWp/day, float32, overviews [2,4,8,16,32] |
| Wind CF | `data/Global_Wind_Atlas_v3/gwa3_1km_capacity-factor_IEC2.tif` (110 MB) | [Global Wind Atlas 3.0](https://doi.org/10.11583/DTU.9420803) (DTU/World Bank, CC BY 4.0) | ~1 km (decimated 4x from 250 m), 36065x13983, lat -58.3..81.5 | CF fraction as uint8 DN = CF*255; 255 = nodata |

## Capacity-factor estimators (`capacity_factors.py`)

* `get_solar_capacity_factor(lon, lat)` — PVOUT sample divided by 24.
* `get_wind_capacity_factor(lon, lat)` — wind raster sample divided by 255.
  Raises `ValueError` outside coverage or on the nodata sentinel; the UI
  catches this and falls back to the technology default (verified: switching
  to onshore while parked in the central North Sea gap yields 0.45).

Reference values: PVOUT London 2.81 -> CF 0.117; wind CF London 0.310,
Mid-Wales 0.588, Dogger Bank 0.620, Irish Sea 0.635, Patagonia 0.667.

Note the wind figure is a **gross reference-turbine CF** (IEC Class II at
100 m hub height, no wake/availability/electrical losses), so it runs higher
than DESNZ's net load factors (0.36-0.37 onshore, 0.48 offshore) used for the
calibrated engine defaults.

## Wind raster provenance

The original `gwa3_250_capacityfactor_IEC2.tif` is 14.3 GB (250 m, 144263x55933,
nodata -999, overviews [2,4,8,16]) and never enters git. `decimate_wind_cf.py`
block-decimates it 4x with nodata-aware averaging (masked reads over the
source's 4x overview), stores DN = CF*255 with 255 reserved as nodata (CF
never reaches 1.0), writes LZW + predictor-2 tiled with overviews
[2,4,8,16,32], yielding the committed 110 MB file. The 14 GB download is
deleted after decimation.

GWA capacity-factor rasters are land-and-sea mosaics, but the global mosaic
has genuine regional gaps — a rectangular block in the central North Sea
(lon 2-4E, lat 55-57N) plus parts of the Gulf of Mexico and East China Sea.
Those cells are nodata end-to-end and render transparent. Renewables.ninja
was considered and rejected for this purpose: its downloads are country-level
hourly time series (EU-28 + NO/CH, CC BY-NC) with nothing to rasterise.

## Tile server (`pvout_tiles.py`)

`GET /resource/{dataset}/{z}/{x}/{y}.png` renders XYZ web-mercator tiles from
a dataset registry (`pvout`, `wind`), each with its own path, value scale and
colour ramp:

* Bounds: XYZ row -> EPSG:3857 metres (the first implementation passed degrees
  for x and metres for y — every tile came back transparent; tests now pin a
  data tile and a transparent tile).
* Read: `WarpedVRT(src, crs='EPSG:3857')` window intersection with the tile
  (WarpedVRT forbids boundless reads, so intersect-and-paste), bilinear
  resampling into a 256 px canvas, fully transparent where nodata/outside.
* Colour: piecewise-linear ramp, tuned to read against the dark basemap —
  PVOUT teal->green->lime->yellow->red on 2-7 kWh/kWp/day; wind
  blue->cyan->green->yellow->red on 0.10-0.70 (offshore 0.58-0.66 spread
  across the top of the ramp instead of clamping).
* Alpha 215/255; inserted below the basemap's first symbol layer so labels
  stay legible; integer rasters must be cast to float before `filled(nan)`
  (uint8 + `masked_invalid().filled(np.nan)` raises).
* In-process cache of rendered PNGs (cleared at 512 entries).

Known accepted approximation: the wind raster is 1 km (native 250 m), so at
`maxzoom: 12` tiles are upscaled ~4x — matching the PVOUT pattern; fine for a
context overlay. The wind layer's `attribution` names the Global Wind Atlas
(DTU/World Bank) per CC BY 4.0.

## Map integration

The overlays render in the [MapLibre iframe](/endpoints/fastapi-and-gradio.md)
and follow the selected technology; only one shows at a time. The iframe
derives the app origin from `document.referrer` because `about:srcdoc` cannot
resolve relative tile URLs.
