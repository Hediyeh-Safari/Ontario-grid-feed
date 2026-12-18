# Ontario Grid Feed

Live dashboard (after the feature branch is merged to `main`): https://hediyeh-safari.github.io/Ontario-grid-feed/

A small energy-analytics project built on public IESO data. It shows Ontario's grid, settles a demand-response event for four customers (A to D), and compares optimization models for choosing which hours and which customers to activate.

## What is in the dashboard

- **Market:** power flow by source, market vs Ontario demand, duck curve, daily generation mix, and a 3D view of demand over the last 30 complete days.
- **Customers A to D:** hourly baseline, actual use and curtailment for the June 3, 2026 Hourly Demand Response event, with the IDAF adjustment applied per customer and for the portfolio.
- **Optimization models:** four models, each with its own objective, shown with formulation, parameters and results.
- **Nested optimization tree:** a 3-day window split into days, 8-hour blocks, 2-hour blocks and 1-hour slots. Each node has four model slots. Prices on this page are real IESO day-ahead prices for 16 to 18 November 2026 (a shifted scenario, see below). Model results are not yet computed for each node.

## How it works

- `scripts/build_feed.py` downloads IESO demand and fuel reports, keeps complete days only, and writes `docs/data/feed.json`.
- `scripts/update_prices.py` fetches day-ahead Ontario zonal prices from the IESO public directory and writes `data/market/zonal_prices.csv`.
- `scripts/build_optimization.py` runs the four models and writes `docs/data/optimization.json`.
- `scripts/build_tree.py` writes `docs/data/tree.json` from the price file for the nested tree.
- `docs/index.html` reads these JSON files and draws everything with Plotly.
- `.github/workflows/daily-feed.yml` runs the feed, price and optimization scripts every day and commits the outputs.
- `.github/workflows/ci.yml` runs the test suite on pushes and pull requests.

## Data

- **Demand and fuel:** IESO public reports. Only complete days are shown.
- **Day-ahead zonal prices:** IESO `DAHourlyOntarioZonalPrice` reports, stored as `data/market/zonal_prices.csv` (hourly, 2026-09-18 to 2026-12-17 at the time of writing).
- **Customers A to D:** hourly consumption files in `data/customers/`, plus the MDS reference file for April to June 2026.
- **Contributor costs and bids:** not public. Model costs for contributors are synthetic and labelled as such.

## Important caveats

- **Shifted scenario:** the June 3 customer event is mapped to 18 November 2026 by a 168-day shift, which keeps the weekday. The customer profiles are real June data, so results describe a June profile priced at November prices. They are not a record of what customers did in November.
- **Synthetic costs:** contributor costs in Models 2 to 4 are invented. Model 1 uses real prices but a fixed activation cost and a $300/MWh price cap, which are modelling choices.
- **Not yet computed:** the nested tree shows prices, but the four models are not yet run at each node.
- Market Demand and Ontario Demand are shown as published; their exact definitions are still being confirmed with IESO.

## Optimization models

Four models, each with its own objective (Pyomo with the HiGHS solver).

| Model | Question | Objective | Data |
|---|---|---|---|
| 1. Activation hours | Which hours to activate? | Maximize price × MW revenue minus a fixed daily cost | Real IESO prices when the price file is present; synthetic otherwise |
| 2. Contributor selection | Which contributors to enroll? | Minimize enrollment cost to reach the target MW, with a concentration cap | Real event-hour MW; synthetic costs |
| 3. Curtailment dispatch | How much should each contributor curtail each hour? | Minimize disruption cost, with capacity and ramp limits | Real capacities; synthetic costs |
| 4. Robust commitment | What to commit when delivery is uncertain? | Maximize worst-case delivered MW minus λ × cost | Real event-hour scenarios; synthetic costs |

## Run it locally

```bash
pip install -e ".[opt,dashboard]"
python scripts/build_tree.py
python -m http.server 8000 --directory docs
```

Then open `http://localhost:8000/index.html`.

To run the Streamlit version:

```bash
streamlit run app/streamlit_app.py
```

## Run the tests

```bash
pip install -e ".[all]"
pytest
```

Built with Python, pandas, requests, Pyomo, HiGHS and Plotly.
