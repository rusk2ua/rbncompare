"""RBN comparison of up to five stations in one contest.

Generalized from the CQWW CW 2026 study (github.com/rusk2ua/cqww-cw-2026-analysis, scripts/03_analysis.py),
itself following the NYQP 2026 mobile study. Stations are compared where the same skimmer heard them on the same
band at nearly the same time, so the skimmer's antenna, noise and distance cancel out:
  - paired SNR: same skimmer and band, spots within 10 minutes;
  - fixed-effects model: SNR = station + skimmer + 2-hour block, per band, overall and per receive region.
The first station entered is the reference. Without a log, a spot is kept only when another skimmer heard the
same call on the same band within 1 kHz and 10 minutes; with a Cabrillo log, a spot is kept when the log shows
a QSO on that band within 10 minutes.
"""
import itertools

import numpy as np
import pandas as pd

CATEGORY_LABELS = {"soab": "Single op, all band", "sosb": "Single op, single band", "ms": "Multi-single",
                   "m2": "Multi-two", "mm": "Multi-multi", "checklog": "Checklog / not stated"}
# Power categories and their limits (output watts), as in the CQ, ARRL, NAQP and Stew Perry rules (checked
# 2026-12-07: cqww.com/rules.htm, cqwpx.com/rules.htm, contests.arrl.org/ContestRules, ncjweb.com/NAQP-Rules.pdf,
# kkn.net/stew/stew_rules.html). A station is taken to run its category's limit. Single ops may be high, low or
# QRP; multi-ops are high power unless the contest's calendar entry lists other power categories for that multi type
# ("multi_power", first = default, e.g. CQ WW Multi-Single low power, IARU HF Multi-Two low power only); a
# low-power-only contest ("max_power": NAQP) caps everyone at 100 W.
POWER_WATTS = {"high": 1500, "low": 100, "qrp": 5}
POWER_LABELS = {"high": "high power", "low": "low power", "qrp": "QRP"}
SINGLE_OP = ("soab", "sosb")
MULTI_OP = ("ms", "m2", "mm")


def power_choices(typ, contest=None):
    """Power categories an entry type may enter in a contest, the default first."""
    if typ in SINGLE_OP:
        ch = ["high", "low", "qrp"]
    elif typ in MULTI_OP:
        ch = list(((contest or {}).get("multi_power") or {}).get(typ) or ["high"])
    else:
        ch = ["high"]
    cap = (contest or {}).get("max_power")
    if cap in POWER_WATTS:
        ch = [p for p in ch if POWER_WATTS[p] <= POWER_WATTS[cap]] or [cap]
    return ch


def power_of(cat, contest=None):
    """'high', 'low' or 'qrp' for an entry: the one asked for if the contest offers it to that type, else the
    default. Without a contest, multi-ops may still be low power or QRP (as read from a log)."""
    cat = cat or {}
    p = cat.get("power")
    if contest is None:
        return p if p in POWER_WATTS and cat.get("type") in SINGLE_OP + MULTI_OP else "high"
    ch = power_choices(cat.get("type"), contest)
    p = p if p in ch else ch[0]
    cap = (contest or {}).get("max_power")
    if cap in POWER_WATTS and POWER_WATTS[p] > POWER_WATTS[cap]:
        p = cap
    return p


ZONES = [0, 1000, 3000, 6000, 9000, 20001]
ZLAB = ["<1000 km", "1000–3000 km", "3000–6000 km", "6000–9000 km", ">9000 km"]
REGIONS = ["EU", "NA-E", "NA-W", "JA", "AS", "SA", "OC", "AF"]
REGION_NAMES = {"EU": "Europe", "NA-E": "North America east of 100°W", "NA-W": "North America west of 100°W",
                "JA": "Japan", "AS": "Asia outside Japan", "SA": "South America", "OC": "Oceania", "AF": "Africa"}
FE_REGIONS = ["EU", "NA-E", "NA-W", "JA", "SA"]
WEST_PFX = {"K7", "W7", "N7", "K6", "W6", "N6", "VE7", "KH6", "KL"}
MIN_PAIRS = 10


