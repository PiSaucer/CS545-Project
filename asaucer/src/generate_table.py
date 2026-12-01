#!/usr/bin/env python3
# generate_table.py
# Generate the NumPy release adoption table in LaTeX format

import argparse
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_INPUT = PROJECT_ROOT / "results" / "numpy"
DEFAULT_OUTPUT = DEFAULT_INPUT / "numpy-adoption-table.tex"
VERSIONS = ("2.4.5", "2.4.6", "2.5.0", "2.5.1", "2.5.2", "2.5.3", "2.5.4")


def format_percent(value: float) -> str:
    """Format percentages with conventional half-up rounding."""
    return f"{Decimal(str(value)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP):.2f}\\%"

def load_adoption_data(input_dir: Path) -> pd.DataFrame:
    """Read and merge the available adoption summary CSV files."""
    files = sorted(input_dir.glob("*/numpy-adoption-summary.csv"))
    if not files:
        raise FileNotFoundError(f"No numpy-adoption-summary.csv files found under {input_dir}")

    frames = [pd.read_csv(path) for path in files]
    data = pd.concat(frames, ignore_index=True)
    required = {
        "release_version",
        "new_share_day1_pct",
        "new_share_day7_pct",
        "days_to_25_pct",
        "full_days_observed",
    }
    missing = required.difference(data.columns)
    if missing:
        raise ValueError(f"Summary CSVs are missing columns: {', '.join(sorted(missing))}")

    data = data[data["release_version"].astype(str).isin(VERSIONS)].copy()
    
    # Some releases have multiple analysis snapshots. Prefer the most complete
    # record for each version, which preserves an observed threshold when a
    # later or narrower snapshot has no threshold value.
    data["_completeness"] = data[["new_share_day1_pct", "new_share_day7_pct", "days_to_25_pct"]].notna().sum(axis=1)
    data = data.sort_values(["_completeness", "full_days_observed"], ascending=False).drop_duplicates("release_version", keep="first")
    data = data.set_index(data["release_version"].astype(str)).reindex(VERSIONS)
    if data["new_share_day1_pct"].isna().any():
        absent = data.index[data["new_share_day1_pct"].isna()].tolist()
        raise ValueError(f"No adoption data found for release(s): {', '.join(absent)}")

    result = pd.DataFrame(
        {
            "Version": data.index,
            "Day 1": data["new_share_day1_pct"],
            "Day 7": data["new_share_day7_pct"],
            "Days to 25%": data["days_to_25_pct"],
            "Observed days": data["full_days_observed"],
        }
    )
    result["Day 1"] = result["Day 1"].map(format_percent)
    result["Day 7"] = result["Day 7"].map(lambda value: "N/A" if pd.isna(value) else format_percent(value))
    result["Days to 25%"] = result["Days to 25%"].map(lambda value: "NR" if pd.isna(value) else str(int(value)))
    result["Observed days"] = result["Observed days"].map(lambda value: str(int(value)))
    return result

def render_table(data: pd.DataFrame) -> str:
    """Render the table with pandas and LaTeX wrapper."""
    data = data.rename(
        columns={
            "Version": r"\textbf{Version}",
            "Day 1": r"\textbf{Day 1}",
            "Day 7": r"\textbf{Day 7}",
            "Days to 25%": r"\textbf{Days to 25\%}",
            "Observed days": r"\textbf{Days observed}",
        }
    )
    body = data.to_latex(
        index=False,
        escape=False,
        column_format="@{}lrrrr@{}",
        na_rep="--",
        bold_rows=False,
    )
    return (
        "\\begin{table}[H]\n"
        "    \\centering\n"
        "    \\small\n"
        f"    {body.strip()}\n\n"
        "    \\vspace{2pt}\n"
        "    \\footnotesize\n"
        "    \\textit{Note:} N/A means the day was not observed; NR means\n"
        "    the threshold was not reached within the available observation\n"
        "    period. Days observed counts complete post-release days\n"
        "    with qualifying download data before the next stable release or\n"
        "    the end of available data.\n"
        "    \\caption{NumPy release adoption measurements.\n"
        "    Percentages represent observed daily download share.}\n"
        "    \\label{tab:numpy-adoption}\n"
        "\\end{table}\n"
    )

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()

    table = load_adoption_data(args.input_dir)
    latex = render_table(table)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(latex, encoding="utf-8")
    console_table = table.copy()
    for column in ("Day 1", "Day 7"):
        console_table[column] = console_table[column].str.replace(r"\%", "%", regex=True)
    print(console_table.to_markdown(index=False, tablefmt="grid"))

if __name__ == "__main__":
    main()
