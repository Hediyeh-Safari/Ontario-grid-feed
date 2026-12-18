"""Model 3: decide how much each contributor curtails each hour.

Goal: minimize disruption cost. Each contributor has a cost per MW-hour.
Decision: q[i,h] = MW curtailed by contributor i in hour h.
Constraints: total curtailment meets the requirement each hour, each contributor
stays within its capacity, and changes between hours stay within a ramp limit.
"""

from __future__ import annotations

import pandas as pd
import pyomo.environ as pyo

from optimization.solver import solve


def solve_curtailment_dispatch(
    contributors: pd.DataFrame,
    required_mw: list[float],
    hours: list[int],
) -> tuple[pd.DataFrame, dict]:
    """contributors needs: name, max_mw, cost_per_mw_hour, ramp_mw_per_hour."""
    if len(required_mw) != len(hours):
        raise ValueError("required_mw and hours must have the same length")
    df = contributors.reset_index(drop=True)
    names = list(df["name"])
    cap = dict(zip(names, df["max_mw"].astype(float)))
    cost = dict(zip(names, df["cost_per_mw_hour"].astype(float)))
    ramp = dict(zip(names, df["ramp_mw_per_hour"].astype(float)))
    H = list(range(len(hours)))

    m = pyo.ConcreteModel()
    m.I = pyo.Set(initialize=names)
    m.H = pyo.Set(initialize=H)
    m.q = pyo.Var(m.I, m.H, domain=pyo.NonNegativeReals)

    def cap_rule(m, i, h):
        return m.q[i, h] <= cap[i]

    m.cap = pyo.Constraint(m.I, m.H, rule=cap_rule)

    def requirement(m, h):
        return sum(m.q[i, h] for i in m.I) >= required_mw[h]

    m.requirement = pyo.Constraint(m.H, rule=requirement)

    def ramp_up(m, i, h):
        if h == 0:
            return pyo.Constraint.Skip
        return m.q[i, h] - m.q[i, h - 1] <= ramp[i]

    def ramp_down(m, i, h):
        if h == 0:
            return pyo.Constraint.Skip
        return m.q[i, h - 1] - m.q[i, h] <= ramp[i]

    m.ramp_up = pyo.Constraint(m.I, m.H, rule=ramp_up)
    m.ramp_down = pyo.Constraint(m.I, m.H, rule=ramp_down)

    m.obj = pyo.Objective(
        expr=sum(cost[i] * m.q[i, h] for i in m.I for h in m.H), sense=pyo.minimize
    )

    info = solve(m)
    rows = []
    for h in H:
        row = {"hour": hours[h], "required_mw": required_mw[h]}
        for i in names:
            row[i] = round(pyo.value(m.q[i, h]), 4)
        rows.append(row)
    return pd.DataFrame(rows), info
