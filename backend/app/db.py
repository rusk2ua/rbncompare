"""DynamoDB (one on-demand table): daily quotas, upload status, jobs and monthly usage counters.

  pk QUOTA#<user>#<YYYY-MM-DD>  sk rbn|jobs|cab      n (count), expires
  pk UPLOAD#<id>                sk meta              user, kind, status, day, message, ...
  pk USER#<user>                sk JOB#<iso>#<id>    job record (expires with its outputs)
  pk USAGE#<YYYY-MM>            sk rbn|jobs|cab|...  n
Local mode (tests) keeps the same items in a dict.
"""
import datetime as dt
import os
import time

TABLE = os.environ.get("TABLE_NAME", "")
LIMITS = {"rbn": int(os.environ.get("LIMIT_RBN", "4")), "jobs": int(os.environ.get("LIMIT_JOBS", "10")),
          "cab": int(os.environ.get("LIMIT_CAB", "20"))}
# Users may ask for more analyses: granted automatically, EXTENSION_JOBS more for that UTC day, at most
# EXTENSION_MAX_DAYS days in a row (after a day without one, the run starts again).
EXTENSION_JOBS = int(os.environ.get("EXTENSION_JOBS", "3"))
EXTENSION_MAX_DAYS = int(os.environ.get("EXTENSION_MAX_DAYS", "5"))
_tbl = None
_mem = {}


class QuotaExceeded(Exception):
    pass


def table():
    global _tbl
    if _tbl is None:
        import boto3
        _tbl = boto3.resource("dynamodb").Table(TABLE)
    return _tbl


def local():
    return not TABLE


def today():
    return dt.datetime.now(dt.UTC).replace(tzinfo=None).strftime("%Y-%m-%d")


