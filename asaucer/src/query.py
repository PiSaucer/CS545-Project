#!/usr/bin/env python3
# query.py
# Run a BigQuery query to measure PyPI version adoption after releases.

import argparse
import csv
import hashlib
import json
import os
import re
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from packaging.utils import (
    canonicalize_name,
    parse_sdist_filename,
    parse_wheel_filename,
)
from packaging.version import InvalidVersion, Version

TABLE = "bigquery-public-data.pypi.file_downloads"
# PyPI enabled artifact-only download logging during 2026-08-24. From
# 2026-08-25 00:00 UTC onward, all logged requests are distributions.
ARTIFACT_ONLY_SINCE = date(2026, 8, 25)
INDEX_URL = "https://pypi.org/simple/{package}/"
THRESHOLDS = (25, 50, 75)

def arguments():
    """Parse command-line options for download adoption analysis.

    Args:
        None.

    Returns:
        argparse.Namespace: Parsed query, analysis, and output settings.

    Raises:
        SystemExit: If help is requested or command-line syntax is invalid.
    """
    parser = argparse.ArgumentParser(description="Measure changes in PyPI version download shares after releases")
    parser.add_argument(
        "package", nargs="?", default="numpy", help="PyPI project name (default: numpy)"
    )
    parser.add_argument(
        "--days",
        type=int,
        default=90,
        help="Completed UTC days to query in multi-release mode (default: 90)",
    )
    parser.add_argument(
        "--end-date",
        type=date.fromisoformat,
        help="Last included UTC date (default: yesterday)",
    )
    parser.add_argument(
        "--release", help="Analyze just this release (query release-centered dates)"
    )
    parser.add_argument(
        "--window-days",
        type=int,
        default=30,
        help="Maximum full UTC days following a release (default: 30)",
    )
    parser.add_argument(
        "--pre-days",
        type=int,
        default=7,
        help="UTC dates to query before a targeted release (default: 7)",
    )
    parser.add_argument(
        "--min-daily-downloads",
        type=int,
        default=100,
        help="Minimum daily package downloads for threshold tests (default: 100)",
    )
    parser.add_argument(
        "--list-releases",
        action="store_true",
        help="List recent stable releases without running BigQuery",
    )
    parser.add_argument(
        "--allow-no-releases",
        action="store_true",
        help="Query even if there is no eligible release (for exploratory data only)",
    )
    parser.add_argument(
        "--force-artifact-filter",
        action="store_true",
        help="Keep the filename extension filter after 2026-08-24 for sensitivity checks",
    )
    parser.add_argument(
        "--compare-scan-plans",
        action="store_true",
        help="Dry-run an additional all-filters query for scan-cost comparison (no charge)",
    )
    parser.add_argument(
        "--try-clustered-query",
        action="store_true",
        help="Allow a large clustered-table dry-run estimate while retaining --max-gib billing cap",
    )
    parser.add_argument(
        "--installer",
        default="all",
        help="Restrict downloads to installer, e.g., pip (default: all)",
    )
    parser.add_argument(
        "--max-gib",
        type=float,
        default=10.0,
        help="BigQuery maximum scanned GiB; checks dry run and billed bytes",
    )
    parser.add_argument(
        "--execute-full-query",
        action="store_true",
        dest="execute_full_query",
        help="Execute BigQuery after the dry run (otherwise dry run only)",
    )
    parser.add_argument(
        "--input-csv",
        type=Path,
        help="Reanalyze an existing daily-version CSV without BigQuery",
    )
    parser.add_argument(
        "--releases-file",
        type=Path,
        help="Use saved release metadata JSON instead of fetching PyPI",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("results"),
        help="Root for small, versioned research outputs (default: results/)",
    )
    return parser.parse_args()

def parse_time(value):
    """Parse an upload timestamp as UTC, preserving the upload moment.

    Args:
        value: ISO 8601 timestamp; naive timestamps are treated as UTC.

    Returns:
        datetime: Timezone-aware UTC timestamp.

    Raises:
        ValueError: If the timestamp is empty or malformed.
    """
    if not value:
        raise ValueError("Missing upload time")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)

def version_from_filename(filename, expected_package):
    """Extract a version from a supported distribution filename.

    Args:
        filename: Wheel, .tar.gz, or .zip distribution filename.
        expected_package: Canonicalized project name to match.

    Returns:
        str | None: Parsed version, or None for unsupported or invalid files
            and files belonging to another project.

    Raises:
        None. Invalid filenames and versions are treated as nonmatches.
    """
    try:
        if filename.endswith(".whl"):
            name, version, _, _ = parse_wheel_filename(filename)
        elif filename.endswith((".tar.gz", ".zip")):
            name, version = parse_sdist_filename(filename)
        else:
            return None
        if canonicalize_name(name) != expected_package:
            return None
        return str(version)
    except (ValueError, InvalidVersion):
        return None

