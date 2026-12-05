"""Build the downloadable outputs from an analysis result: pdf, html, xlsx, csv (zip), png (infographic)."""
import base64
import datetime as dt
import html
import io
import pathlib
import zipfile

import pandas as pd

import charts
import narrative

FORMATS = ["pdf", "html", "xlsx", "csv", "png"]
SITE = "rbncompare.microwavedx.com"

# Tables shown in the PDF/HTML reports (all tables go to Excel and CSV).
REPORT_TABLES = [
    ("stations", "Stations compared", None),
    ("station_totals", "Spots and skimmers", None),
    ("fixed_effects_snr", "Signal at the same skimmers (fixed-effects model, dB vs reference)", "all"),
    ("paired_snr_summary", "Paired SNR differences (same skimmer and band, within 10 minutes)", None),
    ("active_minutes_by_band", "Minutes spotted, by band (5-minute bins)", None),
    ("operating_pattern", "Operating pattern", None),
    ("pct_spots_within_3db_of_floor", "Share of spots within 3 dB of the skimmer's decode floor (%)", None),
    ("log_vs_rbn", "Log compared with RBN (Cabrillo uploads only)", None),
    ("spot_screening", "Spot screening", None),
]
README = [
    ("What this is", "A comparison of how the Reverse Beacon Network (RBN) heard the stations below in one contest."),
    ("Method", "Stations are compared where the same skimmer heard them on the same band at nearly the same time, so "
               "the skimmer's antenna, noise and distance cancel out. Paired SNR: same skimmer and band, spots within "
               "10 minutes, difference A minus B. Fixed-effects model: SNR = station + skimmer + 2-hour block, least "
               "squares, per band, overall and per receiving region; the first station entered (heard on that band) "
               "is the reference. Decode floor: each skimmer's 2nd-percentile SNR on that band over the contest."),
    ("Regions", "EU, NA-E and NA-W (split at 100°W), JA, AS (rest of Asia), SA, OC, AF, by skimmer location."),
]


def _clean(df):
    df = df.copy()
    for c in df.columns:
        if isinstance(df[c].dtype, pd.CategoricalDtype):
            df[c] = df[c].astype(str).replace("nan", "")
        elif pd.api.types.is_datetime64_any_dtype(df[c]):
            df[c] = df[c].dt.tz_localize(None) if getattr(df[c].dt, "tz", None) else df[c]
    return df


def report_table(T, name, flt):
    df = T.get(name)
    if df is None or len(df) == 0:
        return None
    if name == "fixed_effects_snr" and flt == "all":
        df = df[df.rx_region == "all"].drop(columns=["rx_region"])
    if name == "paired_snr_summary":
        df = df.drop(columns=["a", "b"], errors="ignore")
    return _clean(df).round(2)


def _fmt(v):
    if isinstance(v, float):
        return "" if pd.isna(v) else (f"{v:,.0f}" if abs(v) >= 1000 else f"{v:g}")
    if isinstance(v, (pd.Timestamp, dt.datetime)):
        return v.strftime("%Y-%m-%d %H:%M")
    return "" if v is None else str(v)


# ------------------------------------------------------------------ CSV / Excel
def build_csv(T, meta, path):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, df in T.items():
            if df is not None and len(df):
                z.writestr(f"{name}.csv", _clean(df).to_csv(index=False))
        z.writestr("README.txt", _readme_text(T, meta))


def _readme_text(T, meta):
    lines = [meta["contest"], f"{meta['start']} to {meta['end']} UTC", "Stations: " + ", ".join(meta["calls"]),
             f"Reference: {meta['reference']}", ""]
    lines += [f"{k}: {v}" for k, v in README]
    lines += ["", "Findings:"] + [f"- {f}" for f in narrative.findings(T, meta)]
    lines += ["", "Caveats:"] + [f"- {c}" for c in narrative.caveats(T, meta)]
    lines += ["", f"Generated {dt.datetime.now(dt.UTC).replace(tzinfo=None):%Y-%m-%d %H:%M} UTC by {SITE}. Data: Reverse Beacon Network."]
    return "\n".join(lines)


