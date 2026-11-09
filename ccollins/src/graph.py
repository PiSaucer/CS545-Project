#!/usr/bin/env python3
# graph.py
# Plot version adoption from saved query.py results.

import argparse
import csv
from collections import defaultdict
from datetime import date, datetime
import math

from packaging.version import InvalidVersion, Version
import json
from pathlib import Path

def arguments():
    """Parse command-line options for graphing saved adoption results.

    Args:
        None.

    Returns:
        argparse.Namespace: Results location, release limit, and output path.

    Raises:
        SystemExit: If help is requested or command-line syntax is invalid.
    """
    parser = argparse.ArgumentParser(description="Graph version adoption from existing query.py results")
    parser.add_argument(
        "results",
        nargs="?",
        type=Path,
        default=Path("results/numpy"),
        help="One completed run directory or a package's results directory (default: results/numpy)",
    )
    parser.add_argument(
        "--last",
        type=int,
        default=8,
        help="Maximum number of recent releases to plot (default: 8)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        help="All-version PNG path; also exports PDF, PGF, and LaTeX inclusion snippets for each graph",
    )
    return parser.parse_args()

def is_completed_run(folder):
    """Check for the files expected in a completed adoption run.

    Args:
        folder: Candidate run directory.

    Returns:
        bool: Whether a manifest and both adoption CSV types exist.
            Manifest status and package-specific filenames are checked by load_results.

    Raises:
        OSError: If inspecting the directory fails.
    """
    return (
        folder.is_dir()
        and (folder / "run-manifest.json").is_file()
        and any(folder.glob("*-adoption-daily.csv"))
        and any(folder.glob("*-adoption-summary.csv"))
    )

def resolve_run(path):
    """Resolve a run directory or select the most recently modified candidate.

    Args:
        path: Run directory or package directory containing run subdirectories.

    Returns:
        Path: Absolute run path, using directory name to break modification-time ties.

    Raises:
        SystemExit: If the directory is missing or no candidate run exists.
        OSError: If directory traversal or metadata access fails.
    """
    path = path.expanduser().resolve()
    if is_completed_run(path):
        return path
    if not path.is_dir():
        raise SystemExit(f"Results directory does not exist: {path}")
    candidates = [p for p in path.iterdir() if is_completed_run(p)]
    if not candidates:
        raise SystemExit(f"No completed adoption outputs found in {path}. Run query.py with --execute-full-query first.")
    return max(candidates, key=lambda p: (p.stat().st_mtime_ns, p.name))

def read_csv(path):
    """Read a UTF-8 CSV as dictionaries keyed by its header.

    Args:
        path: CSV file to read.

    Returns:
        list[dict]: Rows in file order, with unconverted string values.

    Raises:
        OSError: If the file cannot be read.
        csv.Error: If CSV parsing fails.
    """
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))

def parse_share(value):
    """Parse a saved percentage while preserving missing observations.

    Args:
        value: Numeric value or string; None, blank text, and the literal
            string None represent a missing share.

    Returns:
        float | None: Numeric share, or None for a missing observation.

    Raises:
        ValueError: If a nonmissing value is not numeric.
        TypeError: If a nonmissing value cannot be converted to float.
    """
    if value is None or str(value).strip() in ("", "None"):
        return None
    return float(value)

def load_results(run_dir):
    """Load a completed run's manifest and package-specific adoption CSVs.

    Args:
        run_dir: Directory containing saved query.py outputs.

    Returns:
        tuple: (package, daily_rows, summary_rows, manifest, version_rows). CSV values
            remain strings until plotting.

    Raises:
        SystemExit: If status is not completed/reanalysis, the package is absent,
            or either adoption CSV is missing or empty.
        OSError: If an input file cannot be read.
        ValueError: If the manifest is invalid JSON.
        csv.Error: If CSV parsing fails.
    """
    manifest = json.loads((run_dir / "run-manifest.json").read_text(encoding="utf-8"))
    if manifest.get("status") not in ("completed", "reanalysis"):
        raise SystemExit(f"Run {run_dir} is not completed (status: {manifest.get('status')})")
    package = manifest.get("package")
    if not package:
        raise SystemExit("Run manifest has no package name")
    daily_file = run_dir / f"{package}-adoption-daily.csv"
    summary_file = run_dir / f"{package}-adoption-summary.csv"
    if not daily_file.is_file() or not summary_file.is_file():
        raise SystemExit(f"Missing adoption CSV files in {run_dir}")
    daily = read_csv(daily_file)
    summaries = read_csv(summary_file)
    if not daily or not summaries:
        raise SystemExit(f"No release-adoption data to graph in {run_dir}")
    version_file = run_dir / f"{package}-version-daily.csv"
    if not version_file.is_file():
        raise SystemExit(f"Missing per-version download data: {version_file}")
    versions = read_csv(version_file)
    if not versions:
        raise SystemExit(f"No per-version download data in {version_file}")
    return package, daily, summaries, manifest, versions

