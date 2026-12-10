"""Report text for what the logs show (section 4's log subsection, a short-version bullet and takeaways).

Every sentence is generated from the tables logstats.analyze adds; nothing is written by hand for a particular
contest or station. Sentences compare the first two stations (in entry order) whose logs could be scored.
"""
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


def pair(T):
    import charts
    return charts.log_pair(T)


def run_hours(T, call, band=None):
    """Hours with running QSOs (10-minute slots), on a band or all bands."""
    a = T["log_activity"]
    a = a[(a.call == call) & (a.kind == "run")]
    if band:
        a = a[a.band == band]
    return a.slot.nunique() / 6


def verdict(T):
    """Sentences on who won and why, for a scored pair; [] otherwise."""
    p = pair(T)
    if not p:
        return []
    S = summaries(T)
    a, b = p
    sa, sb = S.loc[a], S.loc[b]
    w, l_ = (a, b) if sa.score >= sb.score else (b, a)
    sw, sl = S.loc[w], S.loc[l_]
    r = _fmt()
    out = [f"{w} finished {r.n(sw.score - sl.score)} points ({pct(sw.score, sl.score):.1f}%) ahead of {l_}, "
           f"{r.n(sw.score)} to {r.n(sl.score)} as rescored here."]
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
    if dm_ >= 5:
        worth = sm.qsos / sm.mults
        rate = sm.qsos_per_on_hour
        out.append(f"For {m_lead} one more multiplier was worth as much as {worth:.1f} more QSOs (its QSOs divided by "
                   f"its multipliers), so its {dm_} extra multipliers were worth about {r.n(dm_ * worth)} QSOs"
                   + (f", or {dm_ * worth / rate:.1f} hours at its average of {rate:.0f} QSOs an hour on the air."
                      if rate else "."))
    return out


def race_text(T):
    p = pair(T)
    rc = T.get("log_race")
    if not p or rc is None:
        return []
    a, b = p
    r = _fmt()
    ch = logstats.lead_changes(rc, a, b)
    x = rc[rc.call == a].set_index("time").score - rc[rc.call == b].set_index("time").score
    final = a if x.iloc[-1] >= 0 else b
    other = b if final == a else a
    out = []
    behind = -x if final == a else x
    if behind.max() > 0:
        t = behind.idxmax()
        txt = (f"{other} led by as much as {r.n(behind.max())} points, at {when(t)}")
        q = T["log_qsos"]
        offs = logstats.off_periods(q[q.station == final], pd.Timestamp(rc.time.min()) - pd.Timedelta(minutes=10),
                                    rc.time.max())
        during = [o for o in offs if o[0] <= t <= o[1] + pd.Timedelta(hours=1)]
        if during:
            o = during[0]
            txt += f", {'during' if t <= o[1] else 'just after'} {final}'s {o[2]:.1f}-hour break from {when(o[0])}"
        out.append(txt + ".")
        last = [c for c in ch if c[1] == final]
        if last:
            out.append(f"{final} took the lead for good at {when(last[-1][0])}, "
                       f"{(rc.time.max() - last[-1][0]).total_seconds() / 3600:.1f} hours before the end.")
    else:
        out.append(f"{final} led all the way.")
    S = summaries(T)
    sa, sb = S.loc[a], S.loc[b]
    def off(x):
        return "none" if x.off_hours == 0 else f"{x.off_hours:.1f} hours"
    out.append(f"Off the air (an hour or more with no QSO): {a} {off(sa)}"
               + (f", the longest {sa.longest_off_hours:.1f} hours from {when(sa.longest_off_from)}"
                  if sa.longest_off_hours >= 1.5 else "")
               + f"; {b} {off(sb)}"
               + (f", the longest {sb.longest_off_hours:.1f} hours from {when(sb.longest_off_from)}"
                  if sb.longest_off_hours >= 1.5 else "")
               + f". On the air, {a} averaged {sa.qsos_per_on_hour:.0f} QSOs an hour and {b} "
                 f"{sb.qsos_per_on_hour:.0f}.")
    return out


def gap_text(T, bands):
    """Where the multiplier and QSO-point differences came from, by band and type."""
    p = pair(T)
    if not p:
        return []
    a, b = p
    lb = T["log_bands"].set_index(["call", "band"])
    mt = [m for m in ("zone", "country", "qth") if f"mult_{m}" in lb]
    r = _fmt()
    out = []
    S = summaries(T)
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
            out.append(f"{w}'s {abs(dm)} extra multipliers came mostly on " + r.joinand(
                [f"{band} (+{tot}: " + ", ".join(mlab(v, m) for m, v in d.items() if v)
                 + ")" for tot, band, d in parts[:3]]) + "; over all bands, " +
                ", ".join(mlab(v, m) for m, v in types.items()) + ".")
    q = T["log_qsos"]
    ok = q[~q.dupe]
    pv = ok.pivot_table(index=["band", "continent"], columns="station", values="pts", aggfunc="sum").fillna(0)
    if a in pv and b in pv:
        d = (pv[a] - pv[b])
        big = d[abs(d) >= 100]
        big = big.reindex(big.abs().sort_values(ascending=False).index)[:4]
        if len(big):
            names = {"EU": "European", "NA": "North American", "AS": "Asian", "SA": "South American",
                     "AF": "African", "OC": "Oceanian"}
            out.append("The biggest differences in QSO points: " + r.joinand([
                f"{r.n(abs(v))} more from {names.get(cont, cont)} QSOs on {band} for {a if v > 0 else b}"
                for (band, cont), v in big.items()]) + ".")
    return out


