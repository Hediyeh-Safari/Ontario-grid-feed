# Ontario Grid Feed

🔗 **Live dashboard:** https://hediyeh-safari.github.io/Ontario-grid-feed/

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

Built with Python, requests, pandas, and Plotly.

## Optimization models

Four demand-response models, each with its own objective. All run in Python with Pyomo and the HiGHS solver (`pip install -e ".[opt]"`).

| Model | Question | Objective | Data |
|---|---|---|---|
| 1. Activation hours | Which hours to activate? | Maximize price × MW revenue minus a fixed daily cost | IESO zonal prices (synthetic if the price file is absent) |
| 2. Contributor selection | Which contributors to enroll? | Minimize enrollment cost to reach the target MW, with a concentration cap | Synthetic |
| 3. Curtailment dispatch | How much should each contributor curtail each hour? | Minimize disruption cost, with capacity and ramp limits | Synthetic |
| 4. Robust commitment | What to commit when delivery is uncertain? | Maximize worst-case (or expected) delivered MW minus λ × cost | Synthetic scenarios |

Models 2 to 4 use invented contributors. Real customer data is confidential and is never committed to this repository.

### Run the dashboard

```bash
pip install -e ".[opt,dashboard]"
streamlit run app/streamlit_app.py
```

### Run the tests

```bash
pip install -e ".[all]"
pytest
```
