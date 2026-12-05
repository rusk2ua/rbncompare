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
    assert set(job["downloads"]) == {"pdf", "html", "xlsx", "csv", "png"}
    assert job["summary"]["not_heard"] == ["K2XYZ"]
    assert job["step"] == job["steps"] == 8 and job["stage"] == "Done"   # 2 + charts + 5 outputs
    for url in job["downloads"].values():
        assert pathlib.Path(url.removeprefix("file://")).stat().st_size > 10_000
    s, lst = call(ev("GET", "/api/jobs"))
    assert any(x["id"] == j["id"] for x in lst["jobs"])
    s, d = call(ev("DELETE", "/api/jobs/{id}", params={"id": j["id"]}))
    assert s == 200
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
