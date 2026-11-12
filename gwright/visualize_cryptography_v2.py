#!/usr/bin/env python3
"""COSC 445/545: Overleaf-ready cryptography adoption figures.

Reads the previously validated 36-day BigQuery date/version aggregate.
Writes PNG previews, vector PDF figures, and self-contained PGFPlots/TikZ
.pgf source files, without requiring a local LaTeX installation.

All output remains in the local workspace. This script makes no network calls.
"""
from __future__ import annotations

import csv
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import to_rgb
import numpy as np

ROOT = Path(__file__).resolve().parent
INPUT = ROOT / "results" / "cryptography_2026-09-23_to_2026-10-28_daily.csv"
OUTPUT = ROOT / "figures"
START, END = date(2026, 9, 23), date(2026, 10, 28)
RELEASE = date(2026, 9, 30)
NEW, PREVIOUS = "50.0.2", "50.0.1"

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 10.5,
    "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": False, "pdf.fonttype": 42,
})


def load_data():
    if not INPUT.exists():
        raise SystemExit(f"Missing master CSV: {INPUT}")
    daily = defaultdict(dict)
    with INPUT.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != ["date", "package_version", "downloads"]:
            raise ValueError(f"Unexpected columns: {reader.fieldnames}")
        for r in reader:
            day, version = r["date"], r["package_version"]
            amount = int(r["downloads"])
            if amount < 0 or not version or version in daily[day]:
                raise ValueError(f"Invalid or duplicated row: {day}/{version}")
            daily[day][version] = amount
    days = [(START + timedelta(days=i)).isoformat() for i in range((END - START).days + 1)]
    if sorted(daily) != days:
        raise ValueError("Master CSV doesn't contain all 36 expected dates")
    totals = [sum(daily[d].values()) for d in days]
    if any(t <= 0 for t in totals):
        raise ValueError("A calendar date has no downloads")
    count = sum(totals)
    if count != 1_477_670_391:
        raise ValueError(f"Unexpected 36-day total: {count:,}; please verify source")
    return days, daily, totals


def xticks(days):
    pos = list(range(0, len(days), 5))
    if pos[-1] != len(days) - 1:
        pos.append(len(days) - 1)
    lbls = [f"{date.fromisoformat(days[i]):%b} {date.fromisoformat(days[i]).day}" for i in pos]
    return pos, lbls


def common_ax(ax, days, ylabel, title, release=True):
    positions, labels = xticks(days)
    ax.set_xticks(positions, labels, rotation=35, ha="right")
    ax.set_xlim(0, len(days) - 1)
    ax.set_ylabel(ylabel)
    ax.set_xlabel("Date (UTC), 2026")
    ax.set_title(title, fontsize=12.5, pad=12)
    ax.grid(axis="y", alpha=0.22)
    if release:
        release_x = (RELEASE - START).days
        ax.axvline(release_x, color="black", linestyle=":", lw=1.3, alpha=0.8)
        ax.text(
            release_x + 0.3, 0.985, "50.0.2 released\nSep 30",
            transform=ax.get_xaxis_transform(), va="top", ha="left",
            fontsize=9, color="#1c2935",
            bbox={"facecolor": "white", "edgecolor": "none", "alpha": 0.88, "pad": 2},
        )


def save_mpl(fig, stem):
    OUTPUT.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUTPUT / f"{stem}.png", dpi=220, bbox_inches="tight")
    fig.savefig(OUTPUT / f"{stem}.pdf", bbox_inches="tight")
    plt.close(fig)


def pgf_rgb(color):
    vals = tuple(round(v * 255) for v in to_rgb(color))
    return f"{vals[0]},{vals[1]},{vals[2]}"


def pgf_prefix(colors):
    return "\n".join(
        f"\\definecolor{{cryptcolor{i}}}{{RGB}}{{{pgf_rgb(color)}}}"
        for i, color in enumerate(colors)
    )


def pgf_tick_options(days):
    positions, labels = xticks(days)
    return (
        "xtick={" + ",".join(map(str, positions)) + "},\n"
        "xticklabels={" + ",".join("{" + x + "}" for x in labels) + "},\n"
        "xticklabel style={rotate=40,anchor=east,font=\\scriptsize},"
    )


def coord_text(values):
    return " ".join(f"({i},{float(value):.6f})" for i, value in enumerate(values) if value is not None)


