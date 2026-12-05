"""Turn one RBN daily zip (reversebeacon.net raw data, one UTC day) into the tables the analysis reads.

Streams the CSV out of the zip with pyarrow (constant memory per block), keeps CW and RTTY spots, and writes:
  spots.parquet       every CW/RTTY spot, sorted by spotted call so a job reads only its calls' row groups
  floor_hist.parquet  count of spots per skimmer, band, mode and SNR (exact decode-floor percentiles later)
  conditions.parquet  per hour, band and mode: active CQ-spotting skimmers per continent, NA calls heard in EU
  skimmers.csv        RBN node list (call, grid, lat, lon) fetched now, or the bundled copy
  geomag.json         Kp/ap/SFI/SSN for the day from GFZ Potsdam, when reachable
  meta.json           row counts, file date, source name
"""
import datetime as dt
import io
import json
import pathlib
import re
import tempfile
import time
import urllib.request
import zipfile

import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.csv as pacsv
import pyarrow.parquet as pq

import places
import storage

RBN_COLS = ["callsign", "de_pfx", "de_cont", "freq", "band", "dx", "dx_pfx", "dx_cont", "mode", "db", "date",
            "speed", "tx_mode"]
RENAME = {"callsign": "skimmer", "dx": "call", "db": "snr", "speed": "wpm"}
KEEP_MODES = ["CW", "RTTY"]
DICT_COLS = ["callsign", "de_pfx", "de_cont", "band", "dx_pfx", "dx_cont", "mode", "tx_mode"]
MAX_UNCOMPRESSED = 3 * 1024 ** 3   # a real day is ~0.55 GB; refuse anything far larger (zip bombs)
NODE_URL = "https://www.reversebeacon.net/cont_includes/status.php?t=skt"
KP_URLS = ["https://kp.gfz.de/app/files/Kp_ap_Ap_SN_F107_nowcast.txt",
           "https://kp.gfz.de/app/files/Kp_ap_Ap_SN_F107_since_1932.txt"]
UA = {"User-Agent": "rbncompare/1.0 (RBN contest comparison)"}
FALLBACK_SKIMMERS = pathlib.Path(__file__).parent / "data" / "skimmers_fallback.csv"


class IngestError(Exception):
    pass


def _types():
    s = pa.string()
    return {"callsign": s, "de_pfx": s, "de_cont": s, "freq": pa.float64(), "band": s, "dx": s, "dx_pfx": s,
            "dx_cont": s, "mode": s, "db": pa.int16(), "date": pa.timestamp("s"), "speed": pa.int16(), "tx_mode": s}


def read_zip(zip_path):
    """Arrow table of CW/RTTY spots from an RBN daily zip."""
    try:
        z = zipfile.ZipFile(zip_path)
    except zipfile.BadZipFile:
        raise IngestError("not a zip file")
    csvs = [i for i in z.infolist() if i.filename.lower().endswith(".csv") and not i.filename.startswith("__MACOSX")]
    if len(csvs) != 1:
        raise IngestError(f"expected one .csv inside the zip, found {len(csvs)}")
    info = csvs[0]
    if info.file_size > MAX_UNCOMPRESSED:
        raise IngestError("the CSV inside is too large to be one day of RBN data")
    with z.open(info) as f:
        header = f.readline().decode("utf-8", "replace").strip().split(",")
    if header[:len(RBN_COLS)] != RBN_COLS:
        raise IngestError("this does not look like an RBN raw-data file (unexpected columns: "
                          + ",".join(header[:6]) + ",...)")
    batches = []
    with z.open(info) as f:
        reader = pacsv.open_csv(
            f, read_options=pacsv.ReadOptions(block_size=16 << 20),
            parse_options=pacsv.ParseOptions(invalid_row_handler=lambda row: "skip"),
            convert_options=pacsv.ConvertOptions(column_types=_types(), include_columns=RBN_COLS,
                                                 strings_can_be_null=False))
        for b in reader:
            t = pa.Table.from_batches([b])
            t = t.filter(pc.is_in(t["tx_mode"], value_set=pa.array(KEEP_MODES)))
            t = t.filter(pc.and_(pc.is_valid(t["date"]), pc.is_valid(t["db"])))
            # Dictionary-encode the low-cardinality text columns: a day is ~8 M spots, and this halves the memory.
            for c in DICT_COLS:
                i = t.column_names.index(c)
                t = t.set_column(i, c, pc.dictionary_encode(t[c]))
            batches.append(t)
    if not batches:
        raise IngestError("no rows")
    t = pa.concat_tables(batches, promote_options="permissive").unify_dictionaries()
    t = t.rename_columns([RENAME.get(c, c) for c in RBN_COLS])
    if t.num_rows == 0:
        raise IngestError("no CW or RTTY spots in the file")
    return t


