"""End to end on stored RBN data (local storage): API -> job -> analysis -> all outputs.

Needs the CQWW CW 2026 days ingested into .localdata (tools/ingest_local.py); skipped otherwise.
"""
import json
import pathlib

import pytest

import api
import contests
import storage

ROOT = pathlib.Path(__file__).resolve().parents[1]
HAVE = {"2026-11-28", "2026-11-29"} <= contests.available_days()
pytestmark = pytest.mark.skipif(not HAVE, reason="CQWW CW 2026 RBN days not ingested locally")


def ev(method, route, body=None, params=None, sub="e2e-user"):
    return {"routeKey": f"{method} {route}", "requestContext": {"http": {"method": method},
            "authorizer": {"jwt": {"claims": {"sub": sub}}}}, "body": json.dumps(body) if body else None,
            "pathParameters": params or {}}


def call(e):
    r = api.handle(e)
    return r["statusCode"], json.loads(r["body"])


def test_contest_ready():
    s, b = call(ev("GET", "/api/contests"))
    c = next(c for c in b["contests"] if c["id"] == "cqww-cw-2026")
    assert c["ready"] and not c["missing_days"]


def test_full_job_with_cabrillo():
    s, up = call(ev("POST", "/api/uploads/cabrillo", {"filename": "k1dg.log", "size": 1000}))
    assert s == 200
    # The sample log stands in for a real one: calls K2XYZ; we attach it to K1DG only to exercise log screening.
    storage.put_bytes(f"users/e2e-user/cabrillo/{up['id']}.log", (ROOT / "tests/data/sample.log").read_bytes())
    s, summ = call(ev("GET", "/api/cabrillo/{id}", params={"id": up["id"]}))
    assert s == 200 and summ["qsos"] == 3
    stations = [
        {"call": "N2IC", "category": {"type": "soab"}, "position": {"kind": "state", "value": "NM"}},
        {"call": "ND7K", "category": {"type": "ms"}, "position": {"kind": "state", "value": "AZ"}},
        {"call": "K6LL", "category": {"type": "sosb", "band": None}, "position": {"kind": "state", "value": "AZ"}},
        {"call": "K1DG", "category": {"type": "sosb", "band": "15m"}, "position": {"kind": "state", "value": "NH"},
         "cabrillo": up["id"]},
        {"call": "K2XYZ", "category": {"type": "soab"}, "position": {"kind": "none"}},
    ]
    s, j = call(ev("POST", "/api/jobs", {"contest": "cqww-cw-2026", "stations": stations,
                                         "formats": ["pdf", "html", "xlsx", "csv", "png"]}))
    assert s == 200, j
    s, job = call(ev("GET", "/api/jobs/{id}", params={"id": j["id"]}))
    assert job["status"] == "done", job
    assert set(job["downloads"]) == {"all", "pdf", "html", "xlsx", "csv", "png"}
    import zipfile
    z = zipfile.ZipFile(job["downloads"]["all"].removeprefix("file://"))
    names = set(z.namelist())
    assert names == {"README.txt"} | {u.rsplit("/", 1)[-1] for f, u in job["downloads"].items() if f != "all"}
    assert z.read(next(n for n in names if n.endswith(".pdf")))[:4] == b"%PDF"
    # A job finished before the zip existed gets one on first request.
    import db
    it = api._find_job({"sub": "e2e-user"}, j["id"])
    storage.delete(it["outputs"]["all"])
    db.update(it["pk"], it["sk"], outputs={k: v for k, v in it["outputs"].items() if k != "all"})
    s, again = call(ev("GET", "/api/jobs/{id}", params={"id": j["id"]}))
    assert "all" in again["downloads"] and storage.exists(api._find_job({"sub": "e2e-user"}, j["id"])["outputs"]["all"])
    assert job["summary"]["not_heard"] == ["K2XYZ"]
    assert job["step"] == job["steps"] == 8 and job["stage"] == "Done"   # 2 + charts + 5 outputs
    for url in job["downloads"].values():
        assert pathlib.Path(url.removeprefix("file://")).stat().st_size > 10_000
    s, lst = call(ev("GET", "/api/jobs"))
    assert any(x["id"] == j["id"] for x in lst["jobs"])
    zkey = api._find_job({"sub": "e2e-user"}, j["id"])["outputs"]["all"]
    s, d = call(ev("DELETE", "/api/jobs/{id}", params={"id": j["id"]}))
    assert s == 200 and not storage.exists(zkey)
    assert not storage.exists(f"users/e2e-user/cabrillo/{up['id']}.log")


