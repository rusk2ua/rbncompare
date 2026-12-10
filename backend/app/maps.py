"""Maps for the report: where the skimmers that heard each station are, and where each station was louder.

The maps use the azimuthal equidistant projection centered on the reference station (or the first station with a
position): a straight line from the center is the great-circle path (the beam heading), and the distance from the
center is true, so the rings are the distance zones used elsewhere in the report. Land is drawn from a 0.125° mask
of Natural Earth 1:50m land (public domain; tools/make_land_mask.py).

The PDF gets static small multiples (static_reach, static_louder, via charts.all_charts); the HTML report gets the
same maps as interactive figures (widget), with band, station and pair choices, an hour slider with the day/night
terminator, and details for each skimmer on hover.
"""
import base64
import functools
import html
import io
import json
import math
import pathlib
import zlib

import numpy as np
import pandas as pd

EARTH_KM = 6371.0
HALF_KM = math.pi * EARTH_KM  # the antipode
RINGS = [1000, 3000, 6000, 9000, 12000, 15000, 18000]  # the report's distance zones, then every 3000 km
LAND_FILE = pathlib.Path(__file__).parent / "data" / "land_mask.bin"
MASK_W, MASK_H, MASK_PER_DEG = 2880, 1440, 8
LOUDER_MIN_PAIRS = 3  # a skimmer is shown on the "louder" map with at least this many pairs on the band
LOUDER_CLIP_DB = 15  # color saturates at this difference
INTERACTIVE = {"map_reach": "reach", "map_louder": "louder"}
LAND_RGB, OCEAN_RGB = (0.55, 0.54, 0.50), (0.93, 0.95, 0.97)
LAND_ALPHA = 0.42
RING_LABEL_DEG = 200  # ring labels to the south-southwest, usually open ocean from North America and Europe


@functools.lru_cache(maxsize=1)
def land():
    raw = zlib.decompress(LAND_FILE.read_bytes())
    bits = np.unpackbits(np.frombuffer(raw, np.uint8))[:MASK_W * MASK_H]
    return bits.reshape(MASK_H, MASK_W).astype(np.float32)


def forward(lat, lon, lat0, lon0):
    """(x, y): km east and north of the center on the map."""
    p, l_ = np.radians(np.asarray(lat, float)), np.radians(np.asarray(lon, float))
    p0, l0 = math.radians(lat0), math.radians(lon0)
    cosc = np.clip(math.sin(p0) * np.sin(p) + math.cos(p0) * np.cos(p) * np.cos(l_ - l0), -1, 1)
    c = np.minimum(np.arccos(cosc), math.pi - 1e-6)
    k = np.where(c < 1e-9, 1.0, c / np.sin(np.maximum(c, 1e-9)))
    x = k * np.cos(p) * np.sin(l_ - l0)
    y = k * (math.cos(p0) * np.sin(p) - math.sin(p0) * np.cos(p) * np.cos(l_ - l0))
    return x * EARTH_KM, y * EARTH_KM


def inverse(x, y, lat0, lon0):
    """(lat, lon) in degrees of map points x, y (km)."""
    X, Y = np.asarray(x, float) / EARTH_KM, np.asarray(y, float) / EARTH_KM
    rho = np.maximum(np.hypot(X, Y), 1e-12)
    p0, l0 = math.radians(lat0), math.radians(lon0)
    s, c = np.sin(rho), np.cos(rho)
    lat = np.arcsin(np.clip(c * math.sin(p0) + Y * s * math.cos(p0) / rho, -1, 1))
    lon = l0 + np.arctan2(X * s, rho * math.cos(p0) * c - Y * math.sin(p0) * s)
    return np.degrees(lat), (np.degrees(lon) + 180) % 360 - 180


def bearing(x, y):
    """Bearing from the center in degrees (true on this projection)."""
    return np.degrees(np.arctan2(x, y)) % 360


@functools.lru_cache(maxsize=8)
def land_fraction(lat0, lon0, radius, px):
    """(land, disk): (px, px) arrays, the share of each pixel that is land and that is on the map disk (2x2
    supersampled). Row 0 is north."""
    n = 2 * px
    v = (np.arange(n) + 0.5) / n * 2 * radius - radius
    X, Y = np.meshgrid(v, -v)
    inside = np.hypot(X, Y) <= min(radius, HALF_KM)
    lat, lon = inverse(X, Y, lat0, lon0)
    r = np.clip(((90 - lat) * MASK_PER_DEG).astype(int), 0, MASK_H - 1)
    c = np.clip(((lon + 180) * MASK_PER_DEG).astype(int), 0, MASK_W - 1)
    f = np.where(inside, land()[r, c], 0).reshape(px, 2, px, 2).mean(axis=(1, 3))
    disk = inside.reshape(px, 2, px, 2).mean(axis=(1, 3))
    return f, disk


# ------------------------------------------------------------------ data
def center(T, meta):
    """(lat, lon, call) of the map center: the reference, else the first station with a position, else the middle of
    the skimmers (call None)."""
    st = T["stations"].set_index("call")
    for c in [meta.get("reference")] + list(meta["calls"]):
        if c in st.index and pd.notna(st.loc[c, "lat"]) and pd.notna(st.loc[c, "lon"]):
            return float(st.loc[c, "lat"]), float(st.loc[c, "lon"]), c
    sk = T.get("skimmer_locations")
    if sk is None or not len(sk):
        return 40.0, -95.0, None
    p, l_ = np.radians(sk.lat.to_numpy(float)), np.radians(sk.lon.to_numpy(float))
    v = np.array([np.cos(p) * np.cos(l_), np.cos(p) * np.sin(l_), np.sin(p)]).mean(axis=1)
    return float(np.degrees(np.arctan2(v[2], np.hypot(v[0], v[1])))), float(np.degrees(np.arctan2(v[1], v[0]))), None


