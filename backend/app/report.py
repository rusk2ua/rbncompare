"""The written report: sections, narrative, tables and figures, built from the analysis tables.

The structure follows the CQWW CW 2026 RBN study (short version; stations; method and screening; conditions; CQ time;
signal strength by band and region; reach; per-station takeaways; caveats; appendices). Every sentence is generated
from a number in the tables, so the wording is plain and the claims are only the ones the data supports.

build(T, meta, figs) returns a list of blocks that outputs.py renders to PDF and HTML:
  ("kicker"|"title"|"subtitle"|"meta"|"h2"|"h3"|"h4"|"p"|"note", text)   text may contain <b>...</b>
  ("bullets", [text, ...])
  ("table", header, rows, widths)    widths: relative column widths, or None
  ("fig", key, caption[, html])      key into figs; numbered when rendered; html: caption for the interactive
                                     version in the web page (maps.INTERACTIVE), when it differs
"""
import datetime as dt
import html

import numpy as np
import pandas as pd

import charts
import maps
import narrative

REGION_NAMES = narrative.REGION_NAMES
REGION_COLS = ["EU", "JA", "SA", "NA-E", "NA-W"]
DX_REGIONS = ["EU", "JA", "SA"]


def e(x):
    return html.escape(str(x), quote=False)


def band_rank(bands):
    """Sort keys for tables with a row per band: 10 m first and 160 m last, as in the figures (charts.top_down). Map
    a band column through it as strings: a categorical column keeps its own category order when mapped."""
    return {b: i for i, b in enumerate(charts.top_down(bands))}


def hz(ts):
    return pd.Timestamp(ts).strftime("%H%MZ")


def day(ts):
    return pd.Timestamp(ts).strftime("%A")


def n(x):
    return f"{int(round(x)):,}"


def db(x, se=None):
    s = f"{x:+.1f}".replace("-", "−")
    return s + (f" ± {1.96 * se:.1f}" if se is not None else "") + " dB"


def plural(k, word):
    return f"{k} {word}{'' if k == 1 else 's'}"


def joinand(xs):
    xs = list(xs)
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]


def cat_type(label):
    label = (label or "").lower()
    if label.startswith("single op, single band"):
        return "sosb"
    if label.startswith("single op"):
        return "soab"
    if label.startswith("multi-single"):
        return "ms"
    if label.startswith("multi"):
        return "multi"
    return "other"


# Two-band running is expected of single-op all-band entries (2BSIQ) and of M/2 and M/M; stations closer than this
# share propagation closely enough that a difference in their two-band hours points to the station or the operators.
NEAR_KM = 1000
TWO_BAND_CAUSES = {
    "soab": "the station (a second radio or antenna that couldn't run the other open band) or the operator "
            "(fatigue, or a choice to stay on one band)",
    "multi": "the station (hardware that couldn't run two open bands at once) or staffing (often the quietest "
             "overnight hours)",
}


def hour_ranges(hours, limit=4):
    """'Sat 0300Z–0600Z, Sun 0100Z–0200Z' for a set of hours; the longest `limit` runs if there are more."""
    runs = []
    for h in sorted(pd.Timestamp(x) for x in hours):
        if runs and h - runs[-1][1] == pd.Timedelta(hours=1):
            runs[-1][1] = h
        else:
            runs.append([h, h])
    more = len(runs) > limit
    if more:
        runs = sorted(sorted(runs, key=lambda r: r[0] - r[1])[:limit])
    txt = [f"{day(a)[:3]} {hz(a)}–{hz(b + pd.Timedelta(hours=1))}" for a, b in runs]
    return ", ".join(txt) + (" and others" if more else "")


def two_band_hours(ctx, c):
    """{'two': [...], 'some': [...], 'one': [...]} hours on the air, from the two_band_hourly table."""
    tb = ctx.T.get("two_band_hourly")
    out = {"two": [], "some": [], "one": []}
    if tb is None or not len(tb):
        return out
    for r in tb[tb.call == c].itertuples():
        if r.status in out:
            out[r.status].append(r.hour)
    return out


def two_band_comparisons(ctx):
    """Paragraphs comparing two-band hours of nearby stations of the same class (SOAB with SOAB, M/2 or M/M with
    M/2 or M/M). Only nearby stations: elsewhere propagation differs too much to tell anything apart."""
    import itertools
    import analysis
    st = ctx.T["stations"].set_index("call")
    cls = {c: ctx.cat.get(c) for c in ctx.calls if ctx.cat.get(c) in TWO_BAND_CAUSES}
    tb = ctx.T.get("two_band_hourly")
    if tb is None or not len(tb):
        return [], []
    status = tb.pivot_table(index="hour", columns="call", values="status", aggfunc="first")
    paras, short = [], []
    for a, b in itertools.combinations(cls, 2):
        if cls[a] != cls[b] or a not in status or b not in status:
            continue
        la, lo, lb, ob = st.loc[a, "lat"], st.loc[a, "lon"], st.loc[b, "lat"], st.loc[b, "lon"]
        if any(pd.isna(x) for x in (la, lo, lb, ob)):
            continue
        d = analysis.km(la, lo, lb, ob)
        if d > NEAR_KM:
            continue
        x = status[[a, b]].dropna()
        x = x[x[a].isin(["two", "some", "one"]) & x[b].isin(["two", "some", "one"])]
        if len(x) < 3:
            continue
        what = "2BSIQ" if cls[a] == "soab" else "two bands at once"
        text = [f"{a} and {b} were {n(d)} km apart, so their propagation was mostly similar (though it still "
                f"depends on the direction and the band); both were on the air in {plural(len(x), 'hour')}."]
        for p_, q in ((a, b), (b, a)):
            adv = x.index[(x[p_] == "two") & (x[q] == "one")]
            if len(adv) >= 2:
                text.append(f"In {plural(len(adv), 'hour')} {p_} ran {what} while {q} was spotted on one band only "
                            f"({hour_ranges(adv)}): an advantage to {p_} that propagation doesn't explain, more likely "
                            f"{TWO_BAND_CAUSES[cls[a]]} at {q}.")
                short.append(f"{p_} ran {what} for {plural(len(adv), 'hour')} while nearby {q} was on one band.")
        both = x.index[(x[a] == "one") & (x[b] == "one")]
        if len(both) >= 2:
            text.append(f"In {plural(len(both), 'hour')} both were on one band only ({hour_ranges(both)}), which "
                        f"points to propagation: probably only one band was open enough to run.")
        if len(text) == 1:
            text.append(f"Their two-band hours lined up: neither ran {what} for more than an hour while the other "
                        f"was on one band.")
        paras.append(" ".join(text))
    return paras, short


class Ctx:
    def __init__(self, T, meta):
        self.T, self.meta = T, meta
        self.calls = [c for c in meta["calls"] if c in meta["heard"]]
        st = T["stations"].set_index("call")
        self.cat = {c: cat_type(st.loc[c, "category"]) for c in st.index}
        self.catlabel = {c: st.loc[c, "category"] for c in st.index}
        self.haslog = {c: bool(st.loc[c, "log"]) for c in st.index}
        self.power = {c: (st.loc[c, "power"] if "power" in st and isinstance(st.loc[c, "power"], str) else "high")
                      for c in st.index}
        fe = T["fixed_effects_snr"]
        self.fe = fe
        self.fe_all = fe[fe.rx_region == "all"]
        self.start, self.end = pd.Timestamp(meta["start"]), pd.Timestamp(meta["end"])
        self.hours = (self.end - self.start).total_seconds() / 3600
        self.ref = meta["reference"]
        import analysis
        self.regions = meta.get("regions") or list(analysis.REGIONS)
        self.all_regions = len(self.regions) == len(analysis.REGIONS)
        self.eu = "EU" in self.regions
        self.cols = [r for r in REGION_COLS if r in self.regions]

    def region_phrase(self):
        """'' for all regions, else 'skimmers in Europe only' / 'skimmers in 6 of 8 regions (not ...)'."""
        import analysis
        if self.all_regions:
            return ""
        names = analysis.REGION_NAMES
        if len(self.regions) == 1:
            return f"skimmers in {names[self.regions[0]]} only"
        left = [names[r] for r in analysis.REGIONS if r not in self.regions]
        return (f"skimmers in {len(self.regions)} of {len(analysis.REGIONS)} regions (not " + joinand(left) + ")")

    def effects(self, band, region="all"):
        """{station: (db, se)} on a band, reference 0, from the matched model."""
        d = self.fe[(self.fe.band == band) & (self.fe.rx_region == region)]
        if d.empty:
            return None, {}
        vs = d.vs.iloc[0]
        out = {vs: (0.0, 0.0)}
        out.update({r.station: (float(r.db), float(r.se_db)) for _, r in d.iterrows()})
        return vs, out

    def shared_bands(self):
        """Bands in the matched model, most stations first, then most spots used."""
        if self.fe_all.empty:
            return []
        g = self.fe_all.groupby("band").agg(k=("station", "size"), used=("spots_used", "max"))
        return list(g.sort_values(["k", "used"], ascending=False).index)


