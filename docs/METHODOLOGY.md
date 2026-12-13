# RBN comparison: methodology

This document explains how rbncompare.microwavedx.com turns Reverse Beacon Network (RBN) spots into the numbers, tables and figures in its reports. It is written for people who want to check the method, question it or suggest improvements. Comments are welcome as [GitHub issues](https://github.com/rusk2ua/rbncompare/issues).

Every threshold below is a constant in the code (mostly `backend/app/analysis.py`, `report.py` and `maps.py`), so each one can be argued with and changed. The table names in `code font` are the sheets in the Excel download and the files in the CSV zip, which hold every number the reports use.

Contents:

1. [The data](#1-the-data)
2. [Which spots are used](#2-which-spots-are-used)
3. [Time calling CQ](#3-time-calling-cq)
4. [Cabrillo logs](#4-cabrillo-logs)
5. [Signal strength](#5-signal-strength)
6. [Reach](#6-reach)
7. [Power](#7-power)
8. [Conditions](#8-conditions)
9. [Maps](#9-maps)
10. [Known limitations and open questions](#10-known-limitations-and-open-questions)
11. [Where to find each table](#11-where-to-find-each-table)

## 1. The data

- **Spots.** The RBN publishes one raw file per UTC day at reversebeacon.net. Each spot has the skimmer's call, the spotted call, frequency, band, SNR (whole dB), speed (WPM), mode (CW or RTTY), and the RBN's tag for what the station was sending ("CQ" for a station calling CQ or TEST). A comparison reads the days the contest covers and keeps the spots inside the contest window, in the contest's mode.
- **Skimmer positions.** From the RBN's node list (call, grid square, latitude, longitude), fetched when the day is loaded, with a bundled copy as a fallback. A skimmer is placed at the center of its grid square.
- **Station positions.** From the form or the Cabrillo log, the most precise first: grid square, then ARRL/RAC section, then state or province (an approximate center). A state can span hundreds of km, so distances from a state-level position are good to a few hundred km.
- **Geomagnetic data.** Kp, ap, solar flux and sunspot number from GFZ Potsdam, when it can be reached.
- **Contest dates.** From the calendar (`calendar/contests.json`). Past years back to 2009 are computed from each contest's date rule; the README's "Editing the calendar" says how they were checked.
- **Calls.** Spots are matched to the exact call entered. Portable and suffixed forms (CALL/1, CALL/P and so on) are counted and mentioned in the report but not merged.

## 2. Which spots are used

Screening happens in this order. The `spot_screening` table counts the spots kept and dropped per station and band in steps 1 to 3, and `spots_dropped` lists each of those dropped spots with its reason. Step 4 is reported in the report itself.

1. **Contest bands only.** Spots on WARC bands or bands the contest doesn't use are dropped.
2. **Busted spots.** A skimmer sometimes decodes a call wrongly. A spot is kept when it is confirmed:
   - without a log: another skimmer spotted the same call on the same band within 1 kHz and 10 minutes;
   - with a log: the log has a QSO on that band within 10 minutes of the spot (see [section 4](#4-cabrillo-logs)).
3. **Single-band entries.** Spots on other bands are dropped. When the band isn't given, it is taken from the log (the band with the most QSOs) or, without a log, from the spots (the band with the most confirmed spots).
4. **Skimmer regions.** The skimmers are grouped into 8 regions: Europe (EU), North America east and west of 100°W (NA-E, NA-W), Japan (JA), the rest of Asia (AS), South America (SA), Oceania (OC) and Africa (AF). If some regions are unchecked on the form, their spots are left out of everything that follows. Steps 1 to 3 still use every skimmer. The report says how many spots the choice set aside.

The result is `spots_kept`: every spot the report uses.

## 3. Time calling CQ

### What counts

The RBN's skimmers spot stations calling CQ or TEST. A station that is searching and pouncing doesn't send CQ, so it isn't spotted. In the CQWW CW 2026 sample, every spot of the stations compared is tagged "CQ".

So in these reports, **time calling CQ means time when skimmers spotted the station calling CQ.** It is a lower bound: a station calling CQ that no skimmer decoded (weak, or lost in a crowded band) isn't counted.

### How it is measured

- **Active minutes** (`active_minutes_by_band`). The contest is cut into 5-minute slots. A slot with at least one spot on a band counts as 5 minutes on that band. In the station's total, a slot counts once even if the station was spotted on two bands in it. `total_active_h` is the "Hours with spots" in the report.
- **Band segments** (`band_segments`). Stretches of spots on one band with no gap over 15 minutes, each with start, end, length, spots, the busiest run frequency (to 0.1 kHz) and skimmers. They draw the timeline figure.
- **Silences** (`silences`). Gaps of more than 30 minutes with no spot on any band, counting from the start of the contest and to its end. Their total is "Hours silent".
- **Operating pattern** (`operating_pattern`), per station:
  - `band_changes`: minute-to-minute changes of the band with the most spots that minute;
  - `pct_spots_other_band_within_2min`: the share of spots with a spot on a different band within 2 minutes;
  - `pct_spotted_minutes_on_2plus_bands`: the share of spotted minutes with spots on two or more bands;
  - `run_segments_5min_plus` and `median_segment_min`: band segments of at least 5 minutes and their median length;
  - `distinct_run_freqs`: different frequencies (to 1 kHz) summed over bands;
  - `active_h`, `silent_h` and `median_wpm`.

### Two-band running

Single-op all-band entries running 2BSIQ (SO2R running on two bands at once) and M/2 and M/M entries alternate or overlap CQs on two bands. The RBN sees this as spots on two bands within minutes of each other.

- **Hour by hour** (`two_band_hourly`). An hour counts as on the air when at least 6 of its twelve 5-minute slots have spots. It is a "two" hour when at least half of those slots have spots on two or more bands, a "one" hour when at most one slot does, and "some" in between. Hours with fewer than 6 active slots are "off".
- **Comparisons.** Two entries of the same kind (single op all band with single op all band, or M/2 or M/M with either) less than 1,000 km apart share most of their propagation. The report lists the hours one ran two bands while the other was on one, which points to the station, operator or staffing rather than propagation. It also lists the hours both were on one band, which points to propagation.
- **Multi-single** (`multi_single_two_band_minutes`). Minutes when at least two skimmers each heard the station on two bands. The RBN can't tell which transmitter sent which CQ.

## 4. Cabrillo logs

A log is optional. It is used for:

1. **Screening.** That station's spots are checked against its QSOs instead of against a second skimmer. A spot is kept when the log has a QSO on that band within 10 minutes. A real spot from a lone far-off skimmer is then kept. But a stretch of CQs more than 10 minutes from any logged QSO on that band is dropped.
2. **The band of a single-band entry**, when the form doesn't give it.
3. **Category, power and location** from the log's header (CATEGORY-POWER, GRID-LOCATOR, LOCATION, the sent exchange), when the form doesn't give them.
4. **Log against RBN** (`log_vs_rbn`, `log_qsos_hourly`, and section 4 of the report). Per station and band: QSOs, minutes with QSOs (5-minute slots with at least one QSO), and minutes spotted by the RBN. The report reads each band with 30 minutes or more of QSOs:
   - spotted time at least 80% of logged time: mostly running;
   - at most 40%: most likely search and pounce, or CQs the skimmers didn't decode;
   - in between: a mix.
5. **What the logs show** (section 4's last subsection; tables `log_summary`, `log_bands`, `log_race`, `log_activity`, `log_qsos`, `log_run_bands`, `log_multi_runs`). This needs logs that give the worked call and exchange (any normal Cabrillo log). Every scored log is compared with the reference, the first station entered whose log could be scored.
   - **Rescoring.** For contests with coded rules (CQ WW, CQ WPX, ARRL DX, NAQP and ARRL Sweepstakes; see the module docstring in logstats.py for each sponsor's rules), every QSO gets its country, continent and CQ zone from the Contest Country Files (cty.dat), using the release in force for the contest: the last one released before it started, or up to 7 days after (`ctyfiles.py`). Releases 3534 (16 October 2025) and 3639 (30 November 2026) are bundled and users can upload others; when the release in force isn't on file, the one on file dated nearest the contest is used and the report says so, its QSO points, and whether it was a new multiplier on that band. The zone is the one in the received exchange. ARRL DX: 3 points for each QSO between W/VE and DX (KH6, KL7, CY9 and CY0 are DX). W/VE stations count DXCC entities other than the USA and Canada, with WAE-only entries such as IT9 counted as their DXCC entity. DX stations count the received states (48 contiguous plus DC) and the Canadian provinces and territories plus Labrador. Multipliers count once per band. Dupes (the same call on the same band) score nothing. The result is a score before log checking. The report gives it only as context for how each station got there, with one note naming the country file and saying the sponsor's published results are final; it doesn't compare it with the claimed score. The checks below are how the method was validated. On the CQ WW RTTY 2026 sample it matched K5ZD's claimed score exactly and K4ZW's within 0.3%. On four 2025 CQ WW CW logs (ND3T, W1KM, K5GN, AA4NC) the rescored zones and countries match the official results' band breakdowns to within one or two per band (K5GN: five more countries before log checking, with KG4 calls other than KG4 plus two letters counted as the USA), and the scores are within 0.5% of the claimed scores; the rest of the difference is QSOs that log checking removed. On four 2025 CQ WW SSB logs (K1LZ, N2IC, W9RE, K5TR), rescored with CTY-3534, zones match the official results (K5TR two more) and countries are 0 to 6 more, before log checking; W9RE's rescored score equals its claimed score. With the 2026 file, three of them came out 5 to 8 countries short, because it no longer lists the 2025 special calls TO4K and TO2M (zone 8), which look up as France. The Excel and CSV `log_summary` table flags such calls (`zone_mismatch`): any call worked at least twice, always with the same received zone, that its country never uses.
   - **Running or search and pounce, from the frequency.** Cabrillo has no run/S&P field, but a station running stays on one frequency. A QSO counts as running when it is within 0.5 kHz of the QSO before or after it on the same band, within 15 minutes; otherwise search and pounce. Logs that record only the band edge (for example 14000 for every 20m QSO) can't be read this way and are left unclassified.
   - **Off time.** Gaps of 60 minutes or more with no QSO, the length CQ WW uses for an off time in its Classic overlay (rule V.B.1; single operators have no time limit, V.A.1), also counted before the first QSO and after the last. "QSOs per hour on" divides QSOs by the remaining hours.
   - **The race.** Cumulative QSOs, points, multipliers and score every 10 minutes. For each log against the reference the report finds when the lead changed hands, the biggest lead and whether it came during the winner's off time.
   - **Bands running at once.** A run frequency is held from one run QSO on it to the next when they are no more than 10 minutes apart, once it has at least 3 QSOs. Each minute is counted by how many run frequencies were held (one, two, three or more), with the QSOs logged in those minutes. Two held at once is 2BSIQ; three is beyond it, and stretches of at least 10 minutes are listed with each band's frequency, QSOs and new multipliers. A band is called "slow but for multipliers" when it had the fewest QSOs in those stretches and at least 1.5 times the others' new multipliers per QSO; an earlier run "kept going while new bands opened" when it was held at least 30 minutes before the stretch, ended within 30 minutes after it, and had under half the QSOs of the busiest band there. Cabrillo times are to the minute, so the order of bands within a minute is the log's order. Most logs don't say which radio made each QSO, so the count of radios is not known.
   - **Where the difference came from.** The score is points × multipliers, so the ratio of two scores is the ratio of points times the ratio of multipliers; the report says which was larger, and (with three or more logs) splits the lead between them on a log scale: ln(points ratio) ÷ ln(score ratio) is the QSO-point share. Differences are broken down by band, by multiplier type and by the continent worked.
   - **What a multiplier is worth.** One more multiplier adds the station's QSO points to its score; one more QSO adds about its average points a QSO times its multipliers. Their ratio is QSOs ÷ multipliers, which the report gives as "one multiplier was worth as much as N QSOs", and converts to hours at the station's on-air rate.
   - **Signal against QSOs.** For each band, the matched model's European dB difference (section 5) beside each station's European QSOs and hours running. Where one station was clearly louder in Europe (at least 1 dB and twice the standard error) but logged at least 15% fewer European QSOs, the report says so, with the hours each ran the band.

### Logs-only comparisons (SSB)

The RBN doesn't spot SSB, so an SSB contest is compared from the logs alone (`logsonly.py`), and every station must have one. The analysis is the log analysis above, unchanged; the report has a short version, the stations, "What the logs show", the takeaways from the logs, caveats and a method appendix. Nothing about signal, reach or CQ time is reported. The rules used for rescoring are stated in the appendix (CQ WW: 3 points between continents, 1 between countries on the same continent, 2 between countries in North America, 0 within a country; zones and countries once per band; rules IV.B and IV.C, checked 2026-12-10).

### Why the log doesn't measure CQ time

- **Cabrillo has no run or search-and-pounce field.** Minutes with QSOs are minutes making QSOs either way. The frequency test in step 5 separates them for the log's own QSOs, but not unanswered CQs.
- **A log doesn't show CQs that went unanswered.** A station calling CQ on a dead band makes no log entries, but the skimmers still spot it.
- **Comparisons must be like for like.** Usually only some of the stations compared have logs. Measuring every station's CQ time the same way, from the RBN, keeps the comparison fair.

The screening in step 1 has a side effect: long runs of unanswered CQs are under-counted for a station with a log, compared with a station screened by a second skimmer.

## 5. Signal strength

Raw SNRs can't be compared across stations: one skimmer has a better antenna, a quieter location or a different path. Stations are compared only where **the same skimmer heard them on the same band at nearly the same time**, so the skimmer's antenna, noise and distance cancel out.

### Paired SNR

(`paired_snr`, `paired_snr_summary`, `paired_snr_by_region`.) For each pair of stations, each spot of the first is matched to the nearest spot of the second by the same skimmer on the same band within 10 minutes. The difference is A minus B in dB. Summaries need at least 10 pairs, and give the median, the mean and the 25th and 75th percentiles. The hourly margin figure uses hours with at least 8 pairs.

### Fixed-effects model

(`fixed_effects_snr`.) For each band, a least-squares fit of

> SNR = station + skimmer + 2-hour block

over the spots of skimmers that heard at least two of the stations. The station terms are each station's signal relative to the band's reference (the first station entered that was heard on that band), with standard errors. The report shows 95% intervals (±1.96 standard errors). The model is also fitted separately for skimmers in EU, NA-E, NA-W, JA and SA, shown where both stations have at least 30 spots in that region.

The model uses every spot, not just exact pairs, and it absorbs changing conditions through the 2-hour blocks. The paired medians are simpler and easier to explain. When the two methods agree, the result is solid.

The headline band is the one with the most stations in the model, with ties going to the band with the most spots.

### Decode floor

(`pct_spots_within_3db_of_floor`.) Each skimmer's decode floor on a band is the 2nd percentile of the SNRs of all its spots of all stations over the contest days. The table gives the share of each station's spots within 3 dB of that floor: a high share means much of the station's signal was marginal at those skimmers.

## 6. Reach

- **Skimmers** (`station_totals`, `station_band_summary`, `skimmers_by_region`, `hourly_reach`). Distinct skimmers that heard each station, overall, by band, by region and per hour.
- **Distance** (`reach_by_distance`). Distinct skimmers by great-circle distance from the station: under 1,000 km, 1,000 to 3,000, 3,000 to 6,000, 6,000 to 9,000, and over 9,000 km.
- **European share per hour** (`hourly_eu_share`). European skimmers that heard the station, as a share of all European skimmers spotting CQs on that band that hour.
- **Share of active skimmers** (`skimmer_share`). Raw counts can't be compared across bands, which have very different numbers of skimmers. For each hour a station was heard on a band by at least 2 skimmers, the skimmers that heard it are divided by the skimmers active on that band (those spotting anyone calling CQ), summed over those hours. The RBN data gives active skimmers by continent, so a continent's share is given only when all its regions were chosen (North America needs both NA-E and NA-W; Asia needs both JA and AS).

Reach counts skimmers, so it depends on CQ time and band choice as much as on signal.

## 7. Power

- Each station is assumed to run its category's limit: 1,500 W for high power, 100 W for low power, 5 W for QRP. A station may have run less.
- Single ops may enter high, low or QRP. Multi-ops are high power unless the contest's rules offer low power to that kind of multi. The contest calendar's `multi_power` field records which ones do, checked against the sponsors' rules. NAQP is 100 W for everyone.
- When stations in different power categories are compared, the report also gives the difference after allowing for power: 10·log10 of the power ratio. That is 11.8 dB for 1,500 W against 100 W, 24.8 dB against 5 W, and 13.0 dB for 100 W against 5 W.

## 8. Conditions

From all CQ spots in the RBN data, not only the stations compared (`conditions_hourly`):

- active skimmers per continent, band and hour (skimmers spotting anyone calling CQ);
- North American calls heard in Europe per band and hour, with their spots and median SNR, as a measure of the North America to Europe path;
- Kp per 3 hours (`geomagnetic`).

## 9. Maps

- **Projection.** Azimuthal equidistant, centered on the reference station (or the first station with a position; without any, the middle of the skimmers). Distance and bearing from the center are true, so a straight line from the center is the great-circle path, which is the beam heading. The rings are the distance zones of [section 6](#6-reach), then every 3,000 km.
- **Where each station was heard.** Each skimmer that heard the station, sized by its median SNR. In the web page, an hour slider shows each hour, with night shaded for the middle of the hour and twilight (sun 0° to 12° below the horizon) shaded in between.
- **Who was louder where.** For a pair of stations on a band, each skimmer with at least 3 pairs is colored toward the station that was louder there (the median of its paired differences). The color saturates at 15 dB.
- **Land.** Natural Earth 1:50m land (public domain), rasterized at 0.125° (`backend/app/data/land_mask.bin`, built by `tools/make_land_mask.py`).
- **Skimmer positions** are in `skimmer_locations`. Skimmers without a grid square aren't mapped.
- **Web page and PDF.** The web page has interactive maps. The PDF has static small multiples: every station heard, all bands; and up to four pairs on the headline band. Where the web page can't run scripts (for example, an iPhone's Files preview), it shows the PDF's static maps.

## 10. Known limitations and open questions

These are the places where the method is most likely to mislead, and where suggestions would help most.

- **Spots are not QSOs.** RBN spot rates aren't QSO rates. A station with a big pileup may CQ less often and draw fewer spots.
- **Skimmer coverage is uneven.** Europe and eastern North America have far more skimmers than other regions. Pooled results lean toward them, which is why results are also given by region.
- **Close-in skimmers.** North American skimmers near a North American station are often inside its skip zone, where the comparison reflects ground wave and short skip more than the antennas' DX performance.
- **CQ time is a lower bound,** and depends on skimmers decoding the station. Weak stations are under-counted more than strong ones.
- **Log screening under-counts unanswered CQs** (see [section 4](#4-cabrillo-logs)).
- **Rescored logs are not results.** Busted calls, uncopied exchanges and unique calls are removed in log checking, so final scores will be lower. The comparison is of what each operator logged.
- **The country file is current, not the contest's.** Special and short-lived calls drop out of later releases of the Contest Country Files, so rescoring an older contest can miss a few multipliers (flagged in the report's score note).
- **Running is inferred from the frequency.** A station that moves its run frequency by more than 0.5 kHz between QSOs, or a search-and-pounce QSO that happens to land beside the previous one, is misread. A station running with a second radio on another band is read correctly (each band is read on its own).
- **Power is assumed,** not measured. A station that ran less than its category's limit looks weaker than its antennas are.
- **Approximate positions** from a state or province skew distances and sunrise times. Use a grid square when you can.
- **SNR is whole dB** and skimmers differ in how they measure it. The paired and fixed-effects methods cancel a skimmer's offset, but not differences in how it compresses strong signals.
- **The thresholds are judgment calls:** 10 minutes for pairing and for log matching, 1 kHz for confirmation, 15 minutes for band segments, 30 minutes for silences, 5-minute slots, 2-hour blocks, 6 active slots for an on-air hour, 1,000 km for "nearby", 80% and 40% for reading a log, 3 pairs per skimmer on the maps.

## 11. Where to find each table

The Excel workbook has one sheet per table, and the CSV zip has one file per table, with the same names. Its README has the method summary, findings and caveats.

| Table | What's in it |
|---|---|
| `stations` | Each station: category, power and watts, position, whether a log was used, spots kept |
| `spot_screening`, `spots_dropped` | What screening kept and dropped, and why |
| `spots_kept` | Every spot used |
| `station_totals`, `station_band_summary` | Spots, skimmers, European and Japan/Asia skimmers, median SNR, farthest skimmer, WPM |
| `active_minutes_by_band` | Minutes spotted per band and in total |
| `band_segments`, `silences`, `operating_pattern` | Runs, gaps and operating measures |
| `two_band_hourly`, `multi_single_two_band_minutes` | Two-band running |
| `log_vs_rbn`, `log_qsos_hourly` | Log against RBN (when a log is supplied) |
| `log_summary`, `log_bands` | Each log rescored: QSOs, dupes, points, multipliers by type, score and claimed score, hours on and off, run and search-and-pounce QSOs and multipliers; by band, with QSOs by continent |
| `log_run_bands`, `log_multi_runs` | Hours with one, two and three or more run frequencies held at once, with QSOs and rate; stretches with three or more, band by band |
| `log_race`, `log_activity`, `log_qsos` | Cumulative score every 10 minutes; QSOs per 10 minutes by band, running or search and pounce; every QSO with its country, continent, points and new multipliers |
| `paired_snr`, `paired_snr_summary`, `paired_snr_by_region` | Paired SNR differences |
| `fixed_effects_snr` | The matched model, overall and by region |
| `pct_spots_within_3db_of_floor` | Spots near the decode floor |
| `run_frequencies` | Spots per run frequency |
| `hourly_reach`, `hourly_reach_allbands`, `reach_by_distance`, `skimmers_by_region`, `hourly_eu_share`, `skimmer_share` | Reach |
| `conditions_hourly`, `geomagnetic` | Conditions |
| `skimmer_locations` | Skimmer positions for the maps |
| `variant_calls` | Portable or suffixed forms of the calls (when seen) |
