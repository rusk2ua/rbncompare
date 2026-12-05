"""One zip with every output of a comparison ("Everything (zip)" in the downloads).

Built by the worker when a job finishes, or on first request for jobs made before this existed. It is stored next to
the other outputs (jobs/<user>/<job id>/), so it is deleted with them.
"""
import io
import zipfile

import storage

NAME = "all"
README = """rbncompare comparison: {title}

Files:
{files}

PDF and web page: the written report. Excel: every table, one sheet each. CSV: the same tables as CSV files
(zipped). Infographic: a one-page PNG summary. Data: Reverse Beacon Network (reversebeacon.net).
Made by rbncompare.microwavedx.com.
"""
LABELS = {"pdf": "PDF report", "html": "Web page (HTML)", "xlsx": "Excel workbook", "csv": "CSV tables (zip)",
          "png": "Infographic (PNG)"}


def key_for(outputs):
    """Where the bundle goes: beside the other outputs, named after the comparison."""
    first = next(iter(outputs.values()))
    folder, name = first.rsplit("/", 1)
    return f"{folder}/{name.split('.', 1)[0]}_all.zip"


def make(outputs, title=""):
    """Zip every output in outputs ({format: key}); return the bundle's key."""
    outputs = {f: k for f, k in outputs.items() if f != NAME}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for f, k in outputs.items():
            # PDF, PNG and the CSV zip are already compressed; store them as they are.
            z.writestr(zipfile.ZipInfo(k.rsplit("/", 1)[-1], date_time=(2026, 1, 1, 0, 0, 0)), storage.get_bytes(k),
                       compress_type=zipfile.ZIP_STORED if f in ("pdf", "png", "csv") else zipfile.ZIP_DEFLATED)
        z.writestr("README.txt", README.format(title=title, files="\n".join(
            f"  {k.rsplit('/', 1)[-1]}  ({LABELS.get(f, f)})" for f, k in outputs.items())))
    key = key_for(outputs)
    storage.put_bytes(key, buf.getvalue(), "application/zip")
    return key
