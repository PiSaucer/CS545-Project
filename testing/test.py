#!/usr/bin/env python3
# test.py
# Combine PyPI download counts with distribution metadata.

import os
from pprint import pprint

from dotenv import load_dotenv
from google.cloud import bigquery


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
load_dotenv()
PROJECT_ID = os.getenv("GCLOUD_PROJECT_ID")
if not PROJECT_ID:
    raise ValueError(
        "GCLOUD_PROJECT_ID is not set in .env\n\n"
        "Example:\n"
        "GCLOUD_PROJECT_ID=my-google-cloud-project"
    )
client = bigquery.Client(project=PROJECT_ID)

# Package we want to examine.
PACKAGE = "requests"

# ---------------------------------------------------------------------------
# Query
# ---------------------------------------------------------------------------
query = """
WITH download_counts AS (
    SELECT
        file.project AS project,
        file.version AS version,
        COUNT(*) AS downloads
    FROM `bigquery-public-data.pypi.file_downloads`

    -- file_downloads is partitioned by timestamp.
    -- Keeping this date filter is extremely important because the complete
    -- PyPI download table is enormous.
    WHERE DATE(timestamp) = DATE_SUB(CURRENT_DATE(), INTERVAL 1 DAY)
      AND LOWER(file.project) = LOWER(@package)

    GROUP BY
        project,
        version
)

SELECT
    d.project,
    d.version,
    d.downloads,

    -- Distribution metadata
    m.name,
    m.summary,
    m.author,
    m.author_email,
    m.license,
    m.home_page,
    m.requires_python,
    m.requires_dist

FROM download_counts AS d

LEFT JOIN `bigquery-public-data.pypi.distribution_metadata` AS m
    ON LOWER(d.project) = LOWER(m.name)
    AND d.version = m.version

ORDER BY
    d.downloads DESC
"""

# Use a query parameter rather than inserting the package name directly
# into the SQL string.
job_config = bigquery.QueryJobConfig(
    query_parameters=[
        bigquery.ScalarQueryParameter(
            "package",
            "STRING",
            PACKAGE,
        )
    ]
)

# ---------------------------------------------------------------------------
# Dry run
#
# This lets us see how much data BigQuery intends to scan BEFORE executing
# the query.
# ---------------------------------------------------------------------------

dry_run_config = bigquery.QueryJobConfig(
    dry_run=True,
    use_query_cache=False,
    query_parameters=job_config.query_parameters,
)

dry_job = client.query(
    query,
    job_config=dry_run_config,
)

bytes_scanned = dry_job.total_bytes_processed

print("=" * 80)
print("QUERY ESTIMATE")
print("=" * 80)

print(f"Package: {PACKAGE}")
print(f"Estimated bytes scanned: {bytes_scanned:,}")
print(f"Estimated GiB scanned: {bytes_scanned / 1024**3:.2f}")

# ---------------------------------------------------------------------------
# Execute
# ---------------------------------------------------------------------------
print()
print("=" * 80)
print(f"{PACKAGE.upper()} DOWNLOADS + METADATA")
print("=" * 80)

rows = client.query(
    query,
    job_config=job_config,
).result()

for row in rows:
    pprint(dict(row), sort_dicts=False)
    print()
