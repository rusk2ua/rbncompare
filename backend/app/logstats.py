"""What a Cabrillo log adds to the RBN comparison: the score and where it came from, running against search and
pounce, off time, and the race between two stations over the weekend.

Countries, continents and CQ zones come from the Contest Country Files (cty.dat, the release in force when the
contest started: ctyfiles.py; www.country-files.com; MIT license, data/cty_LICENSE.txt). Scoring is coded for the contests in SCORING, from the
sponsors' rules (checked 2026-12-09):
  CQ WW DX CW and SSB (cqww.com/rules.htm, IV): different continents 3 points; same continent, different countries
    1 point, but 2 points between different countries in North America; same country 0 points (still counts for
    multipliers). Multipliers: zones and countries (DXCC plus WAE plus IG9/IH9), each once per band.
  CQ WW RTTY (cqwwrtty.com/rules.htm, IV): different continents 3, same continent 2, same country 1. Multipliers:
    zones, countries, and W/VE QTHs (48 contiguous states, DC, 14 Canadian areas), each once per band.
  ARRL International DX CW and SSB (arrl.org/arrl-dx, rules PDF version 2.0, checked 2026-12-10): W/VE stations work
    only DX and DX stations only W/VE (2.3; KH6, KL7, CY9 and CY0 are DX); every QSO 3 points (5.1). W/VE stations
    count DXCC entities except USA and Canada (5.2.2); DX stations count the 48 contiguous states, DC, and the
    Canadian provinces and territories plus Labrador (5.2.3, 5.2.3.1); each once per band. WAE-only entities in
    cty.dat (4U1V, GM/s, IG9, IT9, JW/b, TA1) count as their DXCC entity.
  CQ WPX CW and SSB (cqwpx.com/rules.htm, read 2026-12-10), V.B: other continent 3 points (6 on 40, 80, 160); same
    continent, other country 1 (2), but 2 (4) between countries in North America; same country 1 on any band. WPX
    RTTY (cqwpxrtty.com/rules.htm): other continent 3 (6 on 40 and 80), same continent 2 (4), same country 1 (2).
    Multipliers (V.C): prefixes, once in the contest whatever the band (wpx_prefix).
  NAQP CW, SSB and RTTY (ncjweb.com/NAQP-Rules.pdf, 2026 rules as printed in NCJ October/November 2025, read again
    2026-12-12): 1 point per valid QSO, which must have a North American station at one end (rules 3, 12); each
    station once per band (12). Multipliers (11) are the 50 states (with Alaska and Hawaii), DC, the 13 Canadian
    provinces and territories (Labrador is part of Newfoundland-Labrador), and other North American DXCC entities,
    logged by their standard DXCC prefix, each once per band; Hawaii is North American (3). Non-North American
    countries and maritime and aeronautical mobiles score the QSO but no multiplier. Bands 160 to 10 m, no 160 m in
    RTTY (8). Single ops (SO and SOA) may operate 10 of the 12 hours; a gap counts as off time when the QSOs either
    side are at least 31 minutes apart (5.A.v, 5.B.v). Multi-two: after the first QSO on a band, a transmitter may not
    change band for 10 full minutes, and QSOs on the other band before then don't count (5.C.vi).
  ARRL Sweepstakes CW and Phone (arrl.org/sweepstakes, rules version 2.2, read 2026-12-10): W/VE stations work only
    W/VE (2.1), each station once whatever the band (2.2), 2 points per QSO (5.1); multipliers are the 85 ARRL/RAC
    sections, once in the contest (5.2). QSOs after 24 hours of operating don't count (1.1, 1.2): a gap counts as off
    time when the QSOs on either side are at least 31 minutes apart (30 empty minutes; the information package).
Other contests get everything except points and multipliers. A dupe (same call on the same band) scores nothing.
"""
import pathlib
import re

import numpy as np
import pandas as pd

DATA = pathlib.Path(__file__).parent / "data"
CTY_RELEASE = "Contest Country Files release 3639 (30 November 2026)"   # the release in use (use_cty; ctyfiles.py)
STATES = set("AL AZ AR CA CO CT DE FL GA ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR "
             "PA RI SC SD TN TX UT VT VA WA WV WI WY DC".split())
# CQ WW RTTY's 14 Canadian areas (rules IV.C.3); NL and PE are the USPS forms of NF and PEI.
CANADA = {"NB", "NS", "QC", "ON", "MB", "SK", "AB", "BC", "NT", "NWT", "NF", "NL", "LB", "NU", "YT", "PE", "PEI"}
ALIASES = {"NWT": "NT", "NL": "NF", "PE": "PEI"}
RUN_KHZ = 0.5       # a QSO within this of the one before or after it on the band, ...
RUN_GAP_MIN = 15    # ... and within this many minutes, was made on a held (CQ) frequency
OFF_MIN = 60        # an off time is 60 minutes or more with no QSO logged: CQ WW rule V.B.1 (Classic overlay; single
                    # ops have no time limit, V.A.1); cqww.com/rules.htm, checked 2026-12-10