def _skimmers(T, meta, lat0, lon0):
    sk = T.get("skimmer_locations")
    spots = T.get("spots_kept")
    if sk is None or not len(sk) or spots is None or not len(spots):
        return None
    sk = sk[sk.skimmer.isin(set(spots.skimmer))].reset_index(drop=True).copy()
    if not len(sk):
        return None
    sk["x"], sk["y"] = forward(sk.lat, sk.lon, lat0, lon0)
    sk["km"] = np.hypot(sk.x, sk.y)
    sk["brg"] = bearing(sk.x, sk.y)
    return sk


def map_radius(sk):
    """Map radius (km): the farthest skimmer plus a margin, rounded up to 1000 km; 4000 km at least."""
    far = float(sk.km.max()) if sk is not None and len(sk) else 9000
    return float(min(HALF_KM, max(4000, math.ceil(far * 1.05 / 1000) * 1000)))


def _stations(T, meta, lat0, lon0):
    st = T["stations"]
    st = st[st.lat.notna() & st.lon.notna()]
    out = []
    for r in st.itertuples():
        x, y = forward(r.lat, r.lon, lat0, lon0)
        out.append((r.call, float(x), float(y), float(r.lat), float(r.lon)))
    return out


def louder_table(T):
    """Per pair, band and skimmer: pairs and median difference A minus B (dB), from the paired SNR table."""
    P = T.get("paired_snr")
    cols = ["pair", "a", "b", "band", "skimmer", "pairs", "median_db"]
    if P is None or not len(P):
        return pd.DataFrame(columns=cols)
    g = P.groupby(["pair", "band", "skimmer"], observed=True).d_db.agg(["size", "median"]).reset_index()
    g.columns = ["pair", "band", "skimmer", "pairs", "median_db"]
    g = g[g.pairs >= LOUDER_MIN_PAIRS]
    ab = g.pair.str.split(" vs ", n=1, expand=True)
    g.insert(1, "a", ab[0] if len(g) else [])
    g.insert(2, "b", ab[1] if len(g) else [])
    return g[cols]


def headline_pairs(T, meta, band, limit=4):
    """Pairs with the most skimmers on the band (each skimmer with LOUDER_MIN_PAIRS pairs), as (a, b)."""
    L = louder_table(T)
    L = L[L.band == band]
    if not len(L):
        return []
    k = L.groupby(["a", "b"]).skimmer.nunique().sort_values(ascending=False)
    k = k[k >= 5]
    order = {c: i for i, c in enumerate(meta["calls"])}
    pairs = sorted(k.index[:limit], key=lambda p: (order.get(p[0], 9), order.get(p[1], 9)))
    return list(pairs)


def map_data(T, meta):
    """Everything the interactive maps need, compactly: positions are projected here, the browser only draws."""
    import charts
    lat0, lon0, ccall = center(T, meta)
    sk = _skimmers(T, meta, lat0, lon0)
    if sk is None:
        return None
    R = map_radius(sk)
    calls, bands = list(meta["calls"]), list(meta["bands"])
    si = {s: i for i, s in enumerate(sk.skimmer)}
    t = T["spots_kept"]
    t = t[t.skimmer.isin(si)].assign(hour=lambda d: pd.to_datetime(d.date).dt.floor("h"))
    start, end = pd.Timestamp(meta["start"]), pd.Timestamp(meta["end"])
    hours = list(pd.date_range(start, end - pd.Timedelta(hours=1), freq="h"))
    hi = {h: i + 1 for i, h in enumerate(hours)}
    ci, bi = {c: i for i, c in enumerate(calls)}, {b: i + 1 for i, b in enumerate(bands)}
    reach = []
    for keys, bcol, hcol in [(["call", "band", "hour", "skimmer"], True, True), (["call", "band", "skimmer"], True, False),
                             (["call", "hour", "skimmer"], False, True), (["call", "skimmer"], False, False)]:
        g = t.groupby(keys, observed=True).snr.agg(["size", "median"]).reset_index()
        for r in g.itertuples(index=False):
            d = r._asdict()
            if hcol and d["hour"] not in hi:
                continue
            reach += [ci[d["call"]], bi.get(str(d["band"]), 0) if bcol else 0, hi[d["hour"]] if hcol else 0,
                      si[d["skimmer"]], int(d["size"]), int(round(d["median"]))]
    L = louder_table(T)
    L = L[L.skimmer.isin(si) & L.a.isin(ci) & L.b.isin(ci)]
    pairs = sorted({(a, b) for a, b in zip(L.a, L.b)}, key=lambda p: (ci[p[0]], ci[p[1]]))
    pi = {p: i for i, p in enumerate(pairs)}
    louder = []
    for r in L.itertuples(index=False):
        louder += [pi[(r.a, r.b)], bi[str(r.band)], si[r.skimmer], int(r.pairs), round(float(r.median_db), 1)]
    hb = charts.headline_band(T, meta)
    hp = headline_pairs(T, meta, hb) if hb else []
    day = {h: h.strftime("%a")[:3] for h in hours}
    return {
        "center": {"lat": round(lat0, 3), "lon": round(lon0, 3), "call": ccall}, "R": R,
        "calls": calls, "colors": [charts.COLORS[i % 5] for i in range(len(calls))], "bands": bands,
        # Only stations with spots can be chosen (colors stay by entry order, as in the other charts).
        "heard": [c for c in calls if c in set(t.call)],
        "reference": meta.get("reference"), "headline": hb,
        "hours": [f"{day[h]} {h:%H}00Z" for h in hours], "hoursUtc": [int(h.timestamp() * 1000) for h in hours],
        "sk": [[s, round(float(x)), round(float(y)), rg, round(float(k)), round(float(b)), round(float(la), 4),
                round(float(lo), 4)] for s, x, y, rg, k, b, la, lo in zip(sk.skimmer, sk.x, sk.y, sk.region, sk.km,
                                                                       sk.brg, sk.lat, sk.lon)],
        "st": [[c, round(x), round(y), round(la, 4), round(lo, 4)]
               for c, x, y, la, lo in _stations(T, meta, lat0, lon0)],
        "reach": reach, "pairs": [list(p) for p in pairs], "louder": louder,
        "firstPair": list(hp[0]) if hp else (list(pairs[0]) if pairs else None),
        "landPng": base64.b64encode(land_png(lat0, lon0, R, 800)).decode(),
        "clipDb": LOUDER_CLIP_DB, "minPairs": LOUDER_MIN_PAIRS,
    }


