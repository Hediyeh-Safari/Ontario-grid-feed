"""IESO Hourly Demand Response settlement: High 15 of 20 baseline with IDAF.

Follows the demo's verified method (Market Manual 5.5 section 3.4.3.1.1 as used
in the assignment): 20 suitable business days before the event, excluding Ontario
holidays; High 15 of 20 per settlement hour; IDAF from hours 9-11 EST, capped to [0.8, 1.2].
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import pandas as pd

ONTARIO_HOLIDAYS = {date(2026, 4, 3), date(2026, 5, 18)}  # Good Friday, Victoria Day
EVENT_HOURS = [13, 14, 15, 16]
ADJ_HOURS = [9, 10, 11]
IDAF_BOUNDS = (0.8, 1.2)


def baseline_days(dates: pd.Series, event: date, n: int = 20) -> list[date]:
    """The last n suitable business days strictly before the event."""
    days = sorted({d for d in dates if d < event and d.weekday() < 5 and d not in ONTARIO_HOLIDAYS})
    if len(days) < n:
        raise ValueError(f"only {len(days)} suitable days before {event}")
    return days[-n:]


@dataclass
class Settlement:
    table: pd.DataFrame
    raw_idaf: float
    applied_idaf: float


def settle(hourly: pd.DataFrame, column: str, event: date) -> Settlement:
    """hourly: columns date (date objects), he, and the customer column in kWh."""
    base_days = baseline_days(hourly["date"], event)
    base = hourly[hourly["date"].isin(base_days)]
    ev = hourly[hourly["date"] == event].set_index("he")[column]

    adj_actual = ev.loc[ADJ_HOURS].mean()
    adj_sums = base[base["he"].isin(ADJ_HOURS)].groupby("date")[column].sum()
    top_days = adj_sums.nlargest(15).index
    adj_ref = base[base["date"].isin(top_days) & base["he"].isin(ADJ_HOURS)][column].mean()
    raw = adj_actual / adj_ref if adj_ref > 0 else 1.0
    applied = min(max(raw, IDAF_BOUNDS[0]), IDAF_BOUNDS[1])

    rows = []
    for he in EVENT_HOURS:
        std = base[base["he"] == he][column].nlargest(15).mean()
        final = std * applied
        actual = float(ev.loc[he])
        rows.append({
            "he": he,
            "std_baseline_kwh": std,
            "final_baseline_kwh": final,
            "actual_kwh": actual,
            "curtailment_kw": max(0.0, final - actual),  # kWh in an hour equals average kW
        })
    table = pd.DataFrame(rows)
    return Settlement(table=table, raw_idaf=float(raw), applied_idaf=float(applied))
