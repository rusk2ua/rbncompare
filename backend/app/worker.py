"""Background work: RBN ingest (S3 upload events) and analysis jobs (invoked asynchronously by the API)."""
import datetime as dt
import pathlib
import re
import tempfile
import time
import traceback
import urllib.parse
from decimal import Decimal

import contests
import db
import storage


def _f(v):
    return float(v) if isinstance(v, Decimal) else v


# ------------------------------------------------------------------ ingest
def ingest_event(event):
    import ingest
    for rec in event.get("Records", []):
        key = urllib.parse.unquote_plus(rec["s3"]["object"]["key"])
        m = re.match(r"^rbn/incoming/([a-f0-9]{32})\.zip$", key)
        if not m:
            continue
        uid = m.group(1)
        it = db.get(f"UPLOAD#{uid}", "meta") or {}
        db.update(f"UPLOAD#{uid}", "meta", status="processing")
        try:
            with tempfile.TemporaryDirectory() as tmp:
                p = pathlib.Path(tmp) / "rbn.zip"
                storage.download(key, p)
                r = ingest.ingest(p, it.get("filename", "upload.zip"), incoming_key=key)
            msg = r.get("message") or f"Stored {r['rows']:,} CW/RTTY spots for {r['day']}."
            db.update(f"UPLOAD#{uid}", "meta", status=r["status"], day=r["day"], message=msg)
            if r["status"] == "ok":
                db.count_usage("rbn_days_added")
        except ingest.IngestError as e:
            db.update(f"UPLOAD#{uid}", "meta", status="error", message=str(e))
        except Exception as e:
            traceback.print_exc()
            db.update(f"UPLOAD#{uid}", "meta", status="error", message=f"processing failed ({type(e).__name__})")
        finally:
            storage.delete(key)


# ------------------------------------------------------------------ analysis
def analyze(event):
    import analysis
    import cabrillo
    import outputs
    import rbndata
    user, sk = event["user"], event["sk"]
    pk = f"USER#{user}"
    job = db.get(pk, sk)
    if not job:
        return
    started = time.time()
    db.update(pk, sk, status="running")
    try:
        c = contests.get(job["contest"])
        stations = []
        for s in job["stations"]:
            log = None
            if s.get("cabrillo"):
                lg = cabrillo.parse(storage.get_bytes(f"users/{user}/cabrillo/{s['cabrillo']}.log"))
                log = lg["qsos"]
            stations.append({"call": s["call"], "category": s["category"], "lat": _f(s.get("lat")),
                             "lon": _f(s.get("lon")), "position": s.get("position_label", ""), "log": log})
        calls = [s["call"] for s in stations]
        gm, gsrc = rbndata.geomag(c)
        result = analysis.run(c, stations, rbndata.spots(c, calls), rbndata.floors(c), rbndata.conditions(c),
                              rbndata.skimmers(c), gm, rbndata.variants(c, calls))
        result["meta"]["geomag_source"] = gsrc
        base = f"{c['id']}_{'-'.join(x.replace('/', '-') for x in calls)}"
        with tempfile.TemporaryDirectory() as tmp:
            files = outputs.build(result, job["formats"], tmp, base)
            keys = {}
            for f, p in files.items():
                k = f"jobs/{user}/{job['id']}/{p.name}"
                storage.upload(p, k, {"pdf": "application/pdf", "html": "text/html; charset=utf-8",
                                      "png": "image/png", "csv": "application/zip"}.get(
                    f, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"))
                keys[f] = k
        m = result["meta"]
        summary = {"heard": m["heard"], "not_heard": m["not_heard"], "spots_kept": m["spots_kept"],
                   "seconds": round(time.time() - started, 1)}
        db.update(pk, sk, status="done", outputs=keys, summary=summary, finished=dt.datetime.now(dt.UTC).replace(tzinfo=None).isoformat() + "Z")
    except Exception as e:
        traceback.print_exc()
        db.update(pk, sk, status="error", error=f"{type(e).__name__}: {str(e)[:300]}",
                  finished=dt.datetime.now(dt.UTC).replace(tzinfo=None).isoformat() + "Z")
