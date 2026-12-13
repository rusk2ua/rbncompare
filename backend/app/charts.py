"""Matplotlib charts shared by the PDF, HTML and PNG outputs. Each function returns PNG bytes (or None)."""
import io

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import contests  # noqa: E402
import maps  # noqa: E402

# Station colors in entry order (validated: CVD and normal-vision separation pass for adjacent slots; every chart
# also labels stations directly or with a legend, and uses a different marker per station).
COLORS = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4"]
MARKERS = ["o", "s", "D", "^", "v"]
INK, MUTED, GRID = "#1b1b19", "#5c5b56", "#e6e5df"
MULTI_SHADE = "#f3e7c4"  # log activity: stretches with three run frequencies held
REGION_ORDER = ["EU", "NA-E", "NA-W", "JA", "SA"]

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 9, "axes.edgecolor": "#b9b8b1", "axes.labelcolor": INK,
    "axes.titlesize": 10.5, "axes.titleweight": "bold", "axes.titlelocation": "left", "xtick.color": MUTED,
    "ytick.color": MUTED, "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6,
    "axes.spines.top": False, "axes.spines.right": False, "legend.frameon": False, "figure.dpi": 150,
    "savefig.bbox": "tight", "savefig.facecolor": "white"})


def top_down(bands):
    """Bands in the order a chart lists them from top to bottom: 10 m at the top and 160 m at the bottom, the usual
    convention."""
    return sorted(bands, key=contests.BAND_ORDER.index, reverse=True)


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
    bands = top_down([b for b in meta["bands"] if b in set(fe.band)])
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
    used = {c: top_down([b for b in meta["bands"] if ((seg.call == c) & (seg.band == b)).any()]) for c in heard}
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


ZONES = ["<1000 km", "1000–3000 km", "3000–6000 km", "6000–9000 km", ">9000 km"]


def shared_bands(T, meta, n=2):
    """Bands ordered by how many stations were heard on them, then by spots (the bands worth a panel)."""
    k = T["spots_kept"]
    if k.empty:
        return []
    g = k.groupby("band", observed=True).agg(st=("call", "nunique"), n=("call", "size"))
    g = g[g.n > 0].sort_values(["st", "n"], ascending=False)
    return [b for b in g.index if b in meta["bands"]][:n]


def distance(T, meta):
    s = T["spots_kept"]
    s = s[s.zone.notna()]
    if s.empty:
        return None
    sty = style(meta["calls"])
    bands = shared_bands(T, meta, 2)
    fig, axes = plt.subplots(1, len(bands), figsize=(7.4, 2.9), sharey=True, squeeze=False, layout="constrained")
    for ax, band in zip(axes[0], bands):
        d = s[s.band == band]
        z = d.groupby(["call", "zone"], observed=True).skimmer.nunique().unstack(fill_value=0)
        zones = [c for c in ZONES if c in z.columns]
        calls = [c for c in meta["heard"] if c in z.index]
        w = 0.8 / max(1, len(calls))
        for i, c in enumerate(calls):
            x = np.arange(len(zones)) + (i - (len(calls) - 1) / 2) * w
            ax.bar(x, z.loc[c, zones].values, width=w * 0.92, color=sty[c][0], label=c)
        ax.set_xticks(range(len(zones)))
        ax.set_xticklabels([zz.replace(" km", "") for zz in zones], fontsize=7.5)
        ax.set_xlabel("skimmer distance from station, km", color=MUTED)
        ax.grid(axis="x", visible=False)
        ax.set_title(band, fontsize=9.5)
        ax.legend(fontsize=7.5, loc="upper left")
    axes[0][0].set_ylabel("distinct skimmers (whole contest)", color=MUTED)
    fig.suptitle("Reach by distance: how many different skimmers heard each station", x=0.01, ha="left",
                 fontweight="bold", fontsize=10.5)
    return png(fig)


