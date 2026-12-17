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


def model_2() -> dict:
    table, info = select_contributors(
        synthetic_contributors(), target_mw=2.5, max_share=0.6)
    return {
        "title": "2. Contributor selection",
        "question": "Which contributors to enroll?",
        "objective": "Minimize enrollment cost to reach 2.5 MW, max 60% share each",
        "data": "synthetic contributors",
        "result": {"cost_usd": round(info["objective"], 2),
                   "enrolled_mw": round(info["enrolled_mw"], 3),
                   "table": table[["name", "capacity_mw", "enrolled",
                                   "share_of_enrolled"]].round(3).to_dict(orient="records")},
    }


def model_3() -> dict:
    required = [round(5 * f, 2) for f in (0.6, 0.9, 1.0, 1.0, 0.8, 0.5)]
    table, info = solve_curtailment_dispatch(
        synthetic_contributors(), required, [13, 14, 15, 16, 17, 18])
    return {
        "title": "3. Curtailment dispatch",
        "question": "How much should each contributor curtail each hour?",
        "objective": "Minimize disruption cost, with capacity and ramp limits",
        "data": "synthetic contributors",
        "result": {"cost_usd": round(info["objective"], 2),
                   "table": table.to_dict(orient="records")},
    }


def model_4() -> dict:
    base = synthetic_contributors()[["name", "capacity_mw", "cost_per_mw"]]
    scen = synthetic_scenarios(list(base["name"]))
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
        "data": "synthetic contributors and scenarios",
        "result": {"sweep": sweep},
    }


def main() -> None:
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "note": "Models solved with Pyomo and HiGHS. Contributor data is synthetic.",
        "models": [model_1(), model_2(), model_3(), model_4()],
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"wrote {OUT} with {len(payload['models'])} models")


if __name__ == "__main__":
    main()
