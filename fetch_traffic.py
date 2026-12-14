#!/usr/bin/env python3
"""Fetch OpenSky arrival/departure data and chart traffic patterns for one airport."""

from __future__ import annotations

import argparse
import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import pandas as pd
import requests

OPENSKY_ARRIVAL = "https://opensky-network.org/api/flights/arrival"
OPENSKY_DEPARTURE = "https://opensky-network.org/api/flights/departure"


def fetch_flights(
    endpoint: str,
    airport: str,
    begin: int,
    end: int,
    session: requests.Session,
    retries: int = 3,
) -> list[dict]:
    params = {"airport": airport, "begin": begin, "end": end}
    for attempt in range(retries):
        response = session.get(endpoint, params=params, timeout=60)
        if response.status_code == 404:
            return []
        if response.status_code == 429:
            wait = 30 * (attempt + 1)
            print(f"Rate limited; sleeping {wait}s ...")
            time.sleep(wait)
            continue
        response.raise_for_status()
        return response.json()
    return []


def fetch_window(
    airport: str,
    start: datetime,
    end: datetime,
    session: requests.Session,
) -> pd.DataFrame:
    begin = int(start.timestamp())
    finish = int(end.timestamp())
    arrivals = fetch_flights(OPENSKY_ARRIVAL, airport, begin, finish, session)
    time.sleep(1.5)
    departures = fetch_flights(OPENSKY_DEPARTURE, airport, begin, finish, session)
    time.sleep(1.5)

    rows: list[dict] = []
    for flight in arrivals:
        rows.append(
            {
                "direction": "arrival",
                "icao24": flight.get("icao24"),
                "callsign": (flight.get("callsign") or "").strip(),
                "first_seen": flight.get("firstSeen"),
                "last_seen": flight.get("lastSeen"),
                "event_time": flight.get("lastSeen"),
            }
        )
    for flight in departures:
        rows.append(
            {
                "direction": "departure",
                "icao24": flight.get("icao24"),
                "callsign": (flight.get("callsign") or "").strip(),
                "first_seen": flight.get("firstSeen"),
                "last_seen": flight.get("lastSeen"),
                "event_time": flight.get("firstSeen"),
            }
        )
    return pd.DataFrame(rows)


def fetch_traffic(
    airport: str,
    start: datetime,
    end: datetime,
    cache_path: Path | None = None,
) -> pd.DataFrame:
    if cache_path and cache_path.exists():
        print(f"Loading cached traffic from {cache_path}")
        return pd.read_csv(cache_path, parse_dates=["event_dt"])

    session = requests.Session()
    session.headers.update({"User-Agent": "general-aviation-demo/1.0 (research)"})

    chunks: list[pd.DataFrame] = []
    window_start = start
    max_window = timedelta(days=6, hours=23)

    while window_start < end:
        window_end = min(window_start + max_window, end)
        print(
            f"Fetching {airport} {window_start.date()} to {window_end.date()} ..."
        )
        chunk = fetch_window(airport, window_start, window_end, session)
        if not chunk.empty:
            chunks.append(chunk)
        window_start = window_end

    if not chunks:
        return pd.DataFrame()

    flights = pd.concat(chunks, ignore_index=True)
    flights["event_dt"] = pd.to_datetime(flights["event_time"], unit="s", utc=True)
    flights = flights.drop_duplicates(
        subset=["icao24", "direction", "first_seen", "last_seen"]
    )

    if cache_path:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        flights.to_csv(cache_path, index=False)
        print(f"Cached traffic to {cache_path}")

    return flights


def plot_traffic(flights: pd.DataFrame, airport_id: str, output_path: Path) -> dict:
    if flights.empty:
        raise ValueError("No flight data to plot")

    hourly = (
        flights.set_index("event_dt")
        .groupby(pd.Grouper(freq="h"))
        .size()
        .rename("movements")
        .reset_index()
    )
    daily = (
        flights.set_index("event_dt")
        .groupby(pd.Grouper(freq="D"))
        .size()
        .rename("movements")
        .reset_index()
    )

    peak_hour = hourly.loc[hourly["movements"].idxmax()]
    peak_day = daily.loc[daily["movements"].idxmax()]
    total = len(flights)
    arrivals = (flights["direction"] == "arrival").sum()
    departures = (flights["direction"] == "departure").sum()

    fig, axes = plt.subplots(2, 1, figsize=(11, 7), sharex=False)

    axes[0].plot(hourly["event_dt"], hourly["movements"], color="#1f4e79", linewidth=1.2)
    axes[0].set_ylabel("Movements / hour")
    axes[0].set_title(
        f"OpenSky ADS-B Proxy Traffic — {airport_id} "
        f"(arrivals + departures, {flights['event_dt'].min():%Y-%m-%d} to {flights['event_dt'].max():%Y-%m-%d})"
    )
    axes[0].xaxis.set_major_formatter(mdates.DateFormatter("%m/%d %H:%M"))
    axes[0].tick_params(axis="x", rotation=30)

    axes[1].bar(
        daily["event_dt"],
        daily["movements"],
        width=0.8,
        color="#4a7ebB",
    )
    axes[1].set_ylabel("Movements / day")
    axes[1].set_xlabel("Date (UTC)")
    axes[1].xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m-%d"))
    axes[1].tick_params(axis="x", rotation=30)

    fig.tight_layout()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, dpi=150)
    plt.close(fig)

    notes = {
        "airport_id": airport_id,
        "total_movements": int(total),
        "arrivals": int(arrivals),
        "departures": int(departures),
        "peak_hour_utc": peak_hour["event_dt"].isoformat(),
        "peak_hour_movements": int(peak_hour["movements"]),
        "peak_day_utc": peak_day["event_dt"].date().isoformat(),
        "peak_day_movements": int(peak_day["movements"]),
        "data_start": flights["event_dt"].min().isoformat(),
        "data_end": flights["event_dt"].max().isoformat(),
    }
    return notes


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--airport", required=True, help="ICAO airport code, e.g. KPAO")
    parser.add_argument("--faa-id", default="", help="FAA LID for chart labels")
    parser.add_argument("--days", type=int, default=14, help="Lookback days")
    parser.add_argument(
        "--end-date",
        default="2025-06-15",
        help="End date (UTC) for historical pull; use a recent weekend-inclusive window",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "outputs",
    )
    args = parser.parse_args()

    end = datetime.strptime(args.end_date, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    start = end - timedelta(days=args.days)

    cache_path = (
        Path(__file__).resolve().parents[1]
        / "data"
        / f"opensky_{args.airport}_{start.date()}_{end.date()}.csv"
    )
    flights = fetch_traffic(args.airport, start, end, cache_path=cache_path)

    if flights.empty:
        print("No flights returned from OpenSky. Try a different date range or airport.")
        return

    label = args.faa_id or args.airport.replace("K", "")
    chart_path = args.output_dir / "airport_traffic_chart.png"
    notes = plot_traffic(flights, label, chart_path)
    notes_path = args.output_dir / "traffic_notes.json"
    notes_path.write_text(json.dumps(notes, indent=2))
    print(f"Wrote {chart_path}")
    print(f"Wrote {notes_path}")
    print(json.dumps(notes, indent=2))


if __name__ == "__main__":
    main()