def land_png(lat0, lon0, R, px):
    """Transparent PNG of the land on the map disk (ocean and everything else drawn by the page)."""
    import matplotlib.pyplot as plt
    frac, _ = land_fraction(round(lat0, 3), round(lon0, 3), R, px)
    a = frac * LAND_ALPHA
    img = np.zeros((px, px, 4))
    img[..., 0], img[..., 1], img[..., 2], img[..., 3] = (*LAND_RGB, a)
    b = io.BytesIO()
    plt.imsave(b, img, format="png")
    return b.getvalue()


# ------------------------------------------------------------------ static (PDF)
def _base(ax, lat0, lon0, R, px=420):
    import matplotlib.patches as mp
    import charts
    frac, disk = land_fraction(round(lat0, 3), round(lon0, 3), R, px)
    img = np.ones((px, px, 4))
    img[..., :3] = OCEAN_RGB
    f = (frac / np.maximum(disk, 1e-9))[..., None]
    img[..., :3] = img[..., :3] * (1 - LAND_ALPHA * f) + np.array(LAND_RGB) * LAND_ALPHA * f
    img[..., 3] = disk
    ax.imshow(img, extent=(-R, R, -R, R), interpolation="bilinear", zorder=0)
    for k in RINGS:
        if k < R * 0.98:
            ax.add_patch(mp.Circle((0, 0), k, fill=False, lw=0.5, ec="#8a8984", ls=(0, (2, 2)), zorder=1))
            a = math.radians(RING_LABEL_DEG)
            ax.text(k * math.sin(a), k * math.cos(a), f"{k:,} km" if k < 10000 else f"{k // 1000}k km", fontsize=5.5, color=charts.MUTED,
                    ha="center", va="center", zorder=1,
                    bbox=dict(boxstyle="round,pad=0.1", fc=OCEAN_RGB, ec="none", alpha=0.8))
    ax.add_patch(mp.Circle((0, 0), R, fill=False, lw=0.6, ec="#b9b8b1", zorder=1))
    for b, lab in [(0, "N"), (90, "E"), (180, "S"), (270, "W")]:
        a = math.radians(b)
        ax.text(1.07 * R * math.sin(a), 1.07 * R * math.cos(a), lab, fontsize=6.5, color=charts.MUTED,
                ha="center", va="center")
    ax.set_xlim(-1.13 * R, 1.13 * R)
    ax.set_ylim(-1.13 * R, 1.13 * R)
    ax.set_aspect("equal")
    ax.axis("off")


def _station_marks(ax, stations, calls):
    import charts
    for c, x, y, *_ in stations:
        i = calls.index(c) if c in calls else 0
        ax.plot(x, y, marker="^", ms=6, mfc=charts.COLORS[i % 5], mec="#1b1b19", mew=0.6, zorder=5, ls="none")


def _snr_size(snr):
    return 4 + np.clip((np.asarray(snr, float) - 3) / 32, 0, 1) * 30  # points², 3 dB → 4, 35 dB → 34


def _grid(n):
    cols = 1 if n == 1 else 2 if n in (2, 4) else 3
    return math.ceil(n / cols), cols


