#!/usr/bin/env python3
# graph.py
# Plot version adoption from saved query.py results.

import argparse
import csv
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
        help="PNG output path (default: <run directory>/<package>-adoption.png)",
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
        tuple: (package, daily_rows, summary_rows, manifest). CSV values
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
    return package, daily, summaries, manifest

def plot_adoption(path, package, daily, summaries, window_days, last=8):
    """Save a headless plot of observed new-version download shares.

    Args:
        path: Output image path; missing parent directories are created.
        package: Package name displayed in the title.
        daily: Daily rows with release_version, days_after_release,
            new_share_pct, and older_share_pct.
        summaries: Release summaries in chronological order, with release_version
            and release_date.
        window_days: Maximum number of full post-release days shown on the x-axis.
        last: Positive maximum number of recent summary rows to select.

    Returns:
        Path: Output image path after saving the figure.

    Raises:
        SystemExit: If matplotlib is unavailable or no selected release has
            a full post-release day with a new-version share.
        KeyError: If required row fields are missing.
        ValueError: If numeric fields or plot settings are invalid.
        OSError: If the destination cannot be created or written.
    """
    try:
        import matplotlib

        # Render on machines without a display, including remote query hosts.
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError as exc:
        raise SystemExit(
            "Graphing requires matplotlib: pip install matplotlib"
        ) from exc

    fig, ax = plt.subplots(figsize=(10, 6))
    shown = 0
    for item in summaries[-last:]:
        version = item["release_version"]
        points = sorted(
            (
                (
                    int(r["days_after_release"]),
                    parse_share(r["new_share_pct"]),
                    parse_share(r["older_share_pct"]),
                )
                for r in daily
                if r["release_version"] == version
            ),
            key=lambda row: row[0],
        )
        # Day zero is partial; missing shares are not zero-download shares.
        points = [point for point in points if point[0] >= 1 and point[1] is not None]
        if not points:
            continue
        (line,) = ax.plot(
            [p[0] for p in points],
            [p[1] for p in points],
            marker=".",
            label=f"{version} ({item['release_date']})",
        )
        # A single selected release also shows the older-version comparison.
        if len(summaries[-last:]) == 1:
            old_points = [p for p in points if p[2] is not None]
            if old_points:
                ax.plot(
                    [p[0] for p in old_points],
                    [p[2] for p in old_points],
                    linestyle="--",
                    color=line.get_color(),
                    label="Older versions",
                )
        shown += 1
    if not shown:
        plt.close(fig)
        raise SystemExit("No full post-release days with download data to graph")
    ax.axhline(50, linestyle="--", linewidth=1, color="gray", label="50% threshold")
    ax.set(
        xlabel="Full UTC days after release",
        ylabel="Version share of all observed package downloads (%)",
        title=f"{package}: observed new-version download share",
        xlim=(1, max(2, int(window_days))),
        ylim=(0, 100),
    )
    ax.grid(alpha=0.25)
    ax.legend(fontsize=8)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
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
    package, daily, summaries, manifest = load_results(run_dir)
    output = (
        args.output.expanduser().resolve()
        if args.output
        else run_dir / f"{package}-adoption.png"
    )
    plot_adoption(output, package, daily, summaries, manifest.get("window_days", 30), args.last)
    print(f"Graph saved to {output}")

if __name__ == "__main__":
    main()
