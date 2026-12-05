"""Station positions: Maidenhead grids, US states / Canadian provinces, and ARRL/RAC sections.

Positions for states, provinces and sections are approximate centers (for large provinces, the populated south),
good to a few hundred km. They only place a station in the distance bins (<1000 km, 1000-3000 km, ...); the
skimmer-matched comparisons never use them.

Section list: https://contests.arrl.org/contestmultipliers.php?a=wve (checked 2026-12-05): 85 sections, 71 US + 14 RAC.
"""
import re

STATES = {
    "AL": ("Alabama", 32.8, -86.8), "AK": ("Alaska", 61.4, -150.0), "AZ": ("Arizona", 34.2, -111.6),
    "AR": ("Arkansas", 34.9, -92.4), "CA": ("California", 37.2, -119.5), "CO": ("Colorado", 39.0, -105.5),
    "CT": ("Connecticut", 41.6, -72.7), "DE": ("Delaware", 39.0, -75.5), "DC": ("District of Columbia", 38.9, -77.0),
    "FL": ("Florida", 28.6, -82.4), "GA": ("Georgia", 32.7, -83.4), "HI": ("Hawaii", 20.8, -156.3),
    "ID": ("Idaho", 44.4, -114.6), "IL": ("Illinois", 40.0, -89.2), "IN": ("Indiana", 39.9, -86.3),
    "IA": ("Iowa", 42.1, -93.5), "KS": ("Kansas", 38.5, -98.4), "KY": ("Kentucky", 37.5, -85.3),
    "LA": ("Louisiana", 31.1, -92.0), "ME": ("Maine", 45.4, -69.2), "MD": ("Maryland", 39.0, -76.8),
    "MA": ("Massachusetts", 42.3, -71.8), "MI": ("Michigan", 43.3, -84.5), "MN": ("Minnesota", 46.3, -94.3),
    "MS": ("Mississippi", 32.7, -89.7), "MO": ("Missouri", 38.4, -92.5), "MT": ("Montana", 47.0, -109.6),
    "NE": ("Nebraska", 41.5, -99.8), "NV": ("Nevada", 39.3, -116.6), "NH": ("New Hampshire", 43.7, -71.6),
    "NJ": ("New Jersey", 40.2, -74.7), "NM": ("New Mexico", 34.4, -106.1), "NY": ("New York", 42.9, -75.5),
    "NC": ("North Carolina", 35.6, -79.4), "ND": ("North Dakota", 47.5, -100.5), "OH": ("Ohio", 40.3, -82.8),
    "OK": ("Oklahoma", 35.6, -97.5), "OR": ("Oregon", 43.9, -120.6), "PA": ("Pennsylvania", 40.9, -77.8),
    "RI": ("Rhode Island", 41.7, -71.5), "SC": ("South Carolina", 33.9, -80.9), "SD": ("South Dakota", 44.4, -100.2),
    "TN": ("Tennessee", 35.9, -86.4), "TX": ("Texas", 31.5, -99.3), "UT": ("Utah", 39.3, -111.7),
    "VT": ("Vermont", 44.1, -72.7), "VA": ("Virginia", 37.5, -78.8), "WA": ("Washington", 47.4, -120.5),
    "WV": ("West Virginia", 38.6, -80.6), "WI": ("Wisconsin", 44.6, -89.9), "WY": ("Wyoming", 43.0, -107.6),
    "PR": ("Puerto Rico", 18.2, -66.5), "VI": ("US Virgin Islands", 18.0, -64.8),
    "AB": ("Alberta", 53.0, -114.0), "BC": ("British Columbia", 49.8, -122.5), "MB": ("Manitoba", 50.5, -97.5),
    "SK": ("Saskatchewan", 51.5, -106.0), "ON": ("Ontario", 44.5, -79.5), "QC": ("Quebec", 46.5, -72.0),
    "NB": ("New Brunswick", 46.5, -66.2), "NS": ("Nova Scotia", 45.0, -63.0), "PE": ("Prince Edward Island", 46.3, -63.2),
    "NL": ("Newfoundland and Labrador", 48.5, -56.0), "YT": ("Yukon", 61.0, -135.5),
    "NT": ("Northwest Territories", 62.5, -114.4), "NU": ("Nunavut", 63.7, -68.5),
}

# Sections that are a whole state reuse the state's position.
_SECTION_OWN = {
    "EMA": ("Eastern Massachusetts", 42.3, -71.2), "WMA": ("Western Massachusetts", 42.3, -72.6),
    "ENY": ("Eastern New York", 42.3, -73.9), "NLI": ("New York City-Long Island", 40.8, -73.3),
    "NNY": ("Northern New York", 44.3, -75.0), "WNY": ("Western New York", 42.8, -77.8),
    "NNJ": ("Northern New Jersey", 40.8, -74.4), "SNJ": ("Southern New Jersey", 39.7, -74.9),
    "EPA": ("Eastern Pennsylvania", 40.6, -76.0), "WPA": ("Western Pennsylvania", 40.8, -79.5),
    "MDC": ("Maryland-DC", 39.0, -76.8), "NFL": ("Northern Florida", 29.8, -82.7),
    "SFL": ("Southern Florida", 26.4, -80.5), "WCF": ("West Central Florida", 28.0, -82.2),
    "NTX": ("North Texas", 32.9, -97.0), "STX": ("South Texas", 29.5, -97.5), "WTX": ("West Texas", 31.8, -102.4),
    "EB": ("East Bay", 37.8, -122.0), "LAX": ("Los Angeles", 34.2, -118.3), "ORG": ("Orange", 33.8, -117.4),
    "PAC": ("Pacific", 21.3, -157.8), "SB": ("Santa Barbara", 34.6, -120.0), "SCV": ("Santa Clara Valley", 37.3, -121.9),
    "SDG": ("San Diego", 32.9, -116.8), "SF": ("San Francisco", 38.5, -122.8), "SJV": ("San Joaquin Valley", 36.7, -119.7),
    "SV": ("Sacramento Valley", 38.9, -121.4), "EWA": ("Eastern Washington", 47.4, -118.0),
    "WWA": ("Western Washington", 47.6, -122.4), "GH": ("Ontario Golden Horseshoe", 43.4, -79.8),
    "ONE": ("Ontario East", 45.2, -75.8), "ONN": ("Ontario North", 48.0, -84.0), "ONS": ("Ontario South", 43.4, -80.8),
    "TER": ("Territories", 62.5, -114.4),
}
_SECTION_STATE = ["CO", "IA", "KS", "MN", "MO", "ND", "NE", "SD", "CT", "ME", "NH", "RI", "VT", "DE", "AL", "GA",
                  "KY", "NC", "PR", "SC", "TN", "VA", "VI", "AR", "LA", "MS", "NM", "OK", "AK", "AZ", "ID", "MT",
                  "NV", "OR", "UT", "WY", "MI", "OH", "WV", "IL", "IN", "WI", "AB", "BC", "MB", "NB", "NL", "NS",
                  "PE", "QC", "SK"]
