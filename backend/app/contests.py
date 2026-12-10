"""The contest calendar: which contests a day of RBN data belongs to, and which contests have all their data."""
import datetime as dt
import json
import pathlib

import storage

CAL_KEY = "calendar/contests.json"
BUNDLED = pathlib.Path(__file__).parent / "data" / "contests.json"
ANALYZED_MODES = {"CW", "RTTY", "MIXED"}
LOGS_ONLY_MODES = {"SSB"}   # compared from Cabrillo logs alone (logsonly.py): the RBN does not spot SSB
BAND_ORDER = ["160m", "80m", "40m", "30m", "20m", "17m", "15m", "12m", "10m", "6m"]


def _ts(s):
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))


def load():
    try:
        cal = storage.get_json(CAL_KEY)
    except Exception:
        cal = json.loads(BUNDLED.read_text())
    out = []
    for c in cal["contests"]:
        c = dict(c)
        c["start_dt"], c["end_dt"] = _ts(c["start"]), _ts(c["end"])
        out.append(c)
    return sorted(out, key=lambda c: c["start_dt"])


def validate(cal):
    """Problems in a calendar document (list of strings); empty when it is usable."""
    errs, ids = [], set()
    for i, c in enumerate(cal.get("contests", [])):
        where = f"contest {i} ({c.get('id', '?')})"
        for k in ("id", "name", "mode", "start", "end", "bands", "location"):
            if k not in c:
                errs.append(f"{where}: missing '{k}'")
        if c.get("id") in ids:
            errs.append(f"{where}: duplicate id")
        ids.add(c.get("id"))
        if c.get("mode") not in ANALYZED_MODES | {"SSB"}:
            errs.append(f"{where}: mode must be CW, RTTY, MIXED or SSB")
        if c.get("location") not in ("grid", "state", "section"):
            errs.append(f"{where}: location must be grid, state or section")
        try:
            if _ts(c["end"]) <= _ts(c["start"]):
                errs.append(f"{where}: end is not after start")
            if _ts(c["end"]) - _ts(c["start"]) > dt.timedelta(days=4):
                errs.append(f"{where}: longer than 4 days")
        except Exception:
            errs.append(f"{where}: start/end must look like 2026-11-28T00:00Z")
        if c.get("max_power", "low") not in ("low", "qrp"):
            errs.append(f"{where}: max_power must be low or qrp")
        for typ, ps in (c.get("multi_power") or {}).items():
            if typ not in ("ms", "m2", "mm") or not ps or any(p not in ("high", "low", "qrp") for p in ps):
                errs.append(f"{where}: multi_power must map ms/m2/mm to high/low/qrp lists")
        bad = [b for b in c.get("bands", []) if b not in BAND_ORDER]
        if bad:
            errs.append(f"{where}: unknown bands {bad}")
    return errs


def days(c):
    """UTC dates (YYYY-MM-DD) whose RBN daily files the contest needs."""
    d, last = c["start_dt"].date(), (c["end_dt"] - dt.timedelta(seconds=1)).date()
    out = []
    while d <= last:
        out.append(d.isoformat())
        d += dt.timedelta(days=1)
    return out


def for_day(day, cal=None):
    """Contests overlapping a UTC date."""
    cal = cal or load()
    return [c for c in cal if day in days(c)]


def available_days():
    return set(storage.list_prefixes("rbn/parquet/"))


def public(c, have=None):
    """Calendar entry as sent to the browser, with data status."""
    need = days(c)
    have = have if have is not None else available_days()
    missing = [d for d in need if d not in have]
    return {k: c.get(k) for k in ("id", "name", "mode", "start", "end", "bands", "exchange", "location", "source",
                                   "checked", "notes", "max_power", "multi_power")} | {
        "days": need, "missing_days": missing, "ready": not missing and c["mode"] in ANALYZED_MODES,
        "analyzed": c["mode"] in ANALYZED_MODES, "logs_only": c["mode"] in LOGS_ONLY_MODES,
        "public_logs": _public_logs(c["id"])}


def _public_logs(contest_id):
    import publiclogs
    return publiclogs.source(contest_id)


def get(contest_id):
    for c in load():
        if c["id"] == contest_id:
            return c
    raise KeyError(contest_id)
