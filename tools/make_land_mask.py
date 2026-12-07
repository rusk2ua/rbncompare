"""Build backend/app/data/land_mask.bin, the land/sea mask the report maps are drawn from.

    .venv/bin/python tools/make_land_mask.py ~/.local/share/cartopy/shapefiles/natural_earth/physical/ne_50m_land.shp

Source: Natural Earth 1:50m land polygons (public domain, naturalearthdata.com), version 5.1.x. The polygons are
filled with matplotlib (nonzero rule, so lakes cut into the land stay water) on a 0.125° grid: 2880 x 1440 cells,
row 0 at 90°N, column 0 at 180°W. Stored as numpy.packbits, then zlib.
"""
import pathlib
import struct
import sys
import zlib

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.patches import PathPatch  # noqa: E402
from matplotlib.path import Path  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[1]
W, H = 2880, 1440


def polygons(shp):
    """Each record's rings as (n, 2) arrays of lon, lat (ESRI shapefile, shape type 5)."""
    b = pathlib.Path(shp).read_bytes()
    i = 100
    while i < len(b):
        _, length = struct.unpack(">ii", b[i:i + 8])
        rec = b[i + 8:i + 8 + 2 * length]
        i += 8 + 2 * length
        if struct.unpack("<i", rec[:4])[0] != 5:
            continue
        nparts, npts = struct.unpack("<ii", rec[36:44])
        parts = list(struct.unpack(f"<{nparts}i", rec[44:44 + 4 * nparts])) + [npts]
        pts = np.frombuffer(rec[44 + 4 * nparts:44 + 4 * nparts + 16 * npts], "<f8").reshape(-1, 2)
        yield [pts[parts[k]:parts[k + 1]] for k in range(nparts)]


def main(shp):
    fig = plt.figure(figsize=(W / 100, H / 100), dpi=100)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(-180, 180)
    ax.set_ylim(-90, 90)
    ax.axis("off")
    for rings in polygons(shp):
        verts = np.concatenate(rings)
        codes = np.concatenate([[Path.MOVETO] + [Path.LINETO] * (len(r) - 1) for r in rings])
        ax.add_patch(PathPatch(Path(verts, codes), facecolor="black", edgecolor="none", antialiased=False))
    fig.canvas.draw()
    img = np.asarray(fig.canvas.buffer_rgba())[:, :, 0]
    plt.close(fig)
    assert img.shape == (H, W), img.shape
    mask = img < 128
    out = ROOT / "backend/app/data/land_mask.bin"
    out.write_bytes(zlib.compress(np.packbits(mask).tobytes(), 9))
    print(f"{out}: {out.stat().st_size:,} bytes, land {mask.mean():.1%}")


if __name__ == "__main__":
    main(pathlib.Path(sys.argv[1]).expanduser())
