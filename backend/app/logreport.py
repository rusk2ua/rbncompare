"""Report text for what the logs show (section 4's log subsection, a short-version bullet and takeaways).

Every sentence is generated from the tables logstats.analyze adds; nothing is written by hand for a particular
contest or station. Comparisons are against the reference: the first station, in entry order, whose log could be
scored. Every other scored log is compared with it.
"""
import re

import numpy as np
import pandas as pd

import logstats


def _fmt():
    import report
    return report


def when(ts):
    r = _fmt()
    return f"{r.hz(ts)} {r.day(ts)}"


def pct(a, b):
    return 100 * (a - b) / b if b else 0.0


def mlab(v, m):
    """'+4 zones', '+1 W/VE QTH'."""
    lab = logstats.MULT_LABEL[m]
    return f"{v:+d} {lab[:-1] if abs(v) == 1 else lab}".replace("-", "−")


def summaries(T):
    s = T.get("log_summary")
    return None if s is None or not len(s) else s.set_index("call")


def ref_others(T):
    """(reference, [other scored logs]) in entry order, or None with fewer than two scored logs."""
    import charts
    return charts.log_ref(T)


def pairs(T):
    """[(reference, other), ...]."""
    p = ref_others(T)
    return [(p[0], o) for o in p[1]] if p else []


def run_hours(T, call, band=None):
    """Hours with running QSOs (10-minute slots), on a band or all bands."""
    a = T["log_activity"]
    a = a[(a.call == call) & (a.kind == "run")]
    if band:
        a = a[a.band == band]
    return a.slot.nunique() / 6


def decided_by(sw, sl):
    """Which of QSO points and multipliers made the winner's lead: a short phrase."""
    lp, lm = np.log(sw.points / sl.points), np.log(sw.mults / sl.mults)
    if lp > 0 and lm > 0:
        sp = lp / (lp + lm)
        return (f"QSO points {100 * sp:.0f}%, multipliers {100 * (1 - sp):.0f}%")
    if lm > 0 >= lp:
        return "multipliers (QSO points went the other way)"
    if lp > 0 >= lm:
        return "QSO points (multipliers went the other way)"
    return "–"


def ranking(T):
    """'Rescored, the finishing order was A 1, B 2 and C 3.' for three or more scored logs."""
    S = summaries(T)
    if S is None or "score" not in S:
        return None
    s = S.dropna(subset=["score"]).sort_values("score", ascending=False)
    if len(s) < 3:
        return None
    r = _fmt()
    return "Rescored, the finishing order was " + r.joinand([f"{c} {r.n(x)}" for c, x in s.score.items()]) + "."


def pair_verdict(T, a, b, full=True):
    """Sentences on who won between a and b and why."""
    S = summaries(T)
    sa, sb = S.loc[a], S.loc[b]
    w, l_ = (a, b) if sa.score >= sb.score else (b, a)
    sw, sl = S.loc[w], S.loc[l_]
    r = _fmt()
    out = [f"{w} finished {r.n(sw.score - sl.score)} points ({pct(sw.score, sl.score):.1f}%) ahead of {l_}"
           + (f", {r.n(sw.score)} to {r.n(sl.score)} as rescored here." if full else ".")]
    lp, lm = np.log(sw.points / sl.points), np.log(sw.mults / sl.mults)
    dq, dp, dm = int(sw.qsos - sl.qsos), int(sw.points - sl.points), int(sw.mults - sl.mults)

    def more(x, unit):
        return f"{r.n(abs(x))} {'more' if x > 0 else 'fewer'} {unit}" if x else f"the same number of {unit}"
    out.append(f"It made {more(dq, 'QSOs')}, {more(dp, 'QSO points')} and {more(dm, 'multipliers')}.")
    if lm > 0 and lp < 0:
        out.append(f"The score is QSO points times multipliers, so {w}'s {pct(sw.mults, sl.mults):.1f}% more "
                   f"multipliers outweighed {l_}'s {pct(sl.points, sw.points):.1f}% more QSO points: multipliers "
                   f"decided it.")
    elif lp > 0 and lm < 0:
        out.append(f"The score is QSO points times multipliers, so {w}'s {pct(sw.points, sl.points):.1f}% more QSO "
                   f"points outweighed {l_}'s {pct(sl.mults, sw.mults):.1f}% more multipliers: QSO points decided it.")
    elif lp > 0 and lm > 0:
        out.append(f"{w} was ahead on both: {pct(sw.points, sl.points):.1f}% more QSO points and "
                   f"{pct(sw.mults, sl.mults):.1f}% more multipliers.")
    m_lead = w if dm > 0 else l_
    sm, dm_ = S.loc[m_lead], abs(dm)
    if full and dm_ >= 5:
        worth = sm.qsos / sm.mults
        rate = sm.qsos_per_on_hour
        out.append(f"For {m_lead} one more multiplier was worth as much as {worth:.1f} more QSOs (its QSOs divided by "
                   f"its multipliers), so its {dm_} extra multipliers were worth about {r.n(dm_ * worth)} QSOs"
                   + (f", or {dm_ * worth / rate:.1f} hours at its average of {rate:.0f} QSOs an hour on the air."
                      if rate else "."))
    return out