# ------------------------------------------------------------------ helpers for sentences
def compare(a, b, d, se):
    """'A was 2.1 dB louder than B' / 'A and B were even' (inside 2 standard errors or under 0.5 dB)."""
    if abs(d) < max(0.5, 2 * se):
        return f"{a} and {b} were even ({db(d)})"
    return f"{a} was {abs(d):.1f} dB {'louder' if d > 0 else 'weaker'} than {b}"


def watts(ctx, c):
    import analysis
    return analysis.POWER_WATTS[ctx.power.get(c, "high")]


def power_db(ctx, a, b):
    """dB that a's power limit gives it over b's (0 when the same category)."""
    return 10 * np.log10(watts(ctx, a) / watts(ctx, b))


def power_adjusted(ctx, others, vs, eff):
    """Sentence allowing for power when stations compared on a band are in different power categories."""
    out = []
    for x in others:
        p = power_db(ctx, x, vs)
        if abs(p) < 0.05:
            continue
        d, se = eff[x]
        out.append(f"{x} ({watts(ctx, x):,} W) would be {abs(p):.1f} dB {'louder' if p > 0 else 'weaker'} than {vs} "
                   f"({watts(ctx, vs):,} W) from power alone, so after allowing for power "
                   + compare(x, vs, d - p, se).replace(f"{x} was ", "it was ").replace(f"{x} and {vs} were ",
                                                                                         "they were "))
    if not out:
        return ""
    return " At their power limits, " + "; ".join(out) + "."


def power_sentence(ctx):
    """How power is treated, and what it means when the stations are in different power categories."""
    import analysis
    cats = {c: ctx.power.get(c, "high") for c in ctx.calls}
    lab = {c: f"{analysis.POWER_LABELS[p]} ({analysis.POWER_WATTS[p]:,} W)" for c, p in cats.items()}
    text = ("Power is taken from each entry's category, at the category limit: 1,500 W for high power, 100 W for "
            "low power and 5 W for QRP. A station may have run less than its limit.")
    if len(set(cats.values())) == 1:
        return text + (f" All were {lab[ctx.calls[0]]}, so power shouldn't explain the differences: they are "
                       f"antenna, location and terrain (and any station running below the limit).")
    groups = {}
    for c, p in cats.items():
        groups.setdefault(lab[c], []).append(c)
    hi = max(cats, key=lambda c: analysis.POWER_WATTS[cats[c]])
    lo = min(cats, key=lambda c: analysis.POWER_WATTS[cats[c]])
    return text + (" Here " + "; ".join(f"{joinand(cs)} {'was' if len(cs) == 1 else 'were'} {g}"
                                        for g, cs in groups.items()) +
                   f". At their limits {hi} would be {power_db(ctx, hi, lo):.1f} dB louder than {lo} from power "
                   f"alone; the signal comparisons give the measured difference and, beside it, the difference "
                   f"after allowing for power.")


def regional_list(ctx, band, station):
    """'+1.1 dB in Europe, +1.0 dB in Japan' for station vs the band reference."""
    parts = []
    for r in ctx.cols:
        vs, eff = ctx.effects(band, r)
        if station in eff and station != vs:
            parts.append(f"{db(eff[station][0])} in {REGION_NAMES[r]}")
    return parts


def pairs_by_region(T, a, b, band):
    """Median paired difference a minus b, by region: {region: (median, pairs, skimmers)}."""
    p = T["paired_snr_by_region"]
    out = {}
    for _, r in p[p.band == band].iterrows():
        if (r.a, r.b) == (a, b):
            out[r.region] = (float(r.median_db), int(r.pairs), int(r.skimmers))
        elif (r.a, r.b) == (b, a):
            out[r.region] = (-float(r.median_db), int(r.pairs), int(r.skimmers))
    return out


def pairs_overall(T, a, b, band):
    p = T["paired_snr_summary"]
    for _, r in p[p.band == band].iterrows():
        if (r.a, r.b) == (a, b):
            return float(r.median_db), int(r.pairs), int(r.skimmers)
        if (r.a, r.b) == (b, a):
            return -float(r.median_db), int(r.pairs), int(r.skimmers)
    return None


def eu_peak(T, call, band=None):
    h = T["hourly_reach"]
    h = h[h.call == call]
    if band:
        h = h[h.band == band]
    if h.empty or h.eu_skimmers.max() == 0:
        return None
    return h.loc[h.eu_skimmers.idxmax()]


# ------------------------------------------------------------------ sections
def header(ctx):
    m = ctx.meta
    last = ctx.end - pd.Timedelta(minutes=1)
    when = (f"{ctx.start.day}–{last.day} {last:%B %Y}" if ctx.start.month == last.month
            else f"{ctx.start:%-d %B} – {last:%-d %B %Y}")
    logs = [c for c in m["calls"] if ctx.haslog.get(c)]
    src = ("RBN data only (no logs)" if not logs else
           f"RBN data, with Cabrillo logs for {joinand(logs)}")
    total = int(len(ctx.T["spots_kept"]))
    return [
        ("kicker", f"{m['contest']}" + ("" if m["mode"].lower() in m["contest"].lower() else f" · {m['mode']}") +
                   f" · {when}"),
        ("title", f"RBN comparison: {joinand(m['calls'])}"),
        ("subtitle", f"What the Reverse Beacon Network shows about how the skimmers heard each station, "
                     f"with {ctx.ref} as the reference"),
        ("meta", f"Contest period {hz(ctx.start)} {ctx.start:%-d %B} to {hz(last)} {last:%-d %B %Y} · {src} · "
                 f"{n(total)} validated spots" + (f" at {ctx.region_phrase()}" if ctx.region_phrase() else "") +
                 f" · generated {dt.datetime.now(dt.UTC):%-d %B %Y}"),
    ]


def short_version(ctx):
    T = ctx.T
    k = T["spots_kept"]
    out = [("h2", "The short version")]
    logs = [c for c in ctx.meta["calls"] if ctx.haslog.get(c)]
    out.append(("p", f"{plural(len(ctx.meta['calls']), 'station')}, {ctx.hours:.0f} hours, and {n(len(k))} automatic signal "
                     f"reports from {n(k.skimmer.nunique())} " +
                     (f"{ctx.region_phrase()}" if ctx.region_phrase() else "skimmers worldwide") +
                     f". Stations are compared only where the "
                     f"same skimmer heard them on the same band at nearly the same time, so differences in skimmers, "
                     f"propagation and time of day cancel out. " +
                     (narrative.unspotted(ctx.meta, "" if ctx.all_regions else " by the skimmers chosen") + " "
                      if ctx.meta["not_heard"] else "") +
                     ("No logs were used, so this shows how loud each station was and when it was calling CQ, not how "
                      "many contacts it made." if not logs else
                      f"Logs were supplied for {joinand(logs)}; spots were checked against the QSOs.")))
    bullets = []
    # loudest per shared band (up to three bands)
    for band in ctx.shared_bands()[:3]:
        vs, eff = ctx.effects(band)
        if len(eff) < 2:
            continue
        order = sorted(eff, key=lambda s: -eff[s][0])
        top, second = order[0], order[1]
        margin = eff[top][0] - eff[second][0]
        se = max(eff[top][1], eff[second][1])
        if margin < max(0.5, 2 * se):
            lead = f"{band}: {top} and {second} were close."
        else:
            lead = f"{top} had the loudest {band} signal."
        detail = [compare(s, vs, eff[s][0], eff[s][1]) for s in order if s != vs]
        text = f"<b>{e(lead)}</b> At the same skimmers on {band}, " + "; ".join(e(x) for x in detail) + "."
        text += e(power_adjusted(ctx, [s for s in order if s != vs], vs, eff))
        if top != vs:
            reg = regional_list(ctx, band, top)
            if reg:
                text += f" By where the skimmer was, {e(top)} against {e(vs)}: " + e(", ".join(reg)) + "."
        bullets.append(text)
    # reach
    tot = T["station_totals"].dropna(subset=["spots"]).set_index("call")
    if len(tot) >= 2:
        top = tot.skimmers.idxmax()
        eu = tot.eu_skimmers.idxmax()
        text = (f"<b>{e(top)} was heard by the most skimmers</b> ({n(tot.loc[top, 'skimmers'])}, against " +
                e(", ".join(f"{c} {n(tot.loc[c, 'skimmers'])}" for c in tot.index if c != top)) + ").")
        pk = {c: eu_peak(T, c) for c in tot.index}
        pk = {c: v for c, v in pk.items() if v is not None}
        if pk and ctx.eu:
            best = max(pk, key=lambda c: pk[c].eu_skimmers)
            r = pk[best]
            text += (f" {e(eu)} reached the most European skimmers over the contest ({n(tot.loc[eu, 'eu_skimmers'])});"
                     f" the most in any one hour was {e(best)}'s {n(r.eu_skimmers)} on {r.band} in the "
                     f"{hz(r.hour)} hour on {day(r.hour)}.")
        bullets.append(text)
    # time on the air
    op = T["operating_pattern"].set_index("call")
    if len(op):
        most = op.active_h.idxmax()
        text = (f"<b>Time on the air.</b> Hours with at least one spot: " +
                e(", ".join(f"{c} {op.loc[c, 'active_h']:.1f}" for c in op.index)) + f" (of {ctx.hours:.0f}).")
        for c in op.index:
            if ctx.cat.get(c) == "soab" and op.loc[c, "pct_spots_other_band_within_2min"] >= 20:
                text += (f" {e(c)} alternated CQs between two bands much of the time "
                         f"({op.loc[c, 'pct_spots_other_band_within_2min']:.0f}% of its spots had a spot on another "
                         f"band within two minutes): the signature of 2BSIQ, the SO2R technique of running on two bands "
                         f"at once.")
        text += "".join(f" {e(x)}" for x in two_band_comparisons(ctx)[1])
        sil = T["silences"]
        if len(sil):
            s = sil.loc[sil.minutes.idxmax()]
            text += (f" The longest silence was {e(s.call)}'s {s.minutes / 60:.1f} hours from {hz(s.start)} "
                     f"{day(s.start)}.")
        bullets.append(text)
    import logreport
    lb = logreport.short_bullet(T)
    if lb:
        bullets.append(lb)
    # conditions
    c = conditions_sentences(ctx)
    if c:
        bullets.append(f"<b>Conditions.</b> {c[0]}")
    out.append(("bullets", bullets))
    return out


