"""Add past years to the contest calendar from each contest's date rule, so uploads of older RBN days are recognized.

    .venv/bin/python tools/history_calendar.py            # adds 2009 through 2026 where missing
    .venv/bin/python tools/history_calendar.py --check    # only reports what it would add

Entries already in calendar/contests.json are kept as they are (they were read from each year's announcement); only
missing ids are added, and the result is written to calendar/contests.json and backend/app/data/contests.json.

The rules (checked 2026-12-08 on the sponsors' pages listed in RULES) give the weekend and the UTC times. A "full
weekend" is a Saturday and Sunday both in the month, which is how the sponsors' own dates fall: the generator
reproduces every hand-checked 2026-2027 entry, and the past dates printed in the sponsors' archived rules (CQ WW 2009
and 2012, CQ WW RTTY 2009, CQ WPX SSB 2009, CQ 160 2010, ARRL 160 2009); tests/test_units.py pins these. Years before
a rule changed may differ: see NOTES and the methodology doc.

Fields other than the dates (bands, exchange, power categories) are copied from the contest's current entry, except
that CQ WW Multi-Single low power is left out before 2014, the year it was added (cqww.com/history.htm).
"""
import calendar
import datetime as dt
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
CAL = ROOT / "calendar" / "contests.json"
BUNDLED = ROOT / "backend" / "app" / "data" / "contests.json"
FIRST_YEAR = 2009
CHECKED = "2026-12-08"
SAT = 5


def saturdays(year, month):
    c = calendar.Calendar()
    return [d for d in c.itermonthdates(year, month) if d.month == month and d.weekday() == SAT]


def full_weekend(year, month, n):
    """Saturday of the nth full weekend (Saturday and Sunday both in the month); n = -1 for the last."""
    sats = [d for d in saturdays(year, month) if (d + dt.timedelta(days=1)).month == month]
    return sats[n - 1] if n > 0 else sats[n]


def nth_saturday(year, month, n):
    s = saturdays(year, month)
    return s[n - 1] if n > 0 else s[n]


def rtty_roundup(year, _month, _n):
    """First full weekend of January, but never on January 1."""
    return next(d for d in saturdays(year, 1) if d.day > 1 and (d + dt.timedelta(days=1)).month == 1)