def verdict(T):
    """Sentences on who won and why: in full for two logs; for more, the finishing order and a short comparison of
    each log with the reference (the table from versus_table has the numbers)."""
    P = pairs(T)
    if not P:
        return []
    if len(P) == 1:
        return pair_verdict(T, *P[0])
    out = [ranking(T)]
    for a, b in P:
        out += pair_verdict(T, a, b, full=False)[::2][:2]
    return out


def versus_table(T):
    """For three or more scored logs: each log against the reference. (header, rows) or None."""
    p = ref_others(T)
    if not p or len(p[1]) < 2:
        return None
    S = summaries(T)
    a = p[0]
    sa = S.loc[a]
    r = _fmt()
    rows = []

    def d(x, y, pc=True):
        v = int(x - y)
        return f"{v:+,}".replace("-", "−") + (f" ({pct(x, y):+.1f}%)".replace("-", "−") if pc else "")
    for b in p[1]:
        sb = S.loc[b]
        w, l_ = (sb, sa) if sb.score > sa.score else (sa, sb)
        rows.append([f"<b>{r.e(b)}</b>", r.n(sb.score), d(sb.score, sa.score), d(sb.qsos, sa.qsos),
                     d(sb.points, sa.points), d(sb.mults, sa.mults),
                     f"{r.e(w.name)}: " + decided_by(w, l_)])
    return (["Station", "Score", f"Score vs {a}", f"QSOs vs {a}", f"QSO points vs {a}", f"Multipliers vs {a}",
             "Who led, and what made the lead"], rows)


def race_text(T):
    P = pairs(T)
    rc = T.get("log_race")
    if not P or rc is None:
        return []
    r = _fmt()
    out, allway = [], {}
    q = T["log_qsos"]
    for a, b in P:
        ch = logstats.lead_changes(rc, a, b)
        x = rc[rc.call == a].set_index("time").score - rc[rc.call == b].set_index("time").score
        final = a if x.iloc[-1] >= 0 else b
        other = b if final == a else a
        behind = -x if final == a else x
        if behind.max() > 0:
            t = behind.idxmax()
            txt = f"{other} led {final} by as much as {r.n(behind.max())} points, at {when(t)}"
            offs = logstats.off_periods(q[q.station == final],
                                        pd.Timestamp(rc.time.min()) - pd.Timedelta(minutes=10), rc.time.max())
            during = [o for o in offs if o[0] <= t <= o[1] + pd.Timedelta(hours=1)]
            if during:
                o = during[0]
                txt += f", {'during' if t <= o[1] else 'just after'} {final}'s {o[2]:.1f}-hour break from {when(o[0])}"
            out.append(txt + ".")
            last = [c for c in ch if c[1] == final]
            if last:
                out.append(f"{final} took the lead over {other} for good at {when(last[-1][0])}, "
                           f"{(rc.time.max() - last[-1][0]).total_seconds() / 3600:.1f} hours before the end.")
        else:
            allway.setdefault(final, []).append(other)
    for f, o in allway.items():
        out.append(f"{f} led {r.joinand(o)} all the way.")
    S = summaries(T)
    calls = [P[0][0]] + [b for _, b in P]

    def off(c):
        x = S.loc[c]
        return (f"{c} {'none' if x.off_hours == 0 else f'{x.off_hours:.1f} hours'}"
                + (f" (the longest {x.longest_off_hours:.1f} hours from {when(x.longest_off_from)})"
                   if x.longest_off_hours >= 1.5 else ""))
    out.append("Off the air (an hour or more with no QSO): " + "; ".join(off(c) for c in calls) + ". On the air, "
               + r.joinand([f"{c} averaged {S.loc[c].qsos_per_on_hour:.0f} QSOs an hour" for c in calls]) + ".")
    return out