def signal_rows(T, ctx):
    """Per band: the other station's EU dB against the reference and each station's European QSOs and hours running.
    Returns (rows, sentences)."""
    p = pair(T)
    if not p or not ctx.eu:
        return [], []
    a, b = p
    lb = T["log_bands"].set_index(["call", "band"])
    r = _fmt()
    rows, notes = [], []
    for band in ctx.meta["bands"]:
        if (a, band) not in lb.index or (b, band) not in lb.index:
            continue
        _, eff = ctx.effects(band, "EU")
        d = (eff[b][0] - eff[a][0], max(eff[a][1], eff[b][1])) if a in eff and b in eff else None
        ea, eb = int(lb.loc[(a, band), "qsos_EU"]), int(lb.loc[(b, band), "qsos_EU"])
        ha, hb = run_hours(T, a, band), run_hours(T, b, band)
        rows.append([band, r.db(d[0]).replace(" dB", "") if d else "–", r.n(ea), r.n(eb), f"{ha:.1f}", f"{hb:.1f}"])
        if d and abs(d[0]) >= max(1.0, 2 * d[1]) and max(ea, eb) >= 40:
            loud, soft = (b, a) if d[0] > 0 else (a, b)
            el, es = (eb, ea) if loud == b else (ea, eb)
            hl, hs = (hb, ha) if loud == b else (ha, hb)
            if es > 1.15 * el:
                notes.append(("louder_fewer", band, loud, soft, f"On {band} {loud} was {abs(d[0]):.1f} dB louder in Europe, yet {soft} logged "
                             f"{r.n(es)} European QSOs there to {loud}'s {r.n(el)}: {soft} ran {band} for "
                             f"{hs:.1f} hours to {loud}'s {hl:.1f}. Being on the band, calling CQ while it is open to "
                             f"Europe, beat the stronger signal."))
            elif el > 1.15 * es:
                notes.append(("louder_more", band, loud, soft, f"On {band} {loud} was {abs(d[0]):.1f} dB louder in Europe and logged {r.n(el)} European "
                             f"QSOs there to {soft}'s {r.n(es)} (running {hl:.1f} hours to {hs:.1f}): the signal "
                             f"advantage showed up in the log."))
    return rows, notes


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
    p = pair(T)
    if p and len(out) >= 2:
        a, b = p
        q = T["log_qsos"]
        sp = q[(~q.dupe) & (q.run == False)]  # noqa: E712
        ty = [m for m in ("zone", "country", "qth") if f"new_{m}" in sp]
        d = {m: int(sp[sp.station == a][f"new_{m}"].sum() - sp[sp.station == b][f"new_{m}"].sum()) for m in ty}
        diff = int(S.loc[a].sp_mults - S.loc[b].sp_mults)
        if abs(diff) >= 10:
            w = a if diff > 0 else b
            out.append(f"Search and pounce found {abs(diff)} more multipliers for {w} ("
                       + ", ".join(mlab(v if w == a else -v, m) for m, v in d.items())
                       + "): time spent tuning for new ones, often on a second radio between CQs.")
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
    return (["Station", "Hours on", "Hours off", "QSOs per hour on", "Run QSOs", "S&P QSOs", "Mults running",
             "Mults S&P"], rows)


def short_bullet(T):
    v = verdict(T)
    rc = race_text(T)
    if not v:
        return None
    r = _fmt()
    lead = [x for x in rc if "took the lead for good" in x]
    return f"<b>From the logs.</b> {r.e(v[0])} {r.e(v[2] if len(v) > 2 else v[1])}" + (
        f" {r.e(lead[0])}" if lead else "")


def takeaways(T, ctx, c):
    """Log-based bullets for one station."""
    p = pair(T)
    S = summaries(T)
    if S is None or c not in S.index:
        return []
    r = _fmt()
    out = []
    s = S.loc[c]
    if p and c in p:
        o = p[1] if c == p[0] else p[0]
        so = S.loc[o]
        dm = int(s.mults - so.mults)
        if dm <= -5:
            lb = T["log_bands"].set_index(["call", "band"])
            worst = sorted(((int(lb.loc[(o, b_), "mults"] - lb.loc[(c, b_), "mults"]), b_) for b_ in ctx.meta["bands"]
                            if (c, b_) in lb.index and (o, b_) in lb.index), reverse=True)[:2]
            out.append(f"Multipliers: it finished {abs(dm)} behind {o}, most on " +
                       r.joinand([f"{b_} ({d} fewer)" for d, b_ in worst if d > 0]) +
                       ". Look at the log's multiplier list against the other station's for that band: the missing "
                       "ones are usually workable by search and pounce, or with a second radio between CQs.")
        dp = int(s.points - so.points)
        if dp <= -100:
            out.append(f"QSO points: {abs(dp)} behind {o}, which made more of its QSOs with other continents "
                       f"({so.pts_per_qso:.2f} points a QSO to {s.pts_per_qso:.2f}).")
    if s.longest_off_hours >= 2:
        out.append(f"Its longest break was {s.longest_off_hours:.1f} hours from {when(s.longest_off_from)}"
                   + (f": at its average of {s.qsos_per_on_hour:.0f} QSOs an hour on the air, about "
                      f"{r.n(s.longest_off_hours * s.qsos_per_on_hour)} QSOs." if s.qsos_per_on_hour else "."))
    for kind, band, loud, soft, _ in signal_rows(T, ctx)[1]:
        if kind == "louder_fewer" and loud == c:
            out.append(f"On {band} it was louder in Europe than {soft} but logged fewer European QSOs there, because "
                       f"{soft} ran {band} longer: more hours running {band} while it is open to Europe would pay.")
    return out
