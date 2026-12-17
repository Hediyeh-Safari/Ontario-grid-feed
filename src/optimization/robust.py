"""Model 4: how much to commit from each contributor, given uncertainty.

Each scenario s gives a delivery factor a[i,s] (share of committed MW that
contributor i actually delivers). Decision: r[i] = committed MW for contributor i.
Objective (mode="worst"):   maximize z - lam * cost, with z <= delivered in every scenario.
Objective (mode="expected"): maximize expected delivered - lam * cost.
Comparing the two modes shows the price of robustness.
"""

from __future__ import annotations

import pandas as pd
import pyomo.environ as pyo

from optimization.solver import solve


def solve_commitment(
    contributors: pd.DataFrame,
    scenarios: pd.DataFrame,
    lam: float = 0.0,
    mode: str = "worst",
) -> tuple[pd.DataFrame, dict]:
    """contributors: name, capacity_mw, cost_per_mw.
    scenarios: scenario, prob, name, factor (delivery share, 0-1+).
    """
    if mode not in ("worst", "expected"):
        raise ValueError("mode must be 'worst' or 'expected'")
    if lam < 0:
        raise ValueError("lam must be non-negative")
    df = contributors.reset_index(drop=True)
    names = list(df["name"])
    cap = dict(zip(names, df["capacity_mw"].astype(float)))
    cost = dict(zip(names, df["cost_per_mw"].astype(float)))
    sc = scenarios.copy()
    scen_ids = sorted(sc["scenario"].unique())
    factor = {(r.scenario, r.name): float(r.factor) for r in sc.itertuples()}
    prob = {s: float(sc.loc[sc["scenario"] == s, "prob"].iloc[0]) for s in scen_ids}
    if abs(sum(prob.values()) - 1.0) > 1e-6:
        raise ValueError("scenario probabilities must sum to 1")

    m = pyo.ConcreteModel()
    m.I = pyo.Set(initialize=names)
    m.S = pyo.Set(initialize=scen_ids)
    m.r = pyo.Var(m.I, bounds=lambda _m, i: (0, cap[i]))
    m.z = pyo.Var(domain=pyo.Reals)

    def delivered(m, s):
        return sum(factor[(s, i)] * m.r[i] for i in m.I)

    if mode == "worst":
        m.worst = pyo.Constraint(m.S, rule=lambda m, s: m.z <= delivered(m, s))
        gain = m.z
    else:
        gain = sum(prob[s] * delivered(m, s) for s in m.S)

    m.obj = pyo.Objective(
        expr=gain - lam * sum(cost[i] * m.r[i] for i in m.I), sense=pyo.maximize
    )

    info = solve(m)
    out = df.copy()
    out["committed_mw"] = [round(pyo.value(m.r[i]), 4) for i in names]
    worst = min(
        sum(factor[(s, i)] * pyo.value(m.r[i]) for i in names) for s in scen_ids
    )
    expected = sum(
        prob[s] * sum(factor[(s, i)] * pyo.value(m.r[i]) for i in names)
        for s in scen_ids
    )
    info.update({"worst_case_mw": worst, "expected_mw": expected})
    return out, info
