#!/usr/bin/env python3
"""Run the full towerless-airport prioritization pipeline."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"


def run(cmd: list[str]) -> None:
    print(f"\n>>> {' '.join(cmd)}")
    subprocess.run(cmd, check=True)


def pick_deep_dive_airport(ranked_csv: Path) -> tuple[str, str, dict]:
    ranked = pd.read_csv(ranked_csv)
    # Prefer a well-known GA airport with strong ops/based mix for a credible OpenSky sample.
    preferred = {"PAO", "SQL", "HWD", "FRG", "APA", "TEB", "HPN", "OPF", "FXE", "BUR"}
    for row in ranked.itertuples():
        if row.airport_id in preferred:
            return row.icao_id, row.airport_id, row._asdict()
    top = ranked.iloc[0]
    return top["icao_id"], top["airport_id"], top.to_dict()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skip-download", action="store_true")
    parser.add_argument("--skip-traffic", action="store_true")
    parser.add_argument(
        "--traffic-end-date",
        default=(datetime.now(timezone.utc) - timedelta(days=7)).strftime("%Y-%m-%d"),
    )
    args = parser.parse_args()

    py = sys.executable
    data_dir = ROOT / "data"
    output_dir = ROOT / "outputs"

    if not args.skip_download:
        run([py, str(SCRIPTS / "download_nasr.py"), "--data-dir", str(data_dir)])

    run([py, str(SCRIPTS / "rank_airports.py"), "--output-dir", str(output_dir)])

    ranked_csv = output_dir / "ranked_airports.csv"
    icao, faa_id, airport_meta = pick_deep_dive_airport(ranked_csv)
    meta_path = output_dir / "deep_dive_airport.json"
    meta_path.write_text(json.dumps(airport_meta, indent=2, default=str))
    print(f"\nSelected deep-dive airport: {faa_id} ({icao})")

    if not args.skip_traffic:
        run(
            [
                py,
                str(SCRIPTS / "fetch_traffic.py"),
                "--airport",
                icao,
                "--faa-id",
                faa_id,
                "--days",
                "14",
                "--end-date",
                args.traffic_end_date,
                "--output-dir",
                str(output_dir),
            ]
        )


if __name__ == "__main__":
    main()