def test_single_band_detected_from_spots():
    """K6LL entered without a band: detected as 15 m from the corroborated spots, as in the CQWW study."""
    import analysis
    import places
    import rbndata
    c = contests.get("cqww-cw-2026")
    st = [{"call": "N2IC", "category": {"type": "soab"}, "lat": 34.4, "lon": -106.1, "position": "", "log": None},
          {"call": "K6LL", "category": {"type": "sosb", "band": None}, "lat": None, "lon": None, "position": "",
           "log": None}]
    r = analysis.run(c, st, rbndata.spots(c, ["N2IC", "K6LL"]), rbndata.floors(c), rbndata.conditions(c),
                     rbndata.skimmers(c), rbndata.geomag(c)[0])
    row = r["tables"]["stations"].set_index("call").loc["K6LL"]
    assert row.category == "Single op, single band (15m, detected from spots)"
    kept = r["tables"]["spots_kept"]
    assert set(kept[kept.call == "K6LL"].band) == {"15m"}


def test_job_feeds_the_stats(tmp_path, monkeypatch):
    """The analysis record from the jobs above carries no calls, and becomes stats and background paths."""
    import usage
    recs = [storage.get_json(k) for k in usage._list(f"usage/raw/")]
    an = [r for r in recs if r.get("type") == "analysis" and r.get("status") == "ok"]
    assert an, "the job tests above should have recorded an analysis"
    text = json.dumps(an)
    for c in ("K3LR", "K1DG", "KC1XX"):
        assert c not in text
    assert an[-1]["spots"] > 1000 and an[-1]["paths"] and an[-1]["bands"]
    bg = usage.build_background({"d": {"events": an}})
    assert bg["comparisons"] == len(an) and len(bg["paths"]) > 50


def _run(stations, regions=None):
    import analysis
    import rbndata
    c = contests.get("cqww-cw-2026")
    calls = [s["call"] for s in stations]
    return analysis.run(c, stations, rbndata.spots(c, calls), rbndata.floors(c), rbndata.conditions(c),
                        rbndata.skimmers(c), rbndata.geomag(c)[0], rbndata.variants(c, calls), regions=regions)


def _st(call, typ, lat=None, lon=None, band=None):
    return {"call": call, "category": {"type": typ, "band": band}, "lat": lat, "lon": lon, "position": "", "log": None}


def test_written_report_follows_the_study_layout(tmp_path):
    """The PDF/HTML report has the CQWW study's sections, numbered figures, and no unfilled values."""
    import charts
    import outputs
    import report
    r = _run([_st("N2IC", "soab", 34.4, -106.1), _st("ND7K", "ms", 34.2, -111.6), _st("K6LL", "sosb", 34.2, -111.6),
              _st("K1DG", "sosb", 43.7, -71.6)])
    figs = charts.all_charts(r["tables"], r["meta"])
    blocks = report.build(r["tables"], r["meta"], figs)
    heads = [b[1] for b in blocks if b[0] == "h2"]
    assert heads[:9] == ["The short version", "1. The stations", "2. How the RBN sees a contest station",
                         "3. Radio conditions", "4. When and where each station called CQ",
                         "5. Signal strength, matched skimmer by skimmer", "6. Reach: who heard whom",
                         "7. What each station can take away", "8. Caveats and confidence"]
    text = json.dumps([b[1:] for b in blocks], default=str)
    assert "nan" not in text.replace("nant", "") and "None" not in text
    assert "K6LL had the loudest 15m signal." in text
    assert "N2IC: two radios, two bands" in text
    assert {"margin", "eu_opening", "cq_hours"} <= {b[1] for b in blocks if b[0] == "fig"}
    figkeys = [b[1] for b in blocks if b[0] == "fig"]
    assert figkeys.index("fixed_effects_regions") < figkeys.index("map_louder") < figkeys.index("margin")
    assert figkeys.index("reach") < figkeys.index("map_reach") < figkeys.index("distance")
    out = outputs.build(r, ["pdf", "html"], tmp_path, "t")
    page = out["html"].read_text()
    import re
    assert out["pdf"].stat().st_size > 200_000 and "Figure 9." in page
    # The web page has the maps as interactive figures (with their data once); the PDF has them as pictures.
    assert page.count("class='mapfig'") == 2 and page.count("id='rbnmap-data'") == 1
    assert "data-kind='reach'" in page and "data-kind='louder'" in page and "Natural Earth" in page
    # Where scripts don't run (an iPhone's Files preview), each map figure still shows the static picture.
    for fig in re.findall(r"<figure class='mapfig'.*?</figure>", page, re.S):
        assert "<img class='mapstatic'" in fig and "data:image/png;base64," in fig
    nums = [int(x) for x in re.findall(r"Figure (\d+)\.", page)]
    assert nums == list(range(1, len(figkeys) + 1))