def pgf_axis(stem, title, ylabel, days, data, names, colors,
             kind="line", ymin=0, ymax=None, release=True, threshold=False,
             milestone=None):
    """Create PGFPlots source (not Matplotlib PGF backend)."""
    extra = ""
    if ymax is None:
        ymax = max(sum(values[i] for values in data) for i in range(len(days))) * 1.08 if kind == "area" else max(max(v for v in values if v is not None) for values in data) * 1.12
    ymax = max(ymax, 1)
    opts = f"""width=15cm,height=8cm,
    xmin=0,xmax={len(days)-1},ymin={ymin},ymax={ymax:.5f},
    xlabel={{Date (UTC), 2026}},ylabel={{{ylabel}}},
    title={{{title}}},
    {pgf_tick_options(days)}
    ymajorgrids=true,grid style={{gray!18}},
    label style={{font=\\small}}, tick label style={{font=\\footnotesize}},
    title style={{font=\\small\\bfseries}},
    legend style={{font=\\scriptsize,at={{(0.5,-0.32)}},anchor=north,legend columns=3}},
    legend cell align=left,
    {extra}
    """
    opts = "\n".join(line for line in opts.splitlines() if line.strip())
    lines = ["% Generated from validated PyPI daily version aggregate.",
             "% Required: \\usepackage{pgfplots} and \\pgfplotsset{compat=1.18}",
             pgf_prefix(colors), "\\begin{tikzpicture}", "\\begin{axis}[", opts, "]"]
    cumulative = [0.0] * len(days)
    for idx, (series, name) in enumerate(zip(data, names)):
        color = f"cryptcolor{idx}"
        if kind == "area":
            # Explicit band polygons guarantee correctly filled, normalized
            # areas even across zero-valued pre-release observations.
            upper = [cumulative[j] + series[j] for j in range(len(days))]
            lower_xy = [(j, cumulative[j]) for j in range(len(days))]
            upper_xy = [(j, upper[j]) for j in reversed(range(len(days)))]
            polygon = " ".join(
                f"({j},{value:.6f})" for j, value in lower_xy + upper_xy
            )
            lines.append(
                f"\\addplot+[draw={color},fill={color},fill opacity=0.86,solid,"
                f"line width=0.3pt,mark=none] coordinates {{{polygon}}} \\closedcycle;"
            )
            cumulative = upper
        else:
            lines.append(
                f"\\addplot+[color={color},thick,solid,mark=none] "
                f"coordinates {{{coord_text(series)}}};"
            )
        lines.append(f"\\addlegendentry{{{name}}}")
    if threshold:
        lines.append(f"\\addplot[black,densely dashed,forget plot] coordinates {{(0,50) ({len(days)-1},50)}};")
        lines.append(
            f"\\node[anchor=south east,font=\\scriptsize,fill=white,inner sep=1.5pt] "
            f"at (axis cs:{len(days)-1},50) {{50\\% threshold}};"
        )
    if release:
        x = (RELEASE - START).days
        lines.append(f"\\addplot[black,dotted,forget plot] coordinates {{({x},{ymin}) ({x},{ymax:.5f})}};")
        lines.append(
            f"\\node[anchor=north west,align=left,font=\\scriptsize,fill=white,"
            f"inner sep=2pt] at (axis cs:{x+0.3},{ymax*0.97:.5f}) "
            "{50.0.2 released\\\\Sep 30};"
        )
    if milestone is not None:
        mi, value = milestone
        label_day = date.fromisoformat(days[mi]).strftime("%b %d")
        lines.extend([
            f"\\addplot[only marks,mark=*,mark size=2.2pt,color=cryptcolor0,forget plot] "
            f"coordinates {{({mi},{value:.5f})}};",
            f"\\node[anchor=south east,align=center,font=\\scriptsize,fill=white,"
            f"draw=gray!40,inner sep=3pt] at (axis cs:{mi-3},66) "
            f"{{First $\\geq 50\\%$: {label_day}\\\\({value:.2f}\\%)}};",
            f"\\draw[-stealth,thin,color=cryptcolor0] (axis cs:{mi-3},65) -- "
            f"(axis cs:{mi},{value:.5f});",
        ])
    lines.extend(["\\end{axis}", "\\end{tikzpicture}", ""])
    (OUTPUT / f"{stem}.pgf").write_text("\n".join(lines), encoding="utf-8")


