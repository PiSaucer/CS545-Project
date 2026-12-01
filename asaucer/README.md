# NumPy Adoption

**COSC 545 — Fundamentals of Digital Archeology**\
**Researcher:** Alan Saucer

## Highlights

The saved analyses cover NumPy 2.4.5 through 2.5.4, with release-centered observations in 2026. Across the recorded observation windows:

* No studied release reached 50% of observed daily NumPy downloads on a complete post-release UTC day.
* Some releases reached 25% share on day 1; others reached that threshold later or not within their observed windows.
* Older versions continued to account for a majority of downloads throughout the observed periods, illustrating how package version transitions can be gradual.
* Results are window-dependent: releases superseded quickly by another stable release have fewer complete days available for comparison.

### Release adoption summary

The analysis covers seven stable NumPy releases from May through October 2026. Adoption was measured using each release's percentage of observed daily PyPI downloads, beginning with the first complete UTC day after publication.

| Version |  Day 1 |  Day 7 | Days to 25% | Days Observed |
| ------- | -----: | -----: | ----------: | ------------: |
| 2.4.5   | 34.81% |    N/A |           1 |             2 |
| 2.4.6   | 33.16% | 34.62% |           1 |            30 |
| 2.5.0   | 21.64% | 25.72% |           7 |            12 |
| 2.5.1   | 24.63% | 23.07% |          NR |            28 |
| 2.5.2   | 20.14% | 20.96% |          NR |            27 |
| 2.5.3   | 22.95% | 24.69% |          13 |            30 |
| 2.5.4   | 24.39% | 21.17% |          13 |            25 |

**Notes:** N/A indicates that the observation day was unavailable, while NR indicates that the adoption threshold was not reached within the observation window. Observation periods were limited to a maximum of 30 complete days or ended earlier when a newer stable release became available or data collection ended.

Of the seven releases, five reached 25% of observed daily downloads, but none reached 50% or 75% within their observation windows. Older versions continued to account for the majority of downloads following each release.

Across the combined dataset, 218 consecutive UTC days (April 1–November 4, 2026) contained 31,227 unique date-version observations, representing approximately **5.20 billion recorded downloads**. On the final observed day, the NumPy 2.5 minor-version series accounted for 43.65% of downloads, followed by 2.4 at 19.28% and 1.26 at 13.53%.

These findings indicate that new NumPy releases gain download share without immediately replacing older versions. The results describe observed PyPI download activity rather than unique users, installations, or confirmed upgrades.

## Figures

The repository includes combined plots generated from saved release windows.

**Version adoption across releases**

![NumPy adoption across releases](results/numpy/graphs/numpy-adoption-all-releases.png)

**Download share by minor version**

![NumPy minor-version shares](results/numpy/graphs/numpy-minor-version-shares.png)

Both figures also have accompanying `.pgf` and `.tex` outputs in [`results/numpy/graphs/`](results/numpy/graphs/). Individual release directories contain additional version, minor-version, and new-versus-older comparison figures in PNG, PDF, PGF, and LaTeX formats.

## File Structure

```plaintext
├── .env.example # Example Google Cloud project configuration
├── requirements.txt # Python dependencies
├── usage.sh # BigQuery project query-usage summary
├── usage.txt # Saved usage output
├── pypistats/ # Summary statistics exported from pypistats
├── src/
│   ├── query.py # BigQuery extraction and release-adoption metrics
│   ├── stats.py # General download statistics via pypistats
│   ├── graph.py # Charts for one saved release run
│   ├── graph2.py # Combined charts across saved NumPy runs
│   └── generate_table.py # LaTeX release-adoption summary table
└── results/ # Saved outputs from completed runs
```

## Setup

Use Python 3 and the dependencies in [`requirements.txt`](requirements.txt). Run these commands from the repository root:

```bash
git clone https://github.com/PiSaucer/CS545-Project.git
cd CS545-Project/asaucer

python3 -m venv .venv
source .venv/bin/activate # Windows: .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

You can recreate charts and inspect saved results without a Google Cloud account. Google Cloud configuration is needed only for new BigQuery queries.

### BigQuery Authentication

To query the public PyPI dataset, you need:

1. A Google Cloud project with BigQuery enabled and sufficient permissions/quota.
2. Application Default Credentials accessible to the Python BigQuery client.
3. The project ID in your environment or `asaucer/.env`.

```bash
cp .env.example .env
# Edit .env to set:
# GCLOUD_PROJECT_ID=your-google-cloud-project-id

gcloud auth application-default login
```

`query.py` accepts `GCLOUD_PROJECT_ID` or `GOOGLE_CLOUD_PROJECT`. Do not commit your credentials or personal `.env` file.

> [!WARNING]
> **Cost warning:** BigQuery queries may incur charges. The script estimates bytes processed using a **dry run**, and executed queries use a maximum-bytes-billed cap. Check the estimate and your Google Cloud billing settings before enabling execution.

## Usage

Useful `query.py` options:

| Option                    | Purpose                                                     |
| ------------------------- | ----------------------------------------------------------- |
| `--release VERSION`       | Focus on a particular stable release                        |
| `--days N`                | Choose a trailing UTC-day window for multi-release analysis |
| `--end-date YYYY-MM-DD`   | Set the last included UTC date                              |
| `--pre-days N`            | Request baseline days before the release (default 7)        |
| `--window-days N`         | Limit the post-release window (default 30)                  |
| `--min-daily-downloads N` | Minimum daily count used in threshold checks (default 100)  |
| `--installer pip`         | Filter to downloads whose installer is identified as `pip`  |
| `--max-gib N`             | Set the BigQuery scan/billing cap                           |
| `--execute-full-query`    | Run the query after the dry run                             |
| `--input-csv FILE`        | Reanalyze saved downloads without BigQuery                  |
| `--releases-file FILE`    | Use saved release metadata instead of retrieving it         |
| `--output DIR`            | Choose the root output directory                            |

See `python src/query.py --help` for the complete set of controls, including query-plan comparisons and artifact-filter sensitivity checks.

## Saved Output Files

Each completed run contains some or all of the following:

| File                                 | Contents                                                            |
| ------------------------------------ | ------------------------------------------------------------------- |
| `run-manifest.json`                  | Dates, release, source, status, filter settings, and scan estimates |
| `numpy-query.sql`                    | SQL used for the extraction                                         |
| `numpy-releases.json`                | Snapshot of PyPI release metadata                                   |
| `numpy-version-daily.csv`            | Observed downloads per UTC date and version                         |
| `numpy-adoption-daily.csv`           | Daily shares relative to release dates                              |
| `numpy-adoption-summary.csv`         | Day-1/day-7 measures, thresholds, observation lengths, censoring    |
| `numpy-adoption.json`                | Structured report with definitions and release results              |
| `numpy-adoption*.png/.pdf/.pgf/.tex` | Plots and LaTeX outputs                                             |

These snapshots make it possible to inspect and reanalyze the recorded data without repeating expensive queries. Requerying live public datasets at a later date may yield different counts or release metadata.

---

*This analysis is part of the University of Tennessee, Knoxville COSC 545 PyPI Adoption Research project (Fall 2026).*
