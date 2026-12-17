"""Model 2: choose which contributors to enroll, at minimum cost.

Goal: minimize enrollment cost while reaching the target MW.
Decision: z[i] = 1 if contributor i is enrolled.
Constraint: no single contributor may exceed `max_share` of enrolled MW.
"""

from __future__ import annotations

import pandas as pd
import pyomo.environ as pyo

from optimization.solver import solve


def select_contributors(
    contributors: pd.DataFrame,
    target_mw: float,
    max_share: float = 0.6,
) -> tuple[pd.DataFrame, dict]:
    """contributors needs columns: name, capacity_mw, cost_per_mw."""
    if not 0 < max_share <= 1:
        raise ValueError("max_share must be in (0, 1]")
    df = contributors.reset_index(drop=True)
    names = list(df["name"])
    cap = dict(zip(names, df["capacity_mw"].astype(float)))
    cost = dict(zip(names, df["cost_per_mw"].astype(float)))

    m = pyo.ConcreteModel()
    m.I = pyo.Set(initialize=names)
    m.z = pyo.Var(m.I, domain=pyo.Binary)

    m.target = pyo.Constraint(expr=sum(cap[i] * m.z[i] for i in m.I) >= target_mw)

    def concentration(m, i):
        total = sum(cap[j] * m.z[j] for j in m.I)
        return cap[i] * m.z[i] <= max_share * total

    m.concentration = pyo.Constraint(m.I, rule=concentration)

    m.obj = pyo.Objective(
        expr=sum(cost[i] * cap[i] * m.z[i] for i in m.I), sense=pyo.minimize
    )

    info = solve(m)
    out = df.copy()
    out["enrolled"] = [pyo.value(m.z[i]) > 0.5 for i in names]
    enrolled_mw = float(out.loc[out["enrolled"], "capacity_mw"].sum())
    out["share_of_enrolled"] = [
        cap[i] / enrolled_mw if enrolled else 0.0
        for i, enrolled in zip(names, out["enrolled"])
    ]
    info["enrolled_mw"] = enrolled_mw
    return out, info
