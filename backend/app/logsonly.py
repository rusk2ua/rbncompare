"""Logs-only comparison: for contests the RBN can't measure (SSB, which the RBN doesn't spot), a report built from the
stations' Cabrillo logs alone.

run() returns the same {"tables", "meta"} shape as analysis.run, with meta["logs_only"] = True and only the log
tables (logstats.analyze) plus `stations`. report.build hands such a result to build() here; charts.all_charts draws
only the three log figures; outputs works unchanged. Everything that needs the RBN (signal, reach, CQ time) is left
out, and the report says so.
"""
import datetime as dt

import pandas as pd

import logstats

MODES = {"SSB"}   # contests compared from logs only (contests.ANALYZED_MODES are compared with the RBN)


def applies(contest):
    return contest.get("mode") in MODES


def run(contest, stations):
    """stations: as for analysis.run; each needs a log. Returns {"tables": {...}, "meta": {...}}."""
    import analysis
    start, end = pd.Timestamp(contest["start_dt"].replace(tzinfo=None)), \
        pd.Timestamp(contest["end_dt"].replace(tzinfo=None))
    have = [s for s in stations if s.get("log") is not None and len(s["log"])]
    T = logstats.analyze({s["call"]: s for s in have}, contest, start, end)
    calls = [s["call"] for s in have if "log_summary" in T and s["call"] in set(T["log_summary"].call)]
    used = set(T["log_qsos"].band) if T else set()
    bands = [b for b in contest["bands"] if b in used]
    T["stations"] = pd.DataFrame([dict(call=s["call"], category=analysis.category_label(s["category"]),
                                       position=s.get("position", ""), lat=s.get("lat"), lon=s.get("lon"),
                                       log=s["call"] in calls, power=s["category"].get("power", "high"))
                                  for s in stations])
    meta = dict(contest=contest["name"], contest_id=contest["id"], mode=contest["mode"], start=str(start),
                end=str(end), bands=bands, calls=calls, reference=calls[0] if calls else None, logs_only=True,
                heard=[], not_heard=[s["call"] for s in stations if s["call"] not in calls], spots_kept=0,
                spots_dropped=0, regions=[], region_excluded={})
    return {"tables": T, "meta": meta}


class Ctx:
    """The parts of report.Ctx that the log sentences use."""
    eu = False

    def __init__(self, T, meta):
        self.T, self.meta = T, meta
        self.calls = list(meta["calls"])
        self.start, self.end = pd.Timestamp(meta["start"]), pd.Timestamp(meta["end"])


def why(meta):
    return ("The RBN doesn't spot SSB" if meta["mode"] == "SSB" else
            f"The RBN can't measure {meta['mode']}") + ", so this comparison uses the stations' logs alone."


def build(T, meta, figs):
    import logreport
    import report as r
    ctx = Ctx(T, meta)
    e, n = r.e, r.n
    last = ctx.end - pd.Timedelta(minutes=1)
    when = (f"{ctx.start.day}–{last.day} {last:%B %Y}" if ctx.start.month == last.month
            else f"{ctx.start:%-d %B} – {last:%-d %B %Y}")
    out = [("kicker", f"{meta['contest']}" + ("" if meta["mode"].lower() in meta["contest"].lower()
                                              else f" · {meta['mode']}") + f" · {when}"),
           ("title", f"Log comparison: {r.joinand(meta['calls'])}" if meta["calls"] else "Log comparison")]
    if not meta["calls"]:
        return out + [("p", "None of the logs had QSOs in the contest period.")]
    S = logreport.summaries(T)
    out += [("subtitle", "What the Cabrillo logs show about how each station used its time"
                         + (f", with {meta['reference']} as the reference" if len(meta["calls"]) > 1 else "")),
            ("meta", f"Contest period {r.hz(ctx.start)} {ctx.start:%-d %B} to {r.hz(last)} {last:%-d %B %Y} · "
                     f"Cabrillo logs only · {n(S.qsos.sum())} QSOs · generated {dt.datetime.now(dt.UTC):%-d %B %Y}"),
            ("note", e(why(meta) + " There is nothing here on signal strength or on who was heard where: those "
                                   "need the RBN."))]
    # Short version
    sv = []
    b = logreport.short_bullet(T)
    if b:
        sv.append(b)
    for c, s in S.iterrows():
        txt = f"<b>{e(c)}.</b> {n(s.qsos)} QSOs in {s.on_hours:.1f} hours on the air ({s.qsos_per_on_hour:.0f} an hour)"
        if pd.notna(s.get("run_share")):
            txt += f", {100 * s.run_share:.0f}% of them running"
        h2 = logreport.multi_hours(T, c, 2)
        if h2 >= 1:
            txt += f"; two or more bands running at once for {h2:.1f} hours"
        out_ = s.off_hours
        txt += (f"; off the air {out_:.1f} hours." if out_ else "; never off the air for an hour or more.")
        sv.append(txt)
    if meta["not_heard"]:
        sv.append(e(f"No usable log for {r.joinand(meta['not_heard'])} (no QSOs in the contest period)."))
    out += [("h2", "Short version"), ("bullets", sv)]
    # Stations
    st = T["stations"]
    rows = []
    for x in st.itertuples():
        s = S.loc[x.call] if x.call in S.index else None
        rows.append([f"<b>{e(x.call)}</b>", e(x.category), e(str(x.power).capitalize()), e(x.position or "–"),
                     n(s.qsos) if s is not None else "–"])
    out += [("h2", "1. Stations"),
            ("table", ["Station", "Category", "Power", "Location", "QSOs"], rows, None)]
    if len(meta["calls"]) > 1:
        out.append(("note", e(f"{meta['reference']} is the reference: every other log is compared with it.")))
    # The logs
    out += [("h2", "2. What the logs show"),
            ("p", "A log shows every QSO: when, on which band, with whom, and (from the frequency) whether it was "
                  "made running on a held frequency or by search and pounce. That shows how each station used its "
                  "time, and what that time was worth.")]
    out += r.log_core(ctx, figs)
    # Takeaways
    tk = [("h2", "3. What each station can take away")]
    for c in meta["calls"]:
        bl = logreport.takeaways(T, ctx, c)
        if bl:
            tk += [("h4", c), ("bullets", [e(x) for x in bl])]
    if len(tk) > 1:
        out += tk
    # Caveats and method
    out += [("h2", "4. Caveats"), ("bullets", [e(x) for x in caveats(T, meta)]),
            ("h2", "Appendix. Method"), ("bullets", method(T, meta))]
    return out