def pgf_bars(stem, versions, values):
    # Numeric y coordinates avoid brittle symbolic version labels.
    n = len(versions)
    vals = [(float(values[i]), n - 1 - i) for i in range(n)]
    labels = ["{" + s + "}" for s in reversed(versions)]
    code = "\n".join([
        "% Generated from validated PyPI daily version aggregate.",
        "% Required: \\usepackage{pgfplots} and \\pgfplotsset{compat=1.18}",
        pgf_prefix(["#2563eb"]),
        "\\begin{tikzpicture}",
        "\\begin{axis}[width=15cm,height=9cm,xbar,bar width=5pt,",
        f"xmin=0,xmax={max(values)*1.13:.3f},ymin=-0.7,ymax={n-0.3},",
        "title={Most-Downloaded Cryptography Versions},",
        "xlabel={Share of all observed downloads (\\%)},",
        f"ytick={{{','.join(str(i) for i in range(n))}}},",
        f"yticklabels={{{','.join(labels)}}},",
        "yticklabel style={font=\\small},xmajorgrids=true,grid style={gray!20}]",
        "\\addplot+[draw=cryptcolor0,fill=cryptcolor0] coordinates {" +
        " ".join(f"({v:.6f},{i})" for v, i in vals) + "};",
        "\\end{axis}", "\\end{tikzpicture}", "",
    ])
    (OUTPUT / f"{stem}.pgf").write_text(code, encoding="utf-8")


def pgf_heatmap(stem, days, versions, shares):
    # Pure TikZ rectangles: no matrixplot-specific version dependencies.
    n, m = len(versions), len(days)
    vmax = max(max(row) for row in shares)
    lines = [
        "% Generated from validated PyPI daily version aggregate.",
        "% Required: \\usepackage{tikz}",
        "\\begin{tikzpicture}[x=0.27cm,y=0.52cm]",
        f"\\node[font=\\small\\bfseries] at ({m/2:.2f},{n+1.1:.2f}) " +
        "{Version Download Share by UTC Date};",
    ]
    for row_idx, series in enumerate(shares):
        y = n - 1 - row_idx
        for i, value in enumerate(series):
            strength = max(0, min(100, round(100 * value / max(vmax, 1e-9))))
            lines.append(f"\\fill[blue!{strength}!white] ({i},{y}) rectangle ({i+1},{y+1});")
        lines.append(f"\\node[anchor=east,font=\\scriptsize] at (-0.2,{y+0.5}) {{{versions[row_idx]}}};")
    positions, labels = xticks(days)
    for i, label in zip(positions, labels):
        lines.append(f"\\node[anchor=north,rotate=45,font=\\tiny] at ({i+0.5},-0.15) {{{label}}};")
    relx = (RELEASE - START).days
    lines.append(f"\\draw[red,densely dashed,line width=0.85pt] ({relx},0) -- ({relx},{n});")
    lines.append(f"\\node[anchor=west,font=\\scriptsize] at ({m+0.5},{n-0.5}) {{Release: Sep 30}};")
    for k, v in enumerate([0, 25, 50, 75, 100]):
        lines.append(f"\\fill[blue!{v}!white] ({m+0.5},{n-1.8-k*0.65}) rectangle ({m+1.3},{n-1.35-k*0.65});")
        lines.append(f"\\node[anchor=west,font=\\scriptsize] at ({m+1.45},{n-1.58-k*0.65}) " +
                     "{" + f"{v}\\% of max" + "};")
    lines.append(f"\\node[anchor=west,font=\\tiny] at ({m+0.5},{n-5.15}) " +
                 "{" + f"Max: {vmax:.1f}\\%" + "};")
    lines.extend(["\\end{tikzpicture}", ""])
    (OUTPUT / f"{stem}.pgf").write_text("\n".join(lines), encoding="utf-8")


