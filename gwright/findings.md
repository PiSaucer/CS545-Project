# PyPI Cryptography Package Adoption Analysis

## Objective

This investigation examines how PyPI download activity shifted following the release of `cryptography` version 50.0.2 on September 30, 2026. The objective is to measure how quickly downloads shifted toward the new version and how much demand remained for previous versions.

## Data Collection and Processing

Download records were obtained from the public `bigquery-public-data.pypi.file_downloads` dataset using Google BigQuery and Python.

The analysis covers September 29 through October 7, 2026, including one day before release, the partial release day, and seven complete post-release days.

The queries aggregated download events by UTC date and package version. Two query results were combined into a single dataset containing:

- **369,265,587 observed downloads**
- **1,440 aggregated date-version records**
- **Nine calendar dates**

Validation confirmed that the exported download totals matched the extraction manifests, all nine dates were represented, and no duplicate date-version keys or negative download counts were present.

## Adoption Measurements

Daily adoption share was calculated as:

**Version adoption share (%) = (Version downloads / Total package downloads) × 100**

Version 50.0.2 was compared with the immediately preceding version, 50.0.1, and all other recorded versions.

The release day was excluded from threshold measurements because it represented only partial-day availability.

## Findings

Version 50.0.2 reached **43.85% of observed downloads on October 1**, its first complete day after release.

Its share peaked at **47.83% on October 4**, before declining to **43.49% by October 7**.

Meanwhile, the immediately preceding version, 50.0.1, declined from 53.43% of observed downloads before the release to 12.20% on the seventh complete day.

The new version did not reach the 50% download-share threshold during the seven-day observation window.

These observations indicate a rapid initial shift toward the new version, while substantial download activity continued across other versions.

## Limitations

PyPI downloads do not necessarily represent unique users, successful installations, or actual package usage. Automated environments, CI/CD pipelines, dependencies, and package mirrors can influence recorded download activity.

The analysis covers only seven complete post-release days, limiting conclusions about longer-term adoption.

The grouping labeled "all other versions" includes every recorded version except 50.0.1 and 50.0.2. It does not distinguish among those versions individually.

Data validation established consistency within the extracted dataset but does not independently guarantee completeness of the underlying PyPI logs.

## Conclusion

The release of `cryptography` 50.0.2 was followed by a rapid redistribution of observed downloads away from version 50.0.1. However, the new version did not attain a majority of downloads during the first seven complete days.

The results demonstrate that adoption of a new package release does not necessarily result in the immediate disappearance of downloads for existing versions.