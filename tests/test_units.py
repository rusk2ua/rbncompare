"""Unit tests: positions, Cabrillo reading, the calendar, quotas and request validation."""
import datetime as dt
import json
import pathlib

import pytest

import api
import cabrillo
import contests
import db
import places
import storage

ROOT = pathlib.Path(__file__).resolve().parents[1]


def test_grid_centers():
    assert places.grid_to_latlon("DM42MM") == (32.5208, -110.9583)
    assert places.grid_to_latlon("FN42") == (42.5, -71.0)
    assert places.grid_to_latlon("ZZ99") is None


def test_sections_match_arrl_list():
    # 85 sections per https://contests.arrl.org/contestmultipliers.php?a=wve (checked 2026-12-05)
    assert len(places.SECTIONS) == 85
    for s in ["EMA", "NLI", "WCF", "SCV", "GH", "ONE", "ONN", "ONS", "TER", "MDC", "PAC"]:
        assert s in places.SECTIONS


def test_resolve():
    assert places.resolve("state", "nm")[0] == 34.4
    assert places.resolve("section", "WNY")[2].startswith("Western New York")
    assert places.resolve("grid", "nope")[0] is None
    assert places.resolve("none", "")[0] is None


def test_cabrillo_sample():
    lg = cabrillo.parse((ROOT / "tests/data/sample.log").read_bytes())
    assert lg["call"] == "K2XYZ"
    assert lg["category"] == {"type": "sosb", "band": "15m", "power": "high"}
    assert lg["position"]["section"] == "WNY" and lg["position"]["grid"] == "FN12"
    assert list(lg["qsos"].band) == ["15m"] * 3


def test_cabrillo_rejects_non_logs():
    with pytest.raises(cabrillo.CabrilloError):
        cabrillo.parse(b"hello")


def test_calendar_is_valid_and_bundled_copy_matches():
    cal = json.loads((ROOT / "calendar/contests.json").read_text())
    assert contests.validate(cal) == []
    assert (ROOT / "backend/app/data/contests.json").read_text() == (ROOT / "calendar/contests.json").read_text()


def full_weekend(year, month, n, last=False):
    """Saturday of the n-th (or last) weekend whose Saturday and Sunday are both in the month."""
    sats = [dt.date(year, month, d) for d in range(1, 32) if _ok(year, month, d) and dt.date(year, month, d).weekday() == 5
            and _ok(year, month, d + 1)]
    return sats[-1] if last else sats[n - 1]


def _ok(y, m, d):
    try:
        dt.date(y, m, d)
        return True
    except ValueError:
        return False


@pytest.mark.parametrize("cid,rule", [
    ("cqww-cw-2026", ("last", 11)), ("cqww-rtty-2026", ("last", 9)), ("cqww-ssb-2026", ("last", 10)),
    ("cqwpx-cw-2026", ("last", 5)), ("arrldx-cw-2026", (3, 2)), ("iaru-hf-2026", (2, 7)),
    ("wae-cw-2026", (2, 8)), ("wae-rtty-2026", (2, 11)), ("arrl10-2026", (2, 12))])
def test_rule_based_dates(cid, rule):
    """Dates written into the calendar agree with each sponsor's 'n-th full weekend' rule."""
    c = contests.get(cid)
    n, month = rule
    sat = full_weekend(2026, month, 1, last=True) if n == "last" else full_weekend(2026, month, n)
    assert c["start_dt"].date() == sat


def test_ss_and_160_dates():
    sat = full_weekend(2026, 11, 1)
    assert contests.get("ss-cw-2026")["start_dt"] == dt.datetime(sat.year, 11, sat.day, 21, tzinfo=dt.timezone.utc)
    sat = full_weekend(2026, 12, 1)   # ARRL 160 starts 2200Z on the Friday before
    assert contests.get("arrl160-2026")["start_dt"].date() == sat - dt.timedelta(days=1)


def test_days_and_lookup():
    c = contests.get("cqww-cw-2026")
    assert contests.days(c) == ["2026-11-28", "2026-11-29"]
    ids = [x["id"] for x in contests.for_day("2026-10-17")]
    assert "nyqp-2026" in ids and "stew-2026-10" in ids
    assert contests.days(contests.get("nyqp-2026")) == ["2026-10-17", "2026-10-18"]


def test_quota():
    for _ in range(db.LIMITS["rbn"]):
        db.take("u-test", "rbn")
    with pytest.raises(db.QuotaExceeded):
        db.take("u-test", "rbn")


def ev(method, path, route=None, body=None, sub="u1", params=None):
    return {"routeKey": f"{method} {route or path}", "requestContext": {"http": {"method": method},
            "authorizer": {"jwt": {"claims": {"sub": sub}}}}, "body": json.dumps(body) if body else None,
            "pathParameters": params or {}}


def test_api_requires_sign_in():
    e = ev("GET", "/api/me")
    e["requestContext"]["authorizer"] = {}
    assert api.handle(e)["statusCode"] == 401


@pytest.mark.parametrize("call,ok", [("K2XYZ", True), ("K2XYZ/7", True), ("VP2E/K2XYZ", True), ("K2", False),
                                     ("ABC", False), ("K2XYZ;", False)])
def test_call_validation(call, ok):
    assert bool(api.CALL_RE.match(call)) and 3 <= len(call) <= 15 if ok else not (
        api.CALL_RE.match(call) and 3 <= len(call) <= 15)


def test_ssb_job_needs_a_log_for_every_station():
    """SSB contests are compared from the logs alone (the RBN doesn't spot SSB): a station without a log is refused,
    whatever RBN data is on file."""
    r = api.handle(ev("POST", "/api/jobs", body={"contest": "cqww-ssb-2026", "formats": ["pdf"], "stations": [
        {"call": "K2XYZ", "category": {"type": "soab"}, "position": {"kind": "none"}}]}))
    assert r["statusCode"] == 400 and "Cabrillo log for K2XYZ" in r["body"] and "SSB" in r["body"]


def test_ssb_contests_are_listed_as_logs_only():
    import contests
    pub = contests.public(contests.get("cqww-ssb-2025"))
    assert pub["logs_only"] and not pub["analyzed"] and not pub["ready"]
    assert not contests.public(contests.get("cqww-cw-2025"))["logs_only"]
    b = json.loads(api.handle(ev("GET", "/api/contests"))["body"])
    assert any(c["id"] == "cqww-ssb-2025" and c["logs_only"] for c in b["contests"])


SSB_POOL = [("DL{}AA", 14), ("G{}AB", 14), ("F{}AC", 14), ("I{}AD", 15), ("JA{}AE", 25), ("PY{}AF", 11),
            ("VK{}AG", 30), ("ZS{}AH", 38), ("EA{}AI", 14), ("OH{}AJ", 15), ("W{}AK", 5), ("VE{}AL", 4)]


