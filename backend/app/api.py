"""HTTP API (API Gateway HTTP API, Cognito JWT authorizer on every route). Light imports only: this function
answers the browser, so it must start fast; the heavy work runs in the ingest and analysis functions."""
import base64
from decimal import Decimal
import datetime as dt
import json
import os
import re
import time
import uuid

import contests
import db
import invites
import places
import storage
import usage

MAX_RBN_BYTES = 250 * 1024 * 1024
MAX_CAB_BYTES = 5 * 1024 * 1024
MAX_STATIONS = 5
RETENTION_DAYS = int(os.environ.get("RESULT_RETENTION_DAYS", "30"))
ANALYSIS_FUNCTION = os.environ.get("ANALYSIS_FUNCTION", "")
FORMATS = ["pdf", "html", "xlsx", "csv", "png"]
CATEGORY_TYPES = ["soab", "sosb", "ms", "m2", "mm", "checklog"]
CALL_RE = re.compile(r"^(?=.*[0-9])(?=.*[A-Z])[A-Z0-9]+(/[A-Z0-9]+)*$")
ID_RE = re.compile(r"^[a-f0-9]{32}$")
FILENAMES = {"pdf": "pdf", "html": "html", "xlsx": "xlsx", "csv": "csv.zip", "png": "png"}
CONTENT_TYPES = {"pdf": "application/pdf", "html": "text/html; charset=utf-8",
                 "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                 "csv": "application/zip", "png": "image/png"}


class HttpError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status, self.message = status, message


def _json_default(o):
    if isinstance(o, Decimal):   # numbers read back from DynamoDB
        return int(o) if o == o.to_integral_value() else float(o)
    return str(o)


def resp(status, body):
    return {"statusCode": status, "headers": {"content-type": "application/json", "cache-control": "no-store"},
            "body": json.dumps(body, default=_json_default)}


def claims(event):
    c = event.get("requestContext", {}).get("authorizer", {}).get("jwt", {}).get("claims", {})
    if not c.get("sub"):
        raise HttpError(401, "sign in first")
    groups = c.get("cognito:groups", "")
    return {"sub": c["sub"], "admin": "admins" in str(groups)}


def body(event):
    b = event.get("body") or "{}"
    if event.get("isBase64Encoded"):
        b = base64.b64decode(b).decode()
    try:
        return json.loads(b)
    except ValueError:
        raise HttpError(400, "request body is not JSON")


# ------------------------------------------------------------------ routes
def me(user, ev):
    return {"limits": db.limits(user["sub"]), "used_today": db.used_today(user["sub"]), "admin": user["admin"],
            "unlimited": user["admin"],
            "extension": db.extension_status(user["sub"]),
            "max_stations": MAX_STATIONS, "formats": FORMATS, "retention_days": RETENTION_DAYS,
            "places": {"state": places.options("state"), "section": places.options("section")}}


def request_extension(user, ev):
    try:
        db.grant_extension(user["sub"])
    except db.ExtensionRefused as e:
        raise HttpError(429, str(e))
    usage.save("extension", {"user": usage.user_id(user["sub"])})
    return me(user, ev)


def list_contests(user, ev):
    """Contests with at least one day of RBN data, and SSB contests (compared from logs only); the calendar goes back
    to 2009, so sending all of it would be hundreds of entries."""
    have = contests.available_days()
    now = dt.datetime.now(dt.UTC)
    import ctyfiles
    import logstats
    out = [contests.public(c, have) for c in contests.load()
           if have & set(contests.days(c)) or (c["mode"] in contests.LOGS_ONLY_MODES and c["start_dt"] <= now)]
    ctyfiles.on_file(refresh=True)
    for c in out:   # the country file each rescored contest wants, and whether it's on file
        if logstats.rules_for(c["id"]):
            c["cty"] = ctyfiles.status(contests.get(c["id"]))
    return {"contests": out,
            "days": sorted(have)}


def list_data(user, ev):
    out = []
    for d in contests.available_days():
        try:
            m = storage.get_json(f"rbn/parquet/{d}/meta.json")
        except Exception:
            continue
        out.append({k: m.get(k) for k in ("day", "rows", "by_mode", "skimmers", "ingested")})
    return {"days": out}


def new_rbn_upload(user, ev):
    b = body(ev)
    size = int(b.get("size") or 0)
    if not 0 < size <= MAX_RBN_BYTES:
        raise HttpError(400, "an RBN daily zip is about 90 MB; files over 250 MB are refused")
    if not str(b.get("filename", "")).lower().endswith(".zip"):
        raise HttpError(400, "upload the RBN daily .zip file as downloaded from reversebeacon.net")
    try:
        db.take(user["sub"], "rbn", unlimited=user["admin"])
    except db.QuotaExceeded:
        raise HttpError(429, f"daily limit reached ({db.LIMITS['rbn']} RBN uploads per day)")
    uid = uuid.uuid4().hex
    key = f"rbn/incoming/{uid}.zip"
    db.put({"pk": f"UPLOAD#{uid}", "sk": "meta", "user": user["sub"], "kind": "rbn", "status": "waiting",
            "filename": str(b["filename"])[:120], "size": size, "created": dt.datetime.now(dt.UTC).replace(tzinfo=None).isoformat() + "Z",
            "expires": int(time.time()) + 30 * 86400})
    return {"id": uid, "post": storage.presign_post(key, MAX_RBN_BYTES, "application/zip", tiered=True)}


def upload_status(user, ev):
    uid = ev["pathParameters"]["id"]
    if not ID_RE.match(uid):
        raise HttpError(404, "no such upload")
    it = db.get(f"UPLOAD#{uid}", "meta")
    if not it or it.get("user") != user["sub"]:
        raise HttpError(404, "no such upload")
    out = {k: it.get(k) for k in ("status", "day", "message", "filename", "kind")}
    if it.get("day"):
        have = contests.available_days()
        out["contests"] = [contests.public(c, have) for c in contests.for_day(it["day"])]
    return out


def new_cabrillo_upload(user, ev):
    b = body(ev)
    size = int(b.get("size") or 0)
    if not 0 < size <= MAX_CAB_BYTES:
        raise HttpError(400, "Cabrillo logs must be under 5 MB")
    try:
        db.take(user["sub"], "cab", unlimited=user["admin"])
    except db.QuotaExceeded:
        raise HttpError(429, f"daily limit reached ({db.LIMITS['cab']} Cabrillo files per day)")
    usage.save("cabrillo", {"user": usage.user_id(user["sub"])})
    uid = uuid.uuid4().hex
    key = f"users/{user['sub']}/cabrillo/{uid}.log"
    return {"id": uid, "post": storage.presign_post(key, MAX_CAB_BYTES, "text/plain")}


def new_cty_upload(user, ev):
    """A country-file release zip from country-files.com: uploaded to cty/incoming/, then read by POST /api/cty/{id}."""
    import ctyfiles
    b = body(ev)
    size = int(b.get("size") or 0)
    if not 0 < size <= ctyfiles.MAX_ZIP or not str(b.get("filename", "")).lower().endswith(".zip"):
        raise HttpError(400, "upload the release zip (cty-NNNN.zip, about 1.4 MB) from country-files.com")
    try:
        db.take(user["sub"], "cab", unlimited=user["admin"])
    except db.QuotaExceeded:
        raise HttpError(429, f"daily limit reached ({db.LIMITS['cab']} log and country-file uploads per day)")
    uid = uuid.uuid4().hex
    return {"id": uid, "post": storage.presign_post(f"cty/incoming/{user['sub']}/{uid}.zip", ctyfiles.MAX_ZIP,
                                                    "application/zip")}


def cty_ingest(user, ev):
    """Read an uploaded release zip, keep its cty.dat for everyone, and return the release."""
    import ctyfiles
    uid = ev["pathParameters"]["id"]
    if not ID_RE.match(uid):
        raise HttpError(404, "no such upload")
    key = f"cty/incoming/{user['sub']}/{uid}.zip"
    if not storage.exists(key):
        raise HttpError(404, "file not uploaded yet")
    try:
        r = ctyfiles.store(storage.get_bytes(key))
    except ctyfiles.CtyError as e:
        raise HttpError(400, f"can't use this file: {e}")
    finally:
        storage.delete(key)
    usage.save("cty", {"user": usage.user_id(user["sub"]), "release": r["number"], "new": r["new"]})
    return r


def public_log_check(user, ev):
    """Which of these calls have a public log from the contest's sponsor: {"source": site, "found": [calls]}.
    Nothing is kept; POST /api/publiclogs fetches one for the comparison when the user accepts it."""
    import publiclogs
    from concurrent.futures import ThreadPoolExecutor
    b = body(ev)
    try:
        c = contests.get(str(b.get("contest", "")))
    except KeyError:
        raise HttpError(400, "unknown contest")
    calls = [str(x).strip().upper() for x in (b.get("calls") or [])][:MAX_STATIONS]
    src = publiclogs.source(c["id"])
    if not src or not calls:
        return {"source": src, "found": []}
    with ThreadPoolExecutor(max_workers=len(calls)) as ex:
        got = list(ex.map(lambda x: publiclogs.fetch(c, x) is not None, calls))
    return {"source": src, "found": [x for x, ok in zip(calls, got) if ok]}


def public_log_fetch(user, ev):
    """Fetch the sponsor's public log for one call and keep it like an uploaded log; returns its summary."""
    import publiclogs
    b = body(ev)
    try:
        c = contests.get(str(b.get("contest", "")))
    except KeyError:
        raise HttpError(400, "unknown contest")
    call = str(b.get("call", "")).strip().upper()
    data = publiclogs.fetch(c, call)
    if data is None:
        raise HttpError(404, f"no public log for {call} from {publiclogs.source(c['id']) or 'the sponsor'}")
    try:
        db.take(user["sub"], "cab", unlimited=user["admin"])
    except db.QuotaExceeded:
        raise HttpError(429, f"daily limit reached ({db.LIMITS['cab']} Cabrillo files per day)")
    uid = uuid.uuid4().hex
    storage.put_bytes(f"users/{user['sub']}/cabrillo/{uid}.log", data, "text/plain")
    usage.save("publiclog", {"user": usage.user_id(user["sub"]), "contest": c["id"]})
    out = _cabrillo_summary(user, uid)
    out["source"] = publiclogs.source(c["id"])
    return out


def cabrillo_summary(user, ev):
    return _cabrillo_summary(user, ev["pathParameters"]["id"])


def _cabrillo_summary(user, uid):
    import cabrillo
    if not ID_RE.match(uid):
        raise HttpError(404, "no such log")
    key = f"users/{user['sub']}/cabrillo/{uid}.log"
    if not storage.exists(key):
        raise HttpError(404, "log not uploaded yet")
    try:
        lg = cabrillo.parse(storage.get_bytes(key))
    except cabrillo.CabrilloError as e:
        raise HttpError(400, f"can't read this log: {e}")
    q = lg["qsos"]
    best = places.best(None, lg["position"])
    return {"id": uid, "call": lg["call"], "category": lg["category"], "position": lg["position"],
            "position_best": {k: best[k] for k in ("kind", "value", "label")},
            "contest": lg["header"].get("CONTEST", ""), "qsos": len(q), "first": q.time.min(), "last": q.time.max(),
            "bands": sorted(q.band.dropna().unique().tolist()), "bad_lines": lg["bad_lines"],
            "modes": {str(k): int(v) for k, v in q["mode"].astype(str).str.upper().value_counts().items()}}


def _station(s, contest, user):
    call = str(s.get("call", "")).strip().upper()
    if not CALL_RE.match(call) or not 3 <= len(call) <= 15:
        raise HttpError(400, f"'{call}' is not a call sign")
    cat = s.get("category") or {}
    if cat.get("type") not in CATEGORY_TYPES:
        raise HttpError(400, f"{call}: choose a category")
    band = cat.get("band")
    if cat["type"] == "sosb" and band not in contest["bands"]:
        band = None   # not given (or not a band of this contest): detected from the spots or the log
    pos = s.get("position") or {}
    if pos.get("kind", "none") not in ("grid", "state", "section", "none"):
        raise HttpError(400, f"{call}: unknown position type")
    cab = s.get("cabrillo")
    if cab and (not ID_RE.match(str(cab)) or not storage.exists(f"users/{user}/cabrillo/{cab}.log")):
        raise HttpError(400, f"{call}: Cabrillo log not found; upload it again")
    logpos = {}
    if cab:
        import cabrillo
        try:
            logpos = cabrillo.parse(storage.get_bytes(f"users/{user}/cabrillo/{cab}.log"))["position"]
        except cabrillo.CabrilloError:
            logpos = {}
    try:
        b = places.best(pos, logpos)    # grid square, then ARRL/RAC section, then state; form or log
    except ValueError as e:
        raise HttpError(400, f"{call}: {e}")
    if pos.get("kind") in ("state", "section") and pos.get("value") and not b["value"]:
        raise HttpError(400, f"{call}: '{pos['value']}' is not a known {pos['kind']}")
    lat, lon, label = b["lat"], b["lon"], b["label"]
    import analysis
    power = analysis.power_of({"type": cat["type"], "power": cat.get("power")}, contest)   # what the contest offers
    return {"call": call, "category": {"type": cat["type"], "band": band if cat["type"] == "sosb" else None,
                                       "power": power},
            "position": {"kind": b["kind"], "value": b["value"][:6], "source": b["source"]}, "lat": lat, "lon": lon,
            "position_label": label, "position_note": b["note"], "cabrillo": cab or None}


def new_job(user, ev):
    b = body(ev)
    try:
        c = contests.get(str(b.get("contest", "")))
    except KeyError:
        raise HttpError(400, "unknown contest")
    pub = contests.public(c)
    logs_only = pub["logs_only"]
    if not pub["analyzed"] and not logs_only:
        raise HttpError(400, f"{c['name']} can't be compared: the RBN only spots CW and RTTY")
    if pub["missing_days"] and not logs_only:
        raise HttpError(400, "RBN data missing for " + ", ".join(pub["missing_days"]) + "; upload those days first")
    st = b.get("stations") or []
    if not 1 <= len(st) <= MAX_STATIONS:
        raise HttpError(400, f"enter 1 to {MAX_STATIONS} stations")
    stations = [_station(s, c, user["sub"]) for s in st]
    if logs_only:
        missing = [s["call"] for s in stations if not s.get("cabrillo")]
        if missing:
            raise HttpError(400, f"{c['name']} is compared from the logs alone (the RBN doesn't spot SSB): upload a "
                                 f"Cabrillo log for {', '.join(missing)}")
    calls = [s["call"] for s in stations]
    if len(set(calls)) != len(calls):
        raise HttpError(400, "each call sign once, please")
    fmts = [f for f in FORMATS if f in (b.get("formats") or [])]
    import analysis
    want = b.get("regions")
    regions = list(analysis.REGIONS) if want is None else [r for r in analysis.REGIONS if r in want]
    if not regions and not logs_only:
        raise HttpError(400, "choose at least one skimmer region")
    if not fmts:
        raise HttpError(400, "choose at least one output")
    try:
        db.take(user["sub"], "jobs", unlimited=user["admin"])
    except db.QuotaExceeded:
        raise HttpError(429, f"daily limit reached ({db.limit(user['sub'], 'jobs')} analyses today); "
                             "you can request more under Your comparisons")
    jid = uuid.uuid4().hex
    now = dt.datetime.now(dt.UTC).replace(tzinfo=None)
    job = {"pk": f"USER#{user['sub']}", "sk": f"JOB#{now.isoformat()}Z#{jid}", "id": jid, "status": "queued",
           "contest": c["id"], "contest_name": c["name"], "stations": stations, "formats": fmts,
           "regions": [] if logs_only else regions, "logs_only": logs_only,
           "created": now.isoformat() + "Z", "expires": int(time.time()) + RETENTION_DAYS * 86400}
    db.put(json.loads(json.dumps(job), parse_float=Decimal))   # DynamoDB stores numbers as Decimal
    payload = {"action": "analyze", "user": user["sub"], "sk": job["sk"]}
    if ANALYSIS_FUNCTION:
        import boto3
        boto3.client("lambda").invoke(FunctionName=ANALYSIS_FUNCTION, InvocationType="Event",
                                      Payload=json.dumps(payload).encode())
    else:   # local development: run inline
        import worker
        worker.analyze(payload)
    return {"id": jid}


def _job_public(it, urls=False):
    out = {k: it.get(k) for k in ("id", "status", "contest", "contest_name", "formats", "regions", "created", "started",
                                  "finished", "error", "summary", "stage", "step", "steps")}
    out["calls"] = [s["call"] for s in it.get("stations", [])]
    out["expires"] = dt.datetime.fromtimestamp(int(it["expires"]), dt.UTC).strftime("%Y-%m-%d") if it.get("expires") else None
    if urls and it.get("status") == "done":
        out["downloads"] = {f: storage.presign_get(k, k.rsplit("/", 1)[-1]) for f, k in (it.get("outputs") or {}).items()}
    return out


def _find_job(user, jid):
    if not ID_RE.match(jid):
        raise HttpError(404, "no such job")
    for it in db.query(f"USER#{user['sub']}", "JOB#", limit=200):
        if it.get("id") == jid:
            return it
    raise HttpError(404, "no such job")


def list_jobs(user, ev):
    return {"jobs": [_job_public(it) for it in db.query(f"USER#{user['sub']}", "JOB#", limit=50)]}


def get_job(user, ev):
    it = _find_job(user, ev["pathParameters"]["id"])
    outs = it.get("outputs") or {}
    if it.get("status") == "done" and len(outs) > 1 and "all" not in outs:
        # Jobs finished before the all-in-one zip existed: build it once, on first request.
        import bundle
        try:
            outs = dict(outs, all=bundle.make(outs, f"{it.get('contest_name', '')}: "
                                                    f"{', '.join(s['call'] for s in it.get('stations', []))}"))
            db.update(it["pk"], it["sk"], outputs=outs)
            it = dict(it, outputs=outs)
        except Exception as e:
            print("bundle failed:", repr(e))
    return _job_public(it, urls=True)


def delete_job(user, ev):
    it = _find_job(user, ev["pathParameters"]["id"])
    for k in (it.get("outputs") or {}).values():
        storage.delete(k)
    for s in it.get("stations", []):
        if s.get("cabrillo"):
            storage.delete(f"users/{user['sub']}/cabrillo/{s['cabrillo']}.log")
    db.delete(it["pk"], it["sk"])
    return {"deleted": it["id"]}


ROUTES = {
    ("GET", "/api/me"): me,
    ("GET", "/api/contests"): list_contests,
    ("POST", "/api/quota/extension"): request_extension,
    ("GET", "/api/data"): list_data,
    ("POST", "/api/uploads/rbn"): new_rbn_upload,
    ("GET", "/api/uploads/{id}"): upload_status,
    ("POST", "/api/uploads/cabrillo"): new_cabrillo_upload,
    ("GET", "/api/cabrillo/{id}"): cabrillo_summary,
    ("POST", "/api/publiclogs/check"): public_log_check,
    ("POST", "/api/publiclogs"): public_log_fetch,
    ("POST", "/api/uploads/cty"): new_cty_upload,
    ("POST", "/api/cty/{id}"): cty_ingest,
    ("POST", "/api/jobs"): new_job,
    ("GET", "/api/jobs"): list_jobs,
    ("GET", "/api/jobs/{id}"): get_job,
    ("DELETE", "/api/jobs/{id}"): delete_job,
}


def handle(event):
    key = (event.get("requestContext", {}).get("http", {}).get("method"), event.get("routeKey", " ").split(" ", 1)[-1])
    if key == ("POST", "/api/ping"):     # anonymous visit counter (no sign-in)
        return usage.ping(event)
    if key == ("POST", "/api/invite-requests"):     # invitation request from the sign-in page (no sign-in)
        try:
            return resp(200, {"message": invites.request(body(event), event)})
        except (HttpError, invites.Refused) as e:
            return resp(e.status, {"error": e.message})
        except Exception as e:
            print(f"invite request failed: {type(e).__name__}: {e}")
            return resp(500, {"error": "something went wrong; please try again later"})
    fn = ROUTES.get(key)
    if not fn:
        return resp(404, {"error": "not found"})
    try:
        return resp(200, fn(claims(event), event))
    except HttpError as e:
        return resp(e.status, {"error": e.message})
    except Exception as e:  # unexpected: log it, keep details out of the response
        print("ERROR", key, repr(e))
        import traceback
        traceback.print_exc()
        return resp(500, {"error": "server error; try again, or tell the site admin"})
