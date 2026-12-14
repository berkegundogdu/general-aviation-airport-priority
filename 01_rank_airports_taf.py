#!/usr/bin/env python3
"""
01_rank_airports_taf.py
-----------------------
Macro-rank non-towered, public-use U.S. airports using FAA Terminal Area
Forecast (TAF) 2025 data.

Need Score = 0.70 * norm(annual_ops) + 0.30 * norm(based_aircraft)

Data sources:
  Airports.xlsx          – ATCT_FLAG (0 = non-towered), FAC_CLASS, STATE …
  AirportsOperations.xlsx– itn_ga + loc_ga + itn_at + itn_Ac ops by year
  BasedAircraft.xlsx     – single + jet + multi + helo + other by year

Outputs:
  outputs/ranked_airports.csv     top-N table
  outputs/ranking_bar_chart.png   horizontal bar chart
"""

from __future__ import annotations

import argparse
import warnings
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import pandas as pd

warnings.filterwarnings("ignore", category=UserWarning, module="openpyxl")

ROOT    = Path(__file__).resolve().parents[1]
TAF_DIR = ROOT / "data" / "taf_data"
OUT_DIR = ROOT / "outputs"

W_OPS   = 0.70
W_BASED = 0.30

PRIMARY   = "#1B4F8A"
SECONDARY = "#E8A020"
BG        = "#F7F9FC"
TEXT      = "#1A1A2E"

VALID_STATES = {
    "AL","AK","AZ","AR","CA","CO","CT","DE","FL","GA","HI","ID","IL","IN",
    "IA","KS","KY","LA","ME","MD","MA","MI","MN","MS","MO","MT","NE","NV",
    "NH","NJ","NM","NY","NC","ND","OH","OK","OR","PA","RI","SC","SD","TN",
    "TX","UT","VT","VA","WA","WV","WI","WY",
}

# ═══════════════════════════════════════════════════════════════════════════
# Load & filter
# ═══════════════════════════════════════════════════════════════════════════

def load_non_towered() -> pd.DataFrame:
    """
    Airports.xlsx columns (confirmed):
      LOCID, REGION, APORT_NAME, CITY, STATE,
      ATCT_FLAG (0 = no tower, 1 = tower),
      FAC_CLASS (12 = general aviation airport, etc.)
    """
    df = pd.read_excel(TAF_DIR / "Airports.xlsx")
    # non-towered: ATCT_FLAG == 0
    df = df[df["ATCT_FLAG"] == 0].copy()
    # 50 US states only
    df = df[df["STATE"].isin(VALID_STATES)].copy()
    return df[["LOCID", "APORT_NAME", "CITY", "STATE", "FAC_CLASS"]].rename(columns={
        "LOCID":      "locid",
        "APORT_NAME": "airport_name",
        "CITY":       "city",
        "STATE":      "state",
        "FAC_CLASS":  "fac_class",
    })


def load_ops(year: int, scenario: int = 0) -> pd.DataFrame:
    """
    Ops columns: itn_Ac, itn_at, itn_ga, itn_mil, loc_ga, loc_mil
    We sum all non-military GA-relevant ops:
      total_ops = itn_Ac + itn_at + itn_ga + loc_ga + itn_mil + loc_mil
    """
    df = pd.read_excel(TAF_DIR / "AirportsOperations.xlsx")
    df = df[(df["ayear"] == year) & (df["scenario"] == scenario)].copy()
    op_cols = ["itn_Ac", "itn_at", "itn_ga", "itn_mil", "loc_ga", "loc_mil"]
    for c in op_cols:
        df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0)
    df["annual_ops"] = df[op_cols].sum(axis=1)
    return df[["locid", "annual_ops"]]


def load_based(year: int, scenario: int = 0) -> pd.DataFrame:
    """
    Based aircraft columns: single, jet, multi, helo, other
    """
    df = pd.read_excel(TAF_DIR / "BasedAircraft.xlsx")
    df = df[(df["ayear"] == year) & (df["scenario"] == scenario)].copy()
    ac_cols = ["single", "jet", "multi", "helo", "other"]
    for c in ac_cols:
        df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0)
    df["based_aircraft"] = df[ac_cols].sum(axis=1)
    return df[["locid", "based_aircraft"]]


# ═══════════════════════════════════════════════════════════════════════════
# Scoring
# ═══════════════════════════════════════════════════════════════════════════

def normalize(s: pd.Series) -> pd.Series:
    mx = s.max()
    return s / mx if mx > 0 else s * 0.0


def rank_airports(candidates: pd.DataFrame, ops: pd.DataFrame,
                  based: pd.DataFrame) -> pd.DataFrame:
    merged = (
        candidates
        .merge(ops,   on="locid", how="left")
        .merge(based, on="locid", how="left")
    )
    merged["annual_ops"]     = merged["annual_ops"].fillna(0)
    merged["based_aircraft"] = merged["based_aircraft"].fillna(0)

    # Only keep airports that have at least some data
    merged = merged[
        (merged["annual_ops"] > 0) | (merged["based_aircraft"] > 0)
    ].copy()

    merged["ops_norm"]   = normalize(merged["annual_ops"])
    merged["based_norm"] = normalize(merged["based_aircraft"])
    merged["need_score"] = W_OPS * merged["ops_norm"] + W_BASED * merged["based_norm"]
    merged = merged.sort_values("need_score", ascending=False).reset_index(drop=True)
    merged.insert(0, "rank", range(1, len(merged) + 1))
    return merged


