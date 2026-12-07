"""Plain-language findings generated from the tables. Every sentence states a number the tables contain."""
import pandas as pd

REGION_NAMES = {"EU": "Europe", "NA-E": "eastern North America", "NA-W": "western North America", "JA": "Japan",
                "SA": "South America", "AS": "Asia", "OC": "Oceania", "AF": "Africa"}


def _cmp(db, se, a, b):
    """'A was 2.1 dB louder than B' / 'about even with' (difference inside 2 standard errors or under 0.5 dB)."""
    if abs(db) < max(0.5, 2 * se):
        return f"{a} was about even with {b} ({db:+.1f} dB)"
    return f"{a} was {abs(db):.1f} dB {'louder' if db > 0 else 'weaker'} than {b}"


def findings(T, meta):
    out = []
    fe = T["fixed_effects_snr"]
    allr = fe[fe.rx_region == "all"]
    for b in meta["bands"]:
        d = allr[allr.band == b]
        if d.empty:
            continue
        parts = [_cmp(r.db, r.se_db, r.station, r.vs) + (f" (only {min(r.n_station_spots, r.n_ref_spots)} spots; "
                 "treat as indicative)" if min(r.n_station_spots, r.n_ref_spots) < 50 else "")
                 for _, r in d.iterrows()]
        out.append(f"On {b}, at the same skimmers, " + "; ".join(parts) + ".")
    reg = fe[fe.rx_region != "all"]
    for (b, s), d in reg.groupby(["band", "station"]):
        if len(d) < 2:
            continue
        hi, lo = d.loc[d.db.idxmax()], d.loc[d.db.idxmin()]
        if hi.db - lo.db >= 3:
            out.append(f"On {b}, {s}'s difference from {hi.vs} depended on where it was heard: "
                       f"{hi.db:+.1f} dB in {REGION_NAMES.get(hi.rx_region, hi.rx_region)} but "
                       f"{lo.db:+.1f} dB in {REGION_NAMES.get(lo.rx_region, lo.rx_region)}.")
    tot = T["station_totals"].dropna(subset=["spots"])
    if len(tot) >= 2:
        top = tot.sort_values("skimmers", ascending=False).iloc[0]
        out.append(f"{top.call} was heard by the most skimmers ({int(top.skimmers)}, including "
                   f"{int(top.eu_skimmers)} in Europe); " + ", ".join(
                       f"{r.call} {int(r.skimmers)}" for _, r in tot.iterrows() if r.call != top.call) + ".")
    act = T["active_minutes_by_band"]
    if len(act):
        out.append("Hours with at least one spot in a 5-minute bin: " + ", ".join(
            f"{r.call} {r.total_active_h:.1f} h" for _, r in act.iterrows()) + ". The RBN only hears CQs, so "
            "searching-and-pouncing time does not count.")
    if meta["not_heard"]:
        out.append("Not spotted by the RBN in the contest window: " + ", ".join(meta["not_heard"]) + ".")
    return out


def caveats(T, meta):
    scr = T["spot_screening"]
    by = scr.groupby("method")[["raw", "dropped"]].sum()
    out = [f"{meta['spots_dropped']:,} of {meta['spots_dropped'] + meta['spots_kept']:,} spots were set aside "
           "(not a contest band, off-band for a single-band entry, or not confirmed)."]
    if "second skimmer" in by.index:
        out.append("Stations without a log: a spot counts only when a second skimmer heard the same call on the same "
                   "band within 1 kHz and 10 minutes (single-skimmer spots are where misreads concentrate).")
    if "log" in by.index:
        out.append("Stations with a Cabrillo log: a spot counts only when the log has a QSO on that band within "
                   "10 minutes.")
    out.append("The comparison measures transmitted signal and time spent calling CQ as heard by skimmers. It says "
               "nothing about receiving, QSO totals or score. Power is each entry's category limit (1,500 W "
               "high, 100 W low, 5 W QRP); a station may have run less.")
    out.append("Positions (state, section or grid) only place stations in the distance bins; the same-skimmer "
               "comparisons do not use them.")
    if meta["mode"] == "MIXED":
        out.append("This is a mixed-mode contest; only the CW and RTTY spots are analyzed (the RBN does not spot SSB).")
    return out