def stations_section(ctx):
    T = ctx.T
    st = T["stations"]
    rows = []
    for _, r in st.iterrows():
        pos = r.position or "not given"
        used = ("not used (no position)" if pd.isna(r.lat) else
                f"{r.lat:.1f}°, {r.lon:.1f}°" + (" (approximate)" if "approximate" in str(pos) else ""))
        rows.append([f"<b>{e(r.call)}</b>", e(pos.replace(", approximate center", "")), e(r.category), e(used)])
    out = [("h2", "1. The stations"),
           ("table", ["Call", "Location", "Category", "Position used for distances"], rows, [1, 2, 2, 2])]
    fromlog = [r.call for _, r in st.iterrows() if "(from the log)" in str(r.position)]
    approx = [r.call for _, r in st.iterrows() if "approximate" in str(r.position)]
    loc = ("Locations use the most precise information given: a grid square, then an ARRL/RAC section, then a state "
           "or province.")
    if fromlog:
        loc += f" The location for {joinand(fromlog)} came from {'its log' if len(fromlog) == 1 else 'their logs'}."
    if approx:
        loc += (f" {joinand(approx)} {'is' if len(approx) == 1 else 'are'} placed at the approximate center of a "
                f"section, state or province, which can be hundreds of km off; that affects only the distance "
                f"figures, not the same-skimmer comparisons.")
    det = [c for c in ctx.calls if "detected" in str(ctx.catlabel.get(c, ""))]
    text = "Categories are as entered. " + power_sentence(ctx)
    if det:
        text += (f" The band for {joinand(det)} was not given, so it was detected from where "
                 f"{'it was' if len(det) == 1 else 'they were'} heard (or from the log).")
    if ctx.meta["not_heard"]:
        text += " " + narrative.unspotted(ctx.meta, "" if ctx.all_regions else " by the skimmers chosen")
    out.append(("p", e(text)))
    out.append(("p", e(loc)))
    return out


def method_section(ctx):
    T = ctx.T
    out = [("h2", "2. How the RBN sees a contest station"),
           ("p", "Each RBN skimmer decodes CW (or RTTY) across its band and reports every station it hears calling "
                 "CQ, with a signal-to-noise ratio (SNR) in dB. A station is spotted only while it is calling CQ; "
                 "search-and-pounce contacts and listening are invisible. So spots measure transmitted signal and CQ "
                 "time, and nothing about receive performance or contact totals."),
           ("p", "SNR depends far more on the skimmer, its antenna, its noise and its distance than on the "
                 "transmitting station. Three tools remove that:"),
           ("bullets", [
               f"<b>Matched model.</b> For each band, every spot's SNR is modeled as a station effect plus a skimmer "
               f"effect plus a 2-hour time-block effect, fitted by least squares over skimmers that heard at least two "
               f"of the stations. The station effects, relative to the band's reference ({e(ctx.ref)} where it was on "
               f"the band), are the comparison. The same model is fitted separately for European, eastern and western "
               f"North American, Japanese and South American skimmers.",
               "<b>Direct pairs.</b> Each spot of one station is paired with the nearest spot of another station by the "
               "same skimmer, on the same band, within ±10 minutes; the median difference is reported.",
               "<b>Decode floor.</b> For each skimmer, its decode floor is the 2nd percentile of everything it "
               "reported on that band during the contest. A station often within 3 dB of the floor was frequently "
               "barely decodable, so its weaker moments went unreported and its average SNR is flattered."])]
    scr = T["spot_screening"]
    g = scr.groupby("call")[["raw", "kept", "dropped"]].sum()
    raw, drop = int(g.raw.sum()), int(g.dropped.sum())
    methods = scr.groupby("call").method.first()
    by_log = [c for c in g.index if methods.get(c) == "log"]
    text = ("A spot is kept only if it is on a contest band (and on the entered or detected band for single-band "
            "entries), and ")
    text += ("corroborated by a second skimmer that heard the same call on the same band within ±1 kHz and ±10 "
             "minutes. Isolated single-skimmer spots are where misreads of other calls concentrate.")
    if by_log:
        text += (f" For {joinand(by_log)}, whose logs were supplied, a spot is kept instead when the log has a QSO on "
                 f"that band within 10 minutes.")
    text += f" Of {n(raw)} raw spots, {n(drop)} ({100 * drop / max(raw, 1):.1f}%) were removed."
    var = T.get("variant_calls")
    if var is not None and len(var):
        vv = var.groupby("call").spots.sum()
        text += (f" Portable variants seen in the data ({', '.join(vv.index)}; {n(vv.sum())} spots in all) are "
                 f"probably misreads and were not merged in.")
    rows = [[f"<b>{e(c)}</b>", n(g.loc[c, "raw"]), n(g.loc[c, "kept"]), n(g.loc[c, "dropped"]),
             f"{100 * g.loc[c, 'dropped'] / max(g.loc[c, 'raw'], 1):.1f}%",
             "log" if methods.get(c) == "log" else "second skimmer"]
            for c in ctx.meta["calls"] if c in g.index]
    if not ctx.all_regions:
        ex = ctx.meta.get("region_excluded") or {}
        text += (f" This comparison uses {ctx.region_phrase()}, as chosen; screening still used every skimmer. "
                 f"{n(sum(ex.values()))} screened spots from other regions were set aside.")
    out += [("h3", "2.1 Screening the spots"), ("p", e(text)),
            ("table", ["Station", "Raw spots", "Kept", "Removed", "Share removed", "Check"], rows, None)]
    return out


def conditions_sentences(ctx):
    T = ctx.T
    out = []
    gm = T.get("geomagnetic")
    if gm is not None and len(gm):
        g = gm[(gm.start >= ctx.start) & (gm.start < ctx.end)]
        if len(g):
            pk = g.loc[g.kp.idxmax()]
            daily = g.groupby(g.start.dt.date).agg(ap=("daily_ap", "first"), kmin=("kp", "min"), kmax=("kp", "max"))
            s = (f"Planetary Kp reached {pk.kp:.1f} at {hz(pk.start)}–{hz(pk.start + pd.Timedelta(hours=3))} on "
                 f"{day(pk.start)}; daily Ap " +
                 " then ".join(f"{int(r.ap)}" for _, r in daily.iterrows()) + ".")
            if "f107_obs" in g and g.f107_obs.notna().any():
                s += (f" Solar flux was about {g.f107_obs.mean():.0f} and the sunspot number about "
                      f"{g.sunspot_number.mean():.0f}.")
            out.append(s)
    c = T.get("conditions_hourly")
    if c is not None and len(c) and "na_calls_heard_in_eu" in c:
        parts = []
        for b in ctx.meta["bands"]:
            d = c[c.band == b]
            if d.empty or d.na_calls_heard_in_eu.max() < 20:
                continue
            for dd, x in d.groupby(d.hour.dt.date):
                if x.na_calls_heard_in_eu.max() >= 20:
                    r = x.loc[x.na_calls_heard_in_eu.idxmax()]
                    parts.append(f"{b} {hz(r.hour)} {day(r.hour)[:3]} ({n(r.na_calls_heard_in_eu)})")
        if parts:
            out.append("From North America to Europe, the busiest hour for each band and day (distinct North "
                       "American calls heard calling CQ by European skimmers): " + "; ".join(parts) + ".")
    return out


