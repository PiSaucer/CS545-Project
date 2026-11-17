#!/usr/bin/env python3
"""Prepare the Cryptography subsection of the COSC 545 PyPI adoption report.

Reads only existing daily CSV and PyPI release-date JSON. No BigQuery queries, no
GitHub changes. Produces two figures, a threshold table, LaTeX text, and a ZIP.
"""
from __future__ import annotations

import csv
import json
import os
import shutil
import zipfile
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter
from packaging.version import Version, InvalidVersion

ROOT = Path.cwd()
RESULTS = ROOT / "results"
DATA = RESULTS / "cryptography_2026-04-01_to_2026-10-31_daily.csv"
RELEASES = RESULTS / "cryptography_release_dates_2026.json"
OUT = RESULTS / "cryptography_report_ready"
FIG = OUT / "figures"
FIRST, LAST = date(2026, 4, 1), date(2026, 10, 31)
DAYS = [FIRST + timedelta(days=n) for n in range((LAST - FIRST).days + 1)]
VERSIONS = ["46.0.7", "47.0.0", "48.0.0", "48.0.1", "49.0.0", "50.0.0", "50.0.1", "50.0.2"]


def pct(n, denominator):
    return 100.0 * n / denominator if denominator else float("nan")


def fail(message):
    raise SystemExit(f"VALIDATION FAILED: {message}")


def load_data():
    if not DATA.is_file():
        fail(f"Missing master CSV: {DATA}")
    if not RELEASES.is_file():
        fail(f"Missing release metadata: {RELEASES}")

    totals = defaultdict(int)
    by_version = defaultdict(int)
    rows = 0
    seen = set()
    names = set()
    parsed = {}

    with DATA.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        needed = {"date", "package_version", "downloads"}
        if not needed.issubset(set(reader.fieldnames or [])):
            fail(f"Missing CSV columns. Need {sorted(needed)}")
        for r in reader:
            d = date.fromisoformat(r["date"])
            v = r["package_version"]
            n = int(r["downloads"])
            if d < FIRST or d > LAST or n < 0 or not v:
                fail(f"Invalid daily row: {r}")
            key = (d, v)
            if key in seen:
                fail(f"Duplicate date/version: {key}")
            seen.add(key)
            try:
                parsed[v] = Version(v)
            except InvalidVersion:
                fail(f"Cannot compare version identifier: {v}")
            totals[d] += n
            by_version[key] = n
            names.add(v)
            rows += 1

    if set(totals) != set(DAYS) or not all(totals[d] > 0 for d in DAYS):
        fail("Missing/empty dates in master CSV")
    total_events = sum(totals.values())
    if os.getenv("CRYPTOGRAPHY_TEST_MODE") != "1":
        if (rows, total_events, len(names)) != (33604, 6510992991, 161):
            fail(f"Unexpected validated dataset totals: {rows} rows, "
                 f"{total_events} events, {len(names)} versions")

    release_metadata = json.loads(RELEASES.read_text(encoding="utf-8"))["releases"]
    release_metadata.sort(key=lambda r: r["first_artifact_upload_utc"])
    if [r["version"] for r in release_metadata] != VERSIONS:
        fail("Eight expected release versions/dates do not match PyPI metadata")
    dates = [date.fromisoformat(r["first_artifact_upload_utc"][:10]) for r in release_metadata]
    if not all(FIRST <= d <= LAST for d in dates):
        fail("Release date outside study window")

    return totals, by_version, parsed, release_metadata, rows, total_events