def cq_hours(T, meta):
    a = T["active_minutes_by_band"]
    if a.empty:
        return None
    sty = style(meta["calls"])
    bands = [b for b in meta["bands"] if b in a.columns and a[b].sum() > 0]
    calls = [c for c in meta["heard"] if c in set(a.call)]
    a = a.set_index("call")
    fig, ax = plt.subplots(figsize=(7.4, 3.0))
    w = 0.8 / max(1, len(calls))
    for i, c in enumerate(calls):
        x = np.arange(len(bands)) + (i - (len(calls) - 1) / 2) * w
        h = a.loc[c, bands].values / 60
        ax.bar(x, h, width=w * 0.92, color=sty[c][0], label=f"{c} ({a.loc[c, 'total_active_h']:.1f} h total)")
        for xx, hh in zip(x, h):
            if hh >= 0.5:
                ax.text(xx, hh, f"{hh:.0f}", ha="center", va="bottom", fontsize=6.5, color=MUTED)
    ax.set_xticks(range(len(bands)))
    ax.set_xticklabels(bands)
    ax.grid(axis="x", visible=False)
    ax.set_ylabel("hours with RBN spots", color=MUTED)
    # Headroom for the value labels over the tallest bar, and the legend above the plot, so neither can run into
    # the bars, the labels or the title.
    top = float(a.loc[calls, bands].values.max()) / 60
    ax.set_ylim(0, max(1.0, top * 1.12))
    ax.legend(ncol=len(calls), fontsize=7.5, loc="lower left", bbox_to_anchor=(0, 1.0), borderaxespad=0.3)
    ax.set_title("CQ time by band: hours containing at least one RBN spot (5-minute bins)", pad=22)
    return png(fig)


def headline_band(T, meta):
    """The band with the most stations in the matched model (ties: most spots used)."""
    fe = T["fixed_effects_snr"]
    fe = fe[fe.rx_region == "all"]
    if fe.empty:
        return None
    g = fe.groupby("band").agg(n=("station", "size"), used=("spots_used", "max")).sort_values(["n", "used"],
                                                                                            ascending=False)
    return g.index[0]


def band_leader(T, band):
    fe = T["fixed_effects_snr"]
    d = fe[(fe.rx_region == "all") & (fe.band == band)]
    eff = {d.vs.iloc[0]: 0.0, **dict(zip(d.station, d.db))}
    return max(eff, key=eff.get), eff


def hourly_margin(T, meta, min_pairs=8):
    """Median paired difference, leader minus each other station, per hour on the headline band."""
    band = headline_band(T, meta)
    if band is None:
        return None, None
    lead, _ = band_leader(T, band)
    p = T["paired_snr"]
    p = p[p.band == band]
    out = {}
    for pair, d in p.groupby("pair"):
        a, b = pair.split(" vs ")
        if lead not in (a, b):
            continue
        other = b if a == lead else a
        diff = d.d_db if a == lead else -d.d_db
        h = pd.DataFrame({"hour": d.date.dt.floor("h"), "d": diff}).groupby("hour").d.agg(["median", "size"])
        out[other] = h[h["size"] >= min_pairs]["median"]
    return (band, lead), out


def margin_chart(T, meta):
    key, series = hourly_margin(T, meta)
    if not key or not any(len(v) for v in series.values()):
        return None
    band, lead = key
    sty = style(meta["calls"])
    fig, ax = plt.subplots(figsize=(7.4, 2.9))
    hours = pd.date_range(pd.Timestamp(meta["start"]).floor("h"), pd.Timestamp(meta["end"]), freq="h",
                          inclusive="left")
    for other in [c for c in meta["calls"] if c in series]:
        d = series[other].reindex(hours)
        ax.plot(d.index, d.values, color=sty[other][0], marker=sty[other][1], ms=3.5, lw=1.5,
                label=f"{lead} vs {other}")
    ax.axhline(0, color="#8a8984", lw=1)
    _hours(ax)
    ax.set_xlim(hours[0], pd.Timestamp(meta["end"]))
    ax.set_ylabel(f"median paired dB ({lead} minus other)", color=MUTED)
    ax.legend(ncol=4, fontsize=7.5, loc="upper left")
    ax.set_title(f"{band}: {lead}'s margin over each station, hour by hour (same skimmer, within 10 min)")
    return png(fig)


