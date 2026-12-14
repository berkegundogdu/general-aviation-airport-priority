# General Aviation — Towerless Airport Prioritization

This is a quick analysis using public FAA data to figure out which non-towered U.S. airports would benefit most from a remote ATC tower.

I pulled facility and operations data for every non-towered, public-use airport in the National Airspace System, then scored each one using a composite need score: 70% weight on normalized annual operations, 30% on normalized based-aircraft count. This is meant as a rough activity proxy for controller workload and complexity, not a certified safety or incursion model — it's a starting point for figuring out where to look next, not a final deployment decision.

Bend Municipal (BDN, Oregon) came out on top by a clear margin, with 141,175 annual operations and 226 based aircraft. The full top-15 ranking is in outputs/ranked_airports.csv, and the chart is in outputs/ranking_bar_chart.png.

The operations and based-aircraft numbers come from FAA TAF (Terminal Area Forecast) and FAA NASR / Form 5010 Airport Master Records. I also did a quick live traffic check on Bend Municipal using OpenSky Network, but that's just a single snapshot rather than a real historical pattern — pulling a few weeks of ADS-B data to find actual peak-hour patterns would be the natural next step.

To reproduce it, just run `python3 01_macro_ranking.py`. Outputs get written to the outputs folder.
