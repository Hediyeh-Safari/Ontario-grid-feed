"""Run the four optimization models and write docs/data/optimization.json.

The GitHub Pages page docs/optimization.html reads this file, so the models
are solved here and the page only draws the results.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from optimization import (
    select_contributors,
    solve_activation_schedule,
    solve_commitment,
    solve_curtailment_dispatch,
)
from optimization.synthetic import synthetic_contributors, synthetic_scenarios
from settlement.baseline import settle
from settlement.loaders import load_hourly_customers
from datetime import date as _date

DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "customers"
EVENT = _date(2026, 6, 3)

OUT = Path(__file__).resolve().parents[1] / "docs" / "data" / "optimization.json"


PRICE_CAP = 300.0  # $/MWh, modelling choice for activation revenue
PRICE_FILE = Path(__file__).resolve().parents[1] / "data" / "market" / "zonal_prices.csv"


def activation_prices() -> tuple[pd.DataFrame, str]:
    """Real IESO prices when the daily job has written them, otherwise synthetic."""
    if PRICE_FILE.exists():
        real = pd.read_csv(PRICE_FILE)
        # Cap extreme spikes before optimizing; uncapped spikes would dominate the revenue objective.
        real["price"] = real["price"].clip(upper=PRICE_CAP)
        real["date"] = pd.to_datetime(real["date"])
        real = real[real["date"].dt.dayofweek < 5].copy()
        real["eligible"] = real["he"].between(13, 16)
        real["date"] = real["date"].dt.strftime("%Y-%m-%d")
        if real["eligible"].any():
            return real[["date", "he", "price", "eligible"]], "IESO day-ahead zonal prices"
    rows = []
    for d in pd.date_range("2026-06-01", periods=7).strftime("%Y-%m-%d"):
        for he in range(1, 25):
            rows.append({"date": d, "he": he,
                         "price": 40 + 60 * (12 <= he <= 18) + (he % 5) * 3,
                         "eligible": 13 <= he <= 16})
    return pd.DataFrame(rows), "synthetic prices"


def model_1() -> dict:
    prices, source = activation_prices()
    schedule, info = solve_activation_schedule(
        prices, mw=7.0, max_days=2, max_hours_per_day=2,
        fixed_cost_per_day=500.0)
    return {
        "title": "1. Activation hours",
        "question": "Which hours to activate?",
        "objective": "Maximize revenue (price x MW) minus a fixed cost per day",
        "data": source,
        "result": {"revenue_usd": round(info["objective"], 2),
                   "schedule": schedule.to_dict(orient="records")},
    }


def customer_settlement():
    hourly = load_hourly_customers(DATA_DIR)
    hourly["date"] = hourly["date"].dt.date
    hourly["RES"] = hourly[["A", "B", "C", "D"]].sum(axis=1, min_count=4)
    out = {}
    for col in ["RES", "A", "B", "C", "D"]:
        st = settle(hourly, col, EVENT)
        out[col] = st
    return hourly, out


def real_contributors(settled) -> pd.DataFrame:
    """Real event-hour curtailment (MW) per customer; costs stay synthetic."""
    syn = synthetic_contributors().set_index("name")
    rows = []
    for name, key in [("Alpha", "A"), ("Bravo", "B"), ("Charlie", "C"), ("Delta", "D")]:
        mw = settled[key].table["curtailment_kw"].mean() / 1000
        rows.append({"name": name, "customer": key, "capacity_mw": round(mw, 4),
                     "cost_per_mw": syn.loc[name, "cost_per_mw"],
                     "cost_per_mw_hour": syn.loc[name, "cost_per_mw_hour"],
                     "max_mw": round(settled[key].table["curtailment_kw"].max() / 1000, 4),
                     "ramp_mw_per_hour": syn.loc[name, "ramp_mw_per_hour"]})
    return pd.DataFrame(rows)


def model_2(contrib: pd.DataFrame, target: float) -> dict:
    table, info = select_contributors(contrib, target_mw=target, max_share=0.8)
    return {
        "title": "2. Contributor selection",
        "question": "Which contributors to enroll?",
        "objective": f"Minimize enrollment cost to reach {target} MW, max 80% share per customer (60% is infeasible for this portfolio)",
        "data": "real event-hour MW from customers A-D; costs synthetic",
        "result": {"cost_usd": round(info["objective"], 2),
                   "enrolled_mw": round(info["enrolled_mw"], 3),
                   "table": table[["name", "capacity_mw", "enrolled",
                                   "share_of_enrolled"]].round(3).to_dict(orient="records")},
    }


def model_3(contrib: pd.DataFrame, settled) -> dict:
    res = settled["RES"].table["curtailment_kw"].to_numpy() / 1000
    required = [round(0.8 * v, 4) for v in res]
    hours = settled["RES"].table["he"].tolist()
    table, info = solve_curtailment_dispatch(contrib, required, hours)
    return {
        "title": "3. Curtailment dispatch",
        "question": "How much should each contributor curtail each hour?",
        "objective": "Minimize disruption cost, with capacity and ramp limits",
        "data": "required = 80% of the real resource curtailment; capacities from customers A-D; costs synthetic",
        "result": {"cost_usd": round(info["objective"], 2),
                   "table": table.to_dict(orient="records")},
    }


def model_4(contrib: pd.DataFrame, settled) -> dict:
    base = contrib[["name", "capacity_mw", "cost_per_mw"]]
    # Scenarios = the four real event hours; delivery share relative to each customer's average.
    rows = []
    for he_idx in range(4):
        for key, name in [("A", "Alpha"), ("B", "Bravo"), ("C", "Charlie"), ("D", "Delta")]:
            t = settled[key].table["curtailment_kw"].to_numpy()
            rows.append({"scenario": f"HE{settled[key].table['he'].iloc[he_idx]}",
                         "prob": 0.25, "name": name,
                         "factor": round(float(t[he_idx] / t.mean()), 4)})
    scen = pd.DataFrame(rows)
    sweep = []
    for lam in [0.0, 0.25, 0.5, 1.0, 2.0]:
        table, info = solve_commitment(base, scen, lam=lam, mode="worst")
        cost = float((table["committed_mw"] * table["cost_per_mw"]).sum())
        sweep.append({"lambda": lam, "cost_usd": round(cost, 2),
                      "worst_case_mw": round(info["worst_case_mw"], 3),
                      "expected_mw": round(info["expected_mw"], 3),
                      "committed_mw": table["committed_mw"].round(3).tolist(),
                      "names": table["name"].tolist()})
    return {
        "title": "4. Robust commitment",
        "question": "What to commit when delivery is uncertain?",
        "objective": "Maximize worst-case delivered MW minus lambda x cost",
        "data": "scenarios = the four real event hours; costs synthetic",
        "result": {"sweep": sweep},
    }


def customers_section(hourly, settled) -> dict:
    event = hourly[hourly["date"] == EVENT]
    def block(key):
        t = settled[key].table
        return {"raw_idaf": round(settled[key].raw_idaf, 4),
                "applied_idaf": round(settled[key].applied_idaf, 4),
                "hours": t.round(3).to_dict(orient="records")}
    return {
        "event_date": str(EVENT),
        "event_day_kwh": event.drop(columns=["date"]).round(3).to_dict(orient="records"),
        "settlement": {k: block(k) for k in ["RES", "A", "B", "C", "D"]},
    }


def main() -> None:
    hourly, settled = customer_settlement()
    contrib = real_contributors(settled)
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "note": "Models solved with Pyomo and HiGHS. Customer A-D data is real meter data; costs are synthetic.",
        "customers": customers_section(hourly, settled),
        "models": [model_1(), model_2(contrib, 1.5), model_3(contrib, settled), model_4(contrib, settled)],
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"wrote {OUT} with {len(payload['models'])} models")


if __name__ == "__main__":
    main()