def eu_opening(T, meta):
    band = headline_band(T, meta)
    h = T.get("hourly_eu_share")
    if band is None or h is None or h.empty:
        return None
    h = h[h.band == band]
    if h.eu_skimmers.sum() == 0:
        return None
    sty = style(meta["calls"])
    act = h[h.eu_skimmers > 0].hour
    lo, hi = act.min() - pd.Timedelta(hours=2), act.max() + pd.Timedelta(hours=2)
    fig, axes = plt.subplots(2, 1, figsize=(7.4, 4.4), sharex=True)
    for c in [c for c in meta["calls"] if c in set(h.call)]:
        d = h[h.call == c].set_index("hour").sort_index()
        d = d.reindex(pd.date_range(d.index.min(), d.index.max(), freq="h"))   # gaps break the line
        axes[0].plot(d.index, d.eu_skimmers, color=sty[c][0], lw=1.6, label=c)
        axes[1].plot(d.index, d.eu_share_pct, color=sty[c][0], lw=1.6)
    axes[0].set_title(f"{band}: distinct European skimmers per hour")
    axes[0].set_ylabel("EU skimmers", color=MUTED)
    axes[0].legend(ncol=5, fontsize=7.5, loc="upper right")
    axes[1].set_title(f"{band}: the same, as a share of all European skimmers reporting on {band} that hour")
    axes[1].set_ylabel("% of EU skimmers", color=MUTED)
    for ax in axes:
        ax.set_ylim(bottom=0)
    _hours(axes[1])
    axes[1].set_xlim(max(lo, pd.Timestamp(meta["start"])), min(hi, pd.Timestamp(meta["end"])))
    return png(fig)


BAND_COLORS = {"160m": "#6f6e69", "80m": "#8c6d31", "40m": "#c0508a", "20m": "#2f8f4e", "15m": "#5a5fc8",
               "10m": "#d0453a"}


def conditions(T, meta):
    c = T.get("conditions_hourly")
    if c is None or c.empty or "na_calls_heard_in_eu" not in c:
        return None
    bands = [b for b in meta["bands"] if b in set(c.band)]
    gm = T.get("geomagnetic")
    has_kp = gm is not None and len(gm)
    fig, axes = plt.subplots(2 if has_kp else 1, 1, figsize=(7.4, 4.6 if has_kp else 3.0), sharex=True,
                             gridspec_kw={"height_ratios": [1, 2.2]} if has_kp else None, squeeze=False)
    ax = axes[-1, 0]
    for b in bands:
        d = c[c.band == b].sort_values("hour")
        col = BAND_COLORS.get(b, MUTED)
        ax.plot(d.hour, d.na_calls_heard_in_eu, color=col, lw=1.5)
        if len(d) and d.na_calls_heard_in_eu.max() > 0:
            pk = d.loc[d.na_calls_heard_in_eu.idxmax()]
            ax.annotate(b, (pk.hour, pk.na_calls_heard_in_eu), xytext=(0, 3), textcoords="offset points",
                        ha="center", fontsize=7.5, fontweight="bold", color=INK)
    ax.set_ylabel("NA calls CQing heard in EU", color=MUTED)
    ax.set_title("Contest-wide: distinct North American calls spotted calling CQ by European skimmers, per hour",
                 fontsize=9)
    ax.set_ylim(bottom=0)
    if has_kp:
        k = axes[0, 0]
        g = gm[(gm.start >= pd.Timestamp(meta["start"])) & (gm.start < pd.Timestamp(meta["end"]))]
        k.bar(g.start + pd.Timedelta(hours=1.5), g.kp, width=pd.Timedelta(hours=2.8), color="#a9a8a2")
        for _, r in g.iterrows():
            k.text(r.start + pd.Timedelta(hours=1.5), r.kp + 0.1, f"{r.kp:.1f}", ha="center", va="bottom",
                   fontsize=6.5, color=MUTED)
        k.set_ylabel("Kp", color=MUTED)
        k.set_ylim(0, max(6, float(g.kp.max()) + 1.5) if len(g) else 6)
        k.grid(axis="x", visible=False)
        k.set_title("Planetary Kp (GFZ Potsdam, 3-hourly)", fontsize=9)
    for a_ in axes[:, 0]:
        for d in pd.date_range(pd.Timestamp(meta["start"]), pd.Timestamp(meta["end"]), freq="D")[1:-1]:
            a_.axvline(d, color="#8a8984", lw=0.8, ls=":")
    _hours(axes[-1, 0])
    axes[-1, 0].set_xlim(pd.Timestamp(meta["start"]), pd.Timestamp(meta["end"]))
    fig.suptitle("Conditions: geomagnetic activity and the North America to Europe path", x=0.01, ha="left",
                 fontweight="bold", fontsize=10.5)
    return png(fig)