def conditions_section(ctx, figs):
    out = [("h2", "3. Radio conditions")]
    if "conditions" in figs:
        out.append(("fig", "conditions", "Top: planetary Kp. Bottom: how many different North American stations "
                                         "calling CQ were heard by European skimmers each hour, by band, across the "
                                         "whole contest (not just these stations). Band colors are not the "
                                         "station colors."))
    for s in conditions_sentences(ctx):
        out.append(("p", e(s)))
    if len(out) == 1:
        out.append(("p", "No conditions data were available for this contest."))
    return out


def periods(seg, join_min=45, keep_min=60):
    """Runs of activity: segments merged across gaps under join_min minutes, kept when at least keep_min long."""
    out = []
    for r in seg.sort_values("start").itertuples():
        if out and (r.start - out[-1][1]).total_seconds() < join_min * 60:
            out[-1][1] = max(out[-1][1], r.end)
        else:
            out.append([r.start, r.end])
    return [(a, b) for a, b in out if (b - a).total_seconds() >= keep_min * 60]


def station_paragraph(ctx, c):
    T = ctx.T
    op = T["operating_pattern"].set_index("call")
    if c not in op.index:
        return None, None
    o = op.loc[c]
    act = T["active_minutes_by_band"].set_index("call").loc[c]
    bands = [b for b in ctx.meta["bands"] if b in act.index and act[b] > 0]
    sil = T["silences"]
    sil = sil[sil.call == c]
    seg = T["band_segments"]
    seg = seg[seg.call == c]
    freqs = T["run_frequencies"]
    freqs = freqs[freqs.call == c].sort_values("spots", ascending=False)
    typ = ctx.cat.get(c)
    two = o.pct_spotted_minutes_on_2plus_bands
    if typ == "sosb" or len(bands) == 1:
        b = bands[0] if bands else ""
        title = f"{c}: {b} only"
    elif typ == "soab" and o.pct_spots_other_band_within_2min >= 20:
        title = f"{c}: two radios, two bands"
    elif typ == "ms" and two < 10:
        title = f"{c}: one run signal, all weekend" if o.active_h >= 0.75 * ctx.hours else f"{c}: one run signal"
    else:
        title = f"{c}: {o.active_h:.0f} hours on {plural(len(bands), 'band')}"
    s = [f"{c} was spotted in {o.active_h:.1f} of {ctx.hours:.0f} hours"]
    if len(seg) and (typ == "sosb" or len(bands) == 1):
        per = periods(seg)
        if per:
            s[-1] += (f", all on {bands[0] if bands else 'one band'}. Its main operating periods were " +
                      joinand([f"{day(a)[:3]} {hz(a)}–{'' if a.date() == b.date() else day(b)[:3] + ' '}{hz(b)}"
                               for a, b in per]))
    if len(bands) > 1:
        top = sorted(bands, key=lambda b: -act[b])
        s[-1] += (", most on " + joinand([f"{b} ({act[b] / 60:.1f} h)" for b in top[:3]]))
    s[-1] += "."
    if typ == "soab" and o.pct_spots_other_band_within_2min >= 20:
        s.append(f"{o.pct_spots_other_band_within_2min:.0f}% of its spots had a spot on another band within two "
                 f"minutes and {two:.0f}% of its spotted minutes had spots on two bands: CQs alternating between two "
                 f"bands, the signature of 2BSIQ (SO2R running on two bands at once).")
    hrs = two_band_hours(ctx, c)
    on = sum(len(v) for v in hrs.values())
    if typ in TWO_BAND_CAUSES and on and len(bands) > 1:
        some = f", and partly in {len(hrs['some'])} more" if hrs["some"] else ""
        if typ == "soab":
            s.append(f"Hour by hour, it ran two bands at once (2BSIQ) in {len(hrs['two'])} of the {on} hours it was "
                     f"on the air{some}.")
        else:
            s.append(f"As a multi-transmitter entry it would be expected to run two or more bands at once; it did in "
                     f"{len(hrs['two'])} of the {on} hours it was on the air{some}.")
        if len(hrs["one"]) >= 2:
            why = ("2BSIQ is now the norm for competitive single ops, so one-band hours usually mean only one band "
                   "was open enough to run, a station limit or a tired operator" if typ == "soab" else
                   "for a multi-op that usually means propagation supported only one band, the station couldn't run "
                   "two open bands at once, or staffing was thin")
            s.append(f"It was spotted on one band only in {plural(len(hrs['one']), 'hour')} "
                     f"({hour_ranges(hrs['one'])}); {why}. The RBN alone can't tell which; a nearby station of the "
                     f"same kind can.")
    if typ == "ms":
        s.append(f"Only {two:.1f}% of its spotted minutes show two bands, so the run signal almost always sat on one "
                 f"band at a time." if two < 10 else
                 f"{two:.1f}% of its spotted minutes show spots on two bands.")
        m2 = T.get("multi_single_two_band_minutes")
        if m2 is not None and len(m2[m2.call == c]):
            k = m2[m2.call == c].m.nunique()
            s.append(f"In {plural(k, 'minute')} it was spotted by two or more skimmers on each of two bands; most "
                     f"fall at band changes. The RBN cannot say which transmitter produced these; the log would "
                     f"settle it. They are listed in the workbook (multi_single_two_band_minutes).")
    if len(sil):
        lng = sil.loc[sil.minutes.idxmax()]
        s.append(f"Gaps of more than 30 minutes with no spot on any band total {sil.minutes.sum() / 60:.1f} hours, "
                 f"the longest {lng.minutes / 60:.1f} hours from {hz(lng.start)} {day(lng.start)}"
                 f"{' (off time or search-and-pounce; the RBN cannot tell which)' if lng.minutes < 600 else ''}.")
    else:
        s.append("It had no gap of more than 30 minutes.")
    if len(freqs):
        top = ", ".join(f"{f.f:.0f}" for f in freqs.head(2).itertuples())
        s.append(f"It used {int(o.distinct_run_freqs)} different (1 kHz) run frequencies; the busiest were {top} kHz. "
                 f"Median speed {o.median_wpm:.0f} wpm.")
    return title, " ".join(s)


def cq_section(ctx, figs):
    T = ctx.T
    out = [("h2", "4. When and where each station called CQ")]
    if "timeline" in figs:
        out.append(("fig", "timeline", "Each station's runs of spots by band and time (gaps under 15 minutes "
                                       "joined). Gaps are times with no CQ heard: off time, or search-and-pounce."))
    if "cq_hours" in figs:
        out.append(("fig", "cq_hours", "Hours containing at least one spot, by band (5-minute bins). A station "
                                       "alternating CQs on two bands counts on both."))
    op = T["operating_pattern"].set_index("call")
    tot = T["station_totals"].set_index("call")
    rows = []
    for c in ctx.meta["calls"]:
        if c not in op.index:
            continue
        o = op.loc[c]
        rows.append([f"<b>{e(c)}</b>", n(o.spots), n(tot.loc[c, "skimmers"]), n(tot.loc[c, "eu_skimmers"]),
                     f"{o.active_h:.1f}", f"{o.silent_h:.1f}", f"{o.pct_spots_other_band_within_2min:.0f}%",
                     n(o.band_changes), f"{o.median_wpm:.0f}"])
    if rows:
        out.append(("table", ["Station", "Spots", "Skimmers", "EU skimmers", "Hours with spots", "Hours silent",
                              "Other band ≤2 min", "Band changes", "WPM"], rows, None))
        out.append(("note", "“Hours silent” counts gaps of more than 30 minutes with no spot on any band. “Other band "
                            "≤2 min” is the share of spots with a spot on a different band within two minutes, a "
                            "2BSIQ measure (CQs alternating between two bands). Band changes count minute-to-minute changes of the busiest band."))
    for i, c in enumerate([c for c in ctx.meta["calls"] if c in op.index], 1):
        title, text = station_paragraph(ctx, c)
        if title:
            out += [("h3", f"4.{i} {title}"), ("p", e(text))]
    k = len([c for c in ctx.meta["calls"] if c in op.index]) + 1
    paras, _ = two_band_comparisons(ctx)
    if paras:
        out.append(("h3", f"4.{k} Two-band running, compared"))
        out += [("p", e(x)) for x in paras]
        k += 1
    out += log_section(ctx, k, figs)
    return out


