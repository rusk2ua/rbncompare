# Changelog

## 2026.12.05 (later)

- Header: "rbncompare by K2UA", linking to the GitHub project.
- Single-band entries: the band is detected from the confirmed spots or the log when not chosen; the band list always offers "Detect from spots" and rebuilds when opened.
- Progress bar, current stage and elapsed time while an analysis runs.
- Today's comparison quota shown under "Your comparisons", with a button for 3 more (granted automatically, up to 5 days in a row).

## 2026.12.05

First version.

- RBN daily zips upload straight to S3, are converted to Parquet (CW and RTTY spots) and kept with Intelligent-Tiering, in folders by UTC date. The contest is detected from the file's date using the editable calendar; SSB contests are recognised and refused.
- Up to five stations per comparison, each with a category and a position (grid square for grid-exchange contests, otherwise state/province or ARRL/RAC section). Optional Cabrillo logs fill these in and replace second-skimmer screening with log screening.
- Outputs: PDF, HTML, Excel, CSV (zip) and an infographic PNG.
- Cognito sign-in, invite only; daily limits of 4 RBN uploads, 10 comparisons and 20 Cabrillo logs per user.
- $20/month budget on the app=rbncompare tag, error alarms, and a monthly cost and usage email.