def release_snapshot(package, data):
    """Build release metadata from currently listed PyPI artifacts.

    Args:
        package: Canonicalized project name.
        data: Simple Index JSON response containing a files list.

    Returns:
        dict: Source URL, retrieval time, skipped-artifact count, and releases
            ordered by earliest upload timestamp and version.

    Raises:
        ValueError: If no artifacts have usable version and upload metadata.
    """
    releases = {}
    skipped = 0
    for file in data.get("files", []):
        filename = file.get("filename", "")
        version = version_from_filename(filename, package)
        if version is None:
            skipped += 1
            continue
        try:
            uploaded = parse_time(file.get("upload-time"))
        except (TypeError, ValueError):
            skipped += 1
            continue
        entry = releases.get(version)
        if entry is None:
            releases[version] = {
                "version": version,
                "released_at": uploaded.isoformat(),
                "yanked": bool(file.get("yanked")),
                "artifact_count": 1,
                "not_yanked_artifacts": int(not file.get("yanked")),
            }
        else:
            if uploaded < parse_time(entry["released_at"]):
                entry["released_at"] = uploaded.isoformat()
            entry["artifact_count"] += 1
            entry["not_yanked_artifacts"] += int(not file.get("yanked"))
            entry["yanked"] = entry["not_yanked_artifacts"] == 0
    if not releases:
        raise ValueError("No releases with usable upload timestamps found")
    result = {
        "source": INDEX_URL.format(package=package),
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "package": package,
        "skipped_artifacts": skipped,
        "releases": sorted(
            releases.values(), key=lambda r: (r["released_at"], r["version"])
        ),
    }
    return result

def get_releases(package):
    """Fetch the PyPI Simple Index and build a release snapshot.

    Args:
        package: Canonicalized project name.

    Returns:
        dict: Release snapshot produced by release_snapshot.

    Raises:
        SystemExit: If the request fails or the response is invalid JSON.
        ValueError: If no usable releases are found.
    """
    request = Request(
        INDEX_URL.format(package=package),
        headers={"Accept": "application/vnd.pypi.simple.v1+json"},
    )
    try:
        with urlopen(request, timeout=30) as response:
            data = json.load(response)
    except (HTTPError, URLError, TimeoutError, ValueError) as exc:
        raise SystemExit(f"Could not retrieve PyPI release dates: {exc}") from exc
    return release_snapshot(package, data)

def load_releases(path, package):
    """Load and validate a saved release snapshot.

    Args:
        path: Path to a UTF-8 release metadata JSON file.
        package: Expected canonicalized project name.

    Returns:
        dict: Snapshot with validated upload timestamps.

    Raises:
        OSError: If the file cannot be read.
        ValueError: If JSON or upload timestamps are invalid.
        KeyError: If required release fields are missing.
        SystemExit: If the snapshot belongs to another package.
    """
    snapshot = json.loads(path.read_text(encoding="utf-8"))
    if snapshot.get("package") != package:
        raise SystemExit("Release snapshot package does not match requested package")
    for row in snapshot["releases"]:
        parse_time(row["released_at"])
    return snapshot

def build_query(use_cluster_project=False, filter_artifacts=True, filter_installer=True):
    """Build parameterized SQL for daily distribution download counts.

    Args:
        use_cluster_project: Also filter the clustered top-level project column.
        filter_artifacts: Restrict filenames to supported distribution suffixes.
        filter_installer: Include the installer parameter filter.

    Returns:
        str: SQL using start_date, end_date, package, and optionally installer
            query parameters.

    Raises:
        None.
    """
    # Avoid scanning filename/installer columns when their filters are unnecessary.
    cluster_filter = "  AND project = @package\n" if use_cluster_project else ""
    artifact_filter = (
        ("  AND REGEXP_CONTAINS(LOWER(file.filename), r'\\.(whl|tar\\.gz|zip)$')\n")
        if filter_artifacts
        else ""
    )
    installer_filter = (
        ("  AND LOWER(COALESCE(details.installer.name, 'unknown')) = @installer\n")
        if filter_installer
        else ""
    )
    return f"""
SELECT
  DATE(timestamp, 'UTC') AS day,
  COALESCE(file.version, 'unknown') AS package_version,
  COUNT(*) AS downloads
FROM `{TABLE}`
WHERE timestamp >= TIMESTAMP(@start_date)
  AND timestamp < TIMESTAMP(DATE_ADD(@end_date, INTERVAL 1 DAY))
{cluster_filter}  AND file.project = @package
{artifact_filter}{installer_filter}GROUP BY day, package_version
ORDER BY day, package_version
"""