LOG_CHARTS = ("score_race", "score_gap", "log_activity")   # the only charts in a logs-only report


def all_charts(T, meta):
    out = {}
    for name, fn, cap in [
        ("fixed_effects", fixed_effects, "Fixed-effects model: each station's SNR relative to the band's reference "
                                         "station at the same skimmers, controlling for skimmer and 2-hour block."),
        ("fixed_effects_regions", fixed_effects_regions, "The same model fitted separately for each receiving "
                                                         "region (shown where both stations had at least 30 spots)."),
        ("cq_hours", cq_hours, "Hours containing at least one spot, by band (5-minute bins). A station "
                               "alternating CQs on two bands counts on both."),
        ("margin", margin_chart, "The headline band: the loudest station minus each other station at the same "
                                 "skimmer within 10 minutes, median per hour (hours with at least 8 pairs). "
                                 "Positive means the loudest station was louder."),
        ("eu_opening", eu_opening, "The headline band to Europe. Top: distinct European skimmers per hour. "
                                   "Bottom: as a share of all European skimmers reporting on that band that hour."),
        ("score_race", score_race, "From the logs: the score through the weekend, and "
                                   "the reference's lead over each other log in score, multipliers and QSO points."),
        ("score_gap", score_gap, "From the logs: by band, the reference's lead in multipliers and QSO points "
                                 "over each other log."),
        ("log_activity", log_activity, "From the logs: QSOs per 10 minutes on each band, running and search and "
                                       "pounce, with new multipliers."),
        ("timeline", timeline, "Band segments: stretches of spots on one band with no gap over 15 minutes. "
                               "Gaps are times not heard calling CQ (off, or searching and pouncing)."),
        ("reach", reach, "Distinct skimmers that heard each station each hour."),
        ("distance", distance, "Distinct skimmers over the whole contest by great-circle distance from the station's entered "
                               "position, for the two bands most stations used."),
        ("map_reach", maps.static_reach, "Where the skimmers that heard each station are."),
        ("map_louder", maps.static_louder, "Who was louder at each skimmer."),
        ("conditions", conditions, "Band openings for the whole contest, from all CQ spots (not just these "
                                   "stations). Kp from GFZ Potsdam when available."),
    ]:
        if meta.get("logs_only") and name not in LOG_CHARTS:
            continue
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
        rows = [r for b in top_down(meta["bands"]) for _, r in fe[fe.band == b].iterrows()]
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