HELD_GAP_MIN = 10   # a run frequency stays held from one run QSO on it to the next no more than this apart,
HELD_MIN_QSOS = 3   # ... once it has at least this many run QSOs (bands running at once)
MULTI_SPAN_MIN = 10 # stretches with three or more held run frequencies shorter than this are not listed
SCORING = {
    "cqww-cw": dict(name="CQ WW", pts=dict(cont=3, same_cont=1, na=2, same=0), mults=("zone", "country")),
    "cqww-ssb": dict(name="CQ WW", pts=dict(cont=3, same_cont=1, na=2, same=0), mults=("zone", "country")),
    "cqww-rtty": dict(name="CQ WW RTTY", pts=dict(cont=3, same_cont=2, na=2, same=1),
                      mults=("zone", "country", "qth")),
    "cqwpx-cw": dict(name="CQ WPX", kind="wpx", wpx=dict(cont=3, same_cont=1, na=2, same=1, same_low=1),
                     mults=("prefix",)),
    "cqwpx-ssb": dict(name="CQ WPX", kind="wpx", wpx=dict(cont=3, same_cont=1, na=2, same=1, same_low=1),
                      mults=("prefix",)),
    "cqwpx-rtty": dict(name="CQ WPX RTTY", kind="wpx", wpx=dict(cont=3, same_cont=2, na=2, same=1, same_low=2),
                       mults=("prefix",)),
    "naqp-cw": dict(name="NAQP", kind="naqp", mults=("naqp",)),
    "naqp-ssb": dict(name="NAQP", kind="naqp", mults=("naqp",)),
    "naqp-rtty": dict(name="NAQP", kind="naqp", mults=("naqp",)),
    "ss-cw": dict(name="Sweepstakes", kind="ss", mults=("section",)),
    "ss-ssb": dict(name="Sweepstakes", kind="ss", mults=("section",)),
    "arrldx-cw": dict(name="ARRL DX", arrldx=True, mults=("dxcc", "sp")),
    "arrldx-ssb": dict(name="ARRL DX", arrldx=True, mults=("dxcc", "sp")),
}
WVE = {"K", "VE"}   # cty.dat primary prefixes of the USA and Canada (KH6, KL7, CY9, CY0 are their own entities)
WAE_DXCC = {"4U1V": "OE", "GM/s": "GM", "IG9": "I", "IT9": "I", "JW/b": "JW", "TA1": "TA"}
MTYPES = ("zone", "country", "qth", "dxcc", "sp", "prefix", "naqp", "section")
# ARRL DX uses the ARRL's own names (rules 5.2.2, 5.2.3)
MULT_LABEL = {"zone": "zones", "country": "countries", "qth": "W/VE QTHs", "dxcc": "DXCC entities",
              "sp": "states and provinces", "prefix": "prefixes", "naqp": "multipliers", "section": "sections"}
MULT_ONE = {"zone": "zone", "country": "country", "qth": "W/VE QTH", "dxcc": "DXCC entity", "sp": "state or province", "prefix": "prefix",
            "naqp": "multiplier", "section": "section"}
LOW_BANDS = {"160m", "80m", "40m"}
NAQP_CANADA = {"BC", "AB", "SK", "MB", "ON", "QC", "NB", "NS", "PE", "NL", "YT", "NT", "NU"}
NAQP_ALIASES = {"NF": "NL", "PEI": "PE", "NWT": "NT", "LB": "NL", "PQ": "QC", "QUE": "QC", "YK": "YT",
                "KH6": "HI", "KL7": "AK", "KL": "AK"}
NAQP_SO_HOURS = 10      # NAQP 5.A.v, 5.B.v: single ops may operate 10 of the 12 hours
NAQP_M2_BAND_MIN = 10   # NAQP 5.C.vi: a multi-two transmitter stays on a band 10 full minutes from its first QSO there
SS_ALIASES = {"GTA": "GH", "NT": "TER", "YT": "TER", "NU": "TER", "NWT": "TER"}
SS_HOURS = 24
CONTINENTS = ["EU", "NA", "AS", "SA", "AF", "OC"]
_CTY = None
_CTY_CACHE = {}
_CTY_NUM = 3639
CTY_CHOICE = None   # ctyfiles.choose() for the contest in use


