# Changelog

## 2026.12.12 (band order in figures and tables)

- Every figure that lists bands down the page now puts 10 m at the top and 160 m at the bottom, in the PDF, the web page and the PNG, for every contest and comparison. Before, these figures put 160 m at the top:
  - when and where each station was spotted (band segments)
  - each station's signal by band (fixed-effects model), and the same chart in the PNG summary
  - where the score difference came from, band by band (two logs or more), in the PDF and the interactive web chart
  - each station's weekend from its log (QSOs per 10 minutes on each band), in the PDF and the interactive web chart
- Tables with a row per band now list 10 m first and 160 m last too: signal by band and region, signal and QSOs band by band, the log against the RBN, skimmers by region, share of active skimmers, and Appendix A's spot summary.
- Figures and tables that run bands across the page (CQ time by band, the signal by receive region, how often each station was near the decode floor) keep 160 m on the left. The Excel and CSV downloads are unchanged.

## 2026.12.12 (2025 CQ WW validation rerun)

- The 2025 CQ WW CW (ND3T, W1KM, K5GN, AA4NC) and SSB (K1LZ, N2IC, W9RE, K5TR) validation runs were repeated with the current code. The RBN results are unchanged. Two rescored scores moved because KG4 calls other than KG4 plus two letters now look up as the USA, not Guantanamo Bay: K5GN 8,160,125 to 8,119,730 (KG4W, KG4EXY, KG4USN), now within 0.02% of its claimed score, and N2IC SSB 6,778,400 to 6,753,140 (KG4W). Against the official results (cqww.com), K5GN now has five more countries than the official count before log checking, not eight. The four SSB logs rescore 0 to 0.5% under their claimed scores, not 1.1 to 1.5%; that figure came from before CTY-3534 was bundled. The README and methodology now say so.

## 2026.12.12 (NAQP scoring checked against the rules)

NAQP publishes no logs, so its scoring was checked rule by rule against the 2026 rules (ncjweb.com/NAQP-Rules.pdf) and hand-worked tests were added for each case. Four rules weren't applied before:

- Single ops (SO and SOA) count only their first 10 hours of operating (rules 5.A.v and 5.B.v). Off time is a gap where the QSOs either side are at least 31 minutes apart, as in Sweepstakes. Before, every QSO in the 12 hours counted. A log with no CATEGORY-OPERATOR is treated as a single op.
- A multi-two transmitter may not change band for 10 full minutes after its first QSO on a band, and QSOs on the other band before then don't count (5.C.vi). This uses the Cabrillo transmitter number; a log without one is counted in full.
- QSOs on bands the contest doesn't use score nothing: no 160 m in NAQP RTTY (rule 8), and no WARC bands in any NAQP.
- A North American entity logged by its DXCC prefix counts as that multiplier even when the call looks up as the USA or Canada, as rule 11 asks (W1ABC operating from Puerto Rico and sending KP4). KH6 and KL7 sent as a location count as Hawaii and Alaska. Maritime and aeronautical mobiles (/MM, /AM) are never a multiplier (rule 11).

## 2026.12.10 (phone logs in mixed-mode contests)

- A station whose log is all phone (Cabrillo mode PH or FM) is no longer dropped without explanation in contests compared with the RBN. The RBN doesn't spot voice, so such a station has no spots.
  - The short version now counts every station entered and says why the phone-only station is in the log results only.
  - The log-versus-RBN table leaves it out and says why, instead of reading its unspotted time as search and pounce.
- In mixed logs, only CW and RTTY QSOs confirm spots and are counted against them. The report says how many phone QSOs were left out.
- "Logs were supplied for…" lists every station with a log, not only those spotted.
- Europe ranks in the take-aways ("rank 2 of 4") count only stations that were spotted.
- In the web page, the reach map's Station list offers only stations with spots.
- Before a run, the form warns when an uploaded log's CALLSIGN: is another station's, which can happen when a call is retyped in a row that already has a log. It also warns when a log is all phone in a contest compared with the RBN.
- Retyping a station's call for another station now removes that row's log, with a note in the row. Before, the log stayed: a row that had AA4NC's public log, retyped as K1TO, kept AA4NC's log, so the public-log offer skipped K1TO. A portable form of the same call (K2XYZ/P) keeps the log.

## 2026.12.10 (sponsors' public logs)

