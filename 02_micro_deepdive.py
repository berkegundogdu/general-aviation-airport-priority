#!/usr/bin/env python3
"""
02_micro_deepdive.py
--------------------
Micro-analysis of the #1 ranked non-towered airport.

Pulls live traffic data from OpenSky Network's REST API
(no auth required for last 2 hours; auth extends to 30-day history).

Outputs:
  outputs/<LOCID>_traffic_profile.csv    hourly flight counts
  outputs/<LOCID>_traffic_chart.png      traffic density heatmap

Usage:
  python scripts/02_micro_deepdive.py --locid TEB
  python scripts/02_micro_deepdive.py --locid TEB --bbox-km 10 --hours 168

Note: For historical data beyond 2 h, set env vars OPENSKY_USER / OPENSKY_PASS
"""

from __future__ import annotations

import argparse
import os
import time
import warnings
from datetime import datetime, timedelta, timezone
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.colors as mcolors
import numpy as np
import pandas as pd
import requests

warnings.filterwarnings("ignore")

ROOT    = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "outputs"

PRIMARY   = "#1B4F8A"
SECONDARY = "#E8A020"
BG        = "#F7F9FC"
TEXT      = "#1A1A2E"

# ── Airport coordinate lookup from ranked CSV ──────────────────────────────
def get_airport_info(locid: str) -> dict:
    """Look up lat/lon from the TAF Airports file."""
    taf_airports = ROOT / "data" / "taf_data" / "Airports.xlsx"
    df = pd.read_excel(taf_airports)
    row = df[df["LOCID"].str.upper() == locid.upper()]
    if row.empty:
        raise ValueError(f"Airport {locid} not found in TAF data.")
    row = row.iloc[0]
    # Parse latitude/longitude from DMS string e.g. "45-28-13.7000N"
    lat = _dms_to_dd(str(row["LATITUDE"]))
    lon = _dms_to_dd(str(row["LONGITUDE"]))
    return {
        "locid": locid.upper(),
        "name":  str(row["APORT_NAME"]).strip(),
        "city":  str(row["CITY"]).strip(),
        "state": str(row["STATE"]).strip(),
        "lat":   lat,
        "lon":   lon,
    }


def _dms_to_dd(dms: str) -> float:
    """Convert '45-28-13.7000N' → +45.47 decimal degrees."""
    dms = dms.strip()
    if not dms:
        return 0.0
    direction = dms[-1].upper()
    parts = dms[:-1].replace("°", "-").replace("'", "-").replace('"', "").split("-")
    try:
        deg  = float(parts[0])
        mins = float(parts[1]) if len(parts) > 1 else 0.0
        secs = float(parts[2]) if len(parts) > 2 else 0.0
        dd   = deg + mins / 60 + secs / 3600
        if direction in ("S", "W"):
            dd = -dd
        return round(dd, 6)
    except Exception:
        return 0.0


def km_to_deg(km: float, lat: float = 37.0) -> tuple[float, float]:
    """Approximate km → degree offsets."""
    lat_deg = km / 111.0
    lon_deg = km / (111.0 * abs(np.cos(np.radians(lat))))
    return lat_deg, lon_deg


# ── OpenSky API ────────────────────────────────────────────────────────────

def fetch_opensky_states(lat_min: float, lat_max: float,
                          lon_min: float, lon_max: float) -> list[dict]:
    """Fetch current state vectors within bounding box."""
    url = "https://opensky-network.org/api/states/all"
    params = {
        "lamin": lat_min, "lamax": lat_max,
        "lomin": lon_min, "lomax": lon_max,
    }
    user = os.getenv("OPENSKY_USER")
    pwd  = os.getenv("OPENSKY_PASS")
    auth = (user, pwd) if user and pwd else None

    try:
        resp = requests.get(url, params=params, auth=auth, timeout=20)
        resp.raise_for_status()
        data = resp.json()
        states = data.get("states") or []
        columns = [
            "icao24","callsign","origin_country","time_position","last_contact",
            "longitude","latitude","baro_altitude","on_ground","velocity",
            "true_track","vertical_rate","sensors","geo_altitude","squawk",
            "spi","position_source",
        ]
        records = []
        for s in states:
            rec = dict(zip(columns, s))
            records.append(rec)
        return records
    except Exception as e:
        print(f"  [OpenSky] Error: {e}")
        return []