def calculate_adoption(totals, by_version, releases):
    entries = []
    for i, r in enumerate(releases):
        v = r["version"]
        released = date.fromisoformat(r["first_artifact_upload_utc"][:10])
        successor = (date.fromisoformat(releases[i+1]["first_artifact_upload_utc"][:10])
                     if i+1 < len(releases) else LAST + timedelta(days=1))
        newest_days = (min(successor, LAST + timedelta(days=1)) - released).days
        def share(day):
            return pct(by_version.get((day, v), 0), totals[day]) if day in totals else None
        thresholds = {}
        # Full UTC days only; release day (age 0) is partial.
        for threshold in (25, 50, 75):
            thresholds[threshold] = next((age for age in range(1, newest_days)
                                          if share(released + timedelta(days=age)) >= threshold), None)
        entries.append({
            "version": v,
            "release_date_utc": released.isoformat(),
            "next_release_date_utc": successor.isoformat() if i+1 < len(releases) else "",
            "days_as_newest_including_release_day": newest_days,
            "day_1_pct": share(released + timedelta(days=1)),
            "day_7_pct": share(released + timedelta(days=7)),
            "days_to_25pct_while_newest": thresholds[25],
            "days_to_50pct_while_newest": thresholds[50],
            "days_to_75pct_while_newest": thresholds[75],
        })
    return entries


def figure_setup():
    plt.rcParams.update({
        "font.family": "DejaVu Sans", "font.size": 10,
        "axes.titlesize": 14, "axes.labelsize": 10.5,
        "figure.facecolor": "white", "axes.facecolor": "white",
        "savefig.facecolor": "white", "pdf.fonttype": 42,
    })
    FIG.mkdir(parents=True, exist_ok=True)


def save_fig(fig, name):
    for ext in ("png", "pdf"):
        target = FIG / f"{name}.{ext}"
        fig.savefig(target, dpi=300, bbox_inches="tight")
        print("FIGURE:", target)
    plt.close(fig)


def plot_stacked(totals, by_version, parsed):
    names = ["Other versions", "43.0", "44.0", "45.0", "46.0", "47.0", "48.0", "49.0", "50.0"]
    colors = {
        "Other versions": "#A9A29E", "43.0": "#7C899A", "44.0": "#D28BB4",
        "45.0": "#AC886D", "46.0": "#E2A444", "47.0": "#43A9A5",
        "48.0": "#9578BE", "49.0": "#D76275", "50.0": "#418EBE",
    }
    grouped = defaultdict(int)
    for (d, v), n in by_version.items():
        major = parsed[v].release[0] if parsed[v].release else -1
        group = f"{major}.0" if 43 <= major <= 50 else "Other versions"
        grouped[(d, group)] += n
    shares = [[pct(grouped[(d, name)], totals[d]) for d in DAYS] for name in names]
    if any(abs(sum(shares[k][i] for k in range(len(shares))) - 100) > 0.00001
           for i in range(len(DAYS))):
        fail("Stacked shares do not total 100%")

    fig, ax = plt.subplots(figsize=(14, 6.8))
    artists = ax.stackplot(range(214), *shares, colors=[colors[name] for name in names],
                            edgecolor="white", linewidth=0.45, alpha=0.97)
    ax.set(title="cryptography: download share by release series",
           xlabel="UTC days relative to 2026-04-01 (day 0)",
           ylabel="Share of observed downloads (%)", xlim=(0, 213), ylim=(0, 100))
    ax.set_xticks(list(range(0, 201, 20)) + [213])
    ax.set_yticks(range(0, 101, 20))
    ax.yaxis.set_major_formatter(PercentFormatter(100))
    ax.grid(axis="y", color="#D3D6DA", alpha=0.48, linewidth=0.7)

    # Endpoint labels, analogous to the NumPy report; omit very thin slices.
    for idx, x, align in ((0, 1.3, "left"), (213, 211.7, "right")):
        low = 0.0
        for name, series in zip(names, shares):
            width = series[idx]
            if width >= 3.6:
                ax.text(x, low + width / 2, f"{width:.1f}%", ha=align, va="center", fontsize=7.8,
                        color="#111827", bbox={"facecolor": "white", "alpha": 0.78,
                                                 "edgecolor": "none", "pad": 0.65})
            low += width

    order = ["46.0", "47.0", "48.0", "49.0", "50.0", "43.0", "44.0", "45.0", "Other versions"]
    ax.legend([artists[names.index(name)] for name in order], order,
              loc="upper center", bbox_to_anchor=(0.5, -0.14), ncol=5,
              fontsize=9, frameon=True)
    fig.subplots_adjust(bottom=0.23, top=0.92)
    save_fig(fig, "cryptography_download_share_by_release_series")
    return {name: (shares[i][0], shares[i][-1]) for i, name in enumerate(names)}


