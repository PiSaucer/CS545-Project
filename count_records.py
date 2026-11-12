#!/usr/bin/env python3
# count_records.py
# Recursively count records across CSV files exluding header rows.
# Author: Alan Saucer (asaucer)

import argparse
import csv
import glob
import sys
from pathlib import Path

def count_records(path: Path, skip_header: bool = True) -> int:
    """Count records in a CSV file."""
    with path.open("r", encoding="utf-8-sig", errors="ignore", newline="") as f:
        reader = csv.reader(f)
        if skip_header:
            next(reader, None)
        return sum(1 for _ in reader)

def main() -> int:
    parser = argparse.ArgumentParser(
        description="Count records across CSV files recursively.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        "directory",
        nargs="?",
        type=Path,
        default=Path("."),
        help="Directory to search for CSV files.",
    )
    parser.add_argument(
        "-p", "--pattern",
        default="*.csv",
        help="Glob pattern for matching files.",
    )
    parser.add_argument(
        "-v", "--verbose",
        action="store_true",
        help="Print record counts for individual files.",
    )
    parser.add_argument(
        "--include-header",
        action="store_true",
        help="Include CSV header rows in the count.",
    )
    parser.add_argument(
        "--no-recursive",
        action="store_true",
        help="Search only the specified directory.",
    )
    args = parser.parse_args()
    directory = args.directory.expanduser().resolve()
    if not directory.is_dir():
        parser.error(f"Not a valid directory: {directory}")

    pattern = (f"**/{args.pattern}" if not args.no_recursive else args.pattern)

    total_records = 0
    total_files = 0
    failed_files = 0

    paths = glob.iglob(pattern, root_dir=directory, recursive=not args.no_recursive)
    for relative_path in paths:
        path = directory / relative_path
        if not path.is_file():
            continue

        try:
            records = count_records(path, skip_header=not args.include_header)
            total_records += records
            total_files += 1

            if args.verbose:
                print(f"{records:>12,}  {relative_path}")

        except (OSError, UnicodeError, csv.Error) as exc:
            failed_files += 1
            print(f"Warning: Could not process {relative_path}: {exc}", file=sys.stderr)

    header_count = 45
    print("=" * header_count)
    print(f"Directory:       {directory}")
    print(f"Files processed: {total_files:,}")
    print(f"Files failed:    {failed_files:,}")
    print(f"Total records:   {total_records:,}")
    print("=" * header_count)

    return 0 if failed_files == 0 else 1

if __name__ == "__main__":
    sys.exit(main())