def use_cty(start):
    """Switch lookups to the release for a contest starting at `start` (ctyfiles.choose); returns its label."""
    import ctyfiles
    global _CTY, _CTY_NUM, CTY_RELEASE, CTY_CHOICE
    CTY_CHOICE = ctyfiles.choose(start)
    num, date = CTY_CHOICE["use"]
    if num != _CTY_NUM:
        _CTY_NUM, _CTY = num, _CTY_CACHE.get(num)
    CTY_RELEASE = ctyfiles.label(num, date)
    return CTY_RELEASE


def cty():
    """{"pre": {prefix: entity tuple}, "exact": {call: entity tuple}}; entity = (prefix, name, CQ zone, continent)."""
    global _CTY
    if _CTY is None:
        pre, exact = {}, {}
        import ctyfiles
        for block in ctyfiles.text(_CTY_NUM).split(";"):
            f = [x.strip() for x in block.strip().split(":")]
            if len(f) < 9:
                continue
            name, cq, cont, prim = f[0], int(f[1]), f[3], f[7].lstrip("*")
            for a in f[8].replace("\n", " ").split(","):
                m = re.match(r"\s*(=?)([A-Z0-9/]+)(.*)", a)
                if not m:
                    continue
                eq, p, ov = m.groups()
                z, c = re.search(r"\((\d+)\)", ov), re.search(r"\{(\w+)\}", ov)
                (exact if eq else pre)[p] = (prim, name, int(z.group(1)) if z else cq, c.group(1) if c else cont)
        _CTY = _CTY_CACHE[_CTY_NUM] = {"pre": pre, "exact": exact}
    return _CTY


def entity_zones():
    """{entity prefix: set of CQ zones its cty.dat entries use}."""
    db = cty()
    if "zones" not in db:
        z = {}
        for e in list(db["pre"].values()) + list(db["exact"].values()):
            z.setdefault(e[0], set()).add(e[2])
        db["zones"] = z
    return db["zones"]


# Countries that span several CQ zones, which cty.dat doesn't always split by prefix (VE7 is zone 3, VK6 zone 29).
MULTI_ZONE = {"United States", "Canada", "European Russia", "Asiatic Russia", "Australia", "China", "Brazil",
              "Argentina", "Chile", "Kazakhstan", "Antarctica", "Indonesia"}


def zone_mismatches(q):
    """Calls worked at least twice, always with the same received zone, that their country never uses in the country
    file: usually special or new calls the file doesn't list (or no longer lists), so the country, and with it a
    multiplier, may be wrong. Most QSOs first: [(call, received zone, country)]."""
    if "zone" not in q or not len(q):
        return []
    ez = entity_zones()
    out = []
    for call, g in q[q.zone.notna()].groupby("call"):
        zs = set(int(z) for z in g.zone)
        e = entity(call) if call else None
        if len(g) < 2 or len(zs) != 1 or e is None or e[1] in MULTI_ZONE:
            continue
        z = zs.pop()
        if z not in ez.get(e[0], {e[2]}):
            out.append((len(g), call, z, e[1]))
    return [(c, z, n) for _, c, z, n in sorted(out, key=lambda x: (-x[0], x[1]))]


def entity(call):
    """(prefix, name, CQ zone, continent) for a call, or None. Portable forms: a short prefix part (VP2E/K2XYZ or
    K2XYZ/VP9) decides, and the first part when both are the same length (VP2V/K2XY); /P, /M, /QRP and the like are ignored; K2XYZ/4 stays in the home entity."""
    db = cty()
    call = call.upper().strip()
    if call in db["exact"]:
        return db["exact"][call]
    parts = [p for p in call.split("/") if p and p not in ("P", "M", "MM", "AM", "QRP", "A", "B", "R", "LH")]
    if not parts:
        return None
    base = max(reversed(parts), key=len)   # equal lengths (VP2V/NN1C): the first part is the prefix
    others = [p for p in parts if p != base and not p.isdigit()]
    c = min(others, key=len) if others else base
    if c in db["exact"]:
        return db["exact"][c]
    if re.fullmatch(r"KG4[A-Z]{1}|KG4[A-Z]{3}", c):
        return db["pre"]["K"]   # only KG4 calls with a two-letter suffix are Guantanamo Bay; KG4W, KG4USN are USA
    for n in range(len(c), 0, -1):
        if c[:n] in db["pre"]:
            return db["pre"][c[:n]]
    return None


def rules_for(contest_id):
    for k, v in SCORING.items():
        if contest_id.startswith(k + "-"):
            return v
    return None


