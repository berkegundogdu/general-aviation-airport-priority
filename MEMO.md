# Non-Towered Airport Prioritisation: A First-Pass Analysis for General Aviation

**Author:** Berke Gündoğdu | **Date:** August 2026 | **Data:** FAA TAF 2025, OpenSky Network

---

## The Problem in One Sentence

~5,000 public-use U.S. airports have no control tower — and no systematic way to decide which ones most need remote ATC camera coverage first.

## What I Did (in ~3 days, public data only)

Built a two-stage pipeline from scratch:

1. **Macro ranking** — scored all 2,736 non-towered, public-use U.S. airports against a composite *Need Score*:

   > `Need Score = 0.70 × norm(annual ops) + 0.30 × norm(based aircraft)`

   Data source: FAA Terminal Area Forecast 2025 (`AirportsOperations.xlsx`, `BasedAircraft.xlsx`), filtered by `ATCT_FLAG = 0` and 50-state scope.

2. **Micro deep-dive** — pulled live state-vector data from OpenSky Network for the #1 candidate to demonstrate traffic-density profiling capability.

---

## Top 15 Candidates (FAA TAF 2025, actual year 2024)

| Rank | LOCID | Airport | State | Annual Ops | Based A/C | Need Score |
|------|-------|---------|-------|-----------|-----------|-----------|
| 1 | **BDN** | Bend Municipal | OR | 141,175 | 226 | **0.849** |
| 2 | PLU | Pierce County/Thun Field | WA | 107,000 | 205 | 0.665 |
| 3 | FLY | Meadow Lake | CO | 67,500 | 456 | 0.635 |
| 4 | LMO | Vance Brand | CO | 88,487 | 219 | 0.583 |
| 5 | SPK | Spanish Fork Municipal/Woodhouse | UT | 80,100 | 274 | 0.577 |
| 6 | MAN | Nampa Municipal | ID | 72,000 | 323 | 0.570 |
| 7 | SGU | St George Regional | UT | 75,586 | 195 | 0.503 |
| 8 | REG | Louisiana Regional | LA | 86,000 | 115 | 0.502 |
| 9 | IYA | Abbeville Chris Crusta Memorial | LA | 91,595 | 62 | 0.495 |
| 10 | REI | Redlands Municipal | CA | 66,800 | 185 | 0.453 |
| 11 | CQF | H. L. (Sonny) Callahan | AL | 82,200 | 62 | 0.448 |
| 12 | CVB | Castroville Municipal | TX | 71,000 | 77 | 0.403 |
| 13 | EIK | Erie Municipal | CO | 62,650 | 135 | 0.400 |
| 14 | BVU | Boulder City Municipal | NV | 44,521 | 265 | 0.395 |
| 15 | RTS | Reno/Stead | NV | 49,800 | 197 | 0.377 |

*(Full 187-airport ranked table in `outputs/ranked_airports.csv`)*

---

## Spotlight: BDN — Bend Municipal, Bend, OR

- **141,175 annual operations** — highest of any non-towered public-use airport in the 50-state dataset
- **226 based aircraft** — healthy GA fleet, not a niche skydive or ag operation
- Growing city: Bend, OR is one of the fastest-growing metros in the PNW; BDN is its sole general aviation airport
- Already operating without a tower at high traffic density → highest near-term safety ROI for remote ATC coverage
- OpenSky live state vectors confirm active GA traffic even during off-peak hours

---

## Methodology Notes & Honest Caveats

| Caveat | Implication |
|--------|-------------|
| TAF ops data is self-reported by airports; not all 2,736 non-towered airports file ops data | Only 187 had ≥1 op recorded for 2024; true universe is larger |
| Need Score weights (70/30) are my judgement call, not validated | Sensitivity analysis would be the next step |
| Ops count includes all categories (GA, air taxi, military) — not GA-only | Airports with heavy air-taxi traffic may rank artificially high |
| OpenSky free tier = live state vectors only; 7-day history needs auth | Density heatmap requires OpenSky credentials or FlightAware API |
| No safety incident data layered in | ASRS/NTSB incident history would strengthen ranking |

---

## What's Easy to Add Next

- **Layer in NTSB incident data** — surface airports with safety history to weight ranking further
- **Traffic trajectory** — TAF has forecast data through 2055; show growth vector for each candidate
- **Demographic overlay** — Bend's 50% population growth (2010–2024) shows demand won't slow
- **Cost proxy** — tower-camera installation cost vs. ops density → ROI curve per airport
- **NPIAS status filter** — separate GA airports already in National Plan from others

---

## Reproducibility

```bash
git clone <repo>
pip install -r requirements.txt
# Download TAF data (automatic):
python scripts/01_rank_airports_taf.py
# Micro deep-dive on #1 airport:
python scripts/02_micro_deepdive.py
```

All data is public. No API keys required for the ranking step.

---

*This is a ~3-day first pass using only public data. The goal is to show judgment and execution, not a production system.*