def plot_adoption(totals, by_version, parsed, releases):
    palette = {
        "46.0.7": "#1F77B4", "47.0.0": "#FF7F0E", "48.0.0": "#2CA02C",
        "48.0.1": "#D62728", "49.0.0": "#9467BD", "50.0.0": "#8C564B",
        "50.0.1": "#E377C2", "50.0.2": "#7F7F7F"
    }
    axes_groups = [
        ("Earlier releases: 46.x--49.x", set(VERSIONS[:5])),
        ("Recent releases: 50.x", set(VERSIONS[5:]))
    ]
    fig, axs = plt.subplots(2, 1, figsize=(13.4, 8.8), sharex=True, sharey=True)
    ages = list(range(-7, 31))

    for ax, (heading, wanted) in zip(axs, axes_groups):
        for r in releases:
            version = r["version"]
            if version not in wanted:
                continue
            published = date.fromisoformat(r["first_artifact_upload_utc"][:10])
            older = [v for v, pv in parsed.items() if pv < Version(version)]
            target, previous = [], []
            for age in ages:
                day = published + timedelta(days=age)
                if day not in totals:
                    target.append(float("nan")); previous.append(float("nan")); continue
                target.append(pct(by_version.get((day, version), 0), totals[day]))
                previous.append(pct(sum(by_version.get((day, ov), 0) for ov in older), totals[day]))
            color = palette[version]
            ax.plot(ages, previous, color=color, linestyle=(0, (5, 3)), linewidth=1.25,
                    alpha=0.38, zorder=2)
            ax.plot(ages, target, color=color, linewidth=2.3, marker="o",
                    markersize=2.7, markevery=3, label=version, zorder=3)

        ax.axhline(50, color="#555555", linestyle="--", linewidth=1.2, zorder=1)
        ax.axvline(0, color="#777777", linestyle=":", linewidth=1.0, zorder=1)
        ax.set_title(heading.replace("--", "–"), loc="left", fontsize=11.8, weight="bold")
        ax.set_ylabel("Share of observed downloads (%)")
        ax.set_yticks(range(0, 101, 20))
        ax.yaxis.set_major_formatter(PercentFormatter(100))
        ax.set_ylim(0, 100)
        ax.grid(color="#D0D5DD", alpha=0.35)
        ax.legend(loc="center left", bbox_to_anchor=(1.015, 0.5),
                  frameon=False, title="Target release", fontsize=9)
    axs[-1].set_xlim(-7, 30)
    axs[-1].set_xticks([-7, -5, 0, 5, 10, 15, 20, 25, 30])
    axs[-1].set_xlabel("UTC days relative to each release")
    fig.suptitle("cryptography: download adoption across observed releases",
                 fontsize=15, weight="bold", y=0.992)
    fig.text(0.5, 0.945,
             "Solid = target release  |  Faint dashed = earlier versions  |  Horizontal dashed = 50% reference",
             ha="center", fontsize=9.4, color="#475467")
    fig.text(0.5, 0.025,
             "Day 0 is a partial UTC day. Downloads are events, not unique users or installations.",
             ha="center", fontsize=9, color="#475467")
    fig.subplots_adjust(left=0.085, right=0.805, top=0.89, bottom=0.11, hspace=0.30)
    save_fig(fig, "cryptography_release_aligned_adoption")


def tex_number_threshold(value):
    return "--" if value is None else str(value)


