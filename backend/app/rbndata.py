"""Read the stored per-day tables for one contest window."""
import io
import os
import pathlib

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

import contests
import storage

CACHE = pathlib.Path(os.environ.get("CACHE_DIR", "/tmp/rbncache"))


def _local(key):
    """Path to a stored object, downloaded once per warm Lambda."""
    if storage.MODE == "local":
        return storage.LOCAL_ROOT / key
    p = CACHE / key
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        storage.download(key, p.with_suffix(".part"))
        p.with_suffix(".part").rename(p)
    return p


def modes_for(contest):
    return {"CW": ["CW"], "RTTY": ["RTTY"], "MIXED": ["CW", "RTTY"]}[contest["mode"]]


def spots(contest, calls):
    """Spots of the given calls (exact match) inside the contest window, all bands, analysed modes."""
    days = contests.days(contest)
    tabs = []
    flt = pc.field("call").isin(calls)
    for d in days:
        p = _local(f"rbn/parquet/{d}/spots.parquet")
        tabs.append(pq.read_table(p, filters=flt).to_pandas())
    df = pd.concat(tabs, ignore_index=True)
    for c in ["skimmer", "de_pfx", "de_cont", "band", "dx_pfx", "dx_cont", "mode", "tx_mode"]:
        df[c] = df[c].astype(str)
    df["date"] = pd.to_datetime(df["date"]).astype("datetime64[ns]")
    s, e = contest["start_dt"].replace(tzinfo=None), contest["end_dt"].replace(tzinfo=None)
    df = df[(df.date >= s) & (df.date < e) & df.tx_mode.isin(modes_for(contest))]
    return df.reset_index(drop=True)


def variants(contest, calls):
    """Spots of portable/suffixed forms (CALL/1, CALL/P ...) - reported, not merged."""
    out = []
    for d in contests.days(contest):
        p = _local(f"rbn/parquet/{d}/spots.parquet")
        t = pq.read_table(p, columns=["call", "band", "date", "tx_mode"])
        m = None
        for c in calls:
            x = pc.starts_with(t["call"], c + "/")
            m = x if m is None else pc.or_(m, x)
        out.append(t.filter(m).to_pandas())
    v = pd.concat(out)
    if v.empty:
        return pd.DataFrame(columns=["call", "band", "spots"])
    v["date"] = pd.to_datetime(v["date"])
    s, e = contest["start_dt"].replace(tzinfo=None), contest["end_dt"].replace(tzinfo=None)
    v = v[(v.date >= s) & (v.date < e)]
    return v.astype({"band": str}).groupby(["call", "band"]).size().rename("spots").reset_index()


def floors(contest, q=0.02):
    """Each skimmer's decode floor per band and mode: the q-quantile of all its spots over the contest days."""
    h = pd.concat([pd.read_parquet(_local(f"rbn/parquet/{d}/floor_hist.parquet")) for d in contests.days(contest)])
    h = h.astype({"skimmer": str, "band": str, "tx_mode": str})
    h = h[h.tx_mode.isin(modes_for(contest))]
    h = h.groupby(["skimmer", "band", "tx_mode", "snr"], as_index=False).n.sum().sort_values(["skimmer", "band", "tx_mode", "snr"])
    rows = []
    for k, g in h.groupby(["skimmer", "band", "tx_mode"], sort=False):
        cum = g.n.cumsum().to_numpy()
        rows.append((*k, int(g.snr.to_numpy()[np.searchsorted(cum, q * cum[-1])]), int(cum[-1])))
    return pd.DataFrame(rows, columns=["skimmer", "band", "tx_mode", "floor", "spots_all"])


def conditions(contest):
    c = pd.concat([pd.read_parquet(_local(f"rbn/parquet/{d}/conditions.parquet")) for d in contests.days(contest)])
    c["hour"] = pd.to_datetime(c["hour"]).astype("datetime64[ns]")
    s, e = contest["start_dt"].replace(tzinfo=None), contest["end_dt"].replace(tzinfo=None)
    c = c[(c.hour >= s) & (c.hour < e) & c.tx_mode.isin(modes_for(contest))]
    num = [x for x in c.columns if x.startswith(("skimmers_", "na_"))]
    agg = {x: ("median" if x.endswith("median_snr") else "sum") for x in num}
    return c.groupby(["hour", "band"], as_index=False).agg(agg).fillna(0)


def skimmers(contest):
    last = contests.days(contest)[-1]
    sk = pd.read_csv(io.BytesIO(storage.get_bytes(f"rbn/parquet/{last}/skimmers.csv")))
    return sk.drop_duplicates("skimmer")


def geomag(contest):
    rows = []
    for d in contests.days(contest):
        try:
            g = storage.get_json(f"rbn/parquet/{d}/geomag.json")
        except Exception:
            continue
        day = pd.Timestamp(d)
        for i in range(8):
            rows.append(dict(start=day + pd.Timedelta(hours=3 * i), kp=g["kp"][i], ap=g["ap"][i], daily_ap=g["Ap"],
                             sunspot_number=g["sn"], f107_obs=g["f107_obs"]))
        src = g.get("source", "")
    return pd.DataFrame(rows), (src if rows else "")