def fetch_arrivals_departures(airport_icao: str,
                               begin_ts: int, end_ts: int) -> pd.DataFrame:
    """
    Use OpenSky arrivals/departures endpoint.
    Requires auth for anything > 1 hour old.
    """
    results = []
    for endpoint in ("arrivals", "departures"):
        url = f"https://opensky-network.org/api/flights/{endpoint}"
        params = {"airport": airport_icao, "begin": begin_ts, "end": end_ts}
        user = os.getenv("OPENSKY_USER")
        pwd  = os.getenv("OPENSKY_PASS")
        auth = (user, pwd) if user and pwd else None
        try:
            resp = requests.get(url, params=params, auth=auth, timeout=30)
            if resp.status_code == 200:
                flights = resp.json()
                for f in flights:
                    f["movement_type"] = endpoint[:-1]  # 'arrival' / 'departure'
                results.extend(flights)
            else:
                print(f"  [OpenSky] {endpoint}: HTTP {resp.status_code}")
        except Exception as e:
            print(f"  [OpenSky] {endpoint} error: {e}")
        time.sleep(0.5)  # polite rate limiting

    if not results:
        return pd.DataFrame()

    df = pd.DataFrame(results)
    if "firstSeen" in df.columns:
        df["ts"] = df["firstSeen"].fillna(df.get("lastSeen", 0))
    elif "lastSeen" in df.columns:
        df["ts"] = df["lastSeen"]
    else:
        df["ts"] = 0
    df["dt"] = pd.to_datetime(df["ts"], unit="s", utc=True)
    return df


def build_hourly_profile(df: pd.DataFrame) -> pd.DataFrame:
    """Aggregate flights by day-of-week and hour."""
    if df.empty:
        return pd.DataFrame()
    df = df.copy()
    df["hour"]    = df["dt"].dt.hour
    df["weekday"] = df["dt"].dt.day_name()
    profile = (
        df.groupby(["weekday", "hour"])
        .size()
        .reset_index(name="flights")
    )
    return profile


# ── Charts ─────────────────────────────────────────────────────────────────

def plot_heatmap(profile: pd.DataFrame, airport_info: dict,
                 output_path: Path) -> None:
    day_order = ["Monday","Tuesday","Wednesday","Thursday","Friday","Saturday","Sunday"]
    hours     = list(range(24))

    matrix = np.zeros((7, 24))
    for _, row in profile.iterrows():
        if row["weekday"] in day_order:
            d = day_order.index(row["weekday"])
            h = int(row["hour"])
            matrix[d, h] = row["flights"]

    fig, ax = plt.subplots(figsize=(14, 5), facecolor=BG)
    ax.set_facecolor(BG)

    cmap = mcolors.LinearSegmentedColormap.from_list(
        "ga", [BG, "#AED6F1", PRIMARY, SECONDARY]
    )
    im = ax.imshow(matrix, aspect="auto", cmap=cmap, interpolation="nearest")

    ax.set_xticks(range(24))
    ax.set_xticklabels([f"{h:02d}:00" for h in hours], fontsize=7, rotation=45)
    ax.set_yticks(range(7))
    ax.set_yticklabels(day_order, fontsize=9)
    ax.set_xlabel("Hour (UTC)", labelpad=6)
    ax.set_title(
        f"Traffic Density Heatmap  –  {airport_info['locid']}  "
        f"{airport_info['name']},  {airport_info['state']}\n"
        f"(flights/hour, OpenSky Network)",
        fontsize=11, fontweight="bold", pad=12,
    )
    plt.colorbar(im, ax=ax, label="Flights per hour")

    fig.tight_layout(pad=1.5)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    print(f"  Heatmap   → {output_path}")