def classify_run(q):
    """True where the QSO was made on a held frequency (running): within RUN_KHZ of the QSO before or after it on the
    same band, within RUN_GAP_MIN minutes. None for logs that don't record the actual frequency."""
    if q.khz.round(0).isin([1800, 3500, 7000, 14000, 21000, 28000]).mean() > 0.5:
        return pd.Series([None] * len(q), index=q.index, dtype=object)
    run = pd.Series(False, index=q.index)
    for _, x in q.groupby("band"):
        k, t = x.khz.to_numpy(), x.time.to_numpy()
        near = np.zeros(len(x), bool)
        if len(x) > 1:
            dk, dt = np.abs(np.diff(k)), np.diff(t) / np.timedelta64(1, "m")
            ok = (dk <= RUN_KHZ) & (dt <= RUN_GAP_MIN)
            near[1:] |= ok
            near[:-1] |= ok
        run[x.index] = near
    return run


def enrich(log, mycall, contest, start, end, header=None):
    """The log's QSOs in the contest period, sorted, with entity, points, dupes, new multipliers and run flag.
    `header` (the Cabrillo header tags) gives the entry category where the rules depend on it (NAQP time limits)."""
    use_cty(start)
    rules = rules_for(contest["id"])
    if rules and rules.get("kind") == "naqp":
        h = header or {}
        rules = dict(rules, bands=contest.get("bands"),
                     operator=h.get("CATEGORY-OPERATOR", "").strip().upper(),
                     transmitter=h.get("CATEGORY-TRANSMITTER", "").strip().upper())
    q = log[(log.time >= start) & (log.time < end) & log.band.notna()].sort_values("time", kind="stable")
    q = q.reset_index(drop=True)
    me = entity(mycall)
    ents = [entity(c) if c else None for c in q.get("call", pd.Series([""] * len(q)))]
    q["country"] = [e[1] if e else None for e in ents]
    q["continent"] = [e[3] if e else None for e in ents]
    q["dupe"] = q.duplicated(["band", "call"]) if "call" in q else False
    q["run"] = classify_run(q)
    if rules is None or me is None or "rcvd" not in q:
        q["pts"] = np.nan
        q["new_mults"] = 0
        return q, None
    if rules.get("arrldx"):
        return _arrldx(q, ents, me, rules)
    if rules.get("kind"):
        q, rules = KINDS[rules["kind"]](q, ents, me, rules)
        for m in MTYPES:
            if f"new_{m}" not in q:
                q[f"new_{m}"] = False
        q["new_mults"] = q[[f"new_{m}" for m in rules["mults"]]].astype(int).sum(axis=1)
        return q, rules
    p = rules["pts"]
    q["pts"] = [0 if d or e is None else p["same"] if e[0] == me[0] else
                (p["na"] if me[3] == "NA" else p["same_cont"]) if e[3] == me[3] else p["cont"]
                for e, d in zip(ents, q.dupe)]
    rc = q.rcvd.map(lambda r: r[1:] if len(r) > 1 else r)  # drop the RST
    q["zone"] = [int(r[0]) if r and r[0].isdigit() else (e[2] if e else None) for r, e in zip(rc, ents)]
    q["qth"] = [ALIASES.get(r[1], r[1]) if len(r) > 1 and (r[1] in STATES or r[1] in CANADA) else None for r in rc]
    ok = ~q.dupe
    q["new_zone"] = ok & q.zone.notna() & ~q.duplicated(["band", "zone"]) if "zone" in rules["mults"] else False
    q["new_country"] = ok & q.country.notna() & ~q.duplicated(["band", "country"])
    q["new_qth"] = False
    if "qth" in rules["mults"]:
        w = q[ok & q.qth.notna()]
        q.loc[w.index, "new_qth"] = ~w.duplicated(["band", "qth"])
    for m in ("zone", "country", "qth"):
        if m not in rules["mults"]:
            q[f"new_{m}"] = False
    q["new_zone"] = q.new_zone & ~q.dupe
    q["new_mults"] = q[[f"new_{m}" for m in rules["mults"]]].astype(int).sum(axis=1)
    return q, rules


