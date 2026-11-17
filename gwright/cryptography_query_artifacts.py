
#!/usr/bin/env python3
"""
COSC 445/545 - PyPI Adoption Research
Package: cryptography
Author: Greyson Wright

Retrieve daily PyPI download counts by package version.
Queries are dry-run only unless --execute is specified.
"""

import argparse
import csv
import json
from datetime import date, datetime, timezone
from pathlib import Path

from google.cloud import bigquery


# --------------------------------------------------
# Configuration
# --------------------------------------------------

PROJECT_ID = "cosc445-cryptography"
PACKAGE = "cryptography"
TABLE = "bigquery-public-data.pypi.file_downloads"

# September 30, 2026: cryptography 50.0.2 release
DEFAULT_START = "2026-09-29"
DEFAULT_END = "2026-10-07"


# --------------------------------------------------
# BigQuery SQL
# --------------------------------------------------

SQL = rf"""
SELECT
    DATE(timestamp, 'UTC') AS day,
    COALESCE(file.version, 'unknown') AS package_version,
    COUNT(*) AS downloads

FROM `{TABLE}`

WHERE timestamp >= TIMESTAMP(@start_date)
  AND timestamp < TIMESTAMP(DATE_ADD(@end_date, INTERVAL 1 DAY))
  AND project = @package
  AND file.project = @package
  AND REGEXP_CONTAINS(LOWER(file.filename), r'\.(whl|tar\.gz|zip)$')

GROUP BY day, package_version
ORDER BY day, package_version
"""


def main():
    parser = argparse.ArgumentParser(
        description="Extract cryptography version downloads from PyPI"
    )

    parser.add_argument("--start-date", default=DEFAULT_START)
    parser.add_argument("--end-date", default=DEFAULT_END)
    parser.add_argument("--max-gib", type=float, default=10.0)
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Execute the query after checking the scan estimate"
    )

    args = parser.parse_args()

    start_date = date.fromisoformat(args.start_date)
    end_date = date.fromisoformat(args.end_date)

    if start_date > end_date:
        parser.error("Start date must not be after end date")

    if args.max_gib <= 0:
        parser.error("--max-gib must be positive")

    client = bigquery.Client(project=PROJECT_ID)

    parameters = [
        bigquery.ScalarQueryParameter(
            "start_date", "DATE", start_date
        ),
        bigquery.ScalarQueryParameter(
            "end_date", "DATE", end_date
        ),
        bigquery.ScalarQueryParameter(
            "package", "STRING", PACKAGE
        ),
    ]

    # --------------------------------------------------
    # Dry run: estimate scanned data before execution
    # --------------------------------------------------

    dry_config = bigquery.QueryJobConfig(
        dry_run=True,
        use_query_cache=False,
        query_parameters=parameters
    )

    dry_job = client.query(SQL, job_config=dry_config)

    estimated_bytes = int(dry_job.total_bytes_processed or 0)
    estimated_gib = estimated_bytes / (1024 ** 3)
    max_bytes = int(args.max_gib * (1024 ** 3))

    print(f"Package: {PACKAGE}")
    print(f"Period: {start_date} through {end_date}")
    print(f"Estimated scan: {estimated_gib:.3f} GiB")
    print(f"Scan limit: {args.max_gib:.3f} GiB")

    if not args.execute:
        print("DRY RUN COMPLETE - no download query executed.")
        return

    if estimated_bytes > max_bytes:
        raise SystemExit(
            "Query exceeds scan limit. Execution cancelled."
        )

    # --------------------------------------------------
    # Execute with a hard BigQuery billing limit
    # --------------------------------------------------

    query_config = bigquery.QueryJobConfig(
        query_parameters=parameters,
        maximum_bytes_billed=max_bytes
    )

    job = client.query(SQL, job_config=query_config)
    rows = list(job.result())

    # --------------------------------------------------
    # Export results and document provenance
    # --------------------------------------------------

    output_dir = Path(__file__).resolve().parent / "results"
    output_dir.mkdir(exist_ok=True)

    prefix = f"{PACKAGE}_{start_date}_to_{end_date}"
    csv_path = output_dir / f"{prefix}_daily.csv"
    manifest_path = output_dir / f"{prefix}_manifest.json"
    sql_path = output_dir / f"{prefix}_query.sql"

    total_downloads = 0

    with csv_path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(["date", "package_version", "downloads"])

        for row in rows:
            downloads = int(row["downloads"])
            total_downloads += downloads

            writer.writerow([
                row["day"].isoformat(),
                row["package_version"],
                downloads
            ])

    sql_path.write_text(SQL.strip() + "\n", encoding="utf-8")

    manifest = {
        "package": PACKAGE,
        "source": TABLE,
        "start_date_utc": str(start_date),
        "end_date_utc": str(end_date),
        "extracted_at_utc": datetime.now(timezone.utc).isoformat(),
        "query_job_id": job.job_id,
        "estimated_bytes": estimated_bytes,
        "processed_bytes": job.total_bytes_processed,
        "row_count": len(rows),
        "observed_downloads": total_downloads,
        "version_field": "file.version",
        "query_filters": ["project", "file.project", "timestamp"],
    }

    with manifest_path.open("w", encoding="utf-8") as file:
        json.dump(manifest, file, indent=2)

    print(f"Query completed: {len(rows):,} aggregated rows")
    print(f"Observed downloads: {total_downloads:,}")
    print(f"CSV saved: {csv_path}")
    print(f"Manifest saved: {manifest_path}")
    print(f"SQL saved: {sql_path}")


if __name__ == "__main__":
    main()
