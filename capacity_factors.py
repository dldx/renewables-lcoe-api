import rasterio

pv_output = rasterio.open('data/World_PVOUT_GISdata_LTAy_AvgDailyTotals_GlobalSolarAtlas-v2_GEOTIFF/PVOUT.tif')

wind_capacity_factor = rasterio.open(
    'data/Global_Wind_Atlas_v3/gwa3_1km_capacity-factor_IEC2.tif'
)

# The decimated wind raster stores CF as uint8 DN = CF * 255, with 255
# reserved as nodata (e.g. the mosaic's offshore gaps).
_WIND_NODATA_DN = 255


def get_solar_capacity_factor(longitude: float, latitude: float) -> float:
    """Get the solar capacity factor for a given latitude and longitude by reading from a raster GEOTIFF file.

    This file contains the average daily solar radiation in kWh/kWp globally, and is sourced from the Global Solar Atlas.

    To convert this to a capacity factor, we divide by 24 hours.

    Args:
        longitude (float): The longitude.
        latitude (float): The latitude.

    Returns:
        float: The solar capacity factor.
    """

    capacity_factor = float(next(pv_output.sample([(longitude, latitude)]))[0]/24)

    return capacity_factor


def get_wind_capacity_factor(longitude: float, latitude: float) -> float:
    """Get the wind capacity factor at a location from the Global Wind Atlas v3 raster.

    The raster holds the capacity factor of an IEC Class II reference turbine
    at 100 m hub height, for both onshore and offshore grid cells (DTU/World
    Bank, CC BY 4.0).

    Args:
        longitude (float): The longitude.
        latitude (float): The latitude.

    Returns:
        float: The wind capacity factor.

    Raises:
        ValueError: If the location is outside the atlas coverage or has no data.
    """

    bounds = wind_capacity_factor.bounds
    if not (
        bounds.left <= longitude <= bounds.right
        and bounds.bottom <= latitude <= bounds.top
    ):
        raise ValueError(
            "Location is outside the Global Wind Atlas coverage "
            f"({bounds.left:.0f}..{bounds.right:.0f} E, {bounds.bottom:.0f}..{bounds.top:.0f} N)"
        )

    value = float(next(wind_capacity_factor.sample([(longitude, latitude)]))[0])
    if value == _WIND_NODATA_DN:
        raise ValueError(
            "No wind capacity factor data at this location "
            "(the Global Wind Atlas mosaic has gaps in some offshore areas)"
        )

    return value / 255.0