def _arrldx(q, ents, me, rules):
    """ARRL DX scoring (see the module docstring): 3 points for each W/VE-DX QSO, DXCC entities for W/VE stations,
    states and provinces for DX stations, once per band."""
    wve = me[0] in WVE
    rules = dict(rules, mults=("dxcc",) if wve else ("sp",))
    ok = pd.Series([bool(e) and not d and (e[0] in WVE) != wve for e, d in zip(ents, q.dupe)], index=q.index)
    q["pts"] = np.where(ok, 3, 0)
    q["zone"] = None
    rc = q.rcvd.map(lambda r: r[1:] if len(r) > 1 else r)
    q["qth"] = [ALIASES.get(r[0], r[0]) if r and (r[0] in STATES or r[0] in CANADA) else None for r in rc]
    q["dxcc"] = [WAE_DXCC.get(e[0], e[0]) if e else None for e in ents]
    for m, col in (("dxcc", "dxcc"), ("sp", "qth")):
        q[f"new_{m}"] = False
        if m in rules["mults"]:
            w = q[ok & q[col].notna()]
            q.loc[w.index, f"new_{m}"] = ~w.duplicated(["band", col])
    for m in ("zone", "country", "qth"):
        q[f"new_{m}"] = False
    q["new_mults"] = q[[f"new_{m}" for m in rules["mults"]]].astype(int).sum(axis=1)
    return q, rules


def wpx_prefix(call):
    """CQ WPX prefix (rules V.C.1): the letters and numbers before the suffix (N8, WD8, HG19, LY1000, 3DA0). A portable
    designator becomes the prefix (VP2V/K2XYZ is VP2, K2XYZ/KH6 is KH6); one with no number gets a 0 after its letters
    (PA/K2XYZ is PA0), and so does a call with no number (RAEM is RA0). K2XYZ/4 is K4 (the call area changes).
    /P, /M, /MM, /AM, /QRP and license-class identifiers (/A, /E, /J) don't count."""
    parts = [p for p in call.upper().split("/") if p and p not in ("P", "M", "MM", "AM", "QRP", "A", "E", "J", "R", "LH")]
    if not parts:
        return None
    base = max(reversed(parts), key=len)
    des = [p for p in parts if p != base]
    m = re.match(r"^(.*?\d+)[A-Z]+$", base)
    home = m.group(1) if m else (base[:2] + "0" if base.isalpha() else base)
    if not des:
        return home
    d = des[0]
    if d.isdigit():
        return re.sub(r"\d+$", d, home)
    m = re.match(r"^(.*?\d+)[A-Z]*$", d)
    return m.group(1) if m else d[:2] + "0"


def _wpx(q, ents, me, rules):
    p = rules["wpx"]
    pts = []
    for e, d, b in zip(ents, q.dupe, q.band):
        low = b in LOW_BANDS
        if d or e is None:
            pts.append(0)
        elif e[0] == me[0]:
            pts.append(p["same_low"] if low else p["same"])
        elif e[3] != me[3]:
            pts.append(p["cont"] * (2 if low else 1))
        else:
            v = p["na"] if me[3] == "NA" and p["na"] != p["same_cont"] and rules["name"] == "CQ WPX" else p["same_cont"]
            pts.append(v * (2 if low else 1))
    q["pts"] = pts
    q["prefix"] = [wpx_prefix(c) if c else None for c in q.call]
    ok = ~q.dupe & q.prefix.notna()
    w = q[ok]
    q["new_prefix"] = False
    q.loc[w.index, "new_prefix"] = ~w.duplicated(["prefix"])
    return q, rules


def _naqp_mult(r, e, call=""):
    """The NAQP multiplier for a QSO (rule 11): the state or province received; else the North American DXCC entity
    whose standard prefix was received (W1ABC in Puerto Rico sends KP4); else the North American entity of the call.
    Maritime and aeronautical mobiles are no multiplier."""
    if call.upper().endswith(("/MM", "/AM")):
        return None
    loc = NAQP_ALIASES.get(r[-1], r[-1]) if r else ""
    if loc in STATES or loc in ("AK", "HI") or loc in NAQP_CANADA:
        return loc
    le = entity(loc) if re.fullmatch(r"[A-Z0-9]{1,4}", loc) else None
    if le and le[0] == loc and le[3] == "NA" and le[0] not in WVE:
        return loc
    if e and e[0] in ("KH6", "KL"):
        return {"KH6": "HI", "KL": "AK"}[e[0]]
    if e and e[3] == "NA" and e[0] not in WVE:
        return e[0]
    return None


def naqp_m2_counted(q):
    """True for the QSOs a multi-two log may count (NAQP 5.C.vi): starting with its first QSO on a band, a transmitter
    may not change band for 10 full minutes, and QSOs it makes on another band before then don't count. Each
    transmitter (the Cabrillo transmitter number) is followed on its own; a log without them is counted in full."""
    out = pd.Series(True, index=q.index)
    if "tx" not in q or q.tx.isna().all():
        return out
    for _, x in q.groupby(q.tx.fillna(-1)):
        band = since = None
        for i, b, t in zip(x.index, x.band, x.time.dt.floor("min")):
            if band is None:
                band, since = b, t
            elif b == band:
                continue
            elif (t - since) >= pd.Timedelta(minutes=NAQP_M2_BAND_MIN):
                band, since = b, t
            else:
                out[i] = False
    return out


