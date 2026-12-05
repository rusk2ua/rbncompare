"""Matplotlib charts shared by the PDF, HTML and PNG outputs. Each function returns PNG bytes (or None)."""
import io

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

# Station colours in entry order (validated: CVD and normal-vision separation pass for adjacent slots; every chart
# also labels stations directly or with a legend, and uses a different marker per station).
COLORS = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4"]
MARKERS = ["o", "s", "D", "^", "v"]
INK, MUTED, GRID = "#1b1b19", "#5c5b56", "#e6e5df"
REGION_ORDER = ["EU", "NA-E", "NA-W", "JA", "SA"]

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 9, "axes.edgecolor": "#b9b8b1", "axes.labelcolor": INK,
    "axes.titlesize": 10.5, "axes.titleweight": "bold", "axes.titlelocation": "left", "xtick.color": MUTED,
    "ytick.color": MUTED, "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6,
    "axes.spines.top": False, "axes.spines.right": False, "legend.frameon": False, "figure.dpi": 150,
    "savefig.bbox": "tight", "savefig.facecolor": "white"})


def style(calls):
    return {c: (COLORS[i % 5], MARKERS[i % 5]) for i, c in enumerate(calls)}


def png(fig):
    b = io.BytesIO()
    fig.savefig(b, format="png")
    plt.close(fig)
    return b.getvalue()


def _hours(ax):
    ax.xaxis.set_major_locator(mdates.HourLocator(byhour=[0, 6, 12, 18]))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%d %H"))
    ax.set_xlabel("UTC (day hour)", color=MUTED)


def fixed_effects(T, meta):
    fe = T["fixed_effects_snr"]
    fe = fe[fe.rx_region == "all"]
    if fe.empty:
        return None
    sty = style(meta["calls"])
    bands = [b for b in meta["bands"] if b in set(fe.band)]
    rows = []
    for b in bands:
        for _, r in fe[fe.band == b].iterrows():
            rows.append(r)
    fig, ax = plt.subplots(figsize=(7.2, 0.42 * len(rows) + 1.1))
    for i, r in enumerate(rows):
        y = len(rows) - 1 - i
        col, mk = sty[r.station]
        ax.errorbar(r.db, y, xerr=1.96 * r.se_db, fmt=mk, color=col, ms=7, capsize=3, lw=1.6, mec="white", mew=1)
        ax.text(1.02, y, f"{r.db:+.1f} dB", transform=ax.get_yaxis_transform(), va="center", fontsize=8.5, color=INK)
    ax.set_yticks(range(len(rows)))
    ax.set_yticklabels([f"{r.band}  {r.station} vs {r.vs}" for r in rows][::-1])
    ax.axvline(0, color="#8a8984", lw=1)
    lim = max(3, float(np.nanmax(np.abs([r.db for r in rows]) + 2 * np.array([r.se_db for r in rows]))) + 0.5)
    ax.set_xlim(-lim, lim)
    ax.grid(axis="y", visible=False)
    ax.set_xlabel("dB relative to the reference at the same skimmers (dot = estimate, bar = 95% interval)",
                  color=MUTED)
    ax.set_title("Signal at the same skimmers, by band (fixed-effects model)")
    return png(fig)


def fixed_effects_regions(T, meta):
    fe = T["fixed_effects_snr"]
    fe = fe[fe.rx_region != "all"]
    if fe.empty:
        return None
    sty = style(meta["calls"])
    bands = [b for b in meta["bands"] if b in set(fe.band)]
    regs = [r for r in REGION_ORDER if r in set(fe.rx_region)]
    fig, axes = plt.subplots(1, len(bands), figsize=(min(2.1 * len(bands) + 1.2, 9.5), 0.42 * len(regs) + 1.6),
                             sharey=True, squeeze=False, layout="constrained")
    handles = {}
    for ax, b in zip(axes[0], bands):
        d = fe[fe.band == b]
        st = list(dict.fromkeys(d.station))
        for j, s_ in enumerate(st):
            ds = d[d.station == s_]
            y = [len(regs) - 1 - regs.index(r) + (j - (len(st) - 1) / 2) * 0.2 for r in ds.rx_region]
            col, mk = sty[s_]
            h = ax.errorbar(ds.db, y, xerr=1.96 * ds.se_db, fmt=mk, color=col, ms=5.5, capsize=2, lw=1.2,
                            mec="white", mew=0.8)
            handles.setdefault(s_, h)
        ax.axvline(0, color="#8a8984", lw=1)
        ax.set_title(f"{b} (vs {d.vs.iloc[0]})", fontsize=9)
        ax.grid(axis="y", visible=False)
        lim = max(3, float((d.db.abs() + 2 * d.se_db).max()) + 0.5)
        ax.set_xlim(-lim, lim)
    axes[0][0].set_yticks(range(len(regs)))
    axes[0][0].set_yticklabels(regs[::-1])
    order = [c for c in meta["calls"] if c in handles]
    fig.legend([handles[c] for c in order], order, loc="outside lower center", ncol=len(order), fontsize=8)
    fig.suptitle("Where each station was louder: dB vs the band's reference station, by receiving region", x=0.01,
                 ha="left", fontweight="bold", fontsize=10.5)
    return png(fig)