def gap_text(T, bands):
    """Where the multiplier and QSO-point differences came from, by band and type, for each log against the
    reference."""
    P = pairs(T)
    if not P:
        return []
    lb = T["log_bands"].set_index(["call", "band"])
    mt = [m for m in ("zone", "country", "qth") if f"mult_{m}" in lb]
    r = _fmt()
    out = []
    S = summaries(T)
    q = T["log_qsos"]
    ok = q[~q.dupe]
    pv = ok.pivot_table(index=["band", "continent"], columns="station", values="pts", aggfunc="sum").fillna(0)
    names = {"EU": "European", "NA": "North American", "AS": "Asian", "SA": "South American", "AF": "African",
             "OC": "Oceanian"}
    for a, b in P:
        dm = int(S.loc[a].mults - S.loc[b].mults)
        if dm:
            w, l_ = (a, b) if dm > 0 else (b, a)
            parts = []
            for band in bands:
                if (w, band) not in lb.index or (l_, band) not in lb.index:
                    continue
                d = {m: int(lb.loc[(w, band), f"mult_{m}"] - lb.loc[(l_, band), f"mult_{m}"]) for m in mt}
                tot = sum(d.values())
                if tot >= 3:
                    parts.append((tot, band, d))
            parts.sort(key=lambda x: -x[0])
            types = {m: int(S.loc[w, f"mult_{m}"] - S.loc[l_, f"mult_{m}"]) for m in mt}
            if parts:
                out.append(f"{w}'s {abs(dm)} extra multipliers over {l_} came mostly on " + r.joinand(
                    [f"{band} (+{tot}: " + ", ".join(mlab(v, m) for m, v in d.items() if v)
                     + ")" for tot, band, d in parts[:3]]) + "; over all bands, " +
                    ", ".join(mlab(v, m) for m, v in types.items()) + ".")
        if a in pv and b in pv:
            d = (pv[a] - pv[b])
            big = d[abs(d) >= 100]
            big = big.reindex(big.abs().sort_values(ascending=False).index)[:4 if len(P) == 1 else 2]
            if len(big):
                out.append(f"The biggest differences in QSO points between {a} and {b}: " + r.joinand([
                    f"{r.n(abs(v))} more from {names.get(cont, cont)} QSOs on {band} for {a if v > 0 else b}"
                    for (band, cont), v in big.items()]) + ".")
    return out