# ------------------------------------------------------------------ log charts
MULT_SHADES = {"zone": "#3b3a36", "country": "#8a8984", "qth": "#c9c8c1", "dxcc": "#8a8984", "sp": "#c9c8c1"}
CONT_SHADES = {"EU": "#3b3a36", "NA": "#8a8984", "other": "#c9c8c1"}


def _days(ax, meta):
    for d in pd.date_range(pd.Timestamp(meta["start"]), pd.Timestamp(meta["end"]), freq="D")[1:-1]:
        ax.axvline(d, color="#8a8984", lw=0.8, ls=":")


def log_ref(T):
    """(reference, [others]) for the log comparisons: the first station, in entry order, with a scored log, and the
    other scored logs; None with fewer than two."""
    s = T.get("log_summary")
    if s is None or "score" not in s or s.score.notna().sum() < 2:
        return None
    calls = list(s[s.score.notna()].call)
    return calls[0], calls[1:]


def score_race(T, meta):
    """Score over the weekend and the reference's lead over each other scored log in score, multipliers and QSO
    points (filled for one other log, a line per station for more)."""
    r = T.get("log_race")
    if r is None or not len(r):
        return None
    calls = [c for c in meta["calls"] if c in set(r.call)]
    sty = style(meta["calls"])
    pair = log_ref(T)
    n = 4 if pair else 1
    fig, axes = plt.subplots(n, 1, figsize=(7.6, 1.9 + 1.55 * n), sharex=True,
                             gridspec_kw={"height_ratios": [1.6] + [1] * (n - 1)})
    axes = np.atleast_1d(axes)
    ax = axes[0]
    off = T.get("log_summary")
    finals = sorted(calls, key=lambda c: -r[r.call == c].score.iloc[-1])
    for c in calls:
        d = r[r.call == c]
        ax.plot(d.time, d.score / 1e6, color=sty[c][0], lw=2, label=c)
        # stack the end labels in finishing order so close finishes don't overprint
        ax.annotate(f" {c} {d.score.iloc[-1] / 1e6:.2f}M", (d.time.iloc[-1], d.score.iloc[-1] / 1e6), fontsize=8,
                    color=INK, va="center", xytext=(2, 5 - 10 * finals.index(c)), textcoords="offset points")
    q = T.get("log_qsos")
    top = r.score.max() / 1e6
    if q is not None:
        import logstats
        s0, e0 = pd.Timestamp(meta["start"]), pd.Timestamp(meta["end"])
        h = 0.07 * top
        for i, c in enumerate(calls):
            y = -h * (i + 1.3)
            for a, b, _ in logstats.off_periods(q[q.station == c], s0, e0):
                ax.fill_between([a, b], y - 0.35 * h, y + 0.35 * h, color=sty[c][0], lw=0)
        ax.set_ylim(-h * (len(calls) + 1), top * 1.08)
        ax.axhline(0, color=MUTED, lw=0.6)
    ax.set_ylabel("Score (millions)")
    ax.set_title("The score race" + (" (bars below zero: off the air, an hour or more with no QSO)" if q is not None
                                     else ""), fontsize=9.5)
    ax.legend(loc="upper left", fontsize=8)
    if pair and len(pair[1]) > 1:
        a, others = pair
        ra = r[r.call == a].set_index("time")
        for ax, col, lab, scale in [(axes[1], "score", f"Score lead of\n{a} (thousands)", 1e3),
                                    (axes[2], "mults", f"Multiplier lead\nof {a}", 1),
                                    (axes[3], "points", f"QSO-point lead\nof {a}", 1)]:
            lo = hi = 0
            ends = []
            for b in others:
                d = (ra[col] - r[r.call == b].set_index("time")[col]) / scale
                ax.step(d.index, d, where="post", color=sty[b][0], lw=1.6, label=f"over {b}")
                lo, hi = min(lo, d.min()), max(hi, d.max())
                ends.append((d.iloc[-1], b))
            ends.sort(reverse=True)
            for i, (v, b) in enumerate(ends):
                ax.annotate(f"{b} {v:+,.0f}", (r.time.max(), v), fontsize=7.5, color=INK, va="center",
                            xytext=(3, 4 - 9 * i + 4 * (len(ends) - 1)), textcoords="offset points")
            ax.axhline(0, color=MUTED, lw=0.8)
            ax.set_ylabel(lab, fontsize=8)
            pad = 0.12 * (hi - lo or 1)
            ax.set_ylim(lo - pad, hi + pad)
            ax.text(0.005, 0.95, f"above 0: {a} ahead", transform=ax.transAxes, fontsize=7.5, color=MUTED,
                    va="top")
    elif pair:
        a, b = pair[0], pair[1][0]
        ra, rb = r[r.call == a].set_index("time"), r[r.call == b].set_index("time")
        for ax, col, lab, scale in [(axes[1], "score", f"Score lead,\n{a} minus {b}\n(thousands)", 1e3),
                                    (axes[2], "mults", f"Multipliers,\n{a} minus {b}", 1),
                                    (axes[3], "points", f"QSO points,\n{a} minus {b}", 1)]:
            d = (ra[col] - rb[col]) / scale
            ax.fill_between(d.index, 0, d, where=d >= 0, color=sty[a][0], alpha=0.75, lw=0, step="post")
            ax.fill_between(d.index, 0, d, where=d < 0, color=sty[b][0], alpha=0.75, lw=0, step="post")
            ax.axhline(0, color=MUTED, lw=0.8)
            ax.set_ylabel(lab, fontsize=8)
            last = d.iloc[-1]
            ax.annotate(f"{last:+,.0f}", (d.index[-1], last), fontsize=8, color=INK, va="center",
                        xytext=(3, 0), textcoords="offset points")
            lo, hi = min(0, d.min()), max(0, d.max())
            pad = 0.12 * (hi - lo or 1)
            ax.set_ylim(lo - pad, hi + pad)
            ax.text(0.005, 0.95, f"{a} ahead", transform=ax.transAxes, fontsize=7.5, color=sty[a][0], va="top",
                    fontweight="bold")
            ax.text(0.005, 0.05, f"{b} ahead", transform=ax.transAxes, fontsize=7.5, color=sty[b][0], va="bottom",
                    fontweight="bold")
    for ax in axes:
        _days(ax, meta)
    _hours(axes[-1])
    axes[-1].set_xlim(pd.Timestamp(meta["start"]), pd.Timestamp(meta["end"]) + pd.Timedelta(hours=4))
    fig.align_ylabels(axes)
    return png(fig)


