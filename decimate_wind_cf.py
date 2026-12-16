"""Decimate the Global Wind Atlas 3.0 capacity-factor GeoTIFF for map tiles.

The original global 250 m raster (`gwa3_250_capacity-factor_IEC2.tif`,
~14 GB from data.dtu.dk/DOI 10.11583/DTU.9420803) is far too large to keep in
the repository. This decimates it ~4x to roughly 1 km — matching the
resolution of the PVOUT raster — and stores capacity factors as uint8
(DN = CF * 255, 255 reserved as nodata) with LZW compression, which brings
the file down to a size that can live in Git LFS alongside the app.

Usage:
    python decimate_wind_cf.py <path-to-gwa3 tif>

Only the decimated output (data/Global_Wind_Atlas_v3/gwa3_1km_capacity-factor_IEC2.tif)
is committed; the original download should be deleted afterwards.
"""

import os
import sys

import numpy as np
import rasterio
from rasterio import windows
from rasterio.enums import Resampling

SRC = sys.argv[1] if len(sys.argv) > 1 else "gwa3_250_capacityfactor_IEC2.tif"
DST = "data/Global_Wind_Atlas_v3/gwa3_1km_capacity-factor_IEC2.tif"
FACTOR = 4
NODATA_DN = 255  # CF never reaches 1.0, so DN 255 is a safe sentinel
DST_ROWS_PER_CHUNK = 256


def main() -> None:
    with rasterio.open(SRC) as src:
        print(
            f"source: {src.width}x{src.height}, res={src.res}, "
            f"nodata={src.nodata}, overviews={src.overviews(1)}"
        )
        out_w = src.width // FACTOR
        out_h = src.height // FACTOR
        out_transform = src.transform * src.transform.scale(FACTOR, FACTOR)

        dst = rasterio.open(
            DST,
            "w",
            driver="GTiff",
            width=out_w,
            height=out_h,
            count=1,
            dtype="uint8",
            crs=src.crs,
            transform=out_transform,
            nodata=NODATA_DN,
            compress="LZW",
            predictor=2,
            tiled=True,
            blockxsize=512,
            blockysize=512,
        )

        for r0 in range(0, out_h, DST_ROWS_PER_CHUNK):
            r1 = min(out_h, r0 + DST_ROWS_PER_CHUNK)
            win = windows.Window(
                col_off=0,
                row_off=r0 * FACTOR,
                width=src.width,
                height=(r1 - r0) * FACTOR,
            )
            # masked=True: nodata (-999) is excluded from the average and masked
            data = src.read(
                1,
                window=win,
                out_shape=(r1 - r0, out_w),
                resampling=Resampling.average,
                masked=True,
            )
            dn = np.clip(data.filled(0.0) * 255, 0, 254).astype("uint8")
            dn[np.ma.getmaskarray(data)] = NODATA_DN
            dst.write(dn, 1, window=windows.Window(0, r0, out_w, r1 - r0))
            if (r0 // DST_ROWS_PER_CHUNK) % 40 == 0:
                print(f"  rows {r0}/{out_h}", flush=True)

        dst.build_overviews([2, 4, 8, 16, 32], Resampling.average)
        dst.close()

    print(f"done: {DST} ({os.path.getsize(DST) / 1e6:.1f} MB)", flush=True)


if __name__ == "__main__":
    main()