# An hour counts as on the air with at least 6 five-minute bins with spots (half the hour); it is a two-band hour
# when at least half of those bins had spots on two or more bands, a one-band hour when at most one did.
TWO_BAND_ACTIVE_BINS = 6


# The RBN's count of active skimmers (those spotting anyone calling CQ) is by continent and hour. A continent's share
# is shown only when every region in it was chosen; the hours counted are those in which the station was heard on
# the band by at least SHARE_MIN_SKIMMERS skimmers, so a stray spot doesn't count as an hour on the band.
CONTINENT_REGIONS = {"EU": ["EU"], "NA": ["NA-E", "NA-W"], "AS": ["JA", "AS"], "SA": ["SA"], "OC": ["OC"],
                     "AF": ["AF"]}
SHARE_MIN_SKIMMERS = 2


def skimmer_share(t, cond, regions):
    """Share of the skimmers active on a band that heard the station, per call, band and continent (plus "All"):
    summed over the hours the station was on the band, skimmers that heard it / skimmers active. Unlike raw skimmer
    counts this can be compared across bands, which have very different numbers of skimmers."""
    cols = ["call", "band", "continent", "hours", "heard", "active", "share_pct"]
    conts = [k for k, rs in CONTINENT_REGIONS.items() if all(r in regions for r in rs) and f"skimmers_{k}" in cond]
    if not conts or not len(t):
        return pd.DataFrame(columns=cols)
    heard = t[t.de_cont.isin(conts)].groupby(["call", "band", "hour", "de_cont"]).skimmer.nunique().unstack(
        fill_value=0).reindex(columns=conts, fill_value=0)
    heard = heard[heard.sum(axis=1) >= SHARE_MIN_SKIMMERS].reset_index()
    act = cond[["hour", "band"] + [f"skimmers_{k}" for k in conts]].rename(columns=lambda x: x.replace("skimmers_", ""))
    m = heard.merge(act, on=["hour", "band"], how="inner", suffixes=("", "_act"))
    rows = []
    for (c, b), g in m.groupby(["call", "band"], sort=False):
        for k in conts + ["All"]:
            ks = conts if k == "All" else [k]
            h = g[ks].sum(axis=1)
            a = g[[f"{x}_act" for x in ks]].sum(axis=1)
            # A skimmer can hear the station in an hour it spotted no other CQ; never count more than were active.
            h, a = h[a > 0], a[a > 0]
            hh, aa = int(h.clip(upper=a).sum()), int(a.sum())
            if aa:
                rows.append((c, b, k, int(len(a)), hh, aa, round(100 * hh / aa, 1)))
    return pd.DataFrame(rows, columns=cols)


def category_label(cat):
    lab = CATEGORY_LABELS.get(cat.get("type"), cat.get("type", ""))
    if cat.get("power") in ("low", "qrp") and cat.get("type") in SINGLE_OP + MULTI_OP:
        lab += f", {POWER_LABELS[cat['power']]}"
    if cat.get("type") == "sosb":
        if not cat.get("band"):
            return f"{lab} (band not found)"
        how = {"spots": ", detected from spots", "log": ", from the log"}.get(cat.get("detected"), "")
        return f"{lab} ({cat['band']}{how})"
    return lab


def km(lat1, lon1, lat2, lon2):
    la1, lo1, la2, lo2 = map(np.radians, [lat1, lon1, lat2, lon2])
    a = np.sin((la2 - la1) / 2) ** 2 + np.cos(la1) * np.cos(la2) * np.sin((lo2 - lo1) / 2) ** 2
    return 6371 * 2 * np.arcsin(np.sqrt(a))


def region_of(de_cont, de_pfx, lon):
    if de_cont == "NA":
        if pd.isna(lon):
            return "NA-W" if de_pfx in WEST_PFX else "NA-E"
        return "NA-W" if lon < -100 else "NA-E"
    if de_cont == "AS":
        return "JA" if de_pfx == "JA" else "AS"
    return de_cont