def timeline(T, meta):
    seg = T["band_segments"]
    if seg.empty:
        return None
    sty = style(meta["calls"])
    heard = [c for c in meta["heard"] if (seg.call == c).any()]
    used = {c: [b for b in meta["bands"] if ((seg.call == c) & (seg.band == b)).any()] for c in heard}
    fig, axes = plt.subplots(len(heard), 1, figsize=(7.4, 0.3 * sum(len(v) + 1 for v in used.values()) + 0.9),
                             sharex=True, squeeze=False, gridspec_kw={"height_ratios": [len(used[c]) + 0.6 for c in heard]})
    for ax, c in zip(axes[:, 0], heard):
        s = seg[seg.call == c]
        bands = used[c]
        col = sty[c][0]
        for _, r in s.iterrows():
            y = len(bands) - 1 - bands.index(r.band) if r.band in bands else None
            if y is None:
                continue
            w = max(r.end - r.start, pd.Timedelta(minutes=2))
            ax.barh(y, mdates.date2num(r.start + w) - mdates.date2num(r.start), left=mdates.date2num(r.start),
                    height=0.62, color=col, linewidth=0)
        ax.set_yticks(range(len(bands)))
        ax.set_yticklabels(bands[::-1], fontsize=7.5)
        ax.set_ylim(-0.6, len(bands) - 0.4)
        ax.set_ylabel(c, rotation=0, ha="right", va="center", fontweight="bold", color=INK)
        ax.grid(axis="y", visible=False)
        ax.set_xlim(pd.Timestamp(meta["start"]), pd.Timestamp(meta["end"]))
    _hours(axes[-1, 0])
    axes[0, 0].set_title("When and where each station was spotted (runs of spots with gaps under 15 min)")
    return png(fig)


def reach(T, meta):
    r = T["hourly_reach_allbands"]
    if r.empty:
        return None
    sty = style(meta["calls"])
    fig, ax = plt.subplots(figsize=(7.4, 2.8))
    hours = pd.date_range(pd.Timestamp(meta["start"]).floor("h"), pd.Timestamp(meta["end"]), freq="h",
                          inclusive="left")
    for c in meta["heard"]:
        d = r[r.call == c].set_index("hour").skimmers.reindex(hours, fill_value=0)
        col, mk = sty[c]
        ax.plot(d.index, d.values, color=col, lw=1.6, label=c)
    _hours(ax)
    ax.set_ylabel("distinct skimmers per hour", color=MUTED)
    ax.set_xlim(hours[0], pd.Timestamp(meta["end"]))
    ax.set_ylim(bottom=0)
    ax.legend(ncol=min(5, len(meta["heard"])), loc="upper left", fontsize=8)
    ax.set_title("How many skimmers heard each station, hour by hour (all bands)")
    return png(fig)


def distance(T, meta):
    s = T["spots_kept"]
    s = s[s.zone.notna()]
    if s.empty:
        return None
    sty = style(meta["calls"])
    z = s.groupby(["call", "zone"], observed=True).skimmer.nunique().unstack(fill_value=0)
    zones = [c for c in ["<1000 km", "1000–3000 km", "3000–6000 km", "6000–9000 km", ">9000 km"] if c in z.columns]
    calls = [c for c in meta["heard"] if c in z.index]
    fig, ax = plt.subplots(figsize=(7.4, 2.7))
    w = 0.8 / max(1, len(calls))
    for i, c in enumerate(calls):
        x = np.arange(len(zones)) + (i - (len(calls) - 1) / 2) * w
        ax.bar(x, z.loc[c, zones].values, width=w * 0.92, color=sty[c][0], label=c)
    ax.set_xticks(range(len(zones)))
    ax.set_xticklabels(zones)
    ax.grid(axis="x", visible=False)
    ax.set_ylabel("distinct skimmers", color=MUTED)
    ax.legend(ncol=min(5, len(calls)), fontsize=8)
    ax.set_title("Reach by distance from the station (all bands)")
    return png(fig)