def signal_rows(T, ctx):
    """Per band and station: the station's EU dB against the reference, its European QSOs and hours running.
    Returns (rows, notes); notes are (kind, band, louder, weaker, text)."""
    p = ref_others(T)
    if not p or not ctx.eu:
        return [], []
    a = p[0]
    lb = T["log_bands"].set_index(["call", "band"])
    r = _fmt()
    rows, notes = [], []
    for band in ctx.meta["bands"]:
        if (a, band) not in lb.index or not any((b, band) in lb.index for b in p[1]):
            continue
        _, eff = ctx.effects(band, "EU")
        ea, ha = int(lb.loc[(a, band), "qsos_EU"]), run_hours(T, a, band)
        rows.append([band, f"<b>{r.e(a)}</b>", "ref", r.n(ea), f"{ha:.1f}"])
        for b in p[1]:
            if (b, band) not in lb.index:
                continue
            d = (eff[b][0] - eff[a][0], max(eff[a][1], eff[b][1])) if a in eff and b in eff else None
            eb, hb = int(lb.loc[(b, band), "qsos_EU"]), run_hours(T, b, band)
            rows.append(["", f"<b>{r.e(b)}</b>", r.db(d[0]).replace(" dB", "") if d else "–", r.n(eb), f"{hb:.1f}"])
            if d and abs(d[0]) >= max(1.0, 2 * d[1]) and max(ea, eb) >= 40:
                loud, soft = (b, a) if d[0] > 0 else (a, b)
                el, es = (eb, ea) if loud == b else (ea, eb)
                hl, hs = (hb, ha) if loud == b else (ha, hb)
                if es > 1.15 * el:
                    notes.append(("louder_fewer", band, loud, soft,
                                  f"On {band} {loud} was {abs(d[0]):.1f} dB louder in Europe than {soft}, yet {soft} "
                                  f"logged {r.n(es)} European QSOs there to {loud}'s {r.n(el)}: {soft} ran {band} for "
                                  f"{hs:.1f} hours to {loud}'s {hl:.1f}. Being on the band, calling CQ while it is "
                                  f"open to Europe, beat the stronger signal."))
                elif el > 1.15 * es:
                    notes.append(("louder_more", band, loud, soft,
                                  f"On {band} {loud} was {abs(d[0]):.1f} dB louder in Europe than {soft} and logged "
                                  f"{r.n(el)} European QSOs there to {soft}'s {r.n(es)} (running {hl:.1f} hours to "
                                  f"{hs:.1f}): the signal advantage showed up in the log."))
    return rows, notes


def group_notes(notes):
    """signal_rows notes as paragraphs: 'louder and more QSOs' notes on one band with the same louder station are
    merged into one sentence; the others (louder but fewer QSOs) stay as they are."""
    out, more = [], {}
    for kind, band, loud, soft, text in notes:
        if kind == "louder_more":
            more.setdefault((band, loud), []).append((soft, text))
        else:
            out.append(text)
    merged = []
    for (band, loud), xs in more.items():
        if len(xs) == 1:
            merged.append(xs[0][1])
            continue
        parts = [re.search(r"was ([\d.]+) dB louder.*?logged ([\d,]+) European QSOs there to .*?'s ([\d,]+) "
                           r"\(running ([\d.]+) hours to ([\d.]+)\)", t).groups() for _, t in xs]
        r = _fmt()
        merged.append(f"On {band} {loud} was louder in Europe than " +
                      r.joinand([f"{soft} ({p_[0]} dB)" for (soft, _), p_ in zip(xs, parts)]) +
                      f", and logged {parts[0][1]} European QSOs there to their " +
                      r.joinand([p_[2] for p_ in parts]) + f" (running {parts[0][3]} hours to " +
                      r.joinand([p_[4] for p_ in parts]) + "): the signal advantage showed up in the log.")
    return merged + out