def _naqp(q, ents, me, rules):
    na = lambda e: bool(e) and (e[3] == "NA" or e[0] == "KH6")
    i_na = na(me)
    ok = pd.Series([bool(e) and not d and (i_na or na(e)) for e, d in zip(ents, q.dupe)], index=q.index)
    bands = rules.get("bands")
    if bands:
        ok &= q.band.isin(bands)    # rule 8: no 160 m in RTTY
    q["late"] = False
    op = rules.get("operator", "")
    if op == "MULTI-OP":
        if rules.get("transmitter") == "TWO":
            q["late"] = ~naqp_m2_counted(q)
    else:   # single ops, and logs that don't say (Cabrillo's default category here is single op)
        q["late"] = ~pd.Series(ss_counted(q.time, NAQP_SO_HOURS), index=q.index)
    ok &= ~q.late
    q["pts"] = np.where(ok, 1, 0)
    q["naqp"] = [_naqp_mult(r, e, c) for r, e, c in zip(q.rcvd, ents, q.call)]
    w = q[ok & q.naqp.notna()]
    q["new_naqp"] = False
    q.loc[w.index, "new_naqp"] = ~w.duplicated(["band", "naqp"])
    return q, rules


def ss_counted(times, hours=SS_HOURS):
    """True for the QSOs inside the first `hours` of operating (Sweepstakes 1.1, 1.2: 24; NAQP single ops 5.A.v: 10).
    Operating time runs from the first QSO; a gap between QSOs at least 31 minutes apart (30 empty minutes) is off
    time, and the QSO minute after it starts operating again."""
    t = pd.Series(times).dt.floor("min").reset_index(drop=True)
    used, out, prev = 0.0, [], None
    for x in t:
        if prev is not None:
            d = (x - prev).total_seconds() / 60
            used += 1 if d >= 31 else d
        else:
            used = 1
        out.append(used <= hours * 60)
        prev = x
    return out


def _ss(q, ents, me, rules):
    q["dupe"] = q.duplicated(["call"])
    sec = [SS_ALIASES.get(r[-1], r[-1]) if len(r) else None for r in q.rcvd]
    import places
    q["section"] = [x if x in places.SECTIONS else None for x in sec]
    inside = pd.Series(ss_counted(q.time), index=q.index)
    q["late"] = ~inside
    ok = ~q.dupe & q.section.notna() & inside
    q["pts"] = np.where(ok, 2, 0)
    w = q[ok]
    q["new_section"] = False
    q.loc[w.index, "new_section"] = ~w.duplicated(["section"])
    return q, rules


KINDS = {"wpx": _wpx, "naqp": _naqp, "ss": _ss}


def off_periods(q, start, end, minutes=OFF_MIN):
    """Gaps of at least `minutes` with no QSO, including before the first and after the last: [(from, to, hours)]."""
    t = list(q.time.sort_values())
    edges = [start - pd.Timedelta(minutes=1)] + t + [end]
    out = []
    for a, b in zip(edges[:-1], edges[1:]):
        if (b - a) >= pd.Timedelta(minutes=minutes):
            a = max(a, start)
            out.append((a, b, (b - a).total_seconds() / 3600))
    return out


def summary(call, q, rules, start, end, header=None):
    ok = q[~q.dupe]
    off = off_periods(q, start, end)
    hours = (end - start).total_seconds() / 3600
    on = hours - sum(h for *_, h in off)
    s = dict(call=call, qsos=len(ok), dupes=int(q.dupe.sum()), on_hours=round(on, 1),
             off_hours=round(hours - on, 1), off_periods=len(off),
             longest_off_from=str(max(off, key=lambda o: o[2])[0]) if off else None,
             longest_off_hours=round(max(o[2] for o in off), 1) if off else 0.0,
             qsos_per_on_hour=round(len(ok) / on, 1) if on else None)
    if q.run.notna().all():
        r = ok[ok.run.astype(bool)]
        s.update(run_qsos=len(r), sp_qsos=len(ok) - len(r), run_share=round(len(r) / max(1, len(ok)), 3))
    if rules:
        pts = int(ok.pts.sum())
        mults = {m: int(q[f"new_{m}"].sum()) for m in rules["mults"]}
        total = sum(mults.values())
        s.update(points=pts, **{f"mult_{m}": v for m, v in mults.items()}, mults=total, score=pts * total,
                 pts_per_qso=round(pts / max(1, len(ok)), 2), qsos_per_mult=round(len(ok) / max(1, total), 1))
        if "run_qsos" in s:
            s.update(run_mults=int(ok[ok.run.astype(bool)].new_mults.sum()),
                     sp_mults=int(ok[~ok.run.astype(bool)].new_mults.sum()))
        zm = [] if rules.get("arrldx") or rules.get("kind") else zone_mismatches(ok)
        s["zone_mismatch"] = "; ".join(f"{c} (zone {z}, looked up as {n})" for c, z, n in zm[:6])
        s["zone_mismatch_calls"] = len(zm)
        claimed = (header or {}).get("CLAIMED-SCORE", "").replace(",", "").strip()
        if claimed.isdigit():
            s["claimed"] = int(claimed)
    return s


