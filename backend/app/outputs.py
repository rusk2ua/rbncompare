"""Build the downloadable outputs from an analysis result: pdf, html, xlsx, csv (zip), png (infographic)."""
import base64
import datetime as dt
import html
import io
import pathlib
import zipfile

import pandas as pd

import charts
import logcharts
import maps
import narrative
import report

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
    if meta.get("logs_only"):
        lines += ["What this is: A comparison of the stations' Cabrillo logs in one contest (the RBN doesn't spot "
                  "SSB, so there is no signal or reach data): rescored scores, running and search and pounce, bands "
                  "running at once, off time.", "Method: see the report's appendix and the rbncompare methodology."]
        import logsonly
        lines += ["", "Findings:"] + [f"- {f}" for f in logsonly.findings(T, meta)]
        lines += ["", "Caveats:"] + [f"- {c}" for c in logsonly.caveats(T, meta)]
        lines += ["", f"Generated {dt.datetime.now(dt.UTC).replace(tzinfo=None):%Y-%m-%d %H:%M} UTC by {SITE}. "
                      "Data: the stations' Cabrillo logs."]
        return "\n".join(lines)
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
h1{font-size:30px;margin:0 0 6px;color:#1f3a5f}h2{font-size:20px;margin:34px 0 8px;color:#1f3a5f}
h3{font-size:16px;margin:22px 0 6px;color:#1f3a5f}h4{font-size:14.5px;margin:16px 0 4px;color:#1f3a5f}
.kicker{color:#5c5b56;font-size:13.5px;margin:0 0 2px}.lede{color:#5c5b56;font-size:18px;margin:0 0 8px}
.note{font-size:13px;color:#5c5b56;font-style:italic}
.sub{color:#5c5b56;margin:0 0 18px}figure{margin:18px 0}figure img{max-width:100%;height:auto;border:1px solid #ebeae5;
border-radius:6px;background:#fff}figcaption{font-size:13px;color:#5c5b56;margin-top:4px}
table{border-collapse:collapse;font-size:13px;margin:8px 0 4px;display:block;overflow-x:auto;max-width:100%}
th,td{padding:4px 9px;border-bottom:1px solid #ebeae5;text-align:right;white-space:nowrap}
th{background:#e8eef8;font-weight:600}td:first-child,th:first-child{text-align:left}
.sw{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:6px;vertical-align:baseline}
ul{padding-left:20px}li{margin:4px 0}footer{margin-top:36px;font-size:12.5px;color:#5c5b56}
@media (prefers-color-scheme:dark){body{background:#1a1a19;color:#f0efec}th{background:#243246}h1,h2,h3,h4{color:#9cc0ef}.note,.kicker,.lede{color:#b5b4ab}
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
    """The written report (report.py) as one self-contained page; figures are embedded PNGs."""
    blocks = report.build(T, meta, figs)
    try:
        assets = maps.page_assets(T, meta) if any(b[0] == "fig" and b[1] in maps.INTERACTIVE for b in blocks) else None
    except Exception as ex:  # an interactive map failing falls back to the static picture
        print(f"interactive maps failed: {ex!r}")
        assets = None
    try:
        lassets = logcharts.page_assets(T, meta) if any(b[0] == "fig" and b[1] in logcharts.INTERACTIVE and
                                                        b[1] in figs for b in blocks) else None
    except Exception as ex:  # an interactive log chart failing falls back to the static picture
        print(f"interactive log charts failed: {ex!r}")
        lassets = None
    title = next((t for k, t in [(b[0], b[1]) for b in blocks] if k == "title"), meta["contest"])
    parts = [f"<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' "
             f"content='width=device-width,initial-scale=1'><title>{html.escape(title)}</title>"
             f"<style>{CSS}{assets[0] if assets else ''}{lassets[0] if lassets else ''}</style></head><body>"]
    fig_no = 0
    for b in blocks:
        k = b[0]
        if k == "kicker":
            parts.append(f"<p class='kicker'>{b[1]}</p>")
        elif k == "title":
            parts.append(f"<h1>{b[1]}</h1>")
        elif k == "subtitle":
            parts.append(f"<p class='lede'>{b[1]}</p>")
        elif k == "meta":
            parts.append(f"<p class='sub'>{b[1]}</p>")
        elif k in ("h2", "h3", "h4"):
            parts.append(f"<{k}>{b[1]}</{k}>")
        elif k == "p":
            parts.append(f"<p>{b[1]}</p>")
        elif k == "note":
            parts.append(f"<p class='note'>{b[1]}</p>")
        elif k == "bullets":
            parts.append("<ul>" + "".join(f"<li>{x}</li>" for x in b[1]) + "</ul>")
        elif k == "table":
            _, hdr, rows, _w = b
            parts.append("<table><thead><tr>" + "".join(f"<th>{h}</th>" for h in hdr) + "</tr></thead><tbody>" +
                         "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows) +
                         "</tbody></table>")
        elif k == "fig" and b[1] in figs and assets and b[1] in maps.INTERACTIVE:
            fig_no += 1
            parts.append(maps.widget(maps.INTERACTIVE[b[1]], fig_no, b[3] if len(b) > 3 else b[2], figs[b[1]][0]))
        elif k == "fig" and b[1] in figs and lassets and b[1] in logcharts.INTERACTIVE:
            fig_no += 1
            parts.append(logcharts.widget(logcharts.INTERACTIVE[b[1]], fig_no, b[3] if len(b) > 3 else b[2],
                                          figs[b[1]][0]))
        elif k == "fig" and b[1] in figs:
            fig_no += 1
            png = figs[b[1]][0]
            parts.append(f"<figure><img alt='{html.escape(b[2], quote=True)}' "
                         f"src='data:image/png;base64,{base64.b64encode(png).decode()}'>"
                         f"<figcaption>Figure {fig_no}. {b[2]}</figcaption></figure>")
    data = ("the stations' Cabrillo logs; countries from the Contest Country Files (AD1C)" if meta.get("logs_only")
            else "Reverse Beacon Network (reversebeacon.net); map land from Natural Earth")
    parts.append(f"<footer>Generated {dt.datetime.now(dt.UTC):%Y-%m-%d %H:%M} UTC by {SITE}. Data: {data}. Every "
                 "table is in the Excel and CSV downloads.</footer>" +
                 (assets[1] if assets else "") + (lassets[1] if lassets else "") + "</body></html>")
    pathlib.Path(path).write_text("".join(parts), encoding="utf-8")


# ------------------------------------------------------------------ PDF
def _fonts():
    """DejaVu Sans (shipped with matplotlib) covers −, ±, ≤, ° and the en dash that Helvetica lacks."""
    import matplotlib
    from reportlab.lib.fonts import addMapping
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    if "Body" in pdfmetrics.getRegisteredFontNames():
        return
    d = pathlib.Path(matplotlib.get_data_path()) / "fonts" / "ttf"
    for name, f in [("Body", "DejaVuSans.ttf"), ("Body-Bold", "DejaVuSans-Bold.ttf"),
                    ("Body-Italic", "DejaVuSans-Oblique.ttf"), ("Body-BoldItalic", "DejaVuSans-BoldOblique.ttf")]:
        pdfmetrics.registerFont(TTFont(name, str(d / f)))
    addMapping("Body", 0, 0, "Body")
    addMapping("Body", 1, 0, "Body-Bold")
    addMapping("Body", 0, 1, "Body-Italic")
    addMapping("Body", 1, 1, "Body-BoldItalic")


def build_pdf(T, meta, figs, path):
    from reportlab.lib import colors as rc
    from reportlab.lib.enums import TA_CENTER
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import inch
    from reportlab.lib.utils import ImageReader
    from reportlab.platypus import (CondPageBreak, Image, KeepTogether, ListFlowable, ListItem, Paragraph,
                                    SimpleDocTemplate, Spacer, Table, TableStyle)
    _fonts()
    navy, gray = rc.HexColor("#1f3a5f"), rc.HexColor("#5c5b56")
    body = ParagraphStyle("b", fontName="Body", fontSize=9.2, leading=13.4, spaceAfter=6, textColor=rc.HexColor("#1b1b19"))
    st = {
        "kicker": ParagraphStyle("k", parent=body, fontSize=8.8, textColor=gray, spaceAfter=2),
        "title": ParagraphStyle("t", parent=body, fontName="Body-Bold", fontSize=22, leading=27, textColor=navy,
                                spaceAfter=6),
        "subtitle": ParagraphStyle("st", parent=body, fontSize=12, leading=16, textColor=gray, spaceAfter=6),
        "meta": ParagraphStyle("m", parent=body, fontSize=7.8, leading=10.5, textColor=gray, spaceAfter=10),
        "h2": ParagraphStyle("h2", parent=body, fontName="Body-Bold", fontSize=14, leading=18, textColor=navy,
                             spaceBefore=12, spaceAfter=6),
        "h3": ParagraphStyle("h3", parent=body, fontName="Body-Bold", fontSize=11, leading=14, textColor=navy,
                             spaceBefore=8, spaceAfter=4),
        "h4": ParagraphStyle("h4", parent=body, fontName="Body-Bold", fontSize=9.6, leading=12, textColor=navy,
                             spaceBefore=6, spaceAfter=2),
        "p": body,
        "note": ParagraphStyle("n", parent=body, fontName="Body-Italic", fontSize=7.8, leading=10.5, textColor=gray),
    }
    cap = ParagraphStyle("cap", parent=st["note"], spaceBefore=3, spaceAfter=10)
    cell = ParagraphStyle("c", parent=body, fontSize=7.4, leading=9.2, spaceAfter=0)
    hcell = ParagraphStyle("hc", parent=cell, fontName="Body-Bold")
    W = letter[0] - 1.7 * inch
    foot_text = report.footer_text(meta)

    def foot(c, d):
        c.saveState()
        c.setFont("Body", 7.3)
        c.setFillColor(gray)
        c.drawCentredString(letter[0] / 2, 0.5 * inch, f"{foot_text} · {SITE} · page {d.page}")
        c.restoreState()

    doc = SimpleDocTemplate(str(path), pagesize=letter, leftMargin=0.85 * inch, rightMargin=0.85 * inch,
                            topMargin=0.75 * inch, bottomMargin=0.8 * inch, author=SITE,
                            title=f"{meta['contest']}: {'Log' if meta.get('logs_only') else 'RBN'} comparison")
    story, fig_no, pending = [], 0, []

    def emit(*flow):
        """Headings are held back and kept on the same page as the block that follows them."""
        nonlocal pending
        if pending:
            story.append(KeepTogether(pending + [flow[0]]))
            story.extend(flow[1:])
            pending = []
        else:
            story.extend(flow)

    blocks = report.build(T, meta, figs)
    for i, b in enumerate(blocks):
        k = b[0]
        if k in ("h2", "h3", "h4"):
            if not pending:
                story.append(CondPageBreak({"h2": 1.6, "h3": 1.2, "h4": 0.9}[k] * inch))
            pending.append(Paragraph(b[1], st[k]))
        elif k in st:
            emit(Paragraph(b[1], st[k]))
        elif k == "bullets":
            emit(ListFlowable([ListItem(Paragraph(x, ParagraphStyle("li", parent=body, spaceAfter=2)),
                                                leftIndent=14) for x in b[1]],
                                      bulletType="bullet", start="•", leftIndent=14, bulletFontName="Body",
                                      bulletFontSize=8,
                                      spaceAfter=6))
        elif k == "table":
            _, hdr, rows, widths = b
            widths = widths or [1] * len(hdr)
            cw = [W * w / sum(widths) for w in widths]
            data = [[Paragraph(h, hcell) for h in hdr]] + [[Paragraph(str(c), cell) for c in r] for r in rows]
            tb = Table(data, colWidths=cw, repeatRows=1)
            tb.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), rc.HexColor("#e8eef8")),
                ("GRID", (0, 0), (-1, -1), 0.5, rc.HexColor("#3d3c38")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 1.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
                ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4)]))
            emit(tb, Spacer(1, 8))
        elif k == "fig" and b[1] in figs:
            fig_no += 1
            png = figs[b[1]][0]
            iw, ih = ImageReader(io.BytesIO(png)).getSize()
            w = W
            h = w * ih / iw
            if h > 6.6 * inch:
                h, w = 6.6 * inch, 6.6 * inch * iw / ih
            emit(KeepTogether([Image(io.BytesIO(png), width=w, height=h),
                               Paragraph(f"Figure {fig_no}. {b[2]}", cap)]))
    doc.build(story, onFirstPage=foot, onLaterPages=foot)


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
        elif f == "png" and meta.get("logs_only"):
            fig = figs.get("score_race") or figs.get("log_activity") or \
                ((charts.score_race(T, meta) or charts.log_activity(T, meta)),)
            if not fig[0]:
                continue
            p.write_bytes(fig[0])
        elif f == "png":
            p.write_bytes(charts.infographic(T, meta, narrative.findings(T, meta)))
        out[f] = p
    return out