def build_xlsx(T, meta, path):
    from openpyxl.styles import Alignment, Font
    with pd.ExcelWriter(path, engine="openpyxl") as xw:
        rd = pd.DataFrame({"item": [l.split(": ", 1)[0] if ": " in l else "" for l in _readme_text(T, meta).split("\n")],
                           "text": [l.split(": ", 1)[1] if ": " in l else l for l in _readme_text(T, meta).split("\n")]})
        rd.to_excel(xw, sheet_name="README", index=False)
        for name, df in T.items():
            if df is None or len(df) == 0:
                continue
            _clean(df).to_excel(xw, sheet_name=name[:31], index=False, freeze_panes=(1, 0))
        for ws in xw.book.worksheets:
            for cell in ws[1]:
                cell.font = Font(bold=True)
            for col in ws.columns:
                w = max(len(str(c.value or "")) for c in list(col)[:200])
                ws.column_dimensions[col[0].column_letter].width = min(60 if ws.title == "README" else 28, w + 2)
            if ws.title == "README":
                for row in ws.iter_rows(min_col=2, max_col=2):
                    for c in row:
                        c.alignment = Alignment(wrap_text=True, vertical="top")
                ws.column_dimensions["B"].width = 110


# ------------------------------------------------------------------ HTML
CSS = """
body{font-family:system-ui,-apple-system,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;color:#1b1b19;background:#fcfcfb;
max-width:980px;margin:0 auto;padding:28px 18px 48px;line-height:1.5}
h1{font-size:26px;margin:0 0 4px}h2{font-size:18px;margin:34px 0 8px;border-bottom:1px solid #e3e2dc;padding-bottom:4px}
.sub{color:#5c5b56;margin:0 0 18px}figure{margin:18px 0}figure img{max-width:100%;height:auto;border:1px solid #ebeae5;
border-radius:6px;background:#fff}figcaption{font-size:13px;color:#5c5b56;margin-top:4px}
table{border-collapse:collapse;font-size:13px;margin:8px 0 4px;display:block;overflow-x:auto;max-width:100%}
th,td{padding:4px 9px;border-bottom:1px solid #ebeae5;text-align:right;white-space:nowrap}
th{background:#f3f2ee;font-weight:600}td:first-child,th:first-child{text-align:left}
.sw{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:6px;vertical-align:baseline}
ul{padding-left:20px}li{margin:4px 0}footer{margin-top:36px;font-size:12.5px;color:#5c5b56}
@media (prefers-color-scheme:dark){body{background:#1a1a19;color:#f0efec}th{background:#2a2a28}
th,td{border-color:#383834}.sub,figcaption,footer{color:#b5b4ab}h2{border-color:#383834}}
"""


def _html_table(df, calls_col=True, colors=None):
    h = ["<table><thead><tr>"] + [f"<th>{html.escape(str(c))}</th>" for c in df.columns] + ["</tr></thead><tbody>"]
    for _, r in df.iterrows():
        h.append("<tr>")
        for i, (c, v) in enumerate(r.items()):
            s = html.escape(_fmt(v))
            if i == 0 and colors and v in colors:
                s = f'<span class="sw" style="background:{colors[v]}"></span>{s}'
            h.append(f"<td>{s}</td>")
        h.append("</tr>")
    h.append("</tbody></table>")
    return "".join(h)


