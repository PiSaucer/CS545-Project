#!/usr/bin/env python3
"""Resumable, budget-capped extraction of missing 2026 cryptography dates.

Planned coverage: 2026-04-01 through 2026-10-31, excluding the already
validated 2026-09-23 through 2026-10-28 window.

Usage (SYSTEM python, outside the Matplotlib virtual environment):
    python3 collect_cryptography_history.py             # dry-run PLAN ONLY
    python3 collect_cryptography_history.py --execute   # execute with guards

No Git commands, edits to team repositories, or merges are performed.
"""

import argparse
import csv
import json
import re
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path.home() / "cosc445_cryptography"
EXTRACTOR = ROOT / "cryptography_query_artifacts.py"
RESULTS = ROOT / "results"
# Deliberately skip the complete 36-day data already captured, 9/23–10/28.
MISSING_WINDOWS = (
    (date(2026, 4, 1), date(2026, 9, 22)),
    (date(2026, 10, 29), date(2026, 10, 31)),
)
SCAN_PATTERN = re.compile(r"Estimated scan:\s*([\d.]+)\s*GiB")


def prefix_for(start: date, end: date) -> str:
    return f"cryptography_{start}_to_{end}"


def expected_dates(start: date, end: date) -> set[str]:
    return {
        (start + timedelta(days=d)).isoformat()
        for d in range((end - start).days + 1)
    }


def validate_batch(start: date, end: date) -> tuple[int, int] | None:
    """Return (rows, download count) for an existing, valid batch; else None.

    Partial batches fail explicitly rather than silently overwriting files.
    """
    prefix = prefix_for(start, end)
    paths = (
        RESULTS / f"{prefix}_daily.csv",
        RESULTS / f"{prefix}_manifest.json",
        RESULTS / f"{prefix}_query.sql",
    )
    present = [p.exists() for p in paths]
    if not any(present):
        return None
    if not all(present):
        raise RuntimeError(f"Incomplete existing extraction {prefix}: {present}")
    with paths[1].open(encoding="utf-8") as f:
        manifest = json.load(f)
    if manifest.get("start_date_utc") != str(start) or manifest.get("end_date_utc") != str(end):
        raise RuntimeError(f"Manifest dates mismatch for {prefix}")
    if manifest.get("package") != "cryptography":
        raise RuntimeError(f"Unexpected package in {prefix}")
    # Historical provenance: verify SQL includes the artifact-only filter.
    sql = paths[2].read_text(encoding="utf-8")
    if "REGEXP_CONTAINS" not in sql or "file.filename" not in sql:
        raise RuntimeError(f"Artifact-only filter missing in {prefix} SQL")
    keys: set[tuple[str, str]] = set()
    dates: set[str] = set()
    total = 0
    rows = 0
    with paths[0].open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != ["date", "package_version", "downloads"]:
            raise RuntimeError(f"Unexpected CSV header in {prefix}")
        for r in reader:
            key = (r["date"], r["package_version"])
            count = int(r["downloads"])
            if key in keys or count < 0 or not r["package_version"]:
                raise RuntimeError(f"Duplicate/negative/empty version in {prefix}: {key}")
            keys.add(key)
            dates.add(r["date"])
            rows += 1
            total += count
    if dates != expected_dates(start, end):
        raise RuntimeError(f"Missing/unexpected dates in {prefix}: {sorted(dates)}")
    if rows != manifest.get("row_count") or total != manifest.get("observed_downloads"):
        raise RuntimeError(f"Manifest totals mismatch in {prefix}")
    return rows, total


def initial_batches():
    for window_start, window_end in MISSING_WINDOWS:
        d = window_start
        while d <= window_end:
            end = min(d + timedelta(days=1), window_end)
            yield d, end
            d = end + timedelta(days=1)


def run_extractor(start: date, end: date, *, execute: bool, limit: float) -> str:
    cmd = [
        sys.executable,
        str(EXTRACTOR),
        "--start-date", str(start),
        "--end-date", str(end),
        "--max-gib", str(limit),
    ]
    if execute:
        cmd.append("--execute")
    process = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    if process.returncode:
        raise RuntimeError(
            f"Extractor failed for {start} to {end} (code {process.returncode}):\n"
            f"{process.stdout}\n{process.stderr}"
        )
    return process.stdout


