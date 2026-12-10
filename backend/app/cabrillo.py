"""Minimal Cabrillo 3.0 reader: header tags a comparison needs, and the QSO lines' band and time.

Spec: https://wwrof.org/cabrillo/cabrillo-v3-header/ and https://wwrof.org/cabrillo/cabrillo-qso-data/
(checked 2026-12-05). QSO: freq mo date time call rst exch call rst exch [t]; freq is kHz on HF
("1800 or actual frequency in kHz"); date yyyy-mm-dd, time hhmm, both UTC. LOCATION is the ARRL section for
W/VE ("DX" otherwise); GRID-LOCATOR is a Maidenhead square.
"""
import re

import pandas as pd

import places

MAX_BYTES = 5 * 1024 * 1024
# HF band edges in kHz for the bands the RBN reports.
BANDS_KHZ = [("160m", 1800, 2000), ("80m", 3500, 4000), ("40m", 7000, 7300), ("30m", 10100, 10150),
             ("20m", 14000, 14350), ("17m", 18068, 18168), ("15m", 21000, 21450), ("12m", 24890, 24990),
             ("10m", 28000, 29700), ("6m", 50000, 54000)]
CAT_BANDS = {"160M": "160m", "80M": "80m", "40M": "40m", "20M": "20m", "15M": "15m", "10M": "10m"}


class CabrilloError(Exception):
    pass


def band_of(khz):
    for b, lo, hi in BANDS_KHZ:
        if lo <= khz <= hi:
            return b
    return None


def parse(data):
    """Dict with header tags, derived call/category/position, and a QSO DataFrame (time, band, mode, freq)."""
    if len(data) > MAX_BYTES:
        raise CabrilloError("file is larger than 5 MB")
    text = data.decode("utf-8", "replace") if isinstance(data, bytes) else data
    if "START-OF-LOG" not in text.upper():
        raise CabrilloError("not a Cabrillo log (no START-OF-LOG line)")
    head, qsos, bad = {}, [], 0
    for line in text.splitlines():
        if ":" not in line:
            continue
        tag, _, val = line.partition(":")
        tag, val = tag.strip().upper(), val.strip()
        if tag == "QSO":
            f = val.split()
            try:
                khz = float(f[0])
                ts = pd.Timestamp(f"{f[2]} {f[3][:2]}:{f[3][2:4]}")
                qsos.append((ts, band_of(khz), f[1].upper(), khz, f[5:]) + split_qso(f[4:]))
            except Exception:
                bad += 1
        elif tag in ("X-QSO", "SOAPBOX", "ADDRESS"):
            continue
        else:
            head.setdefault(tag, val)
    if not qsos:
        raise CabrilloError("no QSO: lines")
    q = pd.DataFrame(qsos, columns=["time", "band", "mode", "khz", "rest", "call", "sent", "rcvd", "tx"])
    call = head.get("CALLSIGN", "").upper()
    if not re.fullmatch(r"[A-Z0-9/]{3,15}", call):
        raise CabrilloError("missing or invalid CALLSIGN: header")
    return {"call": call, "header": head, "qsos": q.drop(columns="rest"), "bad_lines": bad,
            "category": category(head), "position": position(head, q)}


def split_qso(f):
    """The fields from the sent call on: sent call, sent exchange, received call, received exchange, and an optional
    transmitter number (0 or 1) for multi-transmitter and SO2R logs. The two exchanges have the same number of fields
    in every contest this tool covers, which is how the received call is found. Returns (call, sent, rcvd, tx)."""
    n = len(f)
    tx = None
    if n % 2 and n >= 3 and f[-1] in ("0", "1"):
        tx, f, n = int(f[-1]), f[:-1], n - 1
    k = max(0, (n - 2) // 2)
    if n < 2:
        return ("", (), (), tx)
    return (f[1 + k].upper(), tuple(x.upper() for x in f[1:1 + k]), tuple(x.upper() for x in f[2 + k:]), tx)


def category(h):
    """Map CATEGORY-* tags to the comparison's category choices."""
    op = h.get("CATEGORY-OPERATOR", "").upper()
    band = h.get("CATEGORY-BAND", "ALL").upper()
    tx = h.get("CATEGORY-TRANSMITTER", "").upper()
    if op == "CHECKLOG":
        return {"type": "checklog", "band": None}
    # CATEGORY-POWER: HIGH, LOW or QRP (Cabrillo 3.0); the job keeps it only where the contest offers it
    power = {"HIGH": "high", "LOW": "low", "QRP": "qrp"}.get(h.get("CATEGORY-POWER", "").strip().upper(), "high")
    if op == "MULTI-OP":
        return {"type": {"ONE": "ms", "TWO": "m2", "UNLIMITED": "mm"}.get(tx, "mm"), "band": None, "power": power}
    if band in CAT_BANDS:
        return {"type": "sosb", "band": CAT_BANDS[band], "power": power}
    return {"type": "soab", "band": None, "power": power}


def position(h, q):
    """Best position evidence in the log: GRID-LOCATOR, LOCATION, then the sent exchange."""
    out = {}
    g = h.get("GRID-LOCATOR", "").strip()
    if places.grid_to_latlon(g):
        out["grid"] = g.upper()
    loc = h.get("LOCATION", "").strip().upper()
    if loc in places.SECTIONS:
        out["section"] = loc
    if loc in places.STATES:
        out["state"] = loc
    # Sent exchange tokens (between the sent call and the received call). The sent call is field 4 of the QSO line.
    toks = {}
    for rest in q["rest"].head(50):
        for tok in rest[: max(1, len(rest) // 2)]:
            toks[tok.upper()] = toks.get(tok.upper(), 0) + 1
    for tok, _ in sorted(toks.items(), key=lambda kv: -kv[1]):
        if "grid" not in out and places.grid_to_latlon(tok) and len(tok) in (4, 6) and not tok.isdigit():
            out["grid"] = tok
        if "state" not in out and tok in places.STATES:
            out["state"] = tok
        if "section" not in out and tok in places.SECTIONS:
            out["section"] = tok
    return out