def test_map_data():
    """The interactive maps' data: every mapped skimmer is projected inside the map, the pairs come from the paired
    spots, and an hour's skimmers on a band are the ones in the spots."""
    import maps
    r = _run(FOUR())
    T, meta = r["tables"], r["meta"]
    d = maps.map_data(T, meta)
    assert d["center"]["call"] == "N2IC" and d["headline"] == "15m"
    assert all((x * x + y * y) ** 0.5 <= d["R"] for _, x, y, *_ in d["sk"])
    assert ["N2IC", "K1DG"] in d["pairs"] and d["firstPair"] in d["pairs"]
    sk = [s[0] for s in d["sk"]]
    k6 = {sk[d["reach"][i + 3]] for i in range(0, len(d["reach"]), 6)
          if d["reach"][i:i + 3] == [2, 5, 16]}  # K6LL, 15m, the 1500Z hour on the first day
    t = T["spots_kept"]
    want = set(t[(t.call == "K6LL") & (t.band == "15m") & (t.date.dt.floor("h") == "2026-11-28 15:00")].skimmer)
    assert k6 and k6 == want & set(sk)
    # Hover text gives distances from the station plotted, not the map center: the positions in the data must
    # reproduce each station's own distances in the spots (K1DG here, far from the N2IC-centered map).
    import analysis
    k1 = next(x for x in d["st"] if x[0] == "K1DG")
    want = t[t.call == "K1DG"].groupby("skimmer").km.first()
    got = {s[0]: float(analysis.km(k1[3], k1[4], s[6], s[7])) for s in d["sk"] if s[0] in want.index}
    assert len(got) > 50 and max(abs(got[s] - want[s]) for s in got) < 2
    # An entry without a position: the map is centered on the next station that has one.
    st = FOUR()
    st[0]["lat"] = st[0]["lon"] = None
    assert maps.center(*(lambda x: (x["tables"], x["meta"]))(_run(st)))[2] == "ND7K"


def test_written_report_one_station_and_unheard(tmp_path):
    import outputs
    r = _run([_st("K1DG", "sosb", 43.7, -71.6), _st("K2XYZ", "soab")])
    out = outputs.build(r, ["pdf", "html"], tmp_path, "t")
    assert "K2XYZ" in out["html"].read_text() and out["pdf"].stat().st_size > 50_000


FOUR = lambda: [_st("N2IC", "soab", 34.4, -106.1), _st("ND7K", "ms", 34.2, -111.6),  # noqa: E731
                _st("K6LL", "sosb", 34.2, -111.6), _st("K1DG", "sosb", 43.7, -71.6)]


def test_regions_europe_only(tmp_path):
    """A single-region report: only European skimmers are compared; screening and band detection use all."""
    import outputs
    full = _run(FOUR())
    r = _run(FOUR(), regions=["EU"])
    k = r["tables"]["spots_kept"]
    assert set(k.region) == {"EU"} and len(k) < len(full["tables"]["spots_kept"])
    assert r["meta"]["spots_dropped"] == full["meta"]["spots_dropped"]          # same screening
    assert set(r["tables"]["fixed_effects_snr"].rx_region) <= {"all", "EU"}
    st = r["tables"]["stations"].set_index("call")
    assert "15m, detected from spots" in st.loc["K6LL", "category"]            # detection used every skimmer
    out = outputs.build(r, ["pdf", "html"], tmp_path, "eu")
    html = out["html"].read_text()
    assert "skimmers in Europe only" in html and "<th>NA-W</th>" not in html