def corroborated(g):
    g = g.sort_values("date")
    d, f, s = g.date.values, g.freq.values, g.skimmer.values
    ok = np.zeros(len(g), bool)
    lo = hi = 0
    for i in range(len(g)):
        while d[lo] < d[i] - np.timedelta64(10, "m"):
            lo += 1
        while hi < len(g) and d[hi] <= d[i] + np.timedelta64(10, "m"):
            hi += 1
        w = slice(lo, hi)
        ok[i] = bool(((np.abs(f[w] - f[i]) <= 1.0) & (s[w] != s[i])).any())
    return pd.Series(ok, index=g.index)


# Cabrillo QSO-line modes (wwrof.org/cabrillo/cabrillo-qso-data, "mo": CW, PH, FM, RY, DG; read 2026-12-10). The RBN
# spots CW and RTTY, never voice, so phone and FM QSOs can't be set against spots.
VOICE_MODES = {"PH", "FM"}


def spottable(log):
    """The QSOs the RBN could have spotted (not phone or FM). Logs without a mode column are kept whole."""
    if log is None or "mode" not in log:
        return log
    return log[~log["mode"].astype(str).str.upper().isin(VOICE_MODES)]


def in_log(g, log):
    """Spot is within 10 minutes of a logged QSO on the same band."""
    out = pd.Series(False, index=g.index)
    for b, gb in g.groupby("band"):
        q = np.sort(log[log.band == b].time.values.astype("datetime64[ns]"))
        if len(q) == 0:
            continue
        a = gb.date.values.astype("datetime64[ns]")
        i = np.searchsorted(q, a)
        dl = np.abs(a - q[np.clip(i - 1, 0, len(q) - 1)])
        dr = np.abs(q[np.clip(i, 0, len(q) - 1)] - a)
        out.loc[gb.index] = np.minimum(dl, dr) <= np.timedelta64(10, "m")
    return out


def fe_fit(d, calls, ref):
    """Least squares SNR = station + skimmer + 2-h block; returns station effects vs ref (dB) with SEs."""
    ok = d.groupby("skimmer").call.nunique()
    d = d[d.skimmer.isin(ok[ok >= 2].index)]
    if d.call.nunique() < 2 or ref not in set(d.call):
        return []
    others = [c for c in calls if c != ref and c in set(d.call)]
    Xc = np.column_stack([(d.call == c).astype(float) for c in others])
    Xs = pd.get_dummies(d.skimmer, drop_first=True).astype(float).values
    Xh = pd.get_dummies(d.blk, drop_first=True).astype(float).values
    A = np.column_stack([np.ones(len(d)), Xc, Xs, Xh])
    y = d.snr.values.astype(float)
    beta, *_ = np.linalg.lstsq(A, y, rcond=None)
    resid = y - A @ beta
    dof = max(1, len(d) - np.linalg.matrix_rank(A))
    cov = (resid ** 2).sum() / dof * np.linalg.pinv(A.T @ A)
    return [dict(station=c, vs=ref, spots_used=len(d), skimmers_used=d.skimmer.nunique(),
                 n_station_spots=int((d.call == c).sum()), n_ref_spots=int((d.call == ref).sum()),
                 db=round(float(beta[i]), 1), se_db=round(float(np.sqrt(max(cov[i, i], 0))), 1))
            for i, c in enumerate(others, start=1)]


def pairs(t, a, b, tol="10min"):
    A, B = t[t.call == a], t[t.call == b]
    if A.empty or B.empty:
        return pd.DataFrame()
    m = pd.merge_asof(A.sort_values("date"), B.sort_values("date")[["date", "skimmer", "band", "snr"]],
                      on="date", by=["skimmer", "band"], tolerance=pd.Timedelta(tol),
                      direction="nearest", suffixes=("", "_b")).dropna(subset=["snr_b"])
    m["pair"] = f"{a} vs {b}"
    m["a"], m["b"] = a, b
    m["d_db"] = m.snr - m.snr_b
    return m