# ═══════════════════════════════════════════════════════════════════════════
# Visualisation
# ═══════════════════════════════════════════════════════════════════════════

def plot_bar_chart(top: pd.DataFrame, output_path: Path) -> None:
    n = len(top)
    fig, ax = plt.subplots(figsize=(13, max(7, n * 0.6)), facecolor=BG)
    ax.set_facecolor(BG)

    labels = []
    for row in top.itertuples():
        name  = str(row.airport_name).strip()[:30]
        label = f"  {row.locid}  –  {name}  ({row.state})"
        labels.append(label)

    scores = top["need_score"].values
    # gold for #1, blue for the rest
    colors = [SECONDARY] + [PRIMARY] * (n - 1)

    # Plot bottom → top so rank-1 is at top
    bars = ax.barh(
        range(n),
        scores[::-1],
        color=colors[::-1],
        height=0.65,
        edgecolor="white",
        linewidth=0.5,
    )

    for bar, row in zip(bars, top.iloc[::-1].itertuples()):
        ax.text(
            bar.get_width() + 0.008,
            bar.get_y() + bar.get_height() / 2,
            f"{int(row.annual_ops):>8,} ops   {int(row.based_aircraft):>4} based",
            va="center", ha="left",
            fontsize=7.5, color=TEXT, family="monospace",
        )
        ax.text(
            0.006,
            bar.get_y() + bar.get_height() / 2,
            f"#{int(row.rank)}",
            va="center", ha="left",
            fontsize=8, color="white", fontweight="bold",
        )

    ax.set_yticks(range(n))
    ax.set_yticklabels(labels[::-1], fontsize=9, color=TEXT)
    ax.set_xlabel("Need Score  (0–1,  heuristic only)", color=TEXT, labelpad=8)
    ax.set_title(
        f"Top {n} Non-Towered U.S. Public-Use Airports — Composite Need Score\n"
        f"70% annual ops · 30% based aircraft  |  FAA TAF 2025 (actuals year)",
        fontsize=12, color=TEXT, pad=14, fontweight="bold",
    )
    ax.set_xlim(0, 1.42)
    ax.xaxis.set_major_formatter(mticker.FormatStrFormatter("%.2f"))
    ax.tick_params(colors=TEXT)
    for spine in ax.spines.values():
        spine.set_edgecolor("#CCCCCC")

    fig.tight_layout(pad=1.8)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    print(f"  Chart  → {output_path}")


# ═══════════════════════════════════════════════════════════════════════════
# Main
# ═══════════════════════════════════════════════════════════════════════════

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--top-n", type=int, default=15)
    parser.add_argument("--year",  type=int, default=2024,
                        help="Ops year to pull from TAF (default: 2024)")
    args = parser.parse_args()

    print(f"\n{'='*65}")
    print(f"  GA Airport Prioritisation  |  TAF year={args.year}  |  top-{args.top_n}")
    print(f"{'='*65}\n")

    # Check which years are available in the TAF before loading
    ops_check = pd.read_excel(TAF_DIR / "AirportsOperations.xlsx",
                              usecols=["ayear", "scenario"])
    ops_check.columns = ops_check.columns.str.strip().str.lower()
    avail_years = sorted(ops_check[ops_check["scenario"] == 0]["ayear"].unique())
    print(f"  Available ops years (scenario=0): {avail_years[:5]} … {avail_years[-5:]}")

    if args.year not in avail_years:
        fallback = max(y for y in avail_years if y <= 2024)
        print(f"  Year {args.year} not found; using {fallback}")
        args.year = fallback

    print(f"\nLoading TAF files for year {args.year} …")
    candidates = load_non_towered()
    ops        = load_ops(args.year)
    based      = load_based(args.year)

    print(f"  Non-towered airports (TAF, 50 states): {len(candidates):,}")
    print(f"  Ops rows  : {len(ops):,}")
    print(f"  Based rows: {len(based):,}")

    ranked = rank_airports(candidates, ops, based)
    top    = ranked.head(args.top_n)

    # Save
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    csv_path = OUT_DIR / "ranked_airports.csv"
    ranked.to_csv(csv_path, index=False)
    print(f"\n  Full CSV  → {csv_path}  ({len(ranked):,} airports)")

    # Print
    cols = [c for c in ["rank","locid","airport_name","state","annual_ops",
                        "based_aircraft","need_score"] if c in top.columns]
    pd.set_option("display.width", 120)
    pd.set_option("display.float_format", "{:.4f}".format)
    print(f"\n{'─'*85}")
    print(f"  TOP {args.top_n} NON-TOWERED U.S. PUBLIC-USE AIRPORTS")
    print(f"{'─'*85}")
    print(top[cols].to_string(index=False))
    print(f"{'─'*85}\n")

    # Chart
    plot_bar_chart(top, OUT_DIR / "ranking_bar_chart.png")
    print("Done ✓\n")


if __name__ == "__main__":
    main()