- When a station has no uploaded log, the form looks for that station's log on the sponsor's public-log pages before the run. If it finds one, it asks whether to use it, and only then fetches it. A fetched log is kept like an uploaded one and counts toward the daily Cabrillo limit.
  - ARRL (contests.arrl.org) has logs for ARRL DX, Sweepstakes, RTTY Roundup, 10 m, 160 m and IARU HF.
  - The CQ sites have logs for CQ WW, CQ WPX, CQ WW RTTY, CQ WPX RTTY and CQ 160.
  - NAQP publishes no logs.
  - A log is used only when its CALLSIGN: matches the station.
  - Logs appear only once the sponsor publishes them, usually with the results.

## 2026.12.10 (WPX, NAQP and Sweepstakes scoring)

- CQ WPX (CW, SSB, RTTY), NAQP (CW, SSB, RTTY) and ARRL Sweepstakes (CW, Phone) logs are now scored, from the sponsors' 2026 rules.
  - WPX points depend on continent and band: 40, 80 and 160 m count double, except same-country QSOs on CW and SSB. Multipliers are prefixes, once in the contest, using the prefix rules in V.C.1.
  - NAQP is 1 point per QSO with a North American station at one end. Multipliers are states, DC, the 13 Canadian provinces and territories, and North American entities, once per band.
  - Sweepstakes is 2 points per QSO, each station once whatever the band. Multipliers are the 85 sections, once in the contest. QSOs after 24 hours of operating don't count, where a gap counts as off time when the QSOs either side are at least 31 minutes apart.
- Checked against 24 public 2025 Sweepstakes logs and 24 public 2026 WPX logs: the top two in each single-op and multi category, CW and SSB.
  - Sweepstakes: sections are equal to the published counts or one more, and scores are 0.8 to 6% above, before log checking.
  - WPX: scores are within 0.5% of the claimed score in each log's header, and 4 to 28% above the published scores. WPX log checking takes off twice the QSO points for each busted call.
- NAQP doesn't publish logs, so its scoring is checked only by the hand-worked tests.
- Logs-only (SSB) reports describe the scoring for each of these contests.

## 2026.12.10 (ARRL DX scoring)

- Logs from the ARRL International DX Contest (CW and SSB) are now scored, from the ARRL's rules (version 2.0, read 2026-12-10). Each W/VE-to-DX QSO is worth 3 points. W/VE-to-W/VE and DX-to-DX QSOs score nothing, and KH6, KL7, CY9 and CY0 count as DX. W/VE stations count DXCC entities other than the USA and Canada. DX stations count the 48 contiguous states, DC, and the Canadian provinces and territories plus Labrador. Each multiplier counts once per band. WAE-only entries in cty.dat (IT9, GM/s, IG9, 4U1V, JW/b, TA1) count as their DXCC entity. The form's country-file prompt now covers ARRL DX too. ARRL DX reports use the ARRL's names for the multipliers, "DXCC entities" and "states and provinces".
- Checked against 56 public 2026 logs: the top two W/VE and DX entries in each of SOHP, SOLP, SOUHP, SOULP, MSHP, M2 and MM, CW and SSB. Every rescored score is 0.4 to 7% above the published one (XE1GCF SSB 12%), which is what log checking removes. Multipliers are 0 to 12 above the published counts, and the DX side mostly matches exactly. The one exception is KH6J CW, one under on 15 m.
- Portable calls whose parts are the same length (VP2V/NN1C) are looked up by the first part. VP2V/NN1C had been looked up as the USA, so W/VE logs from the 2026 SSB contest came out one multiplier short on each band.
- KG4 calls are Guantanamo Bay only with a two-letter suffix; KG4W and KG4USN are looked up as the USA. cty.dat lists all of KG4 as Guantanamo. Treating the rest as the USA removed most of the zero-point QSOs in the DX logs and matches the published counts. This also applies to CQ WW.

## 2026.12.10 (country files uploaded like RBN data)