def static_reach(T, meta):
    """Small multiples: one map per station heard, all bands, dot size by median SNR."""
    import matplotlib.pyplot as plt
    import charts
    lat0, lon0, ccall = center(T, meta)
    sk = _skimmers(T, meta, lat0, lon0)
    heard = [c for c in meta["calls"] if c in set(T["spots_kept"].call)]
    if sk is None or not heard:
        return None
    R = map_radius(sk)
    g = T["spots_kept"].groupby(["call", "skimmer"]).snr.median().rename("snr").reset_index()
    g = g.merge(sk, on="skimmer")
    rows, cols = _grid(len(heard))
    fig, axes = plt.subplots(rows, cols, figsize=(7.2, 3.6 * rows if cols > 1 else 6.2), squeeze=False)
    stations = _stations(T, meta, lat0, lon0)
    for i, ax in enumerate(axes.flat):
        if i >= len(heard):
            ax.axis("off")
            continue
        c = heard[i]
        d = g[g.call == c].sort_values("snr")
        _base(ax, lat0, lon0, R)
        ax.scatter(d.x, d.y, s=_snr_size(d.snr), c=charts.COLORS[meta["calls"].index(c) % 5], ec="white", lw=0.4,
                   zorder=3, alpha=0.9)
        _station_marks(ax, [s for s in stations if s[0] == c], meta["calls"])
        ax.set_title(f"{c}: {len(d)} skimmers", fontsize=9, loc="left")
    for s, lab in [(5, "5 dB"), (20, "20 dB"), (35, "35 dB")]:
        axes.flat[0].scatter([], [], s=_snr_size(s), c="#8a8984", ec="white", label=lab)
    fig.legend(*axes.flat[0].get_legend_handles_labels(), loc="lower center", ncol=3, fontsize=7,
               title="Median SNR at the skimmer", title_fontsize=7, bbox_to_anchor=(0.5, -0.02))
    where = f"centered on {ccall}" if ccall else "centered on the skimmers"
    fig.suptitle(f"Where the skimmers that heard each station are (all bands; map {where})", x=0.01, ha="left",
                 fontweight="bold", fontsize=10)
    fig.tight_layout(rect=(0, 0.05, 1, 0.97))
    return charts.png(fig)


def diverging(ca, cb, mid="#c9c8c2"):
    from matplotlib.colors import LinearSegmentedColormap
    return LinearSegmentedColormap.from_list("d", [ca, mid, cb])


def static_louder(T, meta):
    """Small multiples for the headline band: for each pair, each skimmer colored by which station was louder there."""
    import matplotlib.pyplot as plt
    import charts
    hb = charts.headline_band(T, meta)
    pairs = headline_pairs(T, meta, hb) if hb else []
    lat0, lon0, ccall = center(T, meta)
    sk = _skimmers(T, meta, lat0, lon0)
    if not pairs or sk is None:
        return None
    R = map_radius(sk)
    L = louder_table(T)
    L = L[L.band == hb].merge(sk, on="skimmer")
    rows, cols = _grid(len(pairs))
    fig, axes = plt.subplots(rows, cols, figsize=(7.2, 3.9 * rows if cols > 1 else 6.4), squeeze=False)
    stations = _stations(T, meta, lat0, lon0)
    calls = meta["calls"]
    for i, ax in enumerate(axes.flat):
        if i >= len(pairs):
            ax.axis("off")
            continue
        a, b = pairs[i]
        d = L[(L.a == a) & (L.b == b)]
        d = d.reindex(d.median_db.abs().sort_values().index)
        ca, cb = charts.COLORS[calls.index(a) % 5], charts.COLORS[calls.index(b) % 5]
        _base(ax, lat0, lon0, R)
        sc = ax.scatter(d.x, d.y, s=6 + np.sqrt(d.pairs) * 3, c=-d.median_db, cmap=diverging(ca, cb),
                        vmin=-LOUDER_CLIP_DB, vmax=LOUDER_CLIP_DB, ec="white", lw=0.4, zorder=3)
        _station_marks(ax, [s for s in stations if s[0] in (a, b)], calls)
        na, nb = int((d.median_db >= 1).sum()), int((d.median_db <= -1).sum())
        ax.set_title(f"{a} vs {b}: {a} louder at {na}, {b} at {nb}", fontsize=8.5, loc="left")
        cbar = fig.colorbar(sc, ax=ax, orientation="horizontal", fraction=0.04, pad=0.02, aspect=30)
        cbar.set_ticks([-LOUDER_CLIP_DB, 0, LOUDER_CLIP_DB])
        cbar.set_ticklabels([f"{a} +{LOUDER_CLIP_DB} dB", "even", f"{b} +{LOUDER_CLIP_DB} dB"])
        cbar.ax.tick_params(labelsize=6.5)
        cbar.outline.set_visible(False)
    where = f"centered on {ccall}" if ccall else "centered on the skimmers"
    fig.suptitle(f"{hb}: who was louder at each skimmer (median of paired spots; map {where})", x=0.01, ha="left",
                 fontweight="bold", fontsize=10)
    fig.tight_layout(rect=(0, 0, 1, 0.97))
    return charts.png(fig)


