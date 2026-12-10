"""Contest Country Files (cty.dat, AD1C, www.country-files.com) by release, for rescoring logs.

A contest is rescored with the release in force when it started (the last one published on or before its start, or
up to GRACE_DAYS after it, which has the contest's calls too), so the special calls announced for it are known. Releases come from two places:
  - bundled with the code (data/, BUNDLED);
  - uploaded by users (the zip from country-files.com), stored at cty/releases/{number}/cty.dat with meta.json.
The site can't look up which releases exist (country-files.com refuses automated requests), so KNOWN lists release
dates read from the release files themselves or from the year's archive page; an uploaded release adds itself. When
the release in force isn't on file, the comparison still runs with the release on file dated nearest the contest,
and the form asks for the right one with a link to that year's archive.
"""
import datetime as dt
import io
import json
import pathlib
import re
import zipfile

import storage

DATA = pathlib.Path(__file__).parent / "data"
BUNDLED = {3534: ("2025-10-16", "cty-3534.dat"), 3639: ("2026-11-30", "cty.dat")}
KNOWN_FILE = DATA / "cty_known.json"
PREFIX = "cty/releases/"
MAX_ZIP = 5 * 1024 * 1024       # a release zip is about 1.4 MB
MAX_DAT = 1024 * 1024           # cty.dat is about 100 kB
ARCHIVE = "https://www.country-files.com/{year}/"


class CtyError(Exception):
    pass


def known():
    """{release number: date string} from KNOWN_FILE, the bundled releases and what's on file."""
    k = {int(n): d for n, d in json.loads(KNOWN_FILE.read_text())["releases"].items()}
    k.update({n: d for n, (d, _) in BUNDLED.items()})
    k.update({n: d for n, d in on_file().items()})
    return k


_ON_FILE = None


def on_file(refresh=False):
    """{release number: date string} for every release usable now (bundled and uploaded)."""
    global _ON_FILE
    if _ON_FILE is None or refresh:
        out = {n: d for n, (d, _) in BUNDLED.items()}
        for name in storage.list_prefixes(PREFIX):
            try:
                out[int(name)] = storage.get_json(f"{PREFIX}{name}/meta.json")["date"]
            except Exception:
                continue
        _ON_FILE = out
    return _ON_FILE


def _day(t):
    t = t if isinstance(t, (dt.date, dt.datetime)) else dt.datetime.fromisoformat(str(t).replace("Z", "+00:00"))
    return t.date() if isinstance(t, dt.datetime) else t


GRACE_DAYS = 7   # a release this soon after the start is as good as the one in force (it has the contest's calls)
STALE_DAYS = 30  # a release this long before the start may not be the one in force: KNOWN is incomplete


def in_force(start, releases=None):
    """(number, date) of the latest release dated no later than GRACE_DAYS after the contest start, or None."""
    d = _day(start) + dt.timedelta(days=GRACE_DAYS)
    c = [(n, s) for n, s in (releases or known()).items() if dt.date.fromisoformat(s) <= d]
    return max(c, key=lambda x: (x[1], x[0])) if c else None


def choose(start):
    """What to rescore a contest with: {"want": (n, date) or None, "use": (n, date), "exact": bool, "year": int}.
    want is the release in force among those known; use is the same among those on file, else the release on file
    dated nearest the start."""
    d = _day(start)
    want = in_force(start)
    have = on_file()
    use = in_force(start, have) or min(have.items(),
                                       key=lambda x: (abs((dt.date.fromisoformat(x[1]) - d).days), x[1]))
    return {"want": want, "use": use, "exact": bool(want and use[0] == want[0]), "year": d.year,
            "stale": bool(want and (d - dt.date.fromisoformat(want[1])).days > STALE_DAYS)}


def status(contest):
    """For the form: which release a contest wants and whether it's on file."""
    c = choose(contest["start_dt"])
    w = c["want"]
    # KNOWN is incomplete, so "want" is the latest release we know of; the form says to check the archive for a newer
    # one when it is well before the contest.
    return {"exact": c["exact"], "want": w[0] if w else None, "want_date": w[1] if w else None,
            "use": c["use"][0], "use_date": c["use"][1],
            "archive": ARCHIVE.format(year=c["year"]), "start": str(_day(contest["start_dt"])),
            "stale": c["stale"]}


def text(number):
    """cty.dat text for a release on file."""
    if number in BUNDLED:
        return (DATA / BUNDLED[number][1]).read_text(encoding="latin-1")
    return storage.get_bytes(f"{PREFIX}{number}/cty.dat").decode("latin-1")


def label(number, date):
    return f"Contest Country Files release {number} ({dt.date.fromisoformat(date):%-d %B %Y})"


def read_zip(data):
    """(number, date, cty.dat bytes) from a release zip, checked: the release line in copyright.txt or README.TXT,
    a cty.dat whose VERyyyymmdd entry matches its date, and enough entities to be a real file."""
    if len(data) > MAX_ZIP:
        raise CtyError("the file is larger than 5 MB; a country-file zip is about 1.4 MB")
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise CtyError("not a zip file: upload the zip downloaded from country-files.com")
    names = {i.filename.lower(): i for i in z.infolist()}
    dat = names.get("cty.dat")
    if dat is None:
        raise CtyError("no cty.dat in this zip: upload the full release zip (cty-NNNN.zip) from country-files.com")
    if dat.file_size > MAX_DAT:
        raise CtyError("cty.dat in this zip is too large to be a country file")
    head = ""
    for n in ("copyright.txt", "readme.txt"):
        if n in names and names[n].file_size < 200_000:
            head += z.read(names[n]).decode("utf-8", "replace")
    m = re.search(r"Country Files #(\d{3,5}) were released on (\d{1,2} \w+ \d{4})", head)
    if not m:
        raise CtyError("can't find the release number in this zip (copyright.txt): is it from country-files.com?")
    number = int(m.group(1))
    date = dt.datetime.strptime(m.group(2), "%d %B %Y").date()
    body = z.read(dat)
    txt = body.decode("latin-1")
    v = re.search(r"=VER(\d{8})", txt)
    if not v or v.group(1) != f"{date:%Y%m%d}":
        raise CtyError(f"cty.dat's version entry doesn't match release {number} of {date:%-d %B %Y}")
    if txt.count(";") < 300:
        raise CtyError("cty.dat in this zip has too few entities to be a country file")
    return number, date.isoformat(), body


def store(data, user=None):
    """Read a release zip and keep its cty.dat. Returns {"number", "date", "new"}."""
    number, date, body = read_zip(data)
    new = number not in on_file()
    if number not in BUNDLED:
        storage.put_bytes(f"{PREFIX}{number}/cty.dat", body, "text/plain")
        storage.put_json(f"{PREFIX}{number}/meta.json",
                         {"number": number, "date": date, "uploaded": dt.datetime.now(dt.UTC).isoformat()[:19] + "Z"})
    on_file(refresh=True)
    return {"number": number, "date": date, "new": new}
