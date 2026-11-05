
"""
COSC 445/545 - PyPI Adoption Research
Package: cryptography
Author: Greyson Wright

Analyze observed PyPI version downloads following
the release of cryptography 50.0.2.

Input: Aggregated BigQuery CSV
Output: Adoption summary CSV and two PNG charts
"""

import csv
from collections import defaultdict
from datetime import date
from pathlib import Path

import matplotlib
matplotlib.use("Agg")

import matplotlib.pyplot as plt


# -----------------------------------------------
# Configuration
# -----------------------------------------------

BASE = Path(__file__).resolve().parent
RESULTS = BASE / "results"

INPUT = RESULTS / (
    "cryptography_2026-09-29_to_2026-10-07_daily.csv"
)

NEW_VERSION = "50.0.2"
PREVIOUS_VERSION = "50.0.1"
RELEASE_DATE = date(2026, 9, 30)


# -----------------------------------------------
# Load and validate data
# -----------------------------------------------

daily = defaultdict(dict)

with INPUT.open(newline="", encoding="utf-8") as file:
    reader = csv.DictReader(file)

    for row in reader:
        day = row["date"]
        version = row["package_version"]
        count = int(row["downloads"])

        if count < 0:
            raise ValueError("Negative download count found")

        if version in daily[day]:
            raise ValueError(
                f"Duplicate date/version: {day}, {version}"
            )

        daily[day][version] = count


# -----------------------------------------------
# Calculate adoption metrics
# -----------------------------------------------

summary = []

for day in sorted(daily):
    versions = daily[day]

    total = sum(versions.values())
    new = versions.get(NEW_VERSION, 0)
    previous = versions.get(PREVIOUS_VERSION, 0)
    other = total - new - previous

    if total == 0:
        continue

    current_date = date.fromisoformat(day)
    days_after = (current_date - RELEASE_DATE).days

    summary.append({
        "date": day,
        "days_after_release": days_after,
        "total_downloads": total,
        "new_downloads": new,
        "previous_downloads": previous,
        "other_downloads": other,
        "new_share_pct": round(100 * new / total, 3),
        "previous_share_pct": round(
            100 * previous / total, 3
        ),
        "other_share_pct": round(
            100 * other / total, 3
        ),
    })


# -----------------------------------------------
# Save summary CSV
# -----------------------------------------------

RESULTS.mkdir(exist_ok=True)

summary_path = RESULTS / "cryptography_adoption_summary.csv"

with summary_path.open("w", newline="", encoding="utf-8") as file:
    writer = csv.DictWriter(
        file, fieldnames=list(summary[0].keys())
    )
    writer.writeheader()
    writer.writerows(summary)


# -----------------------------------------------
# Graph 1: Version adoption percentages
# -----------------------------------------------

dates = [r["date"][5:] for r in summary]
new_shares = [r["new_share_pct"] for r in summary]
previous_shares = [
    r["previous_share_pct"] for r in summary
]
other_shares = [r["other_share_pct"] for r in summary]

fig, ax = plt.subplots(figsize=(10, 5.5))

ax.plot(
    dates, new_shares,
    marker="o", linewidth=2.5,
    label=f"New version ({NEW_VERSION})"
)

ax.plot(
    dates, previous_shares,
    marker="s", linewidth=2,
    label=f"Previous version ({PREVIOUS_VERSION})"
)

ax.plot(
    dates, other_shares,
    marker="^", linewidth=2,
    label="All other versions"
)

ax.axhline(
    y=50, linestyle="--", alpha=0.6,
    label="50% adoption threshold"
)

ax.axvline(
    x="09-30", linestyle=":", alpha=0.7,
    label="Release date"
)

ax.set(
    title="Cryptography Version Adoption After Release 50.0.2",
    xlabel="Date (UTC), 2026",
    ylabel="Share of Observed Downloads (%)",
    ylim=(0, 100)
)

ax.legend()
ax.grid(alpha=0.25)
fig.tight_layout()

fig.savefig(
    RESULTS / "cryptography_adoption_share.png",
    dpi=200
)
plt.close(fig)


# -----------------------------------------------
# Graph 2: Download counts by version group
# -----------------------------------------------

new_counts = [r["new_downloads"] / 1e6 for r in summary]
prev_counts = [
    r["previous_downloads"] / 1e6 for r in summary
]
other_counts = [
    r["other_downloads"] / 1e6 for r in summary
]

fig, ax = plt.subplots(figsize=(10, 5.5))

ax.bar(
    dates, new_counts,
    label=f"New version ({NEW_VERSION})"
)

ax.bar(
    dates, prev_counts,
    bottom=new_counts,
    label=f"Previous version ({PREVIOUS_VERSION})"
)

bottom = [
    n + p for n, p in zip(new_counts, prev_counts)
]

ax.bar(
    dates, other_counts,
    bottom=bottom,
    label="All other versions"
)

ax.set(
    title="Daily Cryptography Downloads by Version Group",
    xlabel="Date (UTC), 2026",
    ylabel="Observed Downloads (Millions)"
)

ax.legend()
fig.tight_layout()

fig.savefig(
    RESULTS / "cryptography_download_counts.png",
    dpi=200
)
plt.close(fig)


# -----------------------------------------------
# Report statistics
# -----------------------------------------------

print("\nCRYPTOGRAPHY ADOPTION ANALYSIS")
print("=" * 48)

for row in summary:
    print(
        f"{row['date']}: "
        f"{row['new_share_pct']:.2f}% new, "
        f"{row['previous_share_pct']:.2f}% previous, "
        f"{row['other_share_pct']:.2f}% other"
    )

# Release day is partial; use complete days only.
full_days = [
    r for r in summary
    if r["days_after_release"] >= 1
]

threshold = next(
    (
        r["days_after_release"]
        for r in full_days
        if r["new_share_pct"] >= 50
    ),
    None
)

if threshold is None:
    print("\n50% adoption: Not observed in available full days")
else:
    print(f"\n50% adoption reached: Day {threshold}")

print(f"\nTotal observed downloads: "
      f"{sum(r['total_downloads'] for r in summary):,}")

print("\nFiles generated:")
print(" - cryptography_adoption_summary.csv")
print(" - cryptography_adoption_share.png")
print(" - cryptography_download_counts.png")
