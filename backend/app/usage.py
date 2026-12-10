"""Anonymous usage statistics for the public dashboard (/stats/) and the home-page background.

What is recorded (never log contents, and never the call signs being compared):
  * analysis: contest, mode, number of stations, categories, position types, Cabrillo count, outputs, outcome,
    run time, spots kept, bands and receiving regions, and the paths from each station's position (rounded to
    1 degree) to the skimmers that heard it (skimmer positions rounded to 1 degree, with spot counts)
  * rbn_upload: outcome, the UTC day, rows, seconds
  * cabrillo, extension: one record each (counts only)
  * visit (POST /api/ping): a salted hash of that day's IP + browser, so visitors can't be followed across days
  * the user is a salted one-way hash of their Cognito id, used only to count unique and repeat users

Layout in the data bucket:
  usage/raw/YYYY-MM-DD/<kind>-<time>-<id>.json   one object per event (today)
  usage/daily/YYYY-MM-DD.json                    a finished day's events, compacted
aggregate() (hourly) compacts finished days and publishes stats/data.json and stats/bg.json to the website bucket.
"""
import datetime as dt
import hashlib
import hmac
import json
import os
import uuid
from collections import Counter, defaultdict

import storage

RAW, DAILY = "usage/raw/", "usage/daily/"
DAYS_SHOWN = 180
BOT_MARKERS = ("bot", "spider", "crawl", "slurp", "headless", "preview", "curl", "python", "wget")
WEBSITE_BUCKET = os.environ.get("WEBSITE_BUCKET", "")


def _now():
    return dt.datetime.now(dt.UTC)


def _hash(*parts):
    salt = os.environ.get("STATS_SALT", "local-dev").encode()
    return hmac.new(salt, "|".join(str(p) for p in parts).encode(), hashlib.sha256).hexdigest()[:16]


def user_id(sub):
    return _hash("user", sub)


def save(kind, record):
    """Save one event. Never raises: statistics must not break the app."""
    try:
        now = _now()
        record = dict(record, v=1, type=kind, ts=now.strftime("%Y-%m-%dT%H:%M:%SZ"))
        storage.put_json(f"{RAW}{now:%Y-%m-%d}/{kind}-{now:%H%M%S}-{uuid.uuid4().hex[:8]}.json", record)
    except Exception as e:
        print("usage record failed:", repr(e))


def ping(event):
    headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
    agent = headers.get("user-agent", "")
    if agent and not any(m in agent.lower() for m in BOT_MARKERS):
        ip = event.get("requestContext", {}).get("http", {}).get("sourceIp", "")
        save("visit", {"visitor": _hash("visit", _now().strftime("%Y-%m-%d"), ip, agent)})
    return {"statusCode": 204, "headers": {"cache-control": "no-store"}, "body": ""}


def analysis_record(user, job, result=None, seconds=None, error=None):
    """Anonymous summary of one analysis job (result is analysis.run's output, or None on failure)."""
    import places
    st = job.get("stations", [])
    rec = {"user": user_id(user), "contest": job.get("contest"),
           "contestName": job.get("contest_name"), "stations": len(st),
           "categories": [s["category"]["type"] for s in st],
           "positionKinds": [s.get("position", {}).get("kind", "none") for s in st],
           "cabrillo": sum(1 for s in st if s.get("cabrillo")), "outputs": list(job.get("formats", [])),
           "skimmerRegions": list(job.get("regions") or []),
           "seconds": seconds, "status": "error" if error else "ok"}
    if error:
        rec["error"] = error
    if result and result["meta"].get("logs_only"):
        meta, ls = result["meta"], result["tables"].get("log_summary")
        rec.update(mode=meta["mode"], year=meta["start"][:4], logsOnly=True, logs=len(meta["calls"]),
                   qsos=int(ls.qsos.sum()) if ls is not None else 0)
    elif result:
        T, meta = result["tables"], result["meta"]
        k = T["spots_kept"]
        rec.update(mode=meta["mode"], year=meta["start"][:4], spots=int(len(k)), heard=len(meta["heard"]),
                   notHeard=len(meta["not_heard"]),
                   bands={b: int(n) for b, n in k.band.value_counts().items()},
                   regions={r: int(n) for r, n in k.groupby("region", observed=True).skimmer.nunique().items()},
                   skimmers=int(k.skimmer.nunique()))
        pos = {s["call"]: (s.get("lat"), s.get("lon")) for s in st}
        paths = Counter()
        for (call, grid), n in k.groupby(["call", "grid"], observed=True).size().items():
            a, b = pos.get(call, (None, None)), places.grid_to_latlon(grid)
            if a[0] is None or not b:
                continue
            paths[(round(float(a[0])), round(float(a[1])), round(b[0]), round(b[1]))] += int(n)
        rec["paths"] = [[*p, n] for p, n in paths.most_common(400)]
    return rec