def test_regions_without_western_north_america():
    r = _run(FOUR(), regions=["EU", "NA-E", "JA", "AS", "SA", "OC", "AF"])
    assert "NA-W" not in set(r["tables"]["spots_kept"].region)
    assert r["meta"]["region_excluded"]["NA-W"] > 0
    import report
    text = json.dumps([b[1:] for b in report.build(r["tables"], r["meta"], {})], default=str, ensure_ascii=False)
    assert "not North America west of 100°W" in text


def test_job_needs_a_region():
    s, j = call(ev("POST", "/api/jobs", {"contest": "cqww-cw-2026", "regions": [],
                                         "stations": [{"call": "K1DG", "category": {"type": "soab"}}],
                                         "formats": ["pdf"]}))
    assert s == 400 and "region" in j["error"]


def test_two_band_cqing_is_called_2bsiq():
    """Alternating CQs on two bands is 2BSIQ (an SO2R technique), not SO2R as such."""
    import report
    r = _run(FOUR())
    text = json.dumps([b[1:] for b in report.build(r["tables"], r["meta"], {})], default=str, ensure_ascii=False)
    assert "signature of SO2R" not in text and "SO2R measure" not in text
    assert "2BSIQ measure" in text


def _text(r):
    import report
    return json.dumps([b[1:] for b in report.build(r["tables"], r["meta"], {})], default=str, ensure_ascii=False)


def test_two_band_hours_are_measured():
    tb = _run(FOUR())["tables"]["two_band_hourly"]
    assert set(tb.status) <= {"off", "one", "some", "two"}
    n2ic = tb[tb.call == "N2IC"].status.value_counts()
    assert n2ic.get("two", 0) > 0 and n2ic.get("one", 0) > 0
    assert set(tb[tb.call == "K6LL"].status) <= {"off", "one"}          # single band: never two


def test_nearby_single_ops_are_compared_on_2bsiq():
    text = _text(_run([_st("N2IC", "soab", 34.4, -106.1), _st("ND7K", "soab", 34.2, -111.6)]))
    assert "Two-band running, compared" in text and "506 km apart" in text
    assert "N2IC ran 2BSIQ while ND7K was spotted on one band only" in text
    assert "both were on one band only" in text and "points to propagation" in text
    assert "N2IC ran 2BSIQ for 8 hours while nearby ND7K was on one band." in text     # summary bullet


def test_distant_or_different_entries_are_not_compared():
    far = _text(_run([_st("N2IC", "soab", 34.4, -106.1), _st("K1DG", "soab", 43.7, -71.6)]))
    mixed = _text(_run([_st("N2IC", "soab", 34.4, -106.1), _st("ND7K", "m2", 34.2, -111.6)]))
    assert "Two-band running, compared" not in far and "Two-band running, compared" not in mixed


def test_multi_transmitter_entries_are_not_called_2bsiq():
    text = _text(_run([_st("N2IC", "m2", 34.4, -106.1), _st("ND7K", "mm", 34.2, -111.6)]))
    assert "As a multi-transmitter entry it would be expected to run two or more bands at once" in text
    assert "ran two bands at once (2BSIQ)" not in text and "one run signal" not in text
    assert "N2IC ran two bands at once while ND7K was spotted on one band only" in text


def test_share_of_active_skimmers_by_band():
    """Raw skimmer counts can't be compared across bands; the share of skimmers active on the band can."""
    r = _run(FOUR())
    sh = r["tables"]["skimmer_share"]
    assert {"EU", "NA", "All"} <= set(sh.continent)
    assert ((sh.share_pct >= 0) & (sh.share_pct <= 100)).all() and (sh.heard <= sh.active).all()
    a = sh[(sh.call == "N2IC") & (sh.band == "40m")].set_index("continent")
    assert a.loc["All", "heard"] == a.drop("All").heard.sum() and a.loc["All", "active"] == a.drop("All").active.sum()
    # the raw counts are left as they were
    assert len(r["tables"]["skimmers_by_region"]) and "share_pct" not in r["tables"]["skimmers_by_region"]
    text = _text(r)
    assert "Share of active skimmers" in text and "Share of active" in text


def test_share_of_active_skimmers_needs_whole_continents():
    """Active skimmers are counted by continent: with only eastern North America chosen, NA has no share."""
    sh = _run(FOUR(), regions=["EU", "NA-E"])["tables"]["skimmer_share"]
    assert set(sh.continent) == {"EU", "All"}


