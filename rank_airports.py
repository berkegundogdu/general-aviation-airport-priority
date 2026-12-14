#!/usr/bin/env python3
"""Parse FAA NASR APT data and rank non-towered public-use airports."""

from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd

# APT1 fixed-width field positions (1-indexed in NASR layout -> converted to Python slices)
SLICES = {
    "site_no": slice(3, 14),
    "facility_type": slice(14, 27),
    "airport_id": slice(27, 31),
    "state_code": slice(48, 50),
    "state_name": slice(50, 70),
    "city": slice(93, 133),
    "facility_name": slice(133, 183),
    "ownership_type": slice(183, 185),
    "facility_use": slice(185, 187),
    "lat_formatted": slice(523, 538),
    "lat_seconds": slice(538, 550),
    "lon_formatted": slice(550, 565),
    "lon_seconds": slice(565, 577),
    "status_code": slice(840, 842),
    "atct_on_airport": slice(980, 981),
    "single_engine": slice(1004, 1007),
    "multi_engine": slice(1007, 1010),
    "jet_engine": slice(1010, 1013),
    "helicopter": slice(1013, 1016),
    "glider": slice(1016, 1019),
    "military_based": slice(1019, 1022),
    "ultralight": slice(1022, 1025),
    "commercial_ops": slice(1025, 1031),
    "commuter_ops": slice(1031, 1037),
    "air_taxi_ops": slice(1037, 1043),
    "ga_local_ops": slice(1043, 1049),
    "ga_itinerant_ops": slice(1049, 1055),
    "military_ops": slice(1055, 1061),
    "ops_period_end": slice(1061, 1071),
}

MILITARY_OWNERSHIP = {"MA", "MN", "MR", "CG"}


def _clean(text: str) -> str:
    return text.strip()


def _to_int(value: str) -> int:
    value = value.strip()
    if not value:
        return 0
    try:
        return int(value)
    except ValueError:
        return 0


def _lat_lon_seconds(lat_sec: str, lon_sec: str) -> tuple[float | None, float | None]:
    lat_sec = lat_sec.strip()
    lon_sec = lon_sec.strip()
    if not lat_sec or not lon_sec:
        return None, None
    try:
        lat = float(lat_sec) / 3600.0
        lon = float(lon_sec) / 3600.0
        if lat > 90:
            lat = lat - 360
        if lon > 180:
            lon = lon - 360
        return lat, lon
    except ValueError:
        return None, None


def _icao_from_lid(lid: str) -> str:
    lid = lid.strip().upper()
    if len(lid) == 3:
        return f"K{lid}"
    return lid


def parse_apt_file(apt_path: Path) -> pd.DataFrame:
    rows: list[dict] = []
    with apt_path.open(encoding="latin-1") as handle:
        for line in handle:
            if not line.startswith("APT1"):
                continue
            row = {key: _clean(line[s]) for key, s in SLICES.items()}
            lat, lon = _lat_lon_seconds(row["lat_seconds"], row["lon_seconds"])
            based = sum(
                _to_int(row[k])
                for k in (
                    "single_engine",
                    "multi_engine",
                    "jet_engine",
                    "helicopter",
                    "glider",
                    "military_based",
                    "ultralight",
                )
            )
            annual_ops = sum(
                _to_int(row[k])
                for k in (
                    "commercial_ops",
                    "commuter_ops",
                    "air_taxi_ops",
                    "ga_local_ops",
                    "ga_itinerant_ops",
                    "military_ops",
                )
            )
            rows.append(
                {
                    "site_no": row["site_no"],
                    "airport_id": row["airport_id"],
                    "icao_id": _icao_from_lid(row["airport_id"]),
                    "facility_type": row["facility_type"],
                    "facility_name": row["facility_name"],
                    "city": row["city"],
                    "state_code": row["state_code"],
                    "state_name": row["state_name"],
                    "facility_use": row["facility_use"],
                    "ownership_type": row["ownership_type"],
                    "status_code": row["status_code"],
                    "atct_on_airport": row["atct_on_airport"],
                    "latitude": lat,
                    "longitude": lon,
                    "based_aircraft": based,
                    "annual_operations": annual_ops,
                    "ga_local_ops": _to_int(row["ga_local_ops"]),
                    "ga_itinerant_ops": _to_int(row["ga_itinerant_ops"]),
                    "ops_period_end": row["ops_period_end"],
                }
            )
    return pd.DataFrame(rows)