# ------------------------------------------------------------------ aggregation
def _list(prefix):
    if storage.MODE == "local":
        root = storage.LOCAL_ROOT / prefix
        return sorted(str(p.relative_to(storage.LOCAL_ROOT)) for p in root.rglob("*.json")) if root.exists() else []
    keys = []
    for page in storage.s3().get_paginator("list_objects_v2").paginate(Bucket=storage.BUCKET, Prefix=prefix):
        keys += [o["Key"] for o in page.get("Contents", [])]
    return keys


def _compact(today):
    by_day = defaultdict(list)
    for key in _list(RAW):
        day = key[len(RAW):].split("/", 1)[0]
        if day < today:
            by_day[day].append(key)
    for day, keys in sorted(by_day.items()):
        dk = f"{DAILY}{day}.json"
        daily = storage.get_json(dk, default={"date": day, "events": [], "visits": 0, "visitors": []})
        visitors = set(daily.get("visitors", []))
        for key in keys:
            rec = storage.get_json(key)
            if rec.get("type") == "visit":
                daily["visits"] = daily.get("visits", 0) + 1
                visitors.add(rec.get("visitor"))
            else:
                daily["events"].append(rec)
        daily["visitors"] = sorted(v for v in visitors if v)
        storage.put_json(dk, daily)
        for key in keys:
            storage.delete(key)


def _load(today):
    days = {}
    for key in _list(DAILY):
        d = storage.get_json(key)
        days[d["date"]] = d
    live = {"date": today, "events": [], "visits": 0, "visitors": []}
    vis = set()
    for key in _list(f"{RAW}{today}/"):
        rec = storage.get_json(key)
        if rec.get("type") == "visit":
            live["visits"] += 1
            vis.add(rec.get("visitor"))
        else:
            live["events"].append(rec)
    live["visitors"] = sorted(v for v in vis if v)
    if live["events"] or live["visits"]:
        days[today] = live
    return days


def _pct(values, q):
    if not values:
        return None
    values = sorted(values)
    return values[min(len(values) - 1, int(round(q * (len(values) - 1))))]