def sp_text(T):
    S = summaries(T)
    if S is None or "run_qsos" not in S or "sp_mults" not in S:
        return []
    r = _fmt()
    out = []
    for c, s in S.iterrows():
        if pd.isna(s.get("sp_mults")) or pd.isna(s.get("score")):
            continue
        per = s.sp_qsos / s.sp_mults if s.sp_mults else None
        out.append(f"{c} made {r.n(s.run_qsos)} QSOs running ({100 * s.run_share:.0f}%) and {r.n(s.sp_qsos)} by "
                   f"search and pounce. Running gave it {r.n(s.run_mults)} multipliers, one in every "
                   f"{s.run_qsos / max(1, s.run_mults):.1f} run QSOs; search and pounce gave {r.n(s.sp_mults)}"
                   + (f", one in every {per:.1f}." if per else "."))
    if len(out) >= 2:
        q = T["log_qsos"]
        sp = q[(~q.dupe) & (q.run == False)]  # noqa: E712
        ty = [m for m in ("zone", "country", "qth") if f"mult_{m}" in S]
        beat = {}
        for a, b in pairs(T):
            d = {m: int(sp[sp.station == a][f"new_{m}"].sum() - sp[sp.station == b][f"new_{m}"].sum()) for m in ty}
            diff = int(S.loc[a].sp_mults - S.loc[b].sp_mults)
            if abs(diff) >= 10:
                w, l_ = (a, b) if diff > 0 else (b, a)
                if S.loc[w].mults > S.loc[l_].mults:
                    out.append(f"Search and pounce found {abs(diff)} more multipliers for {w} than for {l_} ("
                               + ", ".join(mlab(v if w == a else -v, m) for m, v in d.items())
                               + "): time spent tuning for new ones, often on a second radio between CQs.")
                else:
                    beat.setdefault(l_, []).append((w, abs(diff)))
        for l_, ws in beat.items():
            if len(ws) == 1:
                w, d_ = ws[0]
                out.append(f"Search and pounce found {d_} more multipliers for {w} than for {l_}, yet {l_} finished "
                           f"with more multipliers ({r.n(S.loc[l_].mults)} to {r.n(S.loc[w].mults)}): it found them "
                           f"running ({r.n(S.loc[l_].run_mults)} to {r.n(S.loc[w].run_mults)}), as stations called "
                           "in.")
            else:
                out.append(f"Search and pounce found more multipliers for "
                           + r.joinand([f"{w} (+{d_})" for w, d_ in ws])
                           + f" than for {l_}, yet {l_} finished with more multipliers than each of them ("
                           + r.n(S.loc[l_].mults) + " to " + r.joinand([r.n(S.loc[w].mults) for w, _ in ws])
                           + f"): it found them running, {r.n(S.loc[l_].run_mults)} to "
                           + r.joinand([r.n(S.loc[w].run_mults) for w, _ in ws]) + ", as stations called in.")
    return out


def multi_table(T):
    """Hours with one, two and three or more run frequencies held at once, and the rate in those minutes."""
    rb = T.get("log_run_bands")
    if rb is None or not len(rb):
        return None
    r = _fmt()
    rb = rb.assign(k=rb.bands_held.clip(upper=3))
    rows = []
    calls = list(dict.fromkeys(rb.call))
    for c in calls:
        x = rb[rb.call == c]
        row = [f"<b>{r.e(c)}</b>"]
        for k in (1, 2, 3):
            y = x[x.k == k]
            h, nq = y.hours.sum(), y.qsos.sum()
            row += [f"{h:.1f}" if h else "–", f"{nq / h:.0f}" if h >= 0.25 else "–"]
        rows.append(row)
    return (["Station", "Hours, 1 band", "QSOs/hour", "Hours, 2 bands", "QSOs/hour", "Hours, 3 or more",
             "QSOs/hour"], rows)


def multi_hours(T, c, k):
    rb = T.get("log_run_bands")
    if rb is None or not len(rb):
        return 0.0
    x = rb[(rb.call == c) & (rb.bands_held >= k)]
    return float(x.hours.sum())


def _band_mhz(b):
    return -float(b[:-1]) if b.endswith("m") and b[:-1].isdigit() else 0.0


