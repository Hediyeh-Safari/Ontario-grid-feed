"""Streamlit dashboard for the demand-response optimization models.

Run locally:  streamlit run app/streamlit_app.py
Models 2-4 use invented contributors (see src/optimization/synthetic.py).
Model 1 uses IESO zonal prices if data/market/zonal_prices.csv exists,
otherwise it uses clearly labelled synthetic prices.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

from optimization import (
    select_contributors,
    solve_activation_schedule,
    solve_commitment,
    solve_curtailment_dispatch,
)
from optimization.solver import SolveError
from optimization.synthetic import (
    synthetic_contributors,
    synthetic_scenarios,
)

ROOT = Path(__file__).resolve().parents[1]
PRICE_FILE = ROOT / "data" / "market" / "zonal_prices.csv"

st.set_page_config(page_title="DR optimization demo", layout="wide")
st.title("Demand-response optimization demo")
st.caption("Pyomo + HiGHS, pure Python. Contributor data is synthetic.")


def load_prices() -> tuple[pd.DataFrame, bool]:
    if PRICE_FILE.exists():
        return pd.read_csv(PRICE_FILE), True
    days = pd.date_range("2026-06-01", periods=7, freq="D").strftime("%Y-%m-%d")
    rows = []
    for d in days:
        for he in range(1, 25):
            base = 40 + 60 * (12 <= he <= 18)
            rows.append({"date": d, "he": he, "price": base + (he % 5) * 3,
                         "eligible": 13 <= he <= 16})
    return pd.DataFrame(rows), False


tab_market, tab_m1, tab_m2, tab_m3, tab_m4, tab_compare = st.tabs([
    "Market", "1 · Activation hours", "2 · Contributor selection",
    "3 · Curtailment dispatch", "4 · Robust commitment", "Compare objectives",
])

with tab_market:
    prices, is_real = load_prices()
    if is_real:
        st.success("Using IESO zonal prices from data/market/zonal_prices.csv")
    else:
        st.warning("Zonal price file not found. Showing synthetic prices.")
    fig = px.line(prices, x="he", y="price", color="date",
                  labels={"he": "Hour ending (EST)", "price": "$/MWh"})
    st.plotly_chart(fig, width="stretch")

with tab_m1:
    st.subheader("Which hours to activate?")
    st.markdown(
        "**Goal:** maximize revenue (price × MW) minus a fixed cost per activated day. "
        "**Limits:** activations only on used days, a cap on hours per day, and a cap on days."
    )
    mw = st.slider("Enrolled MW", 0.5, 10.0, 7.0, 0.5, key="m1_mw")
    max_days = st.slider("Max activation days", 1, 5, 2, key="m1_days")
    max_hours = st.slider("Max hours per day", 1, 4, 2, key="m1_hours")
    fixed = st.number_input("Fixed cost per day ($)", 0.0, 50000.0, 500.0, 100.0)
    try:
        schedule, info = solve_activation_schedule(
            prices, mw=mw, max_days=max_days, max_hours_per_day=max_hours,
            fixed_cost_per_day=fixed)
        st.metric("Objective ($)", f"{info['objective']:,.0f}")
        st.dataframe(schedule, width="stretch")
    except SolveError as err:
        st.error(str(err))

with tab_m2:
    st.subheader("Which contributors to enroll?")
    st.markdown(
        "**Goal:** minimize enrollment cost to reach the target MW. "
        "**Limit:** no single contributor may exceed the chosen share."
    )
    contributors = synthetic_contributors()
    target = st.slider("Target MW", 0.5, 7.0, 2.5, 0.1, key="m2_target")
    share = st.slider("Max share per contributor", 0.3, 1.0, 0.6, 0.05, key="m2_share")
    try:
        table, info = select_contributors(contributors, target_mw=target, max_share=share)
        st.metric("Cost ($)", f"{info['objective']:,.2f}")
        st.dataframe(table, width="stretch")
    except SolveError as err:
        st.error(f"No feasible selection: {err}")

with tab_m3:
    st.subheader("How much should each contributor curtail, hour by hour?")
    st.markdown(
        "**Goal:** minimize disruption cost. "
        "**Limits:** meet the hourly requirement, stay within capacity, and respect ramp limits."
    )
    contributors = synthetic_contributors()
    req_peak = st.slider("Peak requirement (MW)", 1.0, 7.0, 5.0, 0.5, key="m3_peak")
    required = [round(req_peak * f, 2) for f in (0.6, 0.9, 1.0, 1.0, 0.8, 0.5)]
    hours = [13, 14, 15, 16, 17, 18]
    try:
        table, info = solve_curtailment_dispatch(contributors, required, hours)
        st.metric("Disruption cost ($)", f"{info['objective']:,.2f}")
        long = table.melt(id_vars=["hour", "required_mw"], var_name="contributor",
                          value_name="mw")
        fig = px.area(long[long["contributor"] != "required_mw"], x="hour", y="mw",
                      color="contributor", labels={"hour": "Hour ending (EST)"})
        st.plotly_chart(fig, width="stretch")
        st.dataframe(table, width="stretch")
    except SolveError as err:
        st.error(f"No feasible dispatch: {err}")

with tab_m4:
    st.subheader("What to commit when delivery is uncertain?")
    st.markdown(
        "**Goal:** maximize the worst-case delivered MW minus a cost weight λ. "
        "Scenarios give each contributor's delivery share."
    )
    lam = st.slider("Cost weight λ", 0.0, 2.0, 0.1, 0.05, key="m4_lam")
    mode = st.radio("Objective", ["worst", "expected"], horizontal=True, key="m4_mode")
    base = synthetic_contributors()[["name", "capacity_mw", "cost_per_mw"]]
    scen = synthetic_scenarios(list(base["name"]))
    try:
        table, info = solve_commitment(base, scen, lam=lam, mode=mode)
        c1, c2 = st.columns(2)
        c1.metric("Worst-case delivered (MW)", f"{info['worst_case_mw']:.3f}")
        c2.metric("Expected delivered (MW)", f"{info['expected_mw']:.3f}")
        st.dataframe(table, width="stretch")
    except SolveError as err:
        st.error(str(err))

with tab_compare:
    st.subheader("Trade-off: cost against worst-case delivery")
    st.markdown("Each point is the robust solution for one value of λ.")
    base = synthetic_contributors()[["name", "capacity_mw", "cost_per_mw"]]
    scen = synthetic_scenarios(list(base["name"]))
    rows = []
    for lam_value in [0.0, 0.1, 0.25, 0.5, 1.0, 2.0]:
        try:
            table, info = solve_commitment(base, scen, lam=lam_value, mode="worst")
            cost = float((table["committed_mw"] * table["cost_per_mw"]).sum())
            rows.append({"lambda": lam_value, "cost": cost,
                         "worst_case_mw": info["worst_case_mw"]})
        except SolveError:
            pass
    trade = pd.DataFrame(rows)
    if not trade.empty:
        fig = px.line(trade, x="cost", y="worst_case_mw", markers=True, text="lambda",
                      labels={"cost": "Commitment cost", "worst_case_mw": "Worst-case MW"})
        st.plotly_chart(fig, width="stretch")
        st.dataframe(trade, width="stretch")