def eligible_stable_releases(snapshot, start, end, pre_days):
    """Select stable releases whose full pre-release window is in scope.

    Args:
        snapshot: Release snapshot containing versions and upload timestamps.
        start: First included UTC date.
        end: Last included UTC date.
        pre_days: Required number of UTC dates before each release.

    Returns:
        list[dict]: Eligible releases in snapshot order.

    Raises:
        KeyError: If required snapshot fields are missing.
        ValueError: If an upload timestamp is invalid.
    """
    earliest_release = start + timedelta(days=pre_days)
    return [
        r
        for r in snapshot["releases"]
        if earliest_release <= parse_time(r["released_at"]).date() <= end
        and (v := valid_version(r["version"])) is not None
        and not v.is_prerelease
        and not v.is_devrelease
    ]

def inspect_table(client):
    """Retrieve a BigQuery table and print its storage layout.

    Args:
        client: Authenticated BigQuery client.

    Returns:
        google.cloud.bigquery.Table: Table metadata.

    Raises:
        google.api_core.exceptions.GoogleAPICallError: If metadata retrieval fails.
    """
    table = client.get_table(TABLE)
    print(f"BigQuery table: {TABLE}")
    print(f"Partitioning: {table.time_partitioning}")
    print(f"Clustering: {table.clustering_fields}")
    print(f"Total table size: {table.num_bytes / 1024**4:.2f} TiB")
    return table

def supports_cluster_project(table):
    """Check whether the table has a clustered STRING project column.

    Args:
        table: BigQuery table metadata with schema and clustering fields.

    Returns:
        bool: Whether the optimized project filter is supported.

    Raises:
        None.
    """
    return "project" in (table.clustering_fields or []) and any(
        col.name == "project" and col.field_type.upper() == "STRING"
        for col in table.schema
    )

def fetch_downloads(
    package,
    start,
    end,
    installer,
    max_gib,
    execute,
    try_clustered_query=False,
    force_artifact_filter=False,
    compare_scan_plans=False,
):
    """Dry-run a download query and optionally execute it under a billing cap.

    Args:
        package: Canonicalized project name.
        start: First included UTC date.
        end: Last included UTC date.
        installer: Lowercase installer name, or all for no installer filter.
        max_gib: Maximum permitted scanned/billed gibibytes.
        execute: Whether to execute after the dry run.
        try_clustered_query: Allow an oversized estimate for a clustered query
            while preserving the execution billing cap.
        force_artifact_filter: Keep filename filtering for all date ranges.
        compare_scan_plans: Dry-run an additional query with all filters.

    Returns:
        tuple: (rows, estimated_bytes, query_sql, actual_bytes). Rows and
            actual_bytes are None for dry runs; rows contain date,
            package_version, and downloads.

    Raises:
        SystemExit: If dependencies or project configuration are missing, or
            the dry-run estimate exceeds the permitted limit.
        google.auth.exceptions.DefaultCredentialsError: If credentials are unavailable.
        google.api_core.exceptions.GoogleAPICallError: If a BigQuery request fails.
    """
    try:
        from dotenv import load_dotenv
        from google.cloud import bigquery
    except ImportError as exc:
        raise SystemExit("Install requirements: pip install google-cloud-bigquery python-dotenv packaging") from exc
    load_dotenv()
    project = os.getenv("GCLOUD_PROJECT_ID") or os.getenv("GOOGLE_CLOUD_PROJECT")
    if not project:
        raise SystemExit("Set GCLOUD_PROJECT_ID in .env or the environment")
    client = bigquery.Client(project=project)
    table = inspect_table(client)
    use_cluster_project = supports_cluster_project(table)
    if use_cluster_project:
        print("Optimization: equality on clustered top-level project and file.project")
        print("Note: both fields must agree for a download to be counted; validate this assumption.")
    else:
        print("Optimization: direct file.project equality (no REGEXP_REPLACE/LOWER)")
    params = [
        bigquery.ScalarQueryParameter("start_date", "DATE", start),
        bigquery.ScalarQueryParameter("end_date", "DATE", end),
        bigquery.ScalarQueryParameter("package", "STRING", package),
    ]
    if installer != "all":
        params.append(bigquery.ScalarQueryParameter("installer", "STRING", installer))
    filter_artifacts = force_artifact_filter or start < ARTIFACT_ONLY_SINCE
    filter_installer = installer != "all"
    query = build_query(use_cluster_project, filter_artifacts, filter_installer)
    if not filter_artifacts:
        print("Optimization: no filename scan (PyPI records only distribution files since 2026-08-25 UTC)")
    else:
        print("Filename suffix filter retained for historical comparability")
    if not filter_installer:
        print("Optimization: no installer field read (all installers included)")
    if compare_scan_plans and (not filter_artifacts or not filter_installer):
        full_query = build_query(use_cluster_project, True, True)
        full_dry = client.query(full_query, job_config=bigquery.QueryJobConfig(dry_run=True, use_query_cache=False, query_parameters=params))
        print(f"All-filters dry-run comparison: {full_dry.total_bytes_processed / 1024**3:,.3f} GiB")
    config = bigquery.QueryJobConfig(dry_run=True, use_query_cache=False, query_parameters=params)
    dry = client.query(query, job_config=config)
    estimated_bytes = dry.total_bytes_processed
    estimated_gib = estimated_bytes / 1024**3
    max_bytes = int(max_gib * 1024**3)
    print(f"BigQuery dry-run estimate: {estimated_gib:,.3f} GiB (limit {max_gib:,.3f} GiB)")
    print(f"Illustrative on-demand estimate at $6.25/TiB: ${estimated_bytes / 1024**4 * 6.25:.2f}")
    print("Dry runs may overestimate clustered queries; actual bytes are not yet known.")
    if not execute:
        print("Dry run only. Add --execute-full-query to retrieve statistics.")
        if estimated_bytes > max_bytes:
            print("Estimate exceeds --max-gib; no query was executed.")
        return None, estimated_bytes, query, None
    if estimated_bytes > max_bytes and not (
        try_clustered_query and use_cluster_project
    ):
        raise SystemExit("Dry run exceeds --max-gib. Try fewer dates, or use --try-clustered-query to attempt execution under the HARD billing cap (only when the table has the expected clustered project column).")
    if estimated_bytes > max_bytes:
        print("Attempting query despite overestimated dry run. Billing cap is still enforced.")
        print("BigQuery may reject it before running if its pre-execution estimate is too high.")
    config = bigquery.QueryJobConfig(query_parameters=params, maximum_bytes_billed=max_bytes)
    job = client.query(query, job_config=config)
    rows = [
        {
            "date": row["day"].isoformat(),
            "package_version": row["package_version"],
            "downloads": int(row["downloads"]),
        }
        for row in job.result()
    ]
    print(f"Actual BigQuery bytes processed: {job.total_bytes_processed / 1024**3:,.3f} GiB")
    return rows, estimated_bytes, query, int(job.total_bytes_processed or 0)