def main():
    days, daily, totals = load_data()
    OUTPUT.mkdir(parents=True, exist_ok=True)
    x = np.arange(len(days))
    total_sum = sum(totals)
    version_counts = defaultdict(int)
    for d in days:
        for v, count in daily[d].items():
            version_counts[v] += count
    ordered = sorted(version_counts, key=lambda v: (-version_counts[v], v))
    top8, top10 = ordered[:8], ordered[:10]
    series8 = [[daily[d].get(v, 0) for d in days] for v in top8]
    count_other = [totals[i] - sum(values[i] for values in series8) for i in range(len(days))]
    count_groups = series8 + [count_other]
    share_groups = [[100 * vals[i] / totals[i] for i in range(len(days))] for vals in count_groups]
    names = top8 + ["Other versions"]
    # The same palette is used for Matplotlib and PGFPlots sources.
    colors = [plt.get_cmap("tab10")(i) for i in range(8)] + ["#B7BDC5"]

    # 1. Version-by-version lines.
    stem = "01_top_versions_share_lines"
    fig, ax = plt.subplots(figsize=(12, 6))
    for v, shares, color in zip(names, share_groups, colors):
        ax.plot(x, shares, label=v, lw=2 if v in (NEW, PREVIOUS) else 1.5, color=color)
    common_ax(ax, days, "Share of daily downloads (%)", "Cryptography Version Download Shares")
    ax.axhline(50, color="#555555", linestyle="--", lw=1.1, alpha=0.75)
    ax.text(len(days)-1, 50.7, "50% threshold", ha="right", va="bottom",
            fontsize=9, color="#424242",
            bbox={"facecolor": "white", "alpha": 0.8, "edgecolor": "none", "pad": 1})
    ax.set_ylim(0, max(65, max(max(s) for s in share_groups) * 1.1))
    ax.legend(ncol=3, loc="upper center", bbox_to_anchor=(0.5, -0.19), fontsize=9)
    save_mpl(fig, stem)
    pgf_axis(stem, "Cryptography Version Download Shares", "Share of daily downloads (\\%)", days,
             share_groups, names, colors, ymax=max(65, max(max(s) for s in share_groups) * 1.1),
             threshold=True)

    # 2. Required 100%-stacked version area chart.
    stem = "02_100pct_version_stacked_area"
    fig, ax = plt.subplots(figsize=(12, 6))
    ax.stackplot(x, *share_groups, colors=colors, labels=names, alpha=0.87)
    common_ax(ax, days, "Share of daily downloads (%)", "Cryptography Download Shares by Version")
    ax.set_ylim(0, 100)
    ax.legend(ncol=3, loc="upper center", bbox_to_anchor=(0.5, -0.19), fontsize=9)
    save_mpl(fig, stem)
    pgf_axis(stem, "Cryptography Download Shares by Version", "Share of daily downloads (\\%)", days,
             share_groups, names, colors, kind="area", ymax=100)

    # 3. Focused release transition, with 50% milestone.
    stem = "03_release_transition_shares"
    featured = [NEW, PREVIOUS, "50.0.0"]
    focus = [[100 * daily[d].get(v, 0) / totals[i] for i, d in enumerate(days)] for v in featured]
    fig, ax = plt.subplots(figsize=(12, 5.5))
    for i, (name, values) in enumerate(zip(featured, focus)):
        ax.plot(x, values, lw=2.3, color=colors[i], label=name)
    common_ax(ax, days, "Share of daily downloads (%)", "Release Transition: 50.0.2 versus Previous Versions")
    ax.axhline(50, color="gray", ls="--", lw=1.2, label="50% daily share")
    milestone = next((i for i, d in enumerate(days)
                      if d > RELEASE.isoformat() and focus[0][i] >= 50), None)
    if milestone is not None:
        value = focus[0][milestone]
        label_day = date.fromisoformat(days[milestone]).strftime("%b %d")
        ax.plot(milestone, value, "o", color="#173a60", markersize=6,
                markeredgecolor="white", markeredgewidth=1.2, zorder=8)
        ax.annotate(
            f"First day >=50%: {label_day}\n({value:.2f}%)",
            xy=(milestone, value), xycoords="data",
            xytext=(milestone-8.0, 66), textcoords="data",
            fontsize=9, fontweight="medium", color="#173a60",
            bbox={"boxstyle": "round,pad=0.35", "facecolor": "white", "alpha": 0.96, "edgecolor": "#a6b5c3"},
            arrowprops={"arrowstyle": "->", "color": "#173a60", "lw": 1.2},
        )
    ax.set_ylim(0, 100)
    ax.legend(loc="upper right", fontsize=9)
    save_mpl(fig, stem)
    pgf_axis(stem, "Release Transition: 50.0.2 vs Prior Versions", "Share of daily downloads (\\%)",
             days, focus, featured, colors[:3], ymax=100, threshold=True,
             milestone=(milestone, focus[0][milestone]) if milestone is not None else None)

    # 4. Total daily volume.
    stem = "04_total_daily_downloads"
    daily_m = [t / 1e6 for t in totals]
    fig, ax = plt.subplots(figsize=(12, 5.5))
    ax.plot(x, daily_m, color=colors[0], marker=".", linewidth=2)
    common_ax(ax, days, "Observed downloads (millions)", "Total Daily Cryptography Downloads")
    save_mpl(fig, stem)
    pgf_axis(stem, "Total Daily Cryptography Downloads", "Observed downloads (millions)",
             days, [daily_m], ["Daily downloads"], colors[:1], ymax=max(daily_m)*1.18)

    # 5. Seven-day trailing moving average of download volume.
    stem = "05_daily_downloads_7day_average"
    avg7 = [None if i < 6 else sum(daily_m[i-6:i+1])/7 for i in range(len(days))]
    fig, ax = plt.subplots(figsize=(12, 5.5))
    ax.plot(x, daily_m, color=colors[0], alpha=0.5, label="Daily")
    ax.plot(x, avg7, color=colors[1], linewidth=2.4, label="7-day trailing average")
    common_ax(ax, days, "Observed downloads (millions)", "Daily Downloads and 7-Day Trailing Average")
    ax.legend(fontsize=9)
    save_mpl(fig, stem)
    pgf_axis(stem, "Daily Downloads and 7-Day Trailing Average", "Observed downloads (millions)",
             days, [daily_m, avg7], ["Daily", "Trailing 7-day average"], colors[:2], ymax=max(daily_m)*1.18)

    # 6. Ranked top ten across the whole window.
    stem = "06_top_10_versions_overall"
    top10_share = [100 * version_counts[v] / total_sum for v in top10]
    fig, ax = plt.subplots(figsize=(10, 6))
    ax.barh(top10[::-1], top10_share[::-1], color=colors[0])
    ax.set(xlabel="Share of all observed downloads (%)", title="Most-Downloaded Cryptography Versions")
    ax.grid(axis="x", alpha=0.25)
    save_mpl(fig, stem)
    pgf_bars(stem, top10, top10_share)

    # 7. Heatmap by top ten versions and day.
    stem = "07_version_share_heatmap"
    hmap = [[100*daily[d].get(v, 0)/totals[i] for i,d in enumerate(days)] for v in top10]
    fig, ax = plt.subplots(figsize=(13, 5))
    img = ax.imshow(hmap, aspect="auto", cmap="Blues", interpolation="nearest", vmin=0,
                    vmax=max(max(row) for row in hmap))
    ax.set_yticks(list(range(len(top10))), top10)
    tickpos, ticknames = xticks(days)
    ax.set_xticks(tickpos, ticknames, rotation=35, ha="right")
    ax.set_title("Version Download Share by UTC Date")
    ax.axvline((RELEASE - START).days - 0.5, color="red", ls="--", lw=1.1)
    ax.text((RELEASE - START).days + 0.2, -0.85, "Sep 30 release",
            fontsize=8, color="darkred", ha="left", va="bottom")
    fig.colorbar(img, ax=ax, label="Share of daily downloads (%)")
    save_mpl(fig, stem)
    pgf_heatmap(stem, days, top10, hmap)

    # 8. Absolute volume by version, stacked area.
    stem = "08_version_downloads_absolute_area"
    absolute_groups = [[c / 1e6 for c in row] for row in count_groups]
    fig, ax = plt.subplots(figsize=(12, 6))
    ax.stackplot(x, *absolute_groups, colors=colors, labels=names, alpha=0.87)
    common_ax(ax, days, "Observed downloads (millions)", "Daily Downloads by Version (Absolute Volume)")
    ax.legend(ncol=3, loc="upper center", bbox_to_anchor=(0.5, -0.19), fontsize=8)
    save_mpl(fig, stem)
    pgf_axis(stem, "Daily Downloads by Version (Absolute Volume)", "Observed downloads (millions)",
             days, absolute_groups, names, colors, kind="area", ymax=max(daily_m)*1.18)

    # Metadata for future integration. This is not a scientific claim about users/installs.
    date_after = [i for i,d in enumerate(days) if d > RELEASE.isoformat()]
    crossed = [(days[i], 100*daily[days[i]].get(NEW,0)/totals[i]) for i in date_after
               if 100*daily[days[i]].get(NEW,0)/totals[i] >= 50]
    report = [
        "# Cryptography figures: Overleaf integration",
        "",
        "Generated from the locally validated 36-day PyPI BigQuery aggregate.",
        f"Source CSV: `{INPUT.name}`",
        f"Coverage: {START.isoformat()} through {END.isoformat()} (UTC); {total_sum:,} observed downloads.",
        f"Release marker: {RELEASE.isoformat()} (`{NEW}`).",
        f"Top eight individual versions: {', '.join(top8)}.",
        "The `Other versions` series combines all remaining recorded versions.",
        "Daily shares have all observed package download records as their denominator.",
        "Plots characterize download activity, not unique users or successful installations.",
        "The Oct 24 crossing is the first full post-release day at or above 50%, not sustained majority adoption.",
        "",
        "## Formats",
        "Each numbered chart has .png (preview), .pdf (vector/Overleaf), and .pgf (PGFPlots/TikZ source).",
        "PGF sources were generated directly from the CSV without Matplotlib's PGF backend.",
        "",
        "## Overleaf preamble",
        "```latex",
        "\\usepackage{graphicx}",
        "\\usepackage{tikz}",
        "\\usepackage{pgfplots}",
        "\\pgfplotsset{compat=1.18}",
        "```",
        "",
        "## Include a PGF figure",
        "```latex",
        "\\begin{figure}[htbp]",
        "\\centering",
        "\\resizebox{\\linewidth}{!}{\\input{figures/02_100pct_version_stacked_area.pgf}}",
        "\\caption{Daily distribution of cryptography version download shares (UTC).}",
        "\\label{fig:cryptography-stacked}",
        "\\end{figure}",
        "```",
        "",
        "Alternative PDF insertion: `\\includegraphics[width=\\linewidth]{figures/02_100pct_version_stacked_area.pdf}`.",
        "PGF source contains complete tikzpictures; no Matplotlib PGF backend is needed.",
        "Upload `OVERLEAF_TEST.tex` and `figures/` to Overleaf and compile the test document.",
        "For a two-column paper, consider `figure*` spanning both columns for dense multi-series charts.",
        "",
        f"First complete post-release day at or above 50%: {crossed[0][0]} ({crossed[0][1]:.2f}%)" if crossed else
          "No complete post-release day at or above 50% within the observation period.",
        "",
    ]
    (OUTPUT / "FIGURES_README.md").write_text("\n".join(report), encoding="utf-8")

    # A self-contained Overleaf smoke-test file for all eight native PGF plots.
    test_tex = [
        r"\documentclass[11pt]{article}",
        r"\usepackage[margin=1.6cm]{geometry}",
        r"\usepackage{graphicx}",
        r"\usepackage{tikz}",
        r"\usepackage{pgfplots}",
        r"\pgfplotsset{compat=1.18}",
        r"\pagestyle{empty}",
        r"\begin{document}",
        r"\section*{COSC 445: PGFPlots export check}",
        r"The following plots are rendered directly from the PGF source files.\par\bigskip",
    ]
    for stem in (
        "01_top_versions_share_lines",
        "02_100pct_version_stacked_area",
        "03_release_transition_shares",
        "04_total_daily_downloads",
        "05_daily_downloads_7day_average",
        "06_top_10_versions_overall",
        "07_version_share_heatmap",
        "08_version_downloads_absolute_area",
    ):
        test_tex.extend([
            r"\noindent\resizebox{\textwidth}{!}{\input{figures/" + stem + r".pgf}}\par",
            r"\clearpage",
        ])
    test_tex.append(r"\end{document}")
    (ROOT / "OVERLEAF_TEST.tex").write_text("\n".join(test_tex) + "\n", encoding="utf-8")

    print(f"VALIDATED: {len(days)} dates, {total_sum:,} downloads, {len(version_counts)} versions")
    print("TOP 8:", ", ".join(top8))
    print("Created 8 charts x 3 formats = 24 figures")
    print("Output directory:", OUTPUT)
    if crossed:
        print(f"First >=50% day for {NEW}: {crossed[0][0]} ({crossed[0][1]:.2f}%)")
    print("No GitHub files changed. See figures/FIGURES_README.md and OVERLEAF_TEST.tex.")


if __name__ == "__main__":
    main()