# id prefix, template id (fields copied), name, mode, month, (weekday rule, n), start (day offset from the Saturday,
# hour), length in hours, rule text, source
RULES = [
    ("cqww-cw", "cqww-cw-2026", None, "CW", 11, (full_weekend, -1), (0, 0), 48,
     "last full weekend in November", "https://www.cqww.com/rules.htm"),
    ("cqww-ssb", "cqww-ssb-2026", None, "SSB", 10, (full_weekend, -1), (0, 0), 48,
     "last full weekend in October", "https://www.cqww.com/rules.htm"),
    ("cqww-rtty", "cqww-rtty-2026", None, "RTTY", 9, (full_weekend, -1), (0, 0), 48,
     "last full weekend in September", "https://www.cqwwrtty.com/rules.htm"),
    ("cqwpx-cw", "cqwpx-cw-2026", None, "CW", 5, (full_weekend, -1), (0, 0), 48,
     "last full weekend in May", "https://www.cqwpx.com/rules.htm"),
    ("cqwpx-ssb", "cqwpx-cw-2026", "CQ World-Wide WPX Contest, SSB", "SSB", 3, (full_weekend, -1), (0, 0), 48,
     "last full weekend in March", "https://www.cqwpx.com/rules.htm"),
    ("cqwpx-rtty", "cqwpx-rtty-2026", None, "RTTY", 2, (full_weekend, 2), (0, 0), 48,
     "second full weekend in February", "https://www.cqwpxrtty.com/rules.htm"),
    ("cq160-cw", "cq160-cw-2026", None, "CW", 1, (full_weekend, -1), (-1, 22), 48,
     "last full weekend in January, 2200Z Friday to 2200Z Sunday", "https://www.cq160.com/rules.htm"),
    ("arrldx-cw", "arrldx-cw-2026", None, "CW", 2, (full_weekend, 3), (0, 0), 48,
     "third full weekend in February", "https://www.arrl.org/arrl-dx"),
    ("arrldx-ssb", "arrldx-cw-2026", "ARRL International DX Contest, SSB", "SSB", 3, (full_weekend, 1), (0, 0), 48,
     "first full weekend in March", "https://www.arrl.org/arrl-dx"),
    ("iaru-hf", "iaru-hf-2026", None, "MIXED", 7, (full_weekend, 2), (0, 12), 24,
     "second full weekend of July, 1200Z Saturday to 1200Z Sunday", "https://www.arrl.org/iaru-hf-world-championship"),
    ("wae-cw", "wae-cw-2026", None, "CW", 8, (full_weekend, 2), (0, 0), 48,
     "second full weekend in August", "https://www.darc.de/der-club/referate/conteste/wae-dx-contest/en/wae-rules/"),
    ("wae-ssb", "wae-ssb-2026", None, "SSB", 9, (full_weekend, 2), (0, 0), 48,
     "second full weekend in September",
     "https://www.darc.de/der-club/referate/conteste/wae-dx-contest/en/wae-rules/"),
    ("wae-rtty", "wae-rtty-2026", None, "RTTY", 11, (full_weekend, 2), (0, 0), 48,
     "second full weekend in November", "https://www.darc.de/der-club/referate/conteste/wae-dx-contest/en/wae-rules/"),
    ("aadx-cw", "aadx-cw-2026", None, "CW", 6, (nth_saturday, 3), (0, 0), 48,
     "third Saturday in June", "https://www.jarl.org/English/4_Library/A-4-3_Contests/aadx_eng.html"),
    ("ss-cw", "ss-cw-2026", None, "CW", 11, (full_weekend, 1), (0, 21), 30,
     "first full weekend in November, 2100Z Saturday to 0300Z Monday", "https://www.arrl.org/sweepstakes"),
    ("ss-ssb", "ss-ssb-2026", None, "SSB", 11, (full_weekend, 3), (0, 21), 30,
     "third full weekend in November, 2100Z Saturday to 0300Z Monday", "https://www.arrl.org/sweepstakes"),
    ("arrl160", "arrl160-2026", None, "CW", 12, (full_weekend, 1), (-1, 22), 42,
     "first full weekend in December, 2200Z Friday to 1600Z Sunday", "https://www.arrl.org/160-meter"),
    ("arrl10", "arrl10-2026", None, "MIXED", 12, (full_weekend, 2), (0, 0), 48,
     "second full weekend of December", "https://www.arrl.org/10-meter"),
    ("rttyru", "rttyru-2027", None, "RTTY", 1, (rtty_roundup, 1), (0, 18), 30,
     "first full weekend of January but never on January 1, 1800Z Saturday to 2400Z Sunday",
     "https://www.arrl.org/rtty-roundup"),
    ("naqp-cw-{y}-01", "naqp-cw-2026-01", None, "CW", 1, (full_weekend, 2), (0, 18), 12,
     "second full weekend in January, 1800Z to 0600Z", "https://ncjweb.com/NAQP-Rules.pdf"),
    ("naqp-cw-{y}-08", "naqp-cw-2026-08", None, "CW", 8, (full_weekend, 1), (0, 18), 12,
     "first full weekend in August, 1800Z to 0600Z", "https://ncjweb.com/NAQP-Rules.pdf"),
    ("naqp-ssb-{y}-01", "naqp-cw-2026-01", "North American QSO Party, SSB (January)", "SSB", 1, (full_weekend, 3),
     (0, 18), 12, "third full weekend in January, 1800Z to 0600Z", "https://ncjweb.com/NAQP-Rules.pdf"),
    ("naqp-ssb-{y}-08", "naqp-cw-2026-08", "North American QSO Party, SSB (August)", "SSB", 8, (full_weekend, 3),
     (0, 18), 12, "third full weekend in August, 1800Z to 0600Z", "https://ncjweb.com/NAQP-Rules.pdf"),
    ("naqp-rtty-{y}-02", "naqp-rtty-2026-02", None, "RTTY", 2, (nth_saturday, -1), (0, 18), 12,
     "starts the last Saturday in February, 1800Z to 0600Z", "https://ncjweb.com/NAQP-Rules.pdf"),
    ("naqp-rtty-{y}-07", "naqp-rtty-2026-07", None, "RTTY", 7, (full_weekend, 3), (0, 18), 12,
     "third full weekend in July, 1800Z to 0600Z", "https://ncjweb.com/NAQP-Rules.pdf"),
    ("nyqp", "nyqp-2026", None, "MIXED", 10, (nth_saturday, 3), (0, 14), 12,
     "third Saturday in October, 1400Z for 12 hours",
     "https://nyqp.org/wordpress/wp-content/uploads/2026/09/2026-New-York-QSO-Party-Rules-v1.1-2026-09-25.pdf"),
]
# Rules known or likely to have been different in earlier years. The generated dates are still added (the weekend is
# what recognizes an upload), with this note.
NOTES = {
    "naqp-rtty-{y}-02": "February RTTY results start in 2003 (ncjweb.com/naqp-results).",
}


