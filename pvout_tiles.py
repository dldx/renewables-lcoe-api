"""On-the-fly XYZ raster tiles from the app's resource GeoTIFFs.

Two datasets are served for the UI's MapLibre overlays:

* ``pvout`` — Global Solar Atlas long-term-average PVOUT (kWh/kWp/day), the
  same raster used for capacity-factor lookups in ``capacity_factors.py``.
* ``wind``  — Global Wind Atlas v3 capacity factor for an IEC Class II
  turbine (0-1), decimated to ~1 km from the 250 m original
  (data.dtu.dk/DOI 10.11583/DTU.9420803, CC BY 4.0).

Both render as web-mercator XYZ tiles so no second coordinate system or
derived tile archive needs shipping.
"""

import math

import numpy as np
import rasterio
from PIL import Image
from rasterio.enums import Resampling
from rasterio.vrt import WarpedVRT

PVOUT_PATH = (
    "data/World_PVOUT_GISdata_LTAy_AvgDailyTotals_GlobalSolarAtlas-v2_GEOTIFF/"
    "PVOUT.tif"
)
WIND_PATH = (
    "data/Global_Wind_Atlas_v3/gwa3_1km_capacity-factor_IEC2.tif"
)

# Tiles are served beyond the raster's native resolution; MapLibre upscales.
MAX_SOURCE_ZOOM = 12
TILE_SIZE = 256

# PVOUT colour scale in kWh/kWp/day: London ~2.8, UK range 2.2-3.0,
# world range ~1.5-8.0 (Atacama-desert peaks).
V_MIN = 2.0
V_MAX = 7.0

# Colour ramp stops (t, r, g, b), tuned to read against the dark basemap:
# teal -> green -> lime -> yellow -> orange -> red. Values below V_MIN clamp
# to the teal end (e.g. the UK at ~2.2-2.9 kWh/kWp/day).
_RAMP = [
    (0.00, 20, 130, 165),
    (0.30, 30, 190, 150),
    (0.50, 160, 220, 60),
    (0.70, 245, 215, 60),
    (0.85, 240, 130, 40),
    (1.00, 220, 45, 45),
]

# Wind capacity factor scale (fraction): UK onshore ~0.25-0.35, offshore
# North Sea ~0.58-0.66, world range ~0.05-0.70 for an IEC Class II turbine
# at 100 m hub height. The layer covers land and sea grid cells.
_WIND_V_MIN = 0.10
_WIND_V_MAX = 0.70

# Blue -> cyan -> green -> yellow -> orange -> red; bright enough to read
# against the dark basemap at every value.
_WIND_RAMP = [
    (0.00, 40, 70, 180),
    (0.25, 30, 150, 200),
    (0.50, 60, 200, 120),
    (0.70, 235, 220, 60),
    (0.85, 240, 130, 40),
    (1.00, 220, 45, 45),
]


def _ramp_arrays(stops):
    t = [s[0] for s in stops]
    rgb = np.array([[s[1], s[2], s[3]] for s in stops], dtype=np.float64)
    return np.array(t), rgb


_RAMP_T, _RAMP_RGB = _ramp_arrays(_RAMP)
_WIND_RAMP_T, _WIND_RAMP_RGB = _ramp_arrays(_WIND_RAMP)

DATASETS = {
    "pvout": {
        "path": PVOUT_PATH,
        "vmin": V_MIN,
        "vmax": V_MAX,
        "scale": 1.0,
        "ramp_t": _RAMP_T,
        "ramp_rgb": _RAMP_RGB,
    },
    # Stored as uint8 DN = CF * 255 (255 = nodata) to keep the file small
    "wind": {
        "path": WIND_PATH,
        "vmin": _WIND_V_MIN,
        "vmax": _WIND_V_MAX,
        "scale": 1.0 / 255.0,
        "nodata": 255,
        "ramp_t": _WIND_RAMP_T,
        "ramp_rgb": _WIND_RAMP_RGB,
    },
}

_TILE_CACHE: dict = {}
_CACHE_MAX = 512


def _tile_bounds_3857(z: int, x: int, y: int) -> tuple[float, float, float, float]:
    """EPSG:3857 bounds (left, bottom, right, top) of an XYZ tile, in metres."""
    n = 2**z
    left = x / n * 2 * 20037508.342789244 - 20037508.342789244
    right = (x + 1) / n * 2 * 20037508.342789244 - 20037508.342789244

    def _tile_row_to_mercator_y(row: float) -> float:
        lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * row / n))))
        return math.log(math.tan(math.pi / 4 + math.radians(lat) / 2)) * 6378137.0

    top = _tile_row_to_mercator_y(y)
    bottom = _tile_row_to_mercator_y(y + 1)
    return left, bottom, right, top