def _ddb(v):
    """DynamoDB takes Decimal, not float."""
    from decimal import Decimal
    if isinstance(v, float):
        return Decimal(str(v))
    if isinstance(v, dict):
        return {k: _ddb(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_ddb(x) for x in v]
    return v


def put(item):
    item = _ddb(item)
    if local():
        _mem[(item["pk"], item["sk"])] = dict(item)
        return
    table().put_item(Item=item)


def get(pk, sk):
    if local():
        return _mem.get((pk, sk))
    return table().get_item(Key={"pk": pk, "sk": sk}).get("Item")


def update(pk, sk, **fields):
    fields = _ddb(fields)
    if local():
        _mem.setdefault((pk, sk), {"pk": pk, "sk": sk}).update(fields)
        return
    names = {f"#{k}": k for k in fields}
    vals = {f":{k}": v for k, v in fields.items()}
    table().update_item(Key={"pk": pk, "sk": sk}, UpdateExpression="SET " + ", ".join(f"#{k} = :{k}" for k in fields),
                        ExpressionAttributeNames=names, ExpressionAttributeValues=vals)


def query(pk, prefix="", newest_first=True, limit=50):
    if local():
        rows = [v for (p, s), v in _mem.items() if p == pk and s.startswith(prefix)]
        return sorted(rows, key=lambda r: r["sk"], reverse=newest_first)[:limit]
    from boto3.dynamodb.conditions import Key
    r = table().query(KeyConditionExpression=Key("pk").eq(pk) & Key("sk").begins_with(prefix),
                      ScanIndexForward=not newest_first, Limit=limit)
    return r.get("Items", [])


def delete(pk, sk):
    if local():
        _mem.pop((pk, sk), None)
        return
    table().delete_item(Key={"pk": pk, "sk": sk})


def _day(offset):
    return (dt.datetime.now(dt.UTC) - dt.timedelta(days=offset)).strftime("%Y-%m-%d")


class ExtensionRefused(Exception):
    pass


def extension_status(user):
    """{granted_today, streak (consecutive days with an extension, ending today or yesterday), can_request}."""
    granted_today = get(f"EXT#{user}", _day(0)) is not None
    streak = 0
    for i in range(0 if granted_today else 1, EXTENSION_MAX_DAYS + 2):
        if get(f"EXT#{user}", _day(i)) is None:
            break
        streak += 1
    return {"granted_today": granted_today, "streak": streak, "extra": EXTENSION_JOBS,
            "max_days": EXTENSION_MAX_DAYS, "can_request": not granted_today and streak < EXTENSION_MAX_DAYS}


def grant_extension(user):
    st = extension_status(user)
    if st["granted_today"]:
        raise ExtensionRefused(f"you already have {EXTENSION_JOBS} extra analyses today")
    if not st["can_request"]:
        raise ExtensionRefused(f"extensions are limited to {EXTENSION_MAX_DAYS} days in a row; ask again tomorrow")
    put({"pk": f"EXT#{user}", "sk": _day(0), "expires": int(time.time()) + 14 * 86400})
    count_usage("extensions")
    return extension_status(user)


def limit(user, kind):
    """Today's limit for this user (the jobs limit includes an extension granted today)."""
    extra = EXTENSION_JOBS if kind == "jobs" and get(f"EXT#{user}", _day(0)) is not None else 0
    return LIMITS[kind] + extra


def limits(user):
    return {k: limit(user, k) for k in LIMITS}


def take(user, kind, unlimited=False):
    """Count one use of today's quota; raises QuotaExceeded when the daily limit is reached. Admins (unlimited)
    are counted but never refused."""
    pk, lim = f"QUOTA#{user}#{today()}", (10 ** 9 if unlimited else limit(user, kind))
    expires = int(time.time()) + 3 * 86400
    if local():
        it = _mem.setdefault((pk, kind), {"pk": pk, "sk": kind, "n": 0})
        if it["n"] >= lim:
            raise QuotaExceeded(kind)
        it["n"] += 1
    else:
        try:
            table().update_item(
                Key={"pk": pk, "sk": kind}, UpdateExpression="ADD n :one SET expires = :e",
                ConditionExpression="attribute_not_exists(n) OR n < :lim",
                ExpressionAttributeValues={":one": 1, ":lim": lim, ":e": expires})
        except table().meta.client.exceptions.ConditionalCheckFailedException:
            raise QuotaExceeded(kind)
    count_usage(kind)


def bump(pk, sk, cap, ttl):
    """Add one to a counter that expires after ttl seconds; False (and no change) once it has reached cap."""
    expires = int(time.time()) + ttl
    if local():
        it = _mem.setdefault((pk, sk), {"pk": pk, "sk": sk, "n": 0})
        if it["n"] >= cap:
            return False
        it["n"] += 1
        it["expires"] = expires
        return True
    try:
        table().update_item(
            Key={"pk": pk, "sk": sk}, UpdateExpression="ADD n :one SET expires = :e",
            ConditionExpression="attribute_not_exists(n) OR n < :cap",
            ExpressionAttributeValues={":one": 1, ":cap": cap, ":e": expires})
        return True
    except table().meta.client.exceptions.ConditionalCheckFailedException:
        return False


def give_back(user, kind):
    """Return a quota unit (used when a request fails before doing any work)."""
    pk = f"QUOTA#{user}#{today()}"
    if local():
        it = _mem.get((pk, kind))
        if it and it["n"] > 0:
            it["n"] -= 1
        return
    try:
        table().update_item(Key={"pk": pk, "sk": kind}, UpdateExpression="ADD n :m",
                            ConditionExpression="n > :z", ExpressionAttributeValues={":m": -1, ":z": 0})
    except Exception:
        pass


def used_today(user):
    out = {}
    for k in LIMITS:
        it = get(f"QUOTA#{user}#{today()}", k)
        out[k] = int(it["n"]) if it else 0
    return out


def count_usage(kind, n=1):
    pk = f"USAGE#{dt.datetime.now(dt.UTC).replace(tzinfo=None):%Y-%m}"
    if local():
        it = _mem.setdefault((pk, kind), {"pk": pk, "sk": kind, "n": 0})
        it["n"] += n
        return
    table().update_item(Key={"pk": pk, "sk": kind}, UpdateExpression="ADD n :n", ExpressionAttributeValues={":n": n})