# ------------------------------------------------------------------ interactive (HTML)
CSS = """
.mapfig{margin:22px 0}.mapfig:not(.live) .mapctl,.mapfig:not(.live) .mapsum,.mapfig:not(.live) .mapbox,
.mapfig:not(.live) .maplegend,.mapfig:not(.live) .maphow{display:none}.mapfig.live .mapstatic{display:none}
img.mapstatic{max-width:100%;height:auto;border:1px solid #ebeae5;border-radius:6px;background:#fff}.mapctl{display:flex;flex-wrap:wrap;gap:8px 14px;align-items:center;font-size:13px;margin:0 0 8px}
.mapctl label{display:flex;gap:6px;align-items:center}.mapctl select,.mapctl button{font:inherit;font-size:13px;
padding:3px 6px;border:1px solid #c9c8c2;border-radius:6px;background:#fff;color:inherit}
.mapctl button{cursor:pointer;min-width:74px}.mapctl input[type=range]{width:min(320px,60vw)}
.mapctl output{font-variant-numeric:tabular-nums;min-width:86px;display:inline-block}
.mapbox{position:relative;width:100%;max-width:640px;aspect-ratio:1;margin:0 auto;touch-action:manipulation}
.mapbox canvas,.mapbox svg{position:absolute;inset:0;width:100%;height:100%}
.mapbox svg text{font:11px system-ui,sans-serif;fill:#5c5b56}.mapbox .ring{fill:none;stroke:#8a8984;stroke-width:.7;
stroke-dasharray:3 3}.mapbox .edge{fill:none;stroke:#b9b8b1}.mapbox .spoke{stroke:#8a8984;stroke-width:.5;opacity:.5}
.mapbox .dot{stroke:#fff;stroke-width:1}.mapbox .dot.hi{stroke:#1b1b19;stroke-width:2}
.mapbox .stn{stroke:#1b1b19;stroke-width:1}.mapbox .stnlab{font-weight:600;fill:#1b1b19}
.maptip{position:absolute;pointer-events:none;background:#fff;border:1px solid #c9c8c2;border-radius:6px;
padding:6px 8px;font-size:12px;line-height:1.35;box-shadow:0 2px 8px rgba(0,0,0,.12);max-width:260px;z-index:2}
.maptip b{font-weight:600}.mapsum{font-size:13px;margin:6px 0 2px;min-height:2.6em}
.maplegend{display:flex;flex-wrap:wrap;gap:6px 16px;align-items:center;font-size:12px;color:#5c5b56;margin:4px 0}
.maplegend .scale{display:inline-flex;align-items:center;white-space:nowrap}
.maplegend .grad{display:inline-block;width:min(150px,22vw);height:10px;border-radius:3px;vertical-align:middle;margin:0 6px}
.maplegend svg{vertical-align:middle}
@media (prefers-color-scheme:dark){.mapctl select,.mapctl button{background:#262624;border-color:#4a4945}
.mapbox svg text{fill:#b5b4ab}.mapbox .stnlab{fill:#f0efec}.mapbox .dot{stroke:#1a1a19}
.mapbox .dot.hi{stroke:#f0efec}.maptip{background:#262624;border-color:#4a4945}.maplegend{color:#b5b4ab}}
@media print{.mapctl{display:none}}
"""