def stretch_roles(T, c, s):
    """What each band did in the stretches with three run frequencies held, grouped by the set of bands: a slow band
    that gave the multipliers, or an earlier run kept going while new bands opened."""
    r = _fmt()
    out = []
    q = T["log_qsos"]
    runs = logstats.held_runs(q[q.station == c])
    groups = {}
    for z in s.itertuples():
        per = {}
        for part in z.bands.split("; "):
            m = re.match(r"(\S+) \S+ kHz: (\d+) QSOs, (\d+) new", part)
            if m:
                per[m.group(1)] = (int(m.group(2)), int(m.group(3)))
        g = groups.setdefault(tuple(sorted(per, key=_band_mhz)), {"spans": [], "per": {}})
        g["spans"].append(z)
        for b, (nq, nm) in per.items():
            g["per"][b] = (g["per"].get(b, (0, 0))[0] + nq, g["per"].get(b, (0, 0))[1] + nm)
    for bands, g in groups.items():
        per, sp = g["per"], g["spans"]
        where = (f"In the {r.joinand(list(bands))} stretches" if len(groups) > 1 else "In those stretches")
        a, b = min(z.start for z in sp), max(z.end for z in sp)
        held = []
        for band in bands:
            hs = [h for h in runs if h["band"] == band and h["start"] < b and h["end"] >= a]
            if hs and min(h["start"] for h in hs) <= a - pd.Timedelta(minutes=30) and \
                    max(h["end"] for h in hs) <= b + pd.Timedelta(minutes=30) and \
                    per[band][0] < 0.5 * max(v[0] for k, v in per.items() if k != band):
                held.append((band, min(h["start"] for h in hs), max(h["end"] for h in hs)))
        if held:
            band, h0, h1 = held[0]
            rest = [x for x in bands if x != band]
            out.append(f"{where} {c} kept its {band} run (held since {when(h0)}) going while it opened "
                       f"{r.joinand(rest)}, and let {band} go at {r.hz(h1)}: {band} gave {per[band][0]} QSOs and "
                       f"{per[band][1]} new multipliers there, against " +
                       r.joinand([f"{per[x][0]} QSOs and {per[x][1]} new multipliers on {x}" for x in rest]) +
                       ". Rather than leave a working run for a new band, it kept all three going until the new bands were "
                       "established.")
            continue
        ratio = {x: nm / max(1, nq) for x, (nq, nm) in per.items()}
        top = max(ratio, key=ratio.get)
        rest = [x for x in bands if x != top]
        if per[top][1] >= 5 and ratio[top] >= 1.5 * max(ratio[x] for x in rest) and \
                per[top][0] <= min(per[x][0] for x in rest):
            out.append(f"{where} {top} was the slow band, {per[top][0]} QSOs, but gave {per[top][1]} new "
                       f"multipliers, one in every {per[top][0] / per[top][1]:.1f} QSOs, against " +
                       r.joinand([f"{per[x][0]} QSOs and {per[x][1]} new multipliers on {x}" for x in rest]) +
                       f": {r.joinand(rest)} gave the rate while {top} added multipliers.")
    return out