def minor_version(version):
    """Group valid versions by major.minor, retaining unknown labels separately."""
    try:
        parsed = Version(version)
    except InvalidVersion:
        return version or "Unknown version"
    epoch = f"{parsed.epoch}!" if parsed.epoch else ""
    return f"{epoch}{parsed.major}.{parsed.minor}"


def add_pre_release_days(daily, summaries, version_rows, releases):
    """Add observed baseline days using the query's release-time classification."""
    release_times = {
        row["version"]: datetime.fromisoformat(row["released_at"].replace("Z", "+00:00"))
        for row in releases
    }
    by_date = defaultdict(lambda: defaultdict(int))
    for row in version_rows:
        by_date[row["date"]][row["package_version"]] += int(row["downloads"])
    expanded = list(daily)
    for item in summaries:
        version = item["release_version"]
        released = date.fromisoformat(item["release_date"])
        release_time = release_times[version]
        for day, counts in sorted(by_date.items()):
            offset = (date.fromisoformat(day) - released).days
            if offset >= 0:
                continue
            total = sum(counts.values())
            older = sum(
                count for v, count in counts.items()
                if v != version and v in release_times and release_times[v] < release_time
            )
            expanded.append({
                "release_version": version, "date": day, "days_after_release": offset,
                "new_share_pct": 100 * counts.get(version, 0) / total if total else None,
                "older_share_pct": 100 * older / total if total else None,
            })
    return expanded