def log_activity(T, meta):
    """Each logged station's weekend, band by band: QSOs per 10 minutes, running (upper half of each row, station
    color) and search and pounce (lower half, gray), darker for more QSOs; dots mark new multipliers."""
    a = T.get("log_activity")
    if a is None or not len(a):
        return None
    calls = [c for c in meta["calls"] if c in set(a.call)]
    bands = top_down([b for b in meta["bands"] if b in set(a.band)])[::-1]   # bottom up: row 0 is the lowest band
    sty = style(meta["calls"])
    fig, axes = plt.subplots(len(calls), 1, figsize=(7.6, 0.35 + (0.32 * len(bands) + 0.45) * len(calls)),
                             sharex=True, squeeze=False)
    step = pd.Timedelta(minutes=10)
    vmax = max(8, a.groupby(["call", "band", "slot"]).qsos.sum().quantile(0.98))
    for ax, c in zip(axes[:, 0], calls):
        d = a[a.call == c]
        for i, b in enumerate(bands):
            x = d[d.band == b]
            for kind, y0, col in (("run", i + 0.02, sty[c][0]), ("sp", i - 0.46, "#3b3a36")):
                k = x[x.kind == kind]
                for t, nq in zip(k.slot, k.qsos):
                    ax.add_patch(plt.Rectangle((mdates.date2num(t), y0), step / pd.Timedelta(days=1), 0.44,
                                               color=col, alpha=min(1, 0.2 + 0.8 * nq / vmax), lw=0))
            m = x.groupby("slot").new_mults.sum()
            m = m[m > 0]
            ax.scatter(m.index + step / 2, [i] * len(m), s=4 + 3 * np.minimum(m, 6), color=INK, lw=0, zorder=3)
            ax.axhline(i + 0.5, color=GRID, lw=0.6) if i < len(bands) - 1 else None
        mr = T.get("log_multi_runs")
        if mr is not None and len(mr):
            for z in mr[mr.call == c].itertuples():
                ax.axvspan(z.start, z.end, color=MULTI_SHADE, lw=0, zorder=0)
        ax.set_yticks(range(len(bands)))
        ax.set_yticklabels(bands)
        ax.set_ylim(-0.5, len(bands) - 0.5 + 0.35)
        ax.grid(False)
        ax.set_title(f"{c}", fontsize=9.5, color=INK)
        _days(ax, meta)
    _hours(axes[-1, 0])
    axes[-1, 0].set_xlim(pd.Timestamp(meta["start"]), pd.Timestamp(meta["end"]))
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch
    hs = [Patch(color=sty[calls[0]][0], label="running (upper half; station color)"),
          Patch(color="#3b3a36", label="search and pounce (lower half)"),
          Line2D([], [], marker="o", ls="", color=INK, markersize=4, label="new multipliers")]
    mr = T.get("log_multi_runs")
    if mr is not None and len(mr) and set(mr.call) & set(calls):
        hs.append(Patch(color=MULTI_SHADE, label="three run frequencies held at once"))
    axes[0, 0].legend(handles=hs, loc="lower left", bbox_to_anchor=(0, 1.12), ncol=2 if len(hs) > 3 else 3,
                      fontsize=7.5)
    return png(fig)