# Reading a log against the RBN, per band with at least LOG_MIN_MINUTES of QSOs: spotted minutes at least
# LOG_RUN_SHARE of the log's minutes look like running; at most LOG_SP_SHARE, like search and pounce.
LOG_MIN_MINUTES, LOG_RUN_SHARE, LOG_SP_SHARE = 30, 0.8, 0.4


def log_reading(c, g, tt=None):
    """One sentence on a station's log against its spots, band by band. tt: the station's log_vs_rbn_time row (time
    on any band); without it the band totals are used, which double-count minutes with QSOs on two bands."""
    run, sp, mixed = [], [], []
    for r in g.itertuples():
        if r.log_active_min < LOG_MIN_MINUTES:
            continue
        x = r.rbn_spotted_min / r.log_active_min
        (run if x >= LOG_RUN_SHARE else sp if x <= LOG_SP_SHARE else mixed).append(r.band)
    if tt is not None:
        text = (f"{c} logged {n(g.qsos.sum())} QSOs in {tt.log_any_min / 60:.1f} hours with QSOs on at least one "
                f"band (5-minute slots) and was spotted calling CQ in {tt.rbn_any_min / 60:.1f} hours.")
        if tt.log_two_band_min >= 60:
            text += (f" In {tt.log_two_band_min / 60:.1f} of those hours it made QSOs on two bands in the same 5 "
                     f"minutes (two radios), so the band rows in the table add up to more "
                     f"({tt.log_band_sum_min / 60:.1f} hours).")
    else:
        lm, rm = int(g.log_active_min.sum()), int(g.rbn_spotted_min.sum())
        text = (f"{c} logged {n(g.qsos.sum())} QSOs in {lm / 60:.1f} hours with QSOs (5-minute slots) and was "
                f"spotted calling CQ in {rm / 60:.1f} hours.")
    if run:
        text += (f" On {joinand(run)} the spotted time is close to the logged time, so the QSOs there were mostly "
                 f"made running.")
    if sp:
        text += (f" On {joinand(sp)} most of the logged time has no spots: most likely search and pounce, or CQs the "
                 f"skimmers didn't decode.")
    if mixed:
        text += f" On {joinand(mixed)} it looks like a mix of running and search and pounce."
    return text


def cty_label(T):
    import logstats
    ls = T.get("log_summary")
    if ls is not None and "cty_release" in ls and len(ls):
        return ls.cty_release.iloc[0]
    return logstats.CTY_RELEASE


def cty_gap(T):
    """', the release in force for the contest' or, when that wasn't on file, which one it was."""
    ls = T.get("log_summary")
    w = ls.cty_wanted.iloc[0] if ls is not None and "cty_wanted" in ls and len(ls) else ""
    if not w:
        if ls is not None and "cty_stale" in ls and len(ls) and bool(ls.cty_stale.iloc[0]):
            return (", the latest release on file before the contest (a later one may have been in force; it can "
                    "be uploaded on the site)")
        return ", the release in force for the contest"
    return f", the nearest on file (the release in force, {w}, can be uploaded on the site)"


def score_table_blocks(T):
    import logreport
    import logstats
    t = logreport.score_table(T)
    if not t:
        return []
    note = ("For context, scores and multipliers are computed from the logs with the " + cty_label(T) + cty_gap(T)
            + ", to show how each station got there. They can differ from the sponsor's published results, which "
            "are final.")
    return [("table", t[0], t[1], None), ("note", note)]


def log_section(ctx, k, figs=None):
    figs = figs or {}
    T = ctx.T
    lv = T.get("log_vs_rbn")
    if lv is not None and len(lv):
        lv = lv[(lv.qsos > 0) | (lv.rbn_spotted_min > 0)]
    if (lv is None or not len(lv)) and not ctx.meta.get("voice_only"):
        return []
    out = [("h3", f"4.{k} What the logs show"),
           ("p", "A log shows every QSO: when, on which band, with whom, and (from the frequency) whether it was made "
                 "running on a held frequency or by search and pounce. The RBN shows only when the station was heard "
                 "calling CQ, and how loud it was. Together they show how each station used its time, and what that "
                 "time was worth.")]
    out += log_core(ctx, figs)
    if lv is not None and len(lv):
        out += log_vs_rbn_blocks(ctx, lv)
    voice = ctx.meta.get("voice_only") or []
    if voice:
        k = ctx.meta.get("log_voice_qsos") or {}   # QSOs in the contest period, as in the table above
        out.append(("p", e(" ".join(
            f"{c}'s log is all phone" + (f" ({n(k[c])} QSOs)" if c in k else "") + ", which the RBN doesn't spot, "
            f"so there are no spots to set against it." for c in voice))))
    return out


def log_core(ctx, figs):
    """What the logs show, from the logs alone: score, race, gap, signal against QSOs (with RBN data), running and
    search and pounce, bands running at once. Used by section 4 and by the logs-only report."""
    import logreport
    import logstats
    T = ctx.T
    out = []
    st = score_table_blocks(T)
    if st:
        out += st
    ro = logreport.ref_others(T)
    vt = logreport.versus_table(T)
    if vt:
        out.append(("p", f"Each log against the reference, {e(ro[0])}:"))
        out.append(("table", vt[0], vt[1], [0.8, 1.1, 1.3, 1.1, 1.3, 1.2, 2.2]))
        out.append(("note", "What made the lead: the score is QSO points times multipliers, so the leader's ratio of "
                            "scores is its ratio of QSO points times its ratio of multipliers. The percentages split "
                            "the lead between the two (on a log scale)."))
    v = logreport.verdict(T)
    if v:
        out.append(("p", e(" ".join(v))))
    if "score_race" in figs:
        many = ro and len(ro[1]) > 1
        out.append(("fig", "score_race", "The score race, from the logs. Top: each station's score through the "
                                         "weekend; bars below zero are off times (an hour or more with no QSO). "
                                         + (f"Below: {ro[0]}'s lead over each other station in score, multipliers "
                                            f"and QSO points (above zero: {ro[0]} ahead)." if many else
                                            "Below: the first station's lead in score, multipliers and QSO points; "
                                            "the color shows who was ahead.")))
    rt = logreport.race_text(T)
    if rt:
        out.append(("p", e(" ".join(rt))))
    if "score_gap" in figs:
        out.append(("fig", "score_gap", "Where the difference came from, band by band: extra multipliers by type, "
                                        "and extra QSO points by the continent worked." if not (ro and len(ro[1]) > 1)
                     else f"Where the differences came from, band by band: {ro[0]}'s lead in multipliers and in "
                          f"QSO points over each other station."))
    gt = logreport.gap_text(T, ctx.meta["bands"])
    if gt:
        out.append(("p", e(" ".join(gt))))
    rows, notes = logreport.signal_rows(T, ctx)
    if rows and len(rows) >= 2:
        a = ro[0]
        out.append(("p", "Signal and QSOs, band by band. Section 5 measures who was louder; the logs show whether "
                         "that turned into QSOs. Europe is where most of the 3-point QSOs are for North American "
                         "stations:" if ctx.meta["contest_id"].startswith("cqww") else
                         "Signal and QSOs, band by band. Section 5 measures who was louder; the logs show whether "
                         "that turned into QSOs:"))
        out.append(("table", ["Band", "Station", f"vs {a} in Europe (dB)", "European QSOs", "Hours running"], rows,
                     [0.6, 0.9, 1.3, 1.1, 1.1]))
        out.append(("note", f"dB from the matched model at European skimmers (positive: louder than {a}). "
                            "Hours running count 10-minute slots with a QSO made on a held frequency; with two "
                            "radios, hours on two bands both count."))
        for text in logreport.group_notes(notes):
            out.append(("p", e(text)))
    if "log_activity" in figs:
        out.append(("fig", "log_activity", "Each station's weekend from its log: QSOs per 10 minutes on each band. "
                                           "Upper half of each row: running (station color); lower half: search and "
                                           "pounce (gray); darker is more QSOs. Black dots are new multipliers, "
                                           "larger for more."))
    rtab = logreport.run_table(T)
    if rtab:
        out.append(("table", rtab[0], rtab[1], None))
        out.append(("note", f"A QSO counts as running when the log's frequency is within {logstats.RUN_KHZ} kHz of the "
                            f"QSO before or after it on that band (within {logstats.RUN_GAP_MIN} minutes): a held "
                            f"frequency. Hours off are gaps of {logstats.OFF_MIN} minutes or more with no QSO (the "
                            "length CQ WW uses for an off time in its Classic overlay; single operators have no time "
                            "limit), including before the first QSO and after the last. Mults count "
                            "each new multiplier once, where it was first worked."))
    sp = logreport.sp_text(T)
    if sp:
        out.append(("p", e(" ".join(sp))))
    mt = logreport.multi_table(T)
    if mt and any(logreport.multi_hours(T, c, 2) >= 1 for c in logreport.summaries(T).index):
        out.append(("p", "<b>Bands running at once.</b> With two radios a single operator can run two bands, "
                         "alternating CQs and listening on one band while transmitting on the other (2BSIQ). The log "
                         "shows it as two held run frequencies at the same time:"))
        out.append(("table", mt[0], mt[1], None))
        out.append(("note", f"A run frequency is held from one run QSO on it to the next when they are no more than "
                            f"{logstats.HELD_GAP_MIN} minutes apart (at least {logstats.HELD_MIN_QSOS} QSOs). "
                            "Minutes are counted once, by how many frequencies were held; QSOs per hour are the "
                            "QSOs logged in those minutes."))
        for t in logreport.multi_text(T, ctx.meta.get("contest_id", "")):
            out.append(("p", e(t)))
    return out