def entry(rule, year, templates):
    pid, tid, name, mode, month, (fn, n), (doff, hour), hours, text, source = rule
    sat = fn(year, month, n)
    start = dt.datetime.combine(sat + dt.timedelta(days=doff), dt.time(hour))
    end = start + dt.timedelta(hours=hours)
    cid = pid.format(y=year) if "{y}" in pid else f"{pid}-{year}"
    e = {k: v for k, v in templates[tid].items() if k not in ("id", "start", "end", "checked", "notes", "source")}
    e = {"id": cid, "name": name or e["name"], "mode": mode, "start": f"{start:%Y-%m-%dT%H:%MZ}",
         "end": f"{end:%Y-%m-%dT%H:%MZ}"} | {k: v for k, v in e.items() if k not in ("name", "mode")}
    if pid == "cqww-cw" or pid == "cqww-ssb":
        if year < 2014:
            e.pop("multi_power", None)
    if mode == "SSB":
        e.pop("multi_power", None)
    note = f"Date from the rule ({text}); generated by tools/history_calendar.py."
    if pid in NOTES:
        note += " " + NOTES[pid]
    if templates[tid].get("max_power"):
        note += " Low power only (100 W)."
    e.update(source=source, checked=CHECKED, notes=note)
    return e


def generate(cal, last_year=2026):
    templates = {c["id"]: c for c in cal["contests"]}
    have = set(templates)
    new = []
    for rule in RULES:
        for year in range(FIRST_YEAR, last_year + 1):
            e = entry(rule, year, templates)
            if e["id"] not in have:
                new.append(e)
    return new


def dump(cal):
    """The calendar's own layout: one contest per line, so it stays easy to read and edit by hand."""
    head = {k: v for k, v in cal.items() if k != "contests"}
    lines = [f"  {json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}," for k, v in head.items()]
    rows = [f"    {json.dumps(c, ensure_ascii=False)}" for c in cal["contests"]]
    return "{\n" + "\n".join(lines) + '\n  "contests": [\n' + ",\n".join(rows) + "\n  ]\n}\n"


def main(check=False):
    cal = json.loads(CAL.read_text())
    new = generate(cal)
    print(f"{len(new)} entries to add ({FIRST_YEAR} to 2026)")
    if check:
        for e in new[:10]:
            print(" ", e["id"], e["start"], e["end"])
        return
    cal["contests"] = sorted(cal["contests"] + new, key=lambda c: (c["start"], c["id"]))
    cal["version"] = CHECKED.replace("-", ".")
    text = dump(cal)
    CAL.write_text(text)
    BUNDLED.write_text(text)
    print(f"wrote {CAL} and {BUNDLED}: {len(cal['contests'])} contests")


if __name__ == "__main__":
    main("--check" in sys.argv)