SECTIONS = dict(_SECTION_OWN)
SECTIONS.update({k: STATES[k] for k in _SECTION_STATE})
assert len(SECTIONS) == 85, len(SECTIONS)  # 71 US + 14 RAC, as the ARRL page states

GRID_RE = re.compile(r"^[A-R]{2}[0-9]{2}([A-X]{2})?$", re.I)


def grid_to_latlon(g):
    """Center of a 4- or 6-character Maidenhead locator, or None."""
    g = (g or "").strip()
    if not GRID_RE.match(g):
        return None
    g = g.upper()
    lon = (ord(g[0]) - 65) * 20 - 180 + int(g[2]) * 2
    lat = (ord(g[1]) - 65) * 10 - 90 + int(g[3])
    if len(g) >= 6:
        lon += (ord(g[4]) - 65) * (2 / 24) + 1 / 24
        lat += (ord(g[5]) - 65) * (1 / 24) + 1 / 48
    else:
        lon += 1
        lat += 0.5
    return round(lat, 4), round(lon, 4)


def resolve(kind, value):
    """(lat, lon, label) for a position entry, or (None, None, reason). kind: grid, state, section or none."""
    v = (value or "").strip().upper()
    if kind == "none" or not v or v == "DX":
        return None, None, "not placed (no position given)"
    if kind == "grid":
        ll = grid_to_latlon(v)
        return (ll[0], ll[1], f"grid {v}") if ll else (None, None, f"'{v}' is not a grid square")
    table = SECTIONS if kind == "section" else STATES
    if v in table:
        name, lat, lon = table[v]
        return lat, lon, f"{name} ({v}), approximate center"
    # A section code typed in a state contest (or the reverse) still places the station.
    other = STATES if table is SECTIONS else SECTIONS
    if v in other:
        name, lat, lon = other[v]
        return lat, lon, f"{name} ({v}), approximate center"
    return None, None, f"'{v}' is not a known {kind}"


PRECISION = ["grid", "section", "state"]


def best(form=None, log=None):
    """The most precise position from the form and the Cabrillo log: grid square, then ARRL/RAC section, then state.

    Large states and provinces span hundreds of km (Pittsburgh to Philadelphia, Buffalo to NYC), which shifts
    distances and sunrise times; a grid square removes most of that. form: {"grid", "kind", "value"} as entered
    (kind is the contest's list, section or state). log: cabrillo.position() output, {"grid", "section", "state"}.
    Returns {"kind", "value", "lat", "lon", "label", "source", "note"}; a form grid that isn't a grid square raises
    ValueError so the user can correct it.
    """
    form, log = form or {}, log or {}
    fg = str(form.get("grid") or "").strip().upper()
    if form.get("kind") == "grid":                      # older clients sent the grid as kind/value
        fg = fg or str(form.get("value") or "").strip().upper()
    if fg and not grid_to_latlon(fg):
        raise ValueError(f"'{fg}' is not a grid square (4 or 6 characters, e.g. FN12 or FN12ab)")
    fkind = form.get("kind") if form.get("kind") in ("section", "state") else None
    fval = str(form.get("value") or "").strip().upper()
    cands = [("grid", fg, "form"), ("grid", log.get("grid"), "log"),
             ("section", fval if fkind == "section" else "", "form"), ("section", log.get("section"), "log"),
             ("state", fval if fkind == "state" else "", "form"), ("state", log.get("state"), "log")]
    entered = next(((k, v) for k, v, src in cands if v and src == "form"), None)
    for kind, v, src in cands:
        if not v or v == "DX":
            continue
        lat, lon, label = resolve(kind, v)
        if lat is None:
            continue
        note = ""
        if src == "log":
            label += " (from the log)"
            note = (f"Location from the log: {label.replace(' (from the log)', '')}"
                    + (f", more precise than the {entered[1]} entered" if entered else "") + ".")
        return {"kind": kind, "value": v, "lat": lat, "lon": lon, "label": label, "source": src, "note": note}
    return {"kind": "none", "value": "", "lat": None, "lon": None, "label": "not placed (no position given)",
            "source": "none", "note": ""}


def options(kind):
    """Drop-down choices for the frontend."""
    if kind == "grid":
        return []
    table = SECTIONS if kind == "section" else STATES
    return [{"code": k, "name": v[0]} for k, v in sorted(table.items(), key=lambda kv: kv[1][0])]