def conditions(T, meta):
    c = T.get("conditions_hourly")
    if c is None or c.empty or "na_calls_heard_in_eu" not in c:
        return None
    bands = [b for b in meta["bands"] if b in set(c.band)]
    gm = T.get("geomagnetic")
    has_kp = gm is not None and len(gm)
    fig, axes = plt.subplots(2 if has_kp else 1, 1, figsize=(7.4, 3.6 if has_kp else 2.6), sharex=True,
                             gridspec_kw={"height_ratios": [3, 1]} if has_kp else None, squeeze=False)
    ax = axes[0, 0]
    greys = ["#1b1b19", "#3d3c38", "#5c5b56", "#7c7b75", "#9d9c96", "#bdbcb6"]
    ls = ["-", "--", "-.", ":", "-", "--"]
    for i, b in enumerate(bands):
        d = c[c.band == b].sort_values("hour")
        ax.plot(d.hour, d.na_calls_heard_in_eu, color=greys[i % 6], ls=ls[i % 6], lw=1.4, label=b)
    ax.set_ylabel("NA calls heard in EU", color=MUTED)
    ax.legend(fontsize=7.5, loc="upper left", bbox_to_anchor=(1.0, 1.0))
    ax.set_title("Contest-wide conditions: distinct North American CQing calls heard by European skimmers")
    ax.set_ylim(bottom=0)
    if has_kp:
        k = axes[1, 0]
        g = gm[(gm.start >= pd.Timestamp(meta["start"]) - pd.Timedelta(hours=3)) & (gm.start < pd.Timestamp(meta["end"]))]
        if len(g):
            g = pd.concat([g, g.tail(1).assign(start=g.start.iloc[-1] + pd.Timedelta(hours=3))])
        k.step(g.start, g.kp, where="post", color="#5c5b56", lw=1.5)
        k.set_ylabel("Kp", color=MUTED)
        k.set_ylim(0, max(5, float(g.kp.max()) + 1) if len(g) else 5)
    _hours(axes[-1, 0])
    axes[-1, 0].set_xlim(pd.Timestamp(meta["start"]), pd.Timestamp(meta["end"]))
    return png(fig)


def all_charts(T, meta):
    out = {}
    for name, fn, cap in [
        ("fixed_effects", fixed_effects, "Fixed-effects model: each station's SNR relative to the band's reference "
                                         "station at the same skimmers, controlling for skimmer and 2-hour block."),
        ("fixed_effects_regions", fixed_effects_regions, "The same model fitted separately for each receiving "
                                                         "region (shown where both stations had at least 30 spots)."),
        ("timeline", timeline, "Band segments: stretches of spots on one band with no gap over 15 minutes. "
                               "Gaps are times not heard calling CQ (off, or searching and pouncing)."),
        ("reach", reach, "Distinct skimmers that heard each station each hour."),
        ("distance", distance, "Distinct skimmers by great-circle distance from the station's entered position."),
        ("conditions", conditions, "Band openings for the whole contest, from all CQ spots (not just these "
                                   "stations). Kp from GFZ Potsdam when available."),
    ]:
        try:
            b = fn(T, meta)
        except Exception as e:  # a chart failing should not sink the report
            print(f"chart {name} failed: {e!r}")
            b = None
        if b:
            out[name] = (b, cap)
    return out


