# Ontario Grid Feed

🔗 **Live dashboard:** https://hediyeh-safari.github.io/Ontario-grid-feed/

This repository holds two projects. Both use public IESO data and both are shown on the same dashboard page.

1. **Ontario Grid Feed** (the original project): a daily view of Ontario's electricity supply and demand.
2. **Demand-Response Optimization Platform** (the new project): a settlement check and decision tools for a demand-response event involving four customers.

---

## Project 1: Ontario Grid Feed

Daily electricity data for Ontario from IESO public reports, refreshed automatically by a scheduled GitHub Actions job and published with GitHub Pages.

**What the dashboard shows**
- **Power flow:** the sources supplying Ontario's power in any selected hour.
- **Market vs Ontario demand:** the hourly gap between the two demand series (definition to be confirmed with IESO).
- **Duck curve:** net load (demand minus wind and solar) and its largest hourly rise.
- **Generation mix:** daily share of each fuel, plus a 3D view of demand over the last 30 days.

**How it works**
- `scripts/build_feed.py` downloads the latest IESO demand and fuel reports, keeps complete days only, and writes `docs/data/feed.json`.
- `docs/index.html` reads that JSON and draws the charts with Plotly.
- `.github/workflows/daily-feed.yml` runs the script every day and commits the updated data.

**Limitations**
- Only complete days (24 hours of data) are shown.
- Market Demand and Ontario Demand are shown as published; their exact definitions are still being confirmed with IESO.

---

## Project 2: Demand-Response Optimization Platform

**What it is.** A demand-response program pays customers to reduce their electricity use when the grid operator asks. This platform answers three questions for a portfolio of four customers (A to D):

1. **Did the event deliver what it should?** It recalculates the baseline and the curtailment for the June 3, 2026 Hourly Demand Response event, using the IESO rules (High 15 of 20 baseline days and the IDAF adjustment, capped to [0.8, 1.2]). The results are shown per customer and for the portfolio.
2. **Which hours and which customers should be used?** Four optimization models, each with its own objective, test different decisions: when to activate, which contributors to enroll, how to split the curtailment in each hour, and what to commit when delivery is uncertain.
3. **How do the answers change with the time window?** A nested decision tree takes a 3-day window and breaks it into single days, 8-hour blocks, 2-hour blocks and 1-hour slots. Each node has the same four models. The tree is meant to show how a decision at a large scale holds up at smaller scales.

**How it is organized**
- `src/settlement/` loads the customer files and computes the baseline, IDAF and curtailment.
- `src/optimization/` holds the four models (Pyomo with HiGHS) and the nested tree (`tree.py`).
- `scripts/build_optimization.py` runs the four models and writes `docs/data/optimization.json`.
- `scripts/build_tree.py` writes `docs/data/tree.json` from the price file for the nested tree.
- `scripts/update_prices.py` fetches day-ahead Ontario zonal prices from the IESO public directory and writes `data/market/zonal_prices.csv`.

**Data**
- **Day-ahead zonal prices:** IESO `DAHourlyOntarioZonalPrice` reports, stored in `data/market/zonal_prices.csv` (hourly, 18 September to 17 December 2026 at the time of writing).
- **Customers A to D:** hourly consumption files in `data/customers/`, with the MDS reference file for April to June 2026.
- **Contributor costs and bids:** not public. Costs used by Models 2 to 4 are synthetic and labelled as such in the dashboard.

**Important caveats**
- **Shifted scenario for the tree:** the June 1 to 3 window is mapped to 16 to 18 November 2026 by a 168-day shift, which keeps the weekday. The customer profiles are real June data, priced with November IESO prices. The tree is therefore a scenario, not a record of what customers did in November.
- **Synthetic costs:** contributor costs in Models 2 to 4 are invented. Model 1 uses real prices, but it includes a fixed daily cost and a $300/MWh price cap; both are modelling choices.
- **Not yet computed:** the tree shows prices at every node, but the four models have not yet been run at each node. Their slots show "not computed".
- **Not yet merged:** this work is on the branch `feature/nested-optimization-tree` until it is reviewed and merged into `main`.

---

## Optimization models

Four models, each with its own objective (Pyomo with the HiGHS solver).

| Model | Question | Objective | Data |
|---|---|---|---|
| 1. Activation hours | Which hours to activate? | Maximize price × MW revenue minus a fixed daily cost | Real IESO prices when the price file is present; synthetic otherwise |
| 2. Contributor selection | Which contributors to enroll? | Minimize enrollment cost to reach the target MW, with a concentration cap | Real event-hour MW; synthetic costs |
| 3. Curtailment dispatch | How much should each contributor curtail each hour? | Minimize disruption cost, with capacity and ramp limits | Real capacities; synthetic costs |
| 4. Robust commitment | What to commit when delivery is uncertain? | Maximize worst-case delivered MW minus λ × cost | Real event-hour scenarios; synthetic costs |

## Run the dashboard locally

For the optimization pages and the tree:

```bash
pip install -e ".[opt,dashboard]"
python scripts/build_tree.py
python -m http.server 8000 --directory docs
```

Then open `http://localhost:8000/index.html`.

For the Streamlit version:

```bash
streamlit run app/streamlit_app.py
```

## Run the tests

```bash
pip install -e ".[all]"
pytest
```

Built with Python, requests, pandas, Pyomo, HiGHS and Plotly.