def test_power_categories_in_the_report():
    """Same power: power doesn't explain the gaps. Different power: the gap is also given after allowing for it."""
    same = _text(_run([_st("N2IC", "soab", 34.4, -106.1), _st("ND7K", "soab", 33.4, -111.9)]))
    assert "All were high power (1,500 W)" in same and "power is not known" not in same.lower()
    lp = _st("ND7K", "soab", 33.4, -111.9)
    lp["category"]["power"] = "low"
    r = _run([_st("N2IC", "soab", 34.4, -106.1), lp])
    st = r["tables"]["stations"].set_index("call")
    assert st.loc["ND7K", "watts"] == 100 and st.loc["N2IC", "watts"] == 1500
    assert st.loc["ND7K", "category"] == "Single op, all band, low power"
    text = _text(r)
    assert "11.8 dB louder than ND7K from power alone" in text
    assert "after allowing for power" in text


def _k1dg_log():
    """A made-up 15m log for K1DG: a QSO every 3 minutes through its first day of spots (running), and every 5
    minutes from 0000Z to 0600Z on the second day, when it wasn't spotted on 15m (search and pounce)."""
    import pandas as pd
    import rbndata
    c = contests.get("cqww-cw-2026")
    sp = rbndata.spots(c, ["K1DG"])
    sp = sp[(sp.band == "15m") & (sp.date < "2026-11-29")]
    run = pd.date_range(sp.date.min().floor("3min"), sp.date.max(), freq="3min")
    run = run[[((sp.date - t).abs() < pd.Timedelta(minutes=2)).any() for t in run]]
    sandp = pd.date_range("2026-11-29 00:00", "2026-11-29 05:55", freq="5min")
    t = run.append(sandp)
    return pd.DataFrame({"time": t, "band": "15m", "mode": "CW", "khz": 21025.0})


def test_log_compared_with_the_rbn(tmp_path):
    """With a log, section 4 compares logged and spotted minutes band by band and reads them."""
    import charts
    import outputs
    import report
    k1 = _st("K1DG", "sosb", 43.7, -71.6, band="15m")
    k1["log"] = _k1dg_log()
    r = _run([_st("N2IC", "soab", 34.4, -106.1), k1])
    lv = r["tables"]["log_vs_rbn"].set_index("band").loc["15m"]
    assert lv.qsos > 100 and lv.log_active_min > lv.rbn_spotted_min > 0
    blocks = report.build(r["tables"], r["meta"], charts.all_charts(r["tables"], r["meta"]))
    heads = [b[1] for b in blocks if b[0] == "h3"]
    assert any(h.startswith("4.") and h.endswith("What the logs show") for h in heads)
    tab = next(b for b in blocks if b[0] == "table" and "Minutes with QSOs (log)" in b[1])
    assert [row[1] for row in tab[2]] == ["15m"] and tab[2][0][0] == "<b>K1DG</b>"
    text = _text(r)
    assert "K1DG logged" in text and "hours with QSOs" in text
    out = outputs.build(r, ["pdf", "html"], tmp_path, "t")
    assert "What the logs show" in out["html"].read_text()


def test_no_log_section_without_logs():
    r = _run(FOUR())
    assert "What the logs show" not in _text(r)


POOL = [("DL", 14), ("G", 14), ("F", 14), ("I", 15), ("OH", 15), ("UA3", 16), ("JA1", 25), ("LU", 13), ("ZS", 38),
        ("VK2", 30), ("K1", 5), ("VE3", 4), ("XE1", 6), ("PY", 11)]


def _synth_log(call, step):
    """A made-up log built from a station's spots: running (fixed frequency) near its spots on each band, every
    `step` minutes, then search and pounce (a new frequency each QSO) for six hours on the second day. Calls cycle
    through POOL with unique suffixes; the received exchange is RST and the call's CQ zone."""
    import pandas as pd
    import rbndata
    c = contests.get("cqww-cw-2026")
    sp = rbndata.spots(c, [call])
    base = {"80m": 3525, "40m": 7025, "20m": 14025, "15m": 21025, "10m": 28025, "160m": 1825}
    rows, i = [], 0
    for band, g in sp.groupby("band"):
        if band not in base:
            continue
        ts = pd.date_range(g.date.min().floor(f"{step}min"), g.date.max(), freq=f"{step}min")
        ts = ts[[((g.date - t).abs() < pd.Timedelta(minutes=2)).any() for t in ts]]
        for t in ts:
            p, z = POOL[i % len(POOL)]
            rows.append((t, band, base[band] + 0.0, f"{p}{i // len(POOL) % 10}{chr(65 + i % 26)}{chr(65 + i // 26 % 26)}", z))
            i += 1
    for k, t in enumerate(pd.date_range("2026-11-29 06:00", "2026-11-29 11:55", freq="7min")):
        p, z = POOL[(k * 5) % len(POOL)]
        rows.append((t, "20m", 14000 + 3.0 * k % 300, f"{p}{k % 10}S{chr(65 + k % 26)}", z))
    d = pd.DataFrame(rows, columns=["time", "band", "khz", "call", "zone"]).sort_values("time", ignore_index=True)
    return pd.DataFrame({"time": d.time, "band": d.band, "mode": "CW", "khz": d.khz, "call": d.call,
                         "sent": [("599", "3")] * len(d), "rcvd": [("599", str(z)) for z in d.zone], "tx": None})