JS = r"""
(function(){
const D=JSON.parse(document.getElementById('rbnmap-data').textContent);
const R=D.R, S=290/R, NS='http://www.w3.org/2000/svg', dark=matchMedia('(prefers-color-scheme: dark)');
const land=new Image(); land.src='data:image/png;base64,'+D.landPng;
const N=D.calls.length, NB=D.bands.length+1, NH=D.hours.length+1;
// reach[call][band][hour] -> [[skimmer, spots, median snr]]
const reach={};
for(let i=0;i<D.reach.length;i+=6){const k=D.reach[i]+'/'+D.reach[i+1]+'/'+D.reach[i+2];
  (reach[k]=reach[k]||[]).push([D.reach[i+3],D.reach[i+4],D.reach[i+5]]);}
const louder={};
for(let i=0;i<D.louder.length;i+=5){const k=D.louder[i]+'/'+D.louder[i+1];
  (louder[k]=louder[k]||[]).push([D.louder[i+2],D.louder[i+3],D.louder[i+4]]);}
const regionName={EU:'Europe','NA-E':'N. America east','NA-W':'N. America west',JA:'Japan',AS:'Asia',SA:'S. America',OC:'Oceania',AF:'Africa'};
const fmt=n=>n.toLocaleString('en-US');
const el=(t,a,p)=>{const e=document.createElementNS(NS,t);for(const k in a)e.setAttribute(k,a[k]);if(p)p.appendChild(e);return e};
function hex(c){return [1,3,5].map(i=>parseInt(c.slice(i,i+2),16))}
function mix(a,b,t){const x=hex(a),y=hex(b);return 'rgb('+x.map((v,i)=>Math.round(v+(y[i]-v)*t)).join(',')+')'}
function divColor(d,ca,cb){const t=Math.max(-1,Math.min(1,d/D.clipDb));const mid='#c9c8c2';
  return t>=0?mix(mid,ca,t):mix(mid,cb,-t)}
// Great-circle distance (km) and initial bearing from a station to a skimmer, for the hover text: the map is
// centered on the reference, but the distance that matters is from the station plotted.
function from(c,k){const s=D.st.find(x=>x[0]===c);if(!s)return null;const r=Math.PI/180,p1=s[3]*r,p2=k[6]*r,
  dl=(k[7]-s[4])*r,km=6371*Math.acos(Math.max(-1,Math.min(1,Math.sin(p1)*Math.sin(p2)+Math.cos(p1)*Math.cos(p2)*Math.cos(dl)))),
  b=(Math.atan2(Math.sin(dl)*Math.cos(p2),Math.cos(p1)*Math.sin(p2)-Math.sin(p1)*Math.cos(p2)*Math.cos(dl))/r+360)%360;
  return `${fmt(Math.round(km))} km at ${Math.round(b)}° from ${c}`}
function snrR(s){return 3+Math.max(0,Math.min(1,(s-3)/32))*6}
function inv(x,y){const X=x/6371,Y=y/6371,rho=Math.max(Math.hypot(X,Y),1e-12),p0=D.center.lat*Math.PI/180,
  l0=D.center.lon*Math.PI/180,s=Math.sin(rho),c=Math.cos(rho);
  return [Math.asin(Math.max(-1,Math.min(1,c*Math.sin(p0)+Y*s*Math.cos(p0)/rho))),
          l0+Math.atan2(X*s,rho*Math.cos(p0)*c-Y*Math.sin(p0)*s)]}
function sun(ms){const d=(ms-946728000000)/864e5,r=Math.PI/180,g=(357.529+0.98560028*d)*r,
  q=280.459+0.98564736*d,L=(q+1.915*Math.sin(g)+0.020*Math.sin(2*g))*r,e=(23.439-0.00000036*d)*r,
  ra=Math.atan2(Math.cos(e)*Math.sin(L),Math.cos(L)),dec=Math.asin(Math.sin(e)*Math.sin(L)),
  gmst=((18.697374558+24.06570982441908*d)%24)*15*r;return [dec,ra-gmst]}
// Night shading for one time, cached by hour: alpha from the sun's elevation (twilight from 0 to -12 degrees).
const nightCache={};
function night(ms){const key=ms+(dark.matches?'d':'l');if(nightCache[key])return nightCache[key];const n=240,cv=document.createElement('canvas');
  cv.width=cv.height=n;const cx=cv.getContext('2d'),im=cx.createImageData(n,n),[dec,sl]=sun(ms);
  for(let j=0;j<n;j++)for(let i=0;i<n;i++){const x=((i+.5)/n*2-1)*R,y=-((j+.5)/n*2-1)*R;
    if(Math.hypot(x,y)>R)continue;const [p,l]=inv(x,y);
    const el=Math.asin(Math.sin(p)*Math.sin(dec)+Math.cos(p)*Math.cos(dec)*Math.cos(l-sl))*180/Math.PI;
    const a=el>0?0:el<-12?1:-el/12, o=(j*n+i)*4;const dk=dark.matches;im.data[o]=dk?0:12;im.data[o+1]=dk?0:22;im.data[o+2]=dk?0:48;im.data[o+3]=a*(dk?130:85)}
  cx.putImageData(im,0,0);return nightCache[key]=cv}

function Map(fig){
  const kind=fig.dataset.kind, box=fig.querySelector('.mapbox'), cv=box.querySelector('canvas'),
    svg=box.querySelector('svg'), tip=box.querySelector('.maptip'), sum=fig.querySelector('.mapsum'),
    leg=fig.querySelector('.maplegend'), ctl=fig.querySelector('.mapctl');
  const heard=D.heard||D.calls;
  const st={band:D.headline?D.bands.indexOf(D.headline)+1:0,
    call:D.calls.indexOf(heard.includes(D.reference)?D.reference:heard[0]), hour:0, pair:0};
  let dots=[], timer=null;
  function sel(label,opts,val,on){const l=document.createElement('label');l.textContent=label+' ';
    const s=document.createElement('select');opts.forEach(([v,t])=>{const o=document.createElement('option');
    o.value=v;o.textContent=t;s.appendChild(o)});s.value=val;s.onchange=()=>on(+s.value);l.appendChild(s);
    ctl.appendChild(l);return s}
  let pairSel=null;
  if(kind==='reach'){
    sel('Station',D.calls.map((c,i)=>[i,c]).filter(([,c])=>heard.includes(c)),st.call,v=>{st.call=v;draw()});
    sel('Band',[[0,'All bands']].concat(D.bands.map((b,i)=>[i+1,b])),st.band,v=>{st.band=v;draw()});
    const l=document.createElement('label');l.textContent='Hour ';const r=document.createElement('input');
    r.type='range';r.min=0;r.max=D.hours.length;r.value=0;r.setAttribute('aria-label','Hour (0 = all hours)');
    const o=document.createElement('output');l.append(r,o);ctl.appendChild(l);
    const b=document.createElement('button');b.type='button';b.textContent='▶ Play';ctl.appendChild(b);
    const setH=v=>{st.hour=v;r.value=v;o.textContent=v?D.hours[v-1]:'All hours';draw()};
    r.oninput=()=>setH(+r.value);setH(0);
    b.onclick=()=>{if(timer){clearInterval(timer);timer=null;b.textContent='▶ Play';return}
      b.textContent='❚❚ Pause';timer=setInterval(()=>setH(st.hour>=D.hours.length?1:st.hour+1),650)};
  }else{
    const bands=D.bands.map((b,i)=>[i+1,b]).filter(([v])=>D.pairs.some((p,k)=>louder[k+'/'+v]));
    if(!bands.some(([v])=>v===st.band)&&bands.length)st.band=bands[0][0];
    const fp=D.firstPair?D.pairs.findIndex(p=>p[0]===D.firstPair[0]&&p[1]===D.firstPair[1]):0;st.pair=Math.max(0,fp);
    sel('Band',bands,st.band,v=>{st.band=v;fillPairs();draw()});
    pairSel=sel('Pair',[],0,v=>{st.pair=v;draw()});
    function fillPairs(){pairSel.innerHTML='';D.pairs.forEach((p,k)=>{if(!louder[k+'/'+st.band])return;
      const o=document.createElement('option');o.value=k;o.textContent=p[0]+' vs '+p[1];pairSel.appendChild(o)});
      if(!louder[st.pair+'/'+st.band]&&pairSel.options.length)st.pair=+pairSel.options[0].value;pairSel.value=st.pair}
    fillPairs();
  }
  function base(){const dpr=window.devicePixelRatio||1,w=box.clientWidth;cv.width=cv.height=Math.round(w*dpr);
    const c=cv.getContext('2d'),s=cv.width/600;c.setTransform(s,0,0,s,300*s,300*s);
    c.beginPath();c.arc(0,0,290,0,7);c.fillStyle=dark.matches?'#1f2a36':'#eef3f8';c.fill();
    if(land.complete)c.drawImage(land,-290,-290,580,580);
    if(kind==='reach'&&st.hour){c.save();c.beginPath();c.arc(0,0,290,0,7);c.clip();
      c.imageSmoothingEnabled=true;c.drawImage(night(D.hoursUtc[st.hour-1]+18e5),-290,-290,580,580);c.restore()}}
  function frame(){svg.innerHTML='';svg.setAttribute('viewBox','-300 -300 600 600');
    const g=el('g',{},svg);
    for(let a=0;a<360;a+=30){const t=a*Math.PI/180;el('line',{x1:0,y1:0,x2:290*Math.sin(t),y2:-290*Math.cos(t),
      class:'spoke'},g)}
    [1000,3000,6000,9000,12000,15000,18000].filter(k=>k<R*.98).forEach(k=>{el('circle',{r:k*S,class:'ring'},g);
      const t=el('text',{x:k*S*Math.sin(3.49),y:-k*S*Math.cos(3.49)+4,'text-anchor':'middle'},g);
      t.textContent=fmt(k)+' km'});
    el('circle',{r:290,class:'edge'},g);
    [[0,'N'],[90,'E'],[180,'S'],[270,'W']].forEach(([a,l])=>{const t=a*Math.PI/180,
      x=el('text',{x:297*Math.sin(t),y:-297*Math.cos(t)+4,'text-anchor':'middle'},g);x.textContent=l});
    return g}
  function stations(g,which){D.st.forEach(([c,x,y])=>{const i=D.calls.indexOf(c);if(which&&!which.includes(i))return;
    const X=x*S,Y=-y*S;el('path',{d:`M${X},${Y-7}L${X+6},${Y+4}L${X-6},${Y+4}Z`,fill:D.colors[i],class:'stn'},g);
    const t=el('text',{x:X+8,y:Y+4,class:'stnlab'},g);t.textContent=c})}
  function regions(list){const m={};list.forEach(s=>{const r=D.sk[s][3];m[r]=(m[r]||0)+1});
    return Object.entries(m).sort((a,b)=>b[1]-a[1]).map(([r,n])=>r+' '+n).join(', ')}
  function draw(){base();const g=frame(),dg=el('g',{},svg);dots=[];
    if(kind==='reach'){
      const list=(reach[st.call+'/'+st.band+'/'+st.hour]||[]).slice().sort((a,b)=>a[2]-b[2]),col=D.colors[st.call];
      list.forEach(([s,n,snr])=>{const k=D.sk[s];const c=el('circle',{cx:k[1]*S,cy:-k[2]*S,r:snrR(snr),fill:col,
        class:'dot','fill-opacity':.88},dg);dots.push({s,c,x:k[1]*S,y:-k[2]*S,info:[n,snr]})});
      stations(svg,[st.call]);
      const when=st.hour?D.hours[st.hour-1]:'the whole contest',band=st.band?D.bands[st.band-1]:'all bands';
      sum.innerHTML=list.length?`<b>${D.calls[st.call]}</b> on ${band}, ${when}: heard by <b>${list.length}</b> `+
        `skimmer${list.length>1?'s':''} (${regions(list.map(x=>x[0]))}).`:
        `<b>${D.calls[st.call]}</b> on ${band}, ${when}: not spotted by any mapped skimmer.`+
        (st.band&&st.hour?(()=>{const o=D.bands.map((b,i)=>[b,(reach[st.call+'/'+(i+1)+'/'+st.hour]||[]).length])
          .filter(x=>x[1]);return o.length?' Spotted that hour on '+o.map(([b,n])=>`${b} (${n} skimmer${n>1?'s':''})`).join(' and ')+'.':''})():'');
    }else{
      const p=D.pairs[st.pair],ca=D.colors[D.calls.indexOf(p[0])],cb=D.colors[D.calls.indexOf(p[1])];
      const list=(louder[st.pair+'/'+st.band]||[]).slice().sort((a,b)=>Math.abs(a[2])-Math.abs(b[2]));
      list.forEach(([s,n,d])=>{const k=D.sk[s];const c=el('circle',{cx:k[1]*S,cy:-k[2]*S,
        r:Math.min(9,3+Math.sqrt(n)*.8),fill:divColor(d,ca,cb),class:'dot'},dg);
        dots.push({s,c,x:k[1]*S,y:-k[2]*S,info:[n,d]})});
      stations(svg,[D.calls.indexOf(p[0]),D.calls.indexOf(p[1])]);
      const a=list.filter(x=>x[2]>=1).length,b=list.filter(x=>x[2]<=-1).length,ev=list.length-a-b;
      const byR={};list.forEach(([s,,d])=>{(byR[D.sk[s][3]]=byR[D.sk[s][3]]||[]).push(d)});
      const med=v=>{v=v.slice().sort((x,y)=>x-y);const m=v.length>>1;return v.length%2?v[m]:(v[m-1]+v[m])/2};
      const rs=Object.entries(byR).filter(([,v])=>v.length>=3).sort((x,y)=>y[1].length-x[1].length)
        .map(([r,v])=>{const m=med(v);return `${r} ${m>0?'+':''}${m.toFixed(1)}`});
      sum.innerHTML=`${D.bands[st.band-1]}, <b>${p[0]}</b> minus <b>${p[1]}</b> at ${list.length} skimmers: `+
        `${p[0]} louder at <b>${a}</b>, ${p[1]} louder at <b>${b}</b>, within 1 dB at ${ev}.`+
        (rs.length?` Typical difference by region (median of skimmers, dB): ${rs.join(', ')}.`:'');
    }
    legend()}
  function legend(){
    if(kind==='reach'){const c=D.colors[st.call];
      leg.innerHTML='Dot size, median SNR at the skimmer: '+[5,20,35].map(s=>`<svg width="20" height="20"><circle cx="10" cy="10" r="${snrR(s)}" fill="${c}"/></svg>${s} dB`).join(' ')+
      ' <span>▲ station</span>'+(st.hour?' <span>Shading: night at mid-hour; the soft edge is twilight, the gray line.</span>':'');
    }else{const p=D.pairs[st.pair],ca=D.colors[D.calls.indexOf(p[0])],cb=D.colors[D.calls.indexOf(p[1])];
      leg.innerHTML=`<span class="scale">${p[0]} +${D.clipDb} dB<span class="grad" style="background:linear-gradient(90deg,${ca},#c9c8c2,${cb})"></span>${p[1]} +${D.clipDb} dB</span> <span>Louder station at each skimmer; gray is about even.</span> <span>Dot size: number of pairs (at least ${D.minPairs})</span>`}}
  function nearest(ev){const r=svg.getBoundingClientRect(),x=(ev.clientX-r.left)/r.width*600-300,
    y=(ev.clientY-r.top)/r.height*600-300;let best=null,bd=14;
    dots.forEach(d=>{const q=Math.hypot(d.x-x,d.y-y);if(q<bd){bd=q;best=d}});
    return best?{best,near:dots.filter(d=>Math.hypot(d.x-best.x,d.y-best.y)<3)}:null}
  let hi=[];
  function hover(ev){hi.forEach(d=>d.c.classList.remove('hi'));hi=[];const h=nearest(ev);
    if(!h){tip.hidden=true;return}
    const k=D.sk[h.best.s],calls=kind==='reach'?[D.calls[st.call]]:D.pairs[st.pair],
      dist=calls.map(c=>from(c,k)).filter(Boolean);
    let t=`<b>${h.near.map(d=>D.sk[d.s][0]).join(', ')}</b><br>${regionName[k[3]]||k[3]}, `+
      (dist.length?dist.join('<br>'):`${fmt(k[4])} km at ${k[5]}° from ${D.center.call||'the map center'}`);
    if(kind==='reach'){const per=D.calls.map((c,i)=>{const e=(reach[i+'/'+st.band+'/'+st.hour]||[]).find(x=>x[0]===h.best.s);
      return e?`${c}: ${e[1]} spot${e[1]>1?'s':''}, median ${e[2]} dB`:null}).filter(Boolean);t+='<br>'+per.join('<br>')}
    else{const p=D.pairs[st.pair],[n,d]=h.best.info;t+=`<br>${n} pairs: ${d>0?p[0]:p[1]} louder by ${Math.abs(d).toFixed(1)} dB (median)`;
      if(Math.abs(d)<1)t+=' (about even)'}
    h.near.forEach(d=>{d.c.classList.add('hi');hi.push(d)});tip.innerHTML=t;tip.hidden=false;
    const r=box.getBoundingClientRect(),px=ev.clientX-r.left,py=ev.clientY-r.top;
    tip.style.left=Math.min(px+14,r.width-tip.offsetWidth-4)+'px';tip.style.top=Math.max(4,py-tip.offsetHeight-10)+'px'}
  svg.addEventListener('pointermove',hover);svg.addEventListener('pointerdown',hover);
  svg.addEventListener('pointerleave',()=>{tip.hidden=true;hi.forEach(d=>d.c.classList.remove('hi'))});
  land.addEventListener('load',base);window.addEventListener('resize',base);dark.addEventListener('change',draw);
  draw()}
document.querySelectorAll('.mapfig').forEach(f=>{try{f.classList.add('live');Map(f)}catch(e){
  f.classList.remove('live');console.error('map',e)}});
})();
"""


