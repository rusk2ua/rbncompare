"""Usage statistics: visit pings, event records, daily compaction and the published stats/background files."""
import datetime as dt
import json

import pytest

import api
import storage
import usage

BROWSER = "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/605.1.15 Safari/605.1.15"


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "LOCAL_ROOT", tmp_path)
    return tmp_path


def ping(agent, ip="192.0.2.1"):
    return api.handle({"routeKey": "POST /api/ping", "headers": {"User-Agent": agent},
                       "requestContext": {"http": {"method": "POST", "sourceIp": ip}}})


def published(store, name):
    return json.loads((store / "website" / "stats" / name).read_text())


def test_ping_needs_no_sign_in_and_skips_bots(store):
    assert ping(BROWSER)["statusCode"] == 204
    assert ping(BROWSER)["statusCode"] == 204                 # same visitor again
    assert ping(BROWSER, ip="192.0.2.2")["statusCode"] == 204
    assert ping("Googlebot/2.1")["statusCode"] == 204          # answered, but not counted
    usage.aggregate()
    t = published(store, "data.json")["totals"]
    assert (t["visits"], t["visitors"]) == (3, 2)


def test_user_hash_is_stable_and_not_the_id():
    assert usage.user_id("abc") == usage.user_id("abc") != usage.user_id("abd")
    assert "abc" not in usage.user_id("abc")


def test_finished_days_are_compacted(store):
    old = (dt.datetime.now(dt.timezone.utc).date() - dt.timedelta(days=3)).isoformat()
    storage.put_json(f"usage/raw/{old}/analysis-x.json", {
        "type": "analysis", "ts": old + "T12:00:00Z", "user": "u1", "contest": "cqww-cw-2026",
        "contestName": "CQ WW DX CW 2026", "stations": 3, "categories": ["soab", "ms", "mm"],
        "positionKinds": ["state"] * 3, "cabrillo": 1, "outputs": ["pdf"], "seconds": 40.0, "status": "ok",
        "mode": "CW", "spots": 5000, "bands": {"20m": 3000, "40m": 2000}, "regions": {"EU": 40},
        "paths": [[42, -76, 52, 5, 120], [42, -76, 35, 139, 7]]})
    storage.put_json(f"usage/raw/{old}/visit-x.json", {"type": "visit", "visitor": "v1"})
    usage.aggregate()
    assert not storage.exists(f"usage/raw/{old}/analysis-x.json")
    assert storage.get_json(f"usage/daily/{old}.json")["visits"] == 1
    s = published(store, "data.json")
    assert s["totals"]["comparisons"] == 1 and s["totals"]["spots"] == 5000
    assert s["contests"] == {"CQ WW DX CW 2026": 1} and s["bands"] == {"20m": 3000, "40m": 2000}
    assert s["daily"][-1]["date"] == dt.datetime.now(dt.timezone.utc).date().isoformat()
    bg = published(store, "bg.json")
    assert bg["comparisons"] == 1 and bg["paths"][0] == [42, -76, 52, 5, 120]
    usage.aggregate()                                          # idempotent: nothing counted twice
    assert published(store, "data.json")["totals"]["comparisons"] == 1


def test_empty_stats(store):
    usage.aggregate()
    s = published(store, "data.json")
    assert s["totals"]["comparisons"] == 0 and published(store, "bg.json")["paths"] == []


def test_record_failure_never_raises(monkeypatch):
    monkeypatch.setattr(storage, "put_json", lambda *a, **k: 1 / 0)
    usage.save("visit", {})