def test_two_logs_score_race_and_takeaways(tmp_path):
    """Two logs that can be scored: section 4 rescores them, races them, explains the gap with figures, compares
    signal with QSOs, and the takeaways and short version use them."""
    import pandas as pd

    import charts
    import outputs
    import report
    a = _st("N2IC", "soab", 34.4, -106.1)
    a["log"], a["log_header"] = _synth_log("N2IC", 2), {"CLAIMED-SCORE": "1"}
    b = _st("K1DG", "sosb", 43.7, -71.6, band="15m")
    b["log"] = _synth_log("K1DG", 3)
    r = _run([a, b])
    T = r["tables"]
    s = T["log_summary"].set_index("call")
    assert s.loc["N2IC", "score"] == s.loc["N2IC", "points"] * s.loc["N2IC", "mults"] > 0
    assert s.loc["N2IC", "sp_qsos"] >= 40 and s.loc["N2IC", "run_share"] > 0.8
    assert {"log_race", "log_bands", "log_activity", "log_qsos"} <= set(T)
    hours = (pd.Timestamp(r["meta"]["end"]) - pd.Timestamp(r["meta"]["start"])).total_seconds() / 3600
    lt = T["log_vs_rbn_time"]
    assert (lt.log_any_min <= hours * 60).all() and (lt.rbn_any_min <= hours * 60).all()
    assert (s.on_hours + s.off_hours <= hours + 0.1).all()
    figs = charts.all_charts(T, r["meta"])
    assert {"score_race", "score_gap", "log_activity"} <= set(figs)
    blocks = report.build(T, r["meta"], figs)
    names = [b[1] for b in blocks if b[0] == "fig"]
    assert names.index("score_race") < names.index("score_gap") < names.index("log_activity")
    text = _text(r)
    assert "Score" in str([b for b in blocks if b[0] == "table"])
    assert "From the logs." in text and "ahead of" in text and "Off the air" in text
    assert "search and pounce gave" in text and "N2IC made" in text
    out = outputs.build(r, ["pdf", "html", "xlsx"], tmp_path, "t")
    assert "The score race" in out["html"].read_text() or "score_race" in out["html"].read_text()


def test_three_logs_all_compared_with_the_reference(tmp_path):
    """Every scored log is compared with the reference, not just the first two (2025 CQ WW CW report compared ND3T
    with W1KM only, though K5GN outscored W1KM); the web page draws the three log figures interactively, with the
    PNG kept as the fallback."""
    import charts
    import outputs
    import report
    a = _st("N2IC", "soab", 34.4, -106.1)
    a["log"] = _synth_log("N2IC", 2)
    b = _st("K1DG", "sosb", 43.7, -71.6, band="15m")
    b["log"] = _synth_log("K1DG", 3)
    c = _st("K3LR", "mm", 41.3, -80.4)
    c["log"] = _synth_log("K3LR", 4)
    r = _run([a, b, c])
    T = r["tables"]
    assert charts.log_ref(T) == ("N2IC", ["K1DG", "K3LR"])
    figs = charts.all_charts(T, r["meta"])
    assert {"score_race", "score_gap", "log_activity"} <= set(figs)
    blocks = report.build(T, r["meta"], figs)
    tables = str([x for x in blocks if x[0] == "table"])
    assert "Score vs N2IC" in tables and "K1DG" in tables and "K3LR" in tables
    text = _text(r)
    assert "Scored from the logs:" in text and "Against the reference, N2IC" in text
    out = outputs.build(r, ["html"], tmp_path, "t")
    page = out["html"].read_text()
    for kind in ("race", "gap", "activity"):
        assert f"data-kind='{kind}'" in page
    assert "id='loglive-data'" in page and "class='lgstatic'" in page