def score_gap(T, meta):
    """Where the score difference came from: by band, the reference's extra multipliers (by type) and extra QSO points
    (by the continent worked) over the other station."""
    pair = log_ref(T)
    if not pair:
        return None
    if len(pair[1]) > 1:
        return score_gap_many(T, meta, *pair)
    a, b = pair[0], pair[1][0]
    import logstats
    lb, q = T["log_bands"], T["log_qsos"]
    bands = top_down([x for x in meta["bands"] if x in set(lb.band)])
    mtypes = [m for m in logstats.MTYPES if f"mult_{m}" in lb]
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(7.6, 0.9 + 0.42 * len(bands)), sharey=True)
    ya = np.arange(len(bands))[::-1]

    def diff(col):
        g = lb.pivot_table(index="band", columns="call", values=col, aggfunc="sum").reindex(bands).fillna(0)
        return g.get(a, 0) - g.get(b, 0)

    def bars(ax, parts, shades, title):
        pos, neg = np.zeros(len(bands)), np.zeros(len(bands))
        for lab, v in parts:
            v = np.asarray(v, float)
            left = np.where(v >= 0, pos, neg)
            ax.barh(ya, v, left=left, color=shades[lab], height=0.62, label=lab, edgecolor="white", lw=0.8)
            pos, neg = pos + np.clip(v, 0, None), neg + np.clip(v, None, 0)
        tot = pos + neg
        span = max(np.abs(pos).max(), np.abs(neg).max(), 1)
        for y, t_, p, n_ in zip(ya, tot, pos, neg):
            ax.annotate(f"{t_:+,.0f}", (p if t_ >= 0 else n_, y), xytext=(4 if t_ >= 0 else -4, 0),
                        textcoords="offset points", ha="left" if t_ >= 0 else "right", va="center", fontsize=8)
        ax.set_xlim(-span * 1.35, span * 1.35)
        ax.axvline(0, color=MUTED, lw=0.8)
        ax.set_title(title, fontsize=9)
        ax.grid(axis="y", visible=False)

    bars(ax1, [(logstats.MULT_LABEL[m], diff(f"mult_{m}")) for m in mtypes],
         {logstats.MULT_LABEL[m]: MULT_SHADES[m] for m in mtypes}, f"Multipliers: {a} minus {b}")
    p = q[~q.dupe].assign(cg=lambda d: d.continent.where(d.continent.isin(["EU", "NA"]), "other"))
    pv = p.pivot_table(index=["band", "cg"], columns="station", values="pts", aggfunc="sum").fillna(0)
    pd_ = (pv.get(a, 0) - pv.get(b, 0)).unstack("cg").reindex(bands).fillna(0)
    bars(ax2, [(cg, pd_.get(cg, pd.Series(0, index=bands))) for cg in ("EU", "NA", "other")], CONT_SHADES,
         f"QSO points: {a} minus {b}, by continent worked")
    ax1.set_yticks(ya)
    ax1.set_yticklabels(bands)
    for ax in (ax1, ax2):
        ax.legend(fontsize=7.5, loc="upper center", bbox_to_anchor=(0.5, -0.04), ncol=3)
        ax.tick_params(axis="x", labelbottom=False, length=0)
        ax.text(0.98, 1.0, f"{a} ahead →", transform=ax.transAxes, ha="right", va="bottom", fontsize=7.5,
                color=MUTED)
        ax.text(0.02, 1.0, f"← {b} ahead", transform=ax.transAxes, ha="left", va="bottom", fontsize=7.5,
                color=MUTED)
    ax1.set_title(f"Multipliers: {a} minus {b}", fontsize=9, pad=14)
    ax2.set_title(f"QSO points: {a} minus {b}, by continent worked", fontsize=9, pad=14)
    return png(fig)