def load_download_csv(path, installer="all"):
    """Load daily-version or legacy detail CSV rows, merging duplicate counts.

    Args:
        path: Path to the input CSV file.
        installer: Lowercase installer filter, or all to include every row.

    Returns:
        list[dict]: Date/version-sorted rows with integer download counts.

    Raises:
        OSError: If the file cannot be read.
        ValueError: If headers, dates, counts, or installer filtering are invalid.
        csv.Error: If CSV parsing fails.
    """
    merged = Counter()
    with path.open(newline="", encoding="utf-8") as stream:
        reader = csv.DictReader(stream)
        if not reader.fieldnames:
            raise ValueError("CSV must have a header")
        needed = {"downloads", "package_version"}
        if not needed.issubset(reader.fieldnames) or not ({"date", "day"} & set(reader.fieldnames)):
            raise ValueError("CSV needs date/day, package_version and downloads columns")
        if installer != "all" and "installer" not in reader.fieldnames:
            raise ValueError("CSV has no installer column; cannot apply --installer filter")
        for row in reader:
            if (installer != "all" and (row.get("installer") or "unknown").lower() != installer):
                continue
            day = row.get("date") or row.get("day")
            date.fromisoformat(day)
            count = int(row["downloads"])
            if count < 0:
                raise ValueError("Negative download count in input CSV")
            merged[(day, row["package_version"] or "unknown")] += count
    return [
        {"date": day, "package_version": version, "downloads": count}
        for (day, version), count in sorted(merged.items())
    ]

def write_csv(path, fields, records):
    """Write records as a UTF-8 CSV with an explicit column order.

    Args:
        path: Destination file; its parent directory must exist.
        fields: Ordered column names.
        records: Iterable of dictionaries containing the output values.

    Returns:
        None.

    Raises:
        OSError: If the output cannot be written.
        ValueError: If a record contains fields outside the supplied columns.
        csv.Error: If CSV serialization fails.
    """
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(records)

def percentage(part, whole):
    """Calculate a percentage rounded to three decimal places.

    Args:
        part: Numerator count.
        whole: Denominator count.

    Returns:
        float | None: Percentage, or None when the denominator is zero.

    Raises:
        None for numeric inputs.
    """
    return round(100 * part / whole, 3) if whole else None

def valid_version(version):
    """Parse a PEP 440 version without rejecting an entire dataset.

    Args:
        version: Version string to parse.

    Returns:
        packaging.version.Version | None: Parsed version, or None if invalid.

    Raises:
        None for string inputs; InvalidVersion is handled internally.
    """
    try:
        return Version(version)
    except InvalidVersion:
        return None