def check_source():
    if not EXTRACTOR.is_file():
        raise SystemExit(f"Missing extractor: {EXTRACTOR}")
    src = EXTRACTOR.read_text(encoding="utf-8")
    if "REGEXP_CONTAINS" not in src or "file.filename" not in src:
        raise SystemExit("Historical extractor lacks distribution-artifact filter. Stopping.")
    RESULTS.mkdir(parents=True, exist_ok=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--execute", action="store_true", help="Run queries after guarded dry runs; default is plan only")
    p.add_argument("--max-gib", type=float, default=10.0, help="Hard per-query BigQuery billing cap")
    p.add_argument("--max-new-gib", type=float, default=700.0, help="Maximum cumulative estimated scan in this run")
    args = p.parse_args()
    if args.max_gib <= 0 or args.max_new_gib <= 0:
        p.error("Both scan limits must be positive")
    check_source()
    print("EXTRACTING cryptography historical artifacts | " + ("EXECUTE" if args.execute else "PLAN ONLY"), flush=True)
    print("Range: 2026-04-01 through 2026-10-31; skipping 2026-09-23 through 2026-10-28", flush=True)
    print(f"Caps: {args.max_gib:g} GiB/query; {args.max_new_gib:g} GiB estimated new scans/run", flush=True)
    estimated_total = 0.0
    skipped_days = 0
    completed_days = 0
    counts_total = 0
    planned = 0
    queue = list(initial_batches())
    while queue:
        start, end = queue.pop(0)
        prefix = prefix_for(start, end)
        existing = validate_batch(start, end)
        ndays = (end - start).days + 1
        if existing:
            skipped_days += ndays
            print(f"SKIP verified {start} to {end}: {existing[0]:,} rows", flush=True)
            continue
        dry_text = run_extractor(start, end, execute=False, limit=args.max_gib)
        match = SCAN_PATTERN.search(dry_text)
        if match is None:
            raise RuntimeError(f"No scan estimate found for {prefix}:\n{dry_text}")
        estimate = float(match.group(1))
        if estimate > args.max_gib:
            if ndays == 1:
                raise RuntimeError(
                    f"Single day {start} exceeds {args.max_gib:g} GiB "
                    f"(estimate {estimate:.3f} GiB). No query executed."
                )
            print(f"SPLIT {start} to {end}: {estimate:.3f} GiB exceeds cap", flush=True)
            mid = start + timedelta(days=(ndays // 2) - 1)
            queue[0:0] = [(start, mid), (mid + timedelta(days=1), end)]
            continue
        if estimated_total + estimate > args.max_new_gib:
            raise RuntimeError(
                f"Stopping before {start}: cumulative estimate would exceed "
                f"{args.max_new_gib:g} GiB. Check monthly quota before resuming."
            )
        estimated_total += estimate
        planned += 1
        print(
            f"{'RUN' if args.execute else 'PLAN'} {start} to {end}: "
            f"{estimate:.3f} GiB; running estimate {estimated_total:.3f} GiB",
            flush=True,
        )
        if args.execute:
            execution_text = run_extractor(start, end, execute=True, limit=args.max_gib)
            if "Query completed:" not in execution_text:
                raise RuntimeError(f"Execution returned unexpected output for {prefix}:\n{execution_text}")
            verified = validate_batch(start, end)
            if verified is None:
                raise RuntimeError(f"Extractor returned success but files missing: {prefix}")
            completed_days += ndays
            counts_total += verified[1]
            print(f"PASS {start} to {end}: {verified[0]:,} rows, {verified[1]:,} downloads", flush=True)
    print("\nPLAN/EXECUTION FINISHED", flush=True)
    print(f"New planned batches: {planned}")
    print(f"Estimated scan for these batches: {estimated_total:.3f} GiB")
    print(f"Previously verified historical days: {skipped_days}")
    if args.execute:
        print(f"New days collected and validated: {completed_days}")
        print(f"New download events represented: {counts_total:,}")
    else:
        print("DRY-RUN PLAN ONLY: No download extraction queries were executed.")
    print("No GitHub files modified. Existing Sep 23–Oct 28 records were not queried.")


if __name__ == "__main__":
    main()