def file_day(t):
    """The UTC date most spots fall on (the file's day)."""
    days = pc.strftime(t["date"], format="%Y-%m-%d")
    vc = pc.value_counts(days).to_pylist()
    best = max(vc, key=lambda r: r["counts"])
    if best["counts"] < 0.8 * t.num_rows:
        raise IngestError("spots span several days; upload the RBN daily files as published")
    return best["values"]


def floor_hist(t):
    g = t.select(["skimmer", "band", "tx_mode", "snr"]).group_by(["skimmer", "band", "tx_mode", "snr"]).aggregate(
        [([], "count_all")])
    return g.rename_columns(["skimmer", "band", "tx_mode", "snr", "n"])


def conditions(t):
    """Hourly band/mode activity from CQ spots (stations calling CQ, as tagged by the RBN). Done in Arrow:
    only the small grouped tables reach pandas, which keeps a full day's ingest inside 3 GB."""
    cq = t.filter(pc.equal(t["mode"].cast(pa.string()), "CQ"))
    hour = pc.floor_temporal(cq["date"], unit="hour")
    s = pa.string()
    base = pa.table({"hour": hour, "band": cq["band"].cast(s), "tx_mode": cq["tx_mode"].cast(s),
                     "de_cont": cq["de_cont"].cast(s), "skimmer": cq["skimmer"].cast(s)})
    uniq = base.group_by(["hour", "band", "tx_mode", "de_cont", "skimmer"]).aggregate([]).to_pandas()
    act = uniq.groupby(["hour", "band", "tx_mode", "de_cont"]).size().rename("skimmers").reset_index()
    act = act.pivot_table(index=["hour", "band", "tx_mode"], columns="de_cont", values="skimmers", fill_value=0)
    act.columns = [f"skimmers_{c}" for c in act.columns]
    m = pc.and_(pc.equal(cq["dx_cont"].cast(s), "NA"), pc.equal(cq["de_cont"].cast(s), "EU"))
    ne = pa.table({"hour": hour.filter(m), "band": base["band"].filter(m), "tx_mode": base["tx_mode"].filter(m),
                   "call": cq["call"].filter(m), "snr": cq["snr"].filter(m)})
    calls = ne.group_by(["hour", "band", "tx_mode", "call"]).aggregate([]).to_pandas()
    calls = calls.groupby(["hour", "band", "tx_mode"]).size().rename("na_calls_heard_in_eu")
    # exact median from the SNR histogram (SNRs are whole dB)
    h = ne.group_by(["hour", "band", "tx_mode", "snr"]).aggregate([([], "count_all")]).to_pandas()
    h = h.sort_values(["hour", "band", "tx_mode", "snr"])
    rows = []
    for k, g in h.groupby(["hour", "band", "tx_mode"]):
        n = g["count_all"].to_numpy()
        tot, cum = n.sum(), n.cumsum()
        lo = g.snr.to_numpy()[(cum >= (tot + 1) // 2).argmax()]
        hi = g.snr.to_numpy()[(cum >= tot // 2 + 1).argmax()]
        rows.append((*k, int(tot), (lo + hi) / 2))
    agg = pd.DataFrame(rows, columns=["hour", "band", "tx_mode", "na_to_eu_spots", "na_to_eu_median_snr"])
    agg = agg.set_index(["hour", "band", "tx_mode"]).join(calls)
    out = act.join(agg, how="left").reset_index()
    return out.fillna({"na_calls_heard_in_eu": 0, "na_to_eu_spots": 0})


def fetch(url, timeout=20):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def parse_nodes(html):
    rows = re.findall(r'c=([^&"]+)&t=de".*?</td>\s*<td class="right">\s*([^<]*)</a></td>\s*<td>([A-Za-z0-9]*)</td>',
                      html, re.S)
    out = ["skimmer,bands,grid,lat,lon"]
    for c, b, g in rows:
        ll = places.grid_to_latlon(g) or ("", "")
        out.append(f'{c.strip()},"{b.strip()}",{g},{ll[0]},{ll[1]}')
    return out


def skimmer_table():
    """Current RBN node list as CSV text; the bundled copy if the RBN site can't be reached."""
    try:
        lines = parse_nodes(fetch(NODE_URL).decode("utf-8", "replace"))
        if len(lines) > 200:
            return "\n".join(lines) + "\n", "reversebeacon.net node list, fetched " + time.strftime("%Y-%m-%d")
    except Exception:
        pass
    return FALLBACK_SKIMMERS.read_text(), "bundled RBN node list (fetched 2026-12-04)"


def geomag(day):
    """Kp (8 x 3 h), ap, daily Ap, sunspot number and F10.7 for one UTC day from GFZ, or None."""
    y, m, d = day.split("-")
    key = f"{y} {m} {d}"
    for url in KP_URLS:
        try:
            for line in fetch(url, 60).decode().splitlines():
                if line.startswith(key):
                    p = line.split()
                    return {"day": day, "kp": [float(x) for x in p[7:15]], "ap": [int(x) for x in p[15:23]],
                            "Ap": int(p[23]), "sn": int(p[24]), "f107_obs": float(p[25]),
                            "source": "GFZ Helmholtz Centre for Geosciences, " + url.rsplit("/", 1)[-1] +
                                      " (CC BY 4.0; sunspot numbers WDC-SILSO, CC BY-NC 4.0)"}
        except Exception:
            continue
    return None


def ingest(zip_path, original_name="upload.zip", incoming_key=None):
    """Ingest one RBN daily zip. Returns a summary dict. Re-uploading a day already stored is a no-op."""
    started = time.time()
    t = read_zip(zip_path)
    day = file_day(t)
    base = f"rbn/parquet/{day}/"
    if storage.exists(base + "meta.json"):
        return {"day": day, "status": "duplicate", "message": f"RBN data for {day} is already stored."}
    t = t.sort_by([("call", "ascending"), ("date", "ascending")])   # replaces t: the unsorted copy is freed
    with tempfile.TemporaryDirectory() as tmp:
        p = pathlib.Path(tmp) / "spots.parquet"
        pq.write_table(t, p, row_group_size=200_000, compression="zstd",
                       use_dictionary=["skimmer", "de_pfx", "de_cont", "band", "dx_pfx", "dx_cont", "mode",
                                       "tx_mode"])
        storage.upload(p, base + "spots.parquet", tiered=True)
        buf = io.BytesIO()
        pq.write_table(floor_hist(t), buf, compression="zstd")
        storage.put_bytes(base + "floor_hist.parquet", buf.getvalue(), tiered=True)
        buf = io.BytesIO()
        conditions(t).to_parquet(buf, compression="zstd", index=False)
        storage.put_bytes(base + "conditions.parquet", buf.getvalue(), tiered=True)
    sk, sk_src = skimmer_table()
    storage.put_bytes(base + "skimmers.csv", sk.encode(), "text/csv", tiered=True)
    gm = geomag(day)
    if gm:
        storage.put_json(base + "geomag.json", gm, tiered=True)
    raw_key = f"rbn/raw/{day}/{day.replace('-', '')}.zip"
    if incoming_key:
        storage.copy(incoming_key, raw_key, tiered=True)
    else:
        storage.upload(zip_path, raw_key, "application/zip", tiered=True)
    counts = pc.value_counts(t["tx_mode"].cast(pa.string())).to_pylist()
    meta = {"day": day, "rows": t.num_rows, "by_mode": {r["values"]: r["counts"] for r in counts},
            "skimmers": pc.count_distinct(t["skimmer"].cast(pa.string())).as_py(), "skimmer_source": sk_src,
            "geomag": bool(gm), "original_name": original_name, "ingested": dt.datetime.now(dt.UTC).replace(tzinfo=None).isoformat() + "Z",
            "seconds": round(time.time() - started, 1)}
    storage.put_json(base + "meta.json", meta, tiered=True)   # written last: marks the day complete
    return {"status": "ok", **meta}
