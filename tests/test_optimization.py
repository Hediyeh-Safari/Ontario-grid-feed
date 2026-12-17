"""Known-answer tests for the four optimization models (tiny instances)."""

from __future__ import annotations

import itertools

import pandas as pd
import pytest

from optimization import (
    select_contributors,
    solve_activation_schedule,
    solve_commitment,
    solve_curtailment_dispatch,
)
from optimization.synthetic import synthetic_contributors, synthetic_scenarios


# ---- Model 1: activation hours ---------------------------------------------

def test_activation_picks_highest_prices_within_limits():
    prices = pd.DataFrame({
        "date": ["2026-06-03"] * 3,
        "he": [13, 14, 15],
        "price": [100.0, 50.0, 200.0],
        "eligible": [True, True, True],
    })
    schedule, info = solve_activation_schedule(
        prices, mw=1.0, max_days=1, max_hours_per_day=1
    )
    assert list(schedule["he"]) == [15]
    assert info["objective"] == pytest.approx(200.0)


def test_activation_respects_fixed_cost_per_day():
    prices = pd.DataFrame({
        "date": ["d1", "d1", "d2"],
        "he": [13, 14, 13],
        "price": [10.0, 10.0, 10.0],
        "eligible": [True, True, True],
    })
    # Using a day costs 100, while each hour earns 10: no day should be used.
    schedule, info = solve_activation_schedule(
        prices, mw=1.0, max_days=2, max_hours_per_day=2, fixed_cost_per_day=100.0
    )
    assert schedule.empty
    assert info["objective"] == pytest.approx(0.0)


# ---- Model 2: contributor selection ----------------------------------------

def _brute_force_cost(df, target, max_share):
    best = None
    for mask in itertools.product([0, 1], repeat=len(df)):
        chosen = df[[bool(m) for m in mask]]
        if chosen.empty:
            continue
        total = chosen["capacity_mw"].sum()
        if total < target:
            continue
        if (chosen["capacity_mw"] > max_share * total + 1e-9).any():
            continue
        cost = (chosen["capacity_mw"] * chosen["cost_per_mw"]).sum()
        best = cost if best is None or cost < best else best
    return best


def test_contributor_selection_matches_brute_force():
    df = synthetic_contributors()
    for target in (1.0, 2.0, 2.5):
        table, info = select_contributors(df, target_mw=target, max_share=0.6)
        expected = _brute_force_cost(df, target, 0.6)
        assert info["objective"] == pytest.approx(expected, rel=1e-6)
        enrolled = table[table["enrolled"]]
        assert enrolled["capacity_mw"].sum() >= target - 1e-9
        assert (enrolled["share_of_enrolled"] <= 0.6 + 1e-9).all()


def test_contributor_selection_reports_infeasible_target():
    from optimization.solver import SolveError
    df = synthetic_contributors()
    # Total capacity is 7.7 MW and no contributor may exceed 60%, so 6 MW is infeasible.
    with pytest.raises(SolveError):
        select_contributors(df, target_mw=6.0, max_share=0.6)


# ---- Model 3: curtailment dispatch -----------------------------------------

def test_dispatch_meets_requirement_and_ramp_limits():
    df = synthetic_contributors()
    required = [3.0, 5.0, 5.0, 2.0]
    table, info = solve_curtailment_dispatch(df, required, hours=[13, 14, 15, 16])
    names = list(df["name"])
    for h, req in enumerate(required):
        assert table.loc[h, names].sum() >= req - 1e-6
    ramp = dict(zip(df["name"], df["ramp_mw_per_hour"]))
    for name in names:
        series = table[name].to_numpy()
        for h in range(1, len(series)):
            assert abs(series[h] - series[h - 1]) <= ramp[name] + 1e-6


def test_dispatch_prefers_cheapest_contributor():
    df = pd.DataFrame([
        {"name": "cheap", "max_mw": 10.0, "cost_per_mw_hour": 1.0, "ramp_mw_per_hour": 10.0},
        {"name": "dear", "max_mw": 10.0, "cost_per_mw_hour": 9.0, "ramp_mw_per_hour": 10.0},
    ])
    table, info = solve_curtailment_dispatch(df, [4.0], hours=[13])
    assert table.loc[0, "cheap"] == pytest.approx(4.0)
    assert info["objective"] == pytest.approx(4.0)


# ---- Model 4: commitment under uncertainty ---------------------------------

def test_worst_case_mode_never_worse_than_expected_mode_in_worst_case():
    contributors = synthetic_contributors()[["name", "capacity_mw", "cost_per_mw"]]
    scen = synthetic_scenarios(list(contributors["name"]))
    robust, r_info = solve_commitment(contributors, scen, lam=0.0, mode="worst")
    nominal, n_info = solve_commitment(contributors, scen, lam=0.0, mode="expected")
    assert r_info["worst_case_mw"] >= n_info["worst_case_mw"] - 1e-6
    assert n_info["expected_mw"] >= r_info["expected_mw"] - 1e-6


def test_commitment_respects_capacity():
    contributors = synthetic_contributors()[["name", "capacity_mw", "cost_per_mw"]]
    scen = synthetic_scenarios(list(contributors["name"]))
    table, _ = solve_commitment(contributors, scen, lam=0.1, mode="worst")
    assert (table["committed_mw"] <= table["capacity_mw"] + 1e-9).all()
    assert (table["committed_mw"] >= -1e-9).all()


def test_scenario_probabilities_must_sum_to_one():
    contributors = synthetic_contributors()[["name", "capacity_mw", "cost_per_mw"]]
    scen = synthetic_scenarios(list(contributors["name"]))
    scen["prob"] = scen["prob"] * 0.5
    with pytest.raises(ValueError):
        solve_commitment(contributors, scen)