def caveats(T, meta):
    import logreport
    items = [why(meta) + " Signal strength, reach and CQ time aren't measured.",
             "Scores here are computed from the logs for context. The sponsor's published results are final."]
    if logreport.summaries(T) is not None and "score" not in logreport.summaries(T):
        items.append(f"Scoring for {meta['contest']} isn't coded yet, so the logs are compared on QSOs, time and "
                     "bands, not on score.")
    items += [f"Running is read from the logged frequency (within {logstats.RUN_KHZ} kHz of the QSO before or "
              "after on the band). "
              "Logs that record only the band edge can't be read this way."]
    return items


def method(T, meta):
    import logstats as ls
    import report as r
    return [
        rescoring_text(meta),
        f"<b>Countries and zones.</b> {r.e(r.cty_label(T) + r.cty_gap(T))} (AD1C, www.country-files.com). The zone is the one in "
        "the received exchange.",
        f"<b>Running.</b> A QSO is running when its frequency is within {ls.RUN_KHZ} kHz of the QSO before or after "
        f"it on the same band, within {ls.RUN_GAP_MIN} minutes. A run frequency is held from one run QSO to the next "
        f"no more than {ls.HELD_GAP_MIN} minutes apart (at least {ls.HELD_MIN_QSOS} QSOs); minutes are counted by "
        "how many were held at once.",
        f"<b>Off time.</b> Gaps of {ls.OFF_MIN} minutes or more with no QSO, including before the first and after the "
        "last.",
        f"<b>Tables.</b> Every table is in the Excel and CSV downloads. Generated by {r.e(r.SITE)}."]


def rescoring_text(meta):
    import logstats as ls
    rules = ls.rules_for(meta["contest_id"])
    if not rules:
        return f"<b>Scoring.</b> Not coded for {meta['contest']} yet: the logs are compared on QSOs, time and bands."
    if rules.get("arrldx"):
        return ("<b>Scoring.</b> ARRL DX rules: 3 points for each QSO between a W/VE station and a DX station (KH6, "
                "KL7, CY9 and CY0 are DX). W/VE stations count DXCC entities other than the USA and Canada; DX stations "
                "count states (the 48 contiguous states and DC) and provinces (Canadian provinces and territories, plus "
                "Labrador). Multipliers count once per band. Dupes (the same call on the same band) score nothing.")
    kind = rules.get("kind")
    if kind == "wpx":
        return ("<b>Scoring.</b> CQ WPX rules: 3 points for a QSO with another continent, 1 with another country on the "
                "same continent (2 between countries in North America), 1 within the same country; points on 40, 80 and "
                "160 meters count double, except within the same country. Multipliers: prefixes, once in the contest "
                "whatever the band. Dupes (the same call on the same band) score nothing.")
    if kind == "naqp":
        return ("<b>Scoring.</b> NAQP rules: 1 point per QSO, with a North American station at one end. Multipliers: "
                "the 50 states, DC, the 13 Canadian provinces and territories, and other North American countries, "
                "each once per band. Dupes (the same call on the same band) score nothing. Single ops count only their "
                "first 10 hours of operating (off time is 30 minutes or more with no QSO); a multi-two transmitter's "
                "QSOs on another band within 10 minutes of its first QSO on a band don't count.")
    if kind == "ss":
        return ("<b>Scoring.</b> Sweepstakes rules: 2 points per QSO, each station once whatever the band. "
                "Multipliers: the 85 ARRL and RAC sections, once in the contest. QSOs after 24 hours of operating "
                "(off time is 30 minutes or more with no QSO) don't count.")
    p = rules["pts"]
    na = (f" ({p['na']} between different countries in North America)" if p["na"] != p["same_cont"] else "")
    return (f"<b>Scoring.</b> {rules['name']} rules: {p['cont']} points for a QSO with another continent, "
            f"{p['same_cont']} with another country on the same continent{na}, {p['same']} within the same country. "
            f"Multipliers: {', '.join(ls.MULT_LABEL[m] for m in rules['mults'])}, each once per band. Dupes (the "
            "same call on the same band) score nothing.")


def findings(T, meta):
    """Plain-text findings for the README in the downloads."""
    import logreport
    import re
    b = logreport.short_bullet(T)
    return [re.sub("<[^>]+>", "", b)] if b else []