def latex_section(summary, endpoints, count, events):
    byv = {entry["version"]: entry for entry in summary}
    def table_cell(value):
        return f"{value:.2f}\\%" if value is not None else "--"
    lines = []
    for v in VERSIONS:
        r = byv[v]
        lines.append(
            f"{v} & {table_cell(r['day_1_pct'])} & {table_cell(r['day_7_pct'])} & "
            f"{tex_number_threshold(r['days_to_50pct_while_newest'])} & "
            f"{r['days_as_newest_including_release_day']} \\\\"
        )
    body = "\n".join(lines)
    newest_50 = endpoints["50.0"][1]
    older_end = 100 - newest_50

    tex = r"""% Insert immediately after the existing NumPy subsection in Section 6.
% Requires graphicx (already used for NumPy figures) and PDF files in figures/.
\subsection{Cryptography Adoption}
\label{sec:cryptography-adoption}

We analyzed eight stable \texttt{cryptography} releases, from version 46.0.7 on
April 8 through version 50.0.2 on September 30, using observed PyPI downloads
from April 1 through October 31, 2026. The validated dataset covers
214 consecutive UTC days and contains \textbf{EVENTS_PLACEHOLDER} recorded
download events aggregated into \textbf{ROWS_PLACEHOLDER} date--version records.
The dataset includes 161 version identifiers, although only eight stable releases
were newly published during the observation window. Each release's upload date
was established from PyPI distribution metadata.

Figure~\ref{fig:cryptography-adoption} compares these releases using aligned
calendar days around their release dates. Solid lines indicate the percentage
of the package's daily download events attributed to the target version;
dashed lines show the combined share attributed to lower-numbered, earlier
versions. The percentages are calculated relative to all observed
\texttt{cryptography} download events, including any other versions. The
release date (day~0) may be a partial UTC day, so the threshold measurements
below begin with the first complete day (day~1).

\begin{figure}[htbp]
    \centering
    \includegraphics[width=\linewidth]{figures/cryptography_release_aligned_adoption.pdf}
    \caption{Daily download adoption of eight \texttt{cryptography} releases.
    Solid lines show the target version and dashed lines show earlier versions;
    the 50\% line is a reference threshold.}
    \label{fig:cryptography-adoption}
\end{figure}

The earlier releases generally gained majority download share quickly. Versions
46.0.7, 47.0.0, 48.0.0, 48.0.1, and 49.0.0 each exceeded 50\% on their first
complete UTC day after release. In contrast, versions 50.0.0, 50.0.1, and
50.0.2 first reached the 50\% threshold on days 8, 12, and 24, respectively.
This is a descriptive difference across the observed release windows, not
evidence that a particular release caused slower uptake. Versions that briefly
crossed 50\% did not necessarily maintain a majority afterward.

\begin{table}[htbp]
    \centering
    \small
    \begin{tabular}{lrrrr}
        \hline
        Version & Day 1 & Day 7 & Days to 50\% & Newest days \\
        \hline
TABLE_BODY_PLACEHOLDER
        \hline
    \end{tabular}
    \vspace{0.25em}

    \begin{minipage}{0.96\linewidth}
    \footnotesize
    \emph{Note:} A dash would indicate that the majority threshold was not
    reached while the version remained newest. Threshold timing starts on the
    first complete UTC day (day 1); ``Newest days'' includes release day.
    Day 7 for version 48.0.1 falls after its successor was published.
    \end{minipage}
    \caption{\texttt{cryptography} release adoption measurements. Percentages
    represent shares of observed daily download events.}
    \label{tab:cryptography-adoption}
\end{table}

Release frequency also shaped the observed curves. Version 47.0.0 remained
the newest stable release for only ten calendar days, and version 48.0.1 was
superseded by 49.0.0 after just three days. The latter's share was 51.04\% on
day 1 but 3.66\% on day 7, when it was no longer the newest release. We
therefore treat the post-supersession drop as a separate phenomenon rather than
as evidence of unsuccessful initial adoption. None of the eight releases
reached 75\% of observed daily downloads while it remained newest.

Figure~\ref{fig:cryptography-series} groups versions into release series
(43.x through 50.x, with the remaining versions grouped under ``Other
versions'') and shows the percentage of downloads for each series throughout the
214-day observation period. The 50.x series emerged near the end of July and
accounted for approximately SHARE50_PLACEHOLDER\% of recorded downloads on
October 31. Nevertheless, approximately OLDER_PLACEHOLDER\% of download events
on that day were associated with earlier series. This illustrates that
successive release families can gain share while older versions continue to
receive substantial download activity.

\begin{figure}[htbp]
    \centering
    \includegraphics[width=\linewidth]{figures/cryptography_download_share_by_release_series.pdf}
    \caption{Distribution of \texttt{cryptography} downloads by release
    series from April 1 through October 31, 2026.}
    \label{fig:cryptography-series}
\end{figure}

These results describe observed package-file downloads, not unique developers,
installations, or confirmed upgrades. Automated systems, caches, pinned
dependencies, and compatibility constraints can affect download patterns, but
these records alone cannot establish their causes. Comparisons over the entire
period also require caution because PyPI's logging behavior changed during the
study: historical queries filtered for distribution-file artifacts, while the
previously collected September 23--October 28 observations came from the
newer logging regime. The methods are intended to make observations comparable,
but the logging transition remains a limitation when interpreting changes
between earlier releases and the 50.x series.
"""
    tex = (tex.replace("EVENTS_PLACEHOLDER", f"{events:,}")
              .replace("ROWS_PLACEHOLDER", f"{count:,}")
              .replace("TABLE_BODY_PLACEHOLDER", body)
              .replace("SHARE50_PLACEHOLDER", f"{newest_50:.1f}")
              .replace("OLDER_PLACEHOLDER", f"{older_end:.1f}"))
    (OUT / "cryptography_section.tex").write_text(tex, encoding="utf-8")

    contrib = ("Greyson Wright (Cryptography): Collected and validated 214 days of "
               "cryptography download activity from PyPI's BigQuery dataset. "
               "Implemented date-batched collection with dry-run and scan limits; "
               "validated daily date/version aggregates against extraction manifests; "
               "obtained official release metadata; computed eight-release adoption "
               "metrics; and generated release-aligned and stacked-share figures. "
               "Documented logging-method differences, release supersession, and "
               "the limitations of using download events as an adoption proxy.")
    (OUT / "team_contribution.txt").write_text(contrib + "\n", encoding="utf-8")