def log_vs_rbn_blocks(ctx, lv):
    T = ctx.T
    out = []
    order = {c: i for i, c in enumerate(ctx.meta["calls"])}
    bo = band_rank(ctx.meta["bands"])
    lv = lv.assign(_c=lv.call.map(order), _b=lv.band.astype(str).map(bo)).sort_values(["_c", "_b"])
    q = T.get("log_qsos")
    runmin = {}
    if q is not None and q.run.notna().all():
        rq = q[(~q.dupe) & q.run.astype(bool)]
        runmin = rq.assign(b5=rq.time.dt.floor("5min")).groupby(["station", "band"]).b5.nunique().mul(5).to_dict()
    rows = [[f"<b>{e(r.call)}</b>", r.band, n(r.qsos), n(r.log_active_min)] +
            ([n(runmin.get((r.call, r.band), 0))] if runmin else []) +
            [n(r.rbn_spotted_min), f"{100 * r.rbn_spotted_min / r.log_active_min:.0f}%" if r.log_active_min else "–"]
            for r in lv.itertuples()]
    vq = {c: v for c, v in (ctx.meta.get("log_voice_qsos") or {}).items() if c in set(lv.call)}
    out += [("p", "The log against the RBN. Minutes the station was spotted calling CQ, against minutes with QSOs and "
                  "(from the log's frequencies) minutes with QSOs made running" +
             (". Only CW and RTTY QSOs are counted here, since the RBN doesn't spot phone (phone QSOs left out: " +
              ", ".join(f"{e(c)} {n(v)}" for c, v in vq.items()) + "):" if vq else ":")),
            ("table", ["Station", "Band", "QSOs", "Minutes with QSOs (log)"] +
             (["Minutes running (log)"] if runmin else []) + ["Minutes spotted (RBN)", "Spotted as share of log"],
             rows, [1, 0.7, 0.7, 1.2] + ([1.2] if runmin else []) + [1.2, 1.1])]
    out.append(("note", "Minutes are 5-minute slots with at least one QSO (log) or one spot (RBN) on that band. A "
                        "station with a log has its spots checked against it: a spot is kept only within 10 minutes "
                        "of a logged QSO on that band, so long stretches of unanswered CQs aren't counted. Spotted "
                        "time can still exceed logged time when CQs between QSOs fill slots with no QSO in them. "
                        "A station with two radios can have QSOs on two bands in the same slot, so the bands can add "
                        "up to more than the contest's length; the totals below count each slot once."))
    tt = T.get("log_vs_rbn_time")
    tt = tt.set_index("call") if tt is not None and len(tt) else None
    for c, g in lv.groupby("call", sort=False):
        out.append(("p", e(log_reading(c, g, tt.loc[c] if tt is not None and c in tt.index else None))))
    return out


def signal_section(ctx, figs):
    T = ctx.T
    out = [("h2", "5. Signal strength, matched skimmer by skimmer")]
    if ctx.fe_all.empty:
        out.append(("p", "No band had enough skimmers that heard two of the stations to fit the matched model."))
        return out
    if "fixed_effects" in figs:
        out.append(("fig", "fixed_effects", "Each station's signal relative to the band's reference, from the "
                                            "matched model (same skimmer, same 2-hour block), all receivers pooled. "
                                            "Bars are 95% intervals."))
    if "fixed_effects_regions" in figs:
        out.append(("p", "Pooled results mix directions, and for stations far apart they mix very different paths. "
                         "Splitting by where the skimmer is gives the clearer picture:"))
        out.append(("fig", "fixed_effects_regions", "By receive region. EU = Europe; NA-E and NA-W = North American "
                                                    "skimmers east and west of 100°W; JA = Japan; SA = South America. "
                                                    "A region is shown where both stations had at least 30 spots."))
    rows = []
    for band in charts.top_down(ctx.meta["bands"]):
        d = ctx.fe[ctx.fe.band == band]
        for s in dict.fromkeys(d[d.rx_region == "all"].station):
            row = [band, f"<b>{e(s)}</b> vs {e(d.vs.iloc[0])}"]
            for r in ["all"] + ctx.cols:
                x = d[(d.station == s) & (d.rx_region == r)]
                row.append(db(x.db.iloc[0], x.se_db.iloc[0]).replace(" dB", "") if len(x) else "–")
            rows.append(row)
    out.append(("table", ["Band", "Station", "All"] + ctx.cols, rows, [0.7, 1.5] + [1] * (1 + len(ctx.cols))))
    out.append(("note", "dB relative to the band's reference, with 95% intervals. A dash means too few spots (fewer "
                        "than 30 for either station) at skimmers in that region."))
    if "map_louder" in figs:
        out.append(("p", "On a map the regional split is easier to see, skimmer by skimmer. The map is centered on "
                         f"{map_center(ctx)}, so a straight line from the center is the great-circle path (the beam "
                         "heading) and the rings are true distances."))
        how = ("the paired spots (same skimmer, within 10 minutes). Each dot is a skimmer colored toward the station "
               "that was louder there, the median over its pairs; gray is about even.")
        out.append(("fig", "map_louder", f"{charts.headline_band(T, ctx.meta)}: who was louder at each skimmer, from "
                                         f"{how}", f"Who was louder at each skimmer, from {how}"))
    sec = 1
    hb = charts.headline_band(T, ctx.meta)
    for band in ctx.shared_bands():
        vs, eff = ctx.effects(band)
        if len(eff) < 2:
            continue
        others = [s for s in eff if s != vs]
        title = (f"{band}: {plural(len(eff), 'station')} on one band" if len(eff) > 2 else
                 f"{band}: {joinand(sorted(eff, key=lambda s: ctx.meta['calls'].index(s)))}")
        s = [f"Pooled over all skimmers, " + "; ".join(compare(x, vs, *eff[x]) for x in others) + "." +
             power_adjusted(ctx, others, vs, eff)]
        for x in others:
            reg = regional_list(ctx, band, x)
            if len(reg) >= 2:
                s.append(f"{x} against {vs} by region: " + ", ".join(reg) + ".")
        order = sorted(eff, key=lambda x: -eff[x][0])
        lead = order[0]
        dp = []
        for x in order[1:]:
            p = pairs_overall(T, lead, x, band)
            if p:
                dp.append(f"{lead} minus {x} {db(p[0])} ({n(p[1])} pairs at {n(p[2])} skimmers)")
        if dp:
            s.append("Direct pairs (same skimmer within 10 minutes), median: " + "; ".join(dp) + ".")
        dx = [r for r in DX_REGIONS if any(r in pairs_by_region(T, lead, x, band) for x in order[1:])]
        if dx and len(eff) > 1:
            s.append("Close-in North American skimmers are often inside the skip zone, so the DX regions (" +
                     ", ".join(REGION_NAMES[r] for r in dx) + ") are the fairer test of the antennas.")
        out += [("h3", f"5.{sec} {title}"), ("p", e(" ".join(s)))]
        sec += 1
        if band == hb:
            if "margin" in figs:
                out.append(("fig", "margin", f"{band}: {lead} minus each other station at the same skimmer within 10 "
                                             f"minutes, median per hour (hours with at least 8 pairs). Positive means "
                                             f"{lead} was louder."))
            regs = {x: pairs_by_region(T, lead, x, band) for x in order[1:]}
            allr = [r for r in ["EU", "NA-E", "NA-W", "JA", "AS", "SA", "OC", "AF"]
                    if any(r in v for v in regs.values())]
            if allr:
                trows = []
                for r in allr:
                    row = [f"<b>{r}</b>"]
                    for x in order[1:]:
                        v = regs[x].get(r)
                        row.append(f"{db(v[0])} ({n(v[1])})" if v else "–")
                    trows.append(row)
                out.append(("table", ["Skimmer region"] + [f"{lead} − {x} (pairs)" for x in order[1:]], trows, None))
                out.append(("note", f"{band}: median paired difference by where the skimmer is, with the number of "
                                    f"pairs."))
    fl = T["pct_spots_within_3db_of_floor"]
    if len(fl):
        bands = [b for b in ctx.meta["bands"] if b in fl.columns and fl[b].notna().any()]
        rows = []
        for _, r in fl.iterrows():
            rows.append([f"<b>{e(r.call)}</b>"] + ["–" if pd.isna(r[b]) else f"{r[b]:.0f}%" for b in bands])
        long = fl.melt(id_vars="call", value_vars=bands, var_name="variable").dropna()
        out += [("h3", f"5.{sec} How often each station was near the decode floor"),
                ("table", ["Station"] + bands, rows, None)]
        text = "Share of spots within 3 dB of the skimmer's decode floor."
        if len(long) >= 2:
            lo, hi = long.loc[long.value.idxmin()], long.loc[long.value.idxmax()]
            text += (f" {lo.call}'s {lo.value:.0f}% on {lo.variable} is the lowest; {hi.call}'s {hi.value:.0f}% on "
                     f"{hi.variable} the highest, so much of that signal was marginal.")
        out.append(("p", e(text)))
    return out