def run(contest, stations, spots, floors, cond, skimmers, geomag, variants=None, regions=None):
    """stations: list of dicts {call, category {type, band}, lat, lon, position, log (DataFrame or None)}.
    regions: the skimmer regions to compare at (default all). Screening and band detection still use every
    skimmer; only the comparison is limited. Returns {"tables": {name: DataFrame}, "meta": {...}}."""
    regions = [r for r in REGIONS if r in (regions or REGIONS)] or list(REGIONS)
    CALLS = [s["call"] for s in stations]
    ref = CALLS[0]
    bands = [b for b in contest["bands"]]
    START = contest["start_dt"].replace(tzinfo=None)
    END = contest["end_dt"].replace(tzinfo=None)
    st = {s["call"]: dict(s, category=dict(s["category"])) for s in stations}
    for s in st.values():
        s["category"]["power"] = power_of(s["category"], contest)
    T = {}

    t = spots.copy()
    sk = skimmers[["skimmer", "grid", "lat", "lon"]]
    t = t.merge(sk, on="skimmer", how="left")
    loc = {c: (st[c].get("lat"), st[c].get("lon")) for c in CALLS}
    t["km"] = [round(float(km(*loc[c], la, lo))) if loc[c][0] is not None and pd.notna(la) else np.nan
               for c, la, lo in zip(t.call, t.lat, t.lon)]
    t["zone"] = pd.cut(t.km, ZONES, labels=ZLAB)
    t["region"] = [region_of(c, p, lo) for c, p, lo in zip(t.de_cont, t.de_pfx, t.lon)]
    t = t.sort_values(["call", "date"]).reset_index(drop=True)

    # ---------- 0. screening ----------
    # Each spot is first checked against the station's log (QSO on that band within 10 min) or, without a log,
    # for a second skimmer; then contest bands, and single-band entries' band (detected when not given).
    t["reason"] = ""
    t.loc[~t.band.isin(bands), "reason"] = "not a contest band"
    t["check"] = False
    for c in CALLS:
        log = st[c].get("log")
        m = t.call == c
        if not m.any():
            continue
        if log is not None and len(log):
            t.loc[m, "check"] = in_log(t[m], spottable(log))
        else:
            t.loc[m, "check"] = pd.concat([corroborated(g) for _, g in t[m].groupby("band")])
    for c in CALLS:
        cat = dict(st[c]["category"])
        if cat.get("type") != "sosb":
            continue
        if not cat.get("band"):
            log = st[c].get("log")
            if log is not None and len(log):
                counts, how = log[log.band.isin(bands)].band.value_counts(), "log"
            else:
                counts, how = t[(t.call == c) & t.check & t.band.isin(bands)].band.value_counts(), "spots"
            if len(counts):
                cat.update(band=counts.idxmax(), detected=how)
                st[c]["category"] = cat
        if cat.get("band"):
            t.loc[(t.call == c) & (t.band != cat["band"]) & (t.reason == ""), "reason"] = "off-band for single-band entry"
    for c in CALLS:
        m = (t.call == c) & ~t.check & (t.reason == "")
        t.loc[m, "reason"] = ("no logged QSO on that band within 10 min" if st[c].get("log") is not None
                              else "uncorroborated (single skimmer)")
    t["valid"] = t.reason == ""
    scr = t.groupby(["call", "band"]).agg(raw=("valid", "size"), kept=("valid", "sum")).reset_index()
    scr["dropped"] = scr.raw - scr.kept
    scr["method"] = scr.call.map(lambda c: "log" if st[c].get("log") is not None else "second skimmer")
    T["spot_screening"] = scr
    T["spots_dropped"] = t[~t.valid][["date", "call", "band", "freq", "skimmer", "snr", "reason"]]
    t = t[t.valid].drop(columns=["reason", "check", "valid"]).reset_index(drop=True)
    # ---------- skimmer regions chosen for the comparison ----------
    in_regions = t.region.isin(regions)
    region_excluded = t[~in_regions].groupby("region").size().to_dict()
    t = t[in_regions].reset_index(drop=True)
    T["spots_kept"] = t[["date", "call", "band", "freq", "skimmer", "de_cont", "region", "grid", "km", "zone", "snr",
                         "wpm", "tx_mode"]]
    # Where each skimmer is (from its grid square), for the report maps.
    T["skimmer_locations"] = (t[t.lat.notna()].groupby("skimmer", sort=True)
                              .agg(grid=("grid", "first"), lat=("lat", "first"), lon=("lon", "first"),
                                   region=("region", "first")).reset_index())
    heard = [c for c in CALLS if (t.call == c).any()]

    # ---------- 1. summaries ----------
    def nuniq(mask):
        return lambda s: s[mask(t.loc[s.index])].nunique()

    summ = t.groupby(["call", "band"]).agg(
        spots=("snr", "size"), skimmers=("skimmer", "nunique"),
        eu_skimmers=("skimmer", nuniq(lambda d: d.region == "EU")),
        ja_as_skimmers=("skimmer", nuniq(lambda d: d.region.isin(["JA", "AS"]))),
        median_snr=("snr", "median"), max_snr=("snr", "max"), max_km=("km", "max"),
        median_wpm=("wpm", "median")).reset_index()
    summ["band"] = pd.Categorical(summ.band, bands)
    summ["call"] = pd.Categorical(summ.call, CALLS)
    T["station_band_summary"] = summ.sort_values(["call", "band"])
    tot = t.groupby("call").agg(spots=("snr", "size"), skimmers=("skimmer", "nunique"),
                                eu_skimmers=("skimmer", nuniq(lambda d: d.region == "EU")),
                                skimmer_countries=("de_pfx", "nunique"), median_wpm=("wpm", "median")).reindex(CALLS)
    tot.insert(0, "category", [category_label(st[c]["category"]) for c in CALLS])
    tot.insert(1, "position", [st[c].get("position", "") for c in CALLS])
    T["station_totals"] = tot.reset_index()
    reg = t.groupby(["call", "band", "region"]).skimmer.nunique().unstack(fill_value=0)
    T["skimmers_by_region"] = reg.reindex(columns=REGIONS, fill_value=0).reset_index() if len(reg) else pd.DataFrame()

    # ---------- 2. segments, activity, silences ----------
    segs = []
    for (c, b), g in t.groupby(["call", "band"]):
        g = g.copy()
        g["seg"] = (g.date.diff().dt.total_seconds() / 60 > 15).cumsum()
        s = g.groupby("seg").agg(band=("band", "first"), start=("date", "min"), end=("date", "max"),
                                 spots=("snr", "size"), run_freq=("freq", lambda x: x.round(1).mode().iloc[0]),
                                 skimmers=("skimmer", "nunique"))
        s["minutes"] = ((s.end - s.start).dt.total_seconds() / 60).round(1)
        s.insert(0, "call", c)
        segs.append(s.reset_index(drop=True))
    segs = pd.concat(segs).sort_values(["call", "start"]) if segs else pd.DataFrame(
        columns=["call", "band", "start", "end", "spots", "run_freq", "skimmers", "minutes"])
    T["band_segments"] = segs
    t["bin5"] = t.date.dt.floor("5min")
    act = t.groupby(["call", "band"]).bin5.nunique().mul(5).unstack(fill_value=0).reindex(columns=bands, fill_value=0)
    act = act.reindex(heard)
    act["total_active_min"] = t.groupby("call").bin5.nunique().mul(5)
    act["total_active_h"] = (act.total_active_min / 60).round(1)
    T["active_minutes_by_band"] = act.reset_index()
    sil = []
    for c, g in t.groupby("call"):
        d = pd.concat([pd.Series([START]), g.date.sort_values(), pd.Series([END])]).reset_index(drop=True)
        gap = d.diff().dt.total_seconds() / 60
        for i in np.where(gap > 30)[0]:
            sil.append(dict(call=c, start=d[i - 1], end=d[i], minutes=round(gap[i])))
    sil = pd.DataFrame(sil, columns=["call", "start", "end", "minutes"])
    T["silences"] = sil

    pat = []
    long = segs[segs.minutes >= 5]
    for c, g in t.groupby("call"):
        g = g.sort_values("date")
        m = g.assign(m=g.date.dt.floor("1min")).groupby("m").band.agg(lambda x: x.value_counts().idxmax())
        inter = 0
        for b in g.band.unique():
            a = g[g.band == b].date.values
            o = np.sort(g[g.band != b].date.values)
            if len(o) == 0:
                continue
            i = np.searchsorted(o, a)
            dl = np.abs(a - o[np.clip(i - 1, 0, len(o) - 1)])
            dr = np.abs(o[np.clip(i, 0, len(o) - 1)] - a)
            inter += int((np.minimum(dl, dr) <= np.timedelta64(120, "s")).sum())
        mins = g.assign(m=g.date.dt.floor("1min")).groupby("m").band.nunique()
        ls = long[long.call == c]
        pat.append(dict(call=c, spots=len(g), band_changes=int((m != m.shift()).sum() - 1),
                        pct_spots_other_band_within_2min=round(100 * inter / len(g), 1),
                        pct_spotted_minutes_on_2plus_bands=round(100 * (mins >= 2).mean(), 1),
                        run_segments_5min_plus=len(ls),
                        median_segment_min=round(float(ls.minutes.median()), 0) if len(ls) else np.nan,
                        distinct_run_freqs=int(g.assign(f=g.freq.round(0)).groupby("band").f.nunique().sum()),
                        median_wpm=g.wpm.median(), active_h=float(act.loc[c, "total_active_h"]),
                        silent_h=round(sil[sil.call == c].minutes.sum() / 60, 1)))
    T["operating_pattern"] = pd.DataFrame(pat).set_index("call").reindex(heard).reset_index() if pat else pd.DataFrame()

    # Multi-single stations: minutes heard by >=2 skimmers on each of two bands (the RBN can't tell which
    # transmitter sent them).
    two = []
    for c in heard:
        if st[c]["category"].get("type") != "ms":
            continue
        n = t[t.call == c].assign(m=lambda d: d.date.dt.floor("1min"))
        mm = n.groupby(["m", "band"]).agg(skimmers=("skimmer", "nunique"), freq=("freq", "median")).reset_index()
        cnt = mm[mm.skimmers >= 2].groupby("m").band.nunique()
        x = mm[mm.m.isin(cnt[cnt >= 2].index) & (mm.skimmers >= 2)].copy()
        x.insert(0, "call", c)
        two.append(x)
    T["multi_single_two_band_minutes"] = pd.concat(two) if two else pd.DataFrame(
        columns=["call", "m", "band", "skimmers", "freq"])

    # Two-band running, hour by hour: 5-minute bins with spots on two or more bands. Expected of single-op all-band
    # entries (2BSIQ) and of M/2 and M/M (two or more run transmitters); hours without it are what's worth noting.
    tb = []
    for c in heard:
        g = t[t.call == c]
        bins = g.groupby("bin5").band.nunique().rename("bands").reset_index()
        bins["hour"] = bins.bin5.dt.floor("h")
        h = bins.groupby("hour").agg(active_bins=("bands", "size"),
                                     two_band_bins=("bands", lambda x: int((x >= 2).sum()))).reset_index()
        h["bands"] = g.assign(hour=g.date.dt.floor("h")).groupby("hour").band.nunique().reindex(h.hour).to_numpy()
        h.insert(0, "call", c)
        tb.append(h)
    tb = pd.concat(tb, ignore_index=True) if tb else pd.DataFrame(
        columns=["call", "hour", "active_bins", "two_band_bins", "bands"])
    on_air = tb.active_bins >= TWO_BAND_ACTIVE_BINS
    tb["status"] = np.select([~on_air, tb.two_band_bins * 2 >= tb.active_bins, tb.two_band_bins <= 1],
                             ["off", "two", "one"], "some")
    T["two_band_hourly"] = tb

    # ---------- 3. reach ----------
    t["hour"] = t.date.dt.floor("h")
    reach = t.groupby(["call", "band", "hour"]).agg(
        spots=("snr", "size"), skimmers=("skimmer", "nunique"), median_snr=("snr", "median"),
        eu_skimmers=("skimmer", lambda s: s[t.loc[s.index, "region"] == "EU"].nunique()),
        ja_as_skimmers=("skimmer", lambda s: s[t.loc[s.index, "region"].isin(["JA", "AS"])].nunique())).reset_index()
    T["hourly_reach"] = reach
    T["hourly_reach_allbands"] = t.groupby(["call", "hour"]).agg(
        spots=("snr", "size"), skimmers=("skimmer", "nunique"),
        band=("band", lambda x: x.value_counts().idxmax())).reset_index()
    T["reach_by_distance"] = t.groupby(["call", "band", "zone"], observed=True).skimmer.nunique().rename(
        "skimmers").reset_index()

    # ---------- 4. paired SNR ----------
    P = [pairs(t, a, b) for a, b in itertools.combinations(heard, 2)]
    P = pd.concat([p for p in P if len(p)]) if any(len(p) for p in P) else pd.DataFrame(
        columns=["pair", "a", "b", "date", "band", "skimmer", "region", "km", "snr", "snr_b", "d_db"])
    T["paired_snr"] = P[["pair", "date", "band", "skimmer", "region", "km", "snr", "snr_b", "d_db"]]
    if len(P):
        ps = P.groupby(["pair", "a", "b", "band"]).agg(
            pairs=("d_db", "size"), skimmers=("skimmer", "nunique"), median_db=("d_db", "median"),
            mean_db=("d_db", "mean"), p25=("d_db", lambda x: np.percentile(x, 25)),
            p75=("d_db", lambda x: np.percentile(x, 75))).reset_index()
        T["paired_snr_summary"] = ps[ps.pairs >= MIN_PAIRS].round(2)
        pr = P.groupby(["pair", "a", "b", "band", "region"]).agg(pairs=("d_db", "size"), skimmers=("skimmer", "nunique"),
                                                                 median_db=("d_db", "median")).reset_index()
        T["paired_snr_by_region"] = pr[pr.pairs >= MIN_PAIRS]
    else:
        T["paired_snr_summary"] = pd.DataFrame(columns=["pair", "a", "b", "band", "pairs", "skimmers", "median_db",
                                                        "mean_db", "p25", "p75"])
        T["paired_snr_by_region"] = pd.DataFrame(columns=["pair", "a", "b", "band", "region", "pairs", "skimmers",
                                                          "median_db"])

    # ---------- 5. fixed effects ----------
    t["blk"] = t.date.dt.floor("2h").astype(str)
    rows = []
    for band in bands:
        tb = t[t.band == band]
        present = [c for c in CALLS if c in set(tb.call)]
        if len(present) < 2:
            continue
        r0 = present[0]   # the first-entered station heard on this band is the reference
        for r in fe_fit(tb, CALLS, r0):
            rows.append(dict(band=band, rx_region="all", **r))
        for rg in FE_REGIONS:
            for r in fe_fit(tb[tb.region == rg], CALLS, r0):
                if r["n_station_spots"] >= 30 and r["n_ref_spots"] >= 30:
                    rows.append(dict(band=band, rx_region=rg, **r))
    T["fixed_effects_snr"] = pd.DataFrame(rows, columns=["band", "rx_region", "station", "vs", "spots_used",
                                                         "skimmers_used", "n_station_spots", "n_ref_spots", "db",
                                                         "se_db"])

    # ---------- 6. decode floor ----------
    tf = t.merge(floors[["skimmer", "band", "tx_mode", "floor"]], on=["skimmer", "band", "tx_mode"], how="left")
    tf["near_floor"] = tf.snr <= tf.floor + 3
    thr = tf.groupby(["call", "band"]).near_floor.mean().mul(100).round(0).unstack()
    T["pct_spots_within_3db_of_floor"] = thr.reindex(columns=[b for b in bands if b in thr.columns]).reindex(
        heard).reset_index() if len(thr) else pd.DataFrame()

    # ---------- 7. run frequencies ----------
    rf = t.assign(f=t.freq.round(0)).groupby(["call", "band", "f"]).size().rename("spots").reset_index()
    T["run_frequencies"] = rf.sort_values(["call", "band", "spots"], ascending=[True, True, False])

    # ---------- 8. conditions ----------
    c2 = cond[cond.band.isin(bands)].copy()
    T["conditions_hourly"] = c2
    if "skimmers_EU" in c2:
        share = reach.merge(c2[["hour", "band", "skimmers_EU"]], on=["hour", "band"], how="left")
        share["eu_share_pct"] = (100 * share.eu_skimmers / share.skimmers_EU.replace(0, np.nan)).round(1)
        T["hourly_eu_share"] = share
    T["skimmer_share"] = skimmer_share(t, c2, regions)
    T["geomagnetic"] = geomag

    # ---------- 9. logs ----------
    # Only CW and RTTY QSOs are set against the spots. A log that is all phone has nothing to compare (the station
    # is in the log sections only); a mixed log's phone QSOs are counted in log_voice_qsos.
    lrows, trows, voice_only, voice_qsos = [], [], [], {}
    for c in CALLS:
        log = st[c].get("log")
        if log is None:
            continue
        lall = log[(log.time >= START) & (log.time < END) & log.band.isin(bands)]
        lw = spottable(lall)
        if len(lall) > len(lw):
            voice_qsos[c] = int(len(lall) - len(lw))
        if len(lall) and not len(lw):
            voice_only.append(c)
            continue
        q = lw.groupby("band").size()
        spotted = t[t.call == c].groupby("band").bin5.nunique().mul(5)
        lmin = lw.assign(b5=lw.time.dt.floor("5min")).groupby("band").b5.nunique().mul(5)
        for b in bands:
            lrows.append(dict(call=c, band=b, qsos=int(q.get(b, 0)), log_active_min=int(lmin.get(b, 0)),
                              rbn_spotted_min=int(spotted.get(b, 0))))
        # Time on any band: each 5-minute slot once, however many bands had QSOs (or spots) in it. Adding the bands
        # up would count a two-radio station's overlapping minutes twice and can pass the contest's length.
        lb5 = lw[lw.band.isin(bands)].assign(b5=lw.time.dt.floor("5min")).groupby("b5").band.nunique()
        sb5 = t[(t.call == c) & t.band.isin(bands)].groupby("bin5").band.nunique()
        trows.append(dict(call=c, qsos=int(lw.band.isin(bands).sum()), log_any_min=5 * len(lb5),
                          log_two_band_min=5 * int((lb5 >= 2).sum()), log_band_sum_min=int(lmin.sum()),
                          rbn_any_min=5 * len(sb5), rbn_two_band_min=5 * int((sb5 >= 2).sum()),
                          rbn_band_sum_min=int(spotted.sum())))
    if lrows:
        T["log_vs_rbn"] = pd.DataFrame(lrows)
        T["log_vs_rbn_time"] = pd.DataFrame(trows)
        T["log_qsos_hourly"] = pd.concat([
            st[c]["log"].assign(call=c, hour=lambda d: d.time.dt.floor("h")).groupby(["call", "band", "hour"])
            .size().rename("qsos").reset_index() for c in CALLS if st[c].get("log") is not None])
        import logstats
        T.update(logstats.analyze(st, contest, START, END))
    if variants is not None and len(variants):
        T["variant_calls"] = variants
    T["stations"] = pd.DataFrame([dict(call=c, category=category_label(st[c]["category"]),
                                       position=st[c].get("position", ""), lat=st[c].get("lat"),
                                       lon=st[c].get("lon"), log=st[c].get("log") is not None,
                                       power=st[c]["category"]["power"],
                                       watts=POWER_WATTS[st[c]["category"]["power"]],
                                       spots_kept=int((t.call == c).sum())) for c in CALLS])

    meta = dict(contest=contest["name"], contest_id=contest["id"], mode=contest["mode"], start=str(START),
                end=str(END), bands=bands, calls=CALLS, reference=ref, heard=heard,
                not_heard=[c for c in CALLS if c not in heard], voice_only=voice_only, log_voice_qsos=voice_qsos,
                spots_kept=int(len(t)),
                spots_dropped=int(len(T["spots_dropped"])), regions=regions,
                region_excluded={k: int(v) for k, v in region_excluded.items()})
    return {"tables": T, "meta": meta}
