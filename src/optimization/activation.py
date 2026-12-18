"""Model 1: choose which hours to activate, to maximize revenue.

Goal: maximize value from activations. Value per hour = price * MW.
Decision: x[d,h] = 1 if hour h on day d is activated; y[d] = 1 if day d is used.
Constraints: activations only on used days, at most `max_hours_per_day` per
day, at most `max_days` days, and an optional fixed cost per used day.
Input prices are hourly zonal prices ($/MWh) from IESO, with an eligibility flag.
"""

from __future__ import annotations

import pandas as pd
import pyomo.environ as pyo

from optimization.solver import solve


def solve_activation_schedule(
    prices: pd.DataFrame,
    mw: float,
    max_days: int,
    max_hours_per_day: int,
    fixed_cost_per_day: float = 0.0,
) -> tuple[pd.DataFrame, dict]:
    """prices needs columns: date, he, price, eligible. Returns (schedule, info)."""
    if max_days < 1 or max_hours_per_day < 1:
        raise ValueError("max_days and max_hours_per_day must be at least 1")
    df = prices.reset_index(drop=True).copy()
    df["eligible"] = df["eligible"].astype(bool)
    elig = df[df["eligible"]].reset_index(drop=True)
    days = sorted(elig["date"].unique())
    if not days:
        raise ValueError("No eligible hours")

    m = pyo.ConcreteModel()
    m.H = pyo.Set(initialize=list(elig.index))
    m.D = pyo.Set(initialize=[str(d) for d in days])
    elig["date_key"] = elig["date"].astype(str)
    value = {i: float(elig.loc[i, "price"]) * mw for i in elig.index}

    m.x = pyo.Var(m.H, domain=pyo.Binary)
    m.y = pyo.Var(m.D, domain=pyo.Binary)

    m.day_limit = pyo.Constraint(expr=sum(m.y[d] for d in m.D) <= max_days)

    def hour_on_used_day(m, i):
        return m.x[i] <= m.y[elig.loc[i, "date_key"]]

    m.hour_link = pyo.Constraint(m.H, rule=hour_on_used_day)

    def hours_cap(m, d):
        idx = elig.index[elig["date_key"] == d]
        return sum(m.x[i] for i in idx) <= max_hours_per_day * m.y[d]

    m.hours_cap = pyo.Constraint(m.D, rule=hours_cap)

    m.obj = pyo.Objective(
        expr=sum(value[i] * m.x[i] for i in m.H)
        - fixed_cost_per_day * sum(m.y[d] for d in m.D),
        sense=pyo.maximize,
    )

    info = solve(m)
    chosen = elig.loc[[i for i in m.H if pyo.value(m.x[i]) > 0.5]]
    schedule = chosen[["date", "he", "price"]].copy()
    schedule["revenue"] = schedule["price"] * mw
    return schedule.reset_index(drop=True), info