def score_gap_many(T, meta, a, others):
    """Three or more scored logs: by band, the reference's lead in multipliers and in QSO points over each other
    station (one bar per station, in its color)."""
    lb = T["log_bands"]
    bands = top_down([x for x in meta["bands"] if x in set(lb.band)])
    sty = style(meta["calls"])
    k = len(others)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(7.6, 1.0 + (0.18 * k + 0.22) * len(bands)), sharey=True)
    ya = np.arange(len(bands))[::-1].astype(float)
    h = 0.8 / k
    for ax, col, title in ((ax1, "mults", f"Multipliers: {a}'s lead"), (ax2, "points", f"QSO points: {a}'s lead")):
        g = lb.pivot_table(index="band", columns="call", values=col, aggfunc="sum").reindex(bands).fillna(0)
        lo, hi = 0.0, 0.0
        for i, b in enumerate(others):
            v = (g.get(a, 0) - g.get(b, 0)).to_numpy(float)
            y = ya + 0.4 - h * (i + 0.5)
            ax.barh(y, v, height=h * 0.86, color=sty[b][0], label=f"over {b}", edgecolor="white", lw=0.5)
            lo, hi = min(lo, v.min()), max(hi, v.max())
        pad = 0.15 * max(hi - lo, 1)
        ax.set_xlim(lo - pad, hi + pad)
        ax.axvline(0, color=MUTED, lw=0.8)
        ax.set_title(title, fontsize=9, pad=14)
        ax.grid(axis="y", visible=False)
        ax.text(0.98, 1.0, f"{a} ahead →", transform=ax.transAxes, ha="right", va="bottom", fontsize=7.5,
                color=MUTED)
        ax.text(0.02, 1.0, f"← {a} behind", transform=ax.transAxes, ha="left", va="bottom", fontsize=7.5,
                color=MUTED)
    ax1.set_yticks(ya)
    ax1.set_yticklabels(bands)
    ax1.legend(fontsize=7.5, loc="upper center", bbox_to_anchor=(1.05, -0.06), ncol=min(5, k))
    return png(fig)