def infographic(T, meta, findings):
    """One tall PNG: title, headline numbers, the band chart, hourly reach and key findings."""
    sty = style(meta["calls"])
    tot = T["station_totals"].set_index("call")
    fe = T["fixed_effects_snr"]
    fe = fe[fe.rx_region == "all"]
    nfe = max(1, len(fe))
    fig = plt.figure(figsize=(8, 10.5 + 0.25 * nfe))
    gs = fig.add_gridspec(5, 1, height_ratios=[0.6, 0.8, 0.5 + 0.28 * nfe, 1.6, 1.9], hspace=0.55)
    ax = fig.add_subplot(gs[0])
    ax.axis("off")
    ax.text(0, 0.85, meta["contest"], fontsize=17, fontweight="bold", color=INK, transform=ax.transAxes)
    ax.text(0, 0.45, f"Reverse Beacon Network comparison · {meta['start'][:10]} to {meta['end'][:16]} UTC",
            fontsize=10, color=MUTED, transform=ax.transAxes)
    ax.text(0, 0.1, f"Reference station: {meta['reference']}.  Signals compared only where the same skimmer heard "
                    "both stations within 10 minutes.", fontsize=8.5, color=MUTED, transform=ax.transAxes)
    ax = fig.add_subplot(gs[1])
    ax.axis("off")
    n = len(meta["calls"])
    for i, c in enumerate(meta["calls"]):
        x = i / n
        col = sty[c][0]
        ax.add_patch(plt.Rectangle((x, 0.88), 0.9 / n, 0.06, color=col, transform=ax.transAxes, clip_on=False))
        ax.text(x, 0.68, c, fontsize=13, fontweight="bold", color=INK, transform=ax.transAxes)
        if c in tot.index and pd.notna(tot.loc[c, "spots"]):
            ax.text(x, 0.42, f"{int(tot.loc[c, 'spots']):,} spots", fontsize=9.5, color=INK, transform=ax.transAxes)
            ax.text(x, 0.22, f"{int(tot.loc[c, 'skimmers'])} skimmers", fontsize=9.5, color=INK,
                    transform=ax.transAxes)
            ax.text(x, 0.02, str(tot.loc[c, "category"])[:28], fontsize=7.5, color=MUTED, transform=ax.transAxes)
        else:
            ax.text(x, 0.42, "not spotted", fontsize=9.5, color=MUTED, transform=ax.transAxes)
    ax = fig.add_subplot(gs[2])
    if len(fe):
        rows = [r for b in meta["bands"] for _, r in fe[fe.band == b].iterrows()]
        for i, r in enumerate(rows):
            y = len(rows) - 1 - i
            col, mk = sty[r.station]
            ax.errorbar(r.db, y, xerr=1.96 * r.se_db, fmt=mk, color=col, ms=7, capsize=3, lw=1.6, mec="white")
            ax.text(1.01, y, f"{r.db:+.1f} dB", transform=ax.get_yaxis_transform(), va="center", fontsize=8.5)
        ax.set_yticks(range(len(rows)))
        ax.set_yticklabels([f"{r.band}  {r.station} vs {r.vs}" for r in rows][::-1], fontsize=8.5)
        ax.axvline(0, color="#8a8984", lw=1)
        lim = max(3, max(abs(r.db) + 2 * r.se_db for r in rows) + 0.5)
        ax.set_xlim(-lim, lim)
        ax.grid(axis="y", visible=False)
        ax.set_title("Signal at the same skimmers (dB vs reference, 95% interval)")
    else:
        ax.axis("off")
        ax.text(0, 0.5, "Not enough shared skimmers to compare signals.", color=MUTED)
    ax = fig.add_subplot(gs[3])
    r = T["hourly_reach_allbands"]
    if len(r):
        hours = pd.date_range(pd.Timestamp(meta["start"]).floor("h"), pd.Timestamp(meta["end"]), freq="h",
                              inclusive="left")
        for c in meta["heard"]:
            d = r[r.call == c].set_index("hour").skimmers.reindex(hours, fill_value=0)
            ax.plot(d.index, d.values, color=sty[c][0], lw=1.5, label=c)
        _hours(ax)
        ax.set_xlim(hours[0], pd.Timestamp(meta["end"]))
        ax.set_ylim(bottom=0)
        ax.legend(ncol=5, fontsize=8, loc="upper left")
        ax.set_title("Skimmers hearing each station per hour")
    ax = fig.add_subplot(gs[4])
    ax.axis("off")
    ax.text(0, 1.0, "Key findings", fontsize=11, fontweight="bold", color=INK, transform=ax.transAxes, va="top")
    import textwrap
    y = 0.86
    for f in findings[:6]:
        lines = textwrap.wrap(f, 105)
        ax.text(0, y, "•  " + "\n    ".join(lines), fontsize=8.5, color=INK, transform=ax.transAxes, va="top")
        y -= 0.075 * len(lines) + 0.04
    ax.text(0, -0.02, "rbncompare.microwavedx.com · data: Reverse Beacon Network (reversebeacon.net)",
            fontsize=7.5, color=MUTED, transform=ax.transAxes)
    return png(fig)
