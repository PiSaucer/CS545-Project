# Cryptography figures: Overleaf integration

Generated from the locally validated 36-day PyPI BigQuery aggregate.
Source CSV: `cryptography_2026-09-23_to_2026-10-28_daily.csv`
Coverage: 2026-09-23 through 2026-10-28 (UTC); 1,477,670,391 observed downloads.
Release marker: 2026-09-30 (`50.0.2`).
Top eight individual versions: 50.0.2, 50.0.1, 50.0.0, 46.0.7, 49.0.0, 46.0.5, 48.0.1, 47.0.0.
The `Other versions` series combines all remaining recorded versions.
Daily shares have all observed package download records as their denominator.
Plots characterize download activity, not unique users or successful installations.
The Oct 24 crossing is the first full post-release day at or above 50%, not sustained majority adoption.

## Formats
Each numbered chart has .png (preview), .pdf (vector/Overleaf), and .pgf (PGFPlots/TikZ source).
PGF sources were generated directly from the CSV without Matplotlib's PGF backend.

## Overleaf preamble
```latex
\usepackage{graphicx}
\usepackage{tikz}
\usepackage{pgfplots}
\pgfplotsset{compat=1.18}
```

## Include a PGF figure
```latex
\begin{figure}[htbp]
\centering
\resizebox{\linewidth}{!}{\input{figures/02_100pct_version_stacked_area.pgf}}
\caption{Daily distribution of cryptography version download shares (UTC).}
\label{fig:cryptography-stacked}
\end{figure}
```

Alternative PDF insertion: `\includegraphics[width=\linewidth]{figures/02_100pct_version_stacked_area.pdf}`.
PGF source contains complete tikzpictures; no Matplotlib PGF backend is needed.
Upload `OVERLEAF_TEST.tex` and `figures/` to Overleaf and compile the test document.
For a two-column paper, consider `figure*` spanning both columns for dense multi-series charts.

First complete post-release day at or above 50%: 2026-10-24 (50.84%)