def plot_bar_profile(df: pd.DataFrame, airport_info: dict,
                     output_path: Path) -> None:
    """Simpler hourly bar chart when we only have live state vectors."""
    if "hour" not in df.columns:
        df = df.copy()
        df["hour"] = pd.to_datetime(df.get("last_contact", 0), unit="s", utc=True).dt.hour
    hourly = df.groupby("hour").size().reindex(range(24), fill_value=0)

    fig, ax = plt.subplots(figsize=(12, 4), facecolor=BG)
    ax.set_facecolor(BG)
    bars = ax.bar(hourly.index, hourly.values, color=PRIMARY, width=0.7, edgecolor="white")
    ax.set_xticks(range(24))
    ax.set_xticklabels([f"{h:02d}" for h in range(24)], fontsize=8)
    ax.set_xlabel("Hour (UTC)")
    ax.set_ylabel("Aircraft in proximity")
    ax.set_title(
        f"Live Traffic Snapshot  –  {airport_info['locid']}  "
        f"{airport_info['name']},  {airport_info['state']}\n"
        f"(Current state vectors within ±{_BBOX_KM} km, OpenSky Network)",
        fontsize=11, fontweight="bold", pad=10,
    )
    fig.tight_layout()
    fig.savefig(output_path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    print(f"  Bar chart → {output_path}")

_BBOX_KM = 15  # global for title reference


# ═══════════════════════════════════════════════════════════════════════════
# Main
# ═══════════════════════════════════════════════════════════════════════════

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--locid",    default=None,
                        help="FAA LOCID of airport to analyse (auto-picks #1 if omitted)")
    parser.add_argument("--hours",    type=int, default=168,
                        help="History window in hours (default 168 = 7 days, needs auth)")
    parser.add_argument("--bbox-km",  type=float, default=15,
                        help="Bounding box radius around airport in km (default 15)")
    args = parser.parse_args()
    global _BBOX_KM
    _BBOX_KM = args.bbox_km

    # Auto-pick #1 airport from ranking if not provided
    if args.locid is None:
        ranked_csv = OUT_DIR / "ranked_airports.csv"
        if not ranked_csv.exists():
            raise FileNotFoundError(
                "Run 01_rank_airports_taf.py first, or pass --locid XXXX"
            )
        ranked = pd.read_csv(ranked_csv)
        args.locid = ranked.iloc[0]["locid"]
        print(f"  Auto-selected #1 airport: {args.locid}")

    print(f"\n{'='*60}")
    print(f"  Micro Deep-Dive: {args.locid.upper()}")
    print(f"{'='*60}\n")

    airport = get_airport_info(args.locid)
    print(f"  Name : {airport['name']}")
    print(f"  City : {airport['city']}, {airport['state']}")
    print(f"  Lat/Lon: {airport['lat']:.4f}, {airport['lon']:.4f}\n")

    lat_off, lon_off = km_to_deg(args.bbox_km, airport["lat"])
    bbox = {
        "lat_min": airport["lat"] - lat_off,
        "lat_max": airport["lat"] + lat_off,
        "lon_min": airport["lon"] - lon_off,
        "lon_max": airport["lon"] + lon_off,
    }

    end_ts   = int(datetime.now(timezone.utc).timestamp())
    begin_ts = end_ts - args.hours * 3600

    # ── Try arrivals/departures endpoint (requires ICAO4) ──────────────
    # LOCID for non-towered GA airports is usually 3-char → prepend K for ICAO
    icao4 = airport["locid"] if len(airport["locid"]) == 4 else f"K{airport['locid']}"
    print(f"  Fetching {args.hours}h arrivals/departures for {icao4} …")
    flights_df = fetch_arrivals_departures(icao4, begin_ts, end_ts)

    if not flights_df.empty:
        print(f"  Retrieved {len(flights_df)} flight movements")
        profile = build_hourly_profile(flights_df)
        csv_path = OUT_DIR / f"{airport['locid']}_traffic_profile.csv"
        flights_df.to_csv(csv_path, index=False)
        print(f"  CSV → {csv_path}")
        chart_path = OUT_DIR / f"{airport['locid']}_traffic_heatmap.png"
        plot_heatmap(profile, airport, chart_path)
    else:
        # Fallback: current state vectors (live snapshot)
        print("  Arrivals/departures unavailable → falling back to live state vectors …")
        states = fetch_opensky_states(**bbox)
        if states:
            sv_df    = pd.DataFrame(states)
            print(f"  {len(sv_df)} aircraft in bounding box right now")
            csv_path = OUT_DIR / f"{airport['locid']}_live_states.csv"
            sv_df.to_csv(csv_path, index=False)
            print(f"  CSV → {csv_path}")
            chart_path = OUT_DIR / f"{airport['locid']}_traffic_bar.png"
            plot_bar_profile(sv_df, airport, chart_path)
        else:
            print("  No live traffic data retrieved (airport may be quiet or API throttled)")
            print("  Set OPENSKY_USER / OPENSKY_PASS environment variables for better coverage.")

    print("\nDone ✓\n")


if __name__ == "__main__":
    main()