- Country files are shared like RBN data. The form says which Contest Country Files release is in force for a rescored contest (the last before it started, or up to 7 days after) and whether it is on file; if not, it links to that year's archive on country-files.com and takes the zip. The site reads the release and date from the zip, checks them against cty.dat's version entry, and keeps the file for everyone. Comparisons don't wait: until the release is uploaded, logs are rescored with the release on file dated nearest the contest, and the report says the release in force wasn't on file.
- Before a comparison runs, the form warns, and asks whether to go on, when an uploaded log has no QSOs in the chosen contest's period, when its CONTEST: tag names another contest (for the contests the WWROF Cabrillo 3.0 header lists, read 2026-12-10; the tag is free text, so others are checked by date only), or when the logs name different contests.
- Scores are context, not a challenge to the published results. The reports no longer compare the computed scores with the claimed scores, discuss log checking, list special calls, or give a "finishing order": the score table drops the Claimed column, and one short note says which country file was used and that the sponsor's published results are final. The aim is how each station got there.
- When the latest country file the site has from before a contest is more than 30 days older than the contest, the form says a later release was probably in force and asks for it (with the archive link), and the report's note says it used the latest release on file before the contest. The site only knows the releases it has seen.
- New page title, "Compare and Analyze Contest Results using RBN Data and Contest Logs", with a subtitle: logs are optional for CW and RTTY contests and required for SSB, and greatly enhance the analysis.
- Replaces "the bundled release dated nearest the contest": 2025 CQ WW CW now asks for CTY-3537 (25 November 2025) and uses CTY-3534 until it is uploaded.

## 2026.12.10 (country file by contest date)

- Rescoring uses the bundled Contest Country Files release dated nearest the contest's start: CTY-3534 (16 October 2025) is added beside CTY-3639 (30 November 2026). The 2025 CQ WW SSB special calls TO4K and TO2M (zone 8) are in 3534 but were dropped by later releases, which look them up as France. With 3534, the 2025 SSB logs of K1LZ, N2IC, W9RE and K5TR match the official zones (K5TR two more) and come within 0 to 6 countries above the official counts before log checking; W9RE's rescored score equals its claimed score. The report names the release it used.

## 2026.12.10 (every log compared; bands running at once; interactive log figures)

- SSB contests can now be compared from the logs alone. The RBN doesn't spot SSB, so these contests were refused; they are now listed under "SSB: compared from the logs only", need a Cabrillo log for every station, and get a log comparison: rescored scores and the race, where each difference came from, running and search and pounce, bands running at once, the interactive log figures and each station's takeaways. Nothing on signal, reach or CQ time. Checked on the 2025 CQ WW SSB logs of K1LZ, N2IC, W9RE and K5TR.
- Wording: hours off are gaps of 60 minutes or more, "the length CQ WW uses for an off time in its Classic overlay; single operators have no time limit" (rules V.B.1 and V.A.1). It was called CQ WW's off-time rule, which applies only to the Classic overlay.
- Search and pounce: when a station found fewer multipliers by search and pounce but more overall, the report says it found them running, and names all such stations in one sentence.
- "What the logs show" compares every scored log with the reference (the first station entered with a scored log), not just the first two. A new table gives each log's score, QSOs, QSO points and multipliers against the reference, and how much of the leader's lead came from QSO points and from multipliers. The race, the score gap, signal against QSOs, search and pounce, the takeaways and the short version cover every station. Reported on a 2025 CQ WW CW comparison of four stations that compared only the first two, though the third outscored the second.
- Bands running at once (new): hours with one, two, and three or more run frequencies held at the same time, with the QSO rate in those minutes. A station that held three gets a detailed account: the stretches and bands, its busiest minute in log order, what each band did (a slow band held for multipliers, or an earlier run kept going while new bands opened), whether the log can show how many radios were used, and, for CQ WW, the single-operator rule (one transmitted signal at any time, rules V.A, checked 2026-12-10). The activity figure shades those stretches. On the 2025 CQ WW CW logs this found ND3T running 160, 80 and 40 m together on Saturday night and 20, 15 and 10 m on Sunday, 3.5 hours in all.
- The three log figures are interactive in the web page, like the maps: hover for the score, QSOs, multipliers and points at any time, a band's breakdown by multiplier type and continent, or a 10-minute cell's QSOs, new multipliers and other bands; buttons switch the measure or zoom to a day or six hours. The PDF and pages without scripts keep the static pictures.
- Rescoring flags calls whose received zone doesn't fit the country the file gives them (worked at least twice, always with the same zone). These are usually special calls the country file no longer lists. In the 2025 CQ WW SSB logs, TO4K and TO2M sent zone 8 but look up as France in the 2026 file, which costs multipliers the checkers credited.
- Wording: stations less than 1,000 km apart have "mostly similar" propagation, which still depends on the direction and the band (was "much the same").
- New tables in Excel and CSV: `log_run_bands`, `log_multi_runs`.

