# rbncompare

A web app that compares up to five stations in a CW or RTTY contest using Reverse Beacon Network (RBN) data. It runs on AWS (S3, CloudFront, Lambda, Cognito) at https://rbncompare.microwavedx.com.

**Version:** 2026.12.05

Sign in (invite only), pick a contest, enter calls, and download a report. The method is the one used in the [CQWW CW 2026 RBN analysis](https://github.com/rusk2ua/cqww-cw-2026-analysis): stations are compared where the same skimmer heard them on the same band at nearly the same time, so the skimmer's antenna, noise and distance cancel out.

## What it does

- **RBN data.** Users upload the RBN daily zips (one `YYYYMMDD.zip` per UTC day, from https://www.reversebeacon.net/raw_data/). Each zip goes straight from the browser to S3, and a Lambda function turns it into Parquet tables:
  - CW and RTTY spots, sorted by spotted call;
  - each skimmer's SNR histogram, for decode floors;
  - hourly band conditions;
  - the RBN node list;
  - Kp from GFZ Potsdam.

  The original zip and the tables are kept indefinitely with S3 Intelligent-Tiering, in folders by UTC date. A day that is already stored is skipped. Every signed-in user can use stored RBN data.
- **Contest detection.** The file's date is matched against `calendar/contests.json`:
  - If a CW, RTTY or mixed contest covers that date, it is offered once all of its days are on file.
  - SSB contests need no RBN data (the RBN does not spot SSB). They are listed under "SSB: compared from the logs only" and compared from a Cabrillo log for every station (see [Logs-only comparisons](#logs-only-comparisons-ssb)).
  - Contests already on file are chosen from a drop-down.
  - The calendar goes back to 2009 for the major DX contests (CQ WW CW, SSB and RTTY; CQ WPX CW, SSB and RTTY; ARRL DX CW and SSB; IARU HF; WAE CW, SSB and RTTY; CQ 160 CW; All Asian CW) and for Sweepstakes, ARRL 160 m and 10 m, the RTTY Roundup, NAQP and NYQP. Past years come from each contest's date rule (see [Editing the calendar](#editing-the-calendar)). The Stew Perry is listed for 2026 only.
- **Stations.** Up to five calls; the first is the reference. Each call has:
  - a category (single op all band, single op single band, multi-single, multi-two, multi-multi, checklog); for single-band entries the band can be left to detection (the band with the most confirmed spots, or the most QSOs in the log);
  - a power category: high (1500 W, the default), low (100 W) or QRP (5 W) for single ops; for multi-ops, the categories the contest's rules offer that kind of multi (`multi_power` in the calendar, e.g. CQ WW Multi-Single low power, IARU HF Multi-Two low power only), otherwise high power. NAQP entries are low power. Each station is assumed to run its category's limit, and signal comparisons between different power categories also give the difference after allowing for power;
  - a location: a grid square if known (offered for every contest), otherwise an ARRL/RAC section or a state/province, as the calendar's list for that contest. The most precise location wins, from the form or the log: grid square, then section, then state. Large states and provinces span hundreds of km (Pittsburgh to Philadelphia, Buffalo to New York City), which skews distances and sunrise times.
- **Skimmer regions.** All 8 regions (Europe, North America east and west of 100°W, Japan, Asia outside Japan, South America, Oceania, Africa) are compared by default. Unchecking some limits the comparison and the report to the rest; screening and single-band detection still use every skimmer, and the report says how many spots the choice set aside.
- **Cabrillo logs (optional).** A log fills in the call, category (with CATEGORY-POWER) and location (its GRID-LOCATOR first, then its LOCATION section or state, then the sent exchange); the upload line says which location it found, and the report notes locations taken from a log. That station's spots are then screened against the log (a QSO on that band within 10 minutes) instead of needing a second skimmer. The report's CQ-time section then compares the log's minutes with QSOs against the minutes the RBN spotted the station, band by band. Its "What the logs show" subsection rescores logs from CQ WW, CQ WPX, ARRL DX, NAQP and ARRL Sweepstakes with the Contest Country Files, races every log against the reference through the weekend, shows where each score difference came from (multipliers by type, QSO points by continent, band by band), reads running against search and pounce from the logged frequencies, measures how long each station ran two or three bands at once, and sets each band's signal advantage in Europe against the European QSOs each station logged. Its three figures are interactive in the web page. See the [methodology](docs/METHODOLOGY.md#4-cabrillo-logs). Before a comparison runs, the form warns when a log has no QSOs in the chosen contest, names another contest in its CONTEST: tag, or when the logs name different contests. Logs are private and are deleted along with the job's outputs.

### Public logs

If a station has no uploaded log, the form checks the sponsor's public logs before running. If the sponsor has published that station's log, the form asks whether to use it. The sources are ARRL (ARRL DX, Sweepstakes, RTTY Roundup, 10 m, 160 m, IARU HF) and the CQ sites (CQ WW, CQ WPX and their RTTY contests, CQ 160). The addresses are in `backend/app/publiclogs.py`. A fetched log is kept like an upload. Logs are published only after the sponsor posts its results.

## Country files

Rescoring needs the Contest Country Files (cty.dat, AD1C) in force for the contest: the last release before it started, or one released up to 7 days after (which also has the contest's special calls). Releases change through the year, and special calls are dropped later, so a later file can cost multipliers (2025 CQ WW SSB lost TO4K and TO2M, zone 8, to France in later files). Like RBN data, country files are shared: CTY-3534 and CTY-3639 come with the code, and anyone can upload another release's zip from [country-files.com](https://www.country-files.com/). The site reads the release number and date from the zip (copyright.txt, and the VERyyyymmdd entry in cty.dat, which must agree), checks the file, and keeps its cty.dat for everyone (`cty/releases/`). For a contest that is rescored, the form says which release is in force and whether it is on file; if not, it links to that year's archive (country-files.com/YYYY) and offers the upload. The comparison doesn't wait for it: it uses the release on file dated nearest the contest, and the report says so. The site can't look releases up itself (country-files.com refuses automated requests), so `backend/app/data/cty_known.json` lists the releases and dates known so far; an uploaded release adds itself, and when the latest known release is well before the contest the form says to check the archive for a later one.

### Logs-only comparisons (SSB)

The RBN doesn't spot SSB, so an SSB contest is compared from the stations' Cabrillo logs alone, and every station needs one. The report keeps everything "What the logs show" covers (rescoring, the race, where the difference came from, running and search and pounce, bands running at once, the interactive figures, each station's takeaways) and leaves out everything that needs the RBN: signal strength, reach, CQ time, maps and conditions. The skimmer-region choice is hidden for these contests. Scoring is coded for CQ WW so far; other SSB contests are compared on QSOs, time and bands.
- **Outputs:**
  - PDF report, written in the layout of the CQWW CW 2026 study (short version, stations, screening, conditions, CQ time, signal by band and region, reach with the share of active skimmers per band, takeaways, caveats, appendices), with maps of where each station was heard and of who was louder at each skimmer;
  - the same report as a self-contained HTML page, where the two maps are interactive: pick the station, band, pair and hour, step through the contest hour by hour with night and the gray line shaded, and hover a skimmer for its details;
  - Excel workbook (every table);
  - CSV tables (zip);
  - one-page infographic PNG.

  When more than one output is chosen, "Everything (zip)" downloads them all in one file. Job outputs are private and are deleted after 30 days.
- **Limits and cost.**
  - Daily limits per user: 4 RBN uploads, 10 comparisons and 20 Cabrillo logs. A user can ask for 3 more comparisons for the day; this is granted automatically, at most 5 days in a row.
  - A $20/month budget alert on the `app=rbncompare` cost tag.
  - Error alarms, and a cost and usage email on the 1st of each month.
- **Invitation requests.** People without a login can ask for one on the sign-in card ("No login? Request an invitation") with their email address, call sign and an optional note. The request is kept for 90 days and emailed to the alert address with the `./invite-user.sh` command to send. Nothing is emailed to the requester, and the page answers the same way whether or not the address already has an account. Limits: a hidden bot trap and a minimum time on the page, 3 requests a day from one network address, one a week for one email address, and 25 a day in all.
- **Usage statistics.** A public page at `/stats/` shows visits, comparisons, users, contests, bands and skimmer regions, outputs, run times, and a map of where the compared stations were heard. The same paths, summed over every comparison, draw the home page's background.
  - Each comparison saves an anonymous record: contest, categories, outputs, run time, spots by band and region, and station-to-skimmer paths with both ends rounded to 1°. No call signs or email addresses are recorded; the user is a salted one-way hash.
  - Visits are counted by `POST /api/ping` (no sign-in); a visitor is a hash of that day's IP and browser, so visitors can't be followed from day to day.
  - A stats function compacts the records by day and publishes `stats/data.json` and `stats/bg.json` every hour.

## Methodology

Stations are compared where the same skimmer heard them on the same band at nearly the same time, so the skimmer's antenna, noise and distance cancel out. Spots are screened for busted calls (a second skimmer, or the station's log), CQ time is measured from 5-minute slots with spots, and signal is compared with paired SNR differences and a fixed-effects model. [docs/METHODOLOGY.md](docs/METHODOLOGY.md) has the details: every step and threshold, how a Cabrillo log is used, the known limitations, and where each number is in the Excel and CSV downloads. Comments and suggestions are welcome as GitHub issues.

## Layout

- `template.yaml`: the SAM stack. It holds:
  - one data bucket, the website bucket and CloudFront;
  - the HTTP API with a Cognito JWT authorizer;
  - the DynamoDB table (quotas, uploads, jobs);
  - five Lambda functions from one container image (API, ingest, analysis, monthly report, hourly stats);
  - the budget, the alarms and the SNS topic.
- `certificate.yaml`: the ACM certificate. It must be in us-east-1, because CloudFront only accepts certificates from there.
- `deploy.sh`, `update-calendar.sh`, `invite-user.sh`, `verify-deployment.sh`: the scripts for running the site.
- `calendar/contests.json`: the contest calendar (dates, mode, bands, exchange, position type, source URL, date checked).
- `backend/app/`: the Python code.
  - `ingest.py`: RBN zip to Parquet.
  - `analysis.py`: the comparison.
  - `report.py`: the written report (sections, narrative, tables, figures).
  - `charts.py`, `outputs.py` and `narrative.py`: the charts, the output files, and the short findings for the infographic.
  - `logcharts.py`: the interactive score race, score gap and log activity figures for the HTML page (the PDF keeps the static charts).
  - `logsonly.py`: the logs-only comparison for SSB contests (analysis and report, from the logs alone).
  - `maps.py`: the report maps (azimuthal equidistant, centered on the reference station): static for the PDF, interactive for the HTML page. Land comes from `data/land_mask.bin`, built from Natural Earth 1:50m land by `tools/make_land_mask.py`.
  - `api.py`: the HTTP routes.
  - `invites.py`: invitation requests from the sign-in page (the one route besides the visit counter that needs no sign-in).
  - `worker.py`: background jobs.
  - `usage.py`: anonymous usage records and the `/stats/` data.
  - `cabrillo.py`, `places.py` and `contests.py`: logs, positions and the calendar.
- `frontend/`: the static site (plain HTML, CSS and JS; no libraries). `config.js` is written by `deploy.sh`. `paths.js` draws the path map for the background and `/stats/`.
- `docs/METHODOLOGY.md`: how the comparison works, in detail.
- `tests/`: unit tests, plus an end-to-end test that runs a full five-station job on the CQWW CW 2026 data.

## Deploy

This uses the same AWS account and region (us-east-2) as 10ghz.microwavedx.com. You need the AWS CLI, the SAM CLI, Python 3 and Docker running.

```bash
./deploy.sh
```

The script:
- finds the microwavedx.com hosted zone;
- creates the certificate;
- builds and deploys the stack;
- publishes the calendar and the site.

If you don't set `ALERT_EMAIL`, it reuses the alert email from the 10 GHz stack. Confirm the SNS subscription email that arrives, so the alarms and the monthly report reach you.

To invite someone (they get a temporary password by email):

```bash
./invite-user.sh someone@example.com
```

Add `admin` to also put them in the admins group, or `resend` if their temporary password expired.

Invitation requests from the site arrive at the alert email address (confirm its SNS subscription, above), each with the command to run. Declining needs nothing: the requester isn't told.

To publish calendar edits without a full redeploy:

```bash
./update-calendar.sh
```

## Develop and test locally

```bash
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt pytest
.venv/bin/python tools/ingest_local.py ~/Downloads/20261128.zip ~/Downloads/20261129.zip
.venv/bin/python -m pytest tests
```

Local runs use `.localdata/` instead of S3 and an in-memory table instead of DynamoDB.

## Editing the calendar

Each contest entry has these fields:
- `id`, `name`;
- `mode` (`CW`, `RTTY`, `MIXED` or `SSB`);
- `start` and `end` in UTC (`end` is the first second after the contest);
- `bands`, `exchange`;
- `location` (`grid`, `state` or `section`);
- `source` (the rules page) and `checked` (the date you read it).

`tools/check_calendar.py` validates the file, and `deploy.sh` and `update-calendar.sh` run it before publishing. Take dates and exchanges from the sponsor's own rules page.

Past years (2009 on) were added by `tools/history_calendar.py`, which computes each contest's dates from its date rule ("last full weekend in November", "third Saturday in October", and so on; a full weekend is a Saturday and Sunday both in the month) and adds only the ids that are missing. Its entries say so in `notes`. The rules were read on 2026-12-08. A test checks that they reproduce every hand-checked entry, the dates printed in the sponsors' archived rules (CQ WW 2009 and 2012, CQ WW RTTY 2009, CQ WPX SSB 2009, CQ 160 2010, ARRL 160 2009, NYQP 2025) and ARRL's published calendar for 2028 to 2031. Other past years were not checked one by one: if a sponsor ever moved a contest off its rule, fix that entry by hand and the tool will leave it alone. Fields other than dates are copied from the current entry; CQ WW Multi-Single low power is left out before 2014, when it was added.

## What has and hasn't been checked

- **Checked here:**
  - Ingest of the real 28–29 Nov 2026 RBN files: 8.0 M and 7.9 M CW/RTTY spots, about 10 s each, peak memory about 2.3 GB.
  - The analysis reproduces the published CQWW CW 2026 fixed-effects results exactly.
  - All five outputs build. The PDF, infographic and charts were inspected.
  - The interactive maps were tried in a desktop and a phone-sized browser, in light and dark mode, on the four-station CQWW CW sample (2026-12-07). Firefox and Brave on the Mac checked by Rus. On an iPhone a downloaded report opens in the Files preview, which runs no scripts, so the maps show as the static pictures there; Safari itself not yet tried.
  - Log rescoring: CQ WW RTTY 2026 logs of K5ZD and K4ZW rescore to K5ZD's claimed 3,382,294 exactly and within 0.3% of K4ZW's claimed 3,227,300. Hand-worked CQ WW CW and RTTY examples, and ARRL DX examples for a W/VE and a DX station, are pinned in the tests. ARRL DX scoring was checked against 56 public 2026 logs (the top two W/VE and DX entries in each single-op all-band, multi-single, M2 and MM category, CW and SSB). Rescored scores are 0.4 to 7% above the published ones (one log 12%), and multipliers 0 to 12 above, before log checking. The DX side mostly matches exactly. KH6J CW is the only log under, by one multiplier on 15 m. Sweepstakes was checked against 24 public 2025 logs: sections equal the published counts or are one more, and scores are 0.8 to 6% above. CQ WPX was checked against 24 public 2026 logs: scores are within 0.5% of each log's claimed score, and above the published scores by what log checking removes. NAQP publishes no logs, so it is checked only by hand-worked tests, which cover each scoring rule (points, multipliers by state, province and DXCC prefix, dupes, bands, the single-op 10-hour limit and the multi-two band-change rule). 2025 CQ WW CW logs of ND3T, W1KM, K5GN and AA4NC rescore within 0.5% of their claimed scores, with zones and countries within one or two per band of the official results. 2025 CQ WW SSB logs of K1LZ, N2IC, W9RE and K5TR rescore 1.1 to 1.5% under their claimed scores: with CTY-3534 (the release before the contest) the zones match the official results (K5TR two more), countries are 0 to 6 more before log checking, and W9RE's rescored score equals its claimed score. The interactive log figures were checked in a desktop browser (light and dark); not yet on a phone.
  - The unit and end-to-end tests pass. They cover the API, quotas, Cabrillo upload, the job, downloads and delete.
  - The SAM template validates, and the container image builds.
- **Calendar.** The dates and exchanges were read from each sponsor's rules on 2026-12-05. For ARRL DX, Sweepstakes and IARU HF the pages give only the rule ("third full weekend…"), so those dates are computed from the rule, and a test checks them.
- **Verified by Rus on the deployed site (2026-12-05):**
  - the deployed site works;
  - Cognito sign-in works in a browser.
- **Not yet verified:**
  - presigned uploads from a browser;
  - the monthly cost email.

  Run `./verify-deployment.sh` after deploying.
- **Approximate positions.** State, province and section positions are approximate centers. They only place stations in the distance bins.

## Sources

- Reverse Beacon Network raw data and node list: https://www.reversebeacon.net/
- Cabrillo 3.0: https://wwrof.org/cabrillo/ (header and QSO-line specs, read 2026-12-05)
- ARRL/RAC sections: https://contests.arrl.org/contestmultipliers.php?a=wve (read 2026-12-05)
- Contest rules: the `source` URL of each calendar entry
- Countries, continents and CQ zones for rescoring: Contest Country Files (cty.dat) by Jim Reisert, AD1C, https://www.country-files.com/ (MIT license, `backend/app/data/cty_LICENSE.txt`): releases 3534 (16 October 2025) and 3639 (30 November 2026) bundled, others uploaded by users; each contest uses the release in force when it started (see [Country files](#country-files))
- CQ WW scoring: https://www.cqww.com/rules.htm and https://www.cqwwrtty.com/rules.htm (read 2026-12-09)
- ARRL DX scoring: https://www.arrl.org/arrl-dx, rules PDF version 2.0 (read 2026-12-10)
- CQ WPX scoring: https://www.cqwpx.com/rules.htm and https://www.cqwpxrtty.com/rules.htm (read 2026-12-10)
- NAQP scoring: https://ncjweb.com/NAQP-Rules.pdf, 2026 rules (read 2026-12-10, checked again 2026-12-12)
- Sweepstakes scoring: https://www.arrl.org/sweepstakes, rules version 2.2 and the 2026 information package (read 2026-12-10)
- Map land: Natural Earth 1:50m land polygons, public domain: https://www.naturalearthdata.com/
- Kp, ap, F10.7 and sunspot number: GFZ Helmholtz Centre for Geosciences (CC BY 4.0; sunspot numbers WDC-SILSO, CC BY-NC 4.0)

## License

MIT. See `LICENSE`.