def reach_section(ctx, figs):
    T = ctx.T
    out = [("h2", "6. Reach: who heard whom")]
    if "reach" in figs:
        out.append(("fig", "reach", "Distinct skimmers per hour, all bands. Dips are band changes, "
                                    "search-and-pounce, or off time."))
    if "map_reach" in figs:
        how = (f"Map centered on {map_center(ctx)}; the rings are the distance zones (1,000, 3,000, 6,000 and "
               f"9,000 km) used in the distance chart.")
        out.append(("fig", "map_reach", f"Where the skimmers that heard each station are, all bands, with dot size "
                                        f"showing the median SNR. {how}",
                    f"Where the skimmers that heard each station are, with dot size showing the median SNR. {how}"))
    hb = charts.headline_band(T, ctx.meta)
    if hb and "eu_opening" in figs:
        out.append(("fig", "eu_opening", f"{hb} to Europe. Top: distinct European skimmers per hour. Bottom: as a "
                                         f"share of all European skimmers reporting on {hb} that hour."))
        parts = []
        for c in ctx.calls:
            r = eu_peak(T, c, hb)
            if r is not None:
                parts.append(f"{c} {n(r.eu_skimmers)} in the {hz(r.hour)} hour on {day(r.hour)}")
        if parts:
            out.append(("p", e(f"Most European skimmers in one hour on {hb}: " + "; ".join(parts) + ". Reach counts "
                               "skimmers, so it depends on CQ time and the band chosen as much as on signal.")))
    if "distance" in figs:
        out.append(("fig", "distance", "Distinct skimmers over the whole contest by distance from the station. "
                                       "Distances from approximate (state or section) positions are good to a few "
                                       "hundred km."))
    sk = T["skimmers_by_region"]
    if len(sk):
        cols = [c for c in ["EU", "NA-E", "NA-W", "JA", "AS", "SA", "OC", "AF"] if c in sk.columns and c in ctx.regions]
        order = {c: i for i, c in enumerate(ctx.meta["calls"])}
        bo = band_rank(ctx.meta["bands"])
        sk = sk.assign(_b=sk.band.astype(str).map(bo), _c=sk.call.map(order)).sort_values(["_b", "_c"])
        sh = T.get("skimmer_share")
        allsh = {} if sh is None or not len(sh) else \
            sh[sh.continent == "All"].set_index(["call", "band"]).share_pct.to_dict()
        rows = [[f"<b>{e(r.call)}</b>", r.band] + [n(r[c]) for c in cols] +
                ([pct(allsh.get((r.call, r.band)))] if allsh else []) for _, r in sk.iterrows()]
        out.append(("table", ["Station", "Band"] + [{"AS": "Asia"}.get(c, c) for c in cols] +
                    (["Share of active"] if allsh else []), rows, None))
        out.append(("note", "Distinct skimmers over the whole contest, by region. Raw counts can't be compared "
                            "across bands, which have very different numbers of skimmers." +
                            (" “Share of active” can: the share of the skimmers active on that band that heard the "
                             "station, in the hours it was there (see below)." if allsh else "")))
    out += share_table(ctx)
    return out


def map_center(ctx):
    c = maps.center(ctx.T, ctx.meta)[2]
    return c if c else "the middle of the skimmers (no station position entered)"


def pct(x):
    return "–" if x is None or pd.isna(x) else f"{x:.0f}%"


def share_table(ctx):
    """Share of active skimmers by band and continent: comparable across bands, unlike raw skimmer counts."""
    import analysis
    sh = ctx.T.get("skimmer_share")
    if sh is None or not len(sh):
        return []
    conts = [k for k in analysis.CONTINENT_REGIONS if k in set(sh.continent)] + ["All"]
    v = sh.set_index(["call", "band", "continent"]).share_pct.to_dict()
    hrs = sh[sh.continent == "All"].set_index(["call", "band"]).hours.to_dict()
    order = {c: i for i, c in enumerate(ctx.meta["calls"])}
    bo = band_rank(ctx.meta["bands"])
    keys = sorted(hrs, key=lambda k: (bo.get(k[1], 99), order.get(k[0], 99)))
    rows = [[f"<b>{e(c)}</b>", b, n(hrs[(c, b)])] + [pct(v.get((c, b, k))) for k in conts] for c, b in keys]
    names = {"EU": "Europe", "NA": "N. America", "AS": "Asia", "SA": "S. America", "OC": "Oceania", "AF": "Africa"}
    out = [("h3", "Share of active skimmers"),
           ("p", e("Some bands have far more skimmers than others, so a count like “180 skimmers on 20 m, 90 on "
                   "80 m” mixes the station's signal with how many skimmers were listening. Dividing by the skimmers "
                   "active on the band in the same hours removes that: the table shows the share of them that heard "
                   "each station, which can be compared across bands and continents.")),
           ("table", ["Station", "Band", "Hours"] + [names[k] if k in names else k for k in conts], rows, None),
           ("note", f"Skimmers that heard the station ÷ skimmers active (spotting anyone calling CQ) on the same "
                    f"band and continent, summed over the hours the station was heard there by at least "
                    f"{analysis.SHARE_MIN_SKIMMERS} skimmers. “All” is over the continents shown, so it is weighted "
                    f"toward continents with many skimmers. The RBN counts active skimmers by continent, so a "
                    f"continent appears only when all its regions were chosen.")]
    return out


def takeaways(ctx):
    T = ctx.T
    out = [("h2", "7. What each station can take away")]
    tot = T["station_totals"].set_index("call")
    op = T["operating_pattern"].set_index("call")
    for c in ctx.calls:
        bl = []
        for band in ctx.shared_bands():
            vs, eff = ctx.effects(band)
            if c not in eff or len(eff) < 2:
                continue
            order = sorted(eff, key=lambda s: -eff[s][0])
            if order[0] == c:
                gap = eff[c][0] - eff[order[1]][0]
                bl.append(f"On {band} it was the loudest of {plural(len(eff), 'station')} at the same skimmers, "
                          f"{gap:.1f} dB ahead of {order[1]}." if gap >= 0.5 else
                          f"On {band} it was level with {order[1]} at the top ({gap:+.1f} dB).")
            else:
                gap = eff[order[0]][0] - eff[c][0]
                bl.append(f"On {band} it trailed {order[0]} by {gap:.1f} dB at the same skimmers"
                          f" (rank {order.index(c) + 1} of {len(eff)}).")
            if c != vs:
                reg = {}
                for r in ctx.cols:
                    _, er = ctx.effects(band, r)
                    if c in er:
                        reg[r] = er[c][0]
                if len(reg) >= 2 and max(reg.values()) - min(reg.values()) >= 3:
                    hi, lo = max(reg, key=reg.get), min(reg, key=reg.get)
                    bl.append(f"Against {vs} on {band}, the strongest direction was {REGION_NAMES[hi]} "
                              f"({db(reg[hi])}) and the weakest {REGION_NAMES[lo]} ({db(reg[lo])}): look at "
                              f"heading and take-off angle there first.")
            if len(bl) >= 3:
                break
        th = tot.dropna(subset=["spots"])
        if c in th.index and len(th) > 1 and ctx.eu:
            rk = int(th.eu_skimmers.rank(ascending=False, method="min")[c])
            bl.append(f"Heard by {n(tot.loc[c, 'skimmers'])} skimmers, {n(tot.loc[c, 'eu_skimmers'])} in Europe "
                      f"(rank {rk} of {len(th)} for Europe).")
        elif c in tot.index:
            bl.append(f"Heard by {n(tot.loc[c, 'skimmers'])} skimmers in the regions chosen.")
        if c in op.index:
            bl.append(f"Spotted in {op.loc[c, 'active_h']:.1f} hours; {op.loc[c, 'silent_h']:.1f} hours had no spot "
                      f"for over 30 minutes at a time.")
        import logreport
        bl += logreport.takeaways(T, ctx, c)
        out += [("h4", c), ("bullets", [e(b) for b in bl])]
    return out


