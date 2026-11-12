#!/usr/bin/env python3
# graph2.py
# Create report ready Numpy download-share figures from all saved run CSVs.

import argparse
import csv
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

from packaging.version import InvalidVersion, Version

def arguments():
    parser = argparse.ArgumentParser(description="Create report ready Numpy download-share figures from all saved run CSVs.")
    parser.add_argument(
        "results", nargs="?", type=Path,
        default=Path(__file__).resolve().parents[1] / "results" / "numpy",
        help="Package results directory or a single completed run directory",
    )
    parser.add_argument("--output-dir", type=Path, help="Output folder (default: <results>/graphs)")
    parser.add_argument("--top", type=int, default=8, help="Minor versions shown separately (default: 8)")
    return parser.parse_args()

def read_csv(path):
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))

def find_runs(path):
    path = path.expanduser().resolve()
    if not path.is_dir():
        raise SystemExit(f"Results directory does not exist: {path}")
    candidates = [path] if (path / "run-manifest.json").is_file() else sorted(path.iterdir())
    runs = []
    for folder in candidates:
        manifest_path = folder / "run-manifest.json"
        if not manifest_path.is_file():
            continue
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        package = manifest.get("package", "numpy")
        versions_path = folder / f"{package}-version-daily.csv"
        adoption_path = folder / f"{package}-adoption-daily.csv"
        if manifest.get("status") in ("completed", "reanalysis") and versions_path.is_file() and adoption_path.is_file():
            runs.append((folder, package, manifest, versions_path, adoption_path))
            print(f"Found run: {folder.name} (status={manifest.get('status')}, package={package})")
    if not runs:
        raise SystemExit(f"No completed runs with version and adoption CSVs found in {path}")
    return runs

def minor_version(version):
    try:
        parsed = Version(version)
        epoch = f"{parsed.epoch}!" if parsed.epoch else ""
        return f"{epoch}{parsed.major}.{parsed.minor}"
    except InvalidVersion:
        return version or "Unknown version"

def merge_data(runs):
    version_values = {}
    adoption_values = {}
    packages = set()
    for folder, package, manifest, version_path, adoption_path in runs:
        packages.add(package)
        print(f"Reading version data: {version_path}")
        priority = version_path.stat().st_mtime_ns
        version_rows = read_csv(version_path)
        print(f"  {len(version_rows):,} rows; {version_rows[0]['date'] if version_rows else 'no dates'} through {version_rows[-1]['date'] if version_rows else 'no dates'}")
        for row in version_rows:
            key = (row["date"], row.get("package_version") or "Unknown version")
            value = int(row["downloads"])
            if key in version_values and version_values[key][0] != value:
                print(f"Conflicting version count for {key}; using newest run {folder.name}", file=sys.stderr)
            if key not in version_values or priority >= version_values[key][1]:
                version_values[key] = (value, priority)
        print(f"Reading adoption data: {adoption_path}")
        for row in read_csv(adoption_path):
            key = (row["release_version"], row["date"])
            priority = adoption_path.stat().st_mtime_ns
            if key in adoption_values and adoption_values[key][0] != row:
                print(f"Conflicting adoption row for {key}; using newest run {folder.name}", file=sys.stderr)
            if key not in adoption_values or priority >= adoption_values[key][1]:
                adoption_values[key] = (row, priority)
    if len(packages) != 1:
        raise SystemExit(f"Expected one package, found: {', '.join(sorted(packages))}")
    print(f"Merged to {len(version_values):,} unique date/version observations and {len(adoption_values):,} unique release/day observations.")
    baseline_starts = {}
    for folder, package, manifest, version_path, adoption_path in runs:
        release = manifest.get("release")
        start = manifest.get("start_date_utc")
        if release and start:
            baseline_starts[release] = min(start, baseline_starts.get(release, start))
    return packages.pop(), {k: v[0] for k, v in version_values.items()}, {k: v[0] for k, v in adoption_values.items()}, baseline_starts