def build_html(T, meta, figs, path):
    colors = {c: charts.COLORS[i % 5] for i, c in enumerate(meta["calls"])}
    e = html.escape
    parts = [f"<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' "
             f"content='width=device-width,initial-scale=1'><title>{e(meta['contest'])}: RBN comparison</title>"
             f"<style>{CSS}</style></head><body>",
             f"<h1>{e(meta['contest'])}</h1><p class='sub'>Reverse Beacon Network comparison of "
             f"{e(', '.join(meta['calls']))} · {e(meta['start'][:16])} to {e(meta['end'][:16])} UTC · "
             f"reference station {e(meta['reference'])}</p>",
             "<h2>Findings</h2><ul>" + "".join(f"<li>{e(f)}</li>" for f in narrative.findings(T, meta)) + "</ul>"]
    for name, (b, cap) in figs.items():
        parts.append(f"<figure><img alt='{e(cap)}' src='data:image/png;base64,{base64.b64encode(b).decode()}'>"
                     f"<figcaption>{e(cap)}</figcaption></figure>")
    parts.append("<h2>Tables</h2>")
    for name, title, flt in REPORT_TABLES:
        df = report_table(T, name, flt)
        if df is not None:
            parts.append(f"<h3>{e(title)}</h3>" + _html_table(df.head(60), colors=colors))
    parts.append("<h2>Method</h2>" + "".join(f"<p><b>{e(k)}.</b> {e(v)}</p>" for k, v in README))
    parts.append("<h2>Caveats</h2><ul>" + "".join(f"<li>{e(c)}</li>" for c in narrative.caveats(T, meta)) + "</ul>")
    parts.append(f"<footer>Generated {dt.datetime.now(dt.UTC).replace(tzinfo=None):%Y-%m-%d %H:%M} UTC by {SITE}. Data: Reverse Beacon "
                 "Network (reversebeacon.net). Every table is in the Excel and CSV downloads.</footer></body></html>")
    pathlib.Path(path).write_text("".join(parts), encoding="utf-8")


# ------------------------------------------------------------------ PDF
def build_pdf(T, meta, figs, path):
    from reportlab.lib import colors as rc
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import inch
    from reportlab.platypus import (Image, KeepTogether, ListFlowable, ListItem, PageBreak, Paragraph,
                                    SimpleDocTemplate, Spacer, Table, TableStyle)
    ss = getSampleStyleSheet()
    body = ParagraphStyle("b", parent=ss["BodyText"], fontName="Helvetica", fontSize=9.5, leading=13, alignment=TA_LEFT)
    small = ParagraphStyle("s", parent=body, fontSize=8, leading=10, textColor=rc.HexColor("#5c5b56"))
    h1 = ParagraphStyle("h1", parent=ss["Title"], fontName="Helvetica-Bold", fontSize=18, leading=22, alignment=TA_LEFT)
    h2 = ParagraphStyle("h2", parent=ss["Heading2"], fontName="Helvetica-Bold", fontSize=12.5, spaceBefore=10)
    h3 = ParagraphStyle("h3", parent=ss["Heading3"], fontName="Helvetica-Bold", fontSize=10, spaceBefore=6)
    e = html.escape
    W = letter[0] - 1.4 * inch

    def foot(c, d):
        c.saveState()
        c.setFont("Helvetica", 7.5)
        c.setFillColor(rc.HexColor("#5c5b56"))
        c.drawString(0.7 * inch, 0.45 * inch, f"{meta['contest']} · RBN comparison · {SITE}")
        c.drawRightString(letter[0] - 0.7 * inch, 0.45 * inch, f"Page {d.page}")
        c.restoreState()

    doc = SimpleDocTemplate(str(path), pagesize=letter, leftMargin=0.7 * inch, rightMargin=0.7 * inch,
                            topMargin=0.6 * inch, bottomMargin=0.7 * inch, title=f"{meta['contest']}: RBN comparison",
                            author=SITE)
    s = [Paragraph(e(meta["contest"]), h1),
         Paragraph(e(f"Reverse Beacon Network comparison of {', '.join(meta['calls'])} · {meta['start'][:16]} to "
                     f"{meta['end'][:16]} UTC · reference station {meta['reference']}"), small), Spacer(1, 8),
         Paragraph("Findings", h2),
         ListFlowable([ListItem(Paragraph(e(f), body), leftIndent=10) for f in narrative.findings(T, meta)],
                      bulletType="bullet", start="•", leftIndent=12)]
    for name, title, flt in REPORT_TABLES[:2]:
        s += _pdf_table(T, name, title, flt, h3, small, W, rc, Paragraph, Table, TableStyle, KeepTogether, e)
    for name, (b, cap) in figs.items():
        from reportlab.lib.utils import ImageReader
        ir = ImageReader(io.BytesIO(b))
        iw, ih = ir.getSize()
        w = min(W, iw * 0.5)
        h = w * ih / iw
        if h > 8.3 * inch:
            h, w = 8.3 * inch, 8.3 * inch * iw / ih
        s.append(KeepTogether([Image(io.BytesIO(b), width=w, height=h), Paragraph(e(cap), small), Spacer(1, 10)]))
    s.append(PageBreak())
    s.append(Paragraph("Tables", h2))
    for name, title, flt in REPORT_TABLES[2:]:
        s += _pdf_table(T, name, title, flt, h3, small, W, rc, Paragraph, Table, TableStyle, KeepTogether, e)
    s.append(Paragraph("Method", h2))
    s += [Paragraph(f"<b>{e(k)}.</b> {e(v)}", body) for k, v in README]
    s.append(Paragraph("Caveats", h2))
    s.append(ListFlowable([ListItem(Paragraph(e(c), body), leftIndent=10) for c in narrative.caveats(T, meta)],
                          bulletType="bullet", start="•", leftIndent=12))
    s.append(Spacer(1, 10))
    s.append(Paragraph(e(f"Generated {dt.datetime.now(dt.UTC).replace(tzinfo=None):%Y-%m-%d %H:%M} UTC. Data: Reverse Beacon Network "
                         "(reversebeacon.net). Every table is in the Excel and CSV downloads."), small))
    doc.build(s, onFirstPage=foot, onLaterPages=foot)