def _phone_log(n=300):
    """A made-up phone-only 15m log (Cabrillo mode PH), a QSO every 5 minutes from the contest start."""
    import pandas as pd
    t = pd.date_range("2026-11-28 12:00", periods=n, freq="5min")
    return pd.DataFrame({"time": t, "band": "15m", "mode": "PH", "khz": 21300.0})


def test_phone_only_log_is_explained(tmp_path):
    """A station whose log is all phone has no spots (the RBN doesn't spot voice): the report counts it, says why
    it isn't in the RBN sections, leaves it out of the log-vs-RBN table, the Europe ranks and the map picker."""
    import maps
    import outputs
    k1 = _st("K1DG", "sosb", 43.7, -71.6, band="15m")
    k1["log"] = _k1dg_log()
    ph = _st("K2XYZ", "sosb", 42.8, -77.8, band="15m")
    ph["log"] = _phone_log()
    r = _run([_st("N2IC", "soab", 34.4, -106.1), k1, ph])
    m = r["meta"]
    assert m["voice_only"] == ["K2XYZ"] and m["not_heard"] == ["K2XYZ"] and m["log_voice_qsos"] == {"K2XYZ": 300}
    assert "K2XYZ" not in set(r["tables"]["log_vs_rbn"].call)
    text = _text(r)
    assert text.count("K2XYZ's log is all phone, which the RBN doesn't spot") == 2   # short version and section 1
    assert "3 stations," in text and "Logs were supplied for K1DG and K2XYZ" in text
    assert "K2XYZ's log is all phone (300 QSOs)" in text
    assert "of 2 for Europe" in text and "of 3 for Europe" not in text
    d = maps.map_data(r["tables"], m)
    assert d["calls"] == ["N2IC", "K1DG", "K2XYZ"] and d["heard"] == ["N2IC", "K1DG"]
    page = outputs.build(r, ["html"], tmp_path, "t")["html"].read_text()
    assert "heard.includes(c)" in page


def test_mixed_log_sets_only_cw_against_spots():
    """In a mixed log, phone QSOs don't confirm spots and aren't counted against them; the report says how many
    were left out."""
    import pandas as pd
    import analysis
    cw = _k1dg_log()
    log = pd.concat([cw, _phone_log(50)], ignore_index=True)
    assert len(analysis.spottable(log)) == len(cw)
    assert len(analysis.spottable(log.drop(columns="mode"))) == len(log)   # no mode column: kept whole
    k1 = _st("K1DG", "sosb", 43.7, -71.6, band="15m")
    k1["log"] = log
    r = _run([_st("N2IC", "soab", 34.4, -106.1), k1])
    lv = r["tables"]["log_vs_rbn"].set_index("band").loc["15m"]
    assert lv.qsos == len(cw[cw.band == "15m"]) and r["meta"]["log_voice_qsos"] == {"K1DG": 50}
    assert r["meta"]["voice_only"] == []
    assert "phone QSOs left out: K1DG 50" in _text(r)


def test_band_tables_list_10m_first():
    """Every report table with a row per band lists 10 m first and 160 m last, as the figures do: band by band, and
    within each station in the tables listed station by station."""
    import charts
    import contests as cs
    import re
    import report
    r = _run(FOUR())
    blocks = report.build(r["tables"], r["meta"], charts.all_charts(r["tables"], r["meta"]))
    rank = {b: i for i, b in enumerate(reversed(cs.BAND_ORDER))}
    checked = 0
    for _, head, rows, _w in [b for b in blocks if b[0] == "table" and "Band" in b[1]]:
        col = head.index("Band")
        if col == 0:
            seq = [rank[x[0]] for x in rows if x[0]]
            assert seq == sorted(seq), (head, [x[0] for x in rows])
        else:
            st, by = None, {}
            for x in rows:
                st = re.sub("<.*?>", "", x[0]) or st
                by.setdefault(st, []).append(rank[x[col]])
            for s, seq in by.items():
                assert seq == sorted(seq) and len(set(seq)) == len(seq), (head, s, seq)
        checked += 1
    assert checked >= 3