def save_figure(fig, output_base, plt, tight=True):
    output_base.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_base.with_suffix(".png"), dpi=300,
                bbox_inches="tight" if tight else None, facecolor="white")
    try:
        fig.savefig(output_base.with_suffix(".pgf"), bbox_inches="tight", facecolor="white")
    except Exception as exc:
        raise SystemExit("Could not export PGF. Install a LaTeX engine (for example TeX Live) and retry. Original error: {exc}") from exc
    tex = (
        "% Include with \\usepackage{pgf}; this file inputs the matching PGF figure.\n"
        "\\begin{figure}[htbp]\n  \\centering\n"
        f"  \\input{{{output_base.with_suffix('.pgf').name}}}\n"
        "\\end{figure}\n"
    )
    output_base.with_suffix(".tex").write_text(tex, encoding="utf-8")
    plt.close(fig)

def plot_adoption(package, rows, version_values, baseline_starts, outdir):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    release_dates = {}
    by_release = defaultdict(list)
    counts_by_day = defaultdict(lambda: defaultdict(int))
    for (day, version), count in version_values.items():
        counts_by_day[day][version] += count
    for (release, _), row in rows.items():
        release_dates[release] = row["release_date"]
        try:
            day = int(row["days_after_release"])
            new_share = float(row["new_share_pct"])
            older_share = float(row["older_share_pct"])
        except (KeyError, TypeError, ValueError):
            continue
        by_release[release].append((day, row["date"], new_share, older_share, row["release_date"]))
    # Include observed pre-release days from the full version download table.
    # Before publication, target-version share is zero and downloads belong to
    # previously released versions.
    from datetime import date, timedelta
    for release, release_date in release_dates.items():
        release_day = date.fromisoformat(release_date)
        for day, counts in counts_by_day.items():
            offset = (date.fromisoformat(day) - release_day).days
            total = sum(counts.values())
            baseline_start = baseline_starts.get(release, release_date)
            if date.fromisoformat(day) >= date.fromisoformat(baseline_start) and offset < 0 and total:
                target_count = counts.get(release, 0)
                by_release[release].append((offset, day, 100 * target_count / total,
                                            100 * (total - target_count) / total, release_date))
    fig, ax = plt.subplots(figsize=(10, 5.8))
    colors = plt.get_cmap("tab10")
    for index, release in enumerate(sorted(by_release, key=lambda x: Version(x) if _valid_version(x) else Version("0"))):
        points = sorted(by_release[release])
        color = colors(index % 10)
        ax.plot([p[0] for p in points], [p[2] for p in points], marker="o", ms=3.5,
                lw=1.8, color=color, label=f"{release} target release")
        ax.plot([p[0] for p in points], [p[3] for p in points], marker=".", ms=3,
                lw=1.1, ls="--", alpha=.75, color=color, label=f"{release} previous releases")
    ax.axhline(50, color="0.45", ls="--", lw=1, label="50% reference")
    ax.axvline(0, color="0.45", ls=":", lw=1)
    min_day = min(point[0] for points in by_release.values() for point in points)
    ax.set(title=f"{package}: download adoption across observed releases",
           xlabel="UTC days relative to each release", ylabel="Share of observed downloads (%)",
           xlim=(min_day, None), ylim=(0, 100))
    ax.grid(alpha=.25)
    ax.legend(ncol=2, fontsize=8, frameon=True)
    fig.tight_layout()
    print(f"Saving adoption chart with observed baselines from day {min_day} through the available post-release days.")
    save_figure(fig, outdir / f"{package}-adoption-all-releases", plt)

def _valid_version(label):
    try:
        Version(label)
        return True
    except InvalidVersion:
        return False