def _pdf_table(T, name, title, flt, h3, small, W, rc, Paragraph, Table, TableStyle, KeepTogether, e):
    df = report_table(T, name, flt)
    if df is None:
        return []
    df = df.head(40)
    cols = list(df.columns)
    hdr = [Paragraph(f"<b>{e(str(c).replace('_', ' '))}</b>", small) for c in cols]
    data = [hdr] + [[Paragraph(e(_fmt(v)), small) for v in r] for r in df.itertuples(index=False)]
    tb = Table(data, repeatRows=1, colWidths=[W / len(cols)] * len(cols))
    tb.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), rc.HexColor("#f3f2ee")),
                            ("LINEBELOW", (0, 0), (-1, -1), 0.3, rc.HexColor("#e3e2dc")),
                            ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 2),
                            ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
    return [Paragraph(e(title), h3), tb]


# ------------------------------------------------------------------ all
STAGE = {"pdf": "Building the PDF", "html": "Building the web page", "xlsx": "Building the Excel workbook",
         "csv": "Writing the CSV tables", "png": "Drawing the infographic"}


def build(result, formats, outdir, basename, progress=None):
    T, meta = result["tables"], result["meta"]
    progress = progress or (lambda label: None)
    outdir = pathlib.Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    figs = {}
    if {"pdf", "html"} & set(formats):
        progress("Drawing the charts")
        figs = charts.all_charts(T, meta)
    out = {}
    for f in formats:
        progress(STAGE[f])
        p = outdir / f"{basename}.{ {'csv': 'csv.zip'}.get(f, f) }"
        if f == "csv":
            build_csv(T, meta, p)
        elif f == "xlsx":
            build_xlsx(T, meta, p)
        elif f == "html":
            build_html(T, meta, figs, p)
        elif f == "pdf":
            build_pdf(T, meta, figs, p)
        elif f == "png":
            p.write_bytes(charts.infographic(T, meta, narrative.findings(T, meta)))
        out[f] = p
    return out