def multi_text(T, contest_id=""):
    """Paragraphs on running several bands at once, with detail on any station that held three or more."""
    rb, sp = T.get("log_run_bands"), T.get("log_multi_runs")
    if rb is None or not len(rb):
        return []
    r = _fmt()
    out = []
    calls = list(dict.fromkeys(rb.call))
    two = {c: multi_hours(T, c, 2) for c in calls}
    if max(two.values()) >= 1:
        rank = sorted(calls, key=lambda c: -two[c])
        out.append("Hours with two or more run frequencies held at once: " +
                   "; ".join(f"{c} {two[c]:.1f}" for c in rank) + ".")
    S = summaries(T)
    q = T["log_qsos"]
    for c in calls:
        h3 = multi_hours(T, c, 3)
        if h3 < 0.5:
            continue
        x = rb[rb.call == c].set_index("bands_held")
        s = sp[sp.call == c] if sp is not None else pd.DataFrame()
        t = [f"{c} held three run frequencies at once for {h3:.1f} hours: a step beyond 2BSIQ (CQs alternating on "
             f"two bands), interleaving three runs on three bands."]
        if len(s):
            best = s.sort_values("qsos", ascending=False).iloc[0]
            t.append("The longest stretches: " + "; ".join(
                f"{when(z.start)} to {r.hz(z.end)} ({z.minutes} minutes: "
                + r.joinand(sorted([b.split()[0] for b in z.bands.split("; ")], key=_band_mhz)) + ")"
                for z in s.sort_values("minutes", ascending=False).head(4).sort_values("start").itertuples()) + ".")
            t.append(f"From {when(best.start)} to {r.hz(best.end)} it made {r.n(best.qsos)} QSOs, "
                     f"{best.qsos / (best.minutes / 60):.0f} an hour: " + best.bands.replace(" mults", " multipliers")
                     .replace("1 new multipliers", "1 new multiplier") + ".")
            bm = logstats.busiest_minute(q[q.station == c], best.start, best.end)
            if bm:
                tm, seq = bm
                t.append(f"At {r.hz(tm)} alone the log has {len(seq)} QSOs in one minute, in this order: "
                         + ", ".join(b.replace("m", "") for b in seq) + " m.")
            out.append(" ".join(t))
            t = stretch_roles(T, c, s)
        rates = [f"{x.loc[k].qsos_per_hour:.0f} an hour with {['', 'one', 'two', 'three', 'four'][min(k, 4)]} held"
                 for k in (3, 2, 1) if k in x.index and x.loc[k].hours >= 0.25]
        if rates:
            t.append(f"{c} averaged " + r.joinand(rates) + " (the rate also depends on the time and the band, so the "
                     "difference isn't all from the extra frequency).")
        tx = S.loc[c].get("tx_values") if S is not None and c in S.index else None
        if tx is not None and not pd.isna(tx):
            if tx <= 1:
                t.append("The log doesn't say which radio made each QSO (its transmitter field is the same "
                         "throughout), so it can't show whether a third radio held the third frequency or one radio "
                         "moved between two bands.")
            elif tx == 2:
                t.append("The log names two transmitters, so one of them moved between bands while the other held "
                         "its run.")
        if contest_id.startswith("cqww"):
            t.append("CQ WW lets a single operator use any number of radios as long as only one signal is "
                     "transmitted at any time (rules V.A), so this is within the rules.")
        out.append(" ".join(t))
    return out


def score_table(T):
    S = summaries(T)
    if S is None or "score" not in S or S.score.isna().all():
        return None
    r = _fmt()
    mt = [m for m in ("zone", "country", "qth") if f"mult_{m}" in S]
    rows = []
    for c, s in S.iterrows():
        if pd.isna(s.score):
            continue
        cl = s.get("claimed")
        rows.append([f"<b>{r.e(c)}</b>", r.n(s.qsos), r.n(s.dupes), r.n(s.points)] +
                    [r.n(s[f"mult_{m}"]) for m in mt] +
                    [r.n(s.mults), r.n(s.score), r.n(cl) if pd.notna(cl) else "–"])
    head = (["Station", "QSOs", "Dupes", "QSO points"] + [logstats.MULT_LABEL[m][0].upper() + logstats.MULT_LABEL[m][1:]
                                                          for m in mt] +
            ["Multipliers", "Score (rescored)", "Claimed"])
    return head, rows


def run_table(T):
    S = summaries(T)
    if S is None or "run_qsos" not in S:
        return None
    r = _fmt()
    rows = []
    for c, s in S.iterrows():
        if pd.isna(s.run_qsos):
            continue
        rows.append([f"<b>{r.e(c)}</b>", f"{s.on_hours:.1f}", f"{s.off_hours:.1f}", f"{s.qsos_per_on_hour:.0f}",
                     r.n(s.run_qsos), r.n(s.sp_qsos),
                     r.n(s.run_mults) if pd.notna(s.get("run_mults")) else "–",
                     r.n(s.sp_mults) if pd.notna(s.get("sp_mults")) else "–"])
    return (["Station", "Hours on", "Hours off", "QSOs per hour on", "Run QSOs", "S&amp;P QSOs", "Mults running",
             "Mults S&amp;P"], rows)