def normalize(series: pd.Series) -> pd.Series:
    max_val = series.max()
    if max_val == 0:
        return series * 0.0
    return series / max_val


def filter_candidates(df: pd.DataFrame) -> pd.DataFrame:
    us_states = df["state_code"].str.match(r"^[A-Z]{2}$", na=False)
    filtered = df[
        (df["facility_type"] == "AIRPORT")
        & (df["facility_use"] == "PU")
        & (df["status_code"] == "O")
        & (df["atct_on_airport"] == "N")
        & us_states
        & (~df["ownership_type"].isin(MILITARY_OWNERSHIP))
        & (df["annual_operations"] > 0)
    ].copy()
    return filtered


def compute_need_score(df: pd.DataFrame) -> pd.DataFrame:
    scored = df.copy()
    scored["ops_norm"] = normalize(scored["annual_operations"])
    scored["based_norm"] = normalize(scored["based_aircraft"])
    scored["need_score"] = 0.7 * scored["ops_norm"] + 0.3 * scored["based_norm"]
    scored = scored.sort_values("need_score", ascending=False)
    scored["rank"] = range(1, len(scored) + 1)
    return scored


def plot_ranking_bar_chart(top10: pd.DataFrame, output_path: Path) -> None:
    labels = [
        f"{row.airport_id} ({row.city.strip()}, {row.state_code})"
        for row in top10.itertuples()
    ]
    fig, ax = plt.subplots(figsize=(10, 6))
    bars = ax.barh(labels[::-1], top10["need_score"].values[::-1], color="#1f4e79")
    ax.set_xlabel("Need score (0–1, heuristic)")
    ax.set_title("Top 10 Non-Towered U.S. Public-Use Airports by Need Score")
    ax.set_xlim(0, 1.05)
    for bar, ops, based in zip(
        bars,
        top10["annual_operations"].values[::-1],
        top10["based_aircraft"].values[::-1],
    ):
        ax.text(
            bar.get_width() + 0.01,
            bar.get_y() + bar.get_height() / 2,
            f"{ops:,} ops / {based} based",
            va="center",
            fontsize=8,
        )
    fig.tight_layout()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, dpi=150)
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--apt-path",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "data" / "nasr_apt" / "APT.txt",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "outputs",
    )
    parser.add_argument("--top-n", type=int, default=15)
    args = parser.parse_args()

    print(f"Parsing {args.apt_path} ...")
    all_airports = parse_apt_file(args.apt_path)
    candidates = filter_candidates(all_airports)
    ranked = compute_need_score(candidates)
    top = ranked.head(args.top_n)

    args.output_dir.mkdir(parents=True, exist_ok=True)
    csv_path = args.output_dir / "ranked_airports.csv"
    top.to_csv(csv_path, index=False)
    print(f"Wrote {csv_path} ({len(top)} airports)")

    chart_path = args.output_dir / "ranking_bar_chart.png"
    plot_ranking_bar_chart(ranked.head(10), chart_path)
    print(f"Wrote {chart_path}")

    print("\nTop 5 candidates:")
    display_cols = [
        "rank",
        "airport_id",
        "facility_name",
        "city",
        "state_code",
        "annual_operations",
        "based_aircraft",
        "need_score",
    ]
    print(ranked.head(5)[display_cols].to_string(index=False))


if __name__ == "__main__":
    main()