def by_band(call, q, rules):
    rows = []
    for b, x in q[~q.dupe].groupby("band"):
        r = dict(call=call, band=b, qsos=len(x))
        if x.run.notna().all():
            r.update(run_qsos=int(x.run.astype(bool).sum()), sp_qsos=int((~x.run.astype(bool)).sum()))
        if rules:
            r.update(points=int(x.pts.sum()), **{f"mult_{m}": int(q[q.band == b][f"new_{m}"].sum())
                                                 for m in rules["mults"]})
            r["mults"] = sum(r[f"mult_{m}"] for m in rules["mults"])
        for c in CONTINENTS:
            r[f"qsos_{c}"] = int((x.continent == c).sum())
        rows.append(r)
    return rows


def race(call, q, start, end, step="10min"):
    """Cumulative QSOs, points, multipliers and score at each step."""
    ok = q[~q.dupe].set_index("time")
    idx = pd.date_range(start, end, freq=step)
    g = ok.resample(step, origin=start).agg({"pts": "sum", "new_mults": "sum", "band": "size"})
    g = g.reindex(idx[:-1], fill_value=0).cumsum()
    out = pd.DataFrame({"call": call, "time": idx[1:], "qsos": g.band.to_numpy(), "points": g.pts.to_numpy(),
                        "mults": g.new_mults.to_numpy()})
    out["score"] = out.points * out.mults
    return out


def activity(call, q, start, step="10min"):
    """QSOs per band per time step, running and search and pounce, and new multipliers."""
    ok = q[~q.dupe].copy()
    ok["slot"] = ok.time.dt.floor(step)
    run = ok.run.astype("boolean").fillna(True) if ok.run.notna().all() else pd.Series(True, index=ok.index)
    ok["kind"] = np.where(run, "run", "sp")
    g = ok.groupby(["band", "slot", "kind"]).agg(qsos=("time", "size"), new_mults=("new_mults", "sum")).reset_index()
    g.insert(0, "call", call)
    return g


def held_runs(q):
    """Held run frequencies: stretches of run QSOs on one band within RUN_KHZ of the stretch's first QSO, each no more
    than HELD_GAP_MIN minutes after the one before, with at least HELD_MIN_QSOS QSOs. [dict(band, khz, start, end,
    qsos)]."""
    out = []
    r = q[(~q.dupe) & q.run.astype("boolean").fillna(False).astype(bool)]
    for b, x in r.groupby("band"):
        cur = None
        for t, k in zip(x.time, x.khz):
            if cur and abs(k - cur["khz"]) <= RUN_KHZ and t - cur["end"] <= pd.Timedelta(minutes=HELD_GAP_MIN):
                cur["end"], cur["qsos"] = t, cur["qsos"] + 1
                continue
            if cur:
                out.append(cur)
            cur = dict(band=b, khz=float(k), start=t, end=t, qsos=1)
        if cur:
            out.append(cur)
    return [h for h in out if h["qsos"] >= HELD_MIN_QSOS]