def analyze_releases(downloads, snapshot, start, end, args):
    """Measure daily adoption and summarize stable-release observation windows.

    Args:
        downloads: Rows containing date, package_version, and downloads.
        snapshot: Release metadata containing first-upload timestamps and yank status.
        start: First included UTC date.
        end: Last included UTC date.
        args: Options with release, pre_days, window_days, and min_daily_downloads.

    Returns:
        tuple[list[dict], list[dict]]: Daily observations (including partial
            release day zero) and per-release summaries based on full days.
            Older versions are identified by earlier upload time, not version order.

    Raises:
        SystemExit: If the selected release is absent or not stable.
        ValueError: If dates, counts, or versions are invalid, or classification
            exceeds the daily download total.
        KeyError: If required input fields are missing.
    """
    versions = {r["version"]: r for r in snapshot["releases"]}
    stable = [
        r
        for r in snapshot["releases"]
        if (parsed := valid_version(r["version"])) is not None
        and not parsed.is_prerelease
        and not parsed.is_devrelease
    ]
    stable.sort(key=lambda r: (r["released_at"], r["version"]))
    if args.release:
        selected = str(Version(args.release))
        if selected not in versions:
            raise SystemExit(f"Release {args.release} not found in currently available metadata")
        if not any(r["version"] == selected for r in stable):
            raise SystemExit("A selected release must be a stable PEP 440 version")
    else:
        selected = None

    counts = Counter()
    for row in downloads:
        counts[(date.fromisoformat(row["date"]), row["package_version"])] += int(row["downloads"])
    by_date = defaultdict(dict)
    for (day, version), count in counts.items():
        by_date[day][version] = count

    daily = []
    summary = []
    for index, release in enumerate(stable):
        version = release["version"]
        release_time = parse_time(release["released_at"])
        released = release_time.date()
        if selected and version != selected:
            continue
        if released < start or released > end:
            continue
        
        # For multi-release mode, require observed days before the release.
        if not selected and released - timedelta(days=args.pre_days) < start:
            continue
        previous = stable[index - 1]["version"] if index else None
        
        # Prior days provide a measured baseline for older-version activity.
        baseline_start = max(start, released - timedelta(days=args.pre_days))
        baseline_days = [
            by_date.get(baseline_start + timedelta(days=i), {})
            for i in range((released - baseline_start).days)
        ]
        baseline_total = sum(sum(day.values()) for day in baseline_days)
        baseline_previous = (sum(day.get(previous, 0) for day in baseline_days) if previous else 0)
        baseline_older = sum(
            count
            for day in baseline_days
            for v, count in day.items()
            if v in versions and parse_time(versions[v]["released_at"]) < release_time
        )
        # Stop before the next stable release to avoid overlapping adoption windows.
        next_release = stable[index + 1] if index + 1 < len(stable) else None
        next_day = (parse_time(next_release["released_at"]).date() if next_release else None)
        planned_end = released + timedelta(days=args.window_days)
        actual_end = min(planned_end, end)
        if next_day is not None:
            actual_end = min(actual_end, next_day - timedelta(days=1))

        release_rows = []
        if actual_end >= released:
            for offset in range((actual_end - released).days + 1):
                day = released + timedelta(days=offset)
                downloads_on_day = by_date.get(day, {})
                total = sum(downloads_on_day.values())
                new = downloads_on_day.get(version, 0)
                older = sum(
                    count
                    for v, count in downloads_on_day.items()
                    if v != version
                    and v in versions
                    and parse_time(versions[v]["released_at"]) < release_time
                )
                other = total - new - older
                if other < 0:
                    raise ValueError("Download classification exceeds daily total")
                unknown = sum(count for v, count in downloads_on_day.items() if v not in versions)
                row = {
                    "release_version": version,
                    "release_date": released.isoformat(),
                    "previous_stable_version": previous,
                    "date": day.isoformat(),
                    "days_after_release": offset,
                    "partial_release_day": offset == 0,
                    "new_downloads": new,
                    "older_downloads": older,
                    "other_downloads": other,
                    "unknown_version_downloads": unknown,
                    "total_downloads": total,
                    "new_share_pct": percentage(new, total),
                    "older_share_pct": percentage(older, total),
                    "other_share_pct": percentage(other, total),
                }
                daily.append(row)
                release_rows.append(row)

        full_days = [r for r in release_rows if r["days_after_release"] >= 1]
        qualifies = [r for r in full_days if r["total_downloads"] >= args.min_daily_downloads]
        threshold_days = {
            f"days_to_{level}_pct": next(
                (
                    r["days_after_release"]
                    for r in qualifies
                    if r["new_share_pct"] is not None and r["new_share_pct"] >= level
                ),
                None,
            )
            for level in THRESHOLDS
        }

        def share_on_day(number, field):
            """Read one share from the enclosing release's full-day observations.

            Args:
                number: Number of full UTC days after release.
                field: Share field to retrieve from the matching row.

            Returns:
                float | None: Share, or None if the day is absent or has no downloads.

            Raises:
                KeyError: If the matching observation lacks the requested field.
            """
            match = next(
                (r for r in full_days if r["days_after_release"] == number), None
            )
            return match[field] if match and match["total_downloads"] else None

        first_week = [r for r in full_days if r["days_after_release"] <= 7]
        old_week = sum(r["older_downloads"] for r in first_week)
        total_week = sum(r["total_downloads"] for r in first_week)
        last_old = max((r["days_after_release"] for r in full_days if r["older_downloads"]), default=None)
        if actual_end < released:
            state = "same-day-or-earlier-next-release"
        elif (next_day is not None and next_day <= planned_end and actual_end == next_day - timedelta(days=1)):
            state = "next-stable-release"
        elif end < planned_end:
            state = "end-of-data"
        else:
            state = "complete"

        summary.append(
            {
                "release_version": version,
                "release_timestamp_utc": release_time.isoformat(),
                "release_date": released.isoformat(),
                "previous_stable_version": previous,
                "next_stable_version": next_release["version"]
                if next_release
                else None,
                "next_stable_release_date": next_day.isoformat() if next_day else None,
                "all_artifacts_yanked_at_retrieval": bool(release["yanked"]),
                "baseline_days_in_query": len(baseline_days),
                "baseline_total_downloads": baseline_total,
                "baseline_previous_stable_share_pct": percentage(baseline_previous, baseline_total),
                "baseline_older_versions_share_pct": percentage(baseline_older, baseline_total),
                "censor_reason": state,
                "full_days_observed": len(full_days),
                "qualifying_days": len(qualifies),
                "no_download_days": sum(r["total_downloads"] == 0 for r in full_days),
                **threshold_days,
                "new_share_day1_pct": share_on_day(1, "new_share_pct"),
                "new_share_day7_pct": share_on_day(7, "new_share_pct"),
                "new_share_day14_pct": share_on_day(14, "new_share_pct"),
                "new_share_day30_pct": share_on_day(30, "new_share_pct"),
                "older_share_day1_pct": share_on_day(1, "older_share_pct"),
                "older_share_day7_pct": share_on_day(7, "older_share_pct"),
                "older_share_day14_pct": share_on_day(14, "older_share_pct"),
                "older_share_day30_pct": share_on_day(30, "older_share_pct"),
                "older_share_first_7_observed_days_pct": percentage(old_week, total_week),
                "last_day_older_downloads_observed": last_old,
            }
        )
    return daily, summary

