"""Invitation requests from the sign-in page (no sign-in needed).

Anyone can ask for an invitation with their email address and call sign. The request is stored for 90 days and
the admins get an email (through the stack's alert topic) with the command that sends the invitation. Nothing is
emailed to the address given, so the form can't be used to send mail to someone else, and the answer is the same
whether or not the address already has an account.

Abuse limits: a hidden field that people leave empty, a minimum time on the page, 3 requests a day from one
network address, one request a week for one email address, and 25 requests a day in all.

  pk INVREQ                 sk <iso time>#<id>         email, call, note, ip (hashed), expires
  pk INVREQ#EMAIL#<hash>    sk req                     expires (one request a week for that address)
  pk INVREQ#IP#<hash>#<day> sk n                       n, expires
  pk INVREQ#DAY#<day>       sk n                       n, expires
"""
import datetime as dt
import os
import re
import time
import uuid

import db
import usage

EMAIL_RE = re.compile(r"^[^@\s<>,;\"]{1,64}@[A-Za-z0-9.-]{1,253}\.[A-Za-z]{2,24}$")
CALL_RE = re.compile(r"^(?=.*[0-9])(?=.*[A-Z])[A-Z0-9]{3,10}(/[A-Z0-9]{1,6})*$")
MAX_NOTE = 500
PER_IP_DAY = 3
PER_DAY = 25
EMAIL_DAYS = 7
KEEP_DAYS = 90
MIN_SECONDS = 3           # a person takes longer than this to fill in the form
ALERT_TOPIC_ARN = os.environ.get("ALERT_TOPIC_ARN", "")
SITE = os.environ.get("SITE_URL", "https://rbncompare.microwavedx.com")
DONE = "Thanks. Your request has been sent. If it is approved, an email with a temporary password will follow."


class Refused(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status, self.message = status, message


def _clean(s, n):
    return re.sub(r"[\x00-\x1f\x7f]+", " ", str(s or "")).strip()[:n]


def _ip(event):
    return event.get("requestContext", {}).get("http", {}).get("sourceIp", "")


def _notify(req):
    if not ALERT_TOPIC_ARN:
        return
    import boto3
    lines = [f"Invitation request for {SITE}", "",
             f"Email:     {req['email']}", f"Call sign: {req['call']}"]
    if req.get("note"):
        lines += [f"Note:      {req['note']}"]
    lines += ["", "To invite, from the rbncompare folder:", f"  ./invite-user.sh {req['email']}", "",
              "Requests are kept for 90 days. Ignore this email to decline; the requester is not told."]
    boto3.client("sns").publish(TopicArn=ALERT_TOPIC_ARN, Subject=f"rbncompare invitation request: {req['call']}",
                                Message="\n".join(lines))


def request(b, event):
    """Store an invitation request and tell the admins. Returns the message for the page."""
    if _clean(b.get("website"), 200):                     # hidden field: filled in by bots
        return DONE
    try:
        shown = float(b.get("elapsed") or 0)
    except (TypeError, ValueError):
        shown = 0
    if shown < MIN_SECONDS:
        return DONE
    email = _clean(b.get("email"), 254).lower()
    call = _clean(b.get("call"), 20).upper().replace(" ", "")
    note = _clean(b.get("note"), MAX_NOTE)
    if not EMAIL_RE.match(email):
        raise Refused(400, "enter a valid email address")
    if not CALL_RE.match(call):
        raise Refused(400, "enter your call sign")

    day = db.today()
    ip = usage._hash("invreq", _ip(event))
    if not db.bump(f"INVREQ#IP#{ip}#{day}", "n", PER_IP_DAY, 2 * 86400):
        raise Refused(429, "too many requests from this network today; try again tomorrow")
    if not db.bump(f"INVREQ#DAY#{day}", "n", PER_DAY, 2 * 86400):
        raise Refused(429, "the site has had a lot of requests today; please try again tomorrow")
    seen = f"INVREQ#EMAIL#{usage._hash('invreq-email', email)}"
    if db.get(seen, "req"):
        return DONE                                       # already asked this week: same answer, no new email
    now = int(time.time())
    db.put({"pk": seen, "sk": "req", "expires": now + EMAIL_DAYS * 86400})
    req = {"pk": "INVREQ", "sk": f"{dt.datetime.now(dt.UTC).isoformat(timespec='seconds')}#{uuid.uuid4().hex[:8]}",
           "email": email, "call": call, "note": note, "ip": ip, "expires": now + KEEP_DAYS * 86400}
    db.put(req)
    try:
        _notify(req)
    except Exception as e:  # the request is stored either way
        print(f"invitation request notify failed: {type(e).__name__}: {e}")
    usage.save("invite_request", {})
    return DONE
