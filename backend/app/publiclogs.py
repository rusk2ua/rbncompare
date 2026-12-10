"""Sponsors' public logs: where a contest's logs are published, and fetching one when the user asks for it.

Checked 2026-12-10 against the sponsors' public-log pages:
  ARRL (contests.arrl.org/publiclogs.php): showpubliclog.php?cn={code}&yr={year}&call={call} returns the Cabrillo log
    as plain text, or an empty page when there is none. Codes: dxcw, dxph, sscw, ssph, rttyru, 10m, 160m, iaruhf.
  CQ (cqww.com, cqwpx.com, cqwwrtty.com, cqwpxrtty.com, cq160.com): /publiclogs/{year}{cw|ph}/{call}.log (RTTY:
    /publiclogs/{year}/), lower case, with / written as - (9A/DL3NC is 9a-dl3nc.log); a missing log is an HTML page.
NAQP publishes no logs. Logs appear only once the sponsor publishes them, usually with the results.
"""
import re
import urllib.parse
import urllib.request

MAX_BYTES = 5 * 1024 * 1024
TIMEOUT = 8
AGENT = "rbncompare (public-log lookup)"
ARRL = {"arrldx-cw": "dxcw", "arrldx-ssb": "dxph", "ss-cw": "sscw", "ss-ssb": "ssph", "rttyru": "rttyru",
        "arrl10": "10m", "arrl160": "160m", "iaru-hf": "iaruhf"}
CQ = {"cqww-cw": ("cqww.com", "cw"), "cqww-ssb": ("cqww.com", "ph"), "cqwpx-cw": ("cqwpx.com", "cw"),
      "cqwpx-ssb": ("cqwpx.com", "ph"), "cqww-rtty": ("cqwwrtty.com", ""), "cqwpx-rtty": ("cqwpxrtty.com", ""),
      "cq160-cw": ("cq160.com", "cw")}
CALL_RE = re.compile(r"^[A-Z0-9/]{3,15}$")


def _base(contest_id):
    return re.sub(r"-\d{4}(-\d\d)?$", "", contest_id)


def source(contest_id):
    """The site that publishes this contest's logs (arrl.org, cqww.com, ...), or None."""
    b = _base(contest_id)
    return "arrl.org" if b in ARRL else CQ[b][0] if b in CQ else None


def url(contest, call):
    """Where the sponsor publishes this call's log for this contest, or None."""
    b, year, call = _base(contest["id"]), contest["start"][:4], call.upper()
    if not CALL_RE.match(call):
        return None
    if b in ARRL:
        return (f"https://contests.arrl.org/showpubliclog.php?cn={ARRL[b]}&yr={year}&call="
                + urllib.parse.quote(call, safe=""))
    if b in CQ:
        site, mode = CQ[b]
        return f"https://{site}/publiclogs/{year}{mode}/{call.lower().replace('/', '-')}.log"
    return None


def fetch(contest, call):
    """The call's public log for the contest (bytes), or None if the sponsor hasn't published one."""
    u = url(contest, call)
    if not u:
        return None
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": AGENT}), timeout=TIMEOUT) as r:
            data = r.read(MAX_BYTES + 1)
    except Exception:
        return None
    if len(data) > MAX_BYTES or b"START-OF-LOG" not in data[:2000].upper():
        return None
    m = re.search(rb"(?im)^CALLSIGN:\s*(\S+)", data[:5000])
    if not m or m.group(1).decode("ascii", "replace").upper() != call.upper():
        return None
    return data
