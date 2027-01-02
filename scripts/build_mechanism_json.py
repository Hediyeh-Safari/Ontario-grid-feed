"""Build docs/data/mechanism.json for the Price Mechanism Lab page.

Inputs (all in repo):
  data/mechanism/hourly_backcast_window.csv   IESO day-ahead zonal price, demand, output by fuel
  data/benchmarks/power_advisory_forecasts.csv  Power Advisory / OEB forecasts

What this is: an empirical merit-order check. It does not dispatch a model.
A gas combined-cycle unit sets the price when its short-run marginal cost is the highest
cost online. SRMC = heat rate x effective gas price, using Power Advisory's own inputs:
8 MMBtu/MWh (CC, including starts) and C$6.18/MMBtu effective gas price (incl. carbon charge).
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
WINDOW = ROOT / "data" / "mechanism" / "hourly_backcast_window.csv"
BENCH = ROOT / "data" / "benchmarks" / "power_advisory_forecasts.csv"
OUT = ROOT / "docs" / "data" / "mechanism.json"

CC_HEAT_RATE = 8.0        # MMBtu/MWh, Power Advisory 2025 footnote 10
GAS_EFFECTIVE = 6.18      # C$/MMBtu, Power Advisory 2025, effective incl. excess emissions charge
SRMC = round(CC_HEAT_RATE * GAS_EFFECTIVE, 2)


def main() -> None:
    d = pd.read_csv(WINDOW, parse_dates=["date"])
    d["wind_solar"] = d["WIND"].fillna(0) + d["SOLAR"].fillna(0)
    d["net_load"] = d["ontario_demand_mw"] - d["wind_solar"]
    d["on_peak"] = (d["date"].dt.weekday < 5) & d["hour"].between(7, 23)
    price = d["da_zonal_price_cad"]

    # 1) Merit-order: price by net-load decile
    d["nl_decile"] = pd.qcut(d["net_load"], 10, labels=False, duplicates="drop") + 1
    deciles = (d.groupby("nl_decile")
                 .agg(net_load_mean=("net_load", "mean"), price_mean=("da_zonal_price_cad", "mean"),
                      price_p90=("da_zonal_price_cad", lambda s: s.quantile(0.9)),
                      gas_mw=("GAS", "mean"), hours=("hour", "size"))
                 .round(2).reset_index())

    # 2) Gas as marginal: share of hours where price >= SRMC, and where gas output is above its median
    gas_on = d["GAS"] > d["GAS"].median()
    above = price >= SRMC
    kpi = {
        "window_start": d["date"].min().strftime("%Y-%m-%d"),
        "window_end": d["date"].max().strftime("%Y-%m-%d"),
        "hours": int(len(d)),
        "avg_price": round(price.mean(), 2),
        "on_peak_avg": round(d.loc[d["on_peak"], "da_zonal_price_cad"].mean(), 2),
        "off_peak_avg": round(d.loc[~d["on_peak"], "da_zonal_price_cad"].mean(), 2),
        "max_price": round(price.max(), 2),
        "p90_price": round(price.quantile(0.9), 2),
        "hours_above_srmc_pct": round(100 * above.mean(), 1),
        "srmc_cad": SRMC,
        "gas_on_hours_above_srmc_pct": round(100 * above[gas_on].mean(), 1),
        "gas_off_hours_above_srmc_pct": round(100 * above[~gas_on].mean(), 1),
    }

    # 3) Hourly series (for the time-series chart)
    series = [{"t": f"{r.date:%Y-%m-%d} {r.hour:02d}:00", "price": float(r.da_zonal_price_cad),
               "demand": int(r.ontario_demand_mw), "net_load": round(float(r.net_load), 0),
               "gas": round(float(r.GAS), 0)} for r in d.itertuples()]

    # 4) Scatter for merit-order view: subsample 600 hours
    scatter = d.sample(n=min(600, len(d)), random_state=20270101)
    scatter_pts = [{"nl": round(float(r.net_load), 0), "p": float(r.da_zonal_price_cad)}
                   for r in scatter.itertuples()]

    # 5) Benchmarks (Power Advisory) vs window actuals by month
    bench = pd.read_csv(BENCH)
    d["month"] = d["date"].dt.strftime("%Y-%m")
    monthly = (d.groupby("month")["da_zonal_price_cad"].mean().round(2).reset_index()
                 .rename(columns={"da_zonal_price_cad": "actual_avg"}))
    out = {
        "generated_from": ["data/mechanism/hourly_backcast_window.csv", "data/benchmarks/power_advisory_forecasts.csv"],
        "assumptions": {
            "cc_heat_rate_mmbtu_per_mwh": CC_HEAT_RATE,
            "gas_effective_cad_per_mmbtu": GAS_EFFECTIVE,
            "srmc_cad_per_mwh": SRMC,
            "neighbour_prices": "base case closed; LP sensitivity allows imports at an assumed C$40/MWh (NYISO and MISO not reachable from the build)",
            "carbon": "included in effective gas price (Power Advisory, excess emissions charge)",
        },
        "kpi": kpi,
        "deciles": deciles.to_dict(orient="records"),
        "scatter": scatter_pts,
        "series": series,
        "monthly": monthly.to_dict(orient="records"),
        "benchmarks": bench.to_dict(orient="records"),
        "caveats": [
            "Price is IESO day-ahead zonal price (simple average of the hours), not the OEMP used in Power Advisory tables.",
            "Power Advisory figures are simple averages for multi-month periods; the comparison is by calendar month and is indicative only.",
            "Net load = Ontario demand minus wind and solar output. Imports and exports are not yet included.",
            "Only 2026 fuel output is used; the window ends on 31 Dec 2026.",
        ],
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print("wrote", OUT, "kpi:", kpi)


if __name__ == "__main__":
    main()