def _ssb_log(call, zone, every, start_h=0, hours=40, sp_every=7):
    """A made-up CQ WW SSB 2025 log: running on a fixed frequency every `every` minutes, rotating 20/15/40 m by hour,
    with a search-and-pounce QSO (new frequency) every `sp_every` QSOs."""
    import datetime as dtm
    lines = ["START-OF-LOG: 3.0", "CONTEST: CQ-WW-SSB", f"CALLSIGN: {call}", "CATEGORY-OPERATOR: SINGLE-OP",
             "CATEGORY-BAND: ALL", "CATEGORY-POWER: HIGH", "CATEGORY-MODE: SSB"]
    t0 = dtm.datetime(2025, 10, 25, start_h)
    base = {"20m": 14250, "15m": 21300, "40m": 7150}
    bands = list(base)
    for i in range(int(hours * 60 / every)):
        t = t0 + dtm.timedelta(minutes=i * every)
        b = bands[(t.hour // 4) % 3]
        f = base[b] + (3 + i % 40 if i % sp_every == 0 else 0)
        pre, z = SSB_POOL[i % len(SSB_POOL)]
        lines.append(f"QSO: {f} PH {t:%Y-%m-%d %H%M} {call:<13} 59 {zone:02d}     {pre.format(i // len(SSB_POOL) % 10)}"
                     f"{chr(65 + i // 120 % 26)}  59 {z:02d}")
    return "\n".join(lines + ["END-OF-LOG:"]) + "\n"


def _ssb_stations():
    import cabrillo
    out = []
    for call, zone, every in (("K2XYZ", 5, 2), ("N2XYZ", 5, 3)):
        lg = cabrillo.parse(_ssb_log(call, zone, every))
        out.append({"call": call, "category": lg["category"], "lat": None, "lon": None, "position": "",
                    "log": lg["qsos"], "log_header": lg["header"]})
    return out


def test_logs_only_report_from_ssb_logs(tmp_path):
    """An SSB comparison is built from the logs: rescored, raced and compared, with only the log figures and nothing
    that needs the RBN."""
    import charts
    import contests
    import logsonly
    import outputs
    import report
    r = logsonly.run(contests.get("cqww-ssb-2025"), _ssb_stations())
    T, meta = r["tables"], r["meta"]
    assert meta["logs_only"] and meta["calls"] == ["K2XYZ", "N2XYZ"] and meta["reference"] == "K2XYZ"
    assert set(T["log_summary"].score.notna()) == {True}
    figs = charts.all_charts(T, meta)
    assert set(figs) <= set(charts.LOG_CHARTS) and "score_race" in figs
    blocks = report.build(T, meta, figs)
    heads = [b[1] for b in blocks if b[0] == "h2"]
    assert heads[:4] == ["Short version", "1. Stations", "2. What the logs show", "3. What each station can take away"]
    text = json.dumps([b[1:] for b in blocks], default=str)
    assert "spot SSB" in text and "K2XYZ scored 99,000 points (61.8%) more than N2XYZ in the logs" in text
    assert "CQ WW rules: 3 points for a QSO with another continent" in text
    assert "skimmer" not in text.lower() and "dB" not in text
    # Scores are context, not a challenge to the published results: one short note, no rescoring discussion.
    assert not any(w in text.lower() for w in ("rescor", "claimed", "log checking", "finishing order"))
    assert "published results, which are final" in text
    out = outputs.build(r, ["html", "pdf", "xlsx", "csv", "png"], tmp_path, "t")
    assert all(p.exists() and p.stat().st_size for p in out.values())
    page = out["html"].read_text()
    assert "Log comparison" in page and "Cabrillo logs" in page and "data-kind='race'" in page
    import zipfile
    readme = zipfile.ZipFile(out["csv"]).read("README.txt").decode()
    assert "Cabrillo logs" in readme and "Reverse Beacon" not in readme


def test_logs_only_job_runs_without_the_rbn(monkeypatch):
    """Through the API and worker: an SSB job with a log for each station runs without reading any RBN data, and its
    summary and usage record say logs only."""
    import rbndata
    import usage
    for f in ("spots", "floors", "conditions", "skimmers", "geomag", "variants"):
        monkeypatch.setattr(rbndata, f, lambda *a, **k: (_ for _ in ()).throw(AssertionError("RBN read")))
    recs = []
    monkeypatch.setattr(usage, "save", lambda kind, rec: recs.append((kind, rec)))
    sub = "logs-only-user"
    stations = []
    for call, every in (("K2XYZ", 2), ("N2XYZ", 3)):
        r = api.handle(ev("POST", "/api/uploads/cabrillo", body={"filename": f"{call}.log", "size": 1000}, sub=sub))
        up = json.loads(r["body"])
        storage.put_bytes(f"users/{sub}/cabrillo/{up['id']}.log", _ssb_log(call, 5, every).encode())
        stations.append({"call": call, "category": {"type": "soab"}, "position": {"kind": "none"},
                         "cabrillo": up["id"]})
    r = api.handle(ev("POST", "/api/jobs", sub=sub, body={"contest": "cqww-ssb-2025", "stations": stations,
                                                          "formats": ["pdf", "html"]}))
    assert r["statusCode"] == 200, r["body"]
    jid = json.loads(r["body"])["id"]
    job = json.loads(api.handle(ev("GET", "/api/jobs/{id}", params={"id": jid}, sub=sub))["body"])
    assert job["status"] == "done", job
    assert job["summary"]["logs_only"] and job["summary"]["logs"] == ["K2XYZ", "N2XYZ"] and job["summary"]["qsos"]
    assert {"pdf", "html"} <= set(job["downloads"])
    rec = dict(recs)["analysis"]
    assert rec["logsOnly"] and rec["logs"] == 2 and rec["qsos"] == 2000 and "spots" not in rec
    api.handle(ev("DELETE", "/api/jobs/{id}", params={"id": jid}, sub=sub))


def test_position_precedence_grid_then_section_then_state():
    """Grid square beats ARRL section beats state, whether entered or read from the log."""
    b = places.best({"grid": "", "kind": "state", "value": "PA"}, {"section": "WPA", "state": "PA"})
    assert (b["kind"], b["value"], b["source"]) == ("section", "WPA", "log")
    assert "more precise than the PA entered" in b["note"] and b["label"].endswith("(from the log)")
    b = places.best({"grid": "", "kind": "state", "value": "PA"}, {"grid": "FN20", "section": "EPA"})
    assert (b["kind"], b["value"], b["source"]) == ("grid", "FN20", "log")
    b = places.best({"grid": "en90", "kind": "state", "value": "PA"}, {"grid": "FN20"})
    assert (b["kind"], b["value"], b["source"]) == ("grid", "EN90", "form") and b["note"] == ""
    b = places.best({"kind": "state", "value": "ON"}, {})
    assert (b["kind"], b["source"]) == ("state", "form")
    assert places.best({}, {})["kind"] == "none"
    with pytest.raises(ValueError):
        places.best({"grid": "FN1"}, {})


def test_grid_accepted_in_any_contest_and_log_location_used():
    c = contests.get("cqww-cw-2026")
    s = api._station({"call": "K2XYZ", "category": {"type": "soab"},
                      "position": {"grid": "FN12", "kind": "state", "value": "NY"}}, c, "u1")
    assert s["position"] == {"kind": "grid", "value": "FN12", "source": "form"}
    storage.put_bytes("users/u1/cabrillo/" + "c" * 32 + ".log", (ROOT / "tests/data/sample.log").read_bytes())
    s = api._station({"call": "K2XYZ", "category": {"type": "soab"}, "position": {"kind": "state", "value": "NY"},
                      "cabrillo": "c" * 32}, c, "u1")
    assert s["position"] == {"kind": "grid", "value": "FN12", "source": "log"}
    assert s["position_label"] == "grid FN12 (from the log)" and "more precise than the NY entered" in s["position_note"]
    with pytest.raises(api.HttpError):
        api._station({"call": "K2XYZ", "category": {"type": "soab"}, "position": {"grid": "XYZ"}}, c, "u1")


def test_extension_rules(monkeypatch):
    """3 extra analyses a day on request, at most 5 days in a row; other quotas unchanged."""
    import datetime as _dt
    user = "u-ext"
    base = db.LIMITS["jobs"]
    days = [_dt.datetime(2026, 12, d, 12, tzinfo=_dt.UTC) for d in range(1, 9)]

    class Clock(_dt.datetime):
        now_value = days[0]

        @classmethod
        def now(cls, tz=None):
            return cls.now_value

    monkeypatch.setattr(db.dt, "datetime", Clock)
    granted = []
    for d in days[:7]:
        Clock.now_value = d
        try:
            db.grant_extension(user)
            granted.append(d.day)
        except db.ExtensionRefused:
            pass
        if d.day in granted:
            assert db.limit(user, "jobs") == base + db.EXTENSION_JOBS
            assert db.limit(user, "rbn") == db.LIMITS["rbn"] and db.limit(user, "cab") == db.LIMITS["cab"]
            with pytest.raises(db.ExtensionRefused):
                db.grant_extension(user)   # once a day
    assert granted == [1, 2, 3, 4, 5, 7]   # day 6 refused after five in a row; the run restarts on day 7


def test_extension_lets_more_jobs_through():
    user = "u-ext2"
    for _ in range(db.LIMITS["jobs"]):
        db.take(user, "jobs")
    with pytest.raises(db.QuotaExceeded):
        db.take(user, "jobs")
    db.grant_extension(user)
    for _ in range(db.EXTENSION_JOBS):
        db.take(user, "jobs")
    with pytest.raises(db.QuotaExceeded):
        db.take(user, "jobs")


def test_extension_endpoint():
    s1 = json.loads(api.handle(ev("POST", "/api/quota/extension", sub="u-ext3"))["body"])
    assert s1["extension"]["granted_today"] and s1["limits"]["jobs"] == db.LIMITS["jobs"] + db.EXTENSION_JOBS
    r = api.handle(ev("POST", "/api/quota/extension", sub="u-ext3"))
    assert r["statusCode"] == 429


def test_single_band_without_band_is_accepted():
    c = contests.get("cqww-cw-2026")
    s = api._station({"call": "K2XYZ", "category": {"type": "sosb", "band": None}, "position": {"kind": "none"}},
                     c, "u1")
    assert s["category"] == {"type": "sosb", "band": None, "power": "high"}


def test_comparisons_say_weaker_not_quieter():
    import narrative
    import report
    assert report.compare("A", "B", -2.0, 0.2) == "A was 2.0 dB weaker than B"
    assert narrative._cmp(-2.0, 0.2, "A", "B") == "A was 2.0 dB weaker than B"
    assert report.compare("A", "B", 2.0, 0.2) == "A was 2.0 dB louder than B"


def _invite(body, ip="198.51.100.7"):
    e = {"routeKey": "POST /api/invite-requests", "body": json.dumps(body),
         "requestContext": {"http": {"method": "POST", "sourceIp": ip}}}   # no authorizer: anyone may ask
    r = api.handle(e)
    return r["statusCode"], json.loads(r["body"])


@pytest.fixture
def fresh_db(monkeypatch):
    monkeypatch.setattr(db, "_mem", {})
    sent = []
    import invites
    monkeypatch.setattr(invites, "_notify", sent.append)
    monkeypatch.setattr("usage.save", lambda *a, **k: None)
    return sent


def _stored():
    return [v for (pk, _), v in db._mem.items() if pk == "INVREQ"]


def test_invite_request_is_stored_and_sent_to_admins(fresh_db):
    s, j = _invite({"email": " K2XYZ@Example.com ", "call": "k2xyz", "note": "CQWW\nfan", "elapsed": 20})
    assert s == 200 and "request has been sent" in j["message"]
    (r,) = _stored()
    assert (r["email"], r["call"], r["note"]) == ("k2xyz@example.com", "K2XYZ", "CQWW fan")
    assert r["ip"] != "198.51.100.7" and r["expires"] > 0
    assert [x["email"] for x in fresh_db] == ["k2xyz@example.com"]


def test_invite_request_validation(fresh_db):
    assert _invite({"email": "not-an-address", "call": "K2XYZ", "elapsed": 20})[0] == 400
    assert _invite({"email": "a@b.com", "call": "HELLO", "elapsed": 20})[0] == 400
    assert _invite({"email": "a@b.com, c@d.com", "call": "K2XYZ", "elapsed": 20})[0] == 400
    assert not _stored() and not fresh_db


def test_invite_request_bots_and_repeats_get_the_same_answer(fresh_db):
    ok = {"email": "k2xyz@example.com", "call": "K2XYZ", "elapsed": 20}
    assert _invite(dict(ok, website="http://spam"))[0] == 200     # hidden field filled in
    assert _invite(dict(ok, elapsed=0.5))[0] == 200               # sent faster than a person types
    assert not _stored()
    assert _invite(ok)[0] == 200 and _invite(ok, ip="203.0.113.9")[0] == 200   # same address again this week
    assert len(_stored()) == 1 and len(fresh_db) == 1


def test_invite_request_limits(fresh_db):
    for i in range(3):
        assert _invite({"email": f"n{i}@example.com", "call": "K2XYZ", "elapsed": 9})[0] == 200
    s, j = _invite({"email": "n9@example.com", "call": "K2XYZ", "elapsed": 9})
    assert s == 429 and "this network" in j["error"]
    import invites
    for i in range(invites.PER_DAY - 3):
        _invite({"email": f"m{i}@example.com", "call": "K2XYZ", "elapsed": 9}, ip=f"192.0.2.{i}")
    s, j = _invite({"email": "last@example.com", "call": "K2XYZ", "elapsed": 9}, ip="192.0.2.250")
    assert s == 429 and len(_stored()) == invites.PER_DAY


def test_hour_ranges():
    import pandas as pd
    import report
    h = [pd.Timestamp("2026-11-28 03:00") + pd.Timedelta(hours=i) for i in (0, 1, 2, 5, 23)]
    assert report.hour_ranges(h) == "Sat 0300Z–0600Z, Sat 0800Z–0900Z, Sun 0200Z–0300Z"
    many = [pd.Timestamp("2026-11-28 00:00") + pd.Timedelta(hours=2 * i) for i in range(6)]
    assert report.hour_ranges(many, limit=2).endswith(" and others")


def test_power_categories():
    """High power (1500 W) unless a single op is entered as low power (100 W) or QRP (5 W); NAQP is low only."""
    import analysis
    assert analysis.POWER_WATTS == {"high": 1500, "low": 100, "qrp": 5}
    assert analysis.power_of({"type": "soab"}) == "high"
    assert analysis.power_of({"type": "sosb", "power": "qrp"}) == "qrp"
    cqww = contests.get("cqww-cw-2026")
    assert analysis.power_of({"type": "m2", "power": "low"}, cqww) == "high"    # CQ WW M/2: high power only
    naqp = contests.get("naqp-cw-2026-08")
    assert naqp["max_power"] == "low"
    assert analysis.power_of({"type": "soab", "power": "high"}, naqp) == "low"
    assert analysis.power_of({"type": "soab", "power": "qrp"}, naqp) == "qrp"
    assert analysis.category_label({"type": "soab", "power": "low"}) == "Single op, all band, low power"
    assert analysis.category_label({"type": "soab", "power": "high"}) == "Single op, all band"


def test_cabrillo_power():
    head = {"CATEGORY-OPERATOR": "SINGLE-OP", "CATEGORY-BAND": "ALL"}
    assert cabrillo.category(head | {"CATEGORY-POWER": "LOW"})["power"] == "low"
    assert cabrillo.category(head | {"CATEGORY-POWER": "QRP", "CATEGORY-BAND": "20M"}) == \
        {"type": "sosb", "band": "20m", "power": "qrp"}
    assert cabrillo.category(head)["power"] == "high"


def test_job_station_power():
    c = contests.get("cqww-cw-2026")
    s = api._station({"call": "K2XYZ", "category": {"type": "soab", "power": "qrp"}}, c, "u1")
    assert s["category"]["power"] == "qrp"
    s = api._station({"call": "K2XYZ", "category": {"type": "mm", "power": "low"}}, c, "u1")
    assert s["category"]["power"] == "high"                                     # CQ WW M/M: high power only
    s = api._station({"call": "K2XYZ", "category": {"type": "ms", "power": "low"}}, c, "u1")
    assert s["category"]["power"] == "low"                                      # CQ WW Multi-Single low power
    s = api._station({"call": "K2XYZ", "category": {"type": "sosb", "band": "20m"}}, c, "u1")
    assert s["category"]["power"] == "high"


@pytest.mark.parametrize("cid,typ,choices", [
    ("cqww-cw-2026", "ms", ["high", "low"]), ("cqww-cw-2026", "m2", ["high"]), ("cqww-cw-2026", "mm", ["high"]),
    ("cqwpx-cw-2026", "ms", ["high", "low"]), ("arrldx-cw-2026", "ms", ["high", "low"]),
    ("arrldx-cw-2026", "m2", ["high"]), ("ss-cw-2026", "ms", ["high", "low"]),
    ("arrl160-2026", "ms", ["high", "low"]), ("rttyru-2027", "ms", ["high", "low"]),
    ("iaru-hf-2026", "ms", ["high"]), ("iaru-hf-2026", "m2", ["low"]),
    ("aadx-cw-2026", "mm", ["high", "low"]), ("nyqp-2026", "mm", ["high", "low"]),
    ("stew-2026-12", "ms", ["high", "low", "qrp"]), ("cq160-cw-2026", "ms", ["high"]),
    ("wae-cw-2026", "ms", ["high"]), ("naqp-cw-2026-08", "m2", ["low"]), ("naqp-cw-2026-08", "soab", ["low", "qrp"]),
    ("cqww-cw-2026", "soab", ["high", "low", "qrp"]),
])
def test_multi_op_power_by_contest(cid, typ, choices):
    """Multi-op low power where the contest's rules have it (checked 2026-12-07); high power otherwise."""
    import analysis
    assert analysis.power_choices(typ, contests.get(cid)) == choices


def test_iaru_multi_two_is_low_power_and_logs_keep_multi_power():
    import analysis
    iaru = contests.get("iaru-hf-2026")
    assert analysis.power_of({"type": "m2"}, iaru) == "low"
    assert analysis.category_label({"type": "ms", "power": "low"}) == "Multi-single, low power"
    head = {"CATEGORY-OPERATOR": "MULTI-OP", "CATEGORY-TRANSMITTER": "ONE", "CATEGORY-POWER": "LOW"}
    assert cabrillo.category(head) == {"type": "ms", "band": None, "power": "low"}


def test_calendar_power_fields_are_checked():
    bad = {"contests": [dict(json.loads((ROOT / "calendar/contests.json").read_text())["contests"][0],
                             multi_power={"ms": ["medium"]})]}
    assert any("multi_power" in e for e in contests.validate(bad))


def test_map_projection_keeps_distance_and_bearing():
    """Azimuthal equidistant: distance from the center matches the great-circle distance, bearings are true, and
    inverse() undoes forward()."""
    import numpy as np

    import analysis
    import maps
    lat0, lon0 = 42.5, -75.0  # central New York
    for lat, lon in [(51.5, -0.1), (35.7, 139.7), (-33.9, 151.2), (-23.5, -46.6), (42.6, -75.1)]:
        x, y = maps.forward(lat, lon, lat0, lon0)
        assert abs(float(np.hypot(x, y)) - float(analysis.km(lat0, lon0, lat, lon))) < 1
        la, lo = maps.inverse(x, y, lat0, lon0)
        assert abs(float(la) - lat) < 1e-6 and abs(float(lo) - lon) < 1e-6
    x, y = maps.forward(lat0 + 10, lon0, lat0, lon0)
    assert abs(float(maps.bearing(x, y))) < 1e-6  # due north
    x, y = maps.forward(51.5, -0.1, lat0, lon0)
    assert 48 < float(maps.bearing(x, y)) < 54  # New York to London heads about 51°


def test_land_mask():
    import maps
    m = maps.land()
    at = lambda lat, lon: m[int((90 - lat) * 8), int((lon + 180) * 8)]  # noqa: E731
    assert at(42.5, -75) and at(23, 10) and at(-25, 134) and at(-85, 0)  # New York, Sahara, Australia, Antarctica
    assert not at(35, -40) and not at(0, -150) and not at(42, 50.5)  # Atlantic, Pacific, Caspian Sea
    assert 0.25 < m.mean() < 0.4


def test_log_reading():
    """Spotted time close to logged time reads as running; little spotted time as search and pounce."""
    import pandas as pd

    import report
    g = pd.DataFrame({"band": ["40m", "20m", "15m", "10m"], "qsos": [300, 200, 150, 5],
                      "log_active_min": [600, 300, 200, 10], "rbn_spotted_min": [560, 60, 120, 0]})
    s = report.log_reading("K2XYZ", g)
    assert s.startswith("K2XYZ logged 655 QSOs in 18.5 hours with QSOs")
    assert "On 40m the spotted time is close to the logged time" in s
    assert "On 20m most of the logged time has no spots" in s and "On 15m it looks like a mix" in s
    assert "10m" not in s  # under 30 minutes of QSOs: not read


def test_history_calendar_follows_the_rules():
    """Past years come from each contest's date rule. The rules reproduce every hand-checked entry, the dates printed
    in the sponsors' archived rules, and ARRL's published calendar for later years."""
    import sys
    sys.path.insert(0, str(ROOT / "tools"))
    import history_calendar as h
    cal = json.loads((ROOT / "calendar/contests.json").read_text())
    by_id = {c["id"]: c for c in cal["contests"]}
    hand = [c for c in cal["contests"] if "generated by" not in c.get("notes", "")]
    rules = {r[0]: r for r in h.RULES}
    checked = 0
    for c in hand:
        for pid, r in rules.items():
            y = int(c["start"][:4])
            e = h.entry(r, y, by_id)
            if e["id"] == c["id"]:
                assert (e["start"], e["end"]) == (c["start"], c["end"]), c["id"]
                checked += 1
    assert checked >= 24
    starts = {  # archived rules: cqww.com/rules/archive.htm, cqwwrtty.com, cqwpx.com, cq160.com; QST 160 m 2009;
        # nyqp.org (third Saturday in October); ARRL contest calendar (contests.arrl.org/calendar.php) for 2028-2031
        "cqww-ssb-2009": "2009-10-24T00:00Z", "cqww-cw-2009": "2009-11-28T00:00Z", "cqww-ssb-2012": "2012-10-27T00:00Z",
        "cqww-cw-2012": "2012-11-24T00:00Z", "cqww-rtty-2009": "2009-09-26T00:00Z", "cqwpx-ssb-2009": "2009-03-28T00:00Z",
        "cq160-cw-2010": "2010-01-29T22:00Z", "arrl160-2009": "2009-12-04T22:00Z", "nyqp-2025": "2025-10-18T14:00Z",
        "rttyru-2028": "2028-01-08T18:00Z", "arrl160-2029": "2029-11-30T22:00Z", "ss-cw-2031": "2031-11-01T21:00Z",
        "iaru-hf-2029": "2029-07-14T12:00Z"}
    for cid, start in starts.items():
        r = next(r for p, r in rules.items() if cid.startswith(p + "-"))
        assert h.entry(r, int(cid[-4:]), by_id)["start"] == start, cid
    for cid in ("cqww-ssb-2009", "nyqp-2025", "naqp-rtty-2015-02", "rttyru-2011", "wae-cw-2018", "aadx-cw-2020"):
        assert cid in by_id
    assert "multi_power" not in by_id["cqww-cw-2013"] and by_id["cqww-cw-2014"]["multi_power"] == {"ms": ["high", "low"]}
    assert by_id["naqp-cw-2015-01"]["max_power"] == "low"
    assert len(h.generate(cal)) == 0  # nothing left to add


def test_uploaded_days_find_their_contest():
    """The October 2025 NYQP weekend (reported by a user) and a sample of older weekends are recognized."""
    cal = contests.load()
    assert [c["id"] for c in contests.for_day("2025-10-18", cal)] == ["nyqp-2025"]
    assert [c["id"] for c in contests.for_day("2025-10-19", cal)] == ["nyqp-2025"]
    assert "cqww-cw-2015" in [c["id"] for c in contests.for_day("2015-11-29", cal)]
    assert [c["mode"] for c in contests.for_day("2019-03-02", cal)] == ["SSB"]  # ARRL DX SSB: recognized, not analyzed


def test_cty_lookup():
    """Countries, continents and zones from the bundled Contest Country Files (release 3639)."""
    import logstats
    assert logstats.entity("DL1ABC")[1:] == ("Fed. Rep. of Germany", 14, "EU")
    assert logstats.entity("VP2E/K2XYZ")[1] == "Anguilla" and logstats.entity("K2XYZ/VP9")[1] == "Bermuda"
    assert logstats.entity("K2XYZ/4")[1] == "United States" and logstats.entity("K2XYZ/P")[1] == "United States"
    assert logstats.entity("IT9ABC")[1] == "Sicily" and logstats.entity("UA9ABC")[3] == "AS"
    assert "VER20261130" in (ROOT / "backend/app/data/cty.dat").read_text(encoding="latin-1")
    assert "Permission is hereby granted" in (ROOT / "backend/app/data/cty_LICENSE.txt").read_text()


def test_cabrillo_keeps_calls_and_exchanges():
    log = cabrillo.parse(b"START-OF-LOG: 3.0\nCALLSIGN: K2XYZ\n"
                         b"QSO: 14080 RY 2026-09-26 0001 K2XYZ 599 05 NY DL1ABC 599 14 DX\n"
                         b"QSO: 14025 CW 2026-11-28 0002 K2XYZ 599 05 JA1XYZ 599 25 1\nEND-OF-LOG:\n")
    q = log["qsos"]
    assert list(q.call) == ["DL1ABC", "JA1XYZ"]
    assert q.rcvd[0] == ("599", "14", "DX") and q.sent[1] == ("599", "05") and q.tx[1] == 1


def _score(lines, contest_id, me="K2XYZ"):
    import pandas as pd
    import logstats
    head = f"START-OF-LOG: 3.0\nCALLSIGN: {me}\n".encode()
    log = cabrillo.parse(head + "\n".join(lines).encode() + b"\nEND-OF-LOG:\n")
    c = {"id": contest_id}
    q, rules = logstats.enrich(log["qsos"], me, c, pd.Timestamp("2026-11-28"), pd.Timestamp("2026-11-30"))
    return logstats.summary(me, q, rules, pd.Timestamp("2026-11-28"), pd.Timestamp("2026-11-30"))


QSOS = [("14025", "DL1ABC", "14", "DX"), ("14026", "G4XYZ", "14", "DX"), ("14027", "VE3ABC", "04", "ON"),
        ("14028", "K1ABC", "05", "MA"), ("14029", "DL1ABC", "14", "DX"), ("21025", "XE1ABC", "06", "DX"),
        ("21030", "JA1XYZ", "25", "DX")]


def test_cqww_scoring_by_hand():
    """CQ WW CW (cqww.com/rules.htm IV): 3 points other continent, 2 between NA countries, 0 own country, dupes
    nothing; zones and countries per band. By hand: points 3+3+2+0+0+2+3 = 13; 20m 3 zones + 4 countries, 15m 2 + 2:
    11 multipliers, 143 points."""
    s = _score([f"QSO: {f} CW 2026-11-28 00{i:02d} K2XYZ 599 05 {c} 599 {z}" for i, (f, c, z, _) in enumerate(QSOS)],
               "cqww-cw-2026")
    assert (s["points"], s["mult_zone"], s["mult_country"], s["mults"], s["score"], s["dupes"]) == (13, 5, 6, 11, 143, 1)


def test_cqww_rtty_scoring_by_hand():
    """CQ WW RTTY (cqwwrtty.com/rules.htm IV): 3 other continent, 2 same continent, 1 own country; W/VE QTHs are a
    third multiplier per band. By hand: 3+3+2+1+0+2+3 = 14 points; 11 + 2 QTHs (ON, MA) = 13; 182."""
    s = _score([f"QSO: {f} RY 2026-11-28 00{i:02d} K2XYZ 599 05 NY {c} 599 {z} {q}"
                for i, (f, c, z, q) in enumerate(QSOS)], "cqww-rtty-2026")
    assert (s["points"], s["mult_qth"], s["mults"], s["score"]) == (14, 2, 13, 182)


def test_run_and_search_and_pounce():
    """Held frequency = running; a new frequency each QSO = search and pounce."""
    lines = [f"QSO: 14025 CW 2026-11-28 01{i:02d} K2XYZ 599 05 DL{i}AB 599 14" for i in range(10)]
    lines += [f"QSO: {14100 + 7 * i} CW 2026-11-28 02{i:02d} K2XYZ 599 05 G{i}AB 599 14" for i in range(5)]
    s = _score(lines, "cqww-cw-2026")
    assert (s["run_qsos"], s["sp_qsos"]) == (10, 5)


def test_admins_have_no_daily_limits():
    """Admins are counted but never refused; others still are."""
    for kind in db.LIMITS:
        for _ in range(db.LIMITS[kind] + 5):
            db.take("u-admin", kind, unlimited=True)
        assert db.used_today("u-admin")[kind] == db.LIMITS[kind] + 5
    with pytest.raises(db.QuotaExceeded):
        for _ in range(db.LIMITS["rbn"] + 1):
            db.take("u-not-admin", "rbn")


def test_log_reading_counts_time_on_any_band_once():
    """A two-radio station's overlapping minutes are counted once (2025 CQ WW CW report: ND3T's bands summed to 90.2
    hours of a 48-hour contest)."""
    import pandas as pd

    import report
    g = pd.DataFrame({"band": ["40m", "20m"], "qsos": [900, 900], "log_active_min": [2400, 2400],
                      "rbn_spotted_min": [2100, 2100]})
    tt = pd.Series({"log_any_min": 2700, "log_two_band_min": 2100, "log_band_sum_min": 4800, "rbn_any_min": 2500})
    s = report.log_reading("K2XYZ", g, tt)
    assert "in 45.0 hours with QSOs on at least one band" in s and "spotted calling CQ in 41.7 hours" in s
    assert "In 35.0 of those hours it made QSOs on two bands" in s and "(80.0 hours)" in s


def test_three_bands_running_at_once():
    """Three run frequencies held at once (ND3T, 2025 CQ WW CW, Sunday 1202Z-1326Z on 10, 15 and 20m) are measured
    apart from 2BSIQ, and the busiest minute keeps the log's order of bands."""
    import pandas as pd
    import logstats
    lines = []
    for m in range(30):
        for k, (f, b) in enumerate([(28001, "F"), (21000, "G"), (14009, "I")]):
            lines.append(f"QSO: {f} CW 2026-11-28 12{m:02d} K2XYZ 599 05 D{b}{m}{chr(65 + k)}X 599 14")
    head = b"START-OF-LOG: 3.0\nCALLSIGN: K2XYZ\n"
    log = cabrillo.parse(head + "\n".join(lines).encode() + b"\nEND-OF-LOG:\n")
    a, b = pd.Timestamp("2026-11-28"), pd.Timestamp("2026-11-30")
    q, _ = logstats.enrich(log["qsos"], "K2XYZ", {"id": "cqww-cw-2026"}, a, b)
    rows, spans = logstats.run_bands("K2XYZ", q, a, b)
    three = [r for r in rows if r["bands_held"] == 3][0]
    assert three["hours"] == 0.5 and three["qsos"] == 90
    assert len(spans) == 1 and spans[0]["minutes"] == 30 and spans[0]["qsos"] == 90
    t, seq = logstats.busiest_minute(q, a, b)
    assert seq == ["10m", "15m", "20m"]


def test_zone_that_does_not_fit_the_country_is_flagged():
    """A call worked twice with a zone its country never uses is flagged (TO4K sent zone 8 in 2025 CQ WW SSB; the
    2026 country file no longer lists it, so it looks up as France, zone 14). One-off zones are not flagged."""
    lines = [f"QSO: {f} CW 2026-11-28 0{i}00 K2XYZ 599 05 TO4K 599 08" for i, f in enumerate([14025, 21025])]
    lines += ["QSO: 14030 CW 2026-11-28 0300 K2XYZ 599 05 DL1ABC 599 08"]
    s = _score(lines, "cqww-cw-2026")
    assert s["zone_mismatch_calls"] == 1 and s["zone_mismatch"].startswith("TO4K (zone 8, looked up as France")


def test_country_file_is_the_release_in_force():
    """2025 CQ WW SSB special calls (TO4K, TO2M: zone 8) are in CTY-3534, the release in force, but were dropped by
    later releases, which look them up as France. A release a few days after the start counts (3639 for CW 2026);
    when the release in force isn't on file (3537 for CW 2025) the nearest on file is used and flagged."""
    import ctyfiles
    import logstats
    ch = ctyfiles.choose(contests.get("cqww-ssb-2025")["start_dt"])
    assert ch["want"][0] == ch["use"][0] == 3534 and ch["exact"]
    ch = ctyfiles.choose(contests.get("cqww-cw-2026")["start_dt"])
    assert ch["use"][0] == 3639 and ch["exact"]
    ch = ctyfiles.choose(contests.get("cqww-cw-2025")["start_dt"])
    assert ch["want"][0] == 3537 and ch["use"][0] == 3534 and not ch["exact"]
    st = ctyfiles.status(contests.get("cqww-cw-2025"))
    assert st["want"] == 3537 and st["archive"] == "https://www.country-files.com/2025/" and not st["exact"]
    assert ctyfiles.choose(contests.get("cqww-cw-2015")["start_dt"])["want"] is None
    assert "3534 (16 October 2025)" in logstats.use_cty(contests.get("cqww-ssb-2025")["start_dt"])
    assert logstats.entity("TO4K")[1] != "France" and logstats.entity("TO4K")[2] == 8
    logstats.use_cty(contests.get("cqww-cw-2026")["start_dt"])
    assert logstats.entity("TO4K")[1] == "France"


def _cty_zip(number=3999, date="2026-12-01", ver=None, entities=400):
    import io
    import zipfile
    d = dt.date.fromisoformat(date)
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("copyright.txt", f"The Contest Country Files #{number} were released on {d:%-d %B %Y}.\n")
        body = "Canada: 05: 09: NA: 44.35: 78.75: 5.0: VE:\n    VE,=VER{}" .format(ver or f"{d:%Y%m%d}") + ";\n"
        body += "".join(f"Place{i}: 14: 27: EU: 46.00: -2.00: -1.0: X{i}:\n    X{i};\n" for i in range(entities))
        z.writestr("cty.dat", body)
    return b.getvalue()


def test_country_file_upload_is_read_and_checked(tmp_path, monkeypatch):
    import ctyfiles
    monkeypatch.setattr(storage, "LOCAL_ROOT", tmp_path)
    ctyfiles.on_file(refresh=True)
    assert ctyfiles.read_zip(_cty_zip())[:2] == (3999, "2026-12-01")
    for bad, msg in ((b"not a zip", "not a zip"), (_cty_zip(ver="20200101"), "doesn't match"),
                     (_cty_zip(entities=5), "too few")):
        with pytest.raises(ctyfiles.CtyError, match=msg):
            ctyfiles.read_zip(bad)
    r = ctyfiles.store(_cty_zip())
    assert r == {"number": 3999, "date": "2026-12-01", "new": True}
    assert 3999 in ctyfiles.on_file() and ctyfiles.text(3999).startswith("Canada")
    assert ctyfiles.store(_cty_zip())["new"] is False
    monkeypatch.undo()
    ctyfiles.on_file(refresh=True)


def test_country_file_upload_through_the_api(tmp_path, monkeypatch):
    """The form names the release a rescored contest needs; an uploaded zip is checked, kept for everyone, and the
    contest then uses it."""
    import ctyfiles
    monkeypatch.setattr(storage, "LOCAL_ROOT", tmp_path)
    monkeypatch.setattr(ctyfiles, "known", lambda: {3534: "2025-10-16", 3537: "2025-11-25", 3639: "2026-11-30",
                                                    **ctyfiles.on_file()})
    ctyfiles.on_file(refresh=True)
    b = json.loads(api.handle(ev("GET", "/api/contests"))["body"])
    cw = next(c for c in b["contests"] if c["id"] == "cqww-ssb-2025")
    assert cw["cty"]["exact"] and cw["cty"]["use"] == 3534
    st = ctyfiles.status(contests.get("cqww-cw-2025"))
    assert not st["exact"] and st["want"] == 3537
    r = api.handle(ev("POST", "/api/uploads/cty", body={"filename": "cty-3537.zip", "size": 2000}, sub="cty-user"))
    up = json.loads(r["body"])
    storage.put_bytes(up["post"]["fields"]["key"], _cty_zip(3537, "2025-11-25"))
    r = api.handle(ev("POST", "/api/cty/{id}", params={"id": up["id"]}, sub="cty-user"))
    assert r["statusCode"] == 200 and json.loads(r["body"]) == {"number": 3537, "date": "2025-11-25", "new": True}
    assert not storage.exists(up["post"]["fields"]["key"])
    st = ctyfiles.status(contests.get("cqww-cw-2025"))
    assert st["exact"] and st["use"] == 3537
    r = api.handle(ev("POST", "/api/uploads/cty", body={"filename": "x.txt", "size": 20}, sub="cty-user"))
    assert r["statusCode"] == 400
    monkeypatch.undo()
    ctyfiles.on_file(refresh=True)


def test_old_country_file_asks_for_a_later_one(monkeypatch):
    """A release on file but over 30 days before the contest is used, but the form and report say a later one was
    probably in force (the site only knows the releases it has seen)."""
    import ctyfiles
    monkeypatch.setattr(ctyfiles, "on_file", lambda refresh=False: {3534: "2025-10-16", 3541: "2025-12-31",
                                                                     3639: "2026-11-30"})
    st = ctyfiles.status(contests.get("arrldx-cw-2026"))
    assert st["exact"] and st["use"] == 3541 and st["stale"] and st["archive"].endswith("/2026/")
    st = ctyfiles.status(contests.get("cqww-ssb-2025"))
    assert st["exact"] and not st["stale"]


def test_arrldx_scoring_for_a_w_ve_station():
    """ARRL DX (rules 2.3, 5.1, 5.2.2): 3 points per DX QSO, none for W/VE; DXCC entities per band, Sicily counts as
    Italy, Hawaii is DX. By hand: DL, G, IT9, I2, DL (15m), KH6 = 6 QSOs, 18 points; 20m DL G I + 15m DL KH6 = 5
    multipliers; 90 points."""
    qs = [("14025", "DL1ABC"), ("14026", "G4XYZ"), ("14027", "IT9ABC"), ("14028", "I2ABC"), ("14029", "VE3ABC"),
          ("14030", "DL1ABC"), ("21025", "DL1ABC"), ("21026", "KH6XX")]
    s = _score([f"QSO: {f} CW 2026-11-28 00{i:02d} K2XYZ 599 NY {c} 599 100" for i, (f, c) in enumerate(qs)],
               "arrldx-cw-2026")
    assert (s["points"], s["mult_dxcc"], s["mults"], s["score"], s["dupes"]) == (18, 5, 5, 90, 1)
    assert "mult_sp" not in s and "mult_country" not in s and s["zone_mismatch_calls"] == 0


def test_arrldx_scoring_for_a_dx_station():
    """ARRL DX (5.2.3): a DX station counts states, DC and Canadian areas per band; DX-to-DX and KL7 QSOs score
    nothing. By hand: K1ABC MA, W2X NY, VE3ABC ON on 20m, K1ABC MA on 15m = 12 points; 4 multipliers; 48."""
    qs = [("14025", "K1ABC", "MA"), ("14026", "W2X", "NY"), ("14027", "VE3ABC", "ON"), ("14028", "KL7AA", "AK"),
          ("14029", "JA1XYZ", "100"), ("21025", "K1ABC", "MA")]
    s = _score([f"QSO: {f} CW 2026-11-28 00{i:02d} DL1ABC 599 100 {c} 599 {x}" for i, (f, c, x) in enumerate(qs)],
               "arrldx-cw-2026", me="DL1ABC")
    assert (s["points"], s["mult_sp"], s["mults"], s["score"]) == (12, 4, 4, 48)


def test_portable_call_with_parts_of_equal_length():
    """VP2V/NN1C (2026 ARRL DX SSB) is in the British Virgin Islands: when both parts are the same length the first
    is the prefix. It was looked up as the USA, so every W/VE log was one multiplier short on each band."""
    import logstats
    assert logstats.entity("VP2V/K2XY")[1] == "British Virgin Islands"
    assert logstats.entity("K2XYZ/VP9")[1] == "Bermuda"
    assert logstats.entity("VP2E/K2XYZ")[1] == "Anguilla"
    assert logstats.entity("K2XYZ/4")[1] == "United States"


def test_kg4_calls_outside_guantanamo():
    """cty.dat lists all of KG4 as Guantanamo Bay, but only two-letter suffixes are issued there: KG4W and KG4USN
    are USA (the 2026 ARRL DX DX-side logs worked dozens of them as W/VE stations)."""
    import logstats
    assert logstats.entity("KG4AA")[1] == "Guantanamo Bay"
    assert logstats.entity("KG4W")[1] == "United States"
    assert logstats.entity("KG4USN")[1] == "United States"


def test_wpx_prefixes():
    """CQ WPX V.C.1 examples (cqwpx.com/rules.htm): the prefix is the part before the suffix; a portable designator
    becomes the prefix, with a 0 added when it has no number; a call with no number gets a 0 after two letters."""
    import logstats
    cases = {"N8BJQ": "N8", "WD8ABC": "WD8", "HG19XYZ": "HG19", "LY1000X": "LY1000", "3DA0XYZ": "3DA0", "9A1A": "9A1",
             "2E0ABC": "2E0", "PA/N8BJQ": "PA0", "XEFTJW": "XE0", "K2XYZ/KH6": "KH6", "VP2V/K2XY": "VP2",
             "K2XYZ/P": "K2", "K2XYZ/4": "K4", "K2XYZ/QRP": "K2"}
    assert {c: logstats.wpx_prefix(c) for c in cases} == cases


def test_wpx_scoring_by_hand():
    """CQ WPX CW (V.B): from K2XYZ, DL1ABC on 20m 3, on 40m 6; XE1ABC (NA, other country) 20m 2, 40m 4; K1ABC (same
    country) 1 on any band; G4XYZ 3; DL1ABC again on 20m is a dupe. Points 3+6+2+4+1+1+3 = 20. Prefixes once in the
    contest: DL1, XE1, K1, G4 = 4. Score 80."""
    qs = [("14025", "DL1ABC"), ("7025", "DL1ABC"), ("14026", "XE1ABC"), ("7026", "XE1ABC"), ("14027", "K1ABC"),
          ("7027", "K1ABC"), ("14028", "G4XYZ"), ("14029", "DL1ABC")]
    s = _score([f"QSO: {f} CW 2026-11-28 00{i:02d} K2XYZ 599 {i + 1} {c} 599 {i + 1}" for i, (f, c) in enumerate(qs)],
               "cqwpx-cw-2026")
    assert (s["points"], s["mult_prefix"], s["score"], s["dupes"]) == (20, 4, 80, 1)


def test_naqp_scoring_by_hand():
    """NAQP (rules 11-13): 1 point per QSO; states, provinces and North American entities per band. From K2XYZ: K1ABC
    MA, VE3ABC ON, XE1ABC (XE), DL1ABC (DX, 1 point, no multiplier) and KH6XX HI on 20m; K1ABC MA on 40m. Six QSOs;
    20m MA ON XE1? HI = 4, 40m MA = 1; 5 multipliers; score 30."""
    qs = [("14025", "K1ABC", "MA"), ("14026", "VE3ABC", "ON"), ("14027", "XE1ABC", "XE"), ("14028", "DL1ABC", "DX"),
          ("14029", "KH6XX", "HI"), ("7025", "K1ABC", "MA")]
    s = _score([f"QSO: {f} CW 2026-11-28 00{i:02d} K2XYZ RUS NY {c} BOB {x}" for i, (f, c, x) in enumerate(qs)],
               "naqp-cw-2026")
    assert (s["points"], s["mult_naqp"], s["score"]) == (6, 5, 30)


def test_naqp_dx_station_scores_only_north_america():
    """A non-North American station's QSOs count only with North American stations (rule 12)."""
    qs = [("14025", "K1ABC", "MA"), ("14026", "G4XYZ", "DX")]
    s = _score([f"QSO: {f} CW 2026-11-28 00{i:02d} DL1ABC HANS DX {c} BOB {x}" for i, (f, c, x) in enumerate(qs)],
               "naqp-cw-2026", me="DL1ABC")
    assert (s["points"], s["mult_naqp"], s["score"]) == (1, 1, 1)


def _naqp_log(lines, contest_id="naqp-cw-2026", me="K2XYZ", head="", bands=None):
    import pandas as pd
    import logstats
    h = f"START-OF-LOG: 3.0\nCALLSIGN: {me}\n{head}".encode()
    log = cabrillo.parse(h + "\n".join(lines).encode() + b"\nEND-OF-LOG:\n")
    c = {"id": contest_id, "bands": bands or ["160m", "80m", "40m", "20m", "15m", "10m"]}
    a, b = pd.Timestamp("2026-11-28 18:00"), pd.Timestamp("2026-11-29 06:00")
    q, rules = logstats.enrich(log["qsos"], me, c, a, b, log["header"])
    return q, logstats.summary(me, q, rules, a, b)


def test_naqp_dxcc_prefix_location_is_the_multiplier():
    """NAQP rule 11: other North American entities are logged by their standard DXCC prefix in the received location,
    and that is the multiplier even when the call looks up as the USA (W1ABC in Puerto Rico). KH6 and KL7 as a location
    are Hawaii and Alaska, the same multipliers as HI and AK. A /MM or /AM station scores the QSO but is no multiplier,
    whatever it sends. A non-North American prefix (DL) is no multiplier. On 20m: KP4, HI, AK, then W1DEF/MM and
    G4XYZ (DL received). Six points; KP4, HI and AK are three multipliers."""
    qs = [("14025", "W1ABC", "KP4"), ("14026", "KH6XX", "KH6"), ("14027", "AL1A", "KL7"), ("14028", "KH6YY", "HI"),
          ("14029", "W1DEF/MM", "MA"), ("14030", "G4XYZ", "DL")]
    _, s = _naqp_log([f"QSO: {f} CW 2026-11-28 19{i:02d} K2XYZ RUS NY {c} BOB {x}" for i, (f, c, x) in enumerate(qs)])
    assert (s["points"], s["mult_naqp"], s["score"]) == (6, 3, 18)


def test_naqp_province_aliases_and_dupes():
    """NAQP rules 11, 12: Labrador (LB) and NF are Newfoundland-Labrador; PQ is Quebec. Each station once per band:
    VE1AA again on 20m is a dupe, on 40m it counts again, with its multiplier again (multipliers count per band).
    20m: VO2AA LB, VO1AA NF (both NL), VE2AA PQ, VE1AA NS, VE1AA NS (dupe); 40m: VE1AA NS. Five points; NL, QC, NS on
    20m and NS on 40m are four multipliers."""
    qs = [("14025", "VO2AA", "LB"), ("14026", "VO1AA", "NF"), ("14027", "VE2AA", "PQ"), ("14028", "VE1AA", "NS"),
          ("14029", "VE1AA", "NS"), ("7025", "VE1AA", "NS")]
    _, s = _naqp_log([f"QSO: {f} CW 2026-11-28 19{i:02d} K2XYZ RUS NY {c} BOB {x}" for i, (f, c, x) in enumerate(qs)])
    assert (s["points"], s["mult_naqp"], s["dupes"]) == (5, 4, 1)


def test_naqp_rtty_has_no_160m():
    """NAQP rule 8: no 160 meters in the RTTY contest (the calendar's bands). The 160m QSO scores nothing and adds no
    multiplier; the 80m one counts."""
    lines = ["QSO: 1805 RY 2026-11-28 1900 K2XYZ RUS NY K1ABC BOB MA",
             "QSO: 3585 RY 2026-11-28 1901 K2XYZ RUS NY K1ABC BOB MA"]
    _, s = _naqp_log(lines, "naqp-rtty-2026", bands=["80m", "40m", "20m", "15m", "10m"])
    assert (s["points"], s["mult_naqp"]) == (1, 1)


def test_naqp_single_op_10_hours():
    """NAQP 5.A.v: single ops may operate 10 of the 12 hours; off time is a gap of at least 31 minutes between QSOs.
    QSOs every 20 minutes from 1800Z use 1 + 20 x 29 = 581 minutes by the 30th; the 31st is past 600 and doesn't
    count. A multi-two log (CATEGORY-OPERATOR: MULTI-OP) may operate all 12 hours."""
    import pandas as pd
    t = pd.date_range("2026-11-28 18:00", periods=31, freq="20min")
    lines = [f"QSO: 14025 CW {x:%Y-%m-%d %H%M} K2XYZ RUS NY K{i}ABC BOB MA" for i, x in enumerate(t)]
    q, s = _naqp_log(lines)
    assert s["points"] == 30 and q.late.tolist() == [False] * 30 + [True]
    q, s = _naqp_log(lines, head="CATEGORY-OPERATOR: MULTI-OP\nCATEGORY-TRANSMITTER: TWO\n")
    assert s["points"] == 31


def test_naqp_multi_two_band_change_rule():
    """NAQP 5.C.vi: from the first QSO on a band, a multi-two transmitter may not change band for 10 full minutes;
    QSOs on another band before then don't count. Transmitter 0: 20m at 1900, 40m at 1905 (5 minutes, doesn't count),
    40m at 1910 (10 minutes, counts; 40m from now), 20m at 1915 (doesn't count). Transmitter 1 is on 15m at 1901 and
    1902 and isn't held back by transmitter 0. A log with no transmitter numbers counts in full."""
    import logstats
    rows = [("14025", "1900", "K1AA", 0), ("7025", "1905", "K1BB", 0), ("7026", "1910", "K1CC", 0),
            ("14026", "1915", "K1DD", 0), ("21025", "1901", "K1EE", 1), ("21026", "1902", "K1FF", 1)]
    head = "CATEGORY-OPERATOR: MULTI-OP\nCATEGORY-TRANSMITTER: TWO\n"
    q, s = _naqp_log([f"QSO: {f} CW 2026-11-28 {t} K2XYZ RUS NY {c} BOB MA {tx}" for f, t, c, tx in rows], head=head)
    assert dict(zip(q.call, q.late)) == {"K1AA": False, "K1BB": True, "K1CC": False, "K1DD": True, "K1EE": False,
                                         "K1FF": False}
    assert s["points"] == 4
    q, s = _naqp_log([f"QSO: {f} CW 2026-11-28 {t} K2XYZ RUS NY {c} BOB MA" for f, t, c, _ in rows], head=head)
    assert s["points"] == 6 and not logstats.naqp_m2_counted(q).eq(False).any()


def test_sweepstakes_scoring_by_hand():
    """Sweepstakes (2.2, 5.1, 5.2): each station once whatever the band, 2 points; sections once in the contest.
    K1ABC CT on 20m, W1AW CT, VE3ABC ONE, K1ABC again on 40m (dupe), KL7AA AK, DL1ABC (not W/VE, no section).
    Points 2 x 4 = 8; sections CT, ONE, AK = 3; score 24."""
    qs = [("14025", "K1ABC", "CT"), ("14026", "W1AW", "CT"), ("14027", "VE3ABC", "ONE"), ("7025", "K1ABC", "CT"),
          ("14028", "KL7AA", "AK"), ("14029", "DL1ABC", "DX")]
    s = _score([f"QSO: {f} CW 2026-11-28 00{i:02d} K2XYZ {i + 1} A 79 WNY {c} {i + 1} B 55 {x}"
                for i, (f, c, x) in enumerate(qs)], "ss-cw-2026")
    assert (s["points"], s["mult_section"], s["score"], s["dupes"]) == (8, 3, 24, 1)


def test_sweepstakes_24_hour_limit():
    """Sweepstakes 1.1 and the information package: QSOs at 0114 and 0145 are 30 empty minutes apart, off time; 0115
    to 0143 isn't. QSOs after 24 hours of operating don't count."""
    import pandas as pd
    import logstats
    every20 = lambda start, n: list(pd.date_range(start, periods=n, freq="20min"))
    # QSOs every 20 minutes: the minute of the first plus 20 per QSO; 1 + 20 x 71 = 1421 minutes in, the next is over
    assert logstats.ss_counted(pd.Series(every20("2026-11-07 21:00", 73))) == [True] * 72 + [False]
    # a 31-minute step (0114 to 0145) is off time and costs one minute, so one more QSO fits
    t = [pd.Timestamp("2026-11-07 21:00"), pd.Timestamp("2026-11-07 21:31")] + every20("2026-11-07 21:51", 72)
    assert logstats.ss_counted(pd.Series(t)) == [True] * 73 + [False]
    # a 30-minute step (0114 to 0144, 29 empty minutes) is operating time
    t = [pd.Timestamp("2026-11-07 21:00"), pd.Timestamp("2026-11-07 21:30")] + every20("2026-11-07 21:50", 72)
    assert logstats.ss_counted(pd.Series(t)).count(True) == 72   # 1 + 30 + 20 x 70 = 1431 minutes


def test_every_scored_contest_has_a_scoring_note():
    """Logs-only (SSB) reports describe the scoring for each coded contest without failing."""
    import logsonly
    import logstats
    for k, v in logstats.SCORING.items():
        t = logsonly.rescoring_text({"contest_id": f"{k}-2026", "contest": v["name"]})
        assert t.startswith("<b>Scoring.</b>") and "Not coded" not in t, k


def test_public_log_addresses():
    """Where each sponsor publishes logs (checked 2026-12-10): ARRL's showpubliclog.php, the CQ sites' /publiclogs/
    folders (/ written as -); NAQP publishes none."""
    import publiclogs
    c = lambda i, d: {"id": i, "start": d}
    assert publiclogs.url(c("arrldx-cw-2026", "2026-02-21T00:00Z"), "K3LR") == \
        "https://contests.arrl.org/showpubliclog.php?cn=dxcw&yr=2026&call=K3LR"
    assert publiclogs.url(c("ss-ssb-2025", "2025-11-15T21:00Z"), "KL7/K2XYZ").endswith("cn=ssph&yr=2025&call=KL7%2FK2XYZ")
    assert publiclogs.url(c("cqww-ssb-2025", "2025-10-25T00:00Z"), "9A/DL3NC") == \
        "https://cqww.com/publiclogs/2025ph/9a-dl3nc.log"
    assert publiclogs.url(c("cqwpx-rtty-2026", "2026-02-14T00:00Z"), "K2XYZ") == \
        "https://cqwpxrtty.com/publiclogs/2026/k2xyz.log"
    assert publiclogs.source("naqp-cw-2026-01") is None and publiclogs.url(c("naqp-cw-2026-01", "2026-01-10"), "K2XYZ") is None
    assert contests.public(contests.get("cqww-cw-2025"), have=set())["public_logs"] == "cqww.com"


def test_public_log_is_offered_and_kept_like_an_upload(tmp_path, monkeypatch):
    """The form asks which calls have a public log; one the user accepts is kept as their uploaded log and can be used
    in a job. A log is used only when its CALLSIGN: matches."""
    import publiclogs
    monkeypatch.setattr(storage, "LOCAL_ROOT", tmp_path)
    log = (b"START-OF-LOG: 3.0\nCONTEST: CQ-WW-CW\nCALLSIGN: K2XYZ\nLOCATION: WNY\n"
           b"QSO: 14025 CW 2025-11-29 0000 K2XYZ 599 05 DL1ABC 599 14\nEND-OF-LOG:\n")
    monkeypatch.setattr(publiclogs.urllib.request, "urlopen", lambda req, timeout: _FakeResp(
        log if "k2xyz.log" in req.full_url else b"<!DOCTYPE html><title>Page not found</title>"))
    r = api.handle(ev("POST", "/api/publiclogs/check", body={"contest": "cqww-cw-2025", "calls": ["K2XYZ", "N2XYZ"]}))
    assert json.loads(r["body"]) == {"source": "cqww.com", "found": ["K2XYZ"]}
    r = api.handle(ev("POST", "/api/publiclogs", body={"contest": "cqww-cw-2025", "call": "K2XYZ"}))
    s = json.loads(r["body"])
    assert r["statusCode"] == 200 and s["call"] == "K2XYZ" and s["qsos"] == 1 and s["source"] == "cqww.com"
    r = api.handle(ev("POST", "/api/publiclogs", body={"contest": "cqww-cw-2025", "call": "N2XYZ"}))
    assert r["statusCode"] == 404
    monkeypatch.setattr(publiclogs.urllib.request, "urlopen", lambda req, timeout: _FakeResp(log))
    assert publiclogs.fetch(contests.get("cqww-cw-2025"), "K2XY") is None   # a log for another call isn't used


class _FakeResp:
    def __init__(self, data):
        self.data = data

    def read(self, n=-1):
        return self.data[:n] if n >= 0 else self.data

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_unspotted_stations_sentence():
    """Phone-only logs are explained; other stations with no spots are listed as not spotted."""
    import narrative
    m = {"not_heard": ["K2XYZ", "W1AW", "K3ABC"], "voice_only": ["K2XYZ", "K3ABC"]}
    assert narrative.unspotted(m) == ("The logs of K2XYZ and K3ABC are all phone, which the RBN doesn't spot, so "
                                      "they appear only in the log results. Not spotted in the contest window: W1AW.")
    assert narrative.unspotted({"not_heard": ["W1AW"]}, " by the skimmers chosen") == (
        "Not spotted in the contest window by the skimmers chosen: W1AW.")


def _bands_top_down(ax):
    """The band labels on a chart's y axis, read from top to bottom."""
    ticks = sorted(zip(ax.get_yticks(), [t.get_text() for t in ax.get_yticklabels()]), reverse=True)
    return [lab.split()[0] for _, lab in ticks if lab]


def test_band_figures_put_10m_at_the_top_and_160m_at_the_bottom(monkeypatch):
    """Every figure that lists bands down the page lists them 10 m first and 160 m last, whatever the contest: the
    RBN band figures, the infographic, the log figures and the interactive log charts' band order."""
    import pandas as pd
    import charts
    import contests
    import logcharts
    import logsonly
    monkeypatch.setattr(charts, "png", lambda fig: fig)
    assert charts.top_down(["160m", "80m", "40m", "20m", "15m", "10m"]) == ["10m", "15m", "20m", "40m", "80m", "160m"]
    assert charts.top_down(["20m", "160m", "10m"]) == ["10m", "20m", "160m"]
    bands = ["160m", "80m", "40m", "20m", "15m", "10m"]
    meta = {"calls": ["K1AA", "K2BB"], "heard": ["K1AA", "K2BB"], "bands": bands, "start": "2026-11-28T00:00",
            "end": "2026-11-30T00:00", "contest": "Test", "reference": "K1AA"}
    fe = pd.DataFrame([{"rx_region": "all", "band": b, "station": "K2BB", "vs": "K1AA", "db": 1.0, "se_db": 0.5,
                        "spots_used": 100} for b in bands])
    t0 = pd.Timestamp("2026-11-28T01:00")
    seg = pd.DataFrame([{"call": c, "band": b, "start": t0 + pd.Timedelta(hours=i), "end": t0 + pd.Timedelta(hours=i, minutes=30)}
                        for c in meta["calls"] for i, b in enumerate(bands)])
    T = {"fixed_effects_snr": fe, "band_segments": seg}
    assert _bands_top_down(charts.fixed_effects(T, meta).axes[0]) == bands[::-1]
    for ax in charts.timeline(T, meta).axes:
        assert _bands_top_down(ax) == bands[::-1]
    T.update(station_totals=pd.DataFrame({"call": meta["calls"], "spots": [1, 1], "skimmers": [1, 1],
                                          "category": ["", ""]}),
             hourly_reach_allbands=pd.DataFrame(columns=["call", "hour", "skimmers"]))
    info = charts.infographic(T, meta, [])
    assert _bands_top_down(next(ax for ax in info.axes if any(" vs " in t.get_text() for t in ax.get_yticklabels()))) == bands[::-1]
    # The log figures, from two made-up SSB logs on 40, 20 and 15 m
    r = logsonly.run(contests.get("cqww-ssb-2025"), _ssb_stations())
    T, meta = r["tables"], r["meta"]
    want = ["15m", "20m", "40m"]
    assert _bands_top_down(charts.score_gap(T, meta).axes[0]) == want
    for ax in charts.log_activity(T, meta).axes:
        assert _bands_top_down(ax) == want
    assert logcharts.data(T, meta)["bands"] == want   # the interactive charts draw D.bands top to bottom
    third = _ssb_stations()[1]
    third["call"] = "W3CC"
    r = logsonly.run(contests.get("cqww-ssb-2025"), _ssb_stations() + [third])
    assert _bands_top_down(charts.score_gap(r["tables"], r["meta"]).axes[0]) == want
