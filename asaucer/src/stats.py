#!/usr/bin/env python3
# stats.py
# Fetch package download statistics from the public pypistats.org API.
# No Google Cloud account or third-party Python packages required.

import argparse
import csv
import json
import re
import sys
from pathlib import Path

import pypistats

def fetch(package, endpoint, *, mirrored=False):
    """Fetch package statistics using pypistats."""
    try:
        method = getattr(pypistats, endpoint)

        if endpoint == "overall":
            data = method(package, mirrors=mirrored, format="json")
        else:
            data = method(package, format="json")

        return json.loads(data) if isinstance(data, str) else data

    except Exception as exc:
        raise RuntimeError(f"Could not fetch {endpoint}: {exc}") from exc

def write_csv(path, records):
    """Write a list of dictionaries to a CSV file."""
    if not records:
        return

    fields = list(dict.fromkeys(key for row in records for key in row))

    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(records)

def main():
    parser = argparse.ArgumentParser( description="Download PyPI statistics using pypistats")
    parser.add_argument(
        "package",
        nargs="?",
        default="numpy",
        help="PyPI package name (default: numpy)",
    )
    parser.add_argument(
        "--include-mirrors",
        action="store_true",
        help="Include mirror downloads in overall statistics",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("pypistats"),
        help="Output directory (default: pypistats)",
    )
    args = parser.parse_args()
    package = re.sub(r"[-_.]+", "-", args.package).lower()

    if not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?", package):
        parser.error("Invalid package name")

    endpoints = (
        "recent",
        "overall",
        "python_major",
        "python_minor",
        "system",
    )

    results = {}

    for endpoint in endpoints:
        print(f"Fetching {package}: {endpoint}...", file=sys.stderr)
        results[endpoint] = fetch(package, endpoint, mirrored=args.include_mirrors)

    args.output.mkdir(parents=True, exist_ok=True)
    output = args.output / f"{package}.json"

    output.write_text(
        json.dumps(
            {
                "package": package,
                "include_mirrors": args.include_mirrors,
                "results": results,
            },
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )

    for endpoint, payload in results.items():
        data = payload.get("data", [])

        if isinstance(data, list):
            write_csv(args.output / f"{package}-{endpoint}.csv", data)

        elif isinstance(data, dict):
            write_csv(args.output / f"{package}-{endpoint}.csv", [data])

    recent = results["recent"].get("data", {})
    print(f"\nPyPI downloads for {package}")

    for key, label in (
        ("last_day", "Last day"),
        ("last_week", "Last week"),
        ("last_month", "Last month"),
    ):
        count = recent.get(key)

        if isinstance(count, int):
            print(f"{label:<12}: {count:,}")
        else:
            print(f"{label:<12}: unavailable")

    print(f"\nSaved JSON and CSV files to {args.output.resolve()}")
    print("Note: PyPI Stats retains approximately 180 days of historical data.")
    print("Note: Package-version download breakdowns are not available.")

    if args.include_mirrors:
        print("Note: Mirror inclusion applies to overall statistics only.")

if __name__ == "__main__":
    try:
        main()
    except RuntimeError as exc:
        raise SystemExit(str(exc)) from exc