def result_directory(output_root, package, start, end, installer, args):
    """Derive a deterministic run directory from analysis settings.

    Args:
        output_root: Root directory for research outputs.
        package: Canonicalized project name.
        start: First included UTC date.
        end: Last included UTC date.
        installer: Installer selection used for the run.
        args: Options with release, pre_days, window_days, min_daily_downloads,
            input_csv, and optionally force_artifact_filter.

    Returns:
        Path: Package/run path incorporating a settings hash; no directory
            is created by this function.

    Raises:
        OSError: If resolving the input CSV path fails.
    """
    settings = {
        "start": str(start),
        "end": str(end),
        "installer": installer,
        "release": args.release,
        "pre_days": args.pre_days,
        "window_days": args.window_days,
        "min_daily_downloads": args.min_daily_downloads,
        "input_csv": str(args.input_csv.resolve()) if args.input_csv else None,
        "force_artifact_filter": getattr(args, "force_artifact_filter", False),
    }
    digest = hashlib.sha256(json.dumps(settings, sort_keys=True).encode()).hexdigest()[:10]
    kind = re.sub(r"[^a-zA-Z0-9._-]+", "_", args.release or "all")
    return output_root / package / f"{start}_to_{end}_{kind}_{digest}"

def write_json(path, contents):
    """Write indented UTF-8 JSON, converting unsupported values to strings.

    Args:
        path: Destination file; its parent directory must exist.
        contents: JSON-compatible data to serialize.

    Returns:
        None.

    Raises:
        OSError: If the output cannot be written.
        TypeError: If mapping keys cannot be encoded as JSON.
        ValueError: If contents contain circular references.
    """
    path.write_text(json.dumps(contents, indent=2, default=str) + "\n", encoding="utf-8")

