"""Synthetic inputs for models 2-4. Real customer data is confidential, so the
demo never uses it. All names and numbers here are invented."""

from __future__ import annotations

import pandas as pd


def synthetic_contributors() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {"name": "Alpha", "capacity_mw": 5.0, "cost_per_mw": 1.0,
             "max_mw": 5.0, "cost_per_mw_hour": 3.0, "ramp_mw_per_hour": 2.0},
            {"name": "Bravo", "capacity_mw": 1.5, "cost_per_mw": 1.4,
             "max_mw": 1.5, "cost_per_mw_hour": 4.0, "ramp_mw_per_hour": 1.0},
            {"name": "Charlie", "capacity_mw": 0.9, "cost_per_mw": 1.1,
             "max_mw": 0.9, "cost_per_mw_hour": 2.5, "ramp_mw_per_hour": 0.5},
            {"name": "Delta", "capacity_mw": 0.3, "cost_per_mw": 1.8,
             "max_mw": 0.3, "cost_per_mw_hour": 5.0, "ramp_mw_per_hour": 0.3},
        ]
    )


def synthetic_scenarios(names: list[str], seed: int = 7) -> pd.DataFrame:
    """Three scenarios of delivery factor: normal, weak, and very weak."""
    base = {"normal": 0.95, "weak": 0.75, "very_weak": 0.55}
    probs = {"normal": 0.6, "weak": 0.3, "very_weak": 0.1}
    rows = []
    for k, (label, f) in enumerate(base.items()):
        for j, name in enumerate(names):
            # small deterministic per-contributor variation
            jitter = ((seed + 3 * k + 5 * j) % 7 - 3) * 0.01
            rows.append({"scenario": label, "prob": probs[label],
                         "name": name, "factor": round(f + jitter, 4)})
    return pd.DataFrame(rows)