def build_stats(days, today, rbn_days=()):
    ev = [e for d in sorted(days) for e in days[d].get("events", [])]
    an = [e for e in ev if e.get("type") == "analysis"]
    ok = [a for a in an if a.get("status") == "ok"]
    ups = [e for e in ev if e.get("type") == "rbn_upload"]
    users = Counter(a["user"] for a in an if a.get("user"))
    secs = [a["seconds"] for a in ok if a.get("seconds") is not None]
    cutoff = (dt.date.fromisoformat(today) - dt.timedelta(days=29)).isoformat()
    first = min(days) if days else today
    start = max(dt.date.fromisoformat(first), dt.date.fromisoformat(today) - dt.timedelta(days=DAYS_SHOWN - 1))
    daily, d = [], start
    while d.isoformat() <= today:
        day = days.get(d.isoformat(), {})
        e = day.get("events", [])
        daily.append({"date": d.isoformat(), "comparisons": sum(1 for x in e if x.get("type") == "analysis"),
                      "uploads": sum(1 for x in e if x.get("type") == "rbn_upload"),
                      "visits": day.get("visits", 0), "visitors": len(day.get("visitors", []))})
        d += dt.timedelta(days=1)
    monthly = {}
    for key, day in days.items():
        m = monthly.setdefault(key[:7], {"month": key[:7], "visits": 0, "comparisons": 0, "uploads": 0,
                                         "spots": 0, "_users": set()})
        m["visits"] += day.get("visits", 0)
        for e in day.get("events", []):
            if e.get("type") == "analysis":
                m["comparisons"] += 1
                m["spots"] += e.get("spots", 0) or 0
                if e.get("user"):
                    m["_users"].add(e["user"])
            elif e.get("type") == "rbn_upload":
                m["uploads"] += 1
    mrows = []
    for m in sorted(monthly.values(), key=lambda r: r["month"]):
        m["users"] = len(m.pop("_users"))
        mrows.append(m)
    counts = lambda it: dict(Counter(it).most_common())  # noqa: E731
    bands, regions = Counter(), Counter()
    for a in ok:
        bands.update(a.get("bands", {}))
        regions.update(a.get("regions", {}))
    return {
        "generated": _now().strftime("%Y-%m-%dT%H:%M:%SZ"), "firstDay": first if days else None,
        "totals": {
            "comparisons": len(an), "comparisons30d": sum(1 for x in an if x.get("ts", "")[:10] >= cutoff),
            "ok": len(ok), "errors": len(an) - len(ok), "users": len(users),
            "visits": sum(x.get("visits", 0) for x in days.values()),
            "visitors": sum(len(x.get("visitors", [])) for x in days.values()),
            "spots": sum(a.get("spots", 0) or 0 for a in ok), "stations": sum(a.get("stations", 0) for a in an),
            "rbnUploads": len(ups), "rbnDays": len(rbn_days),
            "cabrillo": sum(1 for e in ev if e.get("type") == "cabrillo"),
            "extensions": sum(1 for e in ev if e.get("type") == "extension"),
            "medianSeconds": _pct(secs, 0.5), "p90Seconds": _pct(secs, 0.9),
        },
        "daily": daily, "monthly": mrows,
        "contests": counts(a.get("contestName") or a.get("contest") for a in an),
        "modes": counts(a.get("mode") for a in ok if a.get("mode")),
        "outputs": counts(o for a in an for o in a.get("outputs", [])),
        "stationsPer": dict(sorted(Counter(str(a.get("stations")) for a in an).items())),
        "categories": counts(c for a in an for c in a.get("categories", [])),
        "positionKinds": counts(p for a in an for p in a.get("positionKinds", [])),
        "withCabrillo": {"With Cabrillo logs": sum(1 for a in an if a.get("cabrillo")),
                         "RBN only": sum(1 for a in an if not a.get("cabrillo"))},
        "bands": dict(bands.most_common()), "regions": dict(regions.most_common()),
        "uploads": counts(u.get("status") for u in ups),
        "rbnDaysList": sorted(rbn_days)[-60:],
        "errors": counts(a.get("error", "").split(":")[0] for a in an if a.get("status") == "error"),
        "repeatUsers": {"1 comparison": sum(1 for n in users.values() if n == 1),
                        "2–5": sum(1 for n in users.values() if 2 <= n <= 5),
                        "6+": sum(1 for n in users.values() if n >= 6)},
    }


def build_background(days, skimmer_csv=None):
    """Paths (station -> skimmer, 1-degree cells, summed spots) from every comparison, plus all RBN nodes."""
    paths, n = Counter(), 0
    for day in days.values():
        for a in day.get("events", []):
            if a.get("type") == "analysis" and a.get("status") == "ok":
                n += 1
                for la, lo, kla, klo, s in a.get("paths", []):
                    paths[(la, lo, kla, klo)] += s
    nodes = set()
    if skimmer_csv:
        import csv
        import io
        for r in csv.DictReader(io.StringIO(skimmer_csv)):
            try:
                nodes.add((round(float(r["lat"])), round(float(r["lon"]))))
            except (TypeError, ValueError):
                pass
    return {"generated": _now().strftime("%Y-%m-%dT%H:%M:%SZ"), "comparisons": n,
            "spots": sum(paths.values()), "paths": [[*k, v] for k, v in paths.most_common(1500)],
            "nodes": sorted(nodes)}


def _publish(key, obj):
    body = json.dumps(obj, separators=(",", ":")).encode()
    if storage.MODE == "local":
        p = storage.LOCAL_ROOT / "website" / key
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(body)
        return
    storage.s3().put_object(Bucket=WEBSITE_BUCKET, Key=key, Body=body, ContentType="application/json",
                            CacheControl="public, max-age=300")


def aggregate():
    today = _now().strftime("%Y-%m-%d")
    _compact(today)
    days = _load(today)
    rbn_days = storage.list_prefixes("rbn/parquet/")
    sk = None
    if rbn_days:
        try:
            sk = storage.get_bytes(f"rbn/parquet/{rbn_days[-1]}/skimmers.csv").decode()
        except Exception:
            pass
    stats = build_stats(days, today, rbn_days)
    _publish("stats/data.json", stats)
    _publish("stats/bg.json", build_background(days, sk))
    return {"comparisons": stats["totals"]["comparisons"], "visits": stats["totals"]["visits"]}