def main():
    """Run release discovery, querying or reanalysis, and output generation.

    Args:
        None.

    Returns:
        None.

    Raises:
        SystemExit: For CLI help, invalid options, unavailable releases,
            missing configuration, or a rejected query estimate.
        OSError: If input/output files cannot be accessed.
        ValueError: If input data cannot be parsed or analyzed.
        KeyError: If required input fields are missing.
        google.auth.exceptions.DefaultCredentialsError: If credentials are unavailable.
        google.api_core.exceptions.GoogleAPICallError: If a BigQuery request fails.
    """
    args = arguments()
    output_root = args.output.expanduser().resolve()
    if args.days < 1 or args.window_days < 1 or args.pre_days < 0:
        raise SystemExit("--days and --window-days must be positive; --pre-days nonnegative")
    if args.min_daily_downloads < 1 or args.max_gib <= 0:
        raise SystemExit("--min-daily-downloads and --max-gib must be positive")
    package = canonicalize_name(args.package)
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", package):
        raise SystemExit("Invalid PyPI package name")
    installer = args.installer.strip().lower()
    if not installer:
        raise SystemExit("Installer cannot be empty")

    today = datetime.now(timezone.utc).date()
    end_cap = args.end_date or today - timedelta(days=1)
    if end_cap >= today:
        raise SystemExit("End date must be before today (UTC)")

    snapshot = (load_releases(args.releases_file, package) if args.releases_file else get_releases(package))

    if args.list_releases:
        release_dir = output_root / package
        release_dir.mkdir(parents=True, exist_ok=True)
        write_json(release_dir / "release-list.json", snapshot)
        stable = [
            r
            for r in snapshot["releases"]
            if (v := valid_version(r["version"])) is not None
            and not v.is_prerelease
            and not v.is_devrelease
        ]
        print("Most recent stable releases (UTC):")
        for r in stable[-15:][::-1]:
            print(f"  {r['version']:>16}  {r['released_at']}")
        print(f"Release metadata saved to {release_dir}")
        return

    query_sql = build_query()
    skip_reason = None
    if args.input_csv:
        rows = load_download_csv(args.input_csv, installer)
        if not rows:
            raise SystemExit("Input CSV has no rows")
        
        # Coverage comes from saved CSV; do not imply days not in the file were observed.
        start = min(date.fromisoformat(r["date"]) for r in rows)
        end = max(date.fromisoformat(r["date"]) for r in rows)
        if args.end_date:
            end = min(end, end_cap)
        rows = [r for r in rows if date.fromisoformat(r["date"]) <= end]
        print(f"Loaded {len(rows):,} daily-version rows from {args.input_csv}")
    else:
        if args.release:
            try:
                version = str(Version(args.release))
                target = next(r for r in snapshot["releases"] if r["version"] == version)
            except (InvalidVersion, StopIteration) as exc:
                raise SystemExit("Release not found in PyPI release metadata") from exc
            released = parse_time(target["released_at"]).date()
            start = released - timedelta(days=args.pre_days)
            end = min(end_cap, released + timedelta(days=args.window_days))
            
            # No need to scan days that would be censored by a later stable release.
            stable_releases = [
                r
                for r in snapshot["releases"]
                if (v := valid_version(r["version"])) is not None
                and not v.is_prerelease
                and not v.is_devrelease
            ]
            stable_releases.sort(key=lambda r: (r["released_at"], r["version"]))
            if not any(r["version"] == version for r in stable_releases):
                raise SystemExit("--release must identify a stable, non-prerelease version")
            position = next(i for i, r in enumerate(stable_releases) if r["version"] == version)
            if position + 1 < len(stable_releases):
                next_day = parse_time(stable_releases[position + 1]["released_at"]).date()
                end = min(end, max(released, next_day - timedelta(days=1)))
            if end < released:
                raise SystemExit("The selected release is after your --end-date")
        else:
            end = end_cap
            start = end - timedelta(days=args.days - 1)
        print(f"Package: {package}; installer: {installer}; UTC dates: {start} to {end}")
        qualifying_releases = eligible_stable_releases(snapshot, start, end, args.pre_days)
        if not args.release and not args.allow_no_releases and not qualifying_releases:
            skip_reason = f"No eligible stable releases between {start} and {end} with {args.pre_days} preceding UTC days inside the query window."
            rows, estimated_bytes, actual_bytes = None, 0, None
            print(f"Skipping BigQuery (0 scanned GiB): {skip_reason}")
            if args.days <= args.pre_days:
                print(f"Use --days {args.pre_days + 1} or more, reduce --pre-days, or select a specific --release.")
            else:
                print("Use --list-releases to select a real release, or --allow-no-releases for exploratory daily counts.")
        else:
            if not args.release:
                print(
                    "Eligible stable releases: "
                    + ", ".join(
                        f"{r['version']} ({parse_time(r['released_at']).date()})"
                        for r in qualifying_releases
                    )
                )
            rows, estimated_bytes, query_sql, actual_bytes = fetch_downloads(
                package,
                start,
                end,
                installer,
                args.max_gib,
                args.execute_full_query,
                args.try_clustered_query,
                args.force_artifact_filter,
                args.compare_scan_plans,
            )

    output_dir = result_directory(output_root, package, start, end, installer, args)
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / f"{package}-query.sql").write_text(query_sql.strip() + "\n", encoding="utf-8")
    write_json(
        output_dir / "run-manifest.json",
        {
            "status": "skipped-no-eligible-release"
            if skip_reason
            else (
                "dry-run"
                if rows is None
                else ("reanalysis" if args.input_csv else "completed")
            ),
            "skip_reason": skip_reason,
            "package": package,
            "release": args.release,
            "installer": installer,
            "start_date_utc": str(start),
            "end_date_utc": str(end),
            "window_days": args.window_days,
            "pre_days": args.pre_days,
            "threshold_min_daily_downloads": args.min_daily_downloads,
            "bigquery_source": None if args.input_csv else TABLE,
            "source_csv": str(args.input_csv) if args.input_csv else None,
            "dry_run_estimated_gib": None
            if args.input_csv
            else round(estimated_bytes / 1024**3, 3),
            "actual_processed_gib": None
            if args.input_csv or rows is None
            else round(actual_bytes / 1024**3, 3),
            "max_gib": args.max_gib,
            "artifact_filename_filter": None
            if args.input_csv or skip_reason
            else (args.force_artifact_filter or start < ARTIFACT_ONLY_SINCE),
            "installer_filter": None
            if args.input_csv or skip_reason
            else installer != "all",
        },
    )
    if rows is None:
        print(f"{'Skipped-run' if skip_reason else 'Dry-run'} SQL and manifest saved to {output_dir}")
        return

    write_json(output_dir / f"{package}-releases.json", snapshot)
    write_csv(output_dir / f"{package}-version-daily.csv", ["date", "package_version", "downloads"], rows)
    daily, summaries = analyze_releases(rows, snapshot, start, end, args)
    if not summaries:
        print("No eligible stable releases found in this window. Choose --release or widen --days.")

    summary_fields = [
        "release_version",
        "release_timestamp_utc",
        "release_date",
        "previous_stable_version",
        "next_stable_version",
        "next_stable_release_date",
        "all_artifacts_yanked_at_retrieval",
        "baseline_days_in_query",
        "baseline_total_downloads",
        "baseline_previous_stable_share_pct",
        "baseline_older_versions_share_pct",
        "censor_reason",
        "full_days_observed",
        "qualifying_days",
        "no_download_days",
        "days_to_25_pct",
        "days_to_50_pct",
        "days_to_75_pct",
        "new_share_day1_pct",
        "new_share_day7_pct",
        "new_share_day14_pct",
        "new_share_day30_pct",
        "older_share_day1_pct",
        "older_share_day7_pct",
        "older_share_day14_pct",
        "older_share_day30_pct",
        "older_share_first_7_observed_days_pct",
        "last_day_older_downloads_observed",
    ]
    daily_fields = [
        "release_version",
        "release_date",
        "previous_stable_version",
        "date",
        "days_after_release",
        "partial_release_day",
        "new_downloads",
        "older_downloads",
        "other_downloads",
        "unknown_version_downloads",
        "total_downloads",
        "new_share_pct",
        "older_share_pct",
        "other_share_pct",
    ]
    write_csv(output_dir / f"{package}-adoption-daily.csv", daily_fields, daily)
    write_csv(output_dir / f"{package}-adoption-summary.csv", summary_fields, summaries)
    report = {
        "package": package,
        "installer": installer,
        "date_range_utc": {"start": str(start), "end": str(end)},
        "scope": "Distribution-file requests ending in .whl, .tar.gz, or .zip",
        "definition": "New = target version; older = versions with earlier PyPI first-file upload; other = remaining versions; denominator = all observed package downloads.",
        "threshold_basis": "First complete UTC day after release (day 1 onward) with at least min_daily_downloads whose target-version share reaches the stated percentage.",
        "threshold_min_daily_downloads": args.min_daily_downloads,
        "release_window_days": args.window_days,
        "observed_downloads": sum(r["downloads"] for r in rows),
        "release_count": len(summaries),
        "release_results": summaries,
        "metadata_source": snapshot["source"],
        "metadata_retrieved_at": snapshot.get("retrieved_at"),
        "analysis_utc": datetime.now(timezone.utc).isoformat(),
        "download_source": str(args.input_csv) if args.input_csv else TABLE,
        "query_parameters": {
            "start_date": str(start),
            "end_date": str(end),
            "package": package,
            "installer": installer,
        },
    }
    write_json(output_dir / f"{package}-adoption.json", report)

    print(f"\nObserved distribution downloads: {report['observed_downloads']:,}")
    print(f"Stable releases analyzed: {len(summaries)}")
    for s in summaries:
        d50 = s["days_to_50_pct"]
        day7 = s["new_share_day7_pct"]
        print(
            f"  {s['release_version']:>14}  {s['release_date']}  "
            f"50%: {'not observed' if d50 is None else str(d50) + ' full days'}  "
            f"day 7: {'n/a' if day7 is None else str(day7) + '%'}  "
            f"window: {s['censor_reason']}"
        )
    total_output = sum(p.stat().st_size for p in output_dir.rglob("*") if p.is_file())
    print(f"\nFiles saved to {output_dir} ({total_output / 1024**2:.2f} MiB)")

if __name__ == "__main__":
    main()