## 2026.12.09 (what the logs show)

- Section 4's log subsection, now "What the logs show", goes much further when logs are supplied:
  - CQ WW CW, SSB and RTTY logs are rescored (QSO points, zones, countries and, for RTTY, W/VE QTHs, band by band) with the Contest Country Files, beside the claimed score.
  - Who won and why: points against multipliers, what one multiplier was worth in QSOs and hours, and where each station's extra multipliers and QSO points came from by band, type and continent.
  - The score race through the weekend (new figure): lead changes, the biggest lead and whether it came during the winner's off time.
  - Each station's weekend band by band from its log (new figure): running and search and pounce, read from the logged frequencies, with new multipliers marked.
  - Signal against QSOs: each band's European dB difference beside each station's European QSOs and hours running, with a sentence where the louder station logged fewer.
  - Running and search-and-pounce totals, off time and QSOs per hour on the air; the RBN table gains minutes running from the log.
- The short version and each station's takeaways include what the logs show.
- New tables in Excel and CSV: `log_summary`, `log_bands`, `log_race`, `log_activity`, `log_qsos`.
- The Cabrillo reader keeps the worked call, both exchanges and the transmitter number.
- Admins have no daily limits (uploads and comparisons are still counted); the page says so.
- Fix: a station's logged and spotted hours in section 4 count each 5-minute slot once across bands. Adding the bands up double-counted two-radio stations' overlapping minutes and could pass 48 hours (reported on a 2025 CQ WW CW comparison). The sentence now says how many hours had QSOs on two bands at once. Zero off time reads "none".

## 2026.12.08 (contest history back to 2009)

- RBN uploads from past years are now recognized: the calendar goes back to 2009 (447 entries added, 475 in all). Major DX contests: CQ WW CW, SSB and RTTY; CQ WPX CW, SSB and RTTY; ARRL DX CW and SSB; IARU HF; WAE CW, SSB and RTTY; CQ 160 CW; All Asian DX CW. Also Sweepstakes CW and SSB, ARRL 160 m and 10 m, the RTTY Roundup, NAQP (CW, SSB, RTTY) and NYQP. Prompted by a user whose October 2025 NYQP upload wasn't recognized; days already uploaded are matched without uploading again.
- The dates come from each contest's date rule (`tools/history_calendar.py`, rules read 2026-12-08), checked against every hand-checked entry, the dates in the sponsors' archived rules for several past years, and ARRL's published calendar. The 2026 calendar also gains the SSB weekends it lacked (CQ WPX SSB, ARRL DX SSB, NAQP SSB) and the January 2026 RTTY Roundup.
- The site's contest list now sends only contests with RBN data on file, as the form offers only those.

## 2026.12.08 (map hover distances)

- Interactive maps: hovering a skimmer now gives its distance and bearing from the station plotted (on the "louder" map, from both stations of the pair), not from the station the map is centered on. Thanks to a user for the report.

## 2026.12.07 (logs compared with the RBN)