def _apply_ramp(values: np.ndarray, ramp_t: np.ndarray, ramp_rgb: np.ndarray,
                vmin: float, vmax: float) -> np.ndarray:
    """Map values to RGB via the ramp; returns (H, W, 3) uint8."""
    t = np.clip((values - vmin) / (vmax - vmin), 0.0, 1.0)
    rgb = np.empty(values.shape + (3,), dtype=np.uint8)
    for channel in range(3):
        rgb[..., channel] = np.interp(t, ramp_t, ramp_rgb[:, channel])
    return rgb


def render_tile(dataset: str, z: int, x: int, y: int) -> bytes:
    """Render one XYZ tile of a dataset as an RGBA PNG; transparent if no data."""
    spec = DATASETS[dataset]
    cache_key = (dataset, z, x, y)
    cached = _TILE_CACHE.get(cache_key)
    if cached is not None:
        return cached

    left, bottom, right, top = _tile_bounds_3857(z, x, y)
    rgba = np.zeros((TILE_SIZE, TILE_SIZE, 4), dtype=np.uint8)

    try:
        src_ctx = rasterio.open(spec["path"])
    except Exception:
        # Dataset not shipped/available yet: render an empty tile
        return _encode_png(rgba)

    with src_ctx as src, WarpedVRT(
        src, crs="EPSG:3857", resampling=Resampling.average
    ) as vrt:
        # WarpedVRT does not permit boundless reads, so intersect the tile with
        # the raster's extent and paste the rendered part into the canvas.
        vb = vrt.bounds
        ix_left = max(left, vb.left)
        ix_right = min(right, vb.right)
        ix_bottom = max(bottom, vb.bottom)
        ix_top = min(top, vb.top)
        if ix_left < ix_right and ix_bottom < ix_top:
            tile_w = right - left
            tile_h = top - bottom
            out_w = min(
                TILE_SIZE, max(1, int(np.ceil((ix_right - ix_left) / tile_w * TILE_SIZE)))
            )
            out_h = min(
                TILE_SIZE, max(1, int(np.ceil((ix_top - ix_bottom) / tile_h * TILE_SIZE)))
            )
            window = rasterio.windows.from_bounds(
                ix_left, ix_bottom, ix_right, ix_top, transform=vrt.transform
            )
            data = vrt.read(
                1,
                window=window,
                out_shape=(out_h, out_w),
                resampling=Resampling.bilinear,
            )
            values = np.ma.masked_invalid(
                np.ma.asarray(data).astype("float64")
            ).filled(np.nan)
            nodata = spec.get("nodata")
            if nodata is not None:
                values = np.where(np.asarray(data) == nodata, np.nan, values)
            values = values * spec.get("scale", 1.0)
            valid = np.isfinite(values)
            if valid.any():
                ox = int(np.floor((ix_left - left) / tile_w * TILE_SIZE))
                oy = int(np.floor((top - ix_top) / tile_h * TILE_SIZE))
                sub = np.zeros((out_h, out_w, 4), dtype=np.uint8)
                sub[..., :3] = _apply_ramp(
                    np.where(valid, values, spec["vmin"]),
                    spec["ramp_t"],
                    spec["ramp_rgb"],
                    spec["vmin"],
                    spec["vmax"],
                )
                # Semi-transparent so basemap context stays readable underneath
                sub[..., 3] = np.where(valid, 215, 0).astype(np.uint8)
                rgba[oy : oy + out_h, ox : ox + out_w] = sub

    png = _encode_png(rgba)

    if len(_TILE_CACHE) >= _CACHE_MAX:
        _TILE_CACHE.clear()
    _TILE_CACHE[cache_key] = png
    return png


def render_pvout_tile(z: int, x: int, y: int) -> bytes:
    """Back-compat wrapper for the original PVOUT-only renderer."""
    return render_tile("pvout", z, x, y)


def _encode_png(rgba: np.ndarray) -> bytes:
    from io import BytesIO

    buffer = BytesIO()
    Image.fromarray(rgba, mode="RGBA").save(buffer, format="PNG", optimize=True)
    return buffer.getvalue()
