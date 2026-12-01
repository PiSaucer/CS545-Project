# PyPI Cryptography Package Adoption Analysis

## Research Objective

This investigation examines how observed PyPI downloads shift
between versions of the `cryptography` package following new
releases.

The analysis follows the team's research question:

**How quickly do observed PyPI downloads shift from older package
versions to newer versions after a release?**

Adoption refers to the percentage of observed download events
attributed to a version, not unique users or installations.

## Data Collection

Download records were collected from Google's public BigQuery
dataset `bigquery-public-data.pypi.file_downloads`.

The final observation period covers April 1 through
October 31, 2026 (UTC).

### Validated Dataset

| Measurement | Result |
|---|---:|
| Observation period | 214 consecutive days |
| Recorded download events | 6,510,992,991 |
| Aggregated date-version records | 33,604 |
| Distinct version identifiers | 161 |
| Stable releases examined | 8 |
| Validated extraction batches | 119 |
| Duplicate date-version records | 0 |
| Unknown-version downloads | 0 |

The analysis uses daily download aggregates rather than
individual event-level records.

Queries were executed in bounded date batches, with BigQuery
dry runs and scan limits used to manage processing costs.
Extraction manifests were checked against the collected
CSV data before the master dataset was created.

## Stable Releases Examined

Release dates were obtained from PyPI distribution metadata.

| Version | Release date (UTC) |
|---|---|
| 46.0.7 | 2026-04-08 |
| 47.0.0 | 2026-04-24 |
| 48.0.0 | 2026-05-04 |
| 48.0.1 | 2026-06-09 |
| 49.0.0 | 2026-06-12 |
| 50.0.0 | 2026-07-31 |
| 50.0.1 | 2026-08-25 |
| 50.0.2 | 2026-09-30 |

## Adoption Measurement

Daily adoption share was calculated as:

**Adoption share (%) = version downloads / total package downloads × 100**

Release dates are day 0. Threshold measurements begin on
day 1, the first complete UTC day following publication.

Threshold timing is measured while each version remains
the newest stable release.

### Release Comparison

| Version | Day 1 | Day 7 | Days to 50% | Newest days |
|---|---:|---:|---:|---:|
| 46.0.7 | 55.62% | 58.31% | 1 | 16 |
| 47.0.0 | 59.88% | 54.53% | 1 | 10 |
| 48.0.0 | 50.56% | 52.61% | 1 | 36 |
| 48.0.1 | 51.04% | 3.66% | 1 | 3 |
| 49.0.0 | 52.36% | 50.99% | 1 | 49 |
| 50.0.0 | 45.20% | 48.87% | 8 | 25 |
| 50.0.1 | 47.97% | 45.79% | 12 | 36 |
| 50.0.2 | 43.85% | 43.49% | 24 | 32 |

All eight selected releases reached 25% download share
by their first complete UTC day.

None reached 75% while remaining the newest release.

## Principal Findings

### Rapid Initial Majority Adoption

Versions 46.0.7 through 49.0.0 each exceeded 50% of
observed daily downloads on their first complete day.

### Slower Majority Adoption Among 50.x Releases

Versions 50.0.0, 50.0.1, and 50.0.2 first reached the
50% threshold on days 8, 12, and 24, respectively.

This describes an observed pattern, not a demonstrated
causal change in developer behavior.

### Rapid Release Supersession

Version 48.0.1 was superseded by 49.0.0 after only
three calendar days.

Its download share fell from 51.04% on day 1 to
3.66% on day 7, after the successor release appeared.

This decline should not be interpreted as unsuccessful
initial adoption.

### Persistence of Earlier Release Series

The 50.x release series accounted for approximately
69.6% of recorded downloads on October 31, 2026.

The remaining 30.4% involved earlier release series,
demonstrating continued download activity for older versions.

## Limitations

- Download events are not unique developers, installations,
  or confirmed package usage.
- Automated builds, caches, mirrors, dependency constraints,
  and compatibility requirements can affect download shares.
- PyPI logging behavior changed during the observation period.
  Historical queries applied distribution-artifact filtering;
  the previously collected September 23–October 28 records
  came from the newer logging regime.
- The logging change limits causal interpretation of differences
  between earlier releases and the 50.x series.
- Short intervals between releases complicate comparisons
  of adoption and later declines.
- Crossing a threshold once does not establish sustained
  majority adoption.

## Reproducibility

The `gwright/` directory contains collection and analysis
scripts, release metadata, validation outputs, the aggregated
214-day master CSV, and final visualizations.

Primary final artifacts:

- `results/cryptography_2026-04-01_to_2026-10-31_daily.csv`
- `results/cryptography_release_dates_2026.json`
- `results/cryptography_release_metrics.csv`
- `finalize_cryptography_report.py`
- `cryptography_section.tex`
- `figures/cryptography_release_aligned_adoption.pdf`
- `figures/cryptography_download_share_by_release_series.pdf`

See `OVERLEAF_INTEGRATION.md` for instructions on using
the report subsection and figures in the team's LaTeX paper.

## Original Pilot Investigation

The investigation originally examined version 50.0.2
over a nine-day period around its September 30 release.

That preliminary analysis found that 50.0.2 did not reach
50% download share within its first seven complete days.
The expanded 214-day investigation subsequently established
that it first crossed the threshold on day 24.

The earlier exploratory datasets and figures remain available
in the repository for reference.