- When a Cabrillo log is supplied, section 4 (CQ time) gains "Logs compared with the RBN": per station and band, QSOs, minutes with QSOs in the log and minutes spotted by the RBN (5-minute slots), with the spotted share of the logged time. A sentence reads each band: spotted time at least 80% of the logged time looks like running, at most 40% like search and pounce (or CQs the skimmers didn't decode), in between a mix; bands with under 30 minutes of QSOs aren't read. A note explains that a logged station's spots are kept only within 10 minutes of a QSO on that band, so long unanswered CQ stretches aren't counted. Until now this comparison was only in the Excel and CSV downloads (`log_vs_rbn`).
- New `docs/METHODOLOGY.md`: the method in detail (data, screening, CQ time, logs, signal, reach, power, conditions, maps, known limitations, and where each table is), linked from a short Methodology section in the README.

## 2026.12.07 (maps on iPhone)

- The two map figures in the HTML report now also carry the static map from the PDF. An iPhone opens a downloaded HTML report in the Files preview, which runs no JavaScript, so the interactive maps came out blank there; that preview (and any viewer without scripts, or a script error) now shows the static map with a note to open the page in a web browser. The HTML report is about 0.9 MB larger.

## 2026.12.07 (maps)

- Maps in the report. Both are drawn on an azimuthal equidistant projection centered on the reference station, so a straight line from the center is the beam heading and the rings are the distance zones used in the distance chart.
  - "Where the skimmers that heard each station are" (section 6, Reach): each skimmer that heard a station, with dot size showing the median SNR there.
  - "Who was louder at each skimmer" (section 5, Signal strength): for a pair of stations on a band, each skimmer is colored toward the station that was louder there (median of the paired spots, at least 3 pairs).
- In the HTML report the maps are interactive: choose the station, band and pair; an hour slider and Play button step through the contest with night and twilight (the gray line) shaded; a line above each map counts the skimmers by region or the louder station by region; hover or tap a skimmer for its call, region, distance, bearing and each station's spots and SNR there. The PDF has static small multiples: every station heard (all bands), and up to four pairs on the headline band.
- New table `skimmer_locations` (skimmer, grid, latitude, longitude, region) in the Excel and CSV downloads. Land is drawn from Natural Earth 1:50m (public domain), stored as a 29 KB mask. The HTML report is about 0.6 MB larger with the map data.

## 2026.12.07 (power categories, Figure 3 layout)

- Power categories: single-op entries can be entered as high power (1500 W, the default), low power (100 W) or QRP (5 W); a new Power choice on the form, also read from a Cabrillo log's CATEGORY-POWER line. Multi-op entries are taken as high power. NAQP contests are low power only, so every NAQP entry is taken as 100 W (new calendar field `max_power`). Each station is assumed to run its category's limit (from the CQ, ARRL, NAQP and Stew Perry rules, checked 2026-12-07). Reports say so; when the stations compared are in different power categories, signal comparisons also give the difference after allowing for power (11.8 dB for 1500 W against 100 W, 24.8 dB against 5 W, 13.0 dB for 100 W against 5 W). The stations table carries each station's power and watts.
- Multi-op low power, where the contest has it: each calendar entry can list the power categories its multi-op entries may enter (`multi_power`, default first); the form offers them and a log's CATEGORY-POWER is kept when the contest allows it. From the rules (checked 2026-12-07): Multi-Single low power in CQ WW (CW, SSB, RTTY), CQ WPX, ARRL DX, ARRL 10 m, ARRL 160 m, RTTY Roundup and Sweepstakes; Multi-One and Multi-Multi low power in the All Asian DX and NYQP; multi-op high, low or QRP in the Stew Perry; IARU HF Multi-Two is low power only (and its Multi-Single high power only). CQ 160, WAE and the other multi types stay high power. The calendar check rejects malformed power fields.
- Figure 3 (CQ time by band): the y axis leaves room above the tallest bar, and the legend sits above the plot, so the value labels no longer run into the legend and title.

## 2026.12.07 (share of active skimmers)

- Share of active skimmers: reach now shows, beside the raw skimmer counts, the share of the skimmers active on each band that heard each station ("heard by 62% of the skimmers active on 40 m"). Raw counts depend on how many skimmers a band has, so they can't be compared across bands; the share can. It is shown overall in a new "Share of active" column of the skimmers-by-region table and by continent in a new table, counted over the hours each station was heard on the band by at least 2 skimmers. The RBN counts active skimmers by continent, so a continent appears only when all its regions were chosen. New table `skimmer_share` in the Excel and CSV downloads. Existing numbers are unchanged. Prompted by a user's question about skimmer populations on each band.

## 2026.12.07 (two-band running, 2BSIQ wording)

- deploy.sh asks you to confirm the alert email subscription only while it is still pending; once confirmed it says where alerts and invitation requests go.
- Reports call CQs alternating between two bands the signature of 2BSIQ (SO2R running on two bands at once), not of SO2R as such. Thanks to a user for the correction.
- Two-band running, hour by hour: reports count the hours each station ran two bands at once. Single-op all-band entries are described in terms of 2BSIQ; M/2 and M/M in terms of running two or more bands at once (multi-single and single-band entries are unchanged). Hours on one band only are listed with their likely causes. When two entries of the same kind are less than 1,000 km apart, a new "Two-band running, compared" section lists the hours one ran two bands while the other ran one (pointing to station, operator or staffing differences) and the hours both ran one (pointing to propagation); the short version notes any advantage.

## 2026.12.06 (invitation requests, New comparison, "weaker")

- Reports say a station was "weaker", not "quieter", when its signal was lower.
- "New comparison" button between the Outputs card and Your comparisons: clears the stations, re-checks every skimmer region, restores the default outputs (PDF and web page) and clears the status line. The contest stays selected. Disabled while a comparison is running.
- Invitation requests: "No login? Request an invitation" on the sign-in card takes an email address, call sign and optional note. Requests are stored for 90 days and emailed to the alert address with the invite command; nothing is sent to the requester. Abuse limits: hidden bot trap, minimum time on the page, 3 a day per network address, 1 a week per email address, 25 a day in all. New route `POST /api/invite-requests` without sign-in; the API function may now publish to the alert topic.

## 2026.12.05 (zip download, skimmer regions)

- "Everything (zip)" download: one zip with all of a comparison's outputs and a README. Built when a job finishes; comparisons made earlier get theirs the first time their downloads are opened. Deleted with the other outputs.
- Skimmer region selection: a new step on the form with a checkbox for each of the 8 skimmer regions, all checked by default. Unchecking regions (western North America for a US station in a DX contest, or everything but Europe for a Europe-only study) limits the comparison, the signal and reach tables and the narrative to the chosen regions. Screening and single-band detection still use every skimmer, and the report says how many spots the choice set aside. The job list shows the regions when fewer than all 8 were used.

## 2026.12.05 (locations)

- Locations: a grid square field is offered for every contest, with the section or state list as the fallback. The most precise location is used, whether entered or read from an uploaded log: grid square, then ARRL/RAC section, then state or province. A log's location replaces a less precise one entered on the form, and the upload line and the report say so.
- US English spelling throughout.

## 2026.12.05 (report)

- The PDF and HTML reports are now a written report in the layout of the CQWW CW 2026 RBN study: a short version with the headline results, the stations, how the RBN sees a contest station and how spots were screened, radio conditions, when and where each station called CQ (with a paragraph per station), signal strength by band and receive region with direct-pair tables, reach, what each station can take away, caveats, and appendices. Every sentence is generated from the tables.
- New charts: CQ hours by band, the headline band's hour-by-hour margin, the European opening on that band, and reach by distance per band. The conditions chart now shows Kp as bars above colored band lines.
- Figures are numbered; the PDF uses DejaVu Sans so −, ±, ≤ and ° print correctly.

## 2026.12.05 (stats)

- Public usage page at `/stats/`, in the same design as the 10 GHz analyzer's: visits, comparisons, users, contests, bands, skimmer regions, outputs, run times, and a map of station-to-skimmer paths. Rebuilt hourly and after each deploy.
- The home page background draws those paths (great circles from each compared station to the skimmers that heard it, summed over all comparisons) and the RBN's skimmers, with a slow animation that stops when the browser asks for reduced motion.
- Anonymous usage records: no call signs, no email addresses; users and visitors are salted one-way hashes, and positions are rounded to 1 degree.

## 2026.12.05 (later)

- Header: "rbncompare by K2UA", linking to the GitHub project.
- Single-band entries: the band is detected from the confirmed spots or the log when not chosen; the band list always offers "Detect from spots" and rebuilds when opened.
- Progress bar, current stage and elapsed time while an analysis runs.
- Today's comparison quota shown under "Your comparisons", with a button for 3 more (granted automatically, up to 5 days in a row).

## 2026.12.05

First version.

- RBN daily zips upload straight to S3, are converted to Parquet (CW and RTTY spots) and kept with Intelligent-Tiering, in folders by UTC date. The contest is detected from the file's date using the editable calendar; SSB contests are recognized and refused.
- Up to five stations per comparison, each with a category and a position (grid square for grid-exchange contests, otherwise state/province or ARRL/RAC section). Optional Cabrillo logs fill these in and replace second-skimmer screening with log screening.
- Outputs: PDF, HTML, Excel, CSV (zip) and an infographic PNG.
- Cognito sign-in, invite only; daily limits of 4 RBN uploads, 10 comparisons and 20 Cabrillo logs per user.
- $20/month budget on the app=rbncompare tag, error alarms, and a monthly cost and usage email.