def run_bands(call, q, start, end):
    """How many run frequencies the station held at once, minute by minute (held_runs). Returns (rows, spans): rows
    per number of bands held (1, 2, 3, ...) with hours, QSOs logged in those minutes and the rate; spans: stretches of
    at least MULTI_SPAN_MIN minutes with three or more held, with each band's frequency, QSOs and new multipliers."""
    if not len(q) or not q.run.notna().all():
        return [], []
    mins = pd.date_range(start, end, freq="1min", inclusive="left")
    bands = sorted(set(q.band))
    held = pd.DataFrame(False, index=mins, columns=bands)
    runs = held_runs(q)
    for h in runs:
        held.loc[h["start"].floor("1min"):h["end"].floor("1min"), h["band"]] = True
    n = held.sum(axis=1)
    ok = q[~q.dupe]
    qn = n.reindex(ok.time.dt.floor("1min")).fillna(0).to_numpy()
    rows = []
    for k in range(1, int(n.max()) + 1 if len(n) else 1):
        m = int((n == k).sum())
        if m:
            nq = int((qn == k).sum())
            rows.append(dict(call=call, bands_held=k, hours=round(m / 60, 2), qsos=nq,
                             qsos_per_hour=round(nq / (m / 60), 1)))
    spans = []
    three = n[n >= 3]
    if len(three):
        block = (three.index.to_series().diff() != pd.Timedelta(minutes=1)).cumsum()
        for _, g in three.groupby(block):
            a, b = g.index[0], g.index[-1] + pd.Timedelta(minutes=1)
            if (b - a) < pd.Timedelta(minutes=MULTI_SPAN_MIN):
                continue
            x = ok[(ok.time >= a) & (ok.time < b)]
            on = [h for h in runs if h["start"] < b and h["end"] >= a]
            per = []
            for band in sorted({h["band"] for h in on}, key=lambda z: -x[x.band == z].shape[0]):
                k = [h["khz"] for h in on if h["band"] == band][0]
                y = x[x.band == band]
                per.append(dict(band=band, khz=k, qsos=len(y), new_mults=int(y.new_mults.sum())))
            spans.append(dict(call=call, start=a, end=b, minutes=int((b - a) / pd.Timedelta(minutes=1)),
                              qsos=len(x), new_mults=int(x.new_mults.sum()),
                              bands="; ".join(f"{p['band']} {p['khz']:.0f} kHz: {p['qsos']} QSOs, {p['new_mults']} "
                                              f"new mults" for p in per)))
    return rows, spans


def busiest_minute(q, a, b):
    """The minute in [a, b) with the most QSOs on three or more bands: (time, [bands in log order]) or None."""
    x = q[(~q.dupe) & (q.time >= a) & (q.time < b)]
    if not len(x):
        return None
    g = x.groupby("time")
    nb = g.band.nunique()
    nb = nb[nb >= 3]
    if not len(nb):
        return None
    t = g.size()[nb.index].idxmax()
    return t, list(x[x.time == t].band)


def analyze(stations, contest, start, end):
    """stations: {call: {"log": DataFrame, "log_header": dict or None}}. Returns tables (or {} without logs)."""
    S, B, R, A, Q, H, M = [], [], [], [], [], [], []
    label = use_cty(start)
    for call, s in stations.items():
        log = s.get("log")
        if log is None or not len(log) or "call" not in log:
            continue
        q, rules = enrich(log, call, contest, start, end, s.get("log_header"))
        if not len(q):
            continue
        S.append(summary(call, q, rules, start, end, s.get("log_header")))
        S[-1]["cty_release"] = label
        w = CTY_CHOICE["want"]
        S[-1]["cty_stale"] = bool(CTY_CHOICE["exact"] and CTY_CHOICE["stale"])
        S[-1]["cty_wanted"] = "" if CTY_CHOICE["exact"] else (
            f"CTY-{w[0]} ({pd.Timestamp(w[1]):%-d %B %Y})" if w else f"the last release before {pd.Timestamp(start):%-d %B %Y}")
        B += by_band(call, q, rules)
        if rules:
            R.append(race(call, q, start, end))
        A.append(activity(call, q, start))
        h, m = run_bands(call, q, start, end)
        H += h
        M += m
        if "tx" in q:
            S[-1]["tx_values"] = int(q.tx.dropna().nunique())
        cols = ["station", "time", "band", "khz", "call", "country", "continent", "dupe", "run", "pts", "new_mults"]
        Q.append(q.assign(station=call)[cols + [f"new_{m}" for m in MTYPES if f"new_{m}" in q]])
    if not S:
        return {}
    T = {"log_summary": pd.DataFrame(S), "log_bands": pd.DataFrame(B),
         "log_activity": pd.concat(A, ignore_index=True), "log_qsos": pd.concat(Q, ignore_index=True)}
    if R:
        T["log_race"] = pd.concat(R, ignore_index=True)
    if H:
        T["log_run_bands"] = pd.DataFrame(H)
    T["log_multi_runs"] = pd.DataFrame(M, columns=["call", "start", "end", "minutes", "qsos", "new_mults", "bands"])
    return T


def lead_changes(race_df, a, b):
    """Times the lead in score changed hands between a and b: [(time, new leader)]."""
    x = race_df[race_df.call == a].set_index("time").score
    y = race_df[race_df.call == b].set_index("time").score
    d = (x - y).dropna()
    d = d[(x > 0) | (y > 0)]
    sign = np.sign(d).replace(0, np.nan).ffill()
    ch = sign[sign.diff().fillna(0) != 0]
    return [(t, a if v > 0 else b) for t, v in ch.items()]