def widget(kind, fig_no, caption, png=None):
    """One interactive map figure; page_assets() supplies the data, CSS and script once per page. png: the static
    map, shown until the script has drawn the interactive one, and instead of it where scripts don't run (an iPhone
    opens a downloaded page in the Files preview, which runs no JavaScript) or the script fails."""
    how = ("Choose a station, band and hour; Play steps through the contest hour by hour with night shaded. "
           "Hover or tap a dot for the skimmer." if kind == "reach" else
           "Choose a band and a pair of stations. Hover or tap a dot for the skimmer.")
    static = ""
    if png:
        static = (f"<img class='mapstatic' alt='{html.escape(caption, quote=True)}' "
                  f"src='data:image/png;base64,{base64.b64encode(png).decode()}'>"
                  "<p class='note mapstatic'>Open this page in a web browser to explore the map: the picture above "
                  "is the fixed version from the PDF.</p>")
    return (f"<figure class='mapfig' data-kind='{kind}'>{static}<div class='mapctl'></div><p class='mapsum'></p>"
            f"<div class='mapbox'><canvas aria-hidden='true'></canvas><svg role='img' "
            f"aria-label='{html.escape(caption, quote=True)}'></svg><div class='maptip' hidden></div></div>"
            f"<div class='maplegend'></div><figcaption>Figure {fig_no}. {caption} <span class='maphow'>{how}</span></figcaption></figure>")


def page_assets(T, meta):
    """(css, html for the end of the body) or None when there is nothing to map."""
    d = map_data(T, meta)
    if d is None:
        return None
    payload = json.dumps(d, separators=(",", ":")).replace("</", "<\\/")
    return CSS, (f"<script type='application/json' id='rbnmap-data'>{payload}</script><script>{JS}</script>")