def plot_version_shares(package, version_values, adoption_rows, top, outdir):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from datetime import date, timedelta

    daily = defaultdict(lambda: defaultdict(int))
    for (day, version), downloads in version_values.items():
        daily[day][minor_version(version)] += downloads
    total_by_minor = defaultdict(int)
    for counts in daily.values():
        for minor, count in counts.items():
            total_by_minor[minor] += count
    ranked = sorted(total_by_minor, key=lambda v: (-total_by_minor[v], v))
    selected = ranked[:top]
    observed_dates = sorted(daily)
    if not observed_dates:
        raise SystemExit("No version download observations found")
    # Anchor the timeline on the first observed download date so the chart
    # starts at day zero and never shows negative days.
    anchor = date.fromisoformat(observed_dates[0])
    last_date = date.fromisoformat(observed_dates[-1])
    dates = [(anchor + timedelta(days=offset)).isoformat()
             for offset in range((last_date - anchor).days + 1)]
    x = list(range(len(dates)))
    totals = [sum(daily[day].values()) for day in dates]
    labels = []
    labels.extend(selected)
    labels.append("Other versions")
    series_by_day = []
    previous_shares = None
    for i, day in enumerate(dates):
        if totals[i]:
            shares = [100 * daily[day].get(minor, 0) / totals[i] for minor in selected]
            shares.append(100 * sum(count for minor, count in daily[day].items()
                                    if minor not in selected) / totals[i])
            previous_shares = shares
        else:
            # Keep the last known mix across days with no observations so
            # missing dates do not collapse the stacked areas to zero.
            shares = previous_shares or [0.0] * len(labels)
        series_by_day.append(shares)
    series = [list(values) for values in zip(*series_by_day)]
    fig, ax = plt.subplots(figsize=(11, 6))
    palette = ["#2878b5", "#f28e2b", "#59a14f", "#e15759", "#b07aa1", "#76b7b2", "#edc949", "#9c755f", "#bab0ab"]
    # White outlines can leave visible seams through a band at high DPI.
    ax.stackplot(x, *series, labels=labels, colors=palette[:len(labels)], linewidth=0)
    ax.set(title=f"{package}: download share by minor version", xlabel=f"UTC days relative to first tracked release (day 0 = {anchor.isoformat()})", ylabel="Share of observed downloads (%)", ylim=(0, 100))
    tick_start = 0
    tick_end = math.ceil(max(x) / 10) * 10
    ax.set_xlim(tick_start, max(x))
    ax.margins(x=0)
    ax.set_xticks(list(range(tick_start, tick_end + 1, 10)))
    # Label each stacked band's first and last observed share at the plot edges.
    first_cumulative = last_cumulative = 0
    for label, values in zip(labels, series):
        first_value, last_value = values[0], values[-1]
        ax.text(x[0], first_cumulative + first_value / 2, f"{first_value:.1f}%",
                ha="left", va="center", fontsize=7, clip_on=True,
                bbox={"facecolor": "white", "alpha": .72, "edgecolor": "none", "pad": 1})
        ax.text(x[-1], last_cumulative + last_value / 2, f"{last_value:.1f}%",
                ha="right", va="center", fontsize=7, clip_on=True,
                bbox={"facecolor": "white", "alpha": .72, "edgecolor": "none", "pad": 1})
        first_cumulative += first_value
        last_cumulative += last_value
    ax.grid(axis="y", alpha=.25)
    fig.legend(*ax.get_legend_handles_labels(), loc="lower center", bbox_to_anchor=(.5, .015),
               ncol=5, fontsize=8, frameon=True)
    fig.subplots_adjust(left=.055, right=.995, bottom=.17, top=.94)
    print(f"Saving stacked share chart for {len(selected)} leading minor versions plus Other; labels show first/last day percentages.")
    save_figure(fig, outdir / f"{package}-minor-version-shares", plt, tight=False)

def main():
    args = arguments()
    if args.top < 1:
        raise SystemExit("--top must be positive")
    runs = find_runs(args.results)
    package, versions, adoption, baseline_starts = merge_data(runs)
    outdir = args.output_dir.expanduser().resolve() if args.output_dir else args.results.expanduser().resolve() / "graphs"
    print(f"Package: {package}; output directory: {outdir}")
    plot_adoption(package, adoption, versions, baseline_starts, outdir)
    plot_version_shares(package, versions, adoption, args.top, outdir)
    print(f"Merged {len(runs)} runs ({len(versions)} date/version observations) into {outdir}")
    print("Wrote PNG, PGF, and TEX files for each figure.")

if __name__ == "__main__":
    main()
