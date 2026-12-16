"""Tests for the wind capacity-factor sampler (Global Wind Atlas v3 raster)."""

import pytest

from capacity_factors import get_wind_capacity_factor


def test_onshore_locations_return_plausible_capacity_factors():
    """Land cells: London ~0.31, windier Mid-Wales ~0.59."""
    london = get_wind_capacity_factor(-0.13, 51.51)
    wales = get_wind_capacity_factor(-3.4, 52.4)
    assert 0.2 < london < 0.45
    assert 0.45 < wales < 0.7
    assert wales > london


def test_offshore_locations_return_higher_capacity_factors():
    """Sea cells near Dogger Bank carry offshore figures (~0.6)."""
    dogger = get_wind_capacity_factor(2.0, 54.7)
    assert 0.5 < dogger <= 0.7


def test_location_outside_coverage_raises():
    with pytest.raises(ValueError, match="outside the Global Wind Atlas coverage"):
        get_wind_capacity_factor(0.0, -70.0)  # south of the raster's -58 deg limit


def test_mosaic_gap_raises_instead_of_returning_garbage():
    """The GWA3 mosaic has a known gap in the central North Sea (lon 2-4E, lat 55-57N)."""
    with pytest.raises(ValueError, match="No wind capacity factor data"):
        get_wind_capacity_factor(2.5, 56.5)