def plot_adoption(path, package, daily, summaries, window_days, last=8, *, version_rows, mode="versions"):
    """Save white-background charts of individual, minor, or comparison shares.

    Each selected release gets a panel with day zero on its UTC release date.
    Shares use all downloads on that date, including unknown version values.
    Missing versions on an observed date have zero downloads; dates with no
    downloads remain gaps. Minor groups below 1% on every day are hidden,
    except the tracked group. All panels include observed baseline days.
    """
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError as exc:
        raise SystemExit("Graphing requires matplotlib: pip install matplotlib") from exc

    if mode not in ("versions", "minor", "comparison"):
        raise ValueError(f"Unknown graph mode: {mode}")
    downloads = defaultdict(lambda: defaultdict(int))
    for row in version_rows:
        version = row["package_version"] or "Unknown version"
        if mode == "minor":
            version = minor_version(version)
        downloads[row["date"]][version] += int(row["downloads"])
    totals = {date: sum(counts.values()) for date, counts in downloads.items()}
    panels = []
    for item in summaries[-last:]:
        points = sorted(
            (int(row["days_after_release"]), row["date"])
            for row in daily
            if row["release_version"] == item["release_version"]
            and int(row["days_after_release"]) <= int(window_days)
        )
        if any(totals.get(date, 0) > 0 for _, date in points):
            panels.append((item, points))
    if not panels:
        raise SystemExit("No observed days with download data to graph")

    dates = {date for _, points in panels for _, date in points}
    version_totals = defaultdict(int)
    for date in dates:
        for version, count in downloads[date].items():
            version_totals[version] += count
    versions = sorted(version_totals, key=lambda version: (-version_totals[version], version))
    if mode == "minor":
        tracked_groups = {minor_version(item["release_version"]) for item, _ in panels}
        versions = [
            version for version in versions
            if version in tracked_groups or any(
                totals.get(day, 0) > 0 and 100 * downloads[day].get(version, 0) / totals[day] >= 1
                for day in dates
            )
        ]
    if mode == "comparison":
        versions = ["New version", "Older versions"]
    legend_columns = min(8, len(versions) + 1)
    legend_height = 0.18 * math.ceil((len(versions) + 1) / legend_columns) + 0.3
    height = 5 * len(panels) + legend_height
    fig, axes = plt.subplots(len(panels), 1, figsize=(12, height), squeeze=False)
    fig.set_facecolor("white")
    colors = plt.get_cmap("tab20")
    comparison_fields = {
        "New version": "new_share_pct",
        "Older versions": "older_share_pct",
    }
    title = {"versions": "version", "minor": "minor-version", "comparison": "new versus older version"}[mode]
    for ax, (item, points) in zip(axes[:, 0], panels):
        ax.set_facecolor("white")
        comparison_rows = {
            row["date"]: row for row in daily
            if row["release_version"] == item["release_version"]
        }
        tracked_version = (
            "New version" if mode == "comparison"
            else minor_version(item["release_version"]) if mode == "minor"
            else item["release_version"]
        )
        for index, version in enumerate(versions):
            tracked = version == tracked_version
            shares = [
                100 * downloads[date].get(version, 0) / totals[date]
                if totals.get(date, 0) > 0 else float("nan")
                for _, date in points
            ]
            if mode == "comparison":
                shares = [
                    parse_share(comparison_rows[date][comparison_fields[version]])
                    for _, date in points
                ]
            ax.plot(
                [day for day, _ in points], shares,
                color=("tab:blue" if tracked else "tab:orange") if mode == "comparison" else colors(index % 20),
                linestyle=("-", "--", "-.", ":")[(index // 20) % 4],
                marker="o",
                markersize=7 if mode == "comparison" else (5 if tracked else 3),
                linewidth=3 if tracked or mode == "comparison" else 1.2,
                zorder=4 if tracked else 2,
                label=version,
            )
        ax.axhline(50, linestyle="--", linewidth=1, color="gray", label="50% threshold")
        ax.set(
            xlabel=f"UTC days relative to release (day 0 = {item['release_date']})",
            ylabel="Share of all observed downloads (%)",
            title=f"{package}: {title} download shares around {item['release_version']} ({item['release_date']})",
            xlim=(min(0, min(day for day, _ in points)), max(2, int(window_days))),
            ylim=(0, 100),
        )
        ax.axvline(0, color="gray", linestyle=":", linewidth=1)
        if mode == "minor":
            ax.text(0.01, 0.97, "Groups below 1% throughout hidden; tracked group retained",
                    transform=ax.transAxes, va="top", fontsize=8, color="dimgray")
        ax.grid(alpha=0.25)
    handles, labels = axes[0, 0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="lower center", ncol=legend_columns, fontsize=8, frameon=False)
    fig.tight_layout(rect=(0, legend_height / height, 1, 1))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160, transparent=False, facecolor="white")
    # PDF embeds vector artwork; PGF lets LaTeX typeset the chart itself.
    fig.savefig(path.with_suffix(".pdf"), transparent=False, facecolor="white")
    with matplotlib.rc_context({"pgf.texsystem": "pdflatex", "pgf.rcfonts": False}):
        fig.savefig(path.with_suffix(".pgf"), transparent=False, facecolor="white")
    latex = (
        "% Requires \\usepackage{graphicx}; place beside the exported PDF.\n"
        "% For PGF instead, load \\usepackage{pgf} and input the .pgf file.\n"
        "\\begin{figure}[htbp]\n"
        "  \\centering\n"
        f"  \\includegraphics[width=\\linewidth]{{\\detokenize{{{path.with_suffix('.pdf').name}}}}}\n"
        "\\end{figure}\n"
    )
    path.with_suffix(".tex").write_text(latex, encoding="utf-8")
    plt.close(fig)
    return path

def main():
    """Resolve saved results and generate the requested adoption graph.

    Args:
        None.

    Returns:
        None.

    Raises:
        SystemExit: For CLI help, invalid arguments, unusable results, or
            missing matplotlib.
        OSError: If input/output files cannot be accessed.
        ValueError: If JSON or numeric plotting data is invalid.
        KeyError: If required plotting fields are missing.
        csv.Error: If CSV parsing fails.
    """
    args = arguments()
    if args.last < 1:
        raise SystemExit("--last must be a positive integer")
    run_dir = resolve_run(args.results)
    package, daily, summaries, manifest, version_rows = load_results(run_dir)
    output = (
        args.output.expanduser().resolve()
        if args.output
        else run_dir / f"{package}-adoption.png"
    )
    releases = json.loads((run_dir / f"{package}-releases.json").read_text(encoding="utf-8"))["releases"]
    expanded_daily = add_pre_release_days(daily, summaries, version_rows, releases)
    for mode, suffix in (("versions", ""), ("comparison", "-comparison"), ("minor", "-minor")):
        destination = output.with_name(f"{output.stem}{suffix}{output.suffix}")
        plot_adoption(
            destination, package, expanded_daily, summaries,
            manifest.get("window_days", 30), args.last,
            version_rows=version_rows, mode=mode,
        )
        print(f"Graph saved to {destination} (plus .pdf, .pgf, and .tex)")

if __name__ == "__main__":
    main()