def caveats(ctx):
    items = narrative.caveats(ctx.T, ctx.meta) + [
        "Selection: matched results reflect the skimmers that heard both stations. A station that a region's "
        "skimmers mostly did not hear is compared only on the few spots that did get through, so reach and SNR must "
        "be read together.",
        "Geometry: close-in skimmers, especially inside the skip zone, measure geometry more than antennas. The DX "
        "regions (Europe, Japan, South America from North America) are the cleanest test.",
        "Spots are not QSOs: RBN spot rates are not QSO rates. A station with a big pileup may CQ less often and draw "
        "fewer spots per hour.",
    ]
    return [("h2", "8. Caveats and confidence"), ("bullets", [e(x) for x in items])]


def appendices(ctx):
    import analysis
    T = ctx.T
    sb = T["station_band_summary"]
    order = {c: i for i, c in enumerate(ctx.meta["calls"])}
    bo = band_rank(ctx.meta["bands"])
    sb = sb.assign(_c=sb.call.map(order), _b=sb.band.astype(str).map(bo)).sort_values(["_c", "_b"])
    rows = [[e(r.call), r.band, n(r.spots), n(r.skimmers), n(r.eu_skimmers), n(r.ja_as_skimmers),
             f"{r.median_snr:.0f}", n(r.max_km) if pd.notna(r.max_km) else "–",
             f"{r.median_wpm:.0f}" if pd.notna(r.median_wpm) else "–"] for _, r in sb.iterrows()]
    k = T["spots_kept"]
    days = sorted({d.strftime("%-d %B %Y") for d in pd.date_range(ctx.start, ctx.end - pd.Timedelta(seconds=1),
                                                                    freq="D")})
    grid_share = 100 * k.grid.notna().mean() if len(k) else 0
    method = [
        f"<b>Data.</b> RBN raw daily files for {e(joinand(days))} (reversebeacon.net): {e(ctx.meta['mode'])} spots "
        f"of {e(joinand(ctx.meta['calls']))} from {hz(ctx.start)} {ctx.start:%-d %b} to "
        f"{hz(ctx.end - pd.Timedelta(minutes=1))} {ctx.end - pd.Timedelta(minutes=1):%-d %b}, "
        f"{n(ctx.meta['spots_kept'] + ctx.meta['spots_dropped'] + sum((ctx.meta.get('region_excluded') or {}).values()))} raw and "
        f"{n(ctx.meta['spots_kept'])} after screening" +
        (f" and limiting to {e(ctx.region_phrase())}" if ctx.region_phrase() else "") + ". "
        f"Skimmer locations come from the RBN node list (Maidenhead grid); {grid_share:.0f}% of spots are from "
        f"skimmers with a known grid. Regions are by skimmer continent, with North America split at 100°W and Japan "
        f"separated from the rest of Asia.",
        "<b>Screening.</b> A spot is kept if it is on a contest band (WARC excluded), on the entry's band for "
        "single-band entries, and confirmed by another skimmer that reported the same call on the same band within "
        "±1 kHz and ±10 minutes, or by the station's log when one was supplied.",
        "<b>Matched model.</b> For each band (and each receive region), SNR = station effect + skimmer effect + 2-hour "
        "block effect, fitted by least squares on skimmers that heard at least two of the stations; the band's "
        "reference station = 0. Regional fits need at least 30 spots from each station compared. Intervals are ±1.96 "
        "standard errors.",
        "<b>Direct pairs.</b> Nearest spot of station B by the same skimmer, same band, within ±10 minutes of each "
        "spot of station A. Summaries need at least 10 pairs.",
        "<b>Time measures.</b> Hours with spots count 5-minute bins with at least one spot. Silences are gaps of more "
        "than 30 minutes with no spot on any band. Band segments are built per band, ending at a gap of more than 15 "
        "minutes. An hour is on the air with spots in at least 6 of its 5-minute bins; it is a two-band hour when at "
        "least half of those bins had spots on two or more bands, and a one-band hour when at most one did. Two-band "
        "hours are expected of single-op all-band entries (2BSIQ) and of M/2 and M/M, and are compared only between "
        f"entries of the same kind less than {NEAR_KM:,} km apart, where propagation is mostly similar (it still "
        "depends on the direction and the band).",
        "<b>Power.</b> Each station is taken to run its category's limit: 1,500 W for high power, 100 W for low "
        "power and 5 W for QRP (the CQ, ARRL and NAQP limits). Single ops may be any of the three; multi-op entries "
        "are high power unless the contest has a low-power (or QRP) category for that kind of multi, such as CQ WW "
        "Multi-Single low power or IARU HF Multi-Two (low power only); every entry in a low-power-only contest (NAQP) "
        "is 100 W. Where stations "
        "differ, the power-adjusted difference is the measured one minus 10·log10 of the ratio of their limits "
        "(11.8 dB for 1,500 W against 100 W, 24.8 dB against 5 W, 13.0 dB for 100 W against 5 W).",
        "<b>Share of active skimmers.</b> For each hour, station, band and continent, the skimmers that heard the "
        "station divided by the skimmers active on that band and continent (those that spotted anyone calling CQ "
        "that hour, from the full RBN day), summed over the hours the station was heard on the band by at least "
        f"{analysis.SHARE_MIN_SKIMMERS} skimmers. A skimmer that heard the station is never counted beyond the "
        "number active. Raw counts are unchanged; this measure sits beside them.",
        f"<b>Conditions and rules.</b> Geomagnetic data: {e(ctx.meta.get('geomag_source') or 'not available')}. "
        f"Contest period from the sponsor's rules (the rbncompare calendar).",
        "<b>Maps.</b> Azimuthal equidistant projection centered on the reference station (or the first station "
        "with a position): distance and bearing from the center are true, so a straight line from the center is the "
        "great-circle path and the rings are the distance zones. Skimmers are placed at the center of their grid "
        "square (skimmers without a grid aren't mapped). The “louder” map uses the paired spots, showing a skimmer "
        f"with at least {maps.LOUDER_MIN_PAIRS} pairs on the band; the color saturates at "
        f"{maps.LOUDER_CLIP_DB} dB. In the web page, the night shading is for the middle of the hour "
        "chosen, with twilight (sun 0° to 12° below the horizon) shaded in between. Land: Natural Earth 1:50m "
        "(public domain).",
        f"<b>Tables.</b> Every table is in the Excel and CSV downloads. Generated by {e(SITE)}.",
    ]
    return [("h2", "Appendix A. Spot summary by station and band"),
            ("table", ["Station", "Band", "Spots", "Skimmers", "EU", "JA/Asia", "Median SNR", "Max km", "WPM"], rows,
             None),
            ("h2", "Appendix B. Method details"), ("bullets", method)]


SITE = "rbncompare.microwavedx.com"


def build(T, meta, figs):
    if meta.get("logs_only"):
        import logsonly
        return logsonly.build(T, meta, figs)
    ctx = Ctx(T, meta)
    if not ctx.calls:
        return header(ctx) + [("p", "None of the stations was spotted by the RBN in the contest window.")]
    blocks = header(ctx)
    for part in (short_version(ctx), stations_section(ctx), method_section(ctx), conditions_section(ctx, figs),
                 cq_section(ctx, figs), signal_section(ctx, figs), reach_section(ctx, figs), takeaways(ctx),
                 caveats(ctx), appendices(ctx)):
        blocks += part
    return blocks


def footer_text(meta):
    kind = "Log comparison" if meta.get("logs_only") else "RBN comparison"
    return f"{meta['contest']} · {kind}: {', '.join(meta['calls'])}"