def short_bullet(T):
    P = pairs(T)
    if not P:
        return None
    r = _fmt()
    if len(P) == 1:
        v = verdict(T)
        lead = [x for x in race_text(T) if "took the lead over" in x]
        text = f"{v[0]} {v[2] if len(v) > 2 else v[1]}" + (f" {lead[0]}" if lead else "")
    else:
        S = summaries(T)
        a = P[0][0]
        parts = []
        for _, b in P:
            w, l_ = (a, b) if S.loc[a].score >= S.loc[b].score else (b, a)
            parts.append(f"{w} over {l_} by {pct(S.loc[w].score, S.loc[l_].score):.0f}% "
                         f"({decided_by(S.loc[w], S.loc[l_])})")
        text = f"{ranking(T)} Against the reference, {a}: " + "; ".join(parts) + "."
    rb = T.get("log_run_bands")
    if rb is not None and len(rb):
        three = [(c, multi_hours(T, c, 3)) for c in dict.fromkeys(rb.call)]
        three = [(c, h) for c, h in three if h >= 0.5]
        if three:
            text += " " + "; ".join(f"{c} held three run frequencies at once for {h:.1f} hours" for c, h in three) + \
                    ", beyond 2BSIQ."
    return f"<b>From the logs.</b> {r.e(text)}"


def takeaways(T, ctx, c):
    """Log-based bullets for one station: against the reference, or (for the reference) against any log that
    outscored it."""
    p = ref_others(T)
    S = summaries(T)
    if S is None or c not in S.index:
        return []
    r = _fmt()
    out = []
    s = S.loc[c]
    if p and c in [p[0]] + p[1]:
        vs = [p[0]] if c != p[0] else [o for o in p[1] if S.loc[o].score > s.score]
        lb = T["log_bands"].set_index(["call", "band"])
        for o in vs:
            so = S.loc[o]
            dm = int(s.mults - so.mults)
            if dm <= -5:
                worst = sorted(((int(lb.loc[(o, b_), "mults"] - lb.loc[(c, b_), "mults"]), b_)
                                for b_ in ctx.meta["bands"] if (c, b_) in lb.index and (o, b_) in lb.index),
                               reverse=True)[:2]
                out.append(f"Multipliers: it finished {abs(dm)} behind {o}, most on " +
                           r.joinand([f"{b_} ({d} fewer)" for d, b_ in worst if d > 0]) +
                           ". Look at the log's multiplier list against the other station's for that band: the "
                           "missing ones are usually workable by search and pounce, or with a second radio between "
                           "CQs.")
            dp = int(s.points - so.points)
            if dp <= -100:
                why = (f"which made more of its QSOs with other continents ({so.pts_per_qso:.2f} points a QSO to "
                       f"{s.pts_per_qso:.2f})" if so.pts_per_qso > s.pts_per_qso + 0.03 else
                       f"mostly from {r.n(so.qsos - s.qsos)} more QSOs")
                out.append(f"QSO points: {r.n(abs(dp))} behind {o}, {why}.")
            h2c, h2o = multi_hours(T, c, 2), multi_hours(T, o, 2)
            if h2o - h2c >= 5:
                rb = T["log_run_bands"]
                x = rb[(rb.call == o) & (rb.bands_held >= 2)]
                rate = x.qsos.sum() / max(0.01, x.hours.sum())
                out.append(f"Two bands at once: {o} held two or more run frequencies for {h2o:.1f} hours, at "
                           f"{rate:.0f} QSOs an hour; {c} for {h2c:.1f}. Hours when two bands are open to the same "
                           f"place are where a second radio running (2BSIQ) adds the most.")
    if s.longest_off_hours >= 2:
        out.append(f"Its longest break was {s.longest_off_hours:.1f} hours from {when(s.longest_off_from)}"
                   + (f": at its average of {s.qsos_per_on_hour:.0f} QSOs an hour on the air, about "
                      f"{r.n(s.longest_off_hours * s.qsos_per_on_hour)} QSOs." if s.qsos_per_on_hour else "."))
    for kind, band, loud, soft, _ in signal_rows(T, ctx)[1]:
        if kind == "louder_fewer" and loud == c:
            out.append(f"On {band} it was louder in Europe than {soft} but logged fewer European QSOs there, because "
                       f"{soft} ran {band} longer: more hours running {band} while it is open to Europe would pay.")
    return out
