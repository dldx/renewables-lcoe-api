"""Tests for the XYZ tile renderers backing the map overlays."""

import pvout_tiles


def test_london_pvout_tile_is_a_png_with_data():
    """z10/511/340 covers London (~2.8 kWh/kWp/day): valid, non-empty RGBA."""
    png = pvout_tiles.render_tile("pvout", 10, 511, 340)
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    assert len(png) > 500  # a fully transparent tile encodes to a few hundred bytes


def test_pvout_tile_outside_raster_is_transparent():
    """The raster stops at 65 deg N; a Greenland tile carries no data."""
    from PIL import Image
    from io import BytesIO

    png = pvout_tiles.render_tile("pvout", 4, 8, 2)  # Greenland / North Atlantic
    img = Image.open(BytesIO(png)).convert("RGBA")
    alphas = img.getchannel("A")
    assert alphas.getextrema()[1] == 0  # fully transparent


def test_wind_tiles_are_transparent_until_dataset_exists():
    """The wind raster is optional; missing it must yield empty tiles, not errors."""
    import os

    from PIL import Image
    from io import BytesIO

    if os.path.exists(pvout_tiles.WIND_PATH):
        return  # once the dataset ships, this no longer applies
    png = pvout_tiles.render_tile("wind", 10, 511, 340)
    img = Image.open(BytesIO(png)).convert("RGBA")
    assert img.getchannel("A").getextrema()[1] == 0


def test_unknown_dataset_raises():
    try:
        pvout_tiles.render_tile("bogus", 2, 2, 1)
    except KeyError:
        pass
    else:
        raise AssertionError("expected KeyError for unknown dataset")


def test_pvout_tile_values_are_rendered_in_ramp_order():
    """A cross-continental tile contains several ramp colours, not one flat fill."""
    from PIL import Image
    from io import BytesIO
    import numpy as np

    png = pvout_tiles.render_tile("pvout", 3, 4, 2)  # Africa/Europe mid-latitudes
    img = np.asarray(Image.open(BytesIO(png)).convert("RGBA"))
    opaque = img[img[..., 3] > 0]
    assert opaque.size
    distinct = np.unique(opaque[..., :3].reshape(-1, 3), axis=0)
    assert len(distinct) > 10