def main():
    totals, byv, parsed, rel, row_count, event_count = load_data()
    summary = calculate_adoption(totals, byv, rel)
    # Guard against publishing static interpretations if the underlying
    # download-share measurements differ from the validated prior analysis.
    if os.getenv("CRYPTOGRAPHY_TEST_MODE") != "1":
        expected_day1 = [55.62, 59.88, 50.56, 51.04, 52.36, 45.20, 47.97, 43.85]
        expected_majority = [1, 1, 1, 1, 1, 8, 12, 24]
        for r, expected_pct, expected_day in zip(summary, expected_day1, expected_majority):
            if (abs(r["day_1_pct"] - expected_pct) > 0.015
                or r["days_to_50pct_while_newest"] != expected_day
                or r["days_to_75pct_while_newest"] is not None):
                fail(f"Adoption metrics disagree with the researched results: {r}")
        if abs(summary[3]["day_7_pct"] - 3.66) > 0.015:
            fail("The 48.0.1 post-supersession day-7 share changed")
    OUT.mkdir(parents=True, exist_ok=True)
    figure_setup()
    endshares = plot_stacked(totals, byv, parsed)
    plot_adoption(totals, byv, parsed, rel)

    keys = ["version", "release_date_utc", "next_release_date_utc",
            "days_as_newest_including_release_day", "day_1_pct", "day_7_pct",
            "days_to_25pct_while_newest", "days_to_50pct_while_newest",
            "days_to_75pct_while_newest"]
    with (OUT / "cryptography_release_metrics.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader(); w.writerows(summary)
    (OUT / "cryptography_release_metrics.json").write_text(
        json.dumps({"source": str(DATA.relative_to(ROOT)), "release_metadata": str(RELEASES.relative_to(ROOT)),
                    "count_of_days": len(DAYS), "download_events": event_count,
                    "date_version_records": row_count, "release_metrics": summary,
                    "series_start_end_pct": endshares}, indent=2), encoding="utf-8")
    latex_section(summary, endshares, row_count, event_count)

    # Preserve the final, Overleaf-reviewed subsection.
    reviewed_tex = ROOT / "cryptography_section.tex"
    if reviewed_tex.is_file():
        reviewed = reviewed_tex.read_text(encoding="utf-8")
        if (
            "subsection{Cryptography Adoption}" not in reviewed
            or "Days to 25" not in reviewed
            or "Days to 50" not in reviewed
        ):
            fail("Reviewed LaTeX section failed validation")
        (OUT / "cryptography_section.tex").write_text(
            reviewed, encoding="utf-8"
        )

    readme = """# Cryptography report handoff (COSC 545)

Contents:
- `cryptography_section.tex`: drop-in section following NumPy in Section 6.
- `figures/*.pdf`: vector images for Overleaf; `*.png` also supplied for review.
- `cryptography_release_metrics.csv` and `.json`: reproducible summary metrics.
- `team_contribution.txt`: suggested text for Section 9.
- `finalize_cryptography_report.py`: source to reproduce all outputs from the CSV and PyPI metadata.

To integrate into Overleaf:
1. Upload the two PDFs from `figures/` into the report's `figures/` directory.
2. Add `\\input{cryptography_section}` directly after the NumPy subsection and upload `cryptography_section.tex`.
3. Copy the team contribution into Greyson Wright's TODO entry.
4. Verify LaTeX compilation and figure placement with the team's master document.

Methods:
- UTC dates, April 1--October 31, 2026 (214 days).
- Daily version share = download events for that version / all package events on the UTC date.
- Earlier-version share includes only package versions with smaller PEP 440 precedence than target.
  It is *not* calculated as 100% minus target when a successor exists.
- Day 0 is a partial release day. Threshold days start on day 1 and stop before the successor's release date.
- Day 7 can occur after a successor release (notably 48.0.1); such observations remain valid but are not
  directly comparable with the same period in which a version was newest.
- Series stack groups versions by the first integer of the version number, labeled as e.g. `50.0`.
- Earlier historical extraction used file-extension filtering for distribution artifacts; the original
  36-day dataset was collected after the logging regime change. Comparability warrants discussion.
- Download events do not measure individual users or successful installations.

No BigQuery query or GitHub action occurs when running this script.
"""
    (OUT / "README.md").write_text(readme, encoding="utf-8")
    shutil.copy2(Path(__file__), OUT / "finalize_cryptography_report.py")
    archive = RESULTS / "cryptography_report_ready.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(OUT.rglob("*")):
            if p.is_file():
                z.write(p, p.relative_to(OUT))

    print("\nVALIDATED CRYPTOGRAPHY HANDOFF COMPLETE")
    print(f"Dates: {len(DAYS)} | Records: {row_count:,} | Download events: {event_count:,}")
    print("Release     Day1    Day7   Days to 50% (newest)    Newest days")
    for r in summary:
        th = r["days_to_50pct_while_newest"]
        print(f"{r['version']:<10}  {r['day_1_pct']:>5.2f}%  {r['day_7_pct']:>5.2f}%  "
              f"{str(th if th is not None else 'N/A'):>8}                "
              f"{r['days_as_newest_including_release_day']}")
    print("Overleaf subsection:", OUT / "cryptography_section.tex")
    print("Handoff ZIP:", archive)
    print("No BigQuery or GitHub changes.")

if __name__ == "__main__":
    main()
