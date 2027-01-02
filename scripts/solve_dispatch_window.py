"""Hourly economic dispatch (LP) for the Price Mechanism Lab backcast window.

Solves one LP over all hours in the window with SciPy's HiGHS solver.
Price = dual of the hourly demand balance (marginal value of 1 MW of load).

Fixed to observed output (must-run or ex-post availability, see caveats):
  nuclear, other, biofuel                     fixed at observed hourly output
  wind, solar                                 available up to observed output (may curtail)
Dispatchable:
  gas (one aggregate combined-cycle stack)    cost = heat rate x effective gas price
  hydro                                       weekly energy equal to observed weekly total
  imports                                     flat assumed neighbour price, capped at IMPORT_CAP_MW
  unserved energy                             penalty VOLL
Outputs: docs/data/dispatch.json (solution and metrics), and the price series.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import linprog
from scipy.sparse import coo_matrix

ROOT = Path(__file__).resolve().parents[1]
WINDOW = ROOT / "data" / "mechanism" / "hourly_backcast_window.csv"
OUT = ROOT / "docs" / "data" / "dispatch.json"

CC_HEAT_RATE = 8.0          # MMBtu/MWh (Power Advisory 2025, footnote 10)
GAS_EFFECTIVE = 6.18        # C$/MMBtu incl. excess emissions charge (Power Advisory 2025)
GAS_COST = CC_HEAT_RATE * GAS_EFFECTIVE
HYDRO_VOM = 1.0
NUCLEAR_VOM = 2.0
IMPORT_PRICE = 40.0         # SENSITIVITY ONLY: flat neighbour price, C$/MWh
IMPORT_CAP_MW = 2000.0      # SENSITIVITY ONLY
BASE_IMPORT_CAP_MW = 0.0    # BASE CASE: Ontario treated as a closed system (no neighbour data yet)
HYDRO_CAP_MW = 6000.0       # ASSUMPTION: above observed max 5,939
VOLL = 3000.0               # C$/MWh, unserved energy penalty (matches ZonalPriceLab)
BLOCK = 168                 # hours per hydro budget block


def solve(d: pd.DataFrame, import_cap: float = BASE_IMPORT_CAP_MW) -> tuple[np.ndarray, np.ndarray, dict]:
    T = len(d)
    gas_cap = float(d["GAS"].max())
    wind_av = d["WIND"].fillna(0).to_numpy()
    solar_av = d["SOLAR"].fillna(0).to_numpy()
    fixed = (d["NUCLEAR"].fillna(0) * 0 + d["NUCLEAR"].fillna(0) + d["OTHER"].fillna(0)
             + d["BIOFUEL"].fillna(0)).to_numpy()
    load = d["ontario_demand_mw"].to_numpy()

    # variable layout per hour: gas, hydro, wind, solar, imports, unserved
    names = ["gas", "hydro", "wind", "solar", "imports", "unserved"]
    nv = len(names)
    n = T * nv
    idx = lambda k, t: t * nv + names.index(k)

    c = np.zeros(n)
    for t in range(T):
        c[idx("gas", t)] = GAS_COST
        c[idx("hydro", t)] = HYDRO_VOM
        c[idx("imports", t)] = IMPORT_PRICE
        c[idx("unserved", t)] = VOLL

    bounds = []
    for t in range(T):
        bounds += [(0, gas_cap), (0, HYDRO_CAP_MW), (0, wind_av[t]), (0, solar_av[t]),
                   (0, import_cap), (0, None)]

    # Equality A: hourly balance gas+hydro+wind+solar+imports+unserved = load - fixed
    rows, cols, vals = [], [], []
    b_eq = []
    for t in range(T):
        for k in names:
            rows.append(t); cols.append(idx(k, t)); vals.append(1.0)
        b_eq.append(load[t] - fixed[t])
    A_bal = coo_matrix((vals, (rows, cols)), shape=(T, n))

    # Equality B: weekly hydro energy equals observed weekly hydro energy
    obs_hydro = d["HYDRO"].to_numpy()
    blocks = np.arange(T) // BLOCK
    nb = blocks.max() + 1
    rows, cols, vals, b_hy = [], [], [], []
    for b in range(nb):
        hours = np.where(blocks == b)[0]
        for t in hours:
            rows.append(b); cols.append(idx("hydro", t)); vals.append(1.0)
        b_hy.append(obs_hydro[hours].sum())
    A_hy = coo_matrix((vals, (rows, cols)), shape=(nb, n))

    from scipy.sparse import vstack
    A_eq = vstack([A_bal, A_hy]).tocsr()
    b_eq = np.concatenate([np.array(b_eq), np.array(b_hy)])

    res = linprog(c, A_eq=A_eq, b_eq=b_eq, bounds=bounds, method="highs")
    if res.status != 0:
        raise RuntimeError(f"LP failed: {res.message}")

    x = res.x.reshape(T, nv)
    price = res.eqlin.marginals[:T]          # dual of the hourly balance constraints
    prices = np.asarray(price, dtype=float)
    info = {"status": res.status, "message": res.message, "objective": float(res.fun),
            "gas_capacity_mw": gas_cap, "variables": int(n), "constraints": int(A_eq.shape[0])}
    return x, prices, info


def run_diagnostics(d, x, prices, info, dual_check) -> list[dict]:
    """Checks on the data and the solution. Each returns pass, warn or fail with a short note."""
    out = []

    def add(name, status, note):
        out.append({"check": name, "status": status, "note": note})

    days = d.groupby("date")["hour"].nunique()
    add("Completeness", "pass" if (days == 24).all() and len(d) == 24 * len(days) else "fail",
        f"{len(d)} hours over {len(days)} days; every day has {sorted(int(v) for v in days.unique())} delivery hours")
    dup = int(d.duplicated(["date", "hour"]).sum())
    add("Duplicate hours", "pass" if dup == 0 else "fail", f"{dup} duplicate (date, hour) rows")
    neg = int((d["da_zonal_price_cad"] < 0).sum())
    add("Negative prices", "pass" if neg == 0 else "warn", f"{neg} hours with a negative price in the window")
    hi = int((d["da_zonal_price_cad"] > 100).sum())
    add("Scarcity hours (> C$100/MWh)", "pass", f"{hi} hours above C$100/MWh, max {d['da_zonal_price_cad'].max():.2f}")
    # Daylight saving: Ontario fall-back day (first Sunday of November 2026 is 1 Nov 2026)
    dst = pd.Timestamp("2026-11-01")
    if dst in set(d["date"]):
        n = int((d["date"] == dst).sum())
        add("DST fall-back day (1 Nov 2026)", "warn" if n == 24 else "pass",
            f"{n} hour rows on 1 Nov 2026. Clock time has 25 hours; the file uses delivery hours. On-peak/off-peak labels are not DST-adjusted (Power Advisory also notes this).")
    else:
        add("DST fall-back day", "pass", "not in window")
    gap = (d["ontario_demand_mw"] - d["market_demand_mw"]).abs().max()
    add("Demand definitions", "warn", f"Market and Ontario demand differ by up to {gap:.0f} MW. The model uses Ontario demand; the definition of the gap is still to be confirmed.")
    bal = (x[:, 0] + x[:, 1] + x[:, 2] + x[:, 3] + x[:, 4] + x[:, 5]).sum()
    res_max = float(np.max(np.abs(x[:, 0] + x[:, 1] + x[:, 2] + x[:, 3] + x[:, 4] + x[:, 5]
                                  + (d["NUCLEAR"].fillna(0) + d["OTHER"].fillna(0) + d["BIOFUEL"].fillna(0)).to_numpy()
                                  - d["ontario_demand_mw"].to_numpy())))
    add("Energy balance", "pass" if res_max < 1e-3 else "fail", f"max hourly mismatch {res_max:.6f} MW")
    add("LP status", "pass" if info["status"] == 0 else "fail", info["message"])
    add("Dual check (finite difference)", "pass" if dual_check["abs_diff"] < 1e-3 else "fail",
        f"hour {dual_check['hour']}: dual {dual_check['dual_price']} vs finite difference {dual_check['finite_diff_price']}")
    add("Marginal units", "warn", "Single gas stack, no peakers or unit-level bids. In the closed base case every hour prices at gas SRMC, so the price shape is not reproduced.")
    return out


def main() -> None:
    d = pd.read_csv(WINDOW, parse_dates=["date"])
    x, prices, info = solve(d)
    xs, ps, infos = solve(d, import_cap=IMPORT_CAP_MW)   # sensitivity with imports at assumed price

    model = prices
    actual = d["da_zonal_price_cad"].to_numpy()
    err = model - actual
    metrics = {
        "mae": round(float(np.mean(np.abs(err))), 2),
        "rmse": round(float(np.sqrt(np.mean(err ** 2))), 2),
        "bias_model_minus_actual": round(float(np.mean(err)), 2),
        "corr": round(float(np.corrcoef(model, actual)[0, 1]), 3),
        "within_10_pct_of_hours": round(float(100 * np.mean(np.abs(err) <= 10)), 1),
        "model_mean": round(float(model.mean()), 2),
        "actual_mean": round(float(actual.mean()), 2),
        "model_mean_cad_by_month": {m: round(float(model[d["date"].dt.strftime("%Y-%m") == m].mean()), 2)
                                    for m in sorted(d["date"].dt.strftime("%Y-%m").unique())},
        "unserved_mwh": round(float(x[:, 5].sum()), 1),
    }

    # dispatch share by source (TWh)
    mix = {k: round(float(x[:, i].sum() / 1e6), 2) for i, k in enumerate(["gas", "hydro", "wind", "solar", "imports", "unserved"])}
    fixed = (d["NUCLEAR"].fillna(0) + d["OTHER"].fillna(0) + d["BIOFUEL"].fillna(0)).sum() / 1e6
    mix["nuclear_other_biofuel_fixed"] = round(float(fixed), 2)

    # Marginal label: gas when 0 < gas < capacity, imports when imports > 0 and gas at max, else other
    gas = x[:, 0]; imp = x[:, 4]
    label = np.where(prices >= VOLL - 1e-6, "unserved",
             np.where(np.abs(prices - GAS_COST) < 1e-3, "gas CC",
             np.where(np.abs(prices - IMPORT_PRICE) < 1e-3, "imports",
             np.where(np.abs(prices - HYDRO_VOM) < 1e-3, "hydro water/VOM",
             np.where(np.abs(prices) < 1e-3, "zero (wind/solar)", "other / mixed")))))
    labels = pd.Series(label).value_counts().to_dict()

    # Finite-difference check: add 1 MW load in hour 100; objective change should equal the dual price
    T = len(d)
    d2 = d.copy()
    d2.loc[100, "ontario_demand_mw"] += 1.0
    _, _, info2 = solve(d2)
    fd_price = info2["objective"] - info["objective"]
    dual_check = {"hour": 100, "dual_price": round(float(prices[100]), 4),
                  "finite_diff_price": round(float(fd_price), 4),
                  "abs_diff": round(float(abs(fd_price - prices[100])), 6)}

    hourly = [{"t": f"{r.date:%Y-%m-%d} {r.hour:02d}:00", "model": round(float(m), 2),
               "actual": round(float(a), 2), "gas": round(float(g), 0), "imports": round(float(i), 0),
               "label": l}
              for r, m, a, g, i, l in zip(d.itertuples(), model, actual, gas, imp, label)]

    sens = {"import_cap_mw": IMPORT_CAP_MW, "import_price_cad": IMPORT_PRICE,
            "status": infos["status"], "mae_vs_actual": round(float(np.mean(np.abs(ps - actual))), 2),
            "corr": round(float(np.corrcoef(ps, actual)[0, 1]), 3),
            "mean_model_price": round(float(ps.mean()), 2),
            "imports_twh": round(float(xs[:, 4].sum() / 1e6), 2), "gas_twh": round(float(xs[:, 0].sum() / 1e6), 2)}
    diagnostics = run_diagnostics(d, x, prices, info, dual_check)
    out = {
        "diagnostics": diagnostics,
        "solver": {"name": "SciPy linprog / HiGHS", **info},
        "sensitivity_imports": sens,
        "assumptions": {
            "gas_heat_rate_mmbtu_per_mwh": CC_HEAT_RATE,
            "gas_effective_cad_per_mmbtu": GAS_EFFECTIVE,
            "gas_srmc_cad_per_mwh": round(GAS_COST, 2),
            "gas_capacity_mw": round(info["gas_capacity_mw"], 0),
            "gas_capacity_basis": "max observed hourly gas output in the window (proxy; no installed capacity data)",
            "base_import_cap_mw": BASE_IMPORT_CAP_MW,
            "sensitivity_import_price_cad_per_mwh": IMPORT_PRICE,
            "sensitivity_import_cap_mw": IMPORT_CAP_MW,
            "hydro_cap_mw": HYDRO_CAP_MW,
            "hydro_budget": "weekly energy equal to observed weekly total (168-hour blocks)",
            "nuclear_other_biofuel": "fixed at observed hourly output",
            "wind_solar": "available up to observed output (ex-post availability)",
            "voll_cad_per_mwh": VOLL,
        },
        "metrics": metrics,
        "mix_twh": mix,
        "marginal_hours": {k: int(v) for k, v in labels.items()},
        "dual_check": dual_check,
        "hourly": hourly,
        "caveats": [
            "Perfect foresight of availability: wind, solar, nuclear and other output are observed, not forecast.",
            "Gas is a single aggregate combined-cycle stack; no peaker, no start costs, no ramp limits.",
            "Base case has no imports or exports. The sensitivity allows imports at a flat assumed price; IESO intertie data is not used yet.",
            "Hydro is a weekly energy budget with no within-week constraints.",
            "Heat rate and gas price are from Power Advisory 2025; Ontario installed capacities are not in the data.",
        ],
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"sensitivity": sens, "metrics": metrics, "mix_twh": mix, "marginal_hours": out["marginal_hours"],
                      "dual_check": dual_check, "status": info["status"], "message": info["message"]},
                     ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